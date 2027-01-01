"""T246 — tests for the isolated SEC TTM composer (YTD + prior FY − prior YTD).

Synthetic fixtures only. These are NOT real SEC filings and carry no SEC-origin
claim; ``source_sha256`` is a fixed 64-hex placeholder.
"""

from __future__ import annotations

import dataclasses
from dataclasses import FrozenInstanceError
from datetime import UTC, date, datetime, timedelta
from itertools import permutations

import pytest

from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_ttm_composition import (
    METHOD_YTD_PLUS_PRIOR_FY_MINUS_PRIOR_YTD,
    FiscalProgressionProof,
    TtmCompositionStatus,
    TtmRefusalCode,
    compose_ttm,
)
from data.filing_facts import FilingFactObservation, SecProvenance

CUTOFF = datetime(2026, 1, 1, tzinfo=UTC)
SHA = "a" * 64


def _obs(
    *,
    start,
    end,
    value,
    form="10-Q",
    filed=None,
    acc="0000320193-24-000001",
    cik="320193",
    unit="USD",
    concept="Revenues",
    dims=(),
    sha=SHA,
    availability=None,
    fiscal_year=None,
    fiscal_period=None,
):
    if filed is None:
        # A plausible filing date strictly after the period end.
        if end.month == 12:
            filed = date(end.year + 1, 1, 15)
        else:
            filed = date(end.year, end.month + 1, 15)
    prov = SecProvenance(
        cik=cik,
        accession_number=acc,
        form=form,
        filed=filed,
        period_end=end,
        concept=concept,
        unit=unit,
        source_evidence_id="synthetic-evidence",
        source_sha256=sha,
        taxonomy="us-gaap",
        fiscal_year=fiscal_year,
        fiscal_period=fiscal_period,
        period_start=start,
        dimensions=tuple(dims),
    )
    avail = availability or (
        datetime(filed.year, filed.month, filed.day, tzinfo=UTC) + timedelta(days=3)
    )
    return FilingFactObservation(provenance=prov, value=float(value), availability=avail)


def _calendar_triple():
    # Non-leap years keep the current and prior YTD durations exactly equal
    # (T247). A leap-year current YTD would be one day longer than its prior
    # comparable YTD and must be refused, not composed.
    #
    # T348: the prior-year YTD comparative is reported *in the current 10-Q*
    # (same accession, same filing date), which is how SEC companyfacts carries
    # a comparative column. Production CURRENT mode ("coherent sequence")
    # requires exactly that: the PY YTD must belong to the CUR filing. The old
    # fixture put PY in its own prior-year 10-Q, a shape the production builder
    # (``select_triple_and_compose``) can never emit, so the composition could
    # not be recomposed from source.
    fy = _obs(start=date(2022, 1, 1), end=date(2022, 12, 31), value=1000, form="10-K",
              filed=date(2023, 2, 15), acc="0000320193-23-000010")
    cy = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=800,
              filed=date(2023, 10, 20), acc="0000320193-23-000020")
    py = _obs(start=date(2022, 1, 1), end=date(2022, 9, 30), value=700,
              filed=date(2023, 10, 20), acc="0000320193-23-000020")
    return fy, cy, py


def _compose(obs, metric=CanonicalMetric.REVENUE, cutoff=CUTOFF):
    return compose_ttm(obs, metric=metric, cutoff=cutoff)


def _assert_refused(result, *codes):
    assert result.status is TtmCompositionStatus.REFUSED
    assert result.composition is None
    assert result.refusal is not None
    assert result.refusal.code in codes, f"got {result.refusal.code}"


# ---------------------------------------------------------------------------
# positive controls
# ---------------------------------------------------------------------------
def test_valid_calendar_year_composes():
    r = _compose(_calendar_triple())
    assert r.status is TtmCompositionStatus.COMPOSED
    c = r.composition
    assert c.value == pytest.approx(1100.0)  # 800 + 1000 - 700
    assert c.ttm_start == date(2022, 10, 1)
    assert c.ttm_end == date(2023, 9, 30)
    assert c.unit == "USD"
    assert c.currency == "USD"
    assert c.method == METHOD_YTD_PLUS_PRIOR_FY_MINUS_PRIOR_YTD
    assert c.recompute() == pytest.approx(c.value)
    assert {x.role for x in c.constituents} == {"current_ytd", "prior_fy", "prior_ytd"}


def test_valid_non_calendar_fiscal_year_composes():
    fy = _obs(start=date(2021, 7, 1), end=date(2022, 6, 30), value=1200, form="10-K",
              filed=date(2022, 8, 15), acc="0000320193-22-000100")
    cy = _obs(start=date(2022, 7, 1), end=date(2023, 3, 31), value=900,
              filed=date(2023, 5, 10), acc="0000320193-23-000200")
    py = _obs(start=date(2021, 7, 1), end=date(2022, 3, 31), value=850,
              filed=date(2022, 5, 10), acc="0000320193-22-000300")
    r = _compose([fy, cy, py])
    assert r.status is TtmCompositionStatus.COMPOSED
    assert r.composition.value == pytest.approx(1250.0)  # 900 + 1200 - 850
    assert (r.composition.ttm_start, r.composition.ttm_end) == (date(2022, 4, 1), date(2023, 3, 31))


def test_valid_52_53_week_exact_alignment_composes():
    # FY ends 2022-12-30; current YTD ends 2023-09-28; prior comparable ends 2022-09-28.
    fy = _obs(start=date(2021, 12, 31), end=date(2022, 12, 30), value=1000, form="10-K",
              filed=date(2023, 2, 10), acc="0000320193-23-000011")
    cy = _obs(start=date(2022, 12, 31), end=date(2023, 9, 28), value=810,
              filed=date(2023, 10, 20), acc="0000320193-23-000021")
    py = _obs(start=date(2021, 12, 31), end=date(2022, 9, 28), value=705,
              filed=date(2022, 10, 20), acc="0000320193-22-000031")
    r = _compose([fy, cy, py])
    assert r.status is TtmCompositionStatus.COMPOSED
    assert r.composition.value == pytest.approx(1105.0)


def test_52_53_week_misalignment_refused():
    fy = _obs(start=date(2021, 12, 31), end=date(2022, 12, 30), value=1000, form="10-K",
              filed=date(2023, 2, 10), acc="0000320193-23-000011")
    cy = _obs(start=date(2022, 12, 31), end=date(2023, 9, 28), value=810,
              filed=date(2023, 10, 20), acc="0000320193-23-000021")
    py = _obs(start=date(2021, 12, 31), end=date(2022, 9, 30), value=705,  # 2 days off
              filed=date(2022, 10, 20), acc="0000320193-22-000031")
    _assert_refused(_compose([fy, cy, py]), TtmRefusalCode.FISCAL_ALIGNMENT_FAILED)


