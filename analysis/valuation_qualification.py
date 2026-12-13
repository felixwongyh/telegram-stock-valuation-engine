"""analysis/valuation_qualification.py — T18-A04 valuation evidence boundary.

Why this module exists
----------------------
T18-A03 proved that a SEC fact can be *authenticated* (M1), *restatement-qualified*
(M2), *concept-authorized* (M3) and *temporally qualified* (M4). Those guarantees
lived in modules no valuation code imported. The reverse DCF read
``ttm.revenue`` / ``ttm.shares_outstanding`` / ``market.current_price`` with only
a finiteness/positivity check — a fact entered the valuation because it existed,
not because the evidence chain had authorized it.

This module is the missing join. It is a **thin composition boundary**: it does
not re-implement any M1–M4 rule. For each valuation input it asks the real M2/M3/M4
code whether the supplied evidence authorizes that exact fact for this exact
valuation snapshot, and returns a single fail-closed verdict.

Governing principle
-------------------
宁可少一个 SOLVED，也不能多一个错误的 SOLVED — better to refuse an input than to
admit an uncertain one. Every path here fails closed: a missing, malformed,
duck-typed, contradictory or temporally-invalid evidence bundle yields a non-
``QUALIFIED`` verdict, and a non-``QUALIFIED`` verdict blocks the input.

Trust model (matches ``analysis.verified_fact``)
------------------------------------------------
The evidence is a *claim that travels with the input*, never an authority. This
boundary re-runs the real M2/M3/M4 code on it at gate time; it never trusts a
carried boolean, a carried value, or a duck-typed object. The number that reaches
the valuation must equal the number the qualified observation states.

What this module does NOT do
----------------------------
* It does not fetch SEC data. Evidence is supplied by the caller (as SOTP supplies
  verified segment facts). Fetching is M1's job.
* It does not change any formula, SOLVED threshold, or default-path behavior. It is
  opt-in: callers that supply no context see no change (see ``ReverseDCFModel``).
* It does not decide SOLVED. ``QUALIFIED`` is a *precondition* for a valuation
  input, never a valuation outcome.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from config import get_logger
from data import filing_facts as _ff
from data import pit_cutoff_resolver as _m4
from data import sec_concept_resolver as _m3

log = get_logger("analysis.valuation_qualification")


class QualificationStatus(str, Enum):
    """Fail-closed disposition of one valuation input.

    ``QUALIFIED`` is the only value that permits the input into the valuation.
    The other three are distinct because they demand different remediation and
    different reporting — collapsing them into one "not qualified" would hide
    *why* a valuation could not be produced.
    """

    QUALIFIED = "qualified"
    REJECTED = "rejected"                # a layer actively refused the evidence
    UNRESOLVED = "unresolved"            # evidence present but undecidable
    MISSING_EVIDENCE = "missing_evidence"  # no evidence supplied for a required input


#: Reasons that mean "the evidence itself was absent", as opposed to a layer
#: refusing a present-but-bad fact. Used to distinguish MISSING_EVIDENCE from
#: REJECTED when an observation fails on its own structural checks.
_MISSING_CODES = frozenset({
    "AVAILABILITY_MISSING",
    "UNKNOWN_PUBLICATION_TIME",
    "SOURCE_EVIDENCE_MISSING",
    "SOURCE_SHA256_MISSING",
    "VALUE_MISSING",
    "FILING_DATE_MISSING",
    "PERIOD_END_MISSING",
})


@dataclass(frozen=True)
class InputQualification:
    """The verdict for one named valuation input.

    ``reason_codes`` are the *underlying layers'* stable codes (M2
    ``FilingFactReasonCode``, M3 ``ConceptReasonCode``, M4 ``PitCutoffReasonCode``)
    — this module invents no vocabulary where an authoritative one exists.
    ``qualified_value`` is the exact value the qualified observation states, so a
    consumer can prove the number it uses is the number the evidence authorized.
    """

    input_name: str
    status: QualificationStatus
    reason_codes: Tuple[str, ...] = ()
    detail: str = ""
    qualified_value: Optional[float] = None
    lineage: Tuple[str, ...] = ()
    #: For a derived metric, the per-source verdicts, so a consumer can bind each
    #: component's qualified value to the statement field the model will read.
    components: Tuple["InputQualification", ...] = ()

    @property
    def qualified(self) -> bool:
        return self.status is QualificationStatus.QUALIFIED

    def as_dict(self) -> Dict[str, Any]:
        d = {
            "input": self.input_name,
            "status": self.status.value,
            "reason_codes": list(self.reason_codes),
            "detail": self.detail,
            "qualified_value": self.qualified_value,
            "lineage": list(self.lineage),
        }
        if self.components:
            d["components"] = [c.as_dict() for c in self.components]
        return d

    def note(self) -> str:
        codes = ",".join(self.reason_codes) if self.reason_codes else "-"
        return f"{self.input_name}: {self.status.value} [{codes}] {self.detail}".strip()


@dataclass(frozen=True)
class QualifiedInputs:
    """The qualification of every core reverse-DCF input for one snapshot.

    ``ok`` is True only when every required input is ``QUALIFIED``. ``failed``
    names each non-qualified input so a refusal is never silent.
    """

    verdicts: Dict[str, InputQualification] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return bool(self.verdicts) and all(v.qualified for v in self.verdicts.values())

    @property
    def failed(self) -> List[InputQualification]:
        return [v for v in self.verdicts.values() if not v.qualified]

    def get(self, name: str) -> Optional[InputQualification]:
        return self.verdicts.get(name)

    def value_of(self, name: str) -> Optional[float]:
        v = self.verdicts.get(name)
        return v.qualified_value if v and v.qualified else None

    def reason_summary(self) -> str:
        return "；".join(v.note() for v in self.failed)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "inputs": {name: v.as_dict() for name, v in sorted(self.verdicts.items())},
        }


# ---------------------------------------------------------------------------
# Runtime-type guards: the evidence must be a real M2/M3 object, not a duck type.
# A duck-typed stand-in can satisfy attribute access while lying about every
# field; the layers already defend against this, but we refuse early so the
# failure is attributed here rather than deep inside a layer.
# ---------------------------------------------------------------------------


def _is_real_observation(obj: Any) -> bool:
    return isinstance(obj, _ff.FilingFactObservation)


def _is_real_mapping_decision(obj: Any) -> bool:
    return isinstance(obj, _m3.MappingDecision)


def _finite(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _classify_failure(codes: Tuple[str, ...]) -> QualificationStatus:
    """Distinguish "no evidence" from "evidence that a layer refused".

    If *every* code is a missing-evidence code the input had no usable evidence;
    any other code means a present fact was refused and the verdict is REJECTED.
    An empty code set is treated as UNRESOLVED (undecidable), never QUALIFIED.
    """
    if not codes:
        return QualificationStatus.UNRESOLVED
    if all(c in _MISSING_CODES for c in codes):
        return QualificationStatus.MISSING_EVIDENCE
    return QualificationStatus.REJECTED


# ---------------------------------------------------------------------------
# Core: qualify a single filing-dated observation for a valuation snapshot.
# ---------------------------------------------------------------------------


def qualify_fact(
    *,
    input_name: str,
    observation: Any,
    cutoff: Any,
    mapping_decision: Any,
    require_concept_mapping: bool = True,
    policy: Any = _ff.FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
) -> InputQualification:
    """Decide whether ``observation`` may enter the valuation as ``input_name``.

    Runs, in order and fail-closed:

    1. Runtime type — the observation must be a real
       :class:`data.filing_facts.FilingFactObservation` and, when required, the
       mapping a real :class:`data.sec_concept_resolver.MappingDecision`.
    2. M2 admissibility — ``observation.issues()`` (provenance/value/temporal).
    3. M2 eligibility — :func:`data.filing_facts.check_eligibility` (restatement +
       availability vs the cutoff, conservative floor).
    4. M3 identity — the mapping must be accepted (EXACT/ACCEPTED) and its
       concept identity must bind to the observation's concept.
    5. M4 temporal — :func:`data.pit_cutoff_resolver.resolve_cutoff_eligibility`
       must be ``ELIGIBLE``.

    Only when all five pass is the fact ``QUALIFIED`` and its value returned.
    """
    # 1. Runtime type — never accept a duck-typed stand-in.
    if observation is None:
        return InputQualification(
            input_name, QualificationStatus.MISSING_EVIDENCE,
            detail="no observation supplied for this input",
        )
    if not _is_real_observation(observation):
        return InputQualification(
            input_name, QualificationStatus.REJECTED,
            reason_codes=("OBSERVATION_NOT_REAL_TYPE",),
            detail=f"observation is {type(observation).__name__}, not FilingFactObservation",
        )
    if require_concept_mapping:
        if mapping_decision is None:
            return InputQualification(
                input_name, QualificationStatus.MISSING_EVIDENCE,
                reason_codes=("CONCEPT_MAPPING_MISSING",),
                detail="no concept mapping supplied; identity unproven",
            )
        if not _is_real_mapping_decision(mapping_decision):
            return InputQualification(
                input_name, QualificationStatus.REJECTED,
                reason_codes=("MAPPING_NOT_REAL_TYPE",),
                detail=(
                    f"mapping is {type(mapping_decision).__name__}, "
                    "not MappingDecision"
                ),
            )

    # 2. M2 admissibility (single authoritative validator).
    obs_issues = tuple(observation.issues())
    if obs_issues:
        codes = tuple(i.code.value for i in obs_issues)
        return InputQualification(
            input_name, _classify_failure(codes),
            reason_codes=codes,
            detail="M2 observation inadmissible: "
            + "; ".join(f"{i.code.value}: {i.detail}" for i in obs_issues),
        )

    # 3. M2 eligibility (restatement qualification + availability floor).
    elig = _ff.check_eligibility(observation, cutoff)
    if not elig.eligible:
        codes = tuple(elig.codes())
        return InputQualification(
            input_name, _classify_failure(codes),
            reason_codes=codes,
            detail="M2 eligibility refused: " + ",".join(codes),
        )

    # 4. M3 concept identity authorization.
    if require_concept_mapping:
        if not mapping_decision.accepted:
            raw = tuple(getattr(mapping_decision, "reason_codes", ()) or ())
            codes = tuple(
                (c.value if hasattr(c, "value") else str(c)) for c in raw
            ) or ("CONCEPT_MAPPING_NOT_ACCEPTED",)
            return InputQualification(
                input_name, QualificationStatus.REJECTED,
                reason_codes=codes,
                detail=f"concept mapping status={mapping_decision.status.value}",
            )
        # The mapping must be for the same concept the observation carries: an
        # authorized mapping for a *different* concept proves nothing about this
        # fact. Compare the source local name (the observation's concept) against
        # the mapping's own source qname/local name.
        bind_ok, bind_detail = _mapping_binds_to_observation(mapping_decision, observation)
        if not bind_ok:
            return InputQualification(
                input_name, QualificationStatus.REJECTED,
                reason_codes=("CONCEPT_IDENTITY_UNBOUND",),
                detail=bind_detail,
            )

    # 5. M4 temporal eligibility (the authoritative cutoff layer).
    verdict = _m4.resolve_cutoff_eligibility(
        observation,
        cutoff,
        m2_eligibility=elig,
        mapping_decision=mapping_decision,
        policy=policy,
        require_concept_mapping=require_concept_mapping,
    )
    if verdict.status is not _m4.CutoffStatus.ELIGIBLE:
        codes = tuple(c.value for c in verdict.reason_codes)
        return InputQualification(
            input_name,
            (QualificationStatus.REJECTED
             if verdict.status is _m4.CutoffStatus.INELIGIBLE
             else _classify_failure(codes)),
            reason_codes=codes,
            detail=f"M4 cutoff {verdict.status.value}: {verdict.detail}".strip(),
        )

    # Qualified. The value that may enter the valuation is the observation's own,
    # proven finite and equal to what M4 recorded.
    value = verdict.value if verdict.value is not None else observation.value
    if not _finite(value):
        return InputQualification(
            input_name, QualificationStatus.UNRESOLVED,
            reason_codes=("QUALIFIED_VALUE_NON_FINITE",),
            detail=f"qualified value {value!r} is not finite",
        )
    if _finite(observation.value) and not _values_equal(value, observation.value):
        # M4 rounds to 10 dp; a mismatch beyond that means the layers disagree.
        return InputQualification(
            input_name, QualificationStatus.UNRESOLVED,
            reason_codes=("QUALIFIED_VALUE_MISMATCH",),
            detail=f"M4 value {value!r} != observation value {observation.value!r}",
        )

    lineage = (
        f"cik={observation.provenance.cik}",
        f"accession={observation.provenance.accession_number}",
        f"form={observation.provenance.form}",
        f"concept={observation.provenance.concept}",
        f"period_end={observation.provenance.period_end.isoformat()}",
        f"filed={observation.provenance.filed.isoformat()}",
        f"availability={verdict.availability_utc.isoformat() if verdict.availability_utc else '-'}",
    )
    return InputQualification(
        input_name, QualificationStatus.QUALIFIED,
        qualified_value=float(value),
        lineage=lineage,
        detail="M2+M3+M4 authorized",
    )


def _values_equal(a: Any, b: Any) -> bool:
    """Equality tolerant of M4's 10-dp rounding but not of a real difference."""
    if not (_finite(a) and _finite(b)):
        return False
    return round(float(a), 10) == round(float(b), 10)


