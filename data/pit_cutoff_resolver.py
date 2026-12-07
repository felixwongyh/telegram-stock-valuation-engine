"""data/pit_cutoff_resolver.py — T18-A03-M4 point-in-time cutoff resolver.

What this module is
-------------------
Given an already-extracted, provenance-bearing SEC filing fact (an M2
``FilingFactObservation``), decide — deterministically and fail-closed — whether
that fact was **publicly usable at a specific historical cutoff**. It is the PIT
*eligibility* layer that sits after concept resolution (M3) and before any
snapshot/backtest work.

It answers exactly one question: "was this fact knowable at the cutoff?". It
does **not** fetch, reconstruct, backfill, or infer anything, and it changes no
production valuation, WACC/ERP, Reverse DCF, SOLVED status, or Telegram output.
It is imported by no production module.

Three verdicts, never conflated
-------------------------------
``ELIGIBLE``    every provenance/time/identity/conflict check passed and the
                evidence proves the fact was public at the cutoff.
``INELIGIBLE``  the evidence proves the fact was *not* yet public at the cutoff
                (its availability is after the cutoff).
``REFUSED``     input missing/typed wrong, ambiguous time semantics, source
                conflict, or eligibility cannot be proven.

``REFUSED`` is never downgraded to ``INELIGIBLE`` and neither is ever downgraded
to ``ELIGIBLE``. When in doubt, refuse.

Temporal rules that must never be collapsed
-------------------------------------------
``period_end``    an accounting date — never a filing date and never an
                  availability instant.
``filed``         the SEC filing date (a DATE, not an intraday time).
``availability``  the earliest instant the value may be treated as public. It is
                  never derived from ``period_end`` and never trusted merely
                  because it carries a timezone: it must be at or after the
                  conservative floor implied by ``filed`` (the M2 policy).

See ``docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md``.
"""
from __future__ import annotations

import hashlib
import json
import numbers
from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from data import filing_facts as _ff

POLICY_VERSION = "t18-a03-m4/v1"


# ---------------------------------------------------------------------------
# Reason codes — stable, machine-readable, documented
# ---------------------------------------------------------------------------
class PitCutoffReasonCode(str, Enum):
    """Why a PIT cutoff verdict was INELIGIBLE or REFUSED.

    Values are stable strings and part of the contract. Codes reused from M2/PIT
    keep their M2 string exactly; the new M4 codes are documented in
    ``docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md`` §8.
    """

    # --- reused (identical strings to M2 / PIT) --------------------------
    FUTURE_INFORMATION = "FUTURE_INFORMATION"
    AVAILABILITY_MISSING = "AVAILABILITY_MISSING"
    AVAILABILITY_BEFORE_FILING = "AVAILABILITY_BEFORE_FILING"
    AVAILABILITY_UNRESOLVABLE = "AVAILABILITY_UNRESOLVABLE"
    AVAILABILITY_POLICY_INVALID = "AVAILABILITY_POLICY_INVALID"
    NAIVE_TIMESTAMP = "NAIVE_TIMESTAMP"
    UNKNOWN_PUBLICATION_TIME = "UNKNOWN_PUBLICATION_TIME"
    AMENDMENT_SCOPE_UNKNOWN = "AMENDMENT_SCOPE_UNKNOWN"
    DUPLICATE_ACCESSION_CONFLICT = "DUPLICATE_ACCESSION_CONFLICT"
    CONFLICTING_FILINGS = "CONFLICTING_FILINGS"
    MULTIPLE_OBSERVATIONS = "MULTIPLE_OBSERVATIONS"
    PERIOD_END_SUBSTITUTED = "PERIOD_END_SUBSTITUTED"
    FILING_DATE_MISSING = "FILING_DATE_MISSING"
    FILING_DATE_INVALID = "FILING_DATE_INVALID"
    FILING_DATE_BEFORE_PERIOD_END = "FILING_DATE_BEFORE_PERIOD_END"
    PERIOD_END_MISSING = "PERIOD_END_MISSING"
    PERIOD_END_INVALID = "PERIOD_END_INVALID"
    CIK_MISSING = "CIK_MISSING"
    CIK_INVALID = "CIK_INVALID"
    ACCESSION_MISSING = "ACCESSION_MISSING"
    ACCESSION_MALFORMED = "ACCESSION_MALFORMED"
    FORM_MISSING = "FORM_MISSING"
    CONCEPT_MISSING = "CONCEPT_MISSING"
    UNIT_MISSING = "UNIT_MISSING"
    SOURCE_EVIDENCE_MISSING = "SOURCE_EVIDENCE_MISSING"
    SOURCE_SHA256_MISSING = "SOURCE_SHA256_MISSING"
    SOURCE_SHA256_MALFORMED = "SOURCE_SHA256_MALFORMED"
    SOURCE_PROVENANCE_MISSING = "SOURCE_PROVENANCE_MISSING"
    DATA_VERSION_MISSING = "DATA_VERSION_MISSING"
    VALUE_MISSING = "VALUE_MISSING"
    VALUE_NON_FINITE = "VALUE_NON_FINITE"

    # --- new M4 codes ----------------------------------------------------
    CUTOFF_INVALID = "CUTOFF_INVALID"
    OBSERVATION_INVALID = "OBSERVATION_INVALID"
    POLICY_INVALID = "POLICY_INVALID"
    M2_REFUSED = "M2_REFUSED"
    CONCEPT_MAPPING_INVALID = "CONCEPT_MAPPING_INVALID"
    CONCEPT_MAPPING_NOT_ACCEPTED = "CONCEPT_MAPPING_NOT_ACCEPTED"
    CONCEPT_MAPPING_MISSING = "CONCEPT_MAPPING_MISSING"
    AMENDMENT_UNCERTAIN = "AMENDMENT_UNCERTAIN"