# ---------------------------------------------------------------------------
# missing components
# ---------------------------------------------------------------------------
def test_missing_prior_ytd_refused():
    fy, cy, _ = _calendar_triple()
    _assert_refused(_compose([fy, cy]), TtmRefusalCode.FISCAL_ALIGNMENT_FAILED,
                    TtmRefusalCode.MISSING_PRIOR_YTD)


def test_missing_prior_fy_refused():
    _, cy, py = _calendar_triple()
    _assert_refused(_compose([cy, py]), TtmRefusalCode.MISSING_PRIOR_FY)


def test_missing_current_ytd_refused():
    fy, _, py = _calendar_triple()
    _assert_refused(_compose([fy, py]), TtmRefusalCode.MISSING_CURRENT_YTD,
                    TtmRefusalCode.FISCAL_ALIGNMENT_FAILED)


def test_four_standalone_quarters_only_refused():
    quarters = [
        _obs(start=date(2023, 10, 1), end=date(2023, 12, 31), value=250, acc="0000320193-24-000041"),
        _obs(start=date(2024, 1, 1), end=date(2024, 3, 31), value=200, acc="0000320193-24-000042"),
        _obs(start=date(2024, 4, 1), end=date(2024, 6, 30), value=210, acc="0000320193-24-000043"),
        _obs(start=date(2024, 7, 1), end=date(2024, 9, 30), value=220, acc="0000320193-24-000044"),
    ]
    _assert_refused(_compose(quarters), TtmRefusalCode.MISSING_PRIOR_FY)


def test_q4_only_inputs_refused():
    annual = _obs(start=date(2023, 1, 1), end=date(2023, 12, 31), value=1000, form="10-K",
                  filed=date(2024, 2, 15), acc="0000320193-24-000010")
    nine = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=700,
                filed=date(2023, 10, 20), acc="0000320193-23-000030")
    _assert_refused(_compose([annual, nine]), TtmRefusalCode.MISSING_CURRENT_YTD,
                    TtmRefusalCode.FISCAL_ALIGNMENT_FAILED)


# ---------------------------------------------------------------------------
# duplicates / conflicts
# ---------------------------------------------------------------------------
def test_exact_duplicate_collapses_and_composes():
    fy, cy, py = _calendar_triple()
    r = _compose([fy, cy, py, cy])  # exact duplicate of current YTD
    assert r.status is TtmCompositionStatus.COMPOSED
    assert r.composition.value == pytest.approx(1100.0)


def test_distinct_same_value_same_period_refused():
    fy, cy, py = _calendar_triple()
    cy2 = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=800,
               filed=date(2023, 10, 20), acc="0000320193-23-000099")  # different accession, same value
    _assert_refused(_compose([fy, cy, cy2, py]), TtmRefusalCode.AMBIGUOUS_DUPLICATE)


def test_distinct_conflicting_value_refused():
    fy, cy, py = _calendar_triple()
    cy2 = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=999,
               filed=date(2023, 10, 20), acc="0000320193-23-000099")
    _assert_refused(_compose([fy, cy, cy2, py]), TtmRefusalCode.CONFLICTING_VALUES)


# ---------------------------------------------------------------------------
# filing role
# ---------------------------------------------------------------------------
def test_amendment_constituent_refused():
    fy, cy, _py = _calendar_triple()
    amended = _obs(start=date(2022, 1, 1), end=date(2022, 9, 30), value=700, form="10-Q/A",
                   filed=date(2022, 10, 20), acc="0000320193-22-000031")
    _assert_refused(_compose([fy, cy, amended]), TtmRefusalCode.AMENDMENT_NOT_ORIGINAL)


def test_unknown_amendment_role_refused():
    fy, cy, _py = _calendar_triple()
    unknown = _obs(start=date(2022, 1, 1), end=date(2022, 9, 30), value=700, form="SC 13G",
                   filed=date(2022, 10, 20), acc="0000320193-22-000031")
    _assert_refused(_compose([fy, cy, unknown]),
                    TtmRefusalCode.AMENDMENT_UNKNOWN, TtmRefusalCode.OBSERVATION_INVALID)


# ---------------------------------------------------------------------------
# cutoff
# ---------------------------------------------------------------------------
def test_post_cutoff_observation_excluded_then_incomplete_refused():
    fy, _cy, py = _calendar_triple()
    # current YTD becomes available only after the cutoff -> dropped -> incomplete
    late = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=800,
                filed=date(2023, 10, 20), acc="0000320193-23-000020",
                availability=datetime(2026, 6, 1, tzinfo=UTC))
    _assert_refused(_compose([fy, late, py]), TtmRefusalCode.NOT_AVAILABLE_AT_CUTOFF,
                    TtmRefusalCode.MISSING_CURRENT_YTD, TtmRefusalCode.FISCAL_ALIGNMENT_FAILED)


def test_naive_cutoff_refused():
    _assert_refused(_compose(_calendar_triple(), cutoff=datetime(2026, 1, 1)),
                    TtmRefusalCode.CUTOFF_INVALID)


# ---------------------------------------------------------------------------
# value / duration integrity
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_value_refused(bad):
    fy, _cy, py = _calendar_triple()
    cy_bad = _obs(start=date(2024, 1, 1), end=date(2024, 9, 30), value=bad,
                  filed=date(2024, 10, 20), acc="0000320193-24-000020")
    _assert_refused(_compose([fy, cy_bad, py]), TtmRefusalCode.NON_FINITE_VALUE)


def test_boolean_value_refused():
    fy, _cy, py = _calendar_triple()
    cy_bad = _obs(start=date(2024, 1, 1), end=date(2024, 9, 30), value=1,
                  filed=date(2024, 10, 20), acc="0000320193-24-000020")
    object.__setattr__(cy_bad, "value", True)
    _assert_refused(_compose([fy, cy_bad, py]), TtmRefusalCode.BOOLEAN_VALUE)


def test_instant_observation_refused():
    fy, cy, _ = _calendar_triple()
    instant = _obs(start=None, end=date(2023, 9, 30), value=700,
                   filed=date(2023, 10, 20), acc="0000320193-23-000030")
    _assert_refused(_compose([fy, cy, instant]), TtmRefusalCode.INSTANT_OBSERVATION)


def test_reversed_duration_refused():
    fy, cy, _ = _calendar_triple()
    reversed_obs = _obs(start=date(2023, 9, 30), end=date(2023, 1, 1), value=700,
                        filed=date(2023, 10, 20), acc="0000320193-23-000030")
    _assert_refused(_compose([fy, cy, reversed_obs]),
                    TtmRefusalCode.MALFORMED_DURATION, TtmRefusalCode.OBSERVATION_INVALID)