def _mapping_binds_to_observation(
    mapping_decision: Any, observation: Any
) -> Tuple[bool, str]:
    """True only when the authorized mapping is for the observation's concept.

    An accepted mapping for concept X does not authorize a fact about concept Y.
    We compare the mapping's own source qname/local name (from its bound identity
    evidence) to the observation's concept. A mapping that carries no readable
    source identity cannot be shown to bind, so it fails closed.
    """
    source = getattr(mapping_decision, "source", None)
    src_qname = getattr(source, "qname", None) if source is not None else None
    obs_concept = observation.provenance.concept
    if not obs_concept:
        return False, "observation carries no concept"
    if not src_qname:
        return False, "mapping carries no source concept identity"
    # Compare local names on both sides: the observation may carry a bare local
    # name ("Revenues") while the mapping carries the prefixed qname
    # ("us-gaap:Revenues"); both denote the same concept only if the local names
    # agree. A differing local name is a different concept and is refused.
    obs_local = obs_concept.split(":")[-1]
    src_local = src_qname.split(":")[-1]
    if obs_concept == src_qname or obs_local == src_local:
        return True, ""
    return False, (
        f"mapping source {src_qname!r} does not authorize "
        f"observation concept {obs_concept!r}"
    )


# ---------------------------------------------------------------------------
# Derived metric: FCF is qualified by the conjunction of its material sources.
# ---------------------------------------------------------------------------


