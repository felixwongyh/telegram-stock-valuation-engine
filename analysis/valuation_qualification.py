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

import dataclasses
import math
from dataclasses import dataclass, field
from datetime import timedelta
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Tuple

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
    #: T268 SEC evidence trust dimension (fiscal progression vs submission
    #: binding vs process attestation vs qualification). ``None`` = not assessed.
    sec_evidence: Optional[Any] = None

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
        if self.sec_evidence is not None:
            d["sec_evidence"] = getattr(self.sec_evidence, "status", None)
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
            lineage.extend(f"{name}:{ln}" for ln in v.lineage)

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


# ---------------------------------------------------------------------------
# T151: derived four-quarter TTM FCF qualification (additive, fail-closed).
# ---------------------------------------------------------------------------

_TTM_CAPEX_CONCEPTS = frozenset({
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PaymentsToAcquireProductiveAssets",
    "PaymentsForCapitalImprovements",
    "PaymentsToAcquireOtherPropertyPlantAndEquipment",
})
_TTM_COMPONENTS = ("EBIT", "D_AND_A", "CAPEX", "INCOME_TAX", "PRETAX")
#: T153: fixed Operating-NWC concept→role allowlist, mirroring T142/T143 ``nwc_derivation``.
#: Roles are derived here, never taken from caller ``included_concepts``.
_TTM_NWC_ASSETS = frozenset({
    "AccountsReceivableNetCurrent", "AccountsReceivableGrossCurrent", "ReceivablesNetCurrent",
    "InventoryNet", "PrepaidExpenseCurrent",
})
_TTM_NWC_LIABILITIES = frozenset({
    "AccountsPayableCurrent", "AccountsPayableTradeCurrent", "AccruedLiabilitiesCurrent",
    "ContractWithCustomerLiabilityCurrent", "DeferredRevenueCurrent",
})
_TTM_NWC_ROLE = {**{c: "asset" for c in _TTM_NWC_ASSETS}, **{c: "liability" for c in _TTM_NWC_LIABILITIES}}
_TTM_NWC_OVERLAP = (
    ("AMBIGUOUS_AR", frozenset({"AccountsReceivableNetCurrent", "AccountsReceivableGrossCurrent", "ReceivablesNetCurrent"})),
    ("AMBIGUOUS_AP", frozenset({"AccountsPayableCurrent", "AccountsPayableTradeCurrent"})),
    ("AMBIGUOUS_CONTRACT_LIABILITY", frozenset({"ContractWithCustomerLiabilityCurrent", "DeferredRevenueCurrent"})),
)
_TTM_NWC_CORE_ASSET = frozenset({"AccountsReceivableNetCurrent", "AccountsReceivableGrossCurrent", "ReceivablesNetCurrent"})
_TTM_NWC_CORE_LIABILITY = frozenset({"AccountsPayableCurrent", "AccountsPayableTradeCurrent"})
_TTM_ANNUAL_DAYS = 350


def _ttm_local(concept: Any) -> str:
    return str(concept or "").split(":")[-1]


_TTM_METHOD = {1: "reported_standalone", 2: "ytd_difference", 3: "ytd_difference", 4: "annual_minus_ytd"}


