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

# REM-M4-G-FIX2: ZoneInfo is NOT trusted at the eligibility boundary. Even an
# exact ``zoneinfo.ZoneInfo`` can carry caller-controlled TZif rules
# (``ZoneInfo.from_file``), so the type alone proves nothing about the offset.
# The boundary accepts only the canonical ``datetime.timezone.utc`` object.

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
    # REM-M4-G-FIX2: a timestamp carried a timezone that is not the canonical
    # ``datetime.timezone.utc`` object — any ``ZoneInfo`` (incl. forged
    # ``from_file`` data), any non-UTC fixed offset, or any custom/subclassed
    # tzinfo. Refused without invoking it; the resolver never converts it.
    NON_UTC_TIMEZONE = "NON_UTC_TIMEZONE"
    NO_OBSERVATIONS = "NO_OBSERVATIONS"
    OBSERVATION_INVALID = "OBSERVATION_INVALID"
    POLICY_INVALID = "POLICY_INVALID"
    M2_REFUSED = "M2_REFUSED"
    M2_INVALID = "M2_INVALID"
    CONCEPT_MAPPING_INVALID = "CONCEPT_MAPPING_INVALID"
    CONCEPT_MAPPING_NOT_ACCEPTED = "CONCEPT_MAPPING_NOT_ACCEPTED"
    CONCEPT_MAPPING_MISSING = "CONCEPT_MAPPING_MISSING"
    CONCEPT_MAPPING_IDENTITY_MISMATCH = "CONCEPT_MAPPING_IDENTITY_MISMATCH"
    CONCEPT_MAPPING_IDENTITY_UNPROVABLE = "CONCEPT_MAPPING_IDENTITY_UNPROVABLE"
    CONCEPT_MAPPING_UNAUTHORIZED = "CONCEPT_MAPPING_UNAUTHORIZED"
    AMENDMENT_UNCERTAIN = "AMENDMENT_UNCERTAIN"


class CutoffStatus(str, Enum):
    """Final disposition of one PIT eligibility judgement."""

    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    REFUSED = "refused"


# ---------------------------------------------------------------------------
# UTC-only eligibility boundary (REM-M4-G-FIX2)
#
# A ``datetime``'s *type* being exact does NOT make its ``tzinfo`` trustworthy,
# and neither does the ``tzinfo``'s *type*. FIX1 trusted any exact
# ``datetime.timezone`` or ``zoneinfo.ZoneInfo``. That is unsound:
# ``ZoneInfo.from_file(bytes)`` builds an exact ``ZoneInfo`` from caller-supplied
# TZif data, so a forged offset could move a genuinely post-cutoff instant before
# the cutoff (false ELIGIBLE). ``datetime.timezone`` fixed offsets are equally
# attacker-chosen.
#
# The only timezone we can accept without trusting caller-supplied *data* is the
# canonical ``datetime.timezone.utc`` object itself — a singleton whose zero
# offset is a fixed property of the interpreter, not a value a caller supplies.
# So at the PIT eligibility boundary we require, for an exact ``datetime``:
#
#     dt.tzinfo is datetime.timezone.utc
#
# Everything else is refused explicitly (``NON_UTC_TIMEZONE``) *without*
# consulting it: no ``utcoffset`` / ``dst`` / ``tzname`` / ``astimezone`` is
# called on a rejected input, so no untrusted/stateful timezone can influence the
# decision, and no wall time is silently reinterpreted as UTC.
#
# This enforces *representation* (a canonical UTC instant). It does NOT, and
# cannot, prove the underlying source instant is authentic — that is the
# producer's responsibility (see the audit doc, "UTC timestamp contract").
# ---------------------------------------------------------------------------


def _is_exact_datetime(dt: Any) -> bool:
    """True only for an exact ``datetime`` — never a subclass (REM-M4-G).

    ``datetime`` subclasses can override ``astimezone`` / ``utcoffset`` /
    comparison operators. An overridden ``astimezone`` can make a fact that was
    genuinely available *after* the cutoff look available *before* it, i.e. turn
    future information into ELIGIBLE. No subclass is therefore trusted for any
    timestamp that participates in eligibility (cutoff or availability). There is
    no supported use case for a subclass here; a plain aware ``datetime`` carries
    the same information.
    """
    return type(dt) is datetime


def _is_canonical_utc_tz(tz: Any) -> bool:
    """True only for the canonical ``datetime.timezone.utc`` object.

    Identity (``is``), not equality: ``timezone(timedelta(0), "UTC")`` is a
    *distinct* object with a caller-supplied name and is rejected. (CPython
    interns ``timezone(timedelta(0))`` to ``timezone.utc``; that object *is*
    canonical and accepted.) No method of ``tz`` is called — trust is a property
    of the interpreter singleton, so a stateful/forged object cannot influence it.
    """
    return tz is timezone.utc


def _is_canonical_utc(dt: Any) -> bool:
    """True only for an exact ``datetime`` whose tzinfo is canonical ``UTC``."""
    return _is_exact_datetime(dt) and dt.tzinfo is timezone.utc


def _to_utc(dt: Any) -> Optional[datetime]:
    """Return the canonical-UTC instant of ``dt`` as a plain base ``datetime``.

    REM-M4-G-FIX2 trust boundary — returns ``None`` (fail closed) unless ``dt``
    is an exact ``datetime`` whose tzinfo *is* ``datetime.timezone.utc``. In that
    case ``dt`` already *is* a canonical UTC instant, so no conversion is needed:
    the value is rebuilt from integer components as a plain base ``datetime``
    (guaranteeing no subclass survives). ``astimezone`` is never called, so an
    untrusted/forged timezone can neither be consulted nor moved.
    """
    if not _is_canonical_utc(dt):
        return None
    return datetime(
        dt.year, dt.month, dt.day,
        dt.hour, dt.minute, dt.second, dt.microsecond,
        tzinfo=timezone.utc,
    )


def _to_utc_for(dt: Any, code: "PitCutoffReasonCode") -> Tuple[Optional[datetime], Optional["PitCutoffReasonCode"]]:
    """Normalise ``dt`` to canonical UTC, distinguishing *non-UTC tz* from other failures.

    Returns ``(utc, None)`` on success. On failure returns ``(None, reason)``:

    * ``NON_UTC_TIMEZONE`` when ``dt`` is an **exact** ``datetime`` that carries a
      non-``None`` tzinfo which is *not* the canonical ``datetime.timezone.utc``
      object — any ``ZoneInfo`` (genuine or forged), any non-UTC fixed offset, or
      any custom/subclassed tzinfo. This is decided from object identity alone
      (no tzinfo method is called).
    * otherwise the caller-supplied ``code`` (e.g. ``CUTOFF_INVALID`` for the
      cutoff, ``NAIVE_TIMESTAMP`` for availability) — covering ``None``, wrong
      runtime types, naive datetimes, and datetime subclasses (already refused by
      the exact-type check under the established code).
    """
    utc = _to_utc(dt)
    if utc is not None:
        return utc, None
    if _is_exact_datetime(dt) and dt.tzinfo is not None and not _is_canonical_utc_tz(dt.tzinfo):
        return None, PitCutoffReasonCode.NON_UTC_TIMEZONE
    return None, code