def qualify_derived_fcf(
    *,
    input_name: str = "free_cash_flow",
    components: Dict[str, Any],
    cutoffs: Dict[str, Any],
    mappings: Dict[str, Any],
    policy: Any = _ff.FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
) -> InputQualification:
    """Qualify a derived FCF from its material source facts.

    A derived metric is NOT qualified because its arithmetic is valid. It is
    qualified only if *every* material source fact is itself qualified. ``components``
    maps a source-field name to its ``FilingFactObservation``; ``cutoffs`` and
    ``mappings`` map the same names to that fact's cutoff and concept mapping.

    One rejected or unresolved source poisons the whole metric: the failure is
    reported under ``input_name`` with the offending source named, and the value
    is withheld. Lineage is the union of the qualified sources' lineage.
    """
    if not components:
        return InputQualification(
            input_name, QualificationStatus.MISSING_EVIDENCE,
            detail="no source facts supplied for derived metric",
        )
    # The same cutoff policy must govern every fact of a snapshot. If the caller
    # supplies differing cutoffs we do NOT reconcile them silently — mixing
    # temporal bases is exactly the contamination this boundary exists to stop.
    cutoff_values = [repr(cutoffs.get(k)) for k in components]
    if len(set(cutoff_values)) > 1:
        return InputQualification(
            input_name, QualificationStatus.REJECTED,
            reason_codes=("MIXED_CUTOFFS",),
            detail="derived metric spans facts with different cutoffs: "
            + ", ".join(f"{k}={cutoffs.get(k)!r}" for k in components),
        )

    sub_verdicts: List[InputQualification] = []
    lineage: List[str] = []
    for name, obs in sorted(components.items()):
        v = qualify_fact(
            input_name=name,
            observation=obs,
            cutoff=cutoffs.get(name),
            mapping_decision=mappings.get(name),
            policy=policy,
        )
        sub_verdicts.append(v)
        if v.qualified:
            lineage.extend(f"{name}:{l}" for l in v.lineage)

    failed = [v for v in sub_verdicts if not v.qualified]
    if failed:
        # Report every failing source's codes, prefixed by the source name so the
        # poisoning fact is unambiguous.
        codes: List[str] = []
        for v in failed:
            codes.extend(v.reason_codes or (f"{v.input_name.upper()}_UNQUALIFIED",))
        # Worst status wins: a REJECTED source dominates an UNRESOLVED one.
        statuses = {v.status for v in failed}
        status = (
            QualificationStatus.REJECTED
            if QualificationStatus.REJECTED in statuses
            else (QualificationStatus.UNRESOLVED
                  if QualificationStatus.UNRESOLVED in statuses
                  else QualificationStatus.MISSING_EVIDENCE)
        )
        return InputQualification(
            input_name, status,
            reason_codes=tuple(codes),
            detail="derived metric poisoned by unqualified source(s): "
            + "; ".join(v.note() for v in failed),
        )

    return InputQualification(
        input_name, QualificationStatus.QUALIFIED,
        lineage=tuple(lineage),
        components=tuple(sub_verdicts),
        detail=f"all {len(sub_verdicts)} material sources qualified",
    )


