"""D1 — share-specific Evidence provenance bridge (Phase C → T93 ShareCount Evidence).

A genuine Phase C ``ShareFact`` (carrying a verified ``ComposedShareProvenance``) is
bridged to an Evidence-layer ``BridgedShareFactProvenance`` that
``build_share_count_evidence`` can verify. This is **additive**: it does not change
``ShareFactProvenance`` semantics, does not repurpose the financial T66 path, and does
not make valuation qualification available.

Trust lifecycle (three distinct states):
  A. Phase C source-origin provenance (``ComposedShareProvenance``) — verified here.
  B. Evidence-layer provenance (``BridgedShareFactProvenance``) — minted only after A.
  C. Evidence qualification (``ShareCountEvidence.qualified``) — the existing T93 gate.

Governing rule: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Optional

from analysis.share_fact_producer import (
    ComposedShareProvenance,
    _norm_cik,
    trusted_share_provenance,
)

__all__ = ["BridgedShareFactProvenance", "bridge_share_fact"]

#: The one valid bridged-provenance marker. Never a dataclass default.
_BRIDGED_MARKER = object()


def _as_instant(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else None
    if value in (None, ""):
        return None
    try:
        return datetime.fromisoformat(str(value).strip().replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def _same_instant(a: Any, b: Any) -> bool:
    """Compare two availability values as instants (datetime or ISO string)."""
    da, db = _as_instant(a), _as_instant(b)
    if da is not None and db is not None:
        return da == db
    return str(a).strip() == str(b).strip()


@dataclass(frozen=True)
class BridgedShareFactProvenance:
    """Evidence-layer capability wrapping ONE verified Phase C provenance.

    ``verify`` re-runs the **complete** Phase C verification against the *live* fact
    (which recomputes both the Phase C fact digest and observation digest), binds the
    caller's identity args to the Phase C identity, and re-derives the T93 fact digest.
    A stored digest that is never recomputed is never trusted. ``marker`` defaults to
    ``None``; only ``_mint_bridged_provenance`` sets the real marker.
    """

    phase_c: Any
    fact_digest: str
    marker: Optional[object] = None

    def __reduce__(self) -> Any:
        raise TypeError("BridgedShareFactProvenance is not serialisable")

    def verify(
        self,
        fact: Any,
        *,
        basis: Any = None,
        scope: Any = None,
        cik: Any = None,
        availability: Any = None,
        target_ticker: Any = None,
        target_share_class: Any = None,
    ) -> bool:
        if self.marker is not _BRIDGED_MARKER:
            return False
        from analysis.share_count_evidence import _dimensions_trust_ok, _fact_digest

        if not _dimensions_trust_ok(fact):
            return False
        pc = self.phase_c
        if not isinstance(pc, ComposedShareProvenance):
            return False
        # Re-run the full Phase C verification against the live fact. This recomputes
        # the Phase C fact digest (detects any fact change) and the observation digest
        # (detects any tampering of the Phase C provenance's own stored fields).
        if not pc.verify(
            fact,
            cik=pc.cik,
            accession=pc.accession,
            payload_sha256=pc.payload_sha256,
            form=pc.form,
            period=pc.period,
            instance_url=pc.instance_url,
            availability=pc.availability,
        ):
            return False
        # Bind the caller's identity args to the Phase C identity.
        if cik is not None and _norm_cik(cik) != pc.cik:
            return False
        if availability is not None and not _same_instant(availability, pc.availability):
            return False
        # Re-derive the T93 fact digest from the live fact + the caller's declared
        # basis/scope/target (binds the Evidence-layer declaration to the fact).
        expected = _fact_digest(
            fact,
            basis=basis,
            scope=scope,
            cik=cik,
            availability=pc.availability,
            target_ticker=target_ticker,
            target_share_class=target_share_class,
        )
        if expected is None or not self.fact_digest:
            return False
        return hmac.compare_digest(str(self.fact_digest), str(expected))


def _mint_bridged_provenance(
    phase_c: Any, fact_digest: str
) -> BridgedShareFactProvenance:
    """Creation boundary (private). Supply the real marker only here."""
    if not isinstance(phase_c, ComposedShareProvenance):
        raise ValueError("cannot mint bridged provenance without a Phase C provenance")
    if not fact_digest:
        raise ValueError("cannot mint bridged provenance without a fact digest")
    return BridgedShareFactProvenance(
        phase_c=phase_c, fact_digest=fact_digest, marker=_BRIDGED_MARKER
    )


def bridge_share_fact(
    phase_c_fact: Any,
    *,
    cik: Any,
    accession: Any,
    payload_sha256: Any,
    form: Any,
    period: Any,
    instance_url: Any,
    availability: Any,
    basis: Any = None,
    scope: Any = None,
    target_ticker: Any = None,
    target_share_class: Any = None,
) -> Any:
    """Verify the Phase C provenance, then mint an Evidence-layer provenance.

    Returns a ``ShareFact`` with the **exact** Phase C content carrying a
    ``BridgedShareFactProvenance``. Raises ``ValueError`` (fail closed) if the Phase C
    provenance does not verify against the complete identity. The ``basis``/``scope``/
    ``target_*`` declared here must match what ``build_share_count_evidence`` later
    declares (the fact digest binds them). A caller-supplied ``SecIngestionResult`` is
    never consulted.
    """
    if not trusted_share_provenance(
        phase_c_fact,
        cik=cik,
        accession=accession,
        payload_sha256=payload_sha256,
        form=form,
        period=period,
        instance_url=instance_url,
        availability=availability,
    ):
        raise ValueError("cannot bridge: Phase C provenance did not verify")
    pc = getattr(phase_c_fact, "provenance", None)
    from analysis.share_count_evidence import _fact_digest

    fact_digest = _fact_digest(
        phase_c_fact,
        basis=basis,
        scope=scope,
        cik=cik,
        availability=pc.availability,
        target_ticker=target_ticker,
        target_share_class=target_share_class,
    )
    if not fact_digest:
        raise ValueError("cannot bridge: fact digest unavailable")
    return replace(phase_c_fact, provenance=_mint_bridged_provenance(pc, fact_digest))