def _is_real_date(x: Any) -> bool:
    """True only for an exact ``date`` — never a ``datetime`` or a subclass.

    REM-M4-G: a ``date`` subclass can override ``__lt__`` / ``__sub__`` and
    distort the availability-floor arithmetic. ``filed`` and ``period_end`` are
    exact ``date`` values; any subclass is treated as unprovable and refused.
    """
    return type(x) is date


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

    # REM-M4-F: the FULL material M2 source-provenance identity. These fields do
    # not change the cutoff verdict, but two observations that differ only in
    # source provenance (e.g. different CIK / taxonomy / source hash / fiscal
    # frame) are materially DIFFERENT evidence and must never collapse into one
    # candidate or share a fingerprint. Every field below is part of the canonical
    # payload, so ``as_dict()`` and ``fingerprint()`` cover them and the snapshot's
    # duplicate/conflict resolution keeps them distinct.
    cik: Optional[str] = None
    taxonomy: Optional[str] = None
    source_evidence_id: Optional[str] = None
    source_sha256: Optional[str] = None
    fiscal_year: Optional[int] = None
    fiscal_period: Optional[str] = None
    period_start: Optional[date] = None
    frame: Optional[str] = None

    cutoff_utc: Optional[datetime] = None
    policy_version: str = POLICY_VERSION

    m2_eligible: Optional[bool] = None
    m2_codes: Tuple[str, ...] = ()
    concept_mapping_status: Optional[str] = None

    # F1: full M3 source identity + the result of the identity-binding check.
    mapping_source_qname: Optional[str] = None
    mapping_source_local_name: Optional[str] = None
    mapping_source_taxonomy: Optional[str] = None
    mapping_source_namespace: Optional[str] = None
    mapping_source_taxonomy_version: Optional[str] = None
    mapping_source_evidence_id: Optional[str] = None
    mapping_source_sha256: Optional[str] = None
    mapping_identity_bound: Optional[bool] = None

    # FIX3 F1: the M3 authorization-evidence result and its explanation, so a
    # mapping that authorized (or failed to) is auditable and fingerprinted.
    mapping_authorized: Optional[bool] = None
    mapping_authorization_detail: str = ""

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
            # REM-M4-F: full material source-provenance identity, so distinct
            # provenance never shares a fingerprint or silently collapses.
            "cik": self.cik,
            "taxonomy": self.taxonomy,
            "source_evidence_id": self.source_evidence_id,
            "source_sha256": self.source_sha256,
            "fiscal_year": self.fiscal_year,
            "fiscal_period": self.fiscal_period,
            "period_start": self.period_start.isoformat() if _is_real_date(self.period_start) else None,
            "frame": self.frame,
            "cutoff_utc": _iso_dt(self.cutoff_utc),
            "policy_version": self.policy_version,
            "m2_eligible": self.m2_eligible,
            "m2_codes": sorted(self.m2_codes),
            "concept_mapping_status": self.concept_mapping_status,
            "mapping_authorized": self.mapping_authorized,
            "mapping_authorization_detail": self.mapping_authorization_detail,
            "mapping_identity": {
                "source_qname": self.mapping_source_qname,
                "source_local_name": self.mapping_source_local_name,
                "source_taxonomy": self.mapping_source_taxonomy,
                "source_namespace": self.mapping_source_namespace,
                "source_taxonomy_version": self.mapping_source_taxonomy_version,
                "source_evidence_id": self.mapping_source_evidence_id,
                "source_sha256": self.mapping_source_sha256,
                "identity_bound": self.mapping_identity_bound,
            },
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
        """The selected eligible verdicts, but only when the WHOLE snapshot is
        ELIGIBLE.

        REM-M4-E (F6): a snapshot whose aggregate status is REFUSED/INELIGIBLE
        must never surface a partial set of "eligible" facts — a REFUSED sibling
        means the fact set is not established, so returning a subset would let a
        consumer mistake partial evidence for a valid snapshot. Aggregate status
        is the single gate; use ``decisions`` for per-decision inspection.
        """
        if self.status is not CutoffStatus.ELIGIBLE:
            return ()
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
def _provenance_identity(prov: Any) -> Dict[str, Any]:
    """Copy the full material M2 source identity from a genuine ``SecProvenance``.

    REM-M4-F: every field here is material evidence — two observations that agree
    on the cutoff-relevant fields but differ on any of these are *different* facts
    and must never collapse. Values are copied only when their runtime type is the
    exact trusted type (``str``/``int``/``date``); anything else becomes ``None``
    so a hostile/malformed field can never masquerade as real provenance. ``bool``
    is excluded from ``fiscal_year`` (``bool`` is an ``int`` subclass).
    """
    def _s(x: Any) -> Optional[str]:
        return x if type(x) is str else None

    fiscal_year = prov.fiscal_year
    return {
        "cik": _s(prov.cik),
        "taxonomy": _s(prov.taxonomy),
        "source_evidence_id": _s(prov.source_evidence_id),
        "source_sha256": _s(prov.source_sha256),
        "fiscal_year": fiscal_year if type(fiscal_year) is int else None,
        "fiscal_period": _s(prov.fiscal_period),
        "period_start": prov.period_start if _is_real_date(prov.period_start) else None,
        "frame": _s(prov.frame),
    }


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
    mapping_identity: Optional[Dict[str, Any]] = None,
    mapping_authorized: Optional[bool] = None,
    mapping_authorization_detail: str = "",
) -> PitObservationVerdict:
    """Build a REFUSED verdict, copying whatever identity is safely available."""
    concept = unit = accn = form = amendment_role = None
    period_end = filed = None
    availability_utc = value = None
    prov_identity: Dict[str, Any] = {}
    if _is_genuine_observation(observation):
        prov = observation.provenance
        concept = prov.concept if isinstance(prov.concept, str) else None
        unit = prov.unit if isinstance(prov.unit, str) else None
        accn = prov.accession_number if isinstance(prov.accession_number, str) else None
        form = prov.form if isinstance(prov.form, str) else None
        period_end = prov.period_end if _is_real_date(prov.period_end) else None
        filed = prov.filed if _is_real_date(prov.filed) else None
        prov_identity = _provenance_identity(prov)
        try:
            amendment_role = prov.amendment_role.value
        except Exception:  # noqa: BLE001
            amendment_role = None
        availability_utc = _to_utc(observation.availability)
        if _is_finite_number(observation.value):
            value = round(float(observation.value), 10)
    mi = mapping_identity or {}
    # FIX3 F1: carry the authorization result/evidence from the mapping identity
    # dict unless an explicit override was supplied.
    if mapping_authorized is None and "mapping_authorized" in mi:
        mapping_authorized = mi.get("mapping_authorized")
    if not mapping_authorization_detail and mi.get("mapping_authorization_detail"):
        mapping_authorization_detail = mi["mapping_authorization_detail"]
    return PitObservationVerdict(
        status=CutoffStatus.REFUSED,
        reason_codes=_sorted_codes(codes),
        concept=concept, unit=unit, period_end=period_end,
        accession_number=accn, form=form, amendment_role=amendment_role,
        filed=filed, availability_utc=availability_utc, value=value,
        cik=prov_identity.get("cik"),
        taxonomy=prov_identity.get("taxonomy"),
        source_evidence_id=prov_identity.get("source_evidence_id"),
        source_sha256=prov_identity.get("source_sha256"),
        fiscal_year=prov_identity.get("fiscal_year"),
        fiscal_period=prov_identity.get("fiscal_period"),
        period_start=prov_identity.get("period_start"),
        frame=prov_identity.get("frame"),
        cutoff_utc=cutoff_utc,
        m2_eligible=m2_eligible, m2_codes=tuple(sorted(m2_codes)),
        concept_mapping_status=concept_mapping_status,
        mapping_source_qname=mi.get("source_qname"),
        mapping_source_local_name=mi.get("source_local_name"),
        mapping_source_taxonomy=mi.get("source_taxonomy"),
        mapping_source_namespace=mi.get("source_namespace"),
        mapping_source_taxonomy_version=mi.get("source_taxonomy_version"),
        mapping_source_evidence_id=mi.get("source_evidence_id"),
        mapping_source_sha256=mi.get("source_sha256"),
        mapping_identity_bound=mi.get("identity_bound"),
        mapping_authorized=mapping_authorized,
        mapping_authorization_detail=mapping_authorization_detail,
        checks=tuple(sorted((checks or {}).items())),
        detail=detail,
    )


