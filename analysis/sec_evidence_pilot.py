"""T169 — controlled annual SEC evidence wiring (one-ticker pilot).

Genuinely connects the existing **annual** SEC ingestion
(:func:`analysis.sec_evidence_ingestion.ingest_sec_evidence`) to the production
qualification-context builder for a single pilot ticker, while preserving the
fail-closed qualification boundary.

This module never qualifies or solves a valuation: ingestion and the bridge both
return ``*_UNQUALIFIED`` by construction, and the builder still requires a valid
production attestation (which does not exist — no production signer key is
provisioned). The final result is always UNQUALIFIED.

The pilot is **opt-in** via ``UVE_SEC_EVIDENCE_PILOT`` (default off) and limited
to ``UVE_SEC_EVIDENCE_PILOT_TICKER`` (default ``AAPL``). No production signer is
generated or provisioned here.
"""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterator, Optional, Tuple

PILOT_ENV = "UVE_SEC_EVIDENCE_PILOT"
PILOT_TICKER_ENV = "UVE_SEC_EVIDENCE_PILOT_TICKER"
DEFAULT_PILOT_TICKER = "AAPL"

_TRUTHY = {"1", "true", "yes", "on"}


def pilot_enabled() -> bool:
    """True only when the operator explicitly enables the one-ticker pilot."""
    return str(os.environ.get(PILOT_ENV, "")).strip().lower() in _TRUTHY


def pilot_ticker() -> str:
    return (os.environ.get(PILOT_TICKER_ENV) or DEFAULT_PILOT_TICKER).strip().upper()


@dataclass(frozen=True)
class SecPilotOutcome:
    """Structured outcome of the annual SEC pilot (never qualified)."""

    pilot: bool
    ticker: Optional[str]
    is_pilot_ticker: bool
    build_status: str
    ingestion_status: Optional[str] = None
    bridge_status: Optional[str] = None
    cik: Optional[str] = None
    reasons: Tuple[str, ...] = ()
    evidence: Any = None
    ingestion: Any = None
    bridge: Any = None

    @property
    def qualified(self) -> bool:
        # The pilot can never qualify a valuation.
        return False


def _value(obj: Any, attr: str) -> Any:
    value = getattr(obj, attr, None)
    return getattr(value, "value", value)


def _currency(data: Any) -> Optional[str]:
    for holder in (getattr(data, "market", None), getattr(data, "ttm", None)):
        cur = getattr(holder, "currency", None)
        if cur:
            return str(cur)
    return None


def _default_cik_resolver(ticker: str) -> Optional[str]:
    """Resolve the issuer CIK through the existing identity layer (no hardcoding)."""
    try:
        from data.identity_resolver import IdentityResolver

        identity = IdentityResolver().resolve(ticker)
        cik = getattr(identity, "cik", None)
        return str(cik) if cik else None
    except Exception:  # noqa: BLE001 - an unresolvable identity is a refusal, not a crash
        return None


@contextlib.contextmanager
def _transient_security_identifier(data: Any, ticker: str) -> Iterator[None]:
    """Temporarily declare the security identity as the ticker for the build.

    The qualification builder reads ``data.market.security_identifier`` directly
    and exposes no non-mutating identity argument; a broad builder refactor is out
    of scope. To avoid a persistent side effect on the shared valuation data, the
    identifier is set only when empty, and the original value is restored on exit
    (so the caller's data object is unchanged after the pilot returns). A
    pre-existing identifier is never overwritten.
    """
    market = getattr(data, "market", None)
    previous = getattr(market, "security_identifier", None) if market is not None else None
    set_it = market is not None and not previous
    if set_it:
        try:
            market.security_identifier = ticker
        except Exception:  # noqa: BLE001 - immutable data simply skips the binding
            set_it = False
    try:
        yield
    finally:
        if set_it:
            try:
                market.security_identifier = previous
            except Exception:  # noqa: BLE001 - best-effort restore
                pass