# ---------------------------------------------------------------------------
# identity mismatch
# ---------------------------------------------------------------------------
def test_unit_mismatch_refused():
    fy, cy, _py = _calendar_triple()
    py_eur = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=700, unit="EUR",
                  filed=date(2023, 10, 20), acc="0000320193-23-000030")
    _assert_refused(_compose([fy, cy, py_eur]), TtmRefusalCode.UNIT_MISMATCH)


def test_metric_concept_mismatch_refused():
    fy, cy, _ = _calendar_triple()
    oi = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=700, concept="OperatingIncomeLoss",
              filed=date(2023, 10, 20), acc="0000320193-23-000030")
    _assert_refused(_compose([fy, cy, oi]), TtmRefusalCode.CONCEPT_MISMATCH)


def test_concept_not_in_metric_family_refused():
    fy, cy, py = _calendar_triple()
    # all the same (unrelated) concept -> consistent, but not admissible for REVENUE
    bad = [_obs(start=o.provenance.period_start, end=o.provenance.period_end, value=1,
                form=o.provenance.form, filed=o.provenance.filed,
                acc=o.provenance.accession_number, concept="Assets")
           for o in (fy, cy, py)]
    _assert_refused(_compose(bad), TtmRefusalCode.METRIC_MISMATCH)


def test_cik_mismatch_refused():
    fy, cy, _ = _calendar_triple()
    other = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=700, cik="999999",
                 filed=date(2023, 10, 20), acc="0000999999-23-000030")
    _assert_refused(_compose([fy, cy, other]), TtmRefusalCode.CIK_MISMATCH)


def test_non_empty_dimensions_refused():
    fy, cy, _ = _calendar_triple()
    dimmed = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=700,
                  dims=(("us-gaap:StatementBusinessSegmentsAxis", "us-gaap:NorthAmericaMember"),),
                  filed=date(2023, 10, 20), acc="0000320193-23-000030")
    _assert_refused(_compose([fy, cy, dimmed]), TtmRefusalCode.DIMENSIONS_UNSUPPORTED)


# ---------------------------------------------------------------------------
# fiscal alignment
# ---------------------------------------------------------------------------
def test_prior_ytd_not_aligned_to_prior_fy_start_refused():
    fy, cy, _ = _calendar_triple()
    py_shifted = _obs(start=date(2022, 2, 1), end=date(2022, 9, 30), value=700,
                      filed=date(2022, 10, 20), acc="0000320193-22-000030")
    _assert_refused(_compose([fy, cy, py_shifted]), TtmRefusalCode.FISCAL_ALIGNMENT_FAILED)


def test_current_ytd_not_contiguous_refused():
    fy, _, py = _calendar_triple()
    cy_gap = _obs(start=date(2023, 1, 5), end=date(2023, 9, 30), value=800,
                  filed=date(2023, 10, 20), acc="0000320193-23-000020")
    _assert_refused(_compose([fy, cy_gap, py]), TtmRefusalCode.FISCAL_ALIGNMENT_FAILED)


def test_leap_year_unequal_ytd_duration_refused():
    """T247 counterexample: every start/end rule holds, only durations differ by 1 day."""
    fy = _obs(start=date(2023, 1, 1), end=date(2023, 12, 31), value=1000, form="10-K",
              filed=date(2024, 2, 15), acc="0000320193-24-000010")
    cy = _obs(start=date(2024, 1, 1), end=date(2024, 2, 29), value=200,
              filed=date(2024, 3, 15), acc="0000320193-24-000020")
    py = _obs(start=date(2023, 1, 1), end=date(2023, 2, 28), value=150,
              filed=date(2023, 3, 15), acc="0000320193-23-000030")
    # The pre-existing exact start/end alignment conditions all hold.
    assert cy.provenance.period_start == fy.provenance.period_end + timedelta(days=1)
    assert py.provenance.period_start == fy.provenance.period_start
    assert py.provenance.period_end == date(2023, 2, 28)
    assert (cy.provenance.period_end - cy.provenance.period_start) == timedelta(days=59)
    assert (py.provenance.period_end - py.provenance.period_start) == timedelta(days=58)
    # Only the YTD duration equality fails.
    assert (cy.provenance.period_end - cy.provenance.period_start) != (
        py.provenance.period_end - py.provenance.period_start
    )
    r = _compose([fy, cy, py])
    assert r.status is TtmCompositionStatus.REFUSED
    assert r.composition is None
    assert r.refusal is not None
    assert r.refusal.code is TtmRefusalCode.FISCAL_ALIGNMENT_FAILED
    assert "duration" in r.refusal.detail.lower()


def test_leap_year_equal_ytd_duration_composes():
    """A leap-year combination with equal YTD durations still composes."""
    fy = _obs(start=date(2023, 1, 1), end=date(2023, 12, 31), value=1000, form="10-K",
              filed=date(2024, 2, 15), acc="0000320193-24-000010")
    cy = _obs(start=date(2024, 1, 1), end=date(2024, 2, 28), value=200,
              filed=date(2024, 3, 15), acc="0000320193-24-000020")
    py = _obs(start=date(2023, 1, 1), end=date(2023, 2, 28), value=150,
              filed=date(2023, 3, 15), acc="0000320193-23-000030")
    assert (cy.provenance.period_end - cy.provenance.period_start) == (
        py.provenance.period_end - py.provenance.period_start
    )
    r = _compose([fy, cy, py])
    assert r.status is TtmCompositionStatus.COMPOSED
    assert r.composition is not None
    assert r.composition.value == pytest.approx(1050.0)  # 200 + 1000 - 150
    assert (r.composition.ttm_start, r.composition.ttm_end) == (
        date(2023, 3, 1), date(2024, 2, 28)
    )
    assert any("duration" in line.lower() for line in r.composition.alignment_evidence)


def test_unequal_ytd_duration_is_not_silently_skipped():
    """A duration-mismatched aligned candidate is refused, not bypassed for another fact."""
    fy = _obs(start=date(2023, 1, 1), end=date(2023, 12, 31), value=1000, form="10-K",
              filed=date(2024, 2, 15), acc="0000320193-24-000010")
    cy = _obs(start=date(2024, 1, 1), end=date(2024, 2, 29), value=200,
              filed=date(2024, 3, 15), acc="0000320193-24-000020")
    py_shifted = _obs(start=date(2023, 1, 1), end=date(2023, 2, 28), value=150,
                      filed=date(2023, 3, 15), acc="0000320193-23-000030")
    # Same start, equal duration, but the wrong (non-shifted) end: not a candidate.
    py_other = _obs(start=date(2023, 1, 1), end=date(2023, 3, 1), value=151,
                    filed=date(2023, 4, 15), acc="0000320193-23-000031")
    r = _compose([fy, cy, py_shifted, py_other])
    assert r.status is TtmCompositionStatus.REFUSED
    assert r.composition is None
    assert r.refusal is not None
    assert r.refusal.code is TtmRefusalCode.FISCAL_ALIGNMENT_FAILED
    assert "duration" in r.refusal.detail.lower()