class CutoffStatus(str, Enum):
    """Final disposition of one PIT eligibility judgement."""

    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    REFUSED = "refused"


# ---------------------------------------------------------------------------
# Local fail-closed helpers (no private M2/M3 imports)
# ---------------------------------------------------------------------------
def _is_aware(dt: Any) -> bool:
    if not isinstance(dt, datetime) or dt.tzinfo is None:
        return False
    try:
        return dt.tzinfo.utcoffset(dt) is not None
    except Exception:  # noqa: BLE001 - a hostile tzinfo must not crash us
        return False


def _to_utc(dt: Any) -> Optional[datetime]:
    """Normalise an aware datetime to a plain base ``datetime`` in UTC.

    Returns ``None`` for anything that is not a genuinely aware ``datetime`` or
    that cannot be converted (e.g. a hostile subclass whose ``utcoffset`` or
    ``astimezone`` raises). A plain ``datetime`` (not a subclass) is rebuilt, so
    no subclass override can influence later comparisons.
    """
    if not _is_aware(dt):
        return None
    try:
        converted = dt.astimezone(timezone.utc)
    except Exception:  # noqa: BLE001
        return None
    return datetime(
        converted.year, converted.month, converted.day,
        converted.hour, converted.minute, converted.second, converted.microsecond,
        tzinfo=timezone.utc,
    )


def _is_real_date(x: Any) -> bool:
    return isinstance(x, date) and not isinstance(x, datetime)


def _is_finite_number(x: Any) -> bool:
    if isinstance(x, bool) or not isinstance(x, numbers.Real):
        return False
    try:
        f = float(x)
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return False
    return f == f and f not in (float("inf"), float("-inf"))


def _blank(x: Any) -> bool:
    return x is None or not str(x).strip()


def _round_value(x: Any) -> Optional[float]:
    if not _is_finite_number(x):
        return None
    return round(float(x), 10)


def _normalise_policy(policy: Any) -> Optional[_ff.FilingAvailabilityPolicy]:
    """Return a recognised policy, or ``None``. Never raises.

    A ``FilingAvailabilityPolicy`` passes through; an exact ``str`` equal to a
    member value is accepted; everything else (other enum, int, None, arbitrary
    object) is ``None`` and must be refused.
    """
    if isinstance(policy, _ff.FilingAvailabilityPolicy):
        return policy
    if isinstance(policy, str) and not isinstance(policy, bool):
        try:
            return _ff.FilingAvailabilityPolicy(policy)
        except ValueError:
            return None
    return None


def _canonical_hash(obj: Any) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def _time_qualified(availability_utc: datetime, cutoff_utc: datetime) -> bool:
    """The cutoff boundary — inclusive: ``availability <= cutoff`` is qualified.

    Kept as a named predicate so the single most important temporal decision is
    explicit and independently testable/mutable.
    """
    return availability_utc <= cutoff_utc


def _conflict_participates(verdict: "PitObservationVerdict") -> bool:
    """Only time-qualified (ELIGIBLE) verdicts take part in conflict resolution.

    A future (INELIGIBLE) amendment is excluded so it can never leak into an
    earlier snapshot. A REFUSED verdict is handled separately (it poisons the
    group); it is not a participant here.
    """
    return verdict.status is CutoffStatus.ELIGIBLE


def _conflict_code(deduped: Sequence["PitObservationVerdict"]) -> Optional["PitCutoffReasonCode"]:
    """Return a conflict reason code when the deduped candidates disagree, else
    ``None``. Equal values across distinct filings are NOT equivalence, so a
    same-value multi-filing set is still ambiguous (``MULTIPLE_OBSERVATIONS``).
    """
    if len(deduped) == 1:
        return None
    distinct_values = {v.value for v in deduped}
    if len(distinct_values) > 1:
        return PitCutoffReasonCode.CONFLICTING_FILINGS
    return PitCutoffReasonCode.MULTIPLE_OBSERVATIONS