def _ttm_component_total(component: Any):
    """Recompute a component's TTM, re-applying the T150C lineage invariants (T153).

    A caller can construct an ``FCFEvidenceBundle`` directly and bypass the T150C
    builder, so the qualification layer re-validates period_start/duration/prior-
    boundary/unrelated-source/duplicate/arithmetic before trusting the derivation.
    """
    by_end: Dict[Any, Any] = {}
    for o in component.raw_observations:
        pe = o.provenance.period_end
        if pe in by_end:
            return None, "DUPLICATE_SOURCE_PERIOD"
        by_end[pe] = o
    required_ends = set()
    for q in component.quarters:
        required_ends.add(q.period_end)
        if q.fiscal_quarter != 1:
            required_ends.add(q.period_start - timedelta(days=1))
    for pe in by_end:
        if pe not in required_ends:
            return None, "UNRELATED_SOURCE"
    total = 0.0
    for q in sorted(component.quarters, key=lambda x: (x.fiscal_year, x.fiscal_quarter)):
        fq = q.fiscal_quarter
        cur = by_end.get(q.period_end)
        if cur is None:
            return None, f"Q{fq}_MISSING_SOURCE"
        if q.calculation_method != _TTM_METHOD.get(fq):
            return None, f"Q{fq}_METHOD_MISMATCH"
        cps = cur.provenance.period_start
        dur = (cur.provenance.period_end - cps).days if cps is not None else None
        if fq == 1:
            if cps != q.period_start:
                return None, "Q1_PERIOD_START_MISMATCH"
            if dur is None or not (0 < dur < _TTM_ANNUAL_DAYS):
                return None, "Q1_DURATION_MISMATCH"
            qv = float(cur.value)
            if abs(float(q.value) - qv) > 1e-6:
                return None, "Q1_NORMALIZED_QUARTER_VALUE_MISMATCH"
            total += qv
        else:
            prior = by_end.get(q.period_start - timedelta(days=1))
            if prior is None:
                return None, f"Q{fq}_MISSING_PRIOR_SOURCE"
            if cps != prior.provenance.period_start:
                return None, f"Q{fq}_PERIOD_START_MISMATCH"
            if fq == 4:
                if dur is None or dur < _TTM_ANNUAL_DAYS:
                    return None, "Q4_DURATION_MISMATCH"
            elif dur is None or not (0 < dur < _TTM_ANNUAL_DAYS):
                return None, f"Q{fq}_DURATION_MISMATCH"
            qv = float(cur.value) - float(prior.value)
            if abs(float(q.value) - qv) > 1e-6:
                return None, f"Q{fq}_NORMALIZED_QUARTER_VALUE_MISMATCH"
            total += qv
    return total, None


def _ttm_reconstruct_nwc(observations, included_concepts):
    """Reconstruct Operating NWC from qualified raw facts using the fixed allowlist.

    Semantic asset/liability roles come from ``_TTM_NWC_ROLE`` — never from caller
    ``included_concepts``. Declared descriptors are validated for support + role
    consistency only; the reconstruction reads the genuine raw facts.
    """
    for entry in included_concepts or ():
        concept, role = entry
        local = _ttm_local(concept)
        fixed = _TTM_NWC_ROLE.get(local)
        if fixed is None:
            return None, f"NWC_CONCEPT_UNSUPPORTED:{local}"
        if role != fixed:
            return None, f"NWC_ROLE_MISMATCH:{local}"
    if not observations:
        return None, "NWC_NO_OBSERVATIONS"
    seen = set()
    total = 0.0
    for o in observations:
        local = _ttm_local(o.provenance.concept)
        fixed = _TTM_NWC_ROLE.get(local)
        if fixed is None:
            return None, f"NWC_CONCEPT_UNSUPPORTED:{local}"
        if local in seen:
            return None, f"NWC_DUPLICATE_COMPONENT:{local}"
        seen.add(local)
        total += float(o.value) if fixed == "asset" else -float(o.value)
    for code, group in _TTM_NWC_OVERLAP:
        if len({_ttm_local(c) for c in group} & seen) > 1:
            return None, code
    if not (seen & _TTM_NWC_CORE_ASSET):
        return None, "NWC_MISSING_CORE_ASSET"
    if not (seen & _TTM_NWC_CORE_LIABILITY):
        return None, "NWC_MISSING_CORE_LIABILITY"
    return total, None