# ---------------------------------------------------------------------------
# T249 candidate ambiguity
# ---------------------------------------------------------------------------
def _two_current_ytd_set():
    fy = _obs(start=date(2022, 1, 1), end=date(2022, 12, 31), value=1000, form="10-K",
              filed=date(2023, 2, 15), acc="0000320193-23-000010")
    q1_cur = _obs(start=date(2023, 1, 1), end=date(2023, 3, 31), value=100,
                  filed=date(2023, 4, 15), acc="0000320193-23-000020")
    q3_cur = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=300,
                  filed=date(2023, 10, 20), acc="0000320193-23-000021")
    q1_prior = _obs(start=date(2022, 1, 1), end=date(2022, 3, 31), value=80,
                    filed=date(2022, 4, 15), acc="0000320193-22-000030")
    q3_prior = _obs(start=date(2022, 1, 1), end=date(2022, 9, 30), value=250,
                    filed=date(2022, 10, 20), acc="0000320193-22-000031")
    return [fy, q1_cur, q3_cur, q1_prior, q3_prior]


def test_multiple_current_ytd_candidates_refused_ambiguous():
    r = _compose(_two_current_ytd_set())
    assert r.status is TtmCompositionStatus.REFUSED
    assert r.composition is None
    assert r.refusal is not None
    assert r.refusal.code is TtmRefusalCode.AMBIGUOUS_CANDIDATE
    assert not hasattr(r, "value")


def test_multiple_current_ytd_candidates_are_order_independent():
    observations = _two_current_ytd_set()
    seen = 0
    for order in permutations(observations):
        r = _compose(list(order))
        assert r.status is TtmCompositionStatus.REFUSED
        assert r.composition is None
        assert r.refusal is not None
        assert r.refusal.code is TtmRefusalCode.AMBIGUOUS_CANDIDATE
        seen += 1
    assert seen == 120  # 5! deterministic permutations


def test_single_current_ytd_candidate_composes():
    fy, _q1_cur, q3_cur, _q1_prior, q3_prior = _two_current_ytd_set()
    r = _compose([fy, q3_cur, q3_prior])
    assert r.status is TtmCompositionStatus.COMPOSED
    assert r.composition is not None
    assert r.composition.value == pytest.approx(1050.0)  # 300 + 1000 - 250
    assert (r.composition.ttm_start, r.composition.ttm_end) == (
        date(2022, 10, 1), date(2023, 9, 30)
    )


def test_exact_duplicate_current_ytd_still_composes():
    fy, cy, py = _calendar_triple()
    r = _compose([fy, cy, py, cy])
    assert r.status is TtmCompositionStatus.COMPOSED
    assert r.composition is not None
    assert r.composition.value == pytest.approx(1100.0)


def test_multiple_prior_fy_candidates_refused_ambiguous():
    fy2021 = _obs(start=date(2021, 1, 1), end=date(2021, 12, 31), value=900, form="10-K",
                  filed=date(2022, 2, 15), acc="0000320193-22-000040")
    fy2022 = _obs(start=date(2022, 1, 1), end=date(2022, 12, 31), value=1000, form="10-K",
                  filed=date(2023, 2, 15), acc="0000320193-23-000010")
    q1_cur_2022 = _obs(start=date(2022, 1, 1), end=date(2022, 3, 31), value=90,
                       filed=date(2022, 4, 15), acc="0000320193-22-000050")
    q3_cur_2023 = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=300,
                       filed=date(2023, 10, 20), acc="0000320193-23-000021")
    q1_prior_2021 = _obs(start=date(2021, 1, 1), end=date(2021, 3, 31), value=70,
                         filed=date(2021, 4, 15), acc="0000320193-21-000060")
    q3_prior_2022 = _obs(start=date(2022, 1, 1), end=date(2022, 9, 30), value=250,
                         filed=date(2022, 10, 20), acc="0000320193-22-000031")
    observations = [fy2021, fy2022, q1_cur_2022, q3_cur_2023,
                    q1_prior_2021, q3_prior_2022]
    for order in (observations, list(reversed(observations))):
        r = _compose(order)
        assert r.status is TtmCompositionStatus.REFUSED
        assert r.composition is None
        assert r.refusal is not None
        assert r.refusal.code is TtmRefusalCode.AMBIGUOUS_CANDIDATE


# ---------------------------------------------------------------------------
# T250 eligibility precedes financial integrity
# ---------------------------------------------------------------------------
_FUTURE = datetime(2026, 6, 1, tzinfo=UTC)
_ELIGIBLE = datetime(2024, 4, 20, tzinfo=UTC)


def _baseline_triple():
    fy = _obs(start=date(2022, 1, 1), end=date(2022, 12, 31), value=1000, form="10-K",
              filed=date(2023, 2, 15), acc="0000320193-23-000010")
    cy = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=300,
              filed=date(2023, 10, 20), acc="0000320193-23-000021")
    py = _obs(start=date(2022, 1, 1), end=date(2022, 9, 30), value=250,
              filed=date(2022, 10, 20), acc="0000320193-22-000031")
    return fy, cy, py


def _assert_same_composition(result, baseline):
    assert result.status is TtmCompositionStatus.COMPOSED
    assert result.composition is not None
    assert result.composition.value == pytest.approx(baseline.composition.value)
    assert result.composition.ttm_start == baseline.composition.ttm_start
    assert result.composition.ttm_end == baseline.composition.ttm_end
    assert result.composition.constituents == baseline.composition.constituents
    assert result.composition.method == baseline.composition.method


def _future_nan():
    return _obs(start=date(2026, 1, 1), end=date(2026, 3, 31), value=float("nan"),
                filed=date(2026, 4, 15), availability=_FUTURE,
                acc="0000320193-26-000020")


def _future_instant():
    return _obs(start=None, end=date(2026, 3, 31), value=123,
                filed=date(2026, 4, 15), availability=_FUTURE,
                acc="0000320193-26-000021")


def _future_reversed():
    return _obs(start=date(2026, 3, 31), end=date(2026, 1, 1), value=5,
                filed=date(2026, 4, 15), availability=_FUTURE,
                acc="0000320193-26-000022")


