"""T304 — bind TTM constituent observations to facts in the acquired instance.

This is a narrow adapter over the existing Tier-2 matcher. It does not fetch,
parse a second instance, or mint provenance. The gate supplies:

* the exact acquired XBRL instance bytes and its process-attested binding; and
* the exact ``FilingFactObservation`` selected for each TTM role.

For every constituent it re-derives the match against the acquired instance at
gate time. A caller-supplied boolean, a model-reported flag, or a Company Facts
value copied into a second object is never accepted as fact verification.

Trust boundary: this proves the accepted TTM constituent value equals the
uniquely matched fact in the acquired, digest-bound instance under the Tier-2
matcher contract. It does not authenticate SEC origin, a compromised transport,
or same-process malicious code.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from analysis.sec_submission_binding import (
    SubmissionArtifactBinding,
    verify_submission_artifact_binding,
)
from analysis.tier2_fact_matcher import (
    MatchStatus,
    bind_artifact_instance,
    verify_observation,
)
from data.filing_artifact_bundle import (
    ArtifactRole,
    FilingArtifactIdentity,
    RetrievedFilingArtifact,
)
from data.filing_facts import FilingFactObservation

#: TtmCompositionWithSelection.selections is documented as FY, CUR, PY.
_ROLE_TO_SELECTION_INDEX = {
    "prior_fy": 0,
    "current_ytd": 1,
    "prior_ytd": 2,
}
_REQUIRED_ROLES = frozenset(_ROLE_TO_SELECTION_INDEX)

TTM_FACT_VERIFIED = "TTM_FACT_VERIFIED"
TTM_FACT_UNVERIFIED = "TTM_FACT_UNVERIFIED"
TTM_FACT_MISMATCH = "TTM_FACT_MISMATCH"
TTM_FACT_AMBIGUOUS = "TTM_FACT_AMBIGUOUS"


@dataclass(frozen=True)
class TtmFactVerificationResult:
    ok: bool
    applicable: bool
    refusal: str = ""
    detail: str = ""
    verified_roles: tuple[str, ...] = ()
    failures: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "applicable": self.applicable,
            "refusal": self.refusal,
            "detail": self.detail,
            "verified_roles": list(self.verified_roles),
            "failures": list(self.failures),
        }


def _fail(code: str, detail: str, *, failures: Sequence[str] = ()) -> TtmFactVerificationResult:
    return TtmFactVerificationResult(
        ok=False, applicable=True, refusal=code, detail=detail,
        failures=tuple(failures),
    )


def _selection_observations(composition_with_selection: Any) -> Optional[tuple[Any, ...]]:
    # ``None`` means the legacy lower-level shape has no selection records at
    # all. An explicit but empty selections attribute is a refusal, not a
    # bypass: a production composition always carries FY/CUR/PY.
    if not hasattr(composition_with_selection, "selections"):
        return None
    return tuple(getattr(composition_with_selection, "selections", ()) or ())


def _selected_observation(selections: Sequence[Any], role: str) -> Optional[FilingFactObservation]:
    idx = _ROLE_TO_SELECTION_INDEX.get(role)
    if idx is None or idx >= len(selections):
        return None
    selected = getattr(selections[idx], "selected", None)
    return selected if isinstance(selected, FilingFactObservation) else None


def _bound_from_evidence(evidence: Any) -> tuple[Any, str, str]:
    """Build the existing artifact-bound parse from exact acquired bytes."""
    binding = getattr(evidence, "instance_binding", None)
    body = getattr(evidence, "instance_bytes", None)
    if type(binding) is not SubmissionArtifactBinding:
        return None, TTM_FACT_UNVERIFIED, "instance binding is missing or not exact"
    if getattr(binding, "artifact_kind", "") != "xbrl_instance":
        return None, TTM_FACT_UNVERIFIED, "binding is not an XBRL instance binding"
    if not isinstance(body, (bytes, bytearray)) or not body:
        return None, TTM_FACT_UNVERIFIED, "acquired instance bytes are missing"
    body = bytes(body)
    cik = str(getattr(evidence, "cik", "") or "").zfill(10)
    accession = str(getattr(evidence, "accession", "") or "")
    form = str(getattr(evidence, "form", "") or "")
    if not cik or not accession or not form:
        return None, TTM_FACT_UNVERIFIED, "acquired filing identity is incomplete"
    if str(binding.cik).zfill(10) != cik or str(binding.accession) != accession:
        return None, TTM_FACT_UNVERIFIED, "instance binding identity differs from acquisition"
    if str(binding.form) != form:
        return None, TTM_FACT_UNVERIFIED, "instance binding form differs from acquisition"
    filing_date = str(getattr(evidence, "filing_date", "") or "")
    if filing_date and str(getattr(binding, "filing_date", "") or "") != filing_date:
        return None, TTM_FACT_UNVERIFIED, "instance binding filing date differs from acquisition"
    instance_document = str(getattr(evidence, "instance_document", "") or "")
    if instance_document and str(getattr(binding, "primary_document", "") or "") != instance_document:
        return None, TTM_FACT_UNVERIFIED, "instance binding document differs from acquisition"
    actual = hashlib.sha256(body).hexdigest()
    if actual != str(binding.artifact_sha256):
        return None, TTM_FACT_UNVERIFIED, "acquired instance bytes do not match binding digest"
    if not verify_submission_artifact_binding(binding, artifact_bytes=body):
        return None, TTM_FACT_UNVERIFIED, "instance binding attestation failed"
    identity = FilingArtifactIdentity(
        cik=cik,
        accession=accession,
        role=ArtifactRole.XBRL_INSTANCE,
        url="",
        sha256=actual,
        byte_length=len(body),
        source_id="acquired-instance",
        retrieved_at=None,
        http_status=None,
        filename=str(getattr(evidence, "instance_document", "") or ""),
    )
    artifact = RetrievedFilingArtifact(identity=identity, body=body)
    # bind_artifact_instance re-checks role/identity/digest/byte length and parses
    # the exact bytes. It is the same binder used by the SOTP path.
    class _Bundle:
        pass

    bundle = _Bundle()
    bundle.cik = cik
    bundle.accession = accession
    bundle.form = form
    bundle.xbrl_instance = artifact
    bound = bind_artifact_instance(bundle)
    if not bound.ok or bound.bound is None:
        return None, TTM_FACT_UNVERIFIED, bound.refusal_detail or "instance binding refused"
    if bound.bound.instance_result.issues:
        return None, TTM_FACT_UNVERIFIED, "acquired instance has parse issues"
    return bound.bound, "", ""


def _constituent_matches_observation(constituent: Any, observation: FilingFactObservation) -> bool:
    prov = observation.provenance
    try:
        return (
            str(constituent.cik) == str(prov.cik)
            and str(constituent.accession_number) == str(prov.accession_number)
            and str(constituent.form) == str(prov.form)
            and constituent.filed == prov.filed
            and constituent.period_start == prov.period_start
            and constituent.period_end == prov.period_end
            and float(constituent.value) == float(observation.value)
            and str(constituent.unit) == str(prov.unit)
            and str(constituent.source_sha256) == str(prov.source_sha256)
        )
    except Exception:  # noqa: BLE001 - malformed identity is a mismatch
        return False


def _map_match_failure(result: Any) -> str:
    if result.status is MatchStatus.AMBIGUOUS:
        return TTM_FACT_AMBIGUOUS
    if result.status is MatchStatus.NO_MATCH and result.reason == "value_mismatch":
        return TTM_FACT_MISMATCH
    return TTM_FACT_UNVERIFIED


def verify_ttm_fact_binding(
    composition_with_selection: Any,
    evidence_by_role: Mapping[str, Any],
    *,
    expected_source_sha256: Optional[str] = None,
) -> Optional[TtmFactVerificationResult]:
    """Verify every TTM constituent against its acquired instance.

    Returns ``None`` when the composition has no selection records (legacy
    lower-level callers). Production TTM composition always has three
    selections; once present, verification is mandatory and fail-closed.
    """
    selections = _selection_observations(composition_with_selection)
    if selections is None:
        return None
    if len(selections) != 3:
        return _fail(TTM_FACT_UNVERIFIED, "TTM selection does not contain FY/CUR/PY")

    composition = getattr(getattr(composition_with_selection, "composition", None), "composition", None)
    if composition is None:
        return _fail(TTM_FACT_UNVERIFIED, "TTM composition is missing")
    constituents = tuple(getattr(composition, "constituents", ()) or ())
    if len(constituents) != 3:
        return _fail(TTM_FACT_UNVERIFIED, "TTM composition must contain three constituents")
    roles = {str(getattr(c, "role", "")) for c in constituents}
    if roles != _REQUIRED_ROLES:
        return _fail(TTM_FACT_UNVERIFIED, "TTM composition roles are not FY/CUR/PY")

    try:
        recomputed = float(composition.recompute())
        if not (float(composition.value) == recomputed):
            return _fail(TTM_FACT_MISMATCH, "composed TTM value does not recompute")
    except Exception:  # noqa: BLE001 - malformed composition is a refusal
        return _fail(TTM_FACT_UNVERIFIED, "TTM composition cannot be recomputed")

    verified: list[str] = []
    failures: list[str] = []
    for constituent in constituents:
        role = str(constituent.role)
        observation = _selected_observation(selections, role)
        if observation is None:
            failures.append(f"{role}: selected observation missing")
            continue
        if not _constituent_matches_observation(constituent, observation):
            return _fail(
                TTM_FACT_MISMATCH,
                f"{role}: constituent does not match selected observation",
                failures=tuple(failures),
            )
        if expected_source_sha256 is not None:
            if str(observation.provenance.source_sha256) != str(expected_source_sha256):
                return _fail(
                    TTM_FACT_MISMATCH,
                    f"{role}: observation source digest differs from verifier-owned source",
                    failures=tuple(failures),
                )
        evidence = evidence_by_role.get(role)
        if evidence is None:
            failures.append(f"{role}: acquired evidence missing")
            continue
        bound, code, detail = _bound_from_evidence(evidence)
        if bound is None:
            return _fail(code, f"{role}: {detail}", failures=tuple(failures))
        match = verify_observation(observation, bound)
        if match.status is MatchStatus.MATCHED:
            verified.append(role)
            continue
        code = _map_match_failure(match)
        return _fail(
            code,
            f"{role}: {match.status.value}/{match.reason}: {match.detail}",
            failures=tuple(failures + [role]),
        )
    if failures or set(verified) != _REQUIRED_ROLES:
        return _fail(
            TTM_FACT_UNVERIFIED,
            "; ".join(failures) or "not all constituents were verified",
            failures=tuple(failures),
        )
    return TtmFactVerificationResult(
        ok=True, applicable=True, refusal="", detail="all TTM constituents matched acquired facts",
        verified_roles=tuple(verified),
    )


__all__ = [
    "TTM_FACT_AMBIGUOUS",
    "TTM_FACT_MISMATCH",
    "TTM_FACT_UNVERIFIED",
    "TTM_FACT_VERIFIED",
    "TtmFactVerificationResult",
    "verify_ttm_fact_binding",
]