def _is_genuine_observation(obj: Any) -> bool:
    """True only for a genuine M2 ``FilingFactObservation`` with genuine
    ``SecProvenance``. No duck typing.

    Trust boundary (REM-M4-A): the resolver's eligibility decision relies on
    methods/properties that are overridable on a subclass — ``provenance.issues()``
    (validation), and ``observation.availability`` / ``observation.value`` (the
    temporal and value inputs). A subclass could override ``issues()`` to hide a
    genuine provenance defect and force a false ELIGIBLE. We therefore require the
    *exact* trusted types and reject any subclass, mirroring the exact-type checks
    already applied to ``bool`` / ``MappingStatus`` / ``ConceptIdentity`` /
    ``EligibilityResult`` / ``MappingDecision``. There is no supported use case
    for a subclass here, so none is trusted.
    """
    return (type(obj) is _ff.FilingFactObservation
            and type(obj.provenance) is _ff.SecProvenance)


def _is_genuine_m2_eligibility(obj: Any) -> bool:
    return isinstance(obj, _ff.EligibilityResult)


def _is_genuine_mapping_decision(obj: Any) -> bool:
    from data import sec_concept_resolver as _scr
    return isinstance(obj, _scr.MappingDecision)


#: Exact-typed hook so the M2 `eligible` type check is a single, mutable seam.
def _is_strict_bool(x: Any) -> bool:
    """A genuine ``bool`` and nothing else (no ``1``/``"false"``/``None``)."""
    return type(x) is bool


#: Exact-typed hook so the M3 status-type check is a single, mutable seam.
def _is_strict_status(x: Any) -> bool:
    """A genuine M3 ``MappingStatus`` enum member (not a bare/foreign str)."""
    from data import sec_concept_resolver as _scr
    return type(x) is _scr.MappingStatus


#: Exact-typed hook for the M3 source identity snapshot.
def _is_strict_identity(x: Any) -> bool:
    from data import sec_concept_resolver as _scr
    return type(x) is _scr.ConceptIdentity


#: Exact-typed hook so the M2 reason-code value check is a single, mutable seam.
def _is_valid_m2_code(x: Any) -> bool:
    """True only for a string that is a member value of M2 ``FilingFactReasonCode``."""
    if not isinstance(x, str):
        return False
    try:
        _ff.FilingFactReasonCode(x)
    except ValueError:
        return False
    return True


def _strict_m2_verdict(obj: Any) -> Tuple[bool, Optional[bool], Tuple[str, ...], str]:
    """Read an M2 ``EligibilityResult`` strictly.

    Returns ``(ok, eligible, codes, detail)``. ``ok`` is False for a wrong runtime
    type, an unexpected subclass, a non-``bool`` ``eligible``, a malformed
    ``codes()`` result (not a tuple/list of valid reason-code strings), or any
    exception. ``eligible`` is only ever the exact ``bool`` the result carried —
    it is never derived by ``bool()``/truthiness.
    """
    if not _is_genuine_m2_eligibility(obj):
        return False, None, (), "m2_eligibility is not a genuine M2 EligibilityResult"
    # No unexpected subclass: a subclass could override `eligible`/`codes`.
    if type(obj) is not _ff.EligibilityResult:
        return False, None, (), "m2_eligibility is an unexpected EligibilityResult subclass"
    try:
        raw_eligible = obj.eligible
        raw_codes = obj.codes()
    except Exception:  # noqa: BLE001 - hostile override must not crash us
        return False, None, (), "m2_eligibility raised while reading its verdict"
    if not _is_strict_bool(raw_eligible):
        return False, None, (), (
            f"m2_eligibility.eligible={raw_eligible!r} is not an actual bool")
    if not isinstance(raw_codes, (tuple, list)):
        return False, None, (), "m2_eligibility.codes() did not return a tuple/list"
    out: List[str] = []
    for c in raw_codes:
        if not _is_valid_m2_code(c):
            return False, None, (), f"m2_eligibility.codes() contained an invalid code {c!r}"
        out.append(c)
    codes = tuple(sorted(set(out)))
    # F3 (FIX2): semantic consistency between the verdict and its reason codes.
    # An eligible result must carry zero refusal codes; an ineligible result must
    # carry at least one. A contradiction is never converted into a valid result,
    # and non-empty codes are never discarded because eligible=True.
    ok, detail = _m2_consistency(raw_eligible, codes)
    if not ok:
        return False, None, (), detail
    return True, raw_eligible, codes, ""


#: Mutable seam for the M2 verdict/code consistency check.
def _m2_consistency(eligible: bool, codes: Tuple[str, ...]) -> Tuple[bool, str]:
    """F3: enforce ``eligible == (codes is empty)`` as a hard invariant.

    ``eligible=True`` with any refusal code, or ``eligible=False`` with no code,
    is a contradiction and must be refused. Returns ``(ok, detail)``.
    """
    if eligible and codes:
        return False, ("m2_eligibility is eligible but carries refusal codes: "
                       + ",".join(codes))
    if not eligible and not codes:
        return False, "m2_eligibility is ineligible but carries no refusal code"
    return True, ""


def _strict_m3_status(obj: Any) -> Tuple[bool, Optional[str], str]:
    """Read an M3 ``MappingDecision`` status strictly.

    Returns ``(ok, status_value, detail)``. ``ok`` is False for a wrong runtime
    type, an unexpected subclass, a non-``MappingStatus`` status, or an exception.
    ``status_value`` is the enum member's ``.value`` only — never produced by
    ``bool()`` or by trusting an ``accepted`` property that a subclass could
    override.

    F1 (FIX2): an EXACT/ACCEPTED enum value is **not** sufficient proof of an
    authorized mapping. Acceptance is granted only when the decision's complete
    stored evidence re-resolves through M3's authoritative ``resolve_concept`` to
    the same accepted decision (see :func:`_authorize_mapping_evidence`).
    """
    if not _is_genuine_mapping_decision(obj):
        return False, None, "mapping_decision is not a genuine M3 MappingDecision"
    from data import sec_concept_resolver as _scr
    if type(obj) is not _scr.MappingDecision:
        return False, None, "mapping_decision is an unexpected MappingDecision subclass"
    try:
        status = obj.status
    except Exception:  # noqa: BLE001
        return False, None, "mapping_decision raised while reading its status"
    if not _is_strict_status(status):
        return False, None, f"mapping_decision.status={status!r} is not a MappingStatus"
    return True, status.value, ""