def _fingerprint_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """The exact payload a snapshot fingerprint hashes.

    Kept as a named seam so the "fingerprint must cover all eligibility-relevant
    evidence" guarantee is explicit and independently mutable: anything removed
    here narrows the fingerprint and must be caught by a test.
    """
    return payload


def _sorted_codes(codes: Sequence["PitCutoffReasonCode"]) -> Tuple["PitCutoffReasonCode", ...]:
    """Stable, de-duplicated ordering by string value (input-order independent)."""
    return tuple(sorted(set(codes), key=lambda c: c.value))


# ---------------------------------------------------------------------------
# Output evidence — frozen, immutable, JSON-safe
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PitObservationVerdict:
    """The PIT verdict for one observation at one cutoff.

    ``selected`` is meaningful only inside a decision; a verdict is ELIGIBLE iff
    every check passed and ``availability <= cutoff``. ``checks`` records each
    guard's outcome so a refusal is always explainable.
    """

    status: CutoffStatus
    reason_codes: Tuple[PitCutoffReasonCode, ...] = ()

    concept: Optional[str] = None
    unit: Optional[str] = None
    period_end: Optional[date] = None
    accession_number: Optional[str] = None
    form: Optional[str] = None
    amendment_role: Optional[str] = None
    filed: Optional[date] = None
    availability_utc: Optional[datetime] = None
    value: Optional[float] = None

    cutoff_utc: Optional[datetime] = None
    policy_version: str = POLICY_VERSION

    m2_eligible: Optional[bool] = None
    m2_codes: Tuple[str, ...] = ()
    concept_mapping_status: Optional[str] = None

    checks: Tuple[Tuple[str, str], ...] = ()
    detail: str = ""

    def codes(self) -> Tuple[str, ...]:
        return tuple(c.value for c in self.reason_codes)

    def _payload(self) -> Dict[str, Any]:
        return {
            "status": self.status.value,
            "reason_codes": sorted(c.value for c in self.reason_codes),
            "concept": self.concept,
            "unit": self.unit,
            "period_end": self.period_end.isoformat() if _is_real_date(self.period_end) else None,
            "accession_number": self.accession_number,
            "form": self.form,
            "amendment_role": self.amendment_role,
            "filed": self.filed.isoformat() if _is_real_date(self.filed) else None,
            "availability_utc": _iso_dt(self.availability_utc),
            "value": self.value,
            "cutoff_utc": _iso_dt(self.cutoff_utc),
            "policy_version": self.policy_version,
            "m2_eligible": self.m2_eligible,
            "m2_codes": sorted(self.m2_codes),
            "concept_mapping_status": self.concept_mapping_status,
            "checks": [list(p) for p in sorted(self.checks)],
            "detail": self.detail,
        }

    def as_dict(self) -> Dict[str, Any]:
        return self._payload()

    def fingerprint(self) -> str:
        return _canonical_hash(self._payload())


@dataclass(frozen=True)
class PitCutoffDecision:
    """The PIT decision for one (concept, unit, period_end) key.

    ``selected`` is the single eligible verdict when ``status`` is ELIGIBLE, else
    ``None``. ``candidates`` always carries every verdict considered, so a
    refusal never hides evidence.
    """

    concept: str
    unit: str
    period_end: date
    status: CutoffStatus
    reason_codes: Tuple[PitCutoffReasonCode, ...] = ()
    selected: Optional[PitObservationVerdict] = None
    candidates: Tuple[PitObservationVerdict, ...] = ()
    cutoff_utc: Optional[datetime] = None
    policy_version: str = POLICY_VERSION

    def codes(self) -> Tuple[str, ...]:
        return tuple(c.value for c in self.reason_codes)

    def _payload(self) -> Dict[str, Any]:
        return {
            "concept": self.concept,
            "unit": self.unit,
            "period_end": self.period_end.isoformat() if _is_real_date(self.period_end) else None,
            "status": self.status.value,
            "reason_codes": sorted(c.value for c in self.reason_codes),
            "selected": self.selected.as_dict() if self.selected is not None else None,
            "candidates": [c.as_dict() for c in self.candidates],
            "cutoff_utc": _iso_dt(self.cutoff_utc),
            "policy_version": self.policy_version,
        }

    def as_dict(self) -> Dict[str, Any]:
        return self._payload()

    def fingerprint(self) -> str:
        return _canonical_hash(self._payload())