def test_post_cutoff_nan_does_not_contaminate_ttm():
    fy, cy, py = _baseline_triple()
    baseline = _compose([fy, cy, py])
    _assert_same_composition(_compose([fy, cy, py, _future_nan()]), baseline)


def test_post_cutoff_instant_does_not_contaminate_ttm():
    fy, cy, py = _baseline_triple()
    baseline = _compose([fy, cy, py])
    _assert_same_composition(_compose([fy, cy, py, _future_instant()]), baseline)


def test_post_cutoff_reversed_duration_does_not_contaminate_ttm():
    fy, cy, py = _baseline_triple()
    baseline = _compose([fy, cy, py])
    _assert_same_composition(_compose([fy, cy, py, _future_reversed()]), baseline)


def test_eligible_nan_still_refused():
    fy, cy, py = _baseline_triple()
    malformed = _obs(start=date(2024, 1, 1), end=date(2024, 3, 31), value=float("nan"),
                     filed=date(2024, 4, 15), availability=_ELIGIBLE,
                     acc="0000320193-24-000020")
    _assert_refused(_compose([fy, cy, py, malformed]), TtmRefusalCode.NON_FINITE_VALUE)


def test_eligible_instant_still_refused():
    fy, cy, py = _baseline_triple()
    malformed = _obs(start=None, end=date(2024, 3, 31), value=123,
                     filed=date(2024, 4, 15), availability=_ELIGIBLE,
                     acc="0000320193-24-000021")
    _assert_refused(_compose([fy, cy, py, malformed]), TtmRefusalCode.INSTANT_OBSERVATION)


def test_eligible_reversed_duration_still_refused():
    fy, cy, py = _baseline_triple()
    malformed = _obs(start=date(2024, 3, 31), end=date(2024, 1, 1), value=5,
                     filed=date(2024, 4, 15), availability=_ELIGIBLE,
                     acc="0000320193-24-000022")
    _assert_refused(_compose([fy, cy, py, malformed]), TtmRefusalCode.MALFORMED_DURATION)


def test_cutoff_boundary_eligible_vs_one_microsecond_future():
    fy, cy, py = _baseline_triple()
    at_cutoff = _obs(start=date(2024, 1, 1), end=date(2024, 3, 31), value=float("nan"),
                     filed=date(2024, 4, 15), availability=CUTOFF,
                     acc="0000320193-24-000030")
    _assert_refused(_compose([fy, cy, py, at_cutoff]), TtmRefusalCode.NON_FINITE_VALUE)

    future = _obs(start=date(2024, 1, 1), end=date(2024, 3, 31), value=float("nan"),
                  filed=date(2024, 4, 15),
                  availability=CUTOFF + timedelta(microseconds=1),
                  acc="0000320193-24-000031")
    baseline = _compose([fy, cy, py])
    _assert_same_composition(_compose([fy, cy, py, future]), baseline)


def test_post_cutoff_malformed_input_order_independent():
    fy, cy, py = _baseline_triple()
    observations = [fy, cy, py, _future_nan(), _future_instant(), _future_reversed()]
    baseline = _compose([fy, cy, py])
    seen = 0
    for order in permutations(observations):
        _assert_same_composition(_compose(list(order)), baseline)
        seen += 1
    assert seen == 720  # 6! deterministic permutations


def test_post_cutoff_candidates_do_not_create_ambiguity():
    fy, cy, py = _baseline_triple()
    # If these were eligible, the Q1 and Q3 triples would be ambiguous.
    future_q1_cur = _obs(start=date(2023, 1, 1), end=date(2023, 3, 31), value=100,
                         filed=date(2023, 4, 15), availability=_FUTURE,
                         acc="0000320193-23-000040")
    future_q1_prior = _obs(start=date(2022, 1, 1), end=date(2022, 3, 31), value=80,
                           filed=date(2022, 4, 15), availability=_FUTURE,
                           acc="0000320193-22-000041")
    baseline = _compose([fy, cy, py])
    _assert_same_composition(
        _compose([fy, cy, py, future_q1_cur, future_q1_prior]), baseline
    )


def test_post_cutoff_identity_duplicate_conflict_do_not_contaminate():
    fy, cy, py = _baseline_triple()
    future_other_cik = _obs(start=date(2024, 1, 1), end=date(2024, 3, 31), value=1,
                            filed=date(2024, 4, 15), availability=_FUTURE,
                            cik="999999", acc="0000320193-24-000041")
    future_other_unit = _obs(start=date(2024, 1, 1), end=date(2024, 3, 31), value=1,
                             filed=date(2024, 4, 15), availability=_FUTURE,
                             unit="EUR", acc="0000320193-24-000042")
    future_other_concept = _obs(start=date(2024, 1, 1), end=date(2024, 3, 31), value=1,
                                filed=date(2024, 4, 15), availability=_FUTURE,
                                concept="OperatingIncomeLoss",
                                acc="0000320193-24-000043")
    future_dimension = _obs(
        start=date(2024, 1, 1), end=date(2024, 3, 31), value=1,
        filed=date(2024, 4, 15), availability=_FUTURE,
        dims=(("StatementBusinessSegmentsAxis", "Cloud"),),
        acc="0000320193-24-000044",
    )
    future_conflict = _obs(
        start=cy.provenance.period_start, end=cy.provenance.period_end, value=999,
        filed=cy.provenance.filed, availability=_FUTURE,
        acc="0000320193-24-000045",
    )
    baseline = _compose([fy, cy, py])
    _assert_same_composition(
        _compose(
            [fy, cy, py, future_other_cik, future_other_unit,
             future_other_concept, future_dimension, future_conflict]
        ),
        baseline,
    )


def test_naive_availability_malformed_still_refused():
    fy, cy, py = _baseline_triple()
    malformed = _obs(start=date(2024, 1, 1), end=date(2024, 3, 31), value=float("nan"),
                     filed=date(2024, 4, 15),
                     availability=datetime(2026, 6, 1),  # naive, not UTC-coerced
                     acc="0000320193-24-000050")
    _assert_refused(_compose([fy, cy, py, malformed]), TtmRefusalCode.NON_FINITE_VALUE)


def test_malformed_availability_malformed_still_refused():
    fy, cy, py = _baseline_triple()
    malformed = _obs(start=date(2024, 1, 1), end=date(2024, 3, 31), value=float("nan"),
                     filed=date(2024, 4, 15),
                     availability="2026-06-01",  # type: ignore[arg-type]
                     acc="0000320193-24-000051")
    _assert_refused(_compose([fy, cy, py, malformed]), TtmRefusalCode.NON_FINITE_VALUE)