def _m3_definition_from_snapshot(snap: Any) -> Any:
    """Rebuild an M3 ``ConceptDefinition`` from its frozen ``as_dict`` snapshot.

    Only genuine dict/Mapping snapshots are rebuilt; anything else yields ``None``
    so the caller can refuse. No value is coerced beyond JSON round-trip shape.
    """
    from data import sec_concept_resolver as _scr
    if not isinstance(snap, Mapping):
        return None
    get = snap.get
    dims = get("dimensions") or ()
    try:
        dimensions = tuple(tuple(p) for p in dims)
    except Exception:  # noqa: BLE001
        return None
    return _scr.ConceptDefinition(
        qname=get("qname"), namespace=get("namespace"), taxonomy=get("taxonomy"),
        taxonomy_version=get("taxonomy_version"), period_type=get("period_type"),
        balance=get("balance"), data_type=get("data_type"), unit=get("unit"),
        dimensions=dimensions, documentation=get("documentation"))


def _m3_rule_from_snapshot(snap: Any) -> Any:
    """Rebuild an M3 ``MappingRule`` from its frozen ``as_dict`` snapshot."""
    from data import sec_concept_resolver as _scr
    if not isinstance(snap, Mapping):
        return None
    get = snap.get
    return _scr.MappingRule(
        rule_id=get("rule_id"), version=get("version"),
        source_qname=get("source_qname"), target_qname=get("target_qname"),
        taxonomy=get("taxonomy"), taxonomy_version=get("taxonomy_version"),
        rationale=get("rationale", ""),
        target_taxonomy_version=get("target_taxonomy_version"),
        source_namespace=get("source_namespace"),
        source_version_independent=get("source_version_independent", False))


def _authorize_mapping_evidence(
    decision: Any, declared_status: str
) -> Tuple[bool, str]:
    """F1 (FIX2): prove the decision's *complete* evidence authorizes acceptance.

    An EXACT/ACCEPTED status alone is not proof. This replays the decision's stored
    evidence (source identity, source definition, target definition, licensing
    rule) through M3's authoritative :func:`resolve_concept` and requires:

    * the replay is itself accepted (EXACT/ACCEPTED), not REFUSED/AMBIGUOUS;
    * the replay is free of refusal reason codes;
    * the replayed target QName equals the decision's ``target_qname``;
    * the replayed status equals the declared status;
    * the replay reproduces the decision's full audit evidence byte-for-byte
      (``as_dict`` equality), i.e. the stored evidence is complete and consistent
      — no missing definition, no fabricated field status, no forged rule.

    A decision that omits any of this evidence (e.g. a hand-built
    ``MappingDecision(source=..., status=EXACT)``) cannot reproduce an accepted
    replay and is REFUSED. No parallel, weaker M3 rule is implemented; the M3
    contract is reused verbatim. Returns ``(ok, detail)``.
    """
    from data import sec_concept_resolver as _scr
    try:
        source = decision.source
        source_def = _m3_definition_from_snapshot(
            _scr._deep_thaw(decision.source_definition))
        target_def = _m3_definition_from_snapshot(
            _scr._deep_thaw(decision.target_definition))
        rule = _m3_rule_from_snapshot(_scr._deep_thaw(decision.rule))
    except Exception:  # noqa: BLE001 - hostile/malformed evidence is refused
        return False, "mapping decision evidence could not be reconstructed"

    if source_def is None or target_def is None or rule is None:
        return False, ("mapping decision lacks a complete source definition, "
                       "target definition, or licensing rule")
    if not _is_strict_identity(source):
        return False, "mapping decision source identity is not a genuine ConceptIdentity"

    try:
        replayed = _scr.resolve_concept(_scr.MappingEvidence(
            source_identity=source,
            source_definition=source_def,
            target_candidates=(target_def,),
            rules=(rule,),
        ))
    except Exception:  # noqa: BLE001 - any M3 failure is untrustworthy
        return False, "mapping decision evidence failed M3 re-resolution"

    replay_status = getattr(replayed, "status", None)
    if replay_status not in (_scr.MappingStatus.EXACT, _scr.MappingStatus.ACCEPTED):
        codes = ",".join(sorted({getattr(c, "value", str(c))
                                 for c in getattr(replayed, "reason_codes", ())}))
        return False, (f"mapping evidence re-resolves to {getattr(replay_status, 'value', replay_status)!r}"
                       f" ({codes or 'no codes'}), not an authorized mapping")
    if getattr(replayed, "reason_codes", ()):
        codes = ",".join(sorted({getattr(c, "value", str(c))
                                 for c in replayed.reason_codes}))
        return False, f"re-resolved mapping carries refusal codes: {codes}"
    if getattr(replayed, "target_qname", None) != getattr(decision, "target_qname", None):
        return False, "re-resolved target QName differs from the decision"
    if replay_status.value != declared_status:
        return False, (f"re-resolved status {replay_status.value!r} differs from declared "
                       f"{declared_status!r}")
    # Completeness: the stored evidence must reproduce the decision exactly.
    try:
        same = replayed.as_dict() == decision.as_dict()
    except Exception:  # noqa: BLE001
        same = False
    if not same:
        return False, "mapping decision evidence is incomplete or inconsistent with M3 re-resolution"
    return True, ""


def _mapping_identity_evidence(mapping_decision: Any) -> Dict[str, Any]:
    """Extract the M3 source identity into a JSON-safe evidence dict.

    Best-effort: a malformed/hostile identity yields ``None`` fields (never
    raises); binding is then refused separately by :func:`_bind_mapping_identity`.
    """
    ident = None
    try:
        ident = getattr(mapping_decision, "source", None)
    except Exception:  # noqa: BLE001
        ident = None
    ev: Dict[str, Any] = {
        "source_qname": None, "source_local_name": None, "source_taxonomy": None,
        "source_namespace": None, "source_taxonomy_version": None,
        "source_evidence_id": None, "source_sha256": None, "identity_bound": None,
    }
    if not _is_strict_identity(ident):
        return ev
    try:
        ev["source_qname"] = ident.qname if isinstance(ident.qname, str) else None
        ev["source_taxonomy"] = ident.taxonomy if isinstance(ident.taxonomy, str) else None
        ev["source_namespace"] = ident.namespace if isinstance(ident.namespace, str) else None
        ev["source_taxonomy_version"] = (ident.taxonomy_version
                                         if isinstance(ident.taxonomy_version, str) else None)
        ev["source_evidence_id"] = (ident.source_evidence_id
                                    if isinstance(ident.source_evidence_id, str) else None)
        ev["source_sha256"] = ident.source_sha256 if isinstance(ident.source_sha256, str) else None
        local = ident.local_name
        ev["source_local_name"] = local if isinstance(local, str) else None
    except Exception:  # noqa: BLE001 - hostile identity must not crash evidence capture
        pass
    return ev


