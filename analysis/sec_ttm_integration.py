"""T257 - isolated SEC TTM selection and composition orchestrator.

This module discovers one FY / current-YTD / prior-comparable-YTD economic
period triple from caller-supplied :class:`FilingFactObservation` records,
applies the approved CURRENT or BACKTEST accession policy, preserves the three
complete :class:`AccessionSelection` records, and invokes the unchanged TTM
composer.

It is a pure helper. It performs no I/O, reads no clock or environment, and is
not wired into production. It does not authenticate SEC origin, create a signer,
bind Submissions, qualify EvidenceContext, or grant SOLVED authority. A Company
Facts payload SHA-256 is not an accession-specific filing-document digest.

Policies:

* ``CURRENT`` - coherent current sequence. CUR and PY must come from the same
  latest eligible 10-Q accession. FY must be the latest eligible annual filed on
  or before CUR. Changed/unresolved eligible history for a selected economic
  period refuses.
* ``BACKTEST`` - as-first-reported. Use EARLIEST_ORIGINAL for each constituent.
  CUR and PY need not share an accession. Later changed values are retained as
  history warnings and do not rewrite the earliest original.

Triple discovery uses economic periods, not ``fy``/``fp``. It applies the
composer's exact calendar-year mapping and annual-duration constraints, but the
unchanged composer remains the final validator. No new TTM formula is added.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any

from analysis.metric_reconciliation import ALLOWED_SEC_CONCEPTS, CanonicalMetric
from analysis.sec_accession_selector import (
    POLICY_VERSION,
    AccessionPolicy,
    AccessionRefusalCode,
    AccessionSelection,
    AccessionSelectionStatus,
    RestatementStatus,
    select_accession_per_period,
)
from analysis.sec_ttm_composition import (
    FiscalProgressionProof,
    TtmCompositionResult,
    TtmCompositionStatus,
    _is_annual_duration,
    _shift_year,
    compose_ttm,
    validate_fiscal_progression,
)
from data.filing_facts import AmendmentRole, FilingFactObservation


class TtmIntegrationMode(str, Enum):
    CURRENT = "CURRENT"
    BACKTEST = "BACKTEST"


class TtmIntegrationStatus(str, Enum):
    COMPOSED = "COMPOSED"
    REFUSED = "REFUSED"


class TtmIntegrationRefusalCode(str, Enum):
    INVALID_MODE = "INVALID_MODE"
    INVALID_METRIC = "INVALID_METRIC"
    INVALID_CONCEPT = "INVALID_CONCEPT"
    INVALID_UNIT = "INVALID_UNIT"
    INVALID_CUTOFF = "INVALID_CUTOFF"
    OBSERVATION_INVALID = "OBSERVATION_INVALID"
    NO_TRIPLE = "NO_TRIPLE"
    AMBIGUOUS_TRIPLE = "AMBIGUOUS_TRIPLE"
    SELECTOR_REFUSED = "SELECTOR_REFUSED"
    MISSING_PRIOR_COMPARABLE_YTD = "MISSING_PRIOR_COMPARABLE_YTD"
    INCOMPATIBLE_VINTAGE = "INCOMPATIBLE_VINTAGE"
    VINTAGE_CHANGED_VALUE = "VINTAGE_CHANGED_VALUE"
    UNRESOLVED_CHRONOLOGY = "UNRESOLVED_CHRONOLOGY"
    INVALID_CUR_FORM = "INVALID_CUR_FORM"
    INVALID_FY_FORM = "INVALID_FY_FORM"
    FISCAL_PROGRESSION_PROOF_REJECTED = "FISCAL_PROGRESSION_PROOF_REJECTED"
    COMPOSER_REFUSED = "COMPOSER_REFUSED"


@dataclass(frozen=True)
class TtmCompositionWithSelection:
    """Immutable result of triple selection followed by composer invocation.

    ``selections`` is ordered FY, CUR, PY. A composed result has exactly three
    selections. A REFUSED result never carries a numeric composition.
    """

    status: TtmIntegrationStatus
    composition: TtmCompositionResult | None
    selections: tuple[AccessionSelection, ...]
    policy: str
    policy_version: str
    mode: TtmIntegrationMode | None
    cutoff: datetime | None
    vintage: str
    changed_history: bool
    repeated_history: bool
    refusal_code: str | None
    refusal_reason: str | None


@dataclass(frozen=True)
class _TriplePeriods:
    cik: str
    taxonomy: str
    concept: str
    unit: str
    dimensions: tuple[tuple[str, str], ...]
    fy_start: date
    fy_end: date
    cur_start: date
    cur_end: date
    py_start: date
    py_end: date


# ---------------------------------------------------------------------------
# small local helpers
# ---------------------------------------------------------------------------
def _is_aware(value: Any) -> bool:
    if not isinstance(value, datetime) or value.tzinfo is None:
        return False
    try:
        return value.utcoffset() is not None
    except (TypeError, ValueError, OverflowError):
        return False


def _availability_band(obs: FilingFactObservation, cutoff: datetime) -> str:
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


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _concept_key(obs: FilingFactObservation) -> tuple[str, str]:
    prov = obs.provenance
    return (str(prov.taxonomy or ""), _local_name(prov.concept))


def _dimensions(obs: FilingFactObservation) -> tuple[tuple[str, str], ...]:
    return tuple(getattr(obs.provenance, "dimensions", ()) or ())


def _matches_request(
    obs: FilingFactObservation, taxonomy: str | None, local: str, unit: str
) -> bool:
    prov = obs.provenance
    if str(prov.unit) != unit:
        return False
    if _local_name(prov.concept) != local:
        return False
    if taxonomy is not None and str(prov.taxonomy or "") != taxonomy:
        return False
    return True


def _same_identity(a: FilingFactObservation, b: FilingFactObservation) -> bool:
    return (
        str(a.provenance.cik) == str(b.provenance.cik)
        and _concept_key(a) == _concept_key(b)
        and str(a.provenance.unit) == str(b.provenance.unit)
        and _dimensions(a) == _dimensions(b)
    )


def _valid_eligible(obs: FilingFactObservation) -> bool:
    prov = obs.provenance
    if type(prov.period_start) is not date or type(prov.period_end) is not date:
        return False
    if prov.period_start >= prov.period_end:
        return False
    value = _safe_float(obs.value)
    if value is None or not math.isfinite(value):
        return False
    if _dimensions(obs):
        return False
    if obs.issues():
        return False
    return True


def _is_current_candidate(obs: FilingFactObservation) -> bool:
    form = str(getattr(obs.provenance, "form", "") or "").upper()
    return form.startswith("10-Q") and not _is_annual_duration(obs)


def _coerce_mode(mode: Any) -> TtmIntegrationMode | None:
    if isinstance(mode, TtmIntegrationMode):
        return mode
    if isinstance(mode, str):
        try:
            return TtmIntegrationMode(mode)
        except ValueError:
            return None
    return None


def _policy_for(mode: TtmIntegrationMode) -> AccessionPolicy:
    if mode is TtmIntegrationMode.CURRENT:
        return AccessionPolicy.LATEST_ELIGIBLE
    return AccessionPolicy.EARLIEST_ORIGINAL


def _vintage_for(mode: TtmIntegrationMode) -> str:
    if mode is TtmIntegrationMode.CURRENT:
        return "COHERENT_SEQUENCE"
    return "EARLIEST_ORIGINAL"


def _derived_history(selections: Sequence[AccessionSelection]) -> tuple[bool, bool]:
    return (
        any(s.changed_value_observed for s in selections),
        any(s.repeated_in_later_filings for s in selections),
    )


_INELIGIBLE_REJECTIONS = frozenset({
    AccessionRefusalCode.POST_CUTOFF,
    AccessionRefusalCode.AVAILABILITY_UNKNOWN,
    AccessionRefusalCode.OBSERVATION_INVALID,
    AccessionRefusalCode.NON_FINITE_VALUE,
    AccessionRefusalCode.INSTANT_OBSERVATION,
    AccessionRefusalCode.MALFORMED_DURATION,
    AccessionRefusalCode.MALFORMED_DIMENSIONS,
    AccessionRefusalCode.AMENDMENT_UNKNOWN,
    AccessionRefusalCode.CONCEPT_MISMATCH,
    AccessionRefusalCode.UNIT_MISMATCH,
})


def _distinct_accessions(selection: AccessionSelection) -> set[str]:
    # Rejected availability/validation candidates are not eligible history.
    excluded = {
        r.accession_number
        for r in selection.rejected
        if r.reason_code in _INELIGIBLE_REJECTIONS and r.accession_number
    }
    return {
        e.accession_number
        for e in selection.inspected
        if getattr(e, "accession_number", "") and e.accession_number not in excluded
    }


def _refused(
    *,
    mode: TtmIntegrationMode | None,
    cutoff: datetime | None,
    policy: str,
    vintage: str,
    code: TtmIntegrationRefusalCode | str,
    reason: str,
    selections: Sequence[AccessionSelection] = (),
) -> TtmCompositionWithSelection:
    changed, repeated = _derived_history(selections)
    code_text = code.value if isinstance(code, TtmIntegrationRefusalCode) else str(code)
    return TtmCompositionWithSelection(
        status=TtmIntegrationStatus.REFUSED,
        composition=None,
        selections=tuple(selections),
        policy=policy,
        policy_version=POLICY_VERSION,
        mode=mode,
        cutoff=cutoff,
        vintage=vintage,
        changed_history=changed,
        repeated_history=repeated,
        refusal_code=code_text,
        refusal_reason=reason,
    )


# ---------------------------------------------------------------------------
# discovery
# ---------------------------------------------------------------------------
def _build_fiscal_progression_proof(
    observations: Sequence[FilingFactObservation],
    prior_fy: FilingFactObservation,
    current_ytd: FilingFactObservation,
    prior_ytd: FilingFactObservation,
    cutoff: datetime,
) -> tuple[FiscalProgressionProof | None, str | None]:
    """Build a proof only from a separate original prior-YTD observation.

    "Separate" means a different accession *inside the supplied Company Facts
    payload*, not an independently acquired filing: this function never fetches
    anything and cannot attest that the named accession was retrieved by us (O-7).
    The current filing's comparative is never accepted as proof of the prior
    period's own FY/FP identity.

    Returns ``(proof, failure_detail)``: exactly one is non-``None``. The failure
    detail is a static, value-free diagnostic (safe to surface) explaining why no
    proof could be built, so callers can report the specific reason instead of a
    generic vintage failure.

    Input-authenticity boundary: the proof establishes internal fiscal-progression
    consistency among the supplied observations only; it does not authenticate SEC
    origin (see :class:`analysis.sec_ttm_composition.FiscalProgressionProof`).
    """
    if prior_ytd.provenance.period_end == _shift_year(
        current_ytd.provenance.period_end, -1
    ):
        return None, None
    candidates: list[FilingFactObservation] = []
    for obs in observations:
        if not isinstance(obs, FilingFactObservation):
            continue
        prov = obs.provenance
        if prov.accession_number == current_ytd.provenance.accession_number:
            continue
        if not _same_identity(prior_ytd, obs):
            continue
        if (
            prov.period_start != prior_ytd.provenance.period_start
            or prov.period_end != prior_ytd.provenance.period_end
        ):
            continue
        if float(obs.value) != float(prior_ytd.value):
            continue
        if not str(prov.form or "").upper().startswith("10-Q"):
            continue
        if obs.amendment_role is not AmendmentRole.ORIGINAL:
            continue
        if not _valid_eligible(obs):
            continue
        if _availability_band(obs, cutoff) != "eligible":
            continue
        candidates.append(obs)
    if not candidates:
        return None, "no independent original own-filing prior-YTD observation"
    if len({o.provenance.accession_number for o in candidates}) != 1:
        return None, "prior own-filing candidates span multiple accessions"
    own = candidates[0]
    current_fy = current_ytd.provenance.fiscal_year
    prior_fy_year = own.provenance.fiscal_year
    current_fp = current_ytd.provenance.fiscal_period
    prior_fp = own.provenance.fiscal_period
    if current_fy is None or prior_fy_year is None or not current_fp or not prior_fp:
        return None, "own-filing or current fiscal-year/period metadata is missing"
    proof = FiscalProgressionProof(
        prior_fy_start=prior_fy.provenance.period_start,
        prior_fy_end=prior_fy.provenance.period_end,
        current_ytd_start=current_ytd.provenance.period_start,
        current_ytd_end=current_ytd.provenance.period_end,
        prior_ytd_start=prior_ytd.provenance.period_start,
        prior_ytd_end=prior_ytd.provenance.period_end,
        prior_fiscal_year=prior_fy_year,
        current_fiscal_year=current_fy,
        fiscal_period=current_fp,
        prior_original_observation=own,
        evidence=(
            f"prior own-filing accession {own.provenance.accession_number}",
            f"prior own-filing FY/FP {prior_fy_year}/{prior_fp}",
            f"current own-filing FY/FP {current_fy}/{current_fp}",
        ),
    )
    ok, detail, evidence = validate_fiscal_progression(
        prior_fy, current_ytd, prior_ytd, proof, cutoff=cutoff
    )
    if not ok:
        return None, detail or "fiscal progression proof rejected"
    if evidence != proof.evidence:
        proof = FiscalProgressionProof(
            prior_fy_start=proof.prior_fy_start,
            prior_fy_end=proof.prior_fy_end,
            current_ytd_start=proof.current_ytd_start,
            current_ytd_end=proof.current_ytd_end,
            prior_ytd_start=proof.prior_ytd_start,
            prior_ytd_end=proof.prior_ytd_end,
            prior_fiscal_year=proof.prior_fiscal_year,
            current_fiscal_year=proof.current_fiscal_year,
            fiscal_period=proof.fiscal_period,
            prior_original_observation=proof.prior_original_observation,
            evidence=evidence,
        )
    return proof, None


def _discover_triple(
    observations: Sequence[FilingFactObservation],
    *,
    taxonomy: str | None,
    local_concept: str,
    unit: str,
    cutoff: datetime,
) -> tuple[_TriplePeriods | None, TtmIntegrationRefusalCode | None, str | None]:
    eligible: list[FilingFactObservation] = []
    for obs in observations:
        if _availability_band(obs, cutoff) != "eligible":
            continue
        if not _valid_eligible(obs):
            continue
        if not _matches_request(obs, taxonomy, local_concept, unit):
            continue
        eligible.append(obs)

    annual = [o for o in eligible if _is_annual_duration(o)]
    current = [o for o in eligible if _is_current_candidate(o)]
    partial = [o for o in eligible if not _is_annual_duration(o)]

    triples: set[_TriplePeriods] = set()
    proof_failures: set[str] = set()
    for fy in annual:
        fy_start = fy.provenance.period_start
        fy_end = fy.provenance.period_end
        for cur in current:
            if cur.provenance.period_start != fy_end + timedelta(days=1):
                continue
            expected_py_end = _shift_year(cur.provenance.period_end, -1)
            for py in partial:
                if py.provenance.period_start != fy_start:
                    continue
                if py.provenance.period_end >= fy_end:
                    continue
                if (cur.provenance.period_end - cur.provenance.period_start) != (
                    py.provenance.period_end - py.provenance.period_start
                ):
                    continue
                if not (_same_identity(fy, cur) and _same_identity(fy, py)):
                    continue
                endpoint_exact = py.provenance.period_end == expected_py_end
                if not endpoint_exact:
                    proof, proof_detail = _build_fiscal_progression_proof(
                        observations, fy, cur, py, cutoff
                    )
                    if proof is None:
                        if proof_detail:
                            proof_failures.add(proof_detail)
                        continue
                triples.add(_TriplePeriods(
                    cik=str(fy.provenance.cik),
                    taxonomy=_concept_key(fy)[0],
                    concept=_concept_key(fy)[1],
                    unit=str(fy.provenance.unit),
                    dimensions=_dimensions(fy),
                    fy_start=fy_start,
                    fy_end=fy_end,
                    cur_start=cur.provenance.period_start,
                    cur_end=cur.provenance.period_end,
                    py_start=py.provenance.period_start,
                    py_end=py.provenance.period_end,
                ))

    if not triples:
        if proof_failures:
            # Endpoint-different candidates were rejected solely by the
            # fiscal-progression proof: surface the specific reason.
            return (
                None,
                TtmIntegrationRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED,
                min(proof_failures),
            )
        return None, TtmIntegrationRefusalCode.NO_TRIPLE, (
            "no FY/current-YTD/prior-comparable-YTD triple satisfies exact "
            "period alignment, annual duration and YTD duration equality"
        )

    keys = list(triples)
    max_fy_end = max(t.fy_end for t in keys)
    fy_group = [t for t in keys if t.fy_end == max_fy_end]
    fy_periods = {(t.fy_start, t.fy_end) for t in fy_group}
    if len(fy_periods) > 1:
        return None, TtmIntegrationRefusalCode.AMBIGUOUS_TRIPLE, (
            "multiple distinct latest FY periods share the same period_end"
        )
    fy_start, fy_end = next(iter(fy_periods))
    fy_group = [t for t in fy_group if (t.fy_start, t.fy_end) == (fy_start, fy_end)]

    max_cur_end = max(t.cur_end for t in fy_group)
    cur_group = [t for t in fy_group if t.cur_end == max_cur_end]
    cur_periods = {(t.cur_start, t.cur_end) for t in cur_group}
    if len(cur_periods) > 1:
        return None, TtmIntegrationRefusalCode.AMBIGUOUS_TRIPLE, (
            "multiple distinct latest CUR periods share the same period_end"
        )
    cur_start, cur_end = next(iter(cur_periods))
    cur_group = [
        t for t in cur_group if (t.cur_start, t.cur_end) == (cur_start, cur_end)
    ]
    if len(cur_group) != 1:
        return None, TtmIntegrationRefusalCode.AMBIGUOUS_TRIPLE, (
            "multiple distinct candidate triples remain after latest FY/CUR targeting"
        )
    return cur_group[0], None, None


def _history_for(
    observations: Sequence[FilingFactObservation],
    triple: _TriplePeriods,
    *,
    role: str,
) -> list[FilingFactObservation]:
    out: list[FilingFactObservation] = []
    for obs in observations:
        prov = obs.provenance
        if str(prov.cik) != triple.cik:
            continue
        if _concept_key(obs) != (triple.taxonomy, triple.concept):
            continue
        if str(prov.unit) != triple.unit:
            continue
        if _dimensions(obs) != triple.dimensions:
            continue
        if role == "FY":
            if prov.period_start != triple.fy_start or prov.period_end != triple.fy_end:
                continue
            if not _is_annual_duration(obs):
                continue
        elif role == "CUR":
            if prov.period_start != triple.cur_start or prov.period_end != triple.cur_end:
                continue
            if _is_annual_duration(obs):
                continue
        else:
            if prov.period_start != triple.py_start or prov.period_end != triple.py_end:
                continue
            if _is_annual_duration(obs):
                continue
        out.append(obs)
    return out


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------
def select_triple_and_compose(
    observations: Sequence[FilingFactObservation],
    *,
    metric: CanonicalMetric,
    concept: str,
    unit: str,
    cutoff: datetime,
    mode: TtmIntegrationMode | str,
) -> TtmCompositionWithSelection:
    """Select an FY/CUR/PY triple under CURRENT or BACKTEST and compose TTM.

    ``selections`` is ordered FY, CUR, PY. The same aware cutoff is used for all
    selectors and for the composer. A REFUSED result has ``composition=None``.
    """
    mode_enum = _coerce_mode(mode)
    requested_concept = str(concept) if concept is not None else ""
    requested_unit = str(unit) if unit is not None else ""
    if mode_enum is None:
        return _refused(
            mode=None,
            cutoff=cutoff if _is_aware(cutoff) else None,
            policy="",
            vintage="",
            code=TtmIntegrationRefusalCode.INVALID_MODE,
            reason=f"unsupported mode {mode!r}",
        )
    policy = _policy_for(mode_enum)
    vintage = _vintage_for(mode_enum)
    if not isinstance(metric, CanonicalMetric):
        return _refused(
            mode=mode_enum,
            cutoff=cutoff if _is_aware(cutoff) else None,
            policy=policy.value,
            vintage=vintage,
            code=TtmIntegrationRefusalCode.INVALID_METRIC,
            reason=f"metric is not a CanonicalMetric: {metric!r}",
        )
    if not requested_concept.strip():
        return _refused(
            mode=mode_enum,
            cutoff=cutoff if _is_aware(cutoff) else None,
            policy=policy.value,
            vintage=vintage,
            code=TtmIntegrationRefusalCode.INVALID_CONCEPT,
            reason="concept must be a non-empty string",
        )
    if not requested_unit.strip():
        return _refused(
            mode=mode_enum,
            cutoff=cutoff if _is_aware(cutoff) else None,
            policy=policy.value,
            vintage=vintage,
            code=TtmIntegrationRefusalCode.INVALID_UNIT,
            reason="unit must be a non-empty string",
        )
    if not _is_aware(cutoff):
        return _refused(
            mode=mode_enum,
            cutoff=None,
            policy=policy.value,
            vintage=vintage,
            code=TtmIntegrationRefusalCode.INVALID_CUTOFF,
            reason="cutoff must be a timezone-aware datetime",
        )
    taxonomy, local_concept = _split_concept(requested_concept)
    allowed = ALLOWED_SEC_CONCEPTS.get(metric) or frozenset()
    if local_concept not in allowed:
        return _refused(
            mode=mode_enum,
            cutoff=cutoff,
            policy=policy.value,
            vintage=vintage,
            code=TtmIntegrationRefusalCode.INVALID_CONCEPT,
            reason=f"concept {requested_concept!r} is not admissible for metric {metric.value!r}",
        )

    supplied = tuple(observations or ())
    for obs in supplied:
        if not isinstance(obs, FilingFactObservation):
            return _refused(
                mode=mode_enum,
                cutoff=cutoff,
                policy=policy.value,
                vintage=vintage,
                code=TtmIntegrationRefusalCode.OBSERVATION_INVALID,
                reason=f"not a FilingFactObservation: {type(obs).__name__}",
            )

    triple, discovery_code, discovery_reason = _discover_triple(
        supplied,
        taxonomy=taxonomy,
        local_concept=local_concept,
        unit=requested_unit,
        cutoff=cutoff,
    )
    if triple is None:
        return _refused(
            mode=mode_enum,
            cutoff=cutoff,
            policy=policy.value,
            vintage=vintage,
            code=discovery_code or TtmIntegrationRefusalCode.NO_TRIPLE,
            reason=discovery_reason or "no candidate triple",
        )

    fy_history = _history_for(supplied, triple, role="FY")
    cur_history = _history_for(supplied, triple, role="CUR")
    py_history = _history_for(supplied, triple, role="PY")

    if mode_enum is TtmIntegrationMode.CURRENT:
        # CURRENT anchors on the unfiltered latest CUR. FY/PY constraints apply
        # only to candidate selection; their full histories remain in the
        # selector's inspected/rejected/chronology assessment.
        cur_sel = select_accession_per_period(
            cur_history, concept=requested_concept, unit=requested_unit,
            cutoff=cutoff, policy=AccessionPolicy.LATEST_ELIGIBLE,
        )
        if cur_sel.status is not AccessionSelectionStatus.SELECTED:
            return _refused(
                mode=mode_enum,
                cutoff=cutoff,
                policy=policy.value,
                vintage=vintage,
                code=(
                    cur_sel.refusal_code.value
                    if cur_sel.refusal_code
                    else TtmIntegrationRefusalCode.SELECTOR_REFUSED
                ),
                reason=f"CUR selector refused: {cur_sel.refusal_reason or 'unknown reason'}",
                selections=(cur_sel,),
            )
        cur_anchor = cur_sel.selected
        assert cur_anchor is not None
        fy_sel = select_accession_per_period(
            fy_history,
            concept=requested_concept,
            unit=requested_unit,
            cutoff=cutoff,
            policy=AccessionPolicy.LATEST_ELIGIBLE,
            selection_filter=(
                lambda candidate: candidate.provenance.filed
                <= cur_anchor.provenance.filed
            ),
        )
        py_sel = select_accession_per_period(
            py_history,
            concept=requested_concept,
            unit=requested_unit,
            cutoff=cutoff,
            policy=AccessionPolicy.LATEST_ELIGIBLE,
            selection_filter=(
                lambda candidate: candidate.provenance.accession_number
                == cur_anchor.provenance.accession_number
            ),
        )
        selections = (fy_sel, cur_sel, py_sel)
        for role, sel in (("FY", fy_sel), ("PY", py_sel)):
            if sel.status is not AccessionSelectionStatus.SELECTED:
                if sel.refusal_code is AccessionRefusalCode.NO_SELECTABLE_CANDIDATE:
                    mapped = (
                        TtmIntegrationRefusalCode.INCOMPATIBLE_VINTAGE
                        if role == "FY"
                        else TtmIntegrationRefusalCode.MISSING_PRIOR_COMPARABLE_YTD
                    )
                else:
                    mapped = sel.refusal_code.value if sel.refusal_code else (
                        TtmIntegrationRefusalCode.SELECTOR_REFUSED
                    )
                return _refused(
                    mode=mode_enum,
                    cutoff=cutoff,
                    policy=policy.value,
                    vintage=vintage,
                    code=mapped,
                    reason=f"{role} constrained selector refused: "
                           f"{sel.refusal_reason or 'unknown reason'}",
                    selections=selections,
                )
    else:
        # BACKTEST is unchanged: EARLIEST_ORIGINAL for each constituent, with
        # no CUR/PY same-accession constraint.
        fy_sel = select_accession_per_period(
            fy_history, concept=requested_concept, unit=requested_unit,
            cutoff=cutoff, policy=policy,
        )
        cur_sel = select_accession_per_period(
            cur_history, concept=requested_concept, unit=requested_unit,
            cutoff=cutoff, policy=policy,
        )
        py_sel = select_accession_per_period(
            py_history, concept=requested_concept, unit=requested_unit,
            cutoff=cutoff, policy=policy,
        )
        selections = (fy_sel, cur_sel, py_sel)
        for role, sel in (("FY", fy_sel), ("CUR", cur_sel), ("PY", py_sel)):
            if sel.status is not AccessionSelectionStatus.SELECTED:
                return _refused(
                    mode=mode_enum,
                    cutoff=cutoff,
                    policy=policy.value,
                    vintage=vintage,
                    code=(
                        sel.refusal_code.value
                        if sel.refusal_code
                        else TtmIntegrationRefusalCode.SELECTOR_REFUSED
                    ),
                    reason=f"{role} selector refused: {sel.refusal_reason or 'unknown reason'}",
                    selections=selections,
                )

    fy_obs = fy_sel.selected
    cur_obs = cur_sel.selected
    py_obs = py_sel.selected
    assert fy_obs is not None and cur_obs is not None and py_obs is not None
    fiscal_proof: FiscalProgressionProof | None = None

    if mode_enum is TtmIntegrationMode.CURRENT:
        if not _is_annual_duration(fy_obs):
            return _refused(
                mode=mode_enum, cutoff=cutoff, policy=policy.value, vintage=vintage,
                code=TtmIntegrationRefusalCode.INVALID_FY_FORM,
                reason="selected FY observation is not an annual 10-K/20-F duration",
                selections=selections,
            )
        cur_form = str(cur_obs.provenance.form or "").upper()
        if not cur_form.startswith("10-Q"):
            return _refused(
                mode=mode_enum, cutoff=cutoff, policy=policy.value, vintage=vintage,
                code=TtmIntegrationRefusalCode.INVALID_CUR_FORM,
                reason=f"selected CUR form {cur_form!r} is not a 10-Q",
                selections=selections,
            )
        if cur_obs.provenance.accession_number != py_obs.provenance.accession_number:
            return _refused(
                mode=mode_enum, cutoff=cutoff, policy=policy.value, vintage=vintage,
                code=TtmIntegrationRefusalCode.MISSING_PRIOR_COMPARABLE_YTD,
                reason="selected CUR accession does not report the selected PY period",
                selections=selections,
            )
        if fy_obs.provenance.filed > cur_obs.provenance.filed:
            return _refused(
                mode=mode_enum, cutoff=cutoff, policy=policy.value, vintage=vintage,
                code=TtmIntegrationRefusalCode.INCOMPATIBLE_VINTAGE,
                reason="selected FY annual was filed after selected CUR",
                selections=selections,
            )
        if fy_obs.provenance.period_end + timedelta(days=1) != cur_obs.provenance.period_start:
            return _refused(
                mode=mode_enum, cutoff=cutoff, policy=policy.value, vintage=vintage,
                code=TtmIntegrationRefusalCode.INCOMPATIBLE_VINTAGE,
                reason="selected FY does not end immediately before selected CUR",
                selections=selections,
            )
        if py_obs.provenance.period_start != fy_obs.provenance.period_start:
            return _refused(
                mode=mode_enum, cutoff=cutoff, policy=policy.value, vintage=vintage,
                code=TtmIntegrationRefusalCode.INCOMPATIBLE_VINTAGE,
                reason="selected PY does not start with the selected FY",
                selections=selections,
            )
        expected_py_end = _shift_year(cur_obs.provenance.period_end, -1)
        if py_obs.provenance.period_end != expected_py_end:
            fiscal_proof, proof_detail = _build_fiscal_progression_proof(
                supplied, fy_obs, cur_obs, py_obs, cutoff
            )
            if fiscal_proof is None:
                return _refused(
                    mode=mode_enum, cutoff=cutoff, policy=policy.value, vintage=vintage,
                    code=TtmIntegrationRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED,
                    reason=proof_detail
                    or "selected PY endpoint differs from the calendar-shifted "
                       "endpoint and no validated own-filing fiscal progression proof exists",
                    selections=selections,
                )
        if (cur_obs.provenance.period_end - cur_obs.provenance.period_start) != (
            py_obs.provenance.period_end - py_obs.provenance.period_start
        ):
            return _refused(
                mode=mode_enum, cutoff=cutoff, policy=policy.value, vintage=vintage,
                code=TtmIntegrationRefusalCode.INCOMPATIBLE_VINTAGE,
                reason="selected CUR/PY YTD durations differ",
                selections=selections,
            )
        for role, sel in (("FY", fy_sel), ("CUR", cur_sel), ("PY", py_sel)):
            if (
                sel.changed_value_observed
                or sel.restatement_status is RestatementStatus.CHANGED_OBSERVED
            ):
                return _refused(
                    mode=mode_enum, cutoff=cutoff, policy=policy.value, vintage=vintage,
                    code=TtmIntegrationRefusalCode.VINTAGE_CHANGED_VALUE,
                    reason=f"{role} eligible history reports a changed value",
                    selections=selections,
                )
            if (
                sel.restatement_status is RestatementStatus.UNKNOWN
                and len(_distinct_accessions(sel)) >= 2
            ):
                return _refused(
                    mode=mode_enum, cutoff=cutoff, policy=policy.value, vintage=vintage,
                    code=TtmIntegrationRefusalCode.UNRESOLVED_CHRONOLOGY,
                    reason=f"{role} eligible history has unresolved chronology",
                    selections=selections,
                )

    composition = compose_ttm(
        [fy_obs, cur_obs, py_obs],
        metric=metric,
        cutoff=cutoff,
        fiscal_progression_proof=fiscal_proof,
    )
    if composition.status is not TtmCompositionStatus.COMPOSED:
        refusal = composition.refusal
        code = (
            refusal.code.value
            if refusal is not None
            else TtmIntegrationRefusalCode.COMPOSER_REFUSED
        )
        reason = refusal.detail if refusal is not None else "composer refused"
        return _refused(
            mode=mode_enum,
            cutoff=cutoff,
            policy=policy.value,
            vintage=vintage,
            code=code,
            reason=reason,
            selections=selections,
        )

    changed, repeated = _derived_history(selections)
    return TtmCompositionWithSelection(
        status=TtmIntegrationStatus.COMPOSED,
        composition=composition,
        selections=selections,
        policy=policy.value,
        policy_version=POLICY_VERSION,
        mode=mode_enum,
        cutoff=cutoff,
        vintage=vintage,
        changed_history=changed,
        repeated_history=repeated,
        refusal_code=None,
        refusal_reason=None,
    )


__all__ = [
    "TtmCompositionWithSelection",
    "TtmIntegrationMode",
    "TtmIntegrationRefusalCode",
    "TtmIntegrationStatus",
    "select_triple_and_compose",
]