def qualify_ttm_fcf_evidence(
    *,
    bundle: Any,
    fcf: Any,
    cutoff: Any,
    mappings: Dict[str, Any],
    policy: Any = _ff.FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
) -> InputQualification:
    """Qualify a four-quarter derived-TTM FCF from genuine raw observations.

    Additive and fail-closed. Every raw ``FilingFactObservation`` retained by the
    T149/T150C bundle is qualified through the existing :func:`qualify_fact`
    (no new trust model, no attestation minted); the quarterly derivation, TTM
    aggregation, tax rate, NOPAT and FCF are then independently recomputed from
    those raws and reconciled with the supplied ``fcf`` result. Arithmetic alone
    never yields QUALIFIED — an unqualified source poisons the whole metric.
    """
    name = "free_cash_flow"
    if bundle is None or fcf is None:
        return InputQualification(name, QualificationStatus.MISSING_EVIDENCE, detail="bundle/fcf missing")
    if str(getattr(bundle, "cik", "")) != str(getattr(fcf, "cik", "")):
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("CIK_MISMATCH",))
    comps = {c.name: c for c in bundle.components}
    missing = [n for n in _TTM_COMPONENTS if n not in comps]
    if missing:
        return InputQualification(
            name, QualificationStatus.MISSING_EVIDENCE,
            reason_codes=tuple(f"MISSING_{n}" for n in missing),
        )

    sub: List[InputQualification] = []
    codes: List[str] = []
    for comp_name in _TTM_COMPONENTS:
        comp = comps[comp_name]
        if not comp.raw_observations:
            codes.append(f"{comp_name}_RAW_MISSING")
        for i, o in enumerate(comp.raw_observations):
            v = qualify_fact(
                input_name=f"{comp_name}_RAW{i}", observation=o, cutoff=cutoff,
                mapping_decision=mappings.get(_ttm_local(o.provenance.concept)), policy=policy,
            )
            sub.append(v)
            if not v.qualified:
                codes.extend(v.reason_codes or (f"{comp_name}_RAW_UNQUALIFIED",))
    for label, obs in (
        ("NWC_CURRENT", bundle.nwc.current.observations),
        ("NWC_PREVIOUS", bundle.nwc.previous.observations),
    ):
        if not obs:
            codes.append(f"{label}_MISSING")
        for i, o in enumerate(obs):
            v = qualify_fact(
                input_name=f"{label}_RAW{i}", observation=o, cutoff=cutoff,
                mapping_decision=mappings.get(_ttm_local(o.provenance.concept)), policy=policy,
            )
            sub.append(v)
            if not v.qualified:
                codes.extend(v.reason_codes or (f"{label}_UNQUALIFIED",))
    if codes:
        status = (
            QualificationStatus.REJECTED
            if any(c not in _MISSING_CODES for c in codes)
            else QualificationStatus.MISSING_EVIDENCE
        )
        return InputQualification(name, status, reason_codes=tuple(codes), detail="raw evidence unqualified")

    vals: Dict[str, float] = {}
    for comp_name in _TTM_COMPONENTS:
        total, err = _ttm_component_total(comps[comp_name])
        if err:
            return InputQualification(name, QualificationStatus.REJECTED, reason_codes=(f"{comp_name}_{err}",))
        if abs(total - float(comps[comp_name].ttm.value)) > 1e-6:
            return InputQualification(name, QualificationStatus.REJECTED, reason_codes=(f"{comp_name}_TTM_MISMATCH",))
        vals[comp_name] = total

    if _ttm_local(comps["CAPEX"].ttm.concept) not in _TTM_CAPEX_CONCEPTS:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("CAPEX_CONCEPT_UNSUPPORTED",))
    if vals["CAPEX"] < 0:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("CAPEX_SIGN_AMBIGUOUS",))
    if vals["CAPEX"] == 0 and not comps["CAPEX"].raw_observations:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("CAPEX_ZERO_UNSOURCED",))

    pretax, tax = vals["PRETAX"], vals["INCOME_TAX"]
    if pretax <= 0:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("PRETAX_NON_POSITIVE",))
    if tax < 0:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("TAX_BENEFIT_UNSUPPORTED",))
    rate = tax / pretax
    if not (0.0 <= rate <= 1.0):
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("TAX_RATE_OUT_OF_RANGE",))

    cur_nwc, err = _ttm_reconstruct_nwc(bundle.nwc.current.observations, bundle.nwc.result.included_concepts)
    if err:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=(err,))
    prev_nwc, err = _ttm_reconstruct_nwc(bundle.nwc.previous.observations, bundle.nwc.result.included_concepts)
    if err:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=(err,))
    sourced = {_ttm_local(o.provenance.concept) for o in bundle.nwc.current.observations} | {
        _ttm_local(o.provenance.concept) for o in bundle.nwc.previous.observations}
    for entry in bundle.nwc.result.included_concepts or ():
        local = _ttm_local(entry[0])
        if local not in sourced:
            return InputQualification(name, QualificationStatus.REJECTED, reason_codes=(f"NWC_MISSING_COMPONENT:{local}",))
    rcur = getattr(bundle.nwc.result, "current_nwc", None)
    rprev = getattr(bundle.nwc.result, "previous_nwc", None)
    if rcur is None or abs(cur_nwc - float(rcur)) > 1e-6:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("NWC_CURRENT_MISMATCH",))
    if rprev is None or abs(prev_nwc - float(rprev)) > 1e-6:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("NWC_PREVIOUS_MISMATCH",))
    delta = cur_nwc - prev_nwc
    if abs(delta - float(bundle.nwc.result.delta_nwc)) > 1e-6:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("NWC_DELTA_MISMATCH",))
    if (
        bundle.nwc.current.period_end != fcf.period_end
        or bundle.nwc.previous.period_end != fcf.period_start - timedelta(days=1)
    ):
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("NWC_PERIOD_ALIGNMENT",))

    nopat = vals["EBIT"] * (1.0 - rate)
    fcf_value = nopat + vals["D_AND_A"] - vals["CAPEX"] - delta
    if abs(fcf_value - float(fcf.free_cash_flow)) > 1e-6:
        return InputQualification(name, QualificationStatus.REJECTED, reason_codes=("FCF_MISMATCH",))

    accs = {o.provenance.accession_number for c in comps.values() for o in c.raw_observations}
    accs |= {o.provenance.accession_number for o in bundle.nwc.current.observations}
    accs |= {o.provenance.accession_number for o in bundle.nwc.previous.observations}
    return InputQualification(
        name, QualificationStatus.QUALIFIED,
        qualified_value=fcf_value, lineage=tuple(sorted(accs)), components=tuple(sub),
        detail="four-quarter TTM FCF fully reconciled from qualified raw evidence",
    )