def test_missing_availability_valid_still_refused():
    fy, cy, py = _baseline_triple()
    missing = FilingFactObservation(
        provenance=SecProvenance(
            cik="320193", accession_number="0000320193-24-000052", form="10-Q",
            filed=date(2026, 4, 15), period_end=date(2026, 3, 31),
            concept="Revenues", unit="USD", source_evidence_id="synthetic-test",
            source_sha256=SHA, taxonomy="us-gaap", period_start=date(2026, 1, 1),
        ),
        value=123.0,
        availability=None,
    )
    _assert_refused(_compose([fy, cy, py, missing]), TtmRefusalCode.OBSERVATION_INVALID)


def test_non_observation_object_still_refused():
    fy, cy, py = _baseline_triple()
    _assert_refused(_compose([fy, cy, py, object()]), TtmRefusalCode.OBSERVATION_INVALID)


# ---------------------------------------------------------------------------
# contract properties
# ---------------------------------------------------------------------------
def test_result_is_immutable():
    r = _compose(_calendar_triple())
    with pytest.raises(FrozenInstanceError):
        r.composition.value = 1.0  # frozen dataclass


def test_refused_result_exposes_no_numeric_value():
    fy, cy, _ = _calendar_triple()
    r = _compose([fy, cy])
    assert r.status is TtmCompositionStatus.REFUSED
    assert r.composition is None
    assert not hasattr(r, "value")


def test_composed_recompute_matches_value():
    r = _compose(_calendar_triple())
    assert r.composition.recompute() == pytest.approx(r.composition.value)
    # tampering a constituent value must break the recomputation invariant
    c = r.composition
    tampered = c.__class__(
        metric=c.metric, value=c.value + 1, unit=c.unit, currency=c.currency,
        ttm_start=c.ttm_start, ttm_end=c.ttm_end, method=c.method,
        constituents=c.constituents, cutoff=c.cutoff, alignment_evidence=c.alignment_evidence,
    )
    assert tampered.recompute() != pytest.approx(tampered.value)

# ---------------------------------------------------------------------------
# T264: own-filing fiscal-progression proof
# ---------------------------------------------------------------------------
PROOF_CUTOFF = datetime(2027, 1, 1, tzinfo=UTC)


def _proof_case(*, aapl_like=True, current_fp="Q3", prior_fp="Q3",
                current_fy=None, prior_fy=None, current_end=None,
                prior_own_form="10-Q", prior_own_fy=None, prior_own_fp=None,
                prior_own_value=700, prior_own_acc="0000320193-25-000073",
                prior_own_metadata=True, include_proof=True):
    if aapl_like:
        fy_start, fy_end = date(2024, 9, 29), date(2025, 9, 27)
        cy_start, cy_end = date(2025, 9, 28), date(2026, 6, 27)
        py_start, py_end = date(2024, 9, 29), date(2025, 6, 28)
        fy_filed, cy_filed, py_filed = date(2025, 10, 31), date(2026, 7, 31), date(2026, 7, 31)
        prior_own_filed = date(2025, 8, 1)
        prior_fy_year, current_fy_year = 2025, 2026
        prior_own_year = 2025
    else:
        fy_start, fy_end = date(2025, 1, 27), date(2026, 1, 25)
        cy_start, cy_end = date(2026, 1, 26), date(2026, 10, 25)
        py_start, py_end = date(2025, 1, 27), date(2025, 10, 26)
        fy_filed, cy_filed, py_filed = date(2026, 2, 25), date(2026, 12, 9), date(2026, 12, 9)
        prior_own_filed = date(2025, 11, 19)
        prior_fy_year, current_fy_year = 2026, 2027
        prior_own_year = 2026
    if current_end is not None:
        cy_end = current_end
        if cy_filed <= cy_end:
            cy_filed = cy_end + timedelta(days=10)
    if current_fy is not None:
        current_fy_year = current_fy
    if prior_fy is not None:
        prior_fy_year = prior_fy
    if prior_own_fy is not None:
        prior_own_year = prior_own_fy
    if prior_own_fp is None:
        prior_own_fp = prior_fp

    fy = _obs(start=fy_start, end=fy_end, value=1000, form="10-K",
              filed=fy_filed, acc="0000320193-25-000079", fiscal_year=prior_fy_year,
              fiscal_period="FY", availability=PROOF_CUTOFF)
    cy = _obs(start=cy_start, end=cy_end, value=800, filed=cy_filed,
              acc="0000320193-26-000020", fiscal_year=current_fy_year,
              fiscal_period=current_fp, availability=PROOF_CUTOFF)
    py = _obs(start=py_start, end=py_end, value=700, filed=py_filed,
              acc="0000320193-26-000020", fiscal_year=current_fy_year,
              fiscal_period=current_fp, availability=PROOF_CUTOFF)
    own = _obs(start=py_start, end=py_end, value=prior_own_value,
               filed=prior_own_filed, acc=prior_own_acc, form=prior_own_form,
               fiscal_year=prior_own_year if prior_own_metadata else None,
               fiscal_period=prior_own_fp if prior_own_metadata else None,
               availability=PROOF_CUTOFF)
    proof = None
    if include_proof:
        proof = FiscalProgressionProof(
            prior_fy_start=fy_start, prior_fy_end=fy_end,
            current_ytd_start=cy_start, current_ytd_end=cy_end,
            prior_ytd_start=py_start, prior_ytd_end=py_end,
            prior_fiscal_year=prior_own_year, current_fiscal_year=current_fy_year,
            fiscal_period=current_fp, prior_original_observation=own,
        )
    return [fy, cy, py], proof


def test_aapl_like_52_53_week_proof_composes():
    obs, proof = _proof_case(aapl_like=True)
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                    fiscal_progression_proof=proof)
    assert r.status is TtmCompositionStatus.COMPOSED
    assert r.composition is not None
    assert r.composition.value == pytest.approx(1100.0)
    assert r.composition.fiscal_progression_proof is proof
    assert (r.composition.ttm_start, r.composition.ttm_end) == (
        date(2025, 6, 29), date(2026, 6, 27)
    )
    assert any("own-filing" in x for x in r.composition.alignment_evidence)


def test_nvda_like_52_53_week_proof_composes():
    obs, proof = _proof_case(aapl_like=False)
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                    fiscal_progression_proof=proof)
    assert r.status is TtmCompositionStatus.COMPOSED
    assert r.composition is not None
    assert r.composition.value == pytest.approx(1100.0)
    assert (r.composition.ttm_start, r.composition.ttm_end) == (
        date(2025, 10, 27), date(2026, 10, 25)
    )