# ---------------------------------------------------------------------------
# Snapshot-level composition: the whole reverse-DCF input set at one cutoff.
# ---------------------------------------------------------------------------


@dataclass
class ValuationEvidenceContext:
    """Supplied evidence for one valuation snapshot (opt-in).

    Each entry binds a valuation input name to the M2 observation, its M3 concept
    mapping, and (for derived metrics) the source facts. ``cutoff`` is the single
    valuation as-of instant for the snapshot; every fact is judged against it, so
    one snapshot never mixes temporal bases.
    """

    cutoff: Any
    facts: Dict[str, Any] = field(default_factory=dict)          # name -> observation
    mappings: Dict[str, Any] = field(default_factory=dict)       # name -> MappingDecision
    derived: Dict[str, Dict[str, Any]] = field(default_factory=dict)  # name -> {src->obs}
    derived_mappings: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    require_concept_mapping: bool = True
    policy: Any = _ff.FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY
    # T29 target binding: the context must identify the exact security and
    # share-count basis it supports. Missing values fail closed in the builder.
    ticker: Optional[str] = None
    security_identifier: Optional[str] = None
    fx_conversions: Optional[Mapping[str, Any]] = None
    share_basis: Optional[str] = None
    share_concept: Optional[str] = None
    provenance_digest: Optional[str] = None
    # T31: the explicit reporting currency of the evidence snapshot. A missing
    # or unverified currency is a refusal, never an implicit USD assumption.
    currency: Optional[str] = None
    # Immutable source records established by ingestion: accession ->
    # {cik, period_end, filed, source_sha256}. A context without a matching
    # record cannot be qualified.
    source_records: Dict[str, Any] = field(default_factory=dict)
    # T35: digest of the complete valuation data snapshot (TTM, annual,
    # quarterly, market) this context authorizes.  A context is reusable only
    # while the data the model will read hashes to this exact value.
    valuation_input_digest: Optional[str] = None