def run_sec_evidence_pilot(
    data: Any,
    *,
    ticker: Optional[str],
    cutoff: Any,
    ingest_fn: Optional[Callable[..., Any]] = None,
    bridge_fn: Optional[Callable[..., Any]] = None,
    build_fn: Optional[Callable[..., Any]] = None,
    cik_resolver: Optional[Callable[[str], Optional[str]]] = None,
    pilot: Optional[bool] = None,
    _test_seam: bool = False,
) -> SecPilotOutcome:
    """Run the annual SEC pilot for the configured ticker, else behave as today.

    For a non-pilot ticker (or when the pilot is disabled) this reproduces the
    existing behaviour exactly: ``build_qualification_context`` with no evidence,
    which returns ``UNAVAILABLE_NO_EVIDENCE``.

    Dependency-injection note: ``ingest_fn``/``bridge_fn``/``build_fn``/
    ``cik_resolver``/``pilot`` are **test-only seams**. Supplying any of them
    requires ``_test_seam=True`` and otherwise raises, so an accidental production
    caller cannot silently substitute fake ingestion/bridge/build/CIK behaviour.
    This is a clarity/defence-in-depth guard, **not** a security boundary: the sole
    production caller (``telegram_bot``) passes none of them and therefore always
    uses the real defaults (``ingest_sec_evidence`` / ``bridge_sec_evidence`` /
    ``build_qualification_context`` / ``_default_cik_resolver``). No environment
    variable or request parameter selects these functions.
    """
    _injected = any(
        x is not None for x in (ingest_fn, bridge_fn, build_fn, cik_resolver, pilot)
    )
    if _injected and not _test_seam:
        raise ValueError(
            "run_sec_evidence_pilot: dependency injection is test-only; "
            "production callers must use the real defaults "
            "(pass _test_seam=True in tests)"
        )

    from analysis.evidence_context_builder import build_qualification_context

    if build_fn is None:
        build_fn = build_qualification_context

    active = pilot_enabled() if pilot is None else bool(pilot)
    target = pilot_ticker()
    resolved_ticker = str(ticker or getattr(data, "ticker", None) or "").strip().upper()

    def _inactive(reason: str) -> SecPilotOutcome:
        ev = build_fn(data, ticker=ticker, cutoff=cutoff)
        return SecPilotOutcome(
            pilot=active,
            ticker=resolved_ticker or None,
            is_pilot_ticker=resolved_ticker == target,
            build_status=getattr(ev, "status", "UNAVAILABLE_NO_EVIDENCE"),
            reasons=(reason,),
            evidence=ev,
        )

    if not active:
        return _inactive("PILOT_DISABLED")
    if resolved_ticker != target:
        return _inactive("NOT_PILOT_TICKER")

    _using_real_ingest = ingest_fn is None
    if ingest_fn is None:
        from analysis.sec_evidence_ingestion import ingest_sec_evidence

        ingest_fn = ingest_sec_evidence
    if bridge_fn is None:
        from analysis.sec_evidence_bridge import bridge_sec_evidence

        bridge_fn = bridge_sec_evidence
    if cik_resolver is None:
        cik_resolver = _default_cik_resolver

    # Phase 1 — annual SEC ingestion through the controlled production path
    # (client=None builds the real SecEdgarClient; a caller fake is refused).
    # T210: the real production pilot MUST explicitly enable Tier-1 Submissions
    # verification. This is never env/request-controlled. Injected test ingestion
    # functions keep their existing signature (the flag is only passed on the real
    # default path).
    ingest_kwargs: Dict[str, Any] = {}
    if _using_real_ingest:
        ingest_kwargs["verify_submissions"] = True
    ingestion = ingest_fn(
        data, cutoff=cutoff, ticker=resolved_ticker, cik_resolver=cik_resolver,
        **ingest_kwargs,
    )
    ingestion_status = _value(ingestion, "status")

    if not getattr(ingestion, "reconciled", False):
        ev = build_fn(data, ticker=ticker, cutoff=cutoff)
        return SecPilotOutcome(
            pilot=True,
            ticker=resolved_ticker,
            is_pilot_ticker=True,
            build_status=getattr(ev, "status", "UNAVAILABLE_NO_EVIDENCE"),
            ingestion_status=ingestion_status,
            cik=getattr(ingestion, "cik", None),
            reasons=tuple(getattr(ingestion, "reasons", ()) or ()),
            evidence=ev,
            ingestion=ingestion,
        )

    # Phase 1 — bridge the accepted annual evidence (never mints qualification).
    bridge = bridge_fn(
        ingestion,
        cutoff=cutoff,
        expected_cik=getattr(ingestion, "cik", None),
        ticker=resolved_ticker,
        currency=_currency(data),
    )
    bridge_status = _value(bridge, "status")

    if not getattr(bridge, "evidence_ready", False):
        ev = build_fn(data, ticker=ticker, cutoff=cutoff)
        return SecPilotOutcome(
            pilot=True,
            ticker=resolved_ticker,
            is_pilot_ticker=True,
            build_status=getattr(ev, "status", "UNAVAILABLE_NO_EVIDENCE"),
            ingestion_status=ingestion_status,
            bridge_status=bridge_status,
            cik=getattr(bridge, "cik", None),
            reasons=tuple(getattr(bridge, "reasons", ()) or ())
            + tuple(getattr(bridge, "refusals", ()) or ()),
            evidence=ev,
            ingestion=ingestion,
            bridge=bridge,
        )

    # Phase 2 — feed the bridged observations to the qualification builder. The
    # builder still requires a valid production attestation, which does not exist,
    # so the result remains UNQUALIFIED (fail closed). The security identity is
    # declared only for the duration of the build and then restored, so the shared
    # valuation data is not mutated as a side effect.
    with _transient_security_identifier(data, resolved_ticker):
        ev = build_fn(
            data,
            ticker=ticker,
            cutoff=cutoff,
            observations=dict(getattr(bridge, "observations", {}) or {}),
            mappings=dict(getattr(bridge, "mappings", {}) or {}),
            target_cik=getattr(bridge, "cik", None),
            target_ticker=resolved_ticker,
        )
    return SecPilotOutcome(
        pilot=True,
        ticker=resolved_ticker,
        is_pilot_ticker=True,
        build_status=getattr(ev, "status", "REJECTED"),
        ingestion_status=ingestion_status,
        bridge_status=bridge_status,
        cik=getattr(bridge, "cik", None),
        reasons=tuple(getattr(ev, "reasons", ()) or ()),
        evidence=ev,
        ingestion=ingestion,
        bridge=bridge,
    )