def test_equal_duration_different_fiscal_periods_refuses():
    obs, proof = _proof_case(prior_fp="Q2")
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                    fiscal_progression_proof=proof)
    _assert_refused(r, TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED)


def test_equal_fy_fp_labels_but_incompatible_anchor_refuses():
    obs, proof = _proof_case()
    shifted = _obs(start=date(2024, 9, 30), end=date(2025, 6, 28), value=700,
                   filed=date(2025, 8, 1), acc="0000320193-25-000073",
                   fiscal_year=2025, fiscal_period="Q3", availability=PROOF_CUTOFF)
    proof = FiscalProgressionProof(
        prior_fy_start=date(2024, 9, 29), prior_fy_end=date(2025, 9, 27),
        current_ytd_start=date(2025, 9, 28), current_ytd_end=date(2026, 6, 27),
        prior_ytd_start=date(2024, 9, 30), prior_ytd_end=date(2025, 6, 28),
        prior_fiscal_year=2025, current_fiscal_year=2026,
        fiscal_period="Q3", prior_original_observation=shifted,
    )
    obs[2] = shifted
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                    fiscal_progression_proof=proof)
    _assert_refused(r, TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED)


def test_unequal_durations_with_matching_metadata_refuses():
    obs, _proof = _proof_case()
    obs[2] = _obs(start=date(2024, 9, 29), end=date(2025, 6, 27), value=700,
                  filed=date(2026, 7, 31), acc="0000320193-26-000020",
                  fiscal_year=2026, fiscal_period="Q3", availability=PROOF_CUTOFF)
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF)
    _assert_refused(r, TtmRefusalCode.FISCAL_ALIGNMENT_FAILED)


def test_missing_prior_own_filing_refuses_endpoint_different_case():
    obs, proof = _proof_case(include_proof=False)
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                    fiscal_progression_proof=proof)
    _assert_refused(r, TtmRefusalCode.FISCAL_ALIGNMENT_FAILED)


def test_comparative_only_proof_is_refused():
    obs, proof = _proof_case()
    comparative = obs[1]
    proof = FiscalProgressionProof(
        prior_fy_start=date(2024, 9, 29), prior_fy_end=date(2025, 9, 27),
        current_ytd_start=date(2025, 9, 28), current_ytd_end=date(2026, 6, 27),
        prior_ytd_start=date(2024, 9, 29), prior_ytd_end=date(2025, 6, 28),
        prior_fiscal_year=2025, current_fiscal_year=2026,
        fiscal_period="Q3", prior_original_observation=comparative,
    )
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                    fiscal_progression_proof=proof)
    _assert_refused(r, TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED)


def test_amended_prior_own_filing_cannot_substitute():
    obs, proof = _proof_case(prior_own_form="10-Q/A")
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                    fiscal_progression_proof=proof)
    _assert_refused(r, TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED)


def test_malformed_fiscal_metadata_refuses():
    obs, proof = _proof_case(prior_own_metadata=False)
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                    fiscal_progression_proof=proof)
    _assert_refused(r, TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED)


def test_non_consecutive_fiscal_years_refuse():
    obs, proof = _proof_case(prior_own_fy=2024)
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                    fiscal_progression_proof=proof)
    _assert_refused(r, TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED)


def test_current_endpoint_outside_verified_fy_refuses():
    obs, proof = _proof_case(current_end=date(2026, 9, 28))
    r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                    fiscal_progression_proof=proof)
    _assert_refused(r, TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED)


def test_exact_endpoint_fast_path_does_not_require_metadata():
    fy, cy, py = _calendar_triple()
    r = compose_ttm([fy, cy, py], metric=CanonicalMetric.REVENUE, cutoff=CUTOFF)
    assert r.status is TtmCompositionStatus.COMPOSED
    assert r.composition is not None
    assert r.composition.fiscal_progression_proof is None


class TestT266ProofRefusalDiagnostics:
    """T266: specific fiscal-progression proof rejection reasons are preserved.

    These tests are isolated-helper diagnostics. They do NOT assert SEC-origin
    authenticity (see ``FiscalProgressionProof`` input-authenticity boundary).
    """

    def _refuse(self, proof):
        obs, _ = _proof_case()
        return compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                           fiscal_progression_proof=proof)

    def _assert_specific(self, r, *needles):
        assert r.status is TtmCompositionStatus.REFUSED
        assert r.composition is None  # L: no numeric TTM on refusal
        assert r.refusal is not None
        assert r.refusal.code is TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED
        assert "no (current_ytd, prior_fy, prior_ytd) triple" not in r.refusal.detail
        for n in needles:
            assert n in r.refusal.detail

    def test_a_exact_endpoint_composes_without_proof(self):
        fy, cy, py = _calendar_triple()
        r = compose_ttm([fy, cy, py], metric=CanonicalMetric.REVENUE, cutoff=CUTOFF)
        assert r.status is TtmCompositionStatus.COMPOSED and r.composition is not None

    def test_b_endpoint_different_valid_proof_composes(self):
        obs, proof = _proof_case()
        r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF,
                        fiscal_progression_proof=proof)
        assert r.status is TtmCompositionStatus.COMPOSED and r.composition is not None

    def test_c_no_proof_supplied_stays_generic_alignment(self):
        obs, _ = _proof_case(include_proof=False)
        r = compose_ttm(obs, metric=CanonicalMetric.REVENUE, cutoff=PROOF_CUTOFF)
        assert r.status is TtmCompositionStatus.REFUSED and r.composition is None
        assert r.refusal.code is TtmRefusalCode.FISCAL_ALIGNMENT_FAILED

    def test_d_wrong_fiscal_year_reason(self):
        _, proof = _proof_case()
        own = proof.prior_original_observation
        bad = dataclasses.replace(proof, prior_original_observation=dataclasses.replace(
            own, provenance=dataclasses.replace(own.provenance,
                                                fiscal_year=own.provenance.fiscal_year + 5)))
        self._assert_specific(self._refuse(bad), "fiscal year")

    def test_e_wrong_fiscal_period_reason(self):
        _, proof = _proof_case()
        own = proof.prior_original_observation
        bad = dataclasses.replace(proof, prior_original_observation=dataclasses.replace(
            own, provenance=dataclasses.replace(own.provenance, fiscal_period="Q2")))
        self._assert_specific(self._refuse(bad), "fiscal-period")

    def test_f_own_period_mismatch_reason(self):
        _, proof = _proof_case()
        own = proof.prior_original_observation
        bad = dataclasses.replace(proof, prior_original_observation=dataclasses.replace(
            own, provenance=dataclasses.replace(own.provenance,
                                                period_start=own.provenance.period_start + timedelta(days=1))))
        self._assert_specific(self._refuse(bad), "period")

    def test_g_own_value_mismatch_reason(self):
        _, proof = _proof_case()
        own = proof.prior_original_observation
        bad = dataclasses.replace(proof, prior_original_observation=dataclasses.replace(
            own, value=own.value + 1))
        self._assert_specific(self._refuse(bad), "value")

    def test_h_cross_cik_reason(self):
        _, proof = _proof_case()
        own = proof.prior_original_observation
        bad = dataclasses.replace(proof, prior_original_observation=dataclasses.replace(
            own, provenance=dataclasses.replace(own.provenance, cik="999999")))
        r = self._refuse(bad)
        assert r.status is TtmCompositionStatus.REFUSED and r.composition is None
        assert r.refusal.code is TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED

    def test_i_comparative_only_reason(self):
        obs, proof = _proof_case()
        # Substitute the current filing's own comparative as the "own" evidence.
        bad = dataclasses.replace(proof, prior_original_observation=obs[1])
        r = self._refuse(bad)
        assert r.status is TtmCompositionStatus.REFUSED and r.composition is None
        assert r.refusal.code is TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED
        assert "own-filing" in r.refusal.detail

    def test_k_malformed_metadata_reason(self):
        _, proof = _proof_case()
        own = proof.prior_original_observation
        bad = dataclasses.replace(proof, prior_original_observation=dataclasses.replace(
            own, provenance=dataclasses.replace(own.provenance, fiscal_year=None)))
        self._assert_specific(self._refuse(bad), "metadata")

    def test_m_fabricated_self_consistent_observation_composes_boundary(self):
        # INPUT-TRUST BOUNDARY (isolated helper): a fabricated but internally
        # self-consistent observation satisfies the helper. This is NOT an
        # assertion of SEC authenticity; see FiscalProgressionProof docstring.
        _, proof = _proof_case()
        own = proof.prior_original_observation
        fake = dataclasses.replace(own, provenance=dataclasses.replace(
            own.provenance, accession_number="0000320193-25-999999",
            source_sha256="b" * 64))
        r = compose_ttm(*[_proof_case()[0]], metric=CanonicalMetric.REVENUE,
                        cutoff=PROOF_CUTOFF,
                        fiscal_progression_proof=dataclasses.replace(
                            proof, prior_original_observation=fake))
        assert r.status is TtmCompositionStatus.COMPOSED
        assert r.composition is not None