@dataclass(frozen=True)
class PitCutoffSnapshot:
    """The full PIT snapshot at one cutoff across many observations.

    ``status`` is ELIGIBLE only if at least one decision is ELIGIBLE; REFUSED if
    any decision is REFUSED; otherwise INELIGIBLE. ``eligible_facts()`` returns
    the selected eligible verdicts, sorted deterministically.
    """

    cutoff_utc: datetime
    status: CutoffStatus
    decisions: Tuple[PitCutoffDecision, ...] = ()
    reason_codes: Tuple[PitCutoffReasonCode, ...] = ()
    policy_version: str = POLICY_VERSION

    def codes(self) -> Tuple[str, ...]:
        return tuple(c.value for c in self.reason_codes)

    def eligible_facts(self) -> Tuple[PitObservationVerdict, ...]:
        return tuple(d.selected for d in self.decisions
                     if d.status is CutoffStatus.ELIGIBLE and d.selected is not None)

    def _payload(self) -> Dict[str, Any]:
        return {
            "cutoff_utc": _iso_dt(self.cutoff_utc),
            "status": self.status.value,
            "reason_codes": sorted(c.value for c in self.reason_codes),
            "decisions": [d.as_dict() for d in self.decisions],
            "policy_version": self.policy_version,
        }

    def as_dict(self) -> Dict[str, Any]:
        return self._payload()

    def fingerprint(self) -> str:
        return _canonical_hash(_fingerprint_payload(self._payload()))


def _iso_dt(dt: Any) -> Optional[str]:
    if isinstance(dt, datetime):
        return dt.isoformat()
    return None


# ---------------------------------------------------------------------------
# Core per-observation resolution
# ---------------------------------------------------------------------------
def _refuse_verdict(
    *,
    codes: Sequence[PitCutoffReasonCode],
    cutoff_utc: Optional[datetime],
    detail: str,
    observation: Any = None,
    checks: Optional[Dict[str, str]] = None,
    m2_eligible: Optional[bool] = None,
    m2_codes: Tuple[str, ...] = (),
    concept_mapping_status: Optional[str] = None,
) -> PitObservationVerdict:
    """Build a REFUSED verdict, copying whatever identity is safely available."""
    concept = unit = accn = form = amendment_role = None
    period_end = filed = None
    availability_utc = value = None
    if _is_genuine_observation(observation):
        prov = observation.provenance
        concept = prov.concept if isinstance(prov.concept, str) else None
        unit = prov.unit if isinstance(prov.unit, str) else None
        accn = prov.accession_number if isinstance(prov.accession_number, str) else None
        form = prov.form if isinstance(prov.form, str) else None
        period_end = prov.period_end if _is_real_date(prov.period_end) else None
        filed = prov.filed if _is_real_date(prov.filed) else None
        try:
            amendment_role = prov.amendment_role.value
        except Exception:  # noqa: BLE001
            amendment_role = None
        availability_utc = _to_utc(observation.availability)
        if _is_finite_number(observation.value):
            value = round(float(observation.value), 10)
    return PitObservationVerdict(
        status=CutoffStatus.REFUSED,
        reason_codes=_sorted_codes(codes),
        concept=concept, unit=unit, period_end=period_end,
        accession_number=accn, form=form, amendment_role=amendment_role,
        filed=filed, availability_utc=availability_utc, value=value,
        cutoff_utc=cutoff_utc,
        m2_eligible=m2_eligible, m2_codes=tuple(sorted(m2_codes)),
        concept_mapping_status=concept_mapping_status,
        checks=tuple(sorted((checks or {}).items())),
        detail=detail,
    )


def _is_genuine_observation(obj: Any) -> bool:
    """True only for a genuine M2 ``FilingFactObservation`` with genuine
    ``SecProvenance``. No duck typing."""
    return (isinstance(obj, _ff.FilingFactObservation)
            and isinstance(obj.provenance, _ff.SecProvenance))


def _is_genuine_m2_eligibility(obj: Any) -> bool:
    return isinstance(obj, _ff.EligibilityResult)


def _is_genuine_mapping_decision(obj: Any) -> bool:
    from data import sec_concept_resolver as _scr
    return isinstance(obj, _scr.MappingDecision)


