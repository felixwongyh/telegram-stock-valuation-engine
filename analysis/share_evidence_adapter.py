"""D2 — ShareFact → Evidence observation adapter.

Converts a *genuine, already-qualified* :class:`ShareCountEvidence` (whose underlying
:class:`~data.share_count_engine.ShareFact` carries an accepted D1
``BridgedShareFactProvenance``) into the canonical valuation Evidence observation
(``data.filing_facts.FilingFactObservation``) that the Evidence assembly expects for
``facts["shares_outstanding"]``.

Trust model (fail-closed):
* Accept only a real ``ShareCountEvidence`` with ``qualified is True``.
* Independently re-verify the D1 bridged provenance via the accepted read-side gate
  (``analysis.share_count_evidence._trusted_provenance``), which re-runs the full
  Phase C chain against the live fact.
* Require the evidence to be *consistent* with the fact (no fact/evidence substitution).
* Preserve value, concept, unit, CIK, accession, period, dimensions and availability.
* Never mint provenance, never fabricate a concept mapping, never create a qualification.

This module is **not** wired into ``build_qualification_context`` /
``qualify_valuation_inputs`` / the Router / Telegram / Dashboard / SOLVED. It produces an
M2 observation only; the M3 concept mapping for shares does not exist yet (a D4 concern),
so an observation alone cannot qualify.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional, Tuple

from analysis.share_count_evidence import (
    ShareCountEvidence,
    _as_date,
    _trusted_provenance,
)
from data.filing_facts import FilingFactObservation, SecProvenance
from data.share_count_engine import DimensionKind, parse_dimensions

#: The canonical valuation input this observation feeds.
SHARES_OUTSTANDING_INPUT = "shares_outstanding"

#: Provenance types this adapter accepts (D1 bridged provenance only).
_BRIDGED_PROVENANCE = "BridgedShareFactProvenance"


@dataclass(frozen=True)
class ShareObservationResult:
    """Outcome of the adapter. ``ok`` is True only for a faithful observation."""

    ok: bool
    observation: Optional[FilingFactObservation] = None
    input_name: str = SHARES_OUTSTANDING_INPUT
    basis: Optional[str] = None
    scope: Optional[str] = None
    reasons: Tuple[str, ...] = ()


def _refuse(code: str, evidence: Any) -> ShareObservationResult:
    return ShareObservationResult(
        ok=False,
        basis=getattr(evidence, "basis", None),
        scope=getattr(evidence, "scope", None),
        reasons=(code,),
    )


def _plain_date(value: Any):
    dt = _as_date(value)
    return dt.date() if dt is not None else None


def _taxonomy_of(concept: str) -> Optional[str]:
    return concept.split(":", 1)[0] if ":" in concept else None


def _dashed_accession(value: Any) -> str:
    """Render an accession in SEC ``NNNNNNNNNN-NN-NNNNNN`` form (SecProvenance contract)."""
    s = str(value or "").strip()
    if "-" in s:
        return s
    if len(s) == 18 and s.isdigit():
        return f"{s[:10]}-{s[10:12]}-{s[12:]}"
    return s


def _dimension_pairs(fact: Any) -> Tuple[Tuple[str, str], ...]:
    info = parse_dimensions(getattr(fact, "dimensions", None))
    return tuple(info.pairs) if info.kind is DimensionKind.STRUCTURED else ()


def _consistent(evidence: ShareCountEvidence, fact: Any) -> bool:
    """The evidence must describe the *same* fact (no substitution)."""
    if getattr(fact, "value", None) != evidence.value:
        return False
    if str(getattr(fact, "concept", "") or "") != (evidence.concept or ""):
        return False
    if str(getattr(fact, "accession_number", "") or "") != (evidence.accession or ""):
        return False
    if str(getattr(fact, "period_end", "") or "") != (evidence.period_end or ""):
        return False
    if str(getattr(fact, "unit", "") or "") != (evidence.unit or ""):
        return False
    return True


def _build_sec_provenance(evidence: ShareCountEvidence, fact: Any) -> Optional[SecProvenance]:
    prov = getattr(fact, "provenance", None)
    phase_c = getattr(prov, "phase_c", None)
    if phase_c is None:
        return None
    return SecProvenance(
        cik=str(evidence.cik or ""),
        accession_number=_dashed_accession(getattr(fact, "accession_number", "")),
        form=str(getattr(fact, "form_type", "") or ""),
        filed=_plain_date(getattr(fact, "filing_date", None)),
        period_end=_plain_date(getattr(fact, "period_end", None)),
        concept=str(getattr(fact, "concept", "") or ""),
        unit=str(getattr(fact, "unit", "") or ""),
        source_evidence_id=str(getattr(phase_c, "instance_url", "") or ""),
        source_sha256=str(getattr(phase_c, "payload_sha256", "") or ""),
        taxonomy=_taxonomy_of(str(getattr(fact, "concept", "") or "")),
        period_start=_plain_date(getattr(fact, "period_start", None)),
        dimensions=_dimension_pairs(fact),
    )


def share_evidence_to_observation(
    evidence: Any,
    fact: Any,
    *,
    target_ticker: Optional[str] = None,
    target_share_class: Optional[str] = None,
) -> ShareObservationResult:
    """Adapter: qualified ``ShareCountEvidence`` + its genuine fact → observation.

    Returns ``ok=True`` with a faithful :class:`FilingFactObservation` only when every
    trust check passes. It never mints provenance, never fabricates a concept mapping
    and never produces a qualification.
    """
    if not isinstance(evidence, ShareCountEvidence):
        return _refuse("EVIDENCE_TYPE_INVALID", evidence)
    if evidence.qualified is not True:
        return _refuse("EVIDENCE_NOT_QUALIFIED", evidence)

    for required in ("basis", "scope", "value", "unit", "concept", "cik",
                     "accession", "period_end", "availability"):
        if getattr(evidence, required, None) in (None, ""):
            return _refuse(f"EVIDENCE_FIELD_MISSING:{required}", evidence)

    prov = getattr(fact, "provenance", None)
    if prov is None:
        return _refuse("PROVENANCE_MISSING", evidence)
    if type(prov).__name__ != _BRIDGED_PROVENANCE:
        return _refuse("PROVENANCE_NOT_D1_BRIDGED", evidence)

    # Independent read-side re-verification of the D1 bridged provenance.
    if not _trusted_provenance(
        fact,
        basis=evidence.basis,
        scope=evidence.scope,
        cik=evidence.cik,
        availability=evidence.availability,
        target_ticker=target_ticker,
        target_share_class=target_share_class,
    ):
        return _refuse("PROVENANCE_UNTRUSTED", evidence)

    # The evidence must describe the same fact — no fact/evidence substitution.
    if not _consistent(evidence, fact):
        return _refuse("EVIDENCE_FACT_MISMATCH", evidence)

    sec = _build_sec_provenance(evidence, fact)
    if sec is None:
        return _refuse("PROVENANCE_INCOMPLETE", evidence)

    availability = _as_date(evidence.availability)
    observation = FilingFactObservation(
        provenance=sec,
        value=float(evidence.value),
        availability=availability,
    )
    # Provenance must be a well-formed SEC fact (cik/accession/form/concept/unit/
    # source ids/periods). The financial M2 availability-policy reconciliation is a
    # D4 concern — D2 only requires the availability to be present and tz-aware.
    prov_issues = sec.issues()
    if prov_issues:
        codes = ",".join(sorted({i.code.value for i in prov_issues}))
        return _refuse(f"PROVENANCE_INVALID:{codes}", evidence)
    if not (isinstance(observation.value, float) and math.isfinite(observation.value)
            and observation.value > 0):
        return _refuse("VALUE_INVALID", evidence)
    if availability is None:
        return _refuse("AVAILABILITY_UNPARSEABLE", evidence)
    if availability.tzinfo is None or availability.utcoffset() is None:
        return _refuse("AVAILABILITY_NOT_TZ_AWARE", evidence)

    return ShareObservationResult(
        ok=True,
        observation=observation,
        basis=evidence.basis,
        scope=evidence.scope,
        reasons=("ACCEPTED",),
    )


__all__ = [
    "SHARES_OUTSTANDING_INPUT",
    "ShareObservationResult",
    "share_evidence_to_observation",
]
