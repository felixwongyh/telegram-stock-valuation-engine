"""T269 — opt-in SEC evidence gate over the SEC TTM / Reverse DCF input path.

Explicit opt-in control (never a global default):

* ``SecEvidencePolicy.DISABLED`` (default) — legacy behaviour. The accounting /
  TTM result is returned unchanged and the report states that SEC evidence
  qualification is **not enforced**. Legacy evidence is never labelled
  ``PROCESS_ATTESTED`` and is never silently upgraded.
* ``SecEvidencePolicy.ENABLED`` — every constituent's evidence must be acquired
  through the controlled acquirer, bound (primary + XBRL instance), and reach
  ``PROCESS_ATTESTED`` with fiscal progression holding. Otherwise the input is
  rejected and no numeric qualified output is emitted.

This gate is additive: it does not change accounting selection, TTM composition,
fiscal progression, or existing refusal semantics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Tuple

from analysis import sec_evidence_acquisition as _acq
from analysis.ttm_production_identity import _acquirer_state
from analysis.sec_evidence_qualification import (
    EvidenceTrustStatus,
    qualify_sec_evidence,
)


class SecEvidencePolicy(str, Enum):
    DISABLED = "DISABLED"
    ENABLED = "ENABLED"


class OverallSecStatus(str, Enum):
    LEGACY_SEC_NOT_ENFORCED = "LEGACY_SEC_NOT_ENFORCED"
    SEC_EVIDENCE_QUALIFIED = "SEC_EVIDENCE_QUALIFIED"
    SEC_EVIDENCE_REJECTED = "SEC_EVIDENCE_REJECTED"


@dataclass(frozen=True)
class ConstituentSecStatus:
    role: str
    acquisition: str            # AcquisitionStatus value
    submissions_source: str
    qualification: str          # EvidenceTrustStatus value
    refusal: str = ""


@dataclass(frozen=True)
class SecQualificationReport:
    policy: str
    sec_enforced: bool
    overall: OverallSecStatus
    ttm_value: Optional[float]
    constituents: Tuple[ConstituentSecStatus, ...] = field(default_factory=tuple)
    notes: Tuple[str, ...] = field(default_factory=tuple)
    #: T304 fact-level outcome; empty means not applicable (legacy lower-level
    #: composition with no selection records) or no failure.
    refusal: str = ""
    fact_verification: Any = None

    @property
    def qualified(self) -> bool:
        return self.overall is OverallSecStatus.SEC_EVIDENCE_QUALIFIED

    def as_dict(self) -> dict[str, Any]:
        return {
            "policy": self.policy,
            "sec_enforced": self.sec_enforced,
            "overall": self.overall.value,
            "ttm_value": self.ttm_value if self.qualified else None,
            "constituents": [
                {"role": c.role, "acquisition": c.acquisition,
                 "submissions_source": c.submissions_source,
                 "qualification": c.qualification, "refusal": c.refusal}
                for c in self.constituents
            ],
            "notes": list(self.notes),
            "refusal": self.refusal,
            "fact_verification": (
                self.fact_verification.as_dict()
                if getattr(self.fact_verification, "as_dict", None) is not None
                else self.fact_verification
            ),
        }


def _fiscal_declaration_and_derivation(
    composition_with_selection: Any, declared: bool,
) -> Tuple[bool, Optional[bool]]:
    """Return ``(declared, derived_state)`` for the fiscal dimension.

    ``derived_state`` is ``True`` when the retained composition carries a
    canonical proof digest or a strict exact-calendar structure, ``False`` when
    fiscal structure is present but missing/malformed/inconsistent/unsupported,
    and ``None`` when the object carries no fiscal structure at all (a
    lower-level synthetic composition that cannot be evaluated here).

    The declaration may only veto: ``declared=False`` always refuses, and
    ``declared=True`` cannot authorize a composition whose derived state is
    ``False``.
    """
    from analysis.sec_ttm_composition import fiscal_progression_state

    return bool(declared), fiscal_progression_state(composition_with_selection)


def evaluate_ttm_sec_evidence(
    composition_with_selection: Any,
    *,
    policy: SecEvidencePolicy = SecEvidencePolicy.DISABLED,
    acquirer: Optional[_acq.SecEvidenceAcquirer] = None,
    fiscal_progression_ok: bool = True,
    expected_source_sha256: Optional[str] = None,
    capability: Any = None,
    expected_request_identity: Any = None,
    request_context: Any = None,
    require_capability: bool = False,
    require_trust_bundle: Optional[bool] = None,
    transport_policy_sha256: str = "",
) -> SecQualificationReport:
    """Evaluate SEC evidence for a composed SEC TTM under an explicit policy.

    Fiscal progression is re-derived from the retained composition (canonical
    proof digest or strict exact-calendar structure). The ``fiscal_progression_ok``
    argument is a fail-closed declaration: ``False`` always refuses, ``True``
    never authorizes a composition whose derived state is ``False``.

    Trust bundle (v4): when the capability binds a bundle digest, the Gate
    **independently re-derives** it from the artifacts it acquired and refuses on
    any mismatch. ``require_trust_bundle=None`` resolves the effective transport
    trust configuration (see ``trust_bundle_required``); a policy that requires
    v4 refuses a capability that binds no bundle.
    """
    if not transport_policy_sha256 and capability is not None:
        transport_policy_sha256 = str(
            getattr(capability, "transport_policy_sha256", "") or ""
        )
    ttm_value = None
    constituents: Tuple[Any, ...] = ()
    _outer = getattr(composition_with_selection, "composition", None)
    if _outer is not None:
        comp = getattr(_outer, "composition", None)
        if comp is None:
            # A wrapper around a refused composition carries no TTM. Refuse it
            # as a typed refusal instead of raising on the missing value: an
            # exception here is not a qualification decision.
            return SecQualificationReport(
                policy=policy.value, sec_enforced=True,
                overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
                notes=("composition was refused and carries no TTM to qualify",),
                refusal="TTM_COMPOSITION_REFUSED",
            )
        ttm_value = float(comp.value)
        constituents = tuple(comp.constituents)

    if policy is not SecEvidencePolicy.ENABLED:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=False,
            overall=OverallSecStatus.LEGACY_SEC_NOT_ENFORCED,
            ttm_value=ttm_value,
            notes=("SEC evidence qualification NOT enforced (legacy mode); "
                   "legacy evidence is not PROCESS_ATTESTED",),
        )

    # Gate-side derivation: fiscal progression is derived from the actual
    # composition / validated proof state, never trusted from a caller flag.
    # The refusal is deferred until after capability verification so that a
    # more specific source/identity mismatch is reported first.
    declared_fiscal, derived_fiscal = _fiscal_declaration_and_derivation(
        composition_with_selection, fiscal_progression_ok,
    )

    if acquirer is None:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            notes=("SEC evidence qualification enabled but no controlled acquirer supplied",),
        )

    _context = request_context
    if _context is not None:
        _expected_identity = getattr(_context, "request_identity", None)
        if expected_request_identity is None:
            expected_request_identity = _expected_identity
        _nonce = getattr(_context, "nonce", None)
        _acq_token = getattr(_context, "acquirer_token", None)
        _acq_token_hash = (
            __import__("hashlib").sha256(
                str(_acq_token).encode("utf-8")
            ).hexdigest() if _acq_token else None
        )
        from analysis.ttm_production_identity import _trusted_acquirer_base
        _acq_identity = _trusted_acquirer_base(acquirer)
        _acq_id = id(_acq_identity) if _acq_identity is not None else None
    else:
        _nonce, _acq_token_hash, _acq_id = None, None, None

    if require_trust_bundle is None:
        from analysis.ttm_production_identity import trust_bundle_required
        require_trust_bundle = trust_bundle_required()

    has_selection_records = bool(getattr(composition_with_selection, "selections", ()) or ())
    if has_selection_records:
        if capability is None and require_capability:
            return SecQualificationReport(
                policy=policy.value, sec_enforced=True,
                overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
                notes=("production TTM capability is missing",),
                refusal="TTM_CAPABILITY_MISSING",
            )
        if capability is not None:
            from analysis.ttm_production_identity import verify_capability
            capability_ok, capability_code, capability_detail = verify_capability(
                capability,
                composition_with_selection,
                expected_request_identity=expected_request_identity,
                expected_source_sha256=expected_source_sha256,
                expected_acquirer_state=_acquirer_state(acquirer),
                expected_context_nonce=_nonce,
                expected_acquirer_token_hash=_acq_token_hash,
                expected_acquirer_id=_acq_id,
                require_trust_bundle=bool(require_trust_bundle),
            )
            if not capability_ok:
                return SecQualificationReport(
                    policy=policy.value, sec_enforced=True,
                    overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
                    notes=(f"production TTM capability refused: {capability_detail}",),
                    refusal=capability_code,
                )

    if not declared_fiscal:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            notes=("fiscal progression was not declared for this requirement",),
            refusal="TTM_FISCAL_PROOF_MISMATCH",
        )
    if derived_fiscal is False:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            notes=("composition fiscal structure is missing, malformed or inconsistent",),
            refusal="FISCAL_PROGRESSION_REQUIRED",
        )
    if require_capability and derived_fiscal is None:
        # Production boundary: a composition that carries no derivable fiscal
        # structure (no proof, no calendar dates) cannot be authorized -- not by
        # a caller fiscal flag, and not by falling through to a legacy success.
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            notes=("production TTM composition has no derivable fiscal progression state",),
            refusal="FISCAL_PROGRESSION_REQUIRED",
        )
    if require_capability and not has_selection_records:
        # Production boundary: the TTM cannot be re-derived against source facts
        # without FY/CUR/PY selection records. Fail closed deterministically;
        # never honour a caller-supplied fiscal_progression_ok as a substitute
        # for capability verification, and never treat a missing `selections`
        # attribute as a legacy success.
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            notes=("production TTM capability requires FY/CUR/PY selection records",),
            refusal="TTM_SELECTION_RECORDS_MISSING",
        )

    statuses: list[ConstituentSecStatus] = []
    evidence_by_role: dict[str, Any] = {}
    all_ok = True
    identity_failure = False
    for c in constituents:
        ev = acquirer.acquire(c.cik, c.accession_number)
        evidence_by_role[str(getattr(c, "role", ""))] = ev
        if not ev.ok:
            statuses.append(ConstituentSecStatus(
                role=c.role, acquisition=ev.status.value,
                submissions_source=ev.submissions_source,
                qualification=EvidenceTrustStatus.REJECTED.value,
                refusal=ev.refusal_code.value if ev.refusal_code else "",
            ))
            all_ok = False
            continue
        obs = _obs(c)
        q = qualify_sec_evidence(
            obs, binding=ev.primary_binding,
            # Gate-derived: the declared veto and the structural derivation above
            # both passed, so fiscal progression is qualified here.
            fiscal_progression_ok=True,
            instance_binding=ev.instance_binding, require_instance=True,
        )
        statuses.append(ConstituentSecStatus(
            role=c.role, acquisition=ev.status.value,
            submissions_source=ev.submissions_source,
            qualification=q.status.value,
            refusal=q.refusal_code.value if q.refusal_code else "",
        ))
        if q.status is not EvidenceTrustStatus.PROCESS_ATTESTED:
            all_ok = False
            if q.refusal_code is not None and q.refusal_code.value in {
                "CIK_MISMATCH", "ACCESSION_MISMATCH", "OBSERVATION_BINDING_MISMATCH",
            }:
                identity_failure = True

    if not all_ok:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            constituents=tuple(statuses),
            notes=("at least one constituent failed SEC evidence qualification",),
            refusal="TTM_FACT_UNVERIFIED" if identity_failure else "",
        )

    # T304: qualification of the acquired documents is not proof that the TTM
    # numeric values are facts in the acquired instance. Re-derive every
    # constituent against the exact acquired bytes and selected observations.
    from analysis.ttm_fact_verification import verify_ttm_fact_binding
    try:
        fact = verify_ttm_fact_binding(
            composition_with_selection, evidence_by_role,
            expected_source_sha256=expected_source_sha256,
        )
    except Exception as e:  # noqa: BLE001 - unverifiable fact is a refusal
        fact = None
        fact_error = f"TTM fact verification error ({type(e).__name__})"
    else:
        fact_error = ""
    if fact is not None and not fact.ok:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            constituents=tuple(statuses),
            notes=(f"TTM fact verification failed: {fact.refusal}: {fact.detail}",),
            refusal=fact.refusal,
            fact_verification=fact,
        )
    if fact_error:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            constituents=tuple(statuses),
            notes=(fact_error,),
            refusal="TTM_FACT_UNVERIFIED",
            fact_verification=None,
        )
    # T341 (F-1): trust-bundle binding is a Gate invariant, not a payload field.
    # The Gate recomputes the canonical digest from the artifacts it acquired
    # itself and compares it with the MAC-bound digest. A valid MAC over a false
    # digest -- or a digest over artifacts that differ from the ones used -- must
    # refuse, so this can never be satisfied by copying the capability's value.
    # T356/M-1: the transport policy is an acquisition fact, not a caller
    # declaration. If the Gate acquired evidence with a concrete policy digest,
    # that digest is authoritative; a caller/capability claim that differs is a
    # refusal rather than a value the Gate will re-derive a bundle over.
    acquired_policies = {
        str(getattr(ev, "transport_policy_sha256", "") or "")
        for ev in evidence_by_role.values()
        if str(getattr(ev, "transport_policy_sha256", "") or "")
    }
    if len(acquired_policies) > 1:
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            constituents=tuple(statuses),
            notes=("acquired constituents disagree on the transport policy digest",),
            refusal="TTM_TRANSPORT_POLICY_MISMATCH",
        )
    if acquired_policies:
        acquired_policy = next(iter(acquired_policies))
        if transport_policy_sha256 and transport_policy_sha256 != acquired_policy:
            return SecQualificationReport(
                policy=policy.value, sec_enforced=True,
                overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
                constituents=tuple(statuses),
                notes=("caller transport policy differs from the acquired transport",),
                refusal="TTM_TRANSPORT_POLICY_MISMATCH",
            )
        transport_policy_sha256 = acquired_policy
    elif capability is not None and str(
        getattr(capability, "transport_policy_sha256", "") or ""
    ):
        # A production capability that claims a transport policy cannot be
        # validated against an acquisition that recorded none.
        return SecQualificationReport(
            policy=policy.value, sec_enforced=True,
            overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
            constituents=tuple(statuses),
            notes=("capability claims a transport policy but acquisitions recorded none",),
            refusal="TTM_TRANSPORT_POLICY_MISMATCH",
        )

    bundle_claim = (
        str(getattr(capability, "trust_bundle_sha256", "") or "")
        if capability is not None else ""
    )
    if bundle_claim or require_trust_bundle:
        from analysis.ttm_production_identity import trust_bundle_from_evidence

        bundle_source = (
            str(expected_source_sha256)
            if expected_source_sha256 is not None
            else str(getattr(capability, "source_sha256", "") or "")
        )
        try:
            derived_bundle = trust_bundle_from_evidence(
                bundle_source, tuple(evidence_by_role.values()),
                transport_policy_sha256=transport_policy_sha256,
            )
        except Exception as exc:  # noqa: BLE001 - underivable bundle is a refusal
            return SecQualificationReport(
                policy=policy.value, sec_enforced=True,
                overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
                constituents=tuple(statuses),
                notes=(
                    "trust bundle cannot be independently derived from the acquired "
                    f"artifacts ({type(exc).__name__})",
                ),
                refusal="TTM_TRUST_BUNDLE_MISMATCH",
            )
        if derived_bundle != bundle_claim:
            return SecQualificationReport(
                policy=policy.value, sec_enforced=True,
                overall=OverallSecStatus.SEC_EVIDENCE_REJECTED, ttm_value=None,
                constituents=tuple(statuses),
                notes=(
                    "capability trust-bundle digest differs from the artifacts the "
                    "Gate acquired",
                ),
                refusal="TTM_TRUST_BUNDLE_MISMATCH",
            )

    return SecQualificationReport(
        policy=policy.value, sec_enforced=True,
        overall=OverallSecStatus.SEC_EVIDENCE_QUALIFIED, ttm_value=ttm_value,
        constituents=tuple(statuses),
        notes=(
            "all constituents PROCESS_ATTESTED (process-local; not SEC-origin)"
            + ("; all TTM constituents matched acquired XBRL facts" if fact is not None else ""),
        ),
        fact_verification=fact,
    )


def _obs(constituent: Any) -> Any:
    from types import SimpleNamespace
    return SimpleNamespace(provenance=SimpleNamespace(
        cik=str(constituent.cik), accession_number=str(constituent.accession_number),
        form=str(constituent.form)))


__all__ = [
    "ConstituentSecStatus",
    "ProductionPolicyMissing",
    "ProductionSecDecision",
    "SecEvidenceRequirement",
    "enforce_production_sec_evidence",
    "OverallSecStatus",
    "SecEvidencePolicy",
    "SecQualificationReport",
    "evaluate_ttm_sec_evidence",
]


class ProductionPolicyMissing(RuntimeError):
    """Production SEC-evidence policy was not supplied (fail-closed)."""


@dataclass(frozen=True)
class SecEvidenceRequirement:
    """Explicit production SEC-evidence policy + evidence for one Reverse DCF run.

    ``policy`` is required for enforcement; ``None`` is treated as a missing
    policy at the production boundary. ``qualified``-style fields are deliberately
    absent: the gate recomputes the verdict and never trusts a caller flag.

    ``fiscal_progression_ok`` is a *declaration*, not authorization. It can only
    veto (a ``False`` declaration always refuses); the Gate re-derives fiscal
    progression from ``composition_with_selection`` and the signed proof digest,
    so setting it ``True`` cannot authorize invalid or absent proof.
    """

    policy: Optional[SecEvidencePolicy] = None
    composition_with_selection: Any = None
    acquirer: Any = None
    fiscal_progression_ok: bool = False
    #: Company Facts source digest the production builder used to extract the
    #: selected observations. Optional for lower-level callers; when supplied,
    #: T304 requires every selected observation to carry this exact digest.
    fact_source_sha256: Optional[str] = None
    #: T308 production-issued capability binding the live composition, request
    #: identity and exact Company Facts source bytes.
    capability: Any = None
    #: M-1: canonical transport-policy digest the builder used. The Gate binds it
    #: into its own trust-bundle re-derivation; a caller cannot supply this to
    #: authorize different transport execution.
    transport_policy_sha256: str = ""


@dataclass(frozen=True)
class ProductionSecDecision:
    enforced: bool
    status: str
    qualified: bool
    ttm_value: Optional[float] = None
    refusal: str = ""
    report: Any = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "sec_enforced": self.enforced,
            "status": self.status,
            "qualified": self.qualified,
            "refusal": self.refusal,
            "process_local_attestation": True,
            "sec_origin_authenticated": False,
            "companyfacts_authenticated": False,
        }


def enforce_production_sec_evidence(
    requirement: Optional[SecEvidenceRequirement],
    *,
    expected_ttm_value: Optional[float] = None,
    ttm_rel_tol: float = 1e-6,
    expected_request_identity: Any = None,
    request_context: Any = None,
    require_trust_bundle: Optional[bool] = None,
) -> ProductionSecDecision:
    """Recompute the SEC-evidence verdict for a production Reverse DCF run.

    Never trusts a caller-supplied status/qualified flag. Missing policy on an
    explicitly-enforcing request fails closed; an explicit DISABLED policy is
    legacy (labelled non-enforced). ENABLED never falls back to legacy.

    The requirement's ``fiscal_progression_ok`` is a fail-closed declaration
    only: the Gate re-derives fiscal progression from the retained composition
    and the signed proof digest, and a declaration can veto but never authorize.
    """
    if requirement is None:
        return ProductionSecDecision(
            enforced=False, status="LEGACY_NOT_ENFORCED", qualified=False,
            refusal="NO_SEC_EVIDENCE_REQUIREMENT")
    if requirement.policy is None:
        return ProductionSecDecision(
            enforced=True, status="POLICY_MISSING", qualified=False,
            refusal="MISSING_POLICY")
    if requirement.policy is SecEvidencePolicy.DISABLED:
        return ProductionSecDecision(
            enforced=False, status="LEGACY_NOT_ENFORCED", qualified=False,
            refusal="EXPLICIT_LEGACY")
    if requirement.composition_with_selection is None or requirement.acquirer is None:
        return ProductionSecDecision(
            enforced=True, status="SEC_EVIDENCE_REJECTED", qualified=False,
            refusal="MISSING_EVIDENCE")

    report = evaluate_ttm_sec_evidence(
        requirement.composition_with_selection,
        policy=SecEvidencePolicy.ENABLED,
        acquirer=requirement.acquirer,
        fiscal_progression_ok=bool(getattr(requirement, "fiscal_progression_ok", False)),
        expected_source_sha256=getattr(requirement, "fact_source_sha256", None),
        capability=getattr(requirement, "capability", None),
        expected_request_identity=expected_request_identity,
        request_context=request_context,
        require_capability=True,
        require_trust_bundle=require_trust_bundle,
        transport_policy_sha256=str(
            getattr(requirement, "transport_policy_sha256", "") or ""
        ),
    )
    if not report.qualified:
        return ProductionSecDecision(
            enforced=True, status=report.overall.value, qualified=False,
            refusal=(getattr(report, "refusal", "") or "SEC_EVIDENCE_REJECTED"),
            report=report)

    if (expected_ttm_value is not None and report.ttm_value is not None
            and abs(report.ttm_value - expected_ttm_value)
            > ttm_rel_tol * max(1.0, abs(expected_ttm_value))):
        return ProductionSecDecision(
            enforced=True, status="CONFLICTING_EVIDENCE", qualified=False,
            refusal="TTM_VALUE_MISMATCH", report=report)

    return ProductionSecDecision(
        enforced=True, status=report.overall.value, qualified=True,
        ttm_value=report.ttm_value, report=report)