# ---------------------------------------------------------------------------
# T301 — constituent identity coverage gaps (T300 audit)
# ---------------------------------------------------------------------------
def _assert_no_numeric_ttm(result):
    assert result.status is TtmCompositionStatus.REFUSED
    assert result.composition is None


def test_same_accession_conflicting_values_refused():
    """Same filing identity, two different values: must not collapse as an
    exact duplicate and must not silently pick one."""
    fy, cy, py = _calendar_triple()
    cy_conflict = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30),
                       value=999, filed=date(2023, 10, 20),
                       acc=cy.provenance.accession_number)
    r = _compose([fy, cy, cy_conflict, py])
    _assert_no_numeric_ttm(r)
    assert r.refusal.code is TtmRefusalCode.CONFLICTING_VALUES


def test_same_filing_different_concepts_refused():
    """Two concepts for one filing/period are not one economic fact."""
    fy, cy, py = _calendar_triple()
    cy_other_concept = _obs(
        start=date(2023, 1, 1), end=date(2023, 9, 30), value=800,
        filed=date(2023, 10, 20), acc=cy.provenance.accession_number,
        concept="RevenueFromContractWithCustomerExcludingAssessedTax")
    r = _compose([fy, cy, cy_other_concept, py])
    _assert_no_numeric_ttm(r)
    assert r.refusal.code is TtmRefusalCode.CONCEPT_MISMATCH


def test_same_filing_different_units_refused():
    fy, cy, py = _calendar_triple()
    cy_other_unit = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30),
                         value=800, filed=date(2023, 10, 20),
                         acc=cy.provenance.accession_number, unit="EUR")
    r = _compose([fy, cy, cy_other_unit, py])
    _assert_no_numeric_ttm(r)
    assert r.refusal.code is TtmRefusalCode.UNIT_MISMATCH


def test_same_filing_different_dimensions_refused():
    fy, cy, py = _calendar_triple()
    cy_dimensioned = _obs(
        start=date(2023, 1, 1), end=date(2023, 9, 30), value=800,
        filed=date(2023, 10, 20), acc=cy.provenance.accession_number,
        dims=(("us-gaap:StatementBusinessSegmentsAxis", "us-gaap:CloudMember"),))
    r = _compose([fy, cy, cy_dimensioned, py])
    _assert_no_numeric_ttm(r)
    assert r.refusal.code is TtmRefusalCode.DIMENSIONS_UNSUPPORTED


def test_duplicate_standalone_quarterly_does_not_double_count():
    """A repeated standalone quarterly observation collapses; it is neither a
    fourth constituent nor a second subtraction."""
    fy, cy, py = _calendar_triple()
    q2 = _obs(start=date(2023, 4, 1), end=date(2023, 6, 30), value=250,
              filed=date(2023, 8, 1), acc="0000320193-23-000077")
    r = _compose([fy, cy, py, q2, q2])
    assert r.status is TtmCompositionStatus.COMPOSED
    assert r.composition.value == pytest.approx(1100.0)
    assert len(r.composition.constituents) == 3


def test_conflicting_duplicate_standalone_quarterly_refused():
    fy, cy, py = _calendar_triple()
    q2 = _obs(start=date(2023, 4, 1), end=date(2023, 6, 30), value=250,
              filed=date(2023, 8, 1), acc="0000320193-23-000077")
    q2_conflict = _obs(start=date(2023, 4, 1), end=date(2023, 6, 30),
                       value=260, filed=date(2023, 8, 1),
                       acc="0000320193-23-000078")
    r = _compose([fy, cy, py, q2, q2_conflict])
    _assert_no_numeric_ttm(r)
    assert r.refusal.code is TtmRefusalCode.CONFLICTING_VALUES


def test_alias_concept_names_are_not_silently_merged():
    """Production concept identity is (taxonomy, local name) — there is no alias
    equivalence, so two alias spellings are refused rather than merged."""
    fy, cy, py = _calendar_triple()
    cy_alias = _obs(start=date(2023, 1, 1), end=date(2023, 9, 30), value=800,
                    filed=date(2023, 10, 20),
                    acc=cy.provenance.accession_number,
                    concept="SalesRevenueNet")
    r = _compose([fy, cy, cy_alias, py])
    _assert_no_numeric_ttm(r)
    assert r.refusal.code is TtmRefusalCode.CONCEPT_MISMATCH