def resolve_cutoff_eligibility(
    observation: Any,
    cutoff: Any,
    *,
    m2_eligibility: Any = None,
    mapping_decision: Any = None,
    policy: Any = _ff.FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    require_concept_mapping: bool = False,
) -> PitObservationVerdict:
    """Decide whether ``observation`` was public at ``cutoff``.

    Fail-closed: any malformed input, ambiguity, or conflict yields ``REFUSED``;
    a fact proven to be after the cutoff yields ``INELIGIBLE``; only a fact whose
    every check passes and whose availability is ``<= cutoff`` is ``ELIGIBLE``.
    """
    checks: Dict[str, str] = {}

    # --- cutoff (the core temporal input) ---------------------------------
    cutoff_utc = _to_utc(cutoff)
    if cutoff_utc is None:
        checks["cutoff"] = "invalid"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.CUTOFF_INVALID],
            cutoff_utc=None,
            detail="cutoff is missing, not a datetime, naive, or not convertible to UTC",
            observation=observation, checks=checks,
        )
    checks["cutoff"] = "ok"

    # --- policy -----------------------------------------------------------
    norm_policy = _normalise_policy(policy)
    if norm_policy is None:
        checks["policy"] = "invalid"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.POLICY_INVALID],
            cutoff_utc=cutoff_utc,
            detail=f"policy={policy!r} is not a recognised FilingAvailabilityPolicy",
            observation=observation, checks=checks,
        )
    checks["policy"] = "ok"

    # --- observation runtime type -----------------------------------------
    if not _is_genuine_observation(observation):
        checks["observation"] = "invalid"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.OBSERVATION_INVALID],
            cutoff_utc=cutoff_utc,
            detail="observation is not a genuine FilingFactObservation/SecProvenance",
            checks=checks,
        )
    checks["observation"] = "ok"

    prov = observation.provenance

    # --- M2 eligibility input (if supplied) -------------------------------
    m2_eligible: Optional[bool] = None
    m2_codes: Tuple[str, ...] = ()
    if m2_eligibility is not None:
        if not _is_genuine_m2_eligibility(m2_eligibility):
            checks["m2_eligibility"] = "invalid"
            return _refuse_verdict(
                codes=[PitCutoffReasonCode.OBSERVATION_INVALID],
                cutoff_utc=cutoff_utc,
                detail="m2_eligibility is not a genuine M2 EligibilityResult",
                observation=observation, checks=checks,
            )
        try:
            m2_eligible = bool(m2_eligibility.eligible)
            m2_codes = tuple(str(c) for c in m2_eligibility.codes())
        except Exception:  # noqa: BLE001
            checks["m2_eligibility"] = "invalid"
            return _refuse_verdict(
                codes=[PitCutoffReasonCode.OBSERVATION_INVALID],
                cutoff_utc=cutoff_utc,
                detail="m2_eligibility raised while reading its verdict",
                observation=observation, checks=checks,
            )
        checks["m2_eligibility"] = "ok" if m2_eligible else "refused"
        if not m2_eligible:
            return _refuse_verdict(
                codes=[PitCutoffReasonCode.M2_REFUSED],
                cutoff_utc=cutoff_utc,
                detail="M2 eligibility refused this observation",
                observation=observation, checks=checks,
                m2_eligible=m2_eligible, m2_codes=m2_codes,
            )

    # --- M3 concept mapping (optional / required) -------------------------
    mapping_status: Optional[str] = None
    if mapping_decision is not None:
        if not _is_genuine_mapping_decision(mapping_decision):
            checks["concept_mapping"] = "invalid"
            return _refuse_verdict(
                codes=[PitCutoffReasonCode.CONCEPT_MAPPING_INVALID],
                cutoff_utc=cutoff_utc,
                detail="mapping_decision is not a genuine M3 MappingDecision",
                observation=observation, checks=checks,
                m2_eligible=m2_eligible, m2_codes=m2_codes,
            )
        try:
            mapping_status = mapping_decision.status.value
            accepted = bool(mapping_decision.accepted)
        except Exception:  # noqa: BLE001
            checks["concept_mapping"] = "invalid"
            return _refuse_verdict(
                codes=[PitCutoffReasonCode.CONCEPT_MAPPING_INVALID],
                cutoff_utc=cutoff_utc,
                detail="mapping_decision raised while reading its status",
                observation=observation, checks=checks,
                m2_eligible=m2_eligible, m2_codes=m2_codes,
            )
        checks["concept_mapping"] = "accepted" if accepted else "not_accepted"
        if not accepted:
            return _refuse_verdict(
                codes=[PitCutoffReasonCode.CONCEPT_MAPPING_NOT_ACCEPTED],
                cutoff_utc=cutoff_utc,
                detail=f"M3 mapping status is {mapping_status!r}, not EXACT/ACCEPTED",
                observation=observation, checks=checks,
                m2_eligible=m2_eligible, m2_codes=m2_codes,
                concept_mapping_status=mapping_status,
            )
    elif require_concept_mapping:
        checks["concept_mapping"] = "missing"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.CONCEPT_MAPPING_MISSING],
            cutoff_utc=cutoff_utc,
            detail="a concept mapping is required but none was supplied",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
        )

    # --- provenance / value / temporal sanity (re-verify, never trust) ----
    try:
        prov_issues = prov.issues()
    except Exception:  # noqa: BLE001
        checks["provenance"] = "invalid"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.OBSERVATION_INVALID],
            cutoff_utc=cutoff_utc,
            detail="provenance.issues() raised",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    if not isinstance(prov_issues, tuple) or not all(isinstance(i, _ff.FilingFactIssue) for i in prov_issues):
        checks["provenance"] = "invalid"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.OBSERVATION_INVALID],
            cutoff_utc=cutoff_utc,
            detail="provenance.issues() returned a malformed shape",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    if prov_issues:
        codes = _map_m2_codes(prov_issues)
        checks["provenance"] = "refused"
        return _refuse_verdict(
            codes=codes,
            cutoff_utc=cutoff_utc,
            detail="provenance refused: " + ",".join(sorted(i.code.value for i in prov_issues)),
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    checks["provenance"] = "ok"

    # Value must be a finite real number (bool excluded). Re-checked locally.
    if not _is_finite_number(observation.value):
        code = (PitCutoffReasonCode.VALUE_MISSING
                if not isinstance(observation.value, numbers.Real) or isinstance(observation.value, bool)
                else PitCutoffReasonCode.VALUE_NON_FINITE)
        checks["value"] = "invalid"
        return _refuse_verdict(
            codes=[code], cutoff_utc=cutoff_utc,
            detail=f"value={observation.value!r} is not a finite real number",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    checks["value"] = "ok"

    # Availability: present, aware, and >= the conservative floor recomputed
    # from `filed`. Never derived from period_end; never trusted for a tz alone.
    availability_utc = _to_utc(observation.availability)
    if observation.availability is None:
        checks["availability"] = "missing"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.AVAILABILITY_MISSING],
            cutoff_utc=cutoff_utc,
            detail="availability is missing; fact cannot be proven public",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    if availability_utc is None:
        checks["availability"] = "naive_or_invalid"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.NAIVE_TIMESTAMP],
            cutoff_utc=cutoff_utc,
            detail="availability is naive, hostile, or not a datetime",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )

    filed = prov.filed
    if not _is_real_date(filed):
        checks["availability_floor"] = "unresolvable"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.AVAILABILITY_UNRESOLVABLE],
            cutoff_utc=cutoff_utc,
            detail="filed is missing/invalid; availability floor unverifiable",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    floor = _ff.availability_for(filed, policy=norm_policy)
    floor_utc = _to_utc(floor)
    if floor_utc is None:
        checks["availability_floor"] = "unresolvable"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.AVAILABILITY_UNRESOLVABLE],
            cutoff_utc=cutoff_utc,
            detail="conservative availability floor could not be established",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    if availability_utc < floor_utc:
        checks["availability_floor"] = "before_filing"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.AVAILABILITY_BEFORE_FILING],
            cutoff_utc=cutoff_utc,
            detail=(f"availability {availability_utc.isoformat()} precedes the "
                    f"conservative floor {floor_utc.isoformat()} implied by filed={filed.isoformat()}"),
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    checks["availability_floor"] = "ok"

    # Amendment role must be classifiable (never silently original).
    try:
        role = prov.amendment_role
    except Exception:  # noqa: BLE001
        checks["amendment_role"] = "invalid"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.AMENDMENT_UNCERTAIN],
            cutoff_utc=cutoff_utc,
            detail="amendment role could not be determined",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    if role is _ff.AmendmentRole.UNKNOWN and not _blank(prov.form):
        checks["amendment_role"] = "unknown"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.AMENDMENT_SCOPE_UNKNOWN],
            cutoff_utc=cutoff_utc,
            detail=f"cannot classify form {prov.form!r} as original/amendment",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    checks["amendment_role"] = "ok"

    # --- THE cutoff comparison (inclusive) --------------------------------
    if not _time_qualified(availability_utc, cutoff_utc):
        checks["cutoff_boundary"] = "after_cutoff"
        return PitObservationVerdict(
            status=CutoffStatus.INELIGIBLE,
            reason_codes=_sorted_codes([PitCutoffReasonCode.FUTURE_INFORMATION]),
            concept=prov.concept, unit=prov.unit, period_end=prov.period_end,
            accession_number=prov.accession_number, form=prov.form,
            amendment_role=role.value, filed=filed,
            availability_utc=availability_utc,
            value=round(float(observation.value), 10),
            cutoff_utc=cutoff_utc,
            m2_eligible=m2_eligible, m2_codes=tuple(sorted(m2_codes)),
            concept_mapping_status=mapping_status,
            checks=tuple(sorted(checks.items())),
            detail="availability is after the cutoff; not yet public",
        )
    checks["cutoff_boundary"] = "on_or_before"

    return PitObservationVerdict(
        status=CutoffStatus.ELIGIBLE,
        reason_codes=(),
        concept=prov.concept, unit=prov.unit, period_end=prov.period_end,
        accession_number=prov.accession_number, form=prov.form,
        amendment_role=role.value, filed=filed,
        availability_utc=availability_utc,
        value=round(float(observation.value), 10),
        cutoff_utc=cutoff_utc,
        m2_eligible=m2_eligible, m2_codes=tuple(sorted(m2_codes)),
        concept_mapping_status=mapping_status,
        checks=tuple(sorted(checks.items())),
        detail="available on or before the cutoff",
    )