def _concept_local_name(concept: Any) -> Optional[str]:
    """Extract the bare local concept name from an M2 ``provenance.concept``.

    M2 stores either a bare name (``Revenues``) or a QName (``us-gaap:Revenues``
    or ``{ns}Revenues``). This applies the SAME QName split M3 uses
    (``_split_qname``) so the two agree by construction; it never normalises case
    or strips beyond the documented QName parsing.
    """
    if not isinstance(concept, str) or not concept.strip():
        return None
    s = concept.strip()
    if s.startswith("{") or ":" in s:
        from data import sec_concept_resolver as _scr
        parts = _scr._split_qname(s)
        return parts[1] if parts else None
    return s


def _bind_mapping_identity(
    mapping_decision: Any,
    prov: Any,
    evidence: Dict[str, Any],
) -> Tuple[bool, PitCutoffReasonCode, str, Dict[str, Any]]:
    """Prove the M3 source identity authorizes THIS observation's provenance.

    Exact, case-sensitive identity binding — no fuzzy matching, no suffix
    coincidence, no broad normalisation:

    * ``source.local_name`` must equal the local concept name of ``prov.concept``
      (``us-gaap:Revenues`` / ``Revenues`` → ``Revenues``).
    * the M3 ``ConceptIdentity.issues()`` gate must be empty (namespace↔taxonomy
      identity consistent with the M3 contract); any issue is unprovable.
    * a missing/non-genuine source identity, a missing source local name, or a
      missing provenance concept is unprovable.

    F2 (FIX2): taxonomy identity must be *proven*, never inferred from the bare
    local name. The observation's M2 provenance must carry an explicit taxonomy
    that binds exactly to the M3 source taxonomy. A bare local name, or a prefix
    QName with no proven namespace, is never sufficient.

    Returns ``(ok, code, detail, evidence)``. On success ``evidence`` carries
    ``identity_bound=True``; on failure it carries ``identity_bound=False`` and
    the full source identity for audit.
    """
    ev = dict(evidence)
    ev["identity_bound"] = False

    def _mismatch(detail: str):
        return False, PitCutoffReasonCode.CONCEPT_MAPPING_IDENTITY_MISMATCH, detail, ev

    def _unprovable(detail: str):
        return False, PitCutoffReasonCode.CONCEPT_MAPPING_IDENTITY_UNPROVABLE, detail, ev

    ident = None
    try:
        ident = getattr(mapping_decision, "source", None)
    except Exception:  # noqa: BLE001
        ident = None
    if not _is_strict_identity(ident):
        return _unprovable("mapping source identity is missing or not a genuine ConceptIdentity")

    try:
        ident_issues = ident.issues()
    except Exception:  # noqa: BLE001
        return _unprovable("mapping source identity raised while validating")
    if not isinstance(ident_issues, tuple):
        return _unprovable("mapping source identity returned a malformed issue set")
    if ident_issues:
        codes = ",".join(sorted({getattr(i, "value", str(i)) for i in ident_issues}))
        return _unprovable(f"mapping source identity is itself invalid: {codes}")

    src_local = ev.get("source_local_name")
    if not isinstance(src_local, str) or not src_local:
        return _unprovable("mapping source identity has no provable local name")

    prov_concept = getattr(prov, "concept", None)
    prov_local = _concept_local_name(prov_concept)
    if prov_local is None:
        return _unprovable("observation provenance has no provable concept local name")

    # Exact, case-sensitive local-name equality — no normalisation.
    if src_local != prov_local:
        return _mismatch(
            f"mapping source local name {src_local!r} != observation concept {prov_local!r}")

    # F2: taxonomy identity must be explicitly proven by the provenance. A bare
    # local name (no taxonomy) is never enough to bind a taxonomy-specific source.
    prov_taxonomy = getattr(prov, "taxonomy", None)
    src_taxonomy = ev.get("source_taxonomy")
    if prov_taxonomy is None:
        return _unprovable(
            "observation provenance carries no taxonomy; a bare local name cannot "
            "prove the M3 source taxonomy/namespace")
    if not isinstance(prov_taxonomy, str) or not prov_taxonomy.strip():
        return _unprovable("observation provenance taxonomy is present but malformed")
    if not isinstance(src_taxonomy, str) or not src_taxonomy:
        return _unprovable("mapping source identity has no taxonomy to bind")
    if src_taxonomy != prov_taxonomy.strip():
        return _mismatch(
            f"mapping source taxonomy {src_taxonomy!r} != observation taxonomy "
            f"{prov_taxonomy.strip()!r}")

    ev["identity_bound"] = True
    return True, PitCutoffReasonCode.CONCEPT_MAPPING_IDENTITY_MISMATCH, "", ev