def status_line(outcome: Optional[SecPilotOutcome]) -> Optional[str]:
    """A short, honest status line for the report (never claims QUALIFIED)."""
    if outcome is None or not outcome.pilot or not outcome.is_pilot_ticker:
        return None
    ing = outcome.ingestion_status
    br = outcome.bridge_status
    if ing is None or ing == "CUTOFF_INVALID":
        return "🔒 SEC 年度证据：采集不可用（保持 UNQUALIFIED）"
    if ing != "EVIDENCE_READY_UNQUALIFIED":
        return f"🔒 SEC 年度证据：采集未通过（{ing}，保持 UNQUALIFIED）"
    if br != "EVIDENCE_BRIDGED_UNQUALIFIED":
        return f"🔒 SEC 年度证据：桥接未通过（{br}，保持 UNQUALIFIED）"
    # Bridged but still unqualified: no production attestation + missing TTM/share.
    reason = ",".join(outcome.reasons) or "NO_ATTESTATION"
    return (
        "🔒 SEC 年度证据：已桥接但未取得资格"
        f"（{reason}；需生产签名与季度/TTM/股数证据，保持 UNQUALIFIED）"
    )


def error_status_line(exc_name: Optional[str]) -> Optional[str]:
    """A non-sensitive status line for a pilot exception (never claims success).

    Only the exception *class name* is surfaced — no message, response body or
    transport detail — and the line explicitly states the result stays UNQUALIFIED
    so a failed pilot can never read as a successful bridge.
    """
    if not exc_name:
        return None
    return f"🔒 SEC 年度证据：采集异常（{exc_name}，保持 UNQUALIFIED）"


__all__ = [
    "DEFAULT_PILOT_TICKER",
    "PILOT_ENV",
    "PILOT_TICKER_ENV",
    "SecPilotOutcome",
    "error_status_line",
    "pilot_enabled",
    "pilot_ticker",
    "run_sec_evidence_pilot",
    "status_line",
]