__all__ = [
    "InputQualification",
    "QualificationStatus",
    "QualifiedInputs",
    "ValuationEvidenceContext",
    "qualify_derived_fcf",
    "qualify_fact",
    "qualify_ttm_fcf_evidence",
    "qualify_valuation_inputs",
]


def qualify_fact_with_sec_evidence(
    *,
    input_name: str,
    observation: Any,
    cutoff: Any,
    mapping_decision: Any,
    sec_binding: Any,
    fiscal_progression_ok: bool,
    artifact_bytes: Optional[bytes] = None,
    instance_binding: Any = None,
    instance_bytes: Optional[bytes] = None,
    require_instance: bool = False,
    require_concept_mapping: bool = True,
    policy: Any = _ff.FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
) -> InputQualification:
    """T268: qualify a fact with the existing M2/M3/M4 gate **and** SEC evidence.

    Composes :func:`qualify_fact` (unchanged) with the T268 SEC-evidence trust
    qualification. The fact is ``QUALIFIED`` only when *both* the existing
    evidence gate and the SEC-evidence gate pass (``PROCESS_ATTESTED`` and
    ``fiscal_progression_ok``). SEC evidence never bypasses the accounting gate,
    and fiscal progression alone never grants SEC provenance. Opt-in: callers
    that use :func:`qualify_fact` directly see no change.
    """
    from analysis.sec_evidence_qualification import qualify_sec_evidence

    base = qualify_fact(
        input_name=input_name,
        observation=observation,
        cutoff=cutoff,
        mapping_decision=mapping_decision,
        require_concept_mapping=require_concept_mapping,
        policy=policy,
    )
    sec = qualify_sec_evidence(
        observation,
        binding=sec_binding,
        artifact_bytes=artifact_bytes,
        fiscal_progression_ok=fiscal_progression_ok,
        instance_binding=instance_binding,
        instance_bytes=instance_bytes,
        require_instance=require_instance,
    )
    if not base.qualified:
        return dataclasses.replace(base, sec_evidence=sec)
    if not sec.qualified:
        return InputQualification(
            input_name,
            QualificationStatus.REJECTED,
            reason_codes=sec.reason_codes or (sec.refusal_code.value if sec.refusal_code else "SEC_EVIDENCE_UNQUALIFIED",),
            detail=f"SEC evidence not qualified: {sec.reason}",
            sec_evidence=sec,
        )
    return dataclasses.replace(base, sec_evidence=sec)