def qualify_valuation_inputs(
    context: ValuationEvidenceContext,
) -> QualifiedInputs:
    """Qualify every core reverse-DCF input supplied in ``context``.

    Required inputs are ``revenue``, ``shares_outstanding`` and ``free_cash_flow``.
    A required input absent from the context is ``MISSING_EVIDENCE`` — never
    silently treated as qualified. ``price`` is market data, not a SEC fact; it is
    documented as out of evidence scope and is NOT included here (its finiteness
    remains the model's own check).
    """
    required = ("revenue", "shares_outstanding", "free_cash_flow")
    verdicts: Dict[str, InputQualification] = {}

    for name in ("revenue", "shares_outstanding"):
        verdicts[name] = qualify_fact(
            input_name=name,
            observation=context.facts.get(name),
            cutoff=context.cutoff,
            mapping_decision=context.mappings.get(name),
            require_concept_mapping=context.require_concept_mapping,
            policy=context.policy,
        )

    derived_sources = context.derived.get("free_cash_flow")
    if derived_sources is None:
        verdicts["free_cash_flow"] = InputQualification(
            "free_cash_flow", QualificationStatus.MISSING_EVIDENCE,
            detail="no source facts supplied for derived free cash flow",
        )
    else:
        verdicts["free_cash_flow"] = qualify_derived_fcf(
            components=derived_sources,
            cutoffs={k: context.cutoff for k in derived_sources},
            mappings=context.derived_mappings.get("free_cash_flow", {}),
            policy=context.policy,
        )

    # Every required input must be present and qualified.
    for name in required:
        if name not in verdicts:
            verdicts[name] = InputQualification(
                name, QualificationStatus.MISSING_EVIDENCE,
                detail="required input not supplied",
            )
    return QualifiedInputs(verdicts=verdicts)


__all__ = [
    "InputQualification",
    "QualificationStatus",
    "QualifiedInputs",
    "ValuationEvidenceContext",
    "qualify_derived_fcf",
    "qualify_fact",
    "qualify_valuation_inputs",
]
