"""T47 — independent SEC evidence ingestion (RA-2).

Why this module exists
----------------------
T40/T42 recorded RA-2: the annual/balance-sheet reconciliation is only meaningful
if the context's SEC facts come from **SEC**, not from the provider snapshot the
forecast reads. T41–T46 built the qualification *architecture* (M2/M3/M4
authorization, debt/cash concept selection, signed debt validation) but the
actual ticker→CIK→filing→fact fetch was never wired into production. Every
"verified" fact so far was a caller-supplied observation.

This module is the missing independent fetch: it obtains the issuer's
``companyfacts`` payload from the real SEC client (``SecEdgarClient``), extracts
filing-dated observations with the real M1/M2 extractor
(``data.filing_facts.extract_facts``), selects the latest annual fact per
canonical metric using the single concept→metric table
(``analysis.metric_reconciliation.concept_metric``), and reconciles each material
provider value against those SEC facts using the existing reconcilers.

What it deliberately does NOT do
--------------------------------
* It never reads provider values *into* the evidence. The provider snapshot is
  only the thing being *checked*.
* It does not fabricate an attestation. Binding the observations into a
  ``ValuationEvidenceContext`` additionally requires a production M3 concept
  composer and a provisioned production signer (RA-4). Neither exists yet, so the
  result is explicitly ``EVIDENCE_READY_UNQUALIFIED`` — never ``QUALIFIED``.
* It reconciles the provider's **annual history** (the six drivers the forecast
  consumes) only. The TTM material and balance-sheet reconcilers are anchored to
  the TTM snapshot period and are run by ``build_qualification_context`` when a
  TTM fact is present; they are not run here on annual facts (a period mismatch
  by construction). TTM/balance-sheet SEC extraction is a documented follow-up.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from types import SimpleNamespace
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from config import get_logger
from analysis.metric_reconciliation import (
    CanonicalMetric,
    DEBT_FAMILY_METRIC,
    concept_metric,
)
from data.filing_facts import FilingFactObservation, extract_facts

log = get_logger("analysis.sec_evidence_ingestion")

#: The metrics the projection's core drivers depend on. A missing material
#: metric is a refusal, not a silent pass.
MATERIAL_INPUTS: Tuple[CanonicalMetric, ...] = (
    CanonicalMetric.REVENUE,
    CanonicalMetric.OPERATING_INCOME,
    CanonicalMetric.DEPRECIATION_AMORTIZATION,
    CanonicalMetric.INCOME_TAX,
    CanonicalMetric.CAPEX,
)

#: Annual forms whose duration facts may seed the annual history.
_ANNUAL_FORM_PREFIXES = ("10-K", "20-F")
_MIN_ANNUAL_DAYS = 300
_MAX_ANNUAL_DAYS = 400


class SecIngestionStatus(str, Enum):
    #: SEC facts fetched, extracted, selected and reconciled; awaiting the
    #: production M3 mapping composer + signer to become a qualified context.
    EVIDENCE_READY_UNQUALIFIED = "EVIDENCE_READY_UNQUALIFIED"
    #: No CIK could be resolved for the issuer.
    CIK_UNRESOLVED = "CIK_UNRESOLVED"
    #: A CIK was supplied but conflicts with the valuation data's issuer.
    CIK_MISMATCH = "CIK_MISMATCH"
    #: The SEC client did not return a usable companyfacts payload.
    SEC_FETCH_FAILED = "SEC_FETCH_FAILED"
    #: The payload yielded no admissible annual facts.
    NO_ANNUAL_FACTS = "NO_ANNUAL_FACTS"
    #: A material annual metric (revenue / operating income / D&A / tax / capex)
    #: is absent from the SEC evidence.
    INCOMPLETE_ANNUAL_FACTS = "INCOMPLETE_ANNUAL_FACTS"
    #: Provider values could not be reconciled against the SEC evidence.
    RECONCILIATION_REFUSED = "RECONCILIATION_REFUSED"
    #: The client is not a real SEC client, so the evidence is not independent.
    SOURCE_NOT_INDEPENDENT = "SOURCE_NOT_INDEPENDENT"
    #: T61: the valuation cutoff is missing, naive, or malformed. A tz-aware
    #: cutoff is mandatory so the availability gate can never be skipped.
    CUTOFF_INVALID = "CUTOFF_INVALID"
    #: T202: a Company Facts observation could not be bound to SEC Submissions
    #: metadata (Tier 1). Fail-closed: the evidence is not independent filing
    #: evidence; no qualification is possible.
    SUBMISSIONS_BINDING_FAILED = "SUBMISSIONS_BINDING_FAILED"


@dataclass(frozen=True)
class SecIngestionResult:
    status: SecIngestionStatus
    cik: Optional[str] = None
    accession: Optional[str] = None
    payload_sha256: Optional[str] = None
    source_id: Optional[str] = None
    #: canonical metric value -> the selected latest annual FilingFactObservation.
    observations: Mapping[str, Any] = field(default_factory=dict)
    #: all annual observations (metric value -> tuple of observations).
    annual_observations: Mapping[str, Tuple[Any, ...]] = field(default_factory=dict)
    #: material / annual / balance-sheet reconciliation reports (as dicts).
    reconciliation: Mapping[str, Any] = field(default_factory=dict)
    reasons: Tuple[str, ...] = ()
    signer_status: Optional[str] = None
    independent: bool = False
    #: T59: M3 composer debt-selection outcome (None = no debt facts present).
    debt_selection_ok: Optional[bool] = None
    #: T59: M3 composer refusal codes (unknown/ambiguous/non-annual/debt/...).
    composition_refusals: Tuple[str, ...] = ()
    #: T64: the M3 composition (accepted observations + mapping decisions) that
    #: produced this result. Exposed for the offline evidence bridge only; the
    #: bridge never mints qualification authority from it.
    composition: Optional[Any] = None
    #: T66: opaque production provenance capability, minted ONLY by the controlled
    #: ingestion path. Never serialised; the bridge verifies it before trusting the
    #: result. Not derived from the public ``independent`` boolean.
    provenance: Optional[Any] = None
    #: T202: Tier-1 Submissions accession binding (filing-metadata only). Set on
    #: the production path; ``None`` when the binder did not run (e.g. a
    #: caller-injected, non-independent client).
    submissions_binding: Optional[Any] = None

    @property
    def reconciled(self) -> bool:
        return self.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED

    @property
    def qualified(self) -> bool:
        # Ingestion alone never qualifies a valuation: M3 mapping composition
        # and a provisioned production signer are required first (RA-4).
        return False

    def as_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status.value,
            "cik": self.cik,
            "accession": self.accession,
            "payload_sha256": self.payload_sha256,
            "source_id": self.source_id,
            "observations": sorted(self.observations),
            "annual_metrics": {k: len(v) for k, v in self.annual_observations.items()},
            "reconciliation": dict(self.reconciliation),
            "reasons": list(self.reasons),
            "signer_status": self.signer_status,
            "independent": self.independent,
            "debt_selection_ok": self.debt_selection_ok,
            "composition_refusals": list(self.composition_refusals),
            "composition_present": self.composition is not None,
            "provenance_present": self.provenance is not None,
            "qualified": self.qualified,
        }


#: T66: per-process private salt for the ingestion provenance seal. Never
#: serialised and never part of the public result contract, so an ordinary caller
#: cannot recompute a sealed digest through the public API.
_PROVENANCE_SALT = secrets.token_bytes(16)
_PROVENANCE_MARKER = object()


def _composition_digest(composition: Any) -> Optional[str]:
    """Tamper-evident digest of the exact M3 composition content (or None).

    Covers the numeric fact values as well as their provenance, because
    ``CompositionResult.as_dict`` omits the values — a value-mutated observation
    must change the digest.
    """
    if composition is None:
        return None
    payload = {
        "accepted": [
            {
                "metric": getattr(o.metric, "value", o.metric),
                "concept": o.concept,
                "unit": o.unit,
                "period_end": o.period_end.isoformat(),
                "accession": o.accession_number,
                "cik": o.cik,
                "value": o.fact.value,
                "provenance": o.fact.provenance.as_dict(),
                "decision_fingerprint": (
                    o.decision.fingerprint() if getattr(o, "decision", None) is not None else None
                ),
                # Share-observation fields (None for financial metrics). Dimensions
                # and period_start are already covered via ``provenance.as_dict()``;
                # these are the observation-level fields not carried by provenance.
                "availability": (
                    o.availability.isoformat()
                    if getattr(o, "availability", None) is not None
                    else None
                ),
                "caliber": getattr(o, "caliber", None),
                "scope": getattr(o, "scope", None),
                "target_ticker": getattr(o, "target_ticker", None),
                "target_share_class": getattr(o, "target_share_class", None),
            }
            for o in composition.accepted
        ],
        "annual": {
            metric: [
                {"value": f.value, "provenance": f.provenance.as_dict()}
                for f in facts
            ]
            for metric, facts in composition.annual.items()
        },
        "refusals": [r.as_dict() for r in composition.refusals],
        "debt_selection_ok": composition.debt_selection_ok,
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")
    return hashlib.sha256(_PROVENANCE_SALT + encoded).hexdigest()


@dataclass(frozen=True)
class _EvidenceProvenance:
    """Opaque capability minted ONLY by the controlled production ingestion path.

    The bridge verifies it before accepting an ingestion result. It is NOT derived
    from the public ``independent`` boolean and is not serialisable, so a caller who
    constructs or mutates a ``SecIngestionResult`` cannot obtain a valid one through
    the public API. Python private state is not cryptographic security; the exact
    trust boundary is documented in the T66 report.
    """

    composition_digest: Optional[str]
    cik: Optional[str]
    accession: Optional[str]
    payload_sha256: Optional[str]
    status: SecIngestionStatus
    independent: bool
    marker: object = field(default_factory=lambda: _PROVENANCE_MARKER)

    def verify(
        self,
        composition: Any,
        *,
        cik: Optional[str],
        accession: Optional[str],
        payload_sha256: Optional[str],
    ) -> bool:
        if self.marker is not _PROVENANCE_MARKER:
            return False
        if self.status is not SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED:
            return False
        if self.independent is not True:
            return False
        if composition is None:
            return False
        if self.composition_digest != _composition_digest(composition):
            return False
        return (self.cik, self.accession, self.payload_sha256) == (
            cik,
            accession,
            payload_sha256,
        )

    def __reduce__(self) -> Any:
        # Never serialise production provenance: a deserialised object must not
        # recreate the capability.
        raise TypeError("EvidenceProvenance is not serialisable")


def verify_production_provenance(result: Any) -> bool:
    """True only for a genuine, unmutated production ingestion result.

    Returns ``False`` for caller-created results, copied/mutated compositions and
    serialised/reconstructed results (which carry no provenance).
    """
    prov = getattr(result, "provenance", None)
    if not isinstance(prov, _EvidenceProvenance):
        return False
    return prov.verify(
        getattr(result, "composition", None),
        cik=getattr(result, "cik", None),
        accession=getattr(result, "accession", None),
        payload_sha256=getattr(result, "payload_sha256", None),
    )


def _normalise_cik(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text or not text.isdigit():
        return None
    return text.lstrip("0") or "0"


def _annual_duration_ok(prov: Any) -> bool:
    start = getattr(prov, "period_start", None)
    end = getattr(prov, "period_end", None)
    if not isinstance(start, date) or not isinstance(end, date):
        return False
    days = (end - start).days
    return _MIN_ANNUAL_DAYS <= days <= _MAX_ANNUAL_DAYS


def _is_annual(obs: FilingFactObservation) -> bool:
    prov = obs.provenance
    form = str(getattr(prov, "form", "") or "")
    if not form.startswith(_ANNUAL_FORM_PREFIXES):
        return False
    return _annual_duration_ok(prov)


def _select_annual(observations: Tuple[FilingFactObservation, ...]) -> Dict[str, Tuple[Any, ...]]:
    """LEGACY direct concept->metric grouping (newest first).

    NOT used by production :func:`ingest_sec_evidence` — the production annual
    metrics are composed through the T55/T57 M3 composer
    (``sec_concept_mapping_composer.compose_metric_observations``). This helper is
    retained only for backward compatibility with existing callers/tests and must
    never be mistaken for independently verified production SEC evidence.

    Unrecognised concepts are dropped (they cannot verify any metric); they are
    recorded by the caller via ``concept_metric`` returning ``None``.
    """
    grouped: Dict[str, list] = {}
    for obs in observations:
        metric = concept_metric(obs.concept)
        if metric is None or not _is_annual(obs):
            continue
        grouped.setdefault(metric.value, []).append(obs)
    out: Dict[str, Tuple[Any, ...]] = {}
    for metric_value, items in grouped.items():
        # Reject a period that carries two distinct facts for one metric: that is
        # an ambiguity, not a choice the engine may make silently.
        by_period: Dict[date, list] = {}
        for obs in items:
            by_period.setdefault(obs.provenance.period_end, []).append(obs)
        for period, same in by_period.items():
            if len({round(float(o.value), 6) for o in same}) > 1:
                log.warning(
                    "ambiguous annual facts for %s @ %s (%d values); excluding period",
                    metric_value, period, len(same),
                )
                by_period.pop(period)
                break
        kept = [lst[0] for lst in by_period.values()]
        kept.sort(key=lambda o: o.provenance.period_end, reverse=True)
        out[metric_value] = tuple(kept)
    return out


def _reconciliation_context(
    annual: Mapping[str, Tuple[Any, ...]],
    data: Any,
) -> SimpleNamespace:
    """Build the lightweight context the annual-history reconciler reads."""
    facts: Dict[str, Any] = {}
    for metric_value, items in annual.items():
        if not items:
            continue
        # Annual-history reconciliation looks up facts by annual:<metric>:<period>.
        for obs in items:
            period = obs.provenance.period_end.isoformat()
            facts[f"annual:{metric_value}:{period}"] = obs
    return SimpleNamespace(facts=facts, derived={}, source_records={})


#: T195: the balance-sheet (instant) canonical metrics the EV→equity bridge
#: consumes via ``reconcile_balance_sheet_for_context``. Only these are emitted
#: as ``balance_sheet:`` context facts; no new concepts/semantics are added.
BALANCE_SHEET_CONTEXT_METRICS: Tuple[CanonicalMetric, ...] = (
    CanonicalMetric.CASH_AND_EQUIVALENTS,
    CanonicalMetric.SHORT_TERM_INVESTMENTS,
    CanonicalMetric.FINANCE_LEASE_LIABILITY,
    *tuple(DEBT_FAMILY_METRIC.values()),
)


def _fact_identity(prov: Any, fact: Any) -> Any:
    """T197: the complete observation identity (complete value equality).

    Returns the whole ``FilingFactObservation`` so the dedup check compares two
    observations with full dataclass value equality. ``SecProvenance`` and
    ``FilingFactObservation`` are frozen dataclasses with default ``eq=True`` and
    no ``compare=False`` fields, so equality covers every ``SecProvenance`` field
    (cik, accession_number, form, filed, period_end, concept, unit,
    source_evidence_id, source_sha256, taxonomy, fiscal_year, fiscal_period,
    period_start, frame, dimensions) plus ``value`` / ``availability`` /
    ``availability_policy``. Independently constructed but exactly equal immutable
    observations compare equal; any single-field difference compares unequal.
    """
    return fact


def _balance_sheet_context_facts(composition: Any) -> Tuple[Dict[str, Any], bool]:
    """T195/T196: emit ``balance_sheet:<metric>:<period>`` keys from the M3 composition.

    Narrow, fail-closed producer. Only *accepted* :class:`ComposedObservation`s
    whose metric is a supported balance-sheet metric are emitted, each carrying
    its original :class:`FilingFactObservation` provenance (cik / accession /
    form / period_end / availability / unit / source hash) **unmodified**. The
    values are never reconstructed from caller inputs, zero-filled, summed across
    accessions, or period-substituted. The T183/T185/T188/T191/T193 selector runs
    downstream on these facts; this producer grants no SOLVED/QUALIFIED authority.

    T196: the output key omits accession identity, so two distinct observations
    that share ``(metric, period_end)`` would silently overwrite one another
    before the single-accession selector sees them. Instead, on any such key
    collision (two *distinct* source observations), emit **no** balance-sheet
    facts and return ``collision=True`` so the caller refuses fail-closed. An
    exact duplicate (identical provenance + value) is deduplicated, not a
    collision. Returns ``(facts, collision)``.
    """
    facts: Dict[str, Any] = {}
    identities: Dict[str, Any] = {}
    if composition is None:
        return facts, False
    from data.filing_facts import AmendmentRole, classify_form  # lazy: no cycle

    supported = frozenset(BALANCE_SHEET_CONTEXT_METRICS)
    for composed in getattr(composition, "accepted", ()) or ():
        metric = getattr(composed, "metric", None)
        fact = getattr(composed, "fact", None)
        if metric not in supported or fact is None:
            continue
        prov = getattr(fact, "provenance", None)
        period = getattr(prov, "period_end", None)
        if period is None:
            continue
        # Never select an amendment/unknown role: only a positively-ORIGINAL form
        # is emitted (T188 also re-checks downstream — defence in depth).
        if classify_form(getattr(prov, "form", None)) is not AmendmentRole.ORIGINAL:
            continue
        key = f"balance_sheet:{metric.value}:{period.isoformat()}"
        identity = _fact_identity(prov, fact)
        if key in facts:
            if identities[key] == identity:
                continue  # exact same observation -> dedupe (not a collision)
            return {}, True  # distinct observations collide -> refuse all
        facts[key] = fact
        identities[key] = identity
    return facts, False


def _report_ok(report: Any) -> bool:
    ok = getattr(report, "ok", None)
    if callable(ok):
        return bool(ok())
    return bool(ok)


def _normalise_cutoff(cutoff: Any) -> Optional[datetime]:
    """Return a UTC-normalised, timezone-aware cutoff, or ``None`` if invalid.

    T61 (LOW-1): the valuation cutoff is mandatory and must be timezone-aware.
    A ``None``, naive, or non-``datetime`` cutoff returns ``None`` so the caller
    refuses with ``CUTOFF_INVALID`` instead of silently skipping the availability
    gate.
    """
    if not isinstance(cutoff, datetime) or cutoff.tzinfo is None:
        return None
    return cutoff.astimezone(timezone.utc)


def ingest_sec_evidence(
    data: Any,
    *,
    cutoff: Any,
    client: Any = None,
    cik: Optional[str] = None,
    ticker: Optional[str] = None,
    cik_resolver: Optional[Callable[[str], Optional[str]]] = None,
    require_real_client: bool = True,
    verify_submissions: bool = False,
) -> SecIngestionResult:
    """Fetch, extract, select and reconcile the issuer's SEC facts (RA-2).

    Trust boundary (T61): source independence is established **only** by the
    controlled production construction path. When ``client`` is ``None`` the
    ingestion builds its own :class:`data.sec_edgar_client.SecEdgarClient` with
    the production User-Agent (real transport, official endpoint) and marks the
    result ``independent=True``. A caller-supplied ``client`` (a test seam) is
    never production-independent: the result is ``independent=False``. A
    non-``SecEdgarClient`` object is refused with ``SOURCE_NOT_INDEPENDENT``.

    The ``cutoff`` is mandatory and must be timezone-aware (T61, LOW-1): a
    ``None`` / naive / malformed cutoff is refused with ``CUTOFF_INVALID`` so the
    availability gate is never silently skipped.

    Limitation: this prevents ordinary client/transport substitution through the
    production API. It does **not** defend against runtime tampering inside the
    Python process (e.g. class-level monkeypatching of the production client's
    internals or of the module endpoint constant).
    """
    from analysis.production_signer import production_signer_status

    signer_status = production_signer_status().value

    # T61 (LOW-1): a tz-aware cutoff is mandatory; never skip the gate.
    cutoff_utc = _normalise_cutoff(cutoff)
    if cutoff_utc is None:
        return SecIngestionResult(
            status=SecIngestionStatus.CUTOFF_INVALID,
            reasons=("CUTOFF_INVALID",),
            signer_status=signer_status,
        )

    # T61: establish source independence only through the controlled production
    # construction path. A caller-supplied client (test seam) is never
    # production-independent.
    if client is None:
        try:
            from data.sec_edgar_client import build_production_sec_client

            # Production UA from env, real transport, env-resolved TLS profile.
            # A missing/invalid CONTROLLED configuration raises here and becomes
            # an explicit refusal below -- never an ambient-trust fallback.
            client = build_production_sec_client()
        except Exception as exc:  # noqa: BLE001 - a failed construction is a refusal
            return SecIngestionResult(
                status=SecIngestionStatus.SOURCE_NOT_INDEPENDENT,
                reasons=(f"SEC_CLIENT_UNAVAILABLE:{type(exc).__name__}",),
                signer_status=signer_status,
            )
        from data.sec_edgar_client import AUTHORITY_PRODUCTION, client_authority

        if client_authority(client) != AUTHORITY_PRODUCTION:
            return SecIngestionResult(
                status=SecIngestionStatus.SOURCE_NOT_INDEPENDENT,
                reasons=("SEC_CLIENT_UNAUTHORIZED",),
                signer_status=signer_status,
            )
        independent = True
    else:
        # T356: an arbitrary caller client must not issue SEC requests through
        # this production-facing function. Test-only clients are accepted only
        # inside the explicit test seam, and even then remain non-independent.
        from data.sec_edgar_client import (
            AUTHORITY_PRODUCTION,
            AUTHORITY_TEST,
            client_authority,
            sec_test_seam_active,
        )

        authority = client_authority(client)
        if (
            authority not in (AUTHORITY_PRODUCTION, AUTHORITY_TEST)
            and not sec_test_seam_active()
            and not verify_submissions
        ):
            return SecIngestionResult(
                status=SecIngestionStatus.SOURCE_NOT_INDEPENDENT,
                reasons=("CLIENT_REQUIRES_TEST_SEAM",),
                signer_status=signer_status,
            )
        if require_real_client:
            try:
                from data.sec_edgar_client import SecEdgarClient

                if not isinstance(client, SecEdgarClient):
                    return SecIngestionResult(
                        status=SecIngestionStatus.SOURCE_NOT_INDEPENDENT,
                        reasons=("CLIENT_NOT_SEC_EDGAR",),
                        signer_status=signer_status,
                    )
            except Exception as exc:  # noqa: BLE001 - a missing client type is a refusal
                return SecIngestionResult(
                    status=SecIngestionStatus.SOURCE_NOT_INDEPENDENT,
                    reasons=(f"SEC_CLIENT_UNAVAILABLE:{type(exc).__name__}",),
                    signer_status=signer_status,
                )
        # Caller/test-supplied client: reconciliation input only, never proof of
        # independent SEC provenance.
        independent = False

    # T210/T211: Submissions verification requires the controlled production-
    # independent client. ``independent`` is True ONLY for the internally
    # constructed ``client=None`` path. A caller-injected client — even an actual
    # SecEdgarClient with an injected transport — is NOT production-independent
    # and must fail closed HERE, before any Company Facts or Submissions network
    # fetch. The real-client type check remains as an additional guard.
    if verify_submissions:
        if not independent:
            return SecIngestionResult(
                status=SecIngestionStatus.SOURCE_NOT_INDEPENDENT,
                reasons=("SUBMISSIONS_VERIFICATION_REQUIRES_PRODUCTION_INDEPENDENCE",),
                signer_status=signer_status,
            )
        try:
            from data.sec_edgar_client import SecEdgarClient as _SecEdgarClient

            if not isinstance(client, _SecEdgarClient):
                return SecIngestionResult(
                    status=SecIngestionStatus.SOURCE_NOT_INDEPENDENT,
                    reasons=("SUBMISSIONS_VERIFICATION_REQUIRES_REAL_CLIENT",),
                    signer_status=signer_status,
                )
        except Exception as exc:  # noqa: BLE001 - a missing client type is a refusal
            return SecIngestionResult(
                status=SecIngestionStatus.SOURCE_NOT_INDEPENDENT,
                reasons=(f"SEC_CLIENT_UNAVAILABLE:{type(exc).__name__}",),
                signer_status=signer_status,
            )

    # Resolve the issuer CIK. A caller CIK that conflicts with the data is a
    # refusal: evidence must be bound to the issuer being valued.
    data_cik = _normalise_cik(getattr(data, "cik", None))
    target_cik = _normalise_cik(cik)
    if target_cik is None and data_cik is not None:
        target_cik = data_cik
    if target_cik is None and ticker and cik_resolver is not None:
        try:
            target_cik = _normalise_cik(cik_resolver(ticker))
        except Exception:  # noqa: BLE001 - a resolver failure is "unresolved"
            target_cik = None
    if target_cik is None:
        return SecIngestionResult(
            status=SecIngestionStatus.CIK_UNRESOLVED,
            reasons=("NO_CIK",),
            signer_status=signer_status,
        )
    if data_cik is not None and data_cik != target_cik:
        return SecIngestionResult(
            status=SecIngestionStatus.CIK_MISMATCH,
            cik=target_cik,
            reasons=("CIK_CONFLICT",),
            signer_status=signer_status,
        )

    # Fetch independently from SEC.
    outcome = client.fetch_companyfacts(target_cik)
    if not getattr(outcome, "ok", False):
        return SecIngestionResult(
            status=SecIngestionStatus.SEC_FETCH_FAILED,
            cik=target_cik,
            reasons=(f"SEC_STATUS:{getattr(getattr(outcome, 'status', None), 'value', 'UNKNOWN')}",),
            signer_status=signer_status,
        )
    try:
        payload = outcome.json()
    except Exception as exc:  # noqa: BLE001 - an unparsable payload is a refusal
        return SecIngestionResult(
            status=SecIngestionStatus.SEC_FETCH_FAILED,
            cik=target_cik,
            reasons=(f"SEC_PAYLOAD_UNPARSABLE:{type(exc).__name__}",),
            signer_status=signer_status,
        )

    extraction = extract_facts(
        payload,
        source_evidence_id=str(getattr(outcome, "source_id", "") or ""),
        source_sha256=str(getattr(outcome, "sha256", "") or ""),
        expected_cik=target_cik,
    )
    if not extraction.observations:
        return SecIngestionResult(
            status=SecIngestionStatus.NO_ANNUAL_FACTS,
            cik=target_cik,
            payload_sha256=getattr(outcome, "sha256", None),
            source_id=getattr(outcome, "source_id", None),
            reasons=("NO_ADMISSIBLE_FACTS",) + tuple(extraction.refused_codes()),
            signer_status=signer_status,
            independent=independent,
        )

    # T59: filing availability / cutoff gate. A fact whose conservative
    # availability instant is after the valuation cutoff is not yet public and
    # cannot be evidence. Drop it (recorded) — never silently; a material drop
    # surfaces as INCOMPLETE below. ``extract_facts`` already validated each
    # fact's availability consistency (``obs.issues()``); this adds the
    # cutoff comparison the ingestion boundary is responsible for.
    observations_for_composition = extraction.observations
    cutoff_refusals: Tuple[str, ...] = ()
    kept = []
    dropped = 0
    for obs in extraction.observations:
        avail = getattr(obs, "availability", None)
        if (
            isinstance(avail, datetime)
            and avail.tzinfo is not None
            and avail.astimezone(timezone.utc) <= cutoff_utc
        ):
            kept.append(obs)
        else:
            dropped += 1
    observations_for_composition = tuple(kept)
    if dropped:
        cutoff_refusals = (f"NOT_AVAILABLE_AT_CUTOFF:{dropped}",)
    if not observations_for_composition:
        return SecIngestionResult(
            status=SecIngestionStatus.NO_ANNUAL_FACTS,
            cik=target_cik,
            payload_sha256=getattr(outcome, "sha256", None),
            source_id=getattr(outcome, "source_id", None),
            reasons=("NO_AVAILABLE_FACTS_AT_CUTOFF",) + cutoff_refusals,
            signer_status=signer_status,
            independent=independent,
        )

    # T210: Tier-1 Submissions binding. Runs on the complete cutoff-filtered
    # observation set (the exact set that can flow into M3 composition, annual
    # history, balance-sheet context facts and the bridge) via the SAME controlled
    # client that fetched Company Facts — never a second client. Fail-closed: any
    # acquisition/parse/binding failure refuses the whole bundle; no provenance is
    # minted and the result is never EVIDENCE_READY. Tier-1 is filing-metadata
    # association only (it does not authenticate the underlying fact).
    submissions_binding: Optional[Any] = None
    if verify_submissions:
        from analysis.submissions_accession_binder import bind_observations

        try:
            submissions_binding = bind_observations(
                client, target_cik, observations_for_composition
            )
        except Exception as exc:  # noqa: BLE001 - a binder error is a refusal
            return SecIngestionResult(
                status=SecIngestionStatus.SUBMISSIONS_BINDING_FAILED,
                cik=target_cik,
                payload_sha256=getattr(outcome, "sha256", None),
                source_id=getattr(outcome, "source_id", None),
                reasons=(f"SUBMISSIONS_BINDING_ERROR:{type(exc).__name__}",),
                signer_status=signer_status,
                independent=independent,
            )
        if not getattr(submissions_binding, "ok", False):
            return SecIngestionResult(
                status=SecIngestionStatus.SUBMISSIONS_BINDING_FAILED,
                cik=target_cik,
                payload_sha256=getattr(outcome, "sha256", None),
                source_id=getattr(outcome, "source_id", None),
                reasons=tuple(getattr(submissions_binding, "reasons", ()) or ())
                or ("SUBMISSIONS_BINDING_REFUSED",),
                signer_status=signer_status,
                independent=independent,
                submissions_binding=submissions_binding,
            )

    # T59: production annual metrics MUST pass through the T55/T57 M3 composer.
    # The direct concept->metric grouping (``_select_annual``) is no longer on
    # this path. Only observations extracted from the independently fetched
    # payload are composed; the composer maps/validates them and its refusals are
    # preserved (never a silent skip of an unknown/ambiguous concept).
    from analysis.sec_concept_mapping_composer import compose_metric_observations

    composition = compose_metric_observations(observations_for_composition)
    annual = composition.annual
    composition_refusals = tuple(composition.refusal_codes()) + cutoff_refusals
    debt_selection_ok = composition.debt_selection_ok
    missing = [m.value for m in MATERIAL_INPUTS if not annual.get(m.value)]
    if not annual:
        _bs_facts, _bs_collision = _balance_sheet_context_facts(composition)
        return SecIngestionResult(
            status=SecIngestionStatus.NO_ANNUAL_FACTS,
            cik=target_cik,
            payload_sha256=getattr(outcome, "sha256", None),
            source_id=getattr(outcome, "source_id", None),
            reasons=("NO_ANNUAL_DURATION_FACTS",) + tuple(composition_refusals)
            + (("BALANCE_SHEET_FACT_KEY_COLLISION",) if _bs_collision else ()),
            observations=_bs_facts,
            signer_status=signer_status,
            independent=independent,
            debt_selection_ok=debt_selection_ok,
            composition_refusals=tuple(composition_refusals),
            composition=composition,
            submissions_binding=submissions_binding,
        )
    if missing:
        _bs_facts, _bs_collision = _balance_sheet_context_facts(composition)
        return SecIngestionResult(
            status=SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS,
            cik=target_cik,
            payload_sha256=getattr(outcome, "sha256", None),
            source_id=getattr(outcome, "source_id", None),
            observations={
                **{k: v[0] for k, v in annual.items() if v},
                **_bs_facts,
            },
            annual_observations=annual,
            reasons=tuple(f"MISSING_MATERIAL:{name}" for name in missing)
            + tuple(composition_refusals)
            + (("BALANCE_SHEET_FACT_KEY_COLLISION",) if _bs_collision else ()),
            signer_status=signer_status,
            independent=independent,
            debt_selection_ok=debt_selection_ok,
            composition_refusals=tuple(composition_refusals),
            composition=composition,
            submissions_binding=submissions_binding,
        )

    # Reconcile the provider's ANNUAL history (the six drivers the forecast
    # consumes) against the independently fetched SEC annual facts. The TTM
    # material and balance-sheet reconcilers are anchored to the TTM snapshot
    # period and are exercised by ``build_qualification_context`` when a TTM fact
    # is present; feeding them annual facts here would be a period mismatch by
    # construction, so they are intentionally not run on annual data.
    ctx = _reconciliation_context(annual, data)
    from analysis.evidence_context_builder import reconcile_annual_history_for_context

    reports: Dict[str, Any] = {}
    refusal_reasons: list = []
    try:
        report = reconcile_annual_history_for_context(data, ctx)
    except Exception as exc:  # noqa: BLE001 - a reconciliation error is a refusal
        reports["annual"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        refusal_reasons.append("ANNUAL_ERROR")
    else:
        ok = _report_ok(report)
        reports["annual"] = {"ok": ok, "report": report}
        if not ok:
            refusal_reasons.append("ANNUAL_NOT_RECONCILED")

    # T59: a debt-family refusal (T43/T45 overlap or T57 negative/non-finite
    # component) is fail-closed — the evidence is never reported "ready".
    if debt_selection_ok is False:
        refusal_reasons.append("DEBT_SELECTION_REFUSED")

    _bs_facts, _bs_collision = _balance_sheet_context_facts(composition)
    if _bs_collision:
        # T196: a producer key collision is fail-closed — no balance-sheet facts
        # are emitted and the ingestion refuses (RECONCILIATION_REFUSED). Annual
        # observations remain in ``base``/``annual_observations`` for inspection.
        refusal_reasons.append("BALANCE_SHEET_FACT_KEY_COLLISION")
    latest = {
        **{k: v[0] for k, v in annual.items() if v},
        **_bs_facts,
    }

    accession = next(
        (getattr(o.provenance, "accession_number", None) for o in latest.values()),
        None,
    )
    base = dict(
        cik=target_cik,
        accession=accession,
        payload_sha256=getattr(outcome, "sha256", None),
        source_id=getattr(outcome, "source_id", None),
        observations=latest,
        annual_observations=annual,
        reconciliation=reports,
        signer_status=signer_status,
        independent=independent,
        debt_selection_ok=debt_selection_ok,
        composition_refusals=tuple(composition_refusals),
        composition=composition,
        submissions_binding=submissions_binding,
    )
    if refusal_reasons:
        return SecIngestionResult(
            status=SecIngestionStatus.RECONCILIATION_REFUSED,
            reasons=tuple(refusal_reasons),
            **base,
        )
    provenance = _EvidenceProvenance(
        composition_digest=_composition_digest(composition),
        cik=target_cik,
        accession=accession,
        payload_sha256=getattr(outcome, "sha256", None),
        status=SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED,
        independent=independent,
    )
    return SecIngestionResult(
        status=SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED,
        reasons=(
            "M3_MAPPING_COMPOSED",
            "AWAITING_PRODUCTION_SIGNER",
        ),
        provenance=provenance,
        **base,
    )


__all__ = [
    "MATERIAL_INPUTS",
    "SecIngestionResult",
    "SecIngestionStatus",
    "ingest_sec_evidence",
    "verify_production_provenance",
]
