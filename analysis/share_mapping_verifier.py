"""T131 — D4: authenticated read-side verification of a share ``MappingDecision``.

A ``MappingDecision`` is a plain dataclass, not a capability; ``accepted=True`` and a
matching type prove nothing. T130 showed that a verifier trusting caller-supplied
``FilingFactObservation`` fields accepts a relabeled ``cik``/``accession``/``period`` (or a
fabricated observation) as long as ``source_evidence_id``/``source_sha256`` are held.

This verifier therefore derives the observation from **independently authenticated upstream
evidence** — the D2 ``ShareCountEvidence`` and its genuine D1-bridged ``ShareFact`` — by
re-running the accepted D2 adapter (``share_evidence_to_observation``), which itself re-runs
the D1 ``BridgedShareFactProvenance.verify`` and the full Phase C chain. The caller-supplied
observation must equal the authenticated one on every identity-bearing field, and the supplied
mapping must equal the mapping re-derived (D3) from the authenticated observation.

The verifier does not mint provenance, does not turn a structural mapping into a trusted
capability, and is not wired into Qualification / Router / Telegram / Dashboard / SOLVED.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Optional, Tuple

from analysis.share_count_evidence import ShareBasis, ShareCountEvidence, ShareScope
from analysis.share_evidence_adapter import share_evidence_to_observation
from analysis.share_mapping_composer import compose_share_mapping
from analysis.share_observation_composer import ShareMetric
from data.filing_facts import FilingFactObservation
from data.sec_concept_resolver import ConceptIdentity, MappingDecision

#: Issued-share concepts that must never qualify as outstanding shares (treasury shares).
_ISSUED_SHARE_CONCEPTS = frozenset({"CommonStockSharesIssued"})


@dataclass(frozen=True)
class ShareMappingVerification:
    """Result of read-side verification. ``mapping`` is set only on success."""

    ok: bool
    mapping: Optional[MappingDecision] = None
    share_metric: Optional[ShareMetric] = None
    basis: Optional[str] = None
    scope: Optional[str] = None
    reasons: Tuple[str, ...] = ()


@dataclass(frozen=True)
class CombinedAvailability:
    ok: bool
    effective: Optional[datetime] = None
    reasons: Tuple[str, ...] = ()


def _refuse(code: str, *, basis: Optional[str] = None, scope: Optional[str] = None,
            metric: Optional[ShareMetric] = None) -> ShareMappingVerification:
    return ShareMappingVerification(ok=False, share_metric=metric, basis=basis, scope=scope,
                                    reasons=(code,))


def _local(concept: Any) -> str:
    return str(concept or "").split(":")[-1]


def _is_sha256(value: Any) -> bool:
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value.lower()))


def _observation_mismatch(supplied: Any, auth: FilingFactObservation) -> Optional[str]:
    """Return the first identity field where ``supplied`` differs from ``auth`` (or None)."""
    if not isinstance(supplied, FilingFactObservation):
        return "OBSERVATION_INVALID"
    sp, ap = supplied.provenance, auth.provenance
    checks = (
        ("cik", sp.cik, ap.cik),
        ("accession_number", sp.accession_number, ap.accession_number),
        ("period_end", sp.period_end, ap.period_end),
        ("period_start", sp.period_start, ap.period_start),
        ("concept", sp.concept, ap.concept),
        ("unit", sp.unit, ap.unit),
        ("source_evidence_id", sp.source_evidence_id, ap.source_evidence_id),
        ("source_sha256", (sp.source_sha256 or "").lower(), (ap.source_sha256 or "").lower()),
        ("taxonomy", sp.taxonomy, ap.taxonomy),
        ("dimensions", tuple(sp.dimensions or ()), tuple(ap.dimensions or ())),
        ("form", sp.form, ap.form),
        ("value", supplied.value, auth.value),
        ("availability", supplied.availability, auth.availability),
    )
    for name, a, b in checks:
        if a != b:
            return name
    return None


def _authenticated_identity_ok(auth: FilingFactObservation) -> Optional[str]:
    prov = auth.provenance
    if not str(getattr(prov, "cik", "") or "").strip().isdigit():
        return "CIK_INVALID"
    if not str(getattr(prov, "accession_number", "") or "").strip():
        return "ACCESSION_MISSING"
    if not str(getattr(prov, "concept", "") or "").strip():
        return "CONCEPT_MISSING"
    if not isinstance(getattr(prov, "period_end", None), date):
        return "PERIOD_MISSING"
    if not str(getattr(prov, "unit", "") or "").strip():
        return "UNIT_MISSING"
    if not str(getattr(prov, "source_evidence_id", "") or "").strip():
        return "SOURCE_EVIDENCE_ID_MISSING"
    if not _is_sha256(getattr(prov, "source_sha256", None)):
        return "SOURCE_SHA256_INVALID"
    return None


def combined_effective_availability(*availabilities: Any) -> CombinedAvailability:
    """Latest availability across all required inputs (conservative combined PIT).

    Each timestamp is preserved as given; missing/naive inputs are refused.
    """
    if not availabilities:
        return CombinedAvailability(False, reasons=("NO_INPUTS",))
    parsed = []
    for a in availabilities:
        if not isinstance(a, datetime):
            return CombinedAvailability(False, reasons=("AVAILABILITY_MISSING",))
        if a.tzinfo is None or a.utcoffset() is None:
            return CombinedAvailability(False, reasons=("AVAILABILITY_NAIVE",))
        parsed.append(a.astimezone(timezone.utc))
    return CombinedAvailability(True, effective=max(parsed))


def is_combined_available(cutoff: Any, *availabilities: Any) -> bool:
    """True only if ``cutoff`` is at/after the latest required input availability."""
    if not isinstance(cutoff, datetime) or cutoff.tzinfo is None or cutoff.utcoffset() is None:
        return False
    combined = combined_effective_availability(*availabilities)
    if not combined.ok or combined.effective is None:
        return False
    return cutoff.astimezone(timezone.utc) >= combined.effective


def verify_share_mapping(
    mapping_decision: Any,
    observation: Any,
    target_share_basis: Any,
    target_share_scope: Any,
    *,
    evidence: Any,
    fact: Any,
) -> ShareMappingVerification:
    """Verify a share ``MappingDecision`` against independently authenticated evidence.

    ``evidence`` (D2 ``ShareCountEvidence``) and ``fact`` (D1-bridged ``ShareFact``) are
    **required** and must be genuine; ``observation`` must be exactly the observation the
    authenticated evidence reproduces. Fails closed on any mismatch.
    """
    if not isinstance(target_share_basis, ShareBasis):
        return _refuse("BASIS_REQUIRED")
    if not isinstance(target_share_scope, ShareScope):
        return _refuse("SCOPE_REQUIRED")
    basis_s, scope_s = target_share_basis.value, target_share_scope.value

    # --- Authenticated upstream inputs (no defaults). ---
    if evidence is None:
        return _refuse("EVIDENCE_REQUIRED", basis=basis_s, scope=scope_s)
    if fact is None:
        return _refuse("FACT_REQUIRED", basis=basis_s, scope=scope_s)
    if not isinstance(evidence, ShareCountEvidence):
        return _refuse("EVIDENCE_TYPE_INVALID", basis=basis_s, scope=scope_s)

    # Re-run the accepted D2 adapter (re-verifies the D1 bridged provenance + Phase C chain).
    derived = share_evidence_to_observation(evidence, fact)
    if not derived.ok or derived.observation is None:
        return _refuse("EVIDENCE_NOT_AUTHENTICATED:" + ",".join(derived.reasons),
                       basis=basis_s, scope=scope_s)
    auth = derived.observation

    identity_issue = _authenticated_identity_ok(auth)
    if identity_issue is not None:
        return _refuse(f"AUTHENTICATED_IDENTITY_INVALID:{identity_issue}",
                       basis=basis_s, scope=scope_s)

    # The caller-supplied observation must equal the authenticated one on every identity field.
    mismatch = _observation_mismatch(observation, auth)
    if mismatch == "OBSERVATION_INVALID":
        return _refuse("OBSERVATION_INVALID", basis=basis_s, scope=scope_s)
    if mismatch is not None:
        return _refuse(f"OBSERVATION_NOT_AUTHENTICATED:{mismatch}", basis=basis_s, scope=scope_s)

    # Issued-share protection (on the authenticated concept).
    if _local(auth.provenance.concept) in _ISSUED_SHARE_CONCEPTS:
        return _refuse("ISSUED_SHARES_REJECTED", basis=basis_s, scope=scope_s)

    # --- Real, accepted MappingDecision with a valid source identity. ---
    if not isinstance(mapping_decision, MappingDecision):
        return _refuse("MAPPING_NOT_REAL_TYPE", basis=basis_s, scope=scope_s)
    if not mapping_decision.accepted:
        return _refuse("MAPPING_NOT_ACCEPTED", basis=basis_s, scope=scope_s)
    src = mapping_decision.source
    if not isinstance(src, ConceptIdentity):
        return _refuse("SOURCE_IDENTITY_INVALID", basis=basis_s, scope=scope_s)
    src_issues = src.issues()
    if src_issues:
        codes = ",".join(sorted({c.value for c in src_issues}))
        return _refuse(f"SOURCE_IDENTITY_INVALID:{codes}", basis=basis_s, scope=scope_s)

    # --- Independently derive the expected mapping from the AUTHENTICATED observation. ---
    expected = compose_share_mapping(auth, target_share_basis, target_share_scope)
    if not expected.ok or expected.mapping_decision is None:
        return _refuse("OBSERVATION_NOT_MAPPABLE:" + ",".join(expected.reasons),
                       basis=basis_s, scope=scope_s)
    exp = expected.mapping_decision

    if mapping_decision.fingerprint() != exp.fingerprint():
        return _refuse("MAPPING_MISMATCH", basis=basis_s, scope=scope_s,
                       metric=expected.share_metric)

    if _local(src.qname) != _local(auth.provenance.concept):
        return _refuse("SOURCE_CONCEPT_MISMATCH", basis=basis_s, scope=scope_s,
                       metric=expected.share_metric)
    if src.taxonomy != exp.source.taxonomy:
        return _refuse("SOURCE_TAXONOMY_MISMATCH", basis=basis_s, scope=scope_s,
                       metric=expected.share_metric)
    if src.source_evidence_id != auth.provenance.source_evidence_id:
        return _refuse("SOURCE_EVIDENCE_ID_MISMATCH", basis=basis_s, scope=scope_s,
                       metric=expected.share_metric)
    if (src.source_sha256 or "").lower() != (auth.provenance.source_sha256 or "").lower():
        return _refuse("SOURCE_SHA256_MISMATCH", basis=basis_s, scope=scope_s,
                       metric=expected.share_metric)
    if _local(mapping_decision.target_qname) != _local(auth.provenance.concept):
        return _refuse("TARGET_MISMATCH", basis=basis_s, scope=scope_s,
                       metric=expected.share_metric)

    avail = auth.availability
    if avail is not None and (not isinstance(avail, datetime)
                              or avail.tzinfo is None or avail.utcoffset() is None):
        return _refuse("AVAILABILITY_INVALID", basis=basis_s, scope=scope_s,
                       metric=expected.share_metric)

    return ShareMappingVerification(
        ok=True,
        mapping=exp,
        share_metric=expected.share_metric,
        basis=expected.basis,
        scope=expected.scope,
        reasons=("VERIFIED",),
    )


__all__ = [
    "ShareMappingVerification",
    "CombinedAvailability",
    "verify_share_mapping",
    "combined_effective_availability",
    "is_combined_available",
]
