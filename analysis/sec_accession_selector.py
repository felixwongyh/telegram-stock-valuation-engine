"""T253 - isolated, deterministic SEC accession selector.

This module selects one accession-level :class:`data.filing_facts.FilingFactObservation`
for a single economic period from a caller-supplied candidate set. It is a pure,
deterministic selection utility. It performs no I/O, reads no clock or
environment, and is not wired into the production valuation path.

The selector decides *which reported observation* to prefer; it does not
authenticate SEC origin. ``source_sha256`` identifies the Company Facts payload
bytes, not an individual accession's filing document. No selection here is a
statement of formal restatement, accounting truth, qualification, signer or
SOLVED authority.

Policies (explicitly two, no others):

* ``LATEST_ELIGIBLE`` - the uniquely latest eligible reporting observation at
  ``cutoff``. A later amendment may supersede an earlier original. Equal-value
  accessions with identical ordering metadata may collapse for selection, but
  every accession record is retained. Conflicting values with identical latest
  ordering metadata refuse.
* ``EARLIEST_ORIGINAL`` - the uniquely earliest eligible non-amendment original
  filing. Amendments and unknown roles never become the selected original. Later
  observations are retained as comparative evidence; they never replace the
  as-first-reported selection.

Eligibility precedes financial integrity, matching T250: a valid observation
whose timezone-aware availability is strictly after ``cutoff`` is excluded before
its value, period or dimensions are inspected. Availability at or before
``cutoff`` is eligible (inclusive). Missing, naive, malformed or uncomparable
availability is unknown: the observation is still integrity-validated, then
excluded; it is never presumed future.

Grouping never merges different issuers, taxonomies, concepts, units, economic
periods or dimensional contexts. ``fy``/``fp`` are preserved as evidence but are
not economic-period identity. The result is immutable and refuses rather than
selecting arbitrarily.

History flags never infer chronology from accession order. A distinct-accession
pair with identical ``(availability, filed)`` is chronologically unresolved:
same values are not proof of repetition, and differing values are an unresolved
conflict that forces ``UNKNOWN``. ``KNOWN_UNCHANGED`` additionally requires at
least two distinct accessions and no unresolved equal-ordering pair.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any

from data.filing_facts import (
    AmendmentRole,
    FilingFactObservation,
    FilingFactReasonCode,
)

#: Stable policy version recorded in every result.
POLICY_VERSION = "1.0"


class AccessionPolicy(str, Enum):
    """The two supported accession-selection policies."""

    LATEST_ELIGIBLE = "LATEST_ELIGIBLE"
    EARLIEST_ORIGINAL = "EARLIEST_ORIGINAL"


class AccessionSelectionStatus(str, Enum):
    """Explicit success/failure discriminator."""

    SELECTED = "SELECTED"
    REFUSED = "REFUSED"


class RestatementStatus(str, Enum):
    """Conservative changed-value classification.

    ``KNOWN_UNCHANGED`` only means no changed value was observed within this
    selector's examined eligible candidate set. It is not a claim that no
    restatement exists anywhere.
    """

    KNOWN_UNCHANGED = "KNOWN_UNCHANGED"
    CHANGED_OBSERVED = "CHANGED_OBSERVED"
    UNKNOWN = "UNKNOWN"


class AccessionRefusalCode(str, Enum):
    """Stable refusal / rejection codes."""

    INVALID_CUTOFF = "INVALID_CUTOFF"
    INVALID_POLICY = "INVALID_POLICY"
    INVALID_REQUEST = "INVALID_REQUEST"
    OBSERVATION_INVALID = "OBSERVATION_INVALID"
    POST_CUTOFF = "POST_CUTOFF"
    AVAILABILITY_UNKNOWN = "AVAILABILITY_UNKNOWN"
    CONCEPT_MISMATCH = "CONCEPT_MISMATCH"
    UNIT_MISMATCH = "UNIT_MISMATCH"
    NON_FINITE_VALUE = "NON_FINITE_VALUE"
    INSTANT_OBSERVATION = "INSTANT_OBSERVATION"
    MALFORMED_DURATION = "MALFORMED_DURATION"
    MALFORMED_DIMENSIONS = "MALFORMED_DIMENSIONS"
    AMENDMENT_UNKNOWN = "AMENDMENT_UNKNOWN"
    AMENDMENT_NOT_ORIGINAL = "AMENDMENT_NOT_ORIGINAL"
    NO_CANDIDATES = "NO_CANDIDATES"
    NO_ORIGINAL_CANDIDATE = "NO_ORIGINAL_CANDIDATE"
    MULTIPLE_CANDIDATE_GROUPS = "MULTIPLE_CANDIDATE_GROUPS"
    AMBIGUOUS_LATEST = "AMBIGUOUS_LATEST"
    AMBIGUOUS_EARLIEST = "AMBIGUOUS_EARLIEST"
    SELECTION_EXCLUDED = "SELECTION_EXCLUDED"
    NO_SELECTABLE_CANDIDATE = "NO_SELECTABLE_CANDIDATE"


@dataclass(frozen=True)
class AccessionEvidence:
    """Immutable evidence reference for one inspected observation.

    ``observation`` preserves the actual repository observation. The flattened
    fields make the decision record readable without reconstructing provenance.
    """

    observation: FilingFactObservation
    accession_number: str
    form: str
    filed: date | None
    availability: datetime | None
    fiscal_year: int | None
    fiscal_period: str | None
    value: float | None
    concept: str
    taxonomy: str | None
    unit: str
    cik: str
    period_start: date | None
    period_end: date | None
    dimensions: tuple[tuple[str, str], ...]
    amendment_role: AmendmentRole
    source_sha256: str
    source_evidence_id: str


@dataclass(frozen=True)
class AccessionRejection:
    """Immutable rejection reason for an alternative or excluded observation."""

    reason_code: AccessionRefusalCode
    detail: str
    accession_number: str = ""
    form: str | None = None
    filed: date | None = None
    availability: datetime | None = None


@dataclass(frozen=True)
class AccessionSelection:
    """Immutable accession-selection result.

    A REFUSED result never carries ``selected`` or ``selected_evidence``.
    """

    status: AccessionSelectionStatus
    policy: AccessionPolicy | None
    policy_version: str
    requested_concept: str
    requested_unit: str
    cutoff: datetime | None
    issuer_cik: str | None
    period_start: date | None
    period_end: date | None
    selected: FilingFactObservation | None
    selected_evidence: AccessionEvidence | None
    repeated_in_later_filings: bool
    changed_value_observed: bool
    restatement_status: RestatementStatus
    inspected: tuple[AccessionEvidence, ...] = ()
    rejected: tuple[AccessionRejection, ...] = ()
    refusal_code: AccessionRefusalCode | None = None
    refusal_reason: str | None = None

    @property
    def ok(self) -> bool:
        return self.status is AccessionSelectionStatus.SELECTED


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _is_aware(value: Any) -> bool:
    if not isinstance(value, datetime) or value.tzinfo is None:
        return False
    try:
        return value.utcoffset() is not None
    except (TypeError, ValueError, OverflowError):
        return False


def _availability_band(obs: FilingFactObservation, cutoff: datetime) -> str:
    """Return ``post_cutoff``, ``eligible`` or ``unknown``.

    Only a timezone-aware datetime strictly later than ``cutoff`` is
    ``post_cutoff``. Timezone-aware at/before cutoff is ``eligible``. Anything
    else is ``unknown`` and must not be presumed future.
    """
    avail = getattr(obs, "availability", None)
    if not isinstance(avail, datetime):
        return "unknown"
    try:
        if avail.tzinfo is None or avail.utcoffset() is None:
            return "unknown"
        if avail > cutoff:
            return "post_cutoff"
        return "eligible"
    except (TypeError, ValueError, OverflowError):
        return "unknown"


def _local_name(concept: Any) -> str:
    return str(concept or "").strip().split(":")[-1]


def _split_concept(concept: str) -> tuple[str | None, str]:
    text = str(concept or "").strip()
    if ":" in text:
        taxonomy, local = text.split(":", 1)
        return taxonomy.strip() or None, local.strip()
    return None, text


def _concept_matches(obs: FilingFactObservation, taxonomy: str | None, local: str) -> bool:
    prov = obs.provenance
    if _local_name(prov.concept) != local:
        return False
    if taxonomy is None:
        return True
    return str(prov.taxonomy or "") == taxonomy


def _normalise_dimensions(value: Any) -> tuple[tuple[str, str], ...] | None:
    try:
        raw = tuple(value or ())
    except TypeError:
        return None
    out: list[tuple[str, str]] = []
    for item in raw:
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            return None
        axis, member = item
        if not isinstance(axis, str) or not isinstance(member, str):
            return None
        if not axis or not member:
            return None
        out.append((axis, member))
    return tuple(out)


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _evidence(obs: FilingFactObservation) -> AccessionEvidence:
    prov = obs.provenance
    dims = _normalise_dimensions(prov.dimensions)
    return AccessionEvidence(
        observation=obs,
        accession_number=str(prov.accession_number),
        form=str(prov.form),
        filed=prov.filed if type(prov.filed) is date else None,
        availability=obs.availability if isinstance(obs.availability, datetime) else None,
        fiscal_year=prov.fiscal_year,
        fiscal_period=prov.fiscal_period,
        value=_safe_float(obs.value),
        concept=str(prov.concept),
        taxonomy=prov.taxonomy,
        unit=str(prov.unit),
        cik=str(prov.cik),
        period_start=prov.period_start if type(prov.period_start) is date else None,
        period_end=prov.period_end if type(prov.period_end) is date else None,
        dimensions=dims or (),
        amendment_role=prov.amendment_role,
        source_sha256=str(prov.source_sha256),
        source_evidence_id=str(prov.source_evidence_id),
    )


def _rejection_from_obs(
    obs: FilingFactObservation, code: AccessionRefusalCode, detail: str
) -> AccessionRejection:
    prov = obs.provenance
    return AccessionRejection(
        reason_code=code,
        detail=detail,
        accession_number=str(prov.accession_number),
        form=str(prov.form) if prov.form is not None else None,
        filed=prov.filed if type(prov.filed) is date else None,
        availability=obs.availability if isinstance(obs.availability, datetime) else None,
    )


def _validate_candidate(
    obs: FilingFactObservation,
) -> tuple[AccessionRefusalCode, str] | None:
    """Return a rejection code/detail, or ``None`` when the fact is valid."""
    value = obs.value
    if isinstance(value, bool):
        return AccessionRefusalCode.OBSERVATION_INVALID, "boolean value is not a financial quantity"
    fvalue = _safe_float(value)
    if fvalue is None:
        return AccessionRefusalCode.OBSERVATION_INVALID, "non-numeric value"
    if not math.isfinite(fvalue):
        return AccessionRefusalCode.NON_FINITE_VALUE, f"non-finite value {fvalue!r}"

    issues = obs.issues()
    if issues:
        first = issues[0]
        if first.code is FilingFactReasonCode.AMENDMENT_SCOPE_UNKNOWN:
            return AccessionRefusalCode.AMENDMENT_UNKNOWN, f"{first.code.value}: {first.detail}"
        return AccessionRefusalCode.OBSERVATION_INVALID, f"{first.code.value}: {first.detail}"

    prov = obs.provenance
    start = prov.period_start
    end = prov.period_end
    if start is None:
        return (
            AccessionRefusalCode.INSTANT_OBSERVATION,
            f"instant fact (no period_start) accession={prov.accession_number!r}",
        )
    if type(start) is not date or type(end) is not date or start >= end:
        return (
            AccessionRefusalCode.MALFORMED_DURATION,
            f"reversed/invalid duration {start!r}..{end!r}",
        )
    if _normalise_dimensions(prov.dimensions) is None:
        return (
            AccessionRefusalCode.MALFORMED_DIMENSIONS,
            f"malformed dimensions {getattr(prov, 'dimensions', None)!r}",
        )
    return None


def _group_key(obs: FilingFactObservation) -> tuple[Any, ...]:
    """Identity that must never be merged: issuer/taxonomy/concept/unit/period/dims."""
    prov = obs.provenance
    return (
        str(prov.cik),
        str(prov.taxonomy or ""),
        _local_name(prov.concept),
        str(prov.unit),
        prov.period_start,
        prov.period_end,
        _normalise_dimensions(prov.dimensions) or (),
    )


def _identity(obs: FilingFactObservation) -> tuple[Any, ...]:
    """Exact-duplicate identity used only to collapse identical observations."""
    prov = obs.provenance
    return (
        str(prov.cik),
        str(prov.accession_number),
        str(prov.form),
        prov.filed,
        prov.period_start,
        prov.period_end,
        str(prov.concept),
        str(prov.taxonomy or ""),
        str(prov.unit),
        _normalise_dimensions(prov.dimensions) or (),
        _safe_float(obs.value),
        str(prov.source_sha256),
        str(prov.source_evidence_id),
        obs.availability,
    )


def _order_key(obs: FilingFactObservation) -> tuple[datetime, date]:
    """Actual availability first; filed only as a consistency tie-breaker."""
    return (obs.availability, obs.provenance.filed)  # type: ignore[return-value]


@dataclass(frozen=True)
class _HistoryAssessment:
    repeated: bool
    changed: bool
    chronology_sufficient: bool
    unresolved_conflict: bool


def _history_assessment(candidates: Sequence[FilingFactObservation]) -> _HistoryAssessment:
    """Assess chronology without inventing an order for tied accessions.

    A pair contributes to ``repeated``/``changed`` only when one accession has a
    strictly greater ``(availability, filed)`` ordering key. A distinct-accession
    pair with identical ordering metadata is chronologically unresolved: same
    values do not prove repetition, and different values are an unresolved
    conflict that forces ``UNKNOWN`` and suppresses confirmed repeated/changed
    claims. Accession lexical order is never used as chronology.
    """
    ordered = sorted(candidates, key=_order_key)
    strict_same = False
    strict_different = False
    equal_order_same = False
    equal_order_different = False

    for i, earlier in enumerate(ordered):
        for later in ordered[i + 1:]:
            same_value = _safe_float(earlier.value) == _safe_float(later.value)
            earlier_key = _order_key(earlier)
            later_key = _order_key(later)
            if earlier_key < later_key:
                if same_value:
                    strict_same = True
                else:
                    strict_different = True
                continue
            if later.provenance.accession_number == earlier.provenance.accession_number:
                # Same accession is not a distinct-accession comparison.
                continue
            if same_value:
                equal_order_same = True
            else:
                equal_order_different = True

    unresolved_conflict = equal_order_different
    chronology_sufficient = not (equal_order_same or equal_order_different)
    return _HistoryAssessment(
        repeated=strict_same and not unresolved_conflict,
        changed=strict_different and not unresolved_conflict,
        chronology_sufficient=chronology_sufficient,
        unresolved_conflict=unresolved_conflict,
    )


def _restatement_status(
    assessment: _HistoryAssessment, candidates: Sequence[FilingFactObservation]
) -> RestatementStatus:
    if assessment.unresolved_conflict:
        return RestatementStatus.UNKNOWN
    if assessment.changed:
        return RestatementStatus.CHANGED_OBSERVED
    accessions = {c.provenance.accession_number for c in candidates}
    if assessment.chronology_sufficient and len(accessions) >= 2:
        return RestatementStatus.KNOWN_UNCHANGED
    return RestatementStatus.UNKNOWN


def _sorted_evidence(evidence: Sequence[AccessionEvidence]) -> tuple[AccessionEvidence, ...]:
    return tuple(sorted(evidence, key=lambda e: (
        e.accession_number,
        e.form,
        e.filed or date.min,
        str(e.availability or ""),
        e.cik,
        e.concept,
        e.taxonomy or "",
        e.unit,
        str(e.period_start or ""),
        str(e.period_end or ""),
        str(e.dimensions),
        str(e.value),
        str(e.fiscal_year or ""),
        e.fiscal_period or "",
        e.amendment_role.value,
        e.source_sha256,
        e.source_evidence_id,
    )))


def _dedupe_rejections(
    rejected: Sequence[AccessionRejection],
) -> tuple[AccessionRejection, ...]:
    seen: set[tuple[Any, ...]] = set()
    out: list[AccessionRejection] = []
    for item in rejected:
        key = (
            item.reason_code,
            item.accession_number,
            item.detail,
            item.form,
            item.filed,
            item.availability,
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return tuple(sorted(out, key=lambda r: (r.reason_code.value, r.accession_number, r.detail)))


def _coerce_policy(policy: Any) -> AccessionPolicy | None:
    if isinstance(policy, AccessionPolicy):
        return policy
    if isinstance(policy, str):
        try:
            return AccessionPolicy(policy)
        except ValueError:
            return None
    return None


def _refused(
    *,
    policy: AccessionPolicy | None,
    requested_concept: str,
    requested_unit: str,
    cutoff: datetime | None,
    code: AccessionRefusalCode,
    detail: str,
    issuer_cik: str | None = None,
    period_start: date | None = None,
    period_end: date | None = None,
    inspected: Sequence[AccessionEvidence] = (),
    rejected: Sequence[AccessionRejection] = (),
    repeated: bool = False,
    changed: bool = False,
) -> AccessionSelection:
    return AccessionSelection(
        status=AccessionSelectionStatus.REFUSED,
        policy=policy,
        policy_version=POLICY_VERSION,
        requested_concept=requested_concept,
        requested_unit=requested_unit,
        cutoff=cutoff,
        issuer_cik=issuer_cik,
        period_start=period_start,
        period_end=period_end,
        selected=None,
        selected_evidence=None,
        repeated_in_later_filings=repeated,
        changed_value_observed=changed,
        restatement_status=RestatementStatus.UNKNOWN,
        inspected=_sorted_evidence(inspected),
        rejected=_dedupe_rejections(rejected),
        refusal_code=code,
        refusal_reason=detail,
    )


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------
def select_accession_per_period(
    observations: Sequence[FilingFactObservation],
    *,
    concept: str,
    unit: str,
    cutoff: datetime,
    policy: AccessionPolicy | str,
    selection_filter: Callable[[FilingFactObservation], bool] | None = None,
) -> AccessionSelection:
    """Select one accession for a single economic period.

    The caller supplies observations for one economic period (possibly repeated
    across filings). If the candidate set spans more than one issuer, concept,
    taxonomy, unit, period or dimensional context, the result is REFUSED rather
    than merging distinct facts. Exact duplicates are collapsed only for
    selection; every evidence record is retained.

    ``selection_filter`` constrains which already-valid eligible candidates may
    be selected. It does not reduce the full period history used for inspected
    evidence, rejected alternatives, changed/repeated flags or chronology
    assessment. A candidate excluded only by the filter is retained in
    ``inspected`` and is recorded with ``SELECTION_EXCLUDED``.
    """
    requested_concept = str(concept) if concept is not None else ""
    requested_unit = str(unit) if unit is not None else ""
    policy_enum = _coerce_policy(policy)

    if not _is_aware(cutoff):
        return _refused(
            policy=policy_enum,
            requested_concept=requested_concept,
            requested_unit=requested_unit,
            cutoff=None,
            code=AccessionRefusalCode.INVALID_CUTOFF,
            detail="cutoff must be a timezone-aware datetime",
        )
    if not requested_concept.strip():
        return _refused(
            policy=policy_enum,
            requested_concept=requested_concept,
            requested_unit=requested_unit,
            cutoff=cutoff,
            code=AccessionRefusalCode.INVALID_REQUEST,
            detail="concept must be a non-empty string",
        )
    if not requested_unit.strip():
        return _refused(
            policy=policy_enum,
            requested_concept=requested_concept,
            requested_unit=requested_unit,
            cutoff=cutoff,
            code=AccessionRefusalCode.INVALID_REQUEST,
            detail="unit must be a non-empty string",
        )
    if policy_enum is None:
        return _refused(
            policy=None,
            requested_concept=requested_concept,
            requested_unit=requested_unit,
            cutoff=cutoff,
            code=AccessionRefusalCode.INVALID_POLICY,
            detail=f"unsupported policy {policy!r}",
        )
    if selection_filter is not None and not callable(selection_filter):
        return _refused(
            policy=policy_enum,
            requested_concept=requested_concept,
            requested_unit=requested_unit,
            cutoff=cutoff,
            code=AccessionRefusalCode.INVALID_REQUEST,
            detail="selection_filter must be callable or None",
        )

    requested_taxonomy, requested_local = _split_concept(requested_concept)

    inspected: list[AccessionEvidence] = []
    rejected: list[AccessionRejection] = []
    eligible: list[FilingFactObservation] = []

    for obs in observations or ():
        if not isinstance(obs, FilingFactObservation):
            rejected.append(AccessionRejection(
                reason_code=AccessionRefusalCode.OBSERVATION_INVALID,
                detail=f"not a FilingFactObservation: {type(obs).__name__}",
            ))
            continue

        band = _availability_band(obs, cutoff)
        if band == "post_cutoff":
            prov = obs.provenance
            rejected.append(AccessionRejection(
                reason_code=AccessionRefusalCode.POST_CUTOFF,
                detail="availability is strictly after cutoff; not inspected",
                accession_number=str(prov.accession_number),
                form=str(prov.form) if prov.form is not None else None,
                filed=prov.filed if type(prov.filed) is date else None,
                availability=obs.availability if isinstance(obs.availability, datetime) else None,
            ))
            continue

        evidence = _evidence(obs)
        inspected.append(evidence)

        problem = _validate_candidate(obs)
        if problem is not None:
            code, detail = problem
            rejected.append(_rejection_from_obs(obs, code, detail))
            continue

        if not _concept_matches(obs, requested_taxonomy, requested_local):
            rejected.append(_rejection_from_obs(
                obs,
                AccessionRefusalCode.CONCEPT_MISMATCH,
                f"concept {obs.provenance.concept!r} does not match {requested_concept!r}",
            ))
            continue
        if str(obs.provenance.unit) != requested_unit:
            rejected.append(_rejection_from_obs(
                obs,
                AccessionRefusalCode.UNIT_MISMATCH,
                f"unit {obs.provenance.unit!r} does not match {requested_unit!r}",
            ))
            continue
        if band == "unknown":
            rejected.append(_rejection_from_obs(
                obs,
                AccessionRefusalCode.AVAILABILITY_UNKNOWN,
                "availability is missing/naive/malformed or not safely comparable; "
                "not treated as post-cutoff",
            ))
            continue
        eligible.append(obs)

    if not eligible:
        return _refused(
            policy=policy_enum,
            requested_concept=requested_concept,
            requested_unit=requested_unit,
            cutoff=cutoff,
            code=AccessionRefusalCode.NO_CANDIDATES,
            detail="no eligible candidate matches the requested concept and unit",
            inspected=inspected,
            rejected=rejected,
        )

    groups: dict[tuple[Any, ...], list[FilingFactObservation]] = {}
    for obs in eligible:
        groups.setdefault(_group_key(obs), []).append(obs)
    if len(groups) > 1:
        detail = f"{len(groups)} distinct candidate identity groups; refusing to merge"
        rejected.append(AccessionRejection(
            reason_code=AccessionRefusalCode.MULTIPLE_CANDIDATE_GROUPS,
            detail=detail,
        ))
        return _refused(
            policy=policy_enum,
            requested_concept=requested_concept,
            requested_unit=requested_unit,
            cutoff=cutoff,
            code=AccessionRefusalCode.MULTIPLE_CANDIDATE_GROUPS,
            detail=detail,
            inspected=inspected,
            rejected=rejected,
        )

    group_key, group = next(iter(groups.items()))
    issuer_cik, _taxonomy, _concept, _unit, period_start, period_end, _dims = group_key

    unique: dict[tuple[Any, ...], FilingFactObservation] = {}
    for obs in group:
        unique.setdefault(_identity(obs), obs)
    candidates = tuple(unique.values())
    history = _history_assessment(candidates)
    selectable: tuple[FilingFactObservation, ...] = candidates
    if selection_filter is not None:
        selectable_list: list[FilingFactObservation] = []
        for candidate in candidates:
            try:
                keep = bool(selection_filter(candidate))
            except Exception as exc:  # fail closed if caller filter misbehaves
                return _refused(
                    policy=policy_enum,
                    requested_concept=requested_concept,
                    requested_unit=requested_unit,
                    cutoff=cutoff,
                    code=AccessionRefusalCode.INVALID_REQUEST,
                    detail=f"selection_filter failed: {type(exc).__name__}",
                    issuer_cik=issuer_cik,
                    period_start=period_start,
                    period_end=period_end,
                    inspected=inspected,
                    rejected=rejected,
                    repeated=history.repeated,
                    changed=history.changed,
                )
            if keep:
                selectable_list.append(candidate)
            else:
                rejected.append(_rejection_from_obs(
                    candidate,
                    AccessionRefusalCode.SELECTION_EXCLUDED,
                    "excluded by selection_filter from candidate selection; "
                    "retained in inspected history",
                ))
        selectable = tuple(selectable_list)
        if not selectable:
            return _refused(
                policy=policy_enum,
                requested_concept=requested_concept,
                requested_unit=requested_unit,
                cutoff=cutoff,
                code=AccessionRefusalCode.NO_SELECTABLE_CANDIDATE,
                detail="selection_filter matched no eligible candidate",
                issuer_cik=issuer_cik,
                period_start=period_start,
                period_end=period_end,
                inspected=inspected,
                rejected=rejected,
                repeated=history.repeated,
                changed=history.changed,
            )

    if policy_enum is AccessionPolicy.LATEST_ELIGIBLE:
        ordered = sorted(selectable, key=_order_key)
        latest_key = _order_key(ordered[-1])
        latest = [c for c in selectable if _order_key(c) == latest_key]
        if len({_safe_float(c.value) for c in latest}) > 1:
            return _refused(
                policy=policy_enum,
                requested_concept=requested_concept,
                requested_unit=requested_unit,
                cutoff=cutoff,
                code=AccessionRefusalCode.AMBIGUOUS_LATEST,
                detail="latest ordering metadata has conflicting values",
                issuer_cik=issuer_cik,
                period_start=period_start,
                period_end=period_end,
                inspected=inspected,
                rejected=rejected,
                repeated=history.repeated,
                changed=history.changed,
            )
        # Accession order only picks one representative among already-proven
        # equivalent values; it never resolves a value conflict.
        selected = sorted(latest, key=lambda c: c.provenance.accession_number)[0]
    else:
        originals = [
            c for c in selectable
            if c.provenance.amendment_role is AmendmentRole.ORIGINAL
        ]
        for c in selectable:
            if c.provenance.amendment_role is not AmendmentRole.ORIGINAL:
                rejected.append(_rejection_from_obs(
                    c,
                    AccessionRefusalCode.AMENDMENT_NOT_ORIGINAL,
                    f"amendment_role={c.provenance.amendment_role.value} is not ORIGINAL",
                ))
        if not originals:
            return _refused(
                policy=policy_enum,
                requested_concept=requested_concept,
                requested_unit=requested_unit,
                cutoff=cutoff,
                code=AccessionRefusalCode.NO_ORIGINAL_CANDIDATE,
                detail="no eligible ORIGINAL candidate",
                issuer_cik=issuer_cik,
                period_start=period_start,
                period_end=period_end,
                inspected=inspected,
                rejected=rejected,
                repeated=history.repeated,
                changed=history.changed,
            )
        ordered = sorted(originals, key=_order_key)
        earliest_key = _order_key(ordered[0])
        earliest = [c for c in originals if _order_key(c) == earliest_key]
        if len({_safe_float(c.value) for c in earliest}) > 1:
            return _refused(
                policy=policy_enum,
                requested_concept=requested_concept,
                requested_unit=requested_unit,
                cutoff=cutoff,
                code=AccessionRefusalCode.AMBIGUOUS_EARLIEST,
                detail="earliest ordering metadata has conflicting values",
                issuer_cik=issuer_cik,
                period_start=period_start,
                period_end=period_end,
                inspected=inspected,
                rejected=rejected,
                repeated=history.repeated,
                changed=history.changed,
            )
        # Accession order only picks one representative among already-proven
        # equivalent values; it never resolves a value conflict.
        selected = sorted(earliest, key=lambda c: c.provenance.accession_number)[0]

    return AccessionSelection(
        status=AccessionSelectionStatus.SELECTED,
        policy=policy_enum,
        policy_version=POLICY_VERSION,
        requested_concept=requested_concept,
        requested_unit=requested_unit,
        cutoff=cutoff,
        issuer_cik=issuer_cik,
        period_start=period_start,
        period_end=period_end,
        selected=selected,
        selected_evidence=_evidence(selected),
        repeated_in_later_filings=history.repeated,
        changed_value_observed=history.changed,
        restatement_status=_restatement_status(history, candidates),
        inspected=_sorted_evidence(inspected),
        rejected=_dedupe_rejections(rejected),
        refusal_code=None,
        refusal_reason=None,
    )


__all__ = [
    "POLICY_VERSION",
    "AccessionEvidence",
    "AccessionPolicy",
    "AccessionRefusalCode",
    "AccessionRejection",
    "AccessionSelection",
    "AccessionSelectionStatus",
    "RestatementStatus",
    "select_accession_per_period",
]
