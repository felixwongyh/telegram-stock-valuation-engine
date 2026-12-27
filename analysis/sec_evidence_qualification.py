"""T268 — SEC evidence trust qualification (integration layer).

Integrates the T267 submission-artifact binding into the existing valuation
qualification boundary (:mod:`analysis.valuation_qualification`) without
re-implementing any M2/M3/M4 rule and without changing accounting selection,
TTM composition, fiscal progression, or existing refusal semantics.

Four dimensions are tracked **separately** (never collapsed):

A. fiscal progression consistency  — supplied as ``fiscal_progression_ok``.
B. SEC submission/document binding  — a T267 :class:`SubmissionArtifactBinding`.
C. process-local attestation        — re-verified at this boundary, never a flag.
D. evidence qualification status    — :class:`EvidenceTrustStatus`.

Status meanings (no implicit upgrades, no silent fallback):
* ``UNAUTHENTICATED`` — no binding supplied, or fiscal-progression-only evidence.
* ``SUBMISSION_BOUND`` — submission metadata validated but **no valid process
  attestation** (e.g. stale/rotated signer). Never qualifies.
* ``PROCESS_ATTESTED`` — binding verified here **and** fiscal progression holds.
  This is process-local attestation, NOT SEC-origin authenticity.
* ``REJECTED`` — a contradiction/mismatch/invalid or missing required evidence.

A valid fiscal-progression proof never grants SEC provenance; a valid binding
never bypasses fiscal progression. A caller-created observation cannot reach
``PROCESS_ATTESTED`` by supplying metadata alone.

``PROCESS_ATTESTED`` authenticates the bound primary/instance documents, not the
``companyfacts`` JSON values the TTM observations derive from (F-3, unresolved).
It is process-local (F-2): it is not protection against malicious code in this
process and is not an SEC digital signature or SEC-origin proof.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Tuple

from analysis import sec_artifact_signer as _signer
from analysis import sec_submission_binding as _binding


class EvidenceTrustStatus(str, Enum):
    UNAUTHENTICATED = "UNAUTHENTICATED"
    SUBMISSION_BOUND = "SUBMISSION_BOUND"
    PROCESS_ATTESTED = "PROCESS_ATTESTED"
    REJECTED = "REJECTED"


class SecEvidenceRefusal(str, Enum):
    MISSING_BINDING = "MISSING_BINDING"
    INVALID_BINDING = "INVALID_BINDING"
    CIK_MISMATCH = "CIK_MISMATCH"
    ACCESSION_MISMATCH = "ACCESSION_MISMATCH"
    DOCUMENT_MISMATCH = "DOCUMENT_MISMATCH"
    DIGEST_MISMATCH = "DIGEST_MISMATCH"
    INVALID_SIGNER = "INVALID_SIGNER"
    STALE_ATTESTATION = "STALE_ATTESTATION"
    OBSERVATION_BINDING_MISMATCH = "OBSERVATION_BINDING_MISMATCH"
    MISSING_XBRL_INSTANCE_BINDING = "MISSING_XBRL_INSTANCE_BINDING"
    FISCAL_PROGRESSION_REQUIRED = "FISCAL_PROGRESSION_REQUIRED"


@dataclass(frozen=True)
class SecEvidenceQualification:
    status: EvidenceTrustStatus
    fiscal_progression_ok: bool
    submission_bound: bool
    process_attested: bool
    refusal_code: Optional[SecEvidenceRefusal] = None
    reason: str = ""
    reason_codes: Tuple[str, ...] = field(default_factory=tuple)

    @property
    def qualified(self) -> bool:
        return self.status is EvidenceTrustStatus.PROCESS_ATTESTED


def _reject(code: SecEvidenceRefusal, reason: str, *, fiscal: bool,
            bound: bool, attested: bool) -> SecEvidenceQualification:
    return SecEvidenceQualification(
        status=EvidenceTrustStatus.REJECTED,
        fiscal_progression_ok=fiscal,
        submission_bound=bound,
        process_attested=attested,
        refusal_code=code,
        reason=reason,
        reason_codes=(code.value,),
    )


def qualify_sec_evidence(
    observation: Any,
    *,
    binding: Any,
    artifact_bytes: Optional[bytes] = None,
    fiscal_progression_ok: bool,
    instance_binding: Any = None,
    instance_bytes: Optional[bytes] = None,
    require_instance: bool = False,
) -> SecEvidenceQualification:
    """Re-verify SEC evidence at the trust boundary and return a qualification.

    Verification is repeated here (signature + epoch + optional digest + identity
    + optional XBRL instance); a previously stored boolean is never trusted.
    """
    if binding is None:
        return SecEvidenceQualification(
            status=EvidenceTrustStatus.UNAUTHENTICATED,
            fiscal_progression_ok=bool(fiscal_progression_ok),
            submission_bound=False,
            process_attested=False,
            refusal_code=SecEvidenceRefusal.MISSING_BINDING,
            reason="no SEC submission binding supplied",
            reason_codes=(SecEvidenceRefusal.MISSING_BINDING.value,),
        )

    if type(binding) is not _binding.SubmissionArtifactBinding:
        return _reject(SecEvidenceRefusal.INVALID_BINDING,
                       "binding is not an exact SubmissionArtifactBinding",
                       fiscal=bool(fiscal_progression_ok), bound=False, attested=False)

    # Process attestation re-verified now (stale/rotated/invalidated -> reject).
    if not _signer.signer_available():
        return _reject(SecEvidenceRefusal.INVALID_SIGNER,
                       "process-local signer is unavailable",
                       fiscal=bool(fiscal_progression_ok), bound=False, attested=False)
    if binding.signer_epoch != _signer.process_epoch():
        return _reject(SecEvidenceRefusal.STALE_ATTESTATION,
                       "attestation epoch is stale or from another process",
                       fiscal=bool(fiscal_progression_ok), bound=False, attested=False)
    if not _binding.verify_submission_artifact_binding(binding, artifact_bytes=artifact_bytes):
        return _reject(SecEvidenceRefusal.INVALID_BINDING,
                       "binding signature or content digest failed verification",
                       fiscal=bool(fiscal_progression_ok), bound=False, attested=False)

    # Observation identity vs binding (CIK/accession/form).
    auth = _binding.observation_authenticity(observation, binding)
    if auth is _binding.ObservationAuthenticityStatus.MISMATCH:
        prov = getattr(observation, "provenance", None)
        if prov is not None and str(getattr(prov, "cik", "")).zfill(10) != binding.cik.zfill(10):
            return _reject(SecEvidenceRefusal.CIK_MISMATCH,
                           "observation CIK does not match the binding",
                           fiscal=bool(fiscal_progression_ok), bound=True, attested=True)
        if prov is not None and str(getattr(prov, "accession_number", "")) != binding.accession:
            return _reject(SecEvidenceRefusal.ACCESSION_MISMATCH,
                           "observation accession does not match the binding",
                           fiscal=bool(fiscal_progression_ok), bound=True, attested=True)
        return _reject(SecEvidenceRefusal.OBSERVATION_BINDING_MISMATCH,
                       "observation identity does not match the binding",
                       fiscal=bool(fiscal_progression_ok), bound=True, attested=True)
    if auth is not _binding.ObservationAuthenticityStatus.AUTHENTICATED:
        return _reject(SecEvidenceRefusal.OBSERVATION_BINDING_MISMATCH,
                       "observation is not bound to the attested artifact",
                       fiscal=bool(fiscal_progression_ok), bound=True, attested=True)

    # Optional XBRL instance binding (distinct from the primary document).
    if require_instance:
        if instance_binding is None:
            return _reject(SecEvidenceRefusal.MISSING_XBRL_INSTANCE_BINDING,
                           "no XBRL instance binding supplied",
                           fiscal=bool(fiscal_progression_ok), bound=True, attested=True)
        if type(instance_binding) is not _binding.SubmissionArtifactBinding or getattr(
                instance_binding, "artifact_kind", "") != "xbrl_instance":
            return _reject(SecEvidenceRefusal.INVALID_BINDING,
                           "instance binding is not an XBRL instance binding",
                           fiscal=bool(fiscal_progression_ok), bound=True, attested=True)
        if not _binding.verify_submission_artifact_binding(instance_binding, artifact_bytes=instance_bytes):
            return _reject(SecEvidenceRefusal.INVALID_BINDING,
                           "XBRL instance binding failed verification",
                           fiscal=bool(fiscal_progression_ok), bound=True, attested=True)
        if (instance_binding.cik.zfill(10) != binding.cik.zfill(10)
                or instance_binding.accession != binding.accession):
            return _reject(SecEvidenceRefusal.OBSERVATION_BINDING_MISMATCH,
                           "instance binding is not for the same submission",
                           fiscal=bool(fiscal_progression_ok), bound=True, attested=True)

    if not fiscal_progression_ok:
        return _reject(SecEvidenceRefusal.FISCAL_PROGRESSION_REQUIRED,
                       "fiscal progression consistency is required alongside SEC evidence",
                       fiscal=False, bound=True, attested=True)

    return SecEvidenceQualification(
        status=EvidenceTrustStatus.PROCESS_ATTESTED,
        fiscal_progression_ok=True,
        submission_bound=True,
        process_attested=True,
        refusal_code=None,
        reason="",
        reason_codes=(),
    )


__all__ = [
    "EvidenceTrustStatus",
    "SecEvidenceQualification",
    "SecEvidenceRefusal",
    "qualify_sec_evidence",
]