def _map_m2_codes(issues: Sequence[Any]) -> List[PitCutoffReasonCode]:
    """Map M2 provenance issue codes onto the M4 reason-code namespace.

    M2 strings that M4 reuses map to the identical member; any other M2 code
    maps to ``OBSERVATION_INVALID`` (still a refusal — never a pass).
    """
    out: List[PitCutoffReasonCode] = []
    for issue in issues:
        try:
            code = issue.code.value
        except Exception:  # noqa: BLE001
            out.append(PitCutoffReasonCode.OBSERVATION_INVALID)
            continue
        try:
            out.append(PitCutoffReasonCode(code))
        except ValueError:
            out.append(PitCutoffReasonCode.OBSERVATION_INVALID)
    return out


# ---------------------------------------------------------------------------
# Set-level resolution — conflict handling and amendment leakage
# ---------------------------------------------------------------------------
def _decision_key(v: PitObservationVerdict) -> Tuple[str, str, date]:
    return (v.concept or "", v.unit or "", v.period_end or date.min)


def _candidate_sort_key(v: PitObservationVerdict) -> Tuple[str, str, str, str]:
    return (v.concept or "", v.unit or "",
            v.period_end.isoformat() if _is_real_date(v.period_end) else "",
            v.accession_number or "")


def _resolve_group(
    key: Tuple[str, str, date],
    verdicts: Sequence[PitObservationVerdict],
    cutoff_utc: datetime,
) -> PitCutoffDecision:
    """Resolve one (concept, unit, period_end) group at the cutoff.

    Only verdicts that are ELIGIBLE (time-qualified) participate in conflict
    resolution. Future amendments are INELIGIBLE and excluded, so they cannot
    leak. Any REFUSED verdict poisons the group (a sibling we cannot trust means
    the fact is not established).
    """
    concept, unit, period_end = key
    ordered = tuple(sorted(verdicts, key=_candidate_sort_key))

    refused = [v for v in ordered if v.status is CutoffStatus.REFUSED]
    if refused:
        codes: List[PitCutoffReasonCode] = []
        for v in refused:
            codes.extend(v.reason_codes)
        return PitCutoffDecision(
            concept=concept, unit=unit, period_end=period_end,
            status=CutoffStatus.REFUSED,
            reason_codes=_sorted_codes(codes),
            selected=None, candidates=ordered, cutoff_utc=cutoff_utc,
        )

    eligible = [v for v in ordered if _conflict_participates(v)]
    if not eligible:
        # Every candidate is INELIGIBLE (future) — the fact is not yet public.
        codes = []
        for v in ordered:
            codes.extend(v.reason_codes)
        return PitCutoffDecision(
            concept=concept, unit=unit, period_end=period_end,
            status=CutoffStatus.INELIGIBLE,
            reason_codes=_sorted_codes(codes) or (PitCutoffReasonCode.FUTURE_INFORMATION,),
            selected=None, candidates=ordered, cutoff_utc=cutoff_utc,
        )

    # Conflict resolution among time-qualified (ELIGIBLE) verdicts.
    by_accession: Dict[str, List[PitObservationVerdict]] = {}
    for v in eligible:
        by_accession.setdefault(v.accession_number or "", []).append(v)

    # Same accession, differing values -> duplicate-accession conflict.
    for accn, group in by_accession.items():
        values = {v.value for v in group}
        if len(values) > 1:
            return PitCutoffDecision(
                concept=concept, unit=unit, period_end=period_end,
                status=CutoffStatus.REFUSED,
                reason_codes=_sorted_codes([PitCutoffReasonCode.DUPLICATE_ACCESSION_CONFLICT]),
                selected=None, candidates=ordered, cutoff_utc=cutoff_utc,
            )

    # Collapse identical (accession, value) duplicates.
    deduped: List[PitObservationVerdict] = []
    seen: set = set()
    for v in eligible:
        sig = (v.accession_number or "", v.value)
        if sig in seen:
            continue
        seen.add(sig)
        deduped.append(v)

    if len(deduped) == 1:
        return PitCutoffDecision(
            concept=concept, unit=unit, period_end=period_end,
            status=CutoffStatus.ELIGIBLE,
            reason_codes=(),
            selected=deduped[0], candidates=ordered, cutoff_utc=cutoff_utc,
        )

    conflict = _conflict_code(deduped)
    if conflict is not None:
        return PitCutoffDecision(
            concept=concept, unit=unit, period_end=period_end,
            status=CutoffStatus.REFUSED,
            reason_codes=_sorted_codes([conflict]),
            selected=None, candidates=ordered, cutoff_utc=cutoff_utc,
        )

    return PitCutoffDecision(
        concept=concept, unit=unit, period_end=period_end,
        status=CutoffStatus.ELIGIBLE,
        reason_codes=(),
        selected=deduped[0], candidates=ordered, cutoff_utc=cutoff_utc,
    )


