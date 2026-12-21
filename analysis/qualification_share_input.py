"""T137 — pure, fail-closed Share Count Evidence → qualification ``shares_outstanding`` adapter.

Assembles ``observations["shares_outstanding"]`` (a D2 ``FilingFactObservation``) and
``mappings["shares_outstanding"]`` (a D3 ``MappingDecision``) from independently validated
D1–D4 outputs. It **reuses** the accepted D1–D4 contracts (D2 adapter, D3 composer, D4
verifier) and creates **no** new trust or provenance: the returned observation/mapping are
exactly the producer outputs that D4 re-derived from the authenticated evidence+fact.

Pure and isolated: it does not call SEC ingestion, ``build_qualification_context``,
``sign_context``, mint a ``ProvenanceAttestation``, create keys, produce SOLVED, or wire into
Telegram/dashboard. It does not modify D1–D4, the SEC evidence modules, or the PIT gate.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Tuple

from analysis.share_count_evidence import ShareBasis, ShareScope
from analysis.share_evidence_adapter import SHARES_OUTSTANDING_INPUT, share_evidence_to_observation
from analysis.share_mapping_composer import compose_share_mapping
from analysis.share_mapping_verifier import verify_share_mapping

#: Concept(s) permitted for each share basis (issued shares are never outstanding).
_BASIS_CONCEPTS = {
    ShareBasis.WEIGHTED_AVG_DILUTED: frozenset({"WeightedAverageNumberOfDilutedSharesOutstanding"}),
    ShareBasis.WEIGHTED_AVG_BASIC: frozenset({"WeightedAverageNumberOfSharesOutstandingBasic"}),
    ShareBasis.POINT_IN_TIME_OUTSTANDING: frozenset(
        {"EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding"}
    ),
}
_SHARE_UNITS = frozenset({"shares", "share"})


@dataclass(frozen=True)
class SharesOutstandingInputResult:
    """``observations``/``mappings`` are populated only on success."""

    ok: bool
    observations: Mapping[str, Any] = field(default_factory=dict)
    mappings: Mapping[str, Any] = field(default_factory=dict)
    basis: Optional[str] = None
    scope: Optional[str] = None
    reasons: Tuple[str, ...] = ()


def _refuse(code: str) -> SharesOutstandingInputResult:
    return SharesOutstandingInputResult(ok=False, reasons=(code,))


def _local(concept: Any) -> str:
    return str(concept or "").split(":")[-1]


def _norm_cik(value: Any) -> str:
    return str(value or "").strip().lstrip("0") or "0"


def assemble_shares_outstanding(
    evidence: Any,
    fact: Any,
    *,
    target_share_basis: Any,
    target_share_scope: Any,
    target_cik: Any,
) -> SharesOutstandingInputResult:
    """Assemble the ``shares_outstanding`` observation+mapping (fail-closed).

    ``target_share_basis``/``target_share_scope``/``target_cik`` are required. The evidence
    basis must **exactly** match ``target_share_basis`` (no silent conversion / no "ttm"
    assumption). The observation's CIK must equal ``target_cik`` and its concept must match
    the basis. The mapping must be accepted by D3 and re-verified by D4.
    """
    if not isinstance(target_share_basis, ShareBasis):
        return _refuse("TARGET_BASIS_REQUIRED")
    if not isinstance(target_share_scope, ShareScope):
        return _refuse("TARGET_SCOPE_REQUIRED")
    if not str(target_cik or "").strip():
        return _refuse("TARGET_CIK_REQUIRED")

    # D2: observation from independently authenticated evidence+fact.
    d2 = share_evidence_to_observation(evidence, fact)
    if not d2.ok or d2.observation is None:
        return _refuse("OBSERVATION_UNAVAILABLE:" + ",".join(d2.reasons))
    obs = d2.observation
    prov = obs.provenance

    if _norm_cik(getattr(prov, "cik", None)) != _norm_cik(target_cik):
        return _refuse("CIK_MISMATCH")
    if str(getattr(prov, "unit", "") or "").strip().lower() not in _SHARE_UNITS:
        return _refuse(f"UNIT_INCOMPATIBLE:{getattr(prov, 'unit', None)}")
    if d2.basis != target_share_basis.value:
        return _refuse(f"BASIS_MISMATCH:evidence={d2.basis}!={target_share_basis.value}")
    concept = _local(getattr(prov, "concept", None))
    if concept not in _BASIS_CONCEPTS[target_share_basis]:
        return _refuse(f"UNSUPPORTED_CONCEPT:{concept}")

    # D3: mapping derived from the observation under the exact basis/scope.
    d3 = compose_share_mapping(obs, target_share_basis, target_share_scope)
    if not d3.ok or d3.mapping_decision is None:
        return _refuse("MAPPING_UNAVAILABLE:" + ",".join(d3.reasons))
    if not d3.mapping_decision.accepted:
        return _refuse("MAPPING_NOT_ACCEPTED")

    # D4: independent re-derivation from authenticated evidence+fact + fingerprint match.
    d4 = verify_share_mapping(
        d3.mapping_decision, obs, target_share_basis, target_share_scope,
        evidence=evidence, fact=fact,
    )
    if not d4.ok or d4.mapping is None:
        return _refuse("VERIFICATION_FAILED:" + ",".join(d4.reasons))

    # No new trust: return the producer observation + the D4-verified mapping unchanged.
    return SharesOutstandingInputResult(
        ok=True,
        observations={SHARES_OUTSTANDING_INPUT: obs},
        mappings={SHARES_OUTSTANDING_INPUT: d4.mapping},
        basis=target_share_basis.value,
        scope=target_share_scope.value,
        reasons=("ASSEMBLED",),
    )


__all__ = ["SharesOutstandingInputResult", "assemble_shares_outstanding"]