def _refuse_invalid_cutoff(
    observation: Any,
    *,
    m2_eligibility: Any,
    mapping_decision: Any,
    checks: Dict[str, str],
    require_concept_mapping: bool = False,
    invalid_cutoff_code: "PitCutoffReasonCode" = PitCutoffReasonCode.CUTOFF_INVALID,
) -> PitObservationVerdict:
    """REFUSED verdict for an invalid cutoff that still preserves any M2/M3
    evidence that can be independently validated.

    The invalid cutoff forbids any temporal conclusion (never ELIGIBLE /
    INELIGIBLE), but it does not make already-supplied M2 eligibility or M3
    mapping evidence unverifiable: those checks depend on the observation and the
    decision, not on the cutoff. So we run them and record their real outcome —
    without ever claiming an authorization that was not executed, and without
    claiming an identity binding that was not proven.

    Reason codes mirror the valid-cutoff path so the same M2/M3 inputs never
    yield inconsistent codes across cutoffs:

    * M2 eligible=True  → keep True (no M2 code).
    * M2 eligible=False → keep False + original codes + ``M2_REFUSED``.
    * M2 malformed/contradictory → ``m2_eligible=None`` + ``M2_INVALID``.
    * M2 not supplied → ``None``, no fabricated M2 code.
    * M3 EXACT/ACCEPTED → run replay+bind: ``True``/``False`` + detail, or
      ``True`` + ``identity_bound=False`` + identity code.
    * M3 AMBIGUOUS/REFUSED → ``mapping_authorized=None`` +
      ``CONCEPT_MAPPING_NOT_ACCEPTED``.
    * M3 malformed → unverified semantics + ``CONCEPT_MAPPING_INVALID``.
    * no mapping + ``require_concept_mapping`` → ``CONCEPT_MAPPING_MISSING``.
    * no mapping, not required → no M3 evidence, no fabricated M3 code.

    Semantics preserved exactly (never collapsed):
    * ``m2_eligible`` is the genuine bool M2 carried (only if M2 validated).
    * ``mapping_authorized`` is ``True`` only after a successful M3 replay;
      ``False`` only when the replay actually ran and failed; ``None`` when it
      was not executed or could not be established (non-genuine / non-accepted).
    * ``identity_bound`` is ``True`` only after a successful bind; ``False`` when
      a bind was attempted and failed; ``None`` when binding could not be run.
    """
    codes: List[PitCutoffReasonCode] = [invalid_cutoff_code]

    # --- M2 eligibility (independent of the cutoff) -----------------------
    m2_eligible: Optional[bool] = None
    m2_codes: Tuple[str, ...] = ()
    if m2_eligibility is not None:
        m2_ok, m2_eligible_val, m2_codes_val, _m2_detail = _strict_m2_verdict(m2_eligibility)
        if not m2_ok:
            checks["m2_eligibility"] = "invalid"
            codes.append(PitCutoffReasonCode.M2_INVALID)
        else:
            m2_eligible = m2_eligible_val
            m2_codes = m2_codes_val
            checks["m2_eligibility"] = "ok" if m2_eligible else "refused"
            if not m2_eligible:
                codes.append(PitCutoffReasonCode.M2_REFUSED)

    # --- M3 concept mapping (independent of the cutoff) -------------------
    mapping_status: Optional[str] = None
    mapping_identity: Optional[Dict[str, Any]] = None
    if mapping_decision is not None:
        m3_ok, mapping_status_val, _m3_detail = _strict_m3_status(mapping_decision)
        mapping_identity = _mapping_identity_evidence(mapping_decision)
        if not m3_ok:
            checks["concept_mapping"] = "invalid"
            codes.append(PitCutoffReasonCode.CONCEPT_MAPPING_INVALID)
        else:
            mapping_status = mapping_status_val
            if mapping_status not in ("exact", "accepted"):
                checks["concept_mapping"] = "not_accepted"
                codes.append(PitCutoffReasonCode.CONCEPT_MAPPING_NOT_ACCEPTED)
            else:
                # Authorization depends only on the decision evidence, not the
                # cutoff — run it so the real result is preserved (never faked).
                try:
                    auth_ok, auth_detail = _authorize_mapping_evidence(
                        mapping_decision, mapping_status)
                except Exception as exc:  # noqa: BLE001 - untrustworthy evidence is refused
                    auth_ok, auth_detail = False, f"authorization evidence validation raised: {exc!r}"
                mapping_identity["mapping_authorized"] = bool(auth_ok)
                mapping_identity["mapping_authorization_detail"] = "" if auth_ok else auth_detail
                checks["mapping_authorization"] = "authorized" if auth_ok else "unauthorized"
                if not auth_ok:
                    codes.append(PitCutoffReasonCode.CONCEPT_MAPPING_UNAUTHORIZED)
                elif _is_genuine_observation(observation):
                    # Binding needs the observation's provenance; run it so a
                    # proven bind is recorded as True and a failed one as False.
                    bind_ok, bind_code, _bind_detail, mapping_identity = _bind_mapping_identity(
                        mapping_decision, observation.provenance, mapping_identity)
                    checks["mapping_identity"] = "bound" if bind_ok else "unbound"
                    if not bind_ok:
                        codes.append(bind_code)
    elif require_concept_mapping:
        checks["concept_mapping"] = "missing"
        codes.append(PitCutoffReasonCode.CONCEPT_MAPPING_MISSING)

    return _refuse_verdict(
        codes=codes,
        cutoff_utc=None,
        detail="cutoff is missing, not a datetime, naive, or not convertible to UTC",
        observation=observation,
        checks=checks,
        m2_eligible=m2_eligible,
        m2_codes=m2_codes,
        concept_mapping_status=mapping_status,
        mapping_identity=mapping_identity,
    )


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
    # REM-M4-G-FIX2: normalise through the UTC-only boundary. A non-canonical-UTC
    # tzinfo (any ZoneInfo, any fixed offset, any custom tz) is refused
    # (NON_UTC_TIMEZONE) *before* any timezone-dependent operation; a
    # naive/wrong-type cutoff keeps the established CUTOFF_INVALID refusal.
    cutoff_utc, cutoff_code = _to_utc_for(cutoff, PitCutoffReasonCode.CUTOFF_INVALID)
    if cutoff_utc is None:
        checks["cutoff"] = "invalid"
        # An invalid cutoff forbids any temporal conclusion, but M2/M3 evidence
        # that can be independently validated must still be preserved rather than
        # discarded (FIX4-FIX2-FIX1). No ELIGIBLE/INELIGIBLE is ever produced here.
        return _refuse_invalid_cutoff(
            observation,
            m2_eligibility=m2_eligibility,
            mapping_decision=mapping_decision,
            checks=checks,
            require_concept_mapping=require_concept_mapping,
            invalid_cutoff_code=cutoff_code or PitCutoffReasonCode.CUTOFF_INVALID,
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

    # --- M2 eligibility input (if supplied) — STRICT runtime types --------
    # F2: never truthiness-coerce. `eligible` must be an actual bool; `codes()`
    # must return the documented shape of valid reason-code strings; a hostile
    # subclass or an exception refuses. bool()/str() are never used here.
    m2_eligible: Optional[bool] = None
    m2_codes: Tuple[str, ...] = ()
    if m2_eligibility is not None:
        m2_ok, m2_eligible, m2_codes, m2_detail = _strict_m2_verdict(m2_eligibility)
        if not m2_ok:
            checks["m2_eligibility"] = "invalid"
            return _refuse_verdict(
                codes=[PitCutoffReasonCode.M2_INVALID],
                cutoff_utc=cutoff_utc,
                detail=m2_detail,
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

    # --- M3 concept mapping (optional / required) — STRICT + BOUND --------
    # F1: an ACCEPTED/EXACT decision must authorize THIS observation. A valid
    # mapping for another concept/taxonomy must never authorize this one. F2:
    # the status/accepted semantics are read strictly (no bool() coercion) and a
    # hostile subclass/exception refuses.
    mapping_status: Optional[str] = None
    mapping_identity: Optional[Dict[str, Any]] = None
    if mapping_decision is not None:
        m3_ok, mapping_status, m3_detail = _strict_m3_status(mapping_decision)
        mapping_identity = _mapping_identity_evidence(mapping_decision)
        if not m3_ok:
            checks["concept_mapping"] = "invalid"
            return _refuse_verdict(
                codes=[PitCutoffReasonCode.CONCEPT_MAPPING_INVALID],
                cutoff_utc=cutoff_utc,
                detail=m3_detail,
                observation=observation, checks=checks,
                m2_eligible=m2_eligible, m2_codes=m2_codes,
                concept_mapping_status=mapping_status,
                mapping_identity=mapping_identity,
            )
        checks["concept_mapping"] = "accepted"
        if mapping_status not in ("exact", "accepted"):
            checks["concept_mapping"] = "not_accepted"
            return _refuse_verdict(
                codes=[PitCutoffReasonCode.CONCEPT_MAPPING_NOT_ACCEPTED],
                cutoff_utc=cutoff_utc,
                detail=f"M3 mapping status is {mapping_status!r}, not EXACT/ACCEPTED",
                observation=observation, checks=checks,
                m2_eligible=m2_eligible, m2_codes=m2_codes,
                concept_mapping_status=mapping_status,
                mapping_identity=mapping_identity,
            )
        # F1 (FIX2): an EXACT/ACCEPTED enum is not proof. The decision's complete
        # evidence must re-resolve through M3 to an authorized mapping.
        # FIX3 F1: fail closed if the authorizer raises — a guard that can throw
        # must never crash the resolver or silently continue past authorization.
        try:
            auth_ok, auth_detail = _authorize_mapping_evidence(mapping_decision, mapping_status)
        except Exception as exc:  # noqa: BLE001 - untrustworthy evidence is refused
            auth_ok, auth_detail = False, f"authorization evidence validation raised: {exc!r}"
        # FIX3 F1: preserve the authorization result + evidence so it reaches every
        # verdict (and the fingerprint payload) rather than being discarded.
        mapping_identity["mapping_authorized"] = bool(auth_ok)
        mapping_identity["mapping_authorization_detail"] = "" if auth_ok else auth_detail
        if not auth_ok:
            checks["concept_mapping"] = "unauthorized"
            checks["mapping_authorization"] = "unauthorized"
            return _refuse_verdict(
                codes=[PitCutoffReasonCode.CONCEPT_MAPPING_UNAUTHORIZED],
                cutoff_utc=cutoff_utc,
                detail=auth_detail,
                observation=observation, checks=checks,
                m2_eligible=m2_eligible, m2_codes=m2_codes,
                concept_mapping_status=mapping_status,
                mapping_identity=mapping_identity,
            )
        checks["mapping_authorization"] = "authorized"
        # F1: bind the (accepted) source identity to THIS observation's provenance.
        bind_ok, bind_code, bind_detail, mapping_identity = _bind_mapping_identity(
            mapping_decision, prov, mapping_identity)
        if not bind_ok:
            checks["mapping_identity"] = "unbound"
            return _refuse_verdict(
                codes=[bind_code],
                cutoff_utc=cutoff_utc,
                detail=bind_detail,
                observation=observation, checks=checks,
                m2_eligible=m2_eligible, m2_codes=m2_codes,
                concept_mapping_status=mapping_status,
                mapping_identity=mapping_identity,
            )
        checks["mapping_identity"] = "bound"
    elif require_concept_mapping:
        checks["concept_mapping"] = "missing"
        return _refuse_verdict(
            codes=[PitCutoffReasonCode.CONCEPT_MAPPING_MISSING],
            cutoff_utc=cutoff_utc,
            detail="a concept mapping is required but none was supplied",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
        )

    def refuse(*, codes, cutoff_utc, detail, observation=None, checks=None,
               m2_eligible=None, m2_codes=(), concept_mapping_status=mapping_status,
               mapping_identity=mapping_identity):
        """Post-authorization refusal that ALWAYS carries the established
        mapping evidence (identity binding + authorization result/detail)
        into the verdict, so every downstream terminal path preserves it.
        """
        return _refuse_verdict(
            codes=codes, cutoff_utc=cutoff_utc, detail=detail,
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=concept_mapping_status,
            mapping_identity=mapping_identity,
        )

    # --- provenance / value / temporal sanity (re-verify, never trust) ----
    try:
        prov_issues = prov.issues()
    except Exception:  # noqa: BLE001
        checks["provenance"] = "invalid"
        return refuse(
            codes=[PitCutoffReasonCode.OBSERVATION_INVALID],
            cutoff_utc=cutoff_utc,
            detail="provenance.issues() raised",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    if not isinstance(prov_issues, tuple) or not all(isinstance(i, _ff.FilingFactIssue) for i in prov_issues):
        checks["provenance"] = "invalid"
        return refuse(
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
        return refuse(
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
        return refuse(
            codes=[code], cutoff_utc=cutoff_utc,
            detail=f"value={observation.value!r} is not a finite real number",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    checks["value"] = "ok"

    # Availability: present, aware, and >= the conservative floor recomputed
    # from `filed`. Never derived from period_end; never trusted for a tz alone.
    # REM-M4-G-FIX2: a non-canonical-UTC tzinfo (any ZoneInfo, any fixed offset,
    # any custom tz) is refused (NON_UTC_TIMEZONE) *before* any timezone-dependent
    # operation; a naive datetime keeps the NAIVE_TIMESTAMP refusal.
    availability_utc, avail_code = _to_utc_for(
        observation.availability, PitCutoffReasonCode.NAIVE_TIMESTAMP)
    if observation.availability is None:
        checks["availability"] = "missing"
        return refuse(
            codes=[PitCutoffReasonCode.AVAILABILITY_MISSING],
            cutoff_utc=cutoff_utc,
            detail="availability is missing; fact cannot be proven public",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    if availability_utc is None:
        checks["availability"] = "naive_or_invalid"
        return refuse(
            codes=[avail_code or PitCutoffReasonCode.NAIVE_TIMESTAMP],
            cutoff_utc=cutoff_utc,
            detail="availability is naive, carries an untrusted timezone, or is not a datetime",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )

    filed = prov.filed
    if not _is_real_date(filed):
        checks["availability_floor"] = "unresolvable"
        return refuse(
            codes=[PitCutoffReasonCode.AVAILABILITY_UNRESOLVABLE],
            cutoff_utc=cutoff_utc,
            detail="filed is missing/invalid; availability floor unverifiable",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    # REM-M4-B: a type-valid but extreme `filed` (e.g. date.max) can make the
    # floor arithmetic raise (OverflowError). Any exception while computing the
    # floor must fail closed as unresolvable — never escape the public API and
    # never be treated as eligibility. Narrowly scoped to the floor computation.
    try:
        floor = _ff.availability_for(filed, policy=norm_policy)
        floor_utc = _to_utc(floor)
    except Exception:  # noqa: BLE001 - untrustworthy floor is refused, not fatal
        floor_utc = None
    if floor_utc is None:
        checks["availability_floor"] = "unresolvable"
        return refuse(
            codes=[PitCutoffReasonCode.AVAILABILITY_UNRESOLVABLE],
            cutoff_utc=cutoff_utc,
            detail="conservative availability floor could not be established",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    if availability_utc < floor_utc:
        checks["availability_floor"] = "before_filing"
        return refuse(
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
        return refuse(
            codes=[PitCutoffReasonCode.AMENDMENT_UNCERTAIN],
            cutoff_utc=cutoff_utc,
            detail="amendment role could not be determined",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    if role is _ff.AmendmentRole.UNKNOWN and not _blank(prov.form):
        checks["amendment_role"] = "unknown"
        return refuse(
            codes=[PitCutoffReasonCode.AMENDMENT_SCOPE_UNKNOWN],
            cutoff_utc=cutoff_utc,
            detail=f"cannot classify form {prov.form!r} as original/amendment",
            observation=observation, checks=checks,
            m2_eligible=m2_eligible, m2_codes=m2_codes,
            concept_mapping_status=mapping_status,
        )
    checks["amendment_role"] = "ok"

    # --- THE cutoff comparison (inclusive) --------------------------------
    mi = mapping_identity or {}
    prov_identity = _provenance_identity(prov)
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
            cik=prov_identity.get("cik"),
            taxonomy=prov_identity.get("taxonomy"),
            source_evidence_id=prov_identity.get("source_evidence_id"),
            source_sha256=prov_identity.get("source_sha256"),
            fiscal_year=prov_identity.get("fiscal_year"),
            fiscal_period=prov_identity.get("fiscal_period"),
            period_start=prov_identity.get("period_start"),
            frame=prov_identity.get("frame"),
            cutoff_utc=cutoff_utc,
            m2_eligible=m2_eligible, m2_codes=tuple(sorted(m2_codes)),
            concept_mapping_status=mapping_status,
            mapping_source_qname=mi.get("source_qname"),
            mapping_source_local_name=mi.get("source_local_name"),
            mapping_source_taxonomy=mi.get("source_taxonomy"),
            mapping_source_namespace=mi.get("source_namespace"),
            mapping_source_taxonomy_version=mi.get("source_taxonomy_version"),
            mapping_source_evidence_id=mi.get("source_evidence_id"),
            mapping_source_sha256=mi.get("source_sha256"),
            mapping_identity_bound=mi.get("identity_bound"),
            mapping_authorized=mi.get("mapping_authorized"),
            mapping_authorization_detail=mi.get("mapping_authorization_detail", ""),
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
        cik=prov_identity.get("cik"),
        taxonomy=prov_identity.get("taxonomy"),
        source_evidence_id=prov_identity.get("source_evidence_id"),
        source_sha256=prov_identity.get("source_sha256"),
        fiscal_year=prov_identity.get("fiscal_year"),
        fiscal_period=prov_identity.get("fiscal_period"),
        period_start=prov_identity.get("period_start"),
        frame=prov_identity.get("frame"),
        cutoff_utc=cutoff_utc,
        m2_eligible=m2_eligible, m2_codes=tuple(sorted(m2_codes)),
        concept_mapping_status=mapping_status,
        mapping_source_qname=mi.get("source_qname"),
        mapping_source_local_name=mi.get("source_local_name"),
        mapping_source_taxonomy=mi.get("source_taxonomy"),
        mapping_source_namespace=mi.get("source_namespace"),
        mapping_source_taxonomy_version=mi.get("source_taxonomy_version"),
        mapping_source_evidence_id=mi.get("source_evidence_id"),
        mapping_source_sha256=mi.get("source_sha256"),
        mapping_identity_bound=mi.get("identity_bound"),
        mapping_authorized=mi.get("mapping_authorized"),
        mapping_authorization_detail=mi.get("mapping_authorization_detail", ""),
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


def _candidate_sort_key(v: PitObservationVerdict) -> Tuple[str, str, str, str, str]:
    """Total, input-order-independent ordering for candidate verdicts.

    REM-M4-C / REM-M4-F: the four identity fields alone are not a total order —
    two observations can share (concept, unit, period_end, accession) yet differ
    in availability/filed/form/value or in source provenance. Appending the
    verdict fingerprint (which now covers the full provenance identity) makes the
    ordering total and stable regardless of input order, so candidate ordering
    and any downstream fingerprint never depend on iteration order.
    """
    return (v.concept or "", v.unit or "",
            v.period_end.isoformat() if _is_real_date(v.period_end) else "",
            v.accession_number or "",
            v.fingerprint())


def _resolve_group(
    key: Tuple[str, str, date],
    verdicts: Sequence[PitObservationVerdict],
    cutoff_utc: Optional[datetime],
) -> PitCutoffDecision:
    """Resolve one (concept, unit, period_end) group at the cutoff.

    Only verdicts that are ELIGIBLE (time-qualified) participate in conflict
    resolution. Future amendments are INELIGIBLE and excluded, so they cannot
    leak. Any REFUSED verdict poisons the group (a sibling we cannot trust means
    the fact is not established).

    ``cutoff_utc`` may be ``None`` (invalid cutoff): every per-observation verdict
    is then REFUSED, so the group resolves to REFUSED while retaining the
    evidence — it is never silently dropped.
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

    # REM-M4-C / REM-M4-F: identical observations (same accession, value AND all
    # other material evidence, including the full M2 source-provenance identity)
    # collapse. A same-accession set whose members differ in any material evidence
    # (availability/filed/form/value/authorization/cik/taxonomy/source hash/fiscal
    # frame/...) is ambiguous evidence for one accession and is refused
    # deterministically, independent of input order. The signature is the full
    # verdict fingerprint, which now covers the complete provenance identity, so
    # no material difference is silently collapsed and the representative can
    # never be chosen by input order.
    deduped: List[PitObservationVerdict] = []
    seen: set = set()
    for v in eligible:
        sig = v.fingerprint()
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
    # REM-M4-G-FIX2: normalise the cutoff through the UTC-only boundary.
    # A non-canonical-UTC tzinfo yields (None, NON_UTC_TIMEZONE); a naive/wrong-type
    # cutoff yields (None, CUTOFF_INVALID). The aggregate code reflects which.
    cutoff_utc, cutoff_code = _to_utc_for(cutoff, PitCutoffReasonCode.CUTOFF_INVALID)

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

    # B1 (FIX4-FIX2): zero observations proves nothing and must fail closed. An
    # empty input is NEVER "all facts proven unavailable" (INELIGIBLE) and never
    # ELIGIBLE — it is REFUSED with an explicit code.
    try:
        n_observations = len(observations)
    except Exception:  # noqa: BLE001 - a hostile sequence must not crash us
        return _refused_snapshot(cutoff_utc, [PitCutoffReasonCode.OBSERVATION_INVALID],
                                 "observations length could not be determined")
    if n_observations == 0:
        return _refused_snapshot(cutoff_utc, [PitCutoffReasonCode.NO_OBSERVATIONS],
                                 "snapshot requires at least one observation")

    verdicts: List[PitObservationVerdict] = []
    iteration_failed = False
    # REM-M4-E (F2): a hostile/malformed sequence can raise mid-iteration. Any
    # ordinary exception must fail closed — never escape the public API and never
    # let a partial pass masquerade as a complete snapshot. We retain the verdicts
    # already observed (audit evidence) but force the aggregate status to REFUSED
    # via an explicit OBSERVATION_INVALID code. BaseException (KeyboardInterrupt,
    # SystemExit) is deliberately NOT caught.
    iterator = None
    try:
        iterator = iter(observations)
    except Exception:  # noqa: BLE001 - a hostile __iter__ must not crash us
        return _refused_snapshot(cutoff_utc, [PitCutoffReasonCode.OBSERVATION_INVALID],
                                 "observations iteration could not be started")
    while True:
        try:
            obs = next(iterator)
        except StopIteration:
            break
        except Exception:  # noqa: BLE001 - incomplete iteration must fail closed
            iteration_failed = True
            break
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
    # B2 (FIX4-FIX2): resolve every group regardless of cutoff validity. When the
    # cutoff is invalid each verdict is REFUSED, so the group resolves to REFUSED
    # and its keyed evidence is preserved. Gating this on `cutoff_utc is not None`
    # silently dropped keyed verdicts (only unkeyed ones survived).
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
        aggregate_codes.append(cutoff_code or PitCutoffReasonCode.CUTOFF_INVALID)
    elif iteration_failed:
        status = CutoffStatus.REFUSED
        aggregate_codes.append(PitCutoffReasonCode.OBSERVATION_INVALID)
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