def resolve_cutoff_snapshot(
    observations: Any,
    cutoff: Any,
    *,
    m2_eligibility: Optional[Mapping[str, Any]] = None,
    mapping_decisions: Optional[Mapping[str, Any]] = None,
    policy: Any = _ff.FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    require_concept_mapping: bool = False,
) -> PitCutoffSnapshot:
    """Resolve a whole set of observations into one PIT snapshot at ``cutoff``.

    ``m2_eligibility`` and ``mapping_decisions`` are optional mappings keyed by
    ``accession_number``. A malformed container is refused (never silently
    ignored). Each observation is judged independently, then grouped by
    (concept, unit, period_end) for deterministic conflict resolution.
    """
    cutoff_utc = _to_utc(cutoff)

    # Validate optional containers up front so a malformed one cannot be ignored.
    m2_map: Dict[str, Any] = {}
    if m2_eligibility is not None:
        if not isinstance(m2_eligibility, Mapping):
            return _refused_snapshot(cutoff_utc, [PitCutoffReasonCode.OBSERVATION_INVALID],
                                     "m2_eligibility must be a mapping keyed by accession_number")
        m2_map = dict(m2_eligibility)
    md_map: Dict[str, Any] = {}
    if mapping_decisions is not None:
        if not isinstance(mapping_decisions, Mapping):
            return _refused_snapshot(cutoff_utc, [PitCutoffReasonCode.CONCEPT_MAPPING_INVALID],
                                     "mapping_decisions must be a mapping keyed by accession_number")
        md_map = dict(mapping_decisions)

    if not isinstance(observations, Sequence) or isinstance(observations, (str, bytes)):
        return _refused_snapshot(cutoff_utc, [PitCutoffReasonCode.OBSERVATION_INVALID],
                                 "observations must be a sequence of FilingFactObservation")

    verdicts: List[PitObservationVerdict] = []
    for obs in observations:
        accn = None
        if _is_genuine_observation(obs):
            accn = obs.provenance.accession_number
        m2 = m2_map.get(accn) if isinstance(accn, str) else None
        md = md_map.get(accn) if isinstance(accn, str) else None
        verdicts.append(resolve_cutoff_eligibility(
            obs, cutoff,
            m2_eligibility=m2,
            mapping_decision=md,
            policy=policy,
            require_concept_mapping=require_concept_mapping,
        ))

    # Group by key. Include refused/ineligible verdicts in their group so the
    # decision evidence is complete; group only genuinely-keyed verdicts.
    groups: Dict[Tuple[str, str, date], List[PitObservationVerdict]] = {}
    unkeyed: List[PitObservationVerdict] = []
    for v in verdicts:
        if v.concept is None or v.unit is None or not _is_real_date(v.period_end):
            unkeyed.append(v)
            continue
        groups.setdefault(_decision_key(v), []).append(v)

    decisions: List[PitCutoffDecision] = []
    if cutoff_utc is not None:
        for key in sorted(groups.keys(), key=lambda k: (k[0], k[1], k[2].isoformat())):
            decisions.append(_resolve_group(key, groups[key], cutoff_utc))

    # Unkeyed (identity-less) verdicts are surfaced as their own refused decision
    # so they are never silently dropped.
    for v in sorted(unkeyed, key=_candidate_sort_key):
        decisions.append(PitCutoffDecision(
            concept=v.concept or "", unit=v.unit or "",
            period_end=v.period_end or date.min,
            status=CutoffStatus.REFUSED,
            reason_codes=v.reason_codes or (PitCutoffReasonCode.OBSERVATION_INVALID,),
            selected=None, candidates=(v,), cutoff_utc=cutoff_utc,
        ))

    decisions.sort(key=lambda d: (d.concept, d.unit,
                                  d.period_end.isoformat() if _is_real_date(d.period_end) else ""))

    aggregate_codes: List[PitCutoffReasonCode] = []
    for d in decisions:
        aggregate_codes.extend(d.reason_codes)

    if cutoff_utc is None:
        status = CutoffStatus.REFUSED
        aggregate_codes.append(PitCutoffReasonCode.CUTOFF_INVALID)
    elif any(d.status is CutoffStatus.REFUSED for d in decisions):
        status = CutoffStatus.REFUSED
    elif any(d.status is CutoffStatus.ELIGIBLE for d in decisions):
        status = CutoffStatus.ELIGIBLE
    else:
        status = CutoffStatus.INELIGIBLE

    return PitCutoffSnapshot(
        cutoff_utc=cutoff_utc if cutoff_utc is not None else _EPOCH,
        status=status,
        decisions=tuple(decisions),
        reason_codes=_sorted_codes(aggregate_codes),
    )


_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _refused_snapshot(
    cutoff_utc: Optional[datetime],
    codes: Sequence[PitCutoffReasonCode],
    detail: str,
) -> PitCutoffSnapshot:
    return PitCutoffSnapshot(
        cutoff_utc=cutoff_utc if cutoff_utc is not None else _EPOCH,
        status=CutoffStatus.REFUSED,
        decisions=(),
        reason_codes=_sorted_codes(codes),
    )


__all__ = [
    "POLICY_VERSION",
    "CutoffStatus",
    "PitCutoffReasonCode",
    "PitObservationVerdict",
    "PitCutoffDecision",
    "PitCutoffSnapshot",
    "resolve_cutoff_eligibility",
    "resolve_cutoff_snapshot",
]
