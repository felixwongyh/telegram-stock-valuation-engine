"""T253 tests for the isolated SEC accession selector.

The AAPL/MSFT/NVDA observations below are **extracted SEC Company Facts
examples** with the exact periods, accessions, forms, filing dates and values
given in the T253 task. They are not authenticated filing-document fixtures;
``source_sha256`` is a placeholder payload digest and proves nothing about an
individual accession.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from itertools import permutations

import pytest

from analysis.sec_accession_selector import (
    POLICY_VERSION,
    AccessionPolicy,
    AccessionRefusalCode,
    AccessionSelectionStatus,
    RestatementStatus,
    select_accession_per_period,
)
from data.filing_facts import FilingFactObservation, SecProvenance

CUTOFF = datetime(2027, 1, 1, tzinfo=UTC)
SHA = "a" * 64


def _obs(
    *,
    start,
    end,
    value,
    accession,
    form,
    filed,
    cik,
    fiscal_year=None,
    fiscal_period=None,
    concept="Revenues",
    unit="USD",
    taxonomy="us-gaap",
    dimensions=(),
    availability=None,
):
    if availability is None:
        availability = datetime(filed.year, filed.month, filed.day, tzinfo=UTC) + timedelta(days=3)
    prov = SecProvenance(
        cik=cik,
        accession_number=accession,
        form=form,
        filed=filed,
        period_end=end,
        concept=concept,
        unit=unit,
        source_evidence_id="sec-companyfacts-example",
        source_sha256=SHA,
        taxonomy=taxonomy,
        fiscal_year=fiscal_year,
        fiscal_period=fiscal_period,
        period_start=start,
        dimensions=tuple(dimensions),
    )
    return FilingFactObservation(provenance=prov, value=float(value), availability=availability)


def _select(
    observations,
    *,
    policy,
    cutoff=CUTOFF,
    concept="Revenues",
    unit="USD",
    selection_filter=None,
):
    return select_accession_per_period(
        observations,
        concept=concept,
        unit=unit,
        cutoff=cutoff,
        policy=policy,
        selection_filter=selection_filter,
    )


def _aapl():
    start, end = date(2024, 9, 29), date(2025, 9, 27)
    return [
        _obs(start=start, end=end, value=416_161_000_000,
             accession="0000320193-25-000079", form="10-K", filed=date(2025, 10, 31),
             cik="320193", fiscal_year=2025, fiscal_period="FY"),
        _obs(start=start, end=end, value=416_161_000_000,
             accession="0000320193-26-000026", form="10-K", filed=date(2026, 11, 3),
             cik="320193", fiscal_year=2026, fiscal_period="FY"),
    ]


def _msft():
    start, end = date(2025, 7, 1), date(2025, 9, 30)
    return [
        _obs(start=start, end=end, value=77_673_000_000,
             accession="0001193125-25-256321", form="10-Q", filed=date(2025, 10, 29),
             cik="789019", fiscal_year=2026, fiscal_period="Q1"),
        _obs(start=start, end=end, value=77_673_000_000,
             accession="0001193125-26-436133", form="10-Q", filed=date(2026, 10, 28),
             cik="789019", fiscal_year=2027, fiscal_period="Q1"),
    ]


def _nvda():
    start, end = date(2017, 1, 30), date(2017, 7, 30)
    return [
        _obs(start=start, end=end, value=4_167_000_000,
             accession="0001045810-17-000123", form="10-Q", filed=date(2017, 8, 23),
             cik="1045810"),
        _obs(start=start, end=end, value=2_230_000_000,
             accession="0001045810-18-000010", form="10-K", filed=date(2018, 2, 28),
             cik="1045810"),
        _obs(start=start, end=end, value=4_167_000_000,
             accession="0001045810-18-000114", form="10-Q", filed=date(2018, 8, 16),
             cik="1045810"),
    ]


# ---------------------------------------------------------------------------
# real SEC regression fixtures
# ---------------------------------------------------------------------------
def test_aapl_repeated_comparative_both_policies():
    latest = _select(_aapl(), policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert latest.status is AccessionSelectionStatus.SELECTED
    assert latest.selected is not None
    assert latest.selected.accession_number == "0000320193-26-000026"
    assert latest.repeated_in_later_filings is True
    assert latest.changed_value_observed is False
    assert latest.restatement_status is RestatementStatus.KNOWN_UNCHANGED
    assert len(latest.inspected) == 2
    assert latest.rejected == ()
    assert latest.cutoff == CUTOFF
    assert latest.issuer_cik == "320193"
    assert latest.period_start == date(2024, 9, 29)
    assert latest.period_end == date(2025, 9, 27)
    assert latest.selected_evidence is not None
    assert latest.selected_evidence.fiscal_year == 2026
    assert latest.selected_evidence.fiscal_period == "FY"

    earliest = _select(_aapl(), policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert earliest.status is AccessionSelectionStatus.SELECTED
    assert earliest.selected is not None
    assert earliest.selected.accession_number == "0000320193-25-000079"
    assert earliest.repeated_in_later_filings is True
    assert earliest.changed_value_observed is False
    assert earliest.restatement_status is RestatementStatus.KNOWN_UNCHANGED
    assert len(earliest.inspected) == 2


def test_msft_repeated_comparative_both_policies():
    latest = _select(_msft(), policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert latest.status is AccessionSelectionStatus.SELECTED
    assert latest.selected is not None
    assert latest.selected.accession_number == "0001193125-26-436133"
    assert latest.repeated_in_later_filings is True
    assert latest.changed_value_observed is False
    assert latest.restatement_status is RestatementStatus.KNOWN_UNCHANGED

    earliest = _select(_msft(), policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert earliest.status is AccessionSelectionStatus.SELECTED
    assert earliest.selected is not None
    assert earliest.selected.accession_number == "0001193125-25-256321"
    assert earliest.repeated_in_later_filings is True
    assert earliest.changed_value_observed is False


def test_nvda_changed_historical_value_both_policies():
    latest = _select(_nvda(), policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert latest.status is AccessionSelectionStatus.SELECTED
    assert latest.selected is not None
    assert latest.selected.accession_number == "0001045810-18-000114"
    assert latest.selected.value == pytest.approx(4_167_000_000)
    assert latest.changed_value_observed is True
    assert latest.repeated_in_later_filings is True
    assert latest.restatement_status is RestatementStatus.CHANGED_OBSERVED
    assert len(latest.inspected) == 3

    earliest = _select(_nvda(), policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert earliest.status is AccessionSelectionStatus.SELECTED
    assert earliest.selected is not None
    assert earliest.selected.accession_number == "0001045810-17-000123"
    assert earliest.selected.value == pytest.approx(4_167_000_000)
    assert earliest.changed_value_observed is True
    assert earliest.repeated_in_later_filings is True
    assert earliest.restatement_status is RestatementStatus.CHANGED_OBSERVED
    assert len(earliest.inspected) == 3


# ---------------------------------------------------------------------------
# cutoff semantics
# ---------------------------------------------------------------------------
def test_historical_cutoff_excludes_later_filing():
    cutoff = datetime(2026, 1, 1, tzinfo=UTC)
    result = _select(_aapl(), policy=AccessionPolicy.LATEST_ELIGIBLE, cutoff=cutoff)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-25-000079"
    assert result.repeated_in_later_filings is False
    assert result.changed_value_observed is False
    assert result.restatement_status is RestatementStatus.UNKNOWN
    assert len(result.inspected) == 1
    assert any(r.reason_code is AccessionRefusalCode.POST_CUTOFF
               and r.accession_number == "0000320193-26-000026"
               for r in result.rejected)


def test_historical_cutoff_excludes_later_different_value():
    start, end = date(2025, 1, 1), date(2025, 9, 30)
    early = _obs(start=start, end=end, value=100,
                 accession="0000320193-25-000004", form="10-Q", filed=date(2025, 10, 1),
                 cik="320193")
    late = _obs(start=start, end=end, value=200,
                accession="0000320193-26-000005", form="10-Q", filed=date(2026, 6, 1),
                cik="320193")
    result = _select([early, late], policy=AccessionPolicy.LATEST_ELIGIBLE,
                     cutoff=datetime(2026, 1, 1, tzinfo=UTC))
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-25-000004"
    assert result.selected.value == pytest.approx(100)
    assert result.changed_value_observed is False
    assert result.restatement_status is RestatementStatus.UNKNOWN
    assert any(r.reason_code is AccessionRefusalCode.POST_CUTOFF
               and r.accession_number == "0000320193-26-000005"
               for r in result.rejected)


def test_cutoff_equality_eligible_one_microsecond_after_excluded():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    early = _obs(start=start, end=end, value=100,
                 accession="0000320193-27-000001", form="10-Q", filed=date(2026, 12, 1),
                 cik="320193", availability=CUTOFF)
    late = _obs(start=start, end=end, value=200,
                accession="0000320193-27-000002", form="10-Q", filed=date(2026, 12, 1),
                cik="320193", availability=CUTOFF + timedelta(microseconds=1))
    result = _select([early, late], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000001"
    assert result.changed_value_observed is False
    assert any(r.reason_code is AccessionRefusalCode.POST_CUTOFF
               and r.accession_number == "0000320193-27-000002"
               for r in result.rejected)


def test_filed_is_not_used_as_availability():
    obs = _obs(start=date(2024, 1, 1), end=date(2024, 12, 31), value=100,
               accession="0000320193-25-000003", form="10-K", filed=date(2025, 1, 15),
               cik="320193", availability=datetime(2027, 6, 1, tzinfo=UTC))
    result = _select([obs], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.selected is None
    assert result.rejected[0].reason_code is AccessionRefusalCode.POST_CUTOFF
    assert result.rejected[0].filed == date(2025, 1, 15)
    assert result.rejected[0].availability == datetime(2027, 6, 1, tzinfo=UTC)


# ---------------------------------------------------------------------------
# policy and ambiguity
# ---------------------------------------------------------------------------
def _two_values_same_period(*, same_time=False):
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    filed = date(2026, 12, 1)
    available = CUTOFF if same_time else None
    first = _obs(start=start, end=end, value=100,
                 accession="0000320193-27-000010", form="10-Q", filed=filed,
                 cik="320193", availability=available)
    second = _obs(start=start, end=end, value=200,
                  accession="0000320193-27-000011", form="10-Q", filed=filed,
                  cik="320193", availability=available)
    return [first, second]


def test_same_value_duplicates_are_repeated_not_conflicting():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    first = _obs(start=start, end=end, value=100,
                 accession="0000320193-27-000020", form="10-Q", filed=date(2026, 10, 1),
                 cik="320193")
    second = _obs(start=start, end=end, value=100,
                  accession="0000320193-27-000021", form="10-Q", filed=date(2026, 11, 1),
                  cik="320193")
    result = _select([first, second], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000021"
    assert result.repeated_in_later_filings is True
    assert result.changed_value_observed is False
    assert result.restatement_status is RestatementStatus.KNOWN_UNCHANGED


def test_case_b_same_value_same_ordering_metadata():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    first = _obs(start=start, end=end, value=100,
                 accession="0000320193-27-000022", form="10-Q", filed=date(2026, 10, 1),
                 cik="320193", availability=CUTOFF)
    second = _obs(start=start, end=end, value=100,
                  accession="0000320193-27-000023", form="10-Q", filed=date(2026, 10, 1),
                  cik="320193", availability=CUTOFF)
    latest = _select([first, second], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert latest.status is AccessionSelectionStatus.SELECTED
    assert latest.selected is not None
    assert latest.repeated_in_later_filings is False
    assert latest.changed_value_observed is False
    assert latest.restatement_status is RestatementStatus.UNKNOWN
    assert len(latest.inspected) == 2

    earliest = _select([first, second], policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert earliest.status is AccessionSelectionStatus.SELECTED
    assert earliest.selected is not None
    assert earliest.repeated_in_later_filings is False
    assert earliest.restatement_status is RestatementStatus.UNKNOWN


def test_case_a_original_and_amendment_same_ordering_different_values():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    original = _obs(start=start, end=end, value=100,
                    accession="0000320193-27-000200", form="10-Q",
                    filed=date(2026, 10, 1), cik="320193", availability=CUTOFF)
    amendment = _obs(start=start, end=end, value=200,
                     accession="0000320193-27-000201", form="10-Q/A",
                     filed=date(2026, 10, 1), cik="320193", availability=CUTOFF)
    result = _select([original, amendment], policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000200"
    assert result.changed_value_observed is False
    assert result.restatement_status is RestatementStatus.UNKNOWN
    assert result.restatement_status is not RestatementStatus.KNOWN_UNCHANGED

    latest = _select([original, amendment], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert latest.status is AccessionSelectionStatus.REFUSED
    assert latest.refusal_code is AccessionRefusalCode.AMBIGUOUS_LATEST


def test_case_c_strictly_later_same_value():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    first = _obs(start=start, end=end, value=100,
                 accession="0000320193-27-000202", form="10-Q",
                 filed=date(2026, 10, 1), cik="320193")
    second = _obs(start=start, end=end, value=100,
                  accession="0000320193-27-000203", form="10-Q",
                  filed=date(2026, 11, 1), cik="320193")
    result = _select([first, second], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000203"
    assert result.repeated_in_later_filings is True
    assert result.changed_value_observed is False
    assert result.restatement_status is RestatementStatus.KNOWN_UNCHANGED


def test_case_d_strictly_later_different_value():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    first = _obs(start=start, end=end, value=100,
                 accession="0000320193-27-000204", form="10-Q",
                 filed=date(2026, 10, 1), cik="320193")
    second = _obs(start=start, end=end, value=200,
                  accession="0000320193-27-000205", form="10-Q",
                  filed=date(2026, 11, 1), cik="320193")
    result = _select([first, second], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000205"
    assert result.changed_value_observed is True
    assert result.restatement_status is RestatementStatus.CHANGED_OBSERVED


def test_case_e_unresolved_middle_history_conflict():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    earliest_original = _obs(start=start, end=end, value=100,
                              accession="0000320193-27-000206", form="10-Q",
                              filed=date(2026, 10, 1), cik="320193")
    later_a = _obs(start=start, end=end, value=200,
                   accession="0000320193-27-000207", form="10-Q/A",
                   filed=date(2026, 12, 1), cik="320193", availability=CUTOFF)
    later_b = _obs(start=start, end=end, value=300,
                   accession="0000320193-27-000208", form="10-Q/A",
                   filed=date(2026, 12, 1), cik="320193", availability=CUTOFF)
    result = _select([earliest_original, later_a, later_b],
                     policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000206"
    assert result.changed_value_observed is False
    assert result.repeated_in_later_filings is False
    assert result.restatement_status is RestatementStatus.UNKNOWN
    assert result.restatement_status is not RestatementStatus.KNOWN_UNCHANGED
    assert len(result.inspected) == 3
    inspected_accessions = {e.accession_number for e in result.inspected}
    assert {"0000320193-27-000207", "0000320193-27-000208"} <= inspected_accessions


def test_case_f_new_history_cases_are_permutation_invariant():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    case_a = [
        _obs(start=start, end=end, value=100, accession="0000320193-27-000210",
             form="10-Q", filed=date(2026, 10, 1), cik="320193", availability=CUTOFF),
        _obs(start=start, end=end, value=200, accession="0000320193-27-000211",
             form="10-Q/A", filed=date(2026, 10, 1), cik="320193", availability=CUTOFF),
    ]
    case_b = [
        _obs(start=start, end=end, value=100, accession="0000320193-27-000212",
             form="10-Q", filed=date(2026, 10, 1), cik="320193", availability=CUTOFF),
        _obs(start=start, end=end, value=100, accession="0000320193-27-000213",
             form="10-Q", filed=date(2026, 10, 1), cik="320193", availability=CUTOFF),
    ]
    case_c = [
        _obs(start=start, end=end, value=100, accession="0000320193-27-000214",
             form="10-Q", filed=date(2026, 10, 1), cik="320193"),
        _obs(start=start, end=end, value=100, accession="0000320193-27-000215",
             form="10-Q", filed=date(2026, 11, 1), cik="320193"),
    ]
    case_d = [
        _obs(start=start, end=end, value=100, accession="0000320193-27-000216",
             form="10-Q", filed=date(2026, 10, 1), cik="320193"),
        _obs(start=start, end=end, value=200, accession="0000320193-27-000217",
             form="10-Q", filed=date(2026, 11, 1), cik="320193"),
    ]
    case_e = [
        _obs(start=start, end=end, value=100, accession="0000320193-27-000218",
             form="10-Q", filed=date(2026, 10, 1), cik="320193"),
        _obs(start=start, end=end, value=200, accession="0000320193-27-000219",
             form="10-Q/A", filed=date(2026, 12, 1), cik="320193", availability=CUTOFF),
        _obs(start=start, end=end, value=300, accession="0000320193-27-000220",
             form="10-Q/A", filed=date(2026, 12, 1), cik="320193", availability=CUTOFF),
    ]
    cases = [
        (case_a, AccessionPolicy.EARLIEST_ORIGINAL),
        (case_b, AccessionPolicy.LATEST_ELIGIBLE),
        (case_c, AccessionPolicy.LATEST_ELIGIBLE),
        (case_d, AccessionPolicy.LATEST_ELIGIBLE),
        (case_e, AccessionPolicy.EARLIEST_ORIGINAL),
    ]
    for observations, policy in cases:
        baseline = _select(observations, policy=policy)
        orders = list(permutations(observations))
        for order in orders:
            assert _select(list(order), policy=policy) == baseline
        assert len(orders) > 0


def test_filed_tie_breaks_equal_availability():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    earlier_filed = _obs(start=start, end=end, value=100,
                         accession="0000320193-27-000024", form="10-Q",
                         filed=date(2026, 10, 1), cik="320193", availability=CUTOFF)
    later_filed = _obs(start=start, end=end, value=200,
                       accession="0000320193-27-000025", form="10-Q",
                       filed=date(2026, 11, 1), cik="320193", availability=CUTOFF)
    latest = _select([earlier_filed, later_filed], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert latest.selected is not None
    assert latest.selected.accession_number == "0000320193-27-000025"
    assert latest.changed_value_observed is True

    earliest = _select([earlier_filed, later_filed], policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert earliest.selected is not None
    assert earliest.selected.accession_number == "0000320193-27-000024"


def test_different_taxonomy_cannot_be_merged():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    us_gaap = _obs(start=start, end=end, value=100,
                   accession="0000320193-27-000026", form="10-Q",
                   filed=date(2026, 10, 1), cik="320193", taxonomy="us-gaap")
    ifrs = _obs(start=start, end=end, value=100,
                accession="0000320193-27-000027", form="10-Q",
                filed=date(2026, 10, 1), cik="320193", taxonomy="ifrs-full")
    result = _select([us_gaap, ifrs], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.refusal_code is AccessionRefusalCode.MULTIPLE_CANDIDATE_GROUPS


def test_malformed_dimensions_refused():
    obs = _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=100,
               accession="0000320193-27-000028", form="10-Q",
               filed=date(2026, 10, 1), cik="320193",
               dimensions=(("AxisOnly",),))
    result = _select([obs], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.selected is None
    assert any(r.reason_code is AccessionRefusalCode.MALFORMED_DIMENSIONS
               for r in result.rejected)


def test_missing_availability_valid_value_still_refused():
    obs = FilingFactObservation(
        provenance=SecProvenance(
            cik="320193", accession_number="0000320193-27-000029", form="10-Q",
            filed=date(2026, 10, 1), period_end=date(2026, 9, 30),
            concept="Revenues", unit="USD", source_evidence_id="synthetic-test",
            source_sha256=SHA, taxonomy="us-gaap", period_start=date(2026, 1, 1),
        ),
        value=100.0,
        availability=None,
    )
    result = _select([obs], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.selected is None
    assert any(r.reason_code is AccessionRefusalCode.OBSERVATION_INVALID
               for r in result.rejected)


def test_earliest_original_refuses_when_only_amendment():
    amendment = _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=100,
                     accession="0000320193-27-000032", form="10-Q/A",
                     filed=date(2026, 10, 1), cik="320193")
    result = _select([amendment], policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.selected is None
    assert result.refusal_code is AccessionRefusalCode.NO_ORIGINAL_CANDIDATE
    assert any(r.reason_code is AccessionRefusalCode.AMENDMENT_NOT_ORIGINAL
               for r in result.rejected)


def test_different_values_follow_selected_policy():
    observations = [
        _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=100,
             accession="0000320193-27-000030", form="10-Q", filed=date(2026, 10, 1),
             cik="320193"),
        _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=200,
             accession="0000320193-27-000031", form="10-Q", filed=date(2026, 11, 1),
             cik="320193"),
    ]
    latest = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert latest.selected is not None
    assert latest.selected.value == pytest.approx(200)
    assert latest.changed_value_observed is True
    assert latest.restatement_status is RestatementStatus.CHANGED_OBSERVED

    earliest = _select(observations, policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert earliest.selected is not None
    assert earliest.selected.value == pytest.approx(100)
    assert earliest.changed_value_observed is True


def test_same_latest_timestamp_with_different_values_refuses():
    observations = _two_values_same_period(same_time=True)
    latest = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert latest.status is AccessionSelectionStatus.REFUSED
    assert latest.selected is None
    assert latest.selected_evidence is None
    assert latest.refusal_code is AccessionRefusalCode.AMBIGUOUS_LATEST

    earliest = _select(observations, policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert earliest.status is AccessionSelectionStatus.REFUSED
    assert earliest.selected is None
    assert earliest.refusal_code is AccessionRefusalCode.AMBIGUOUS_EARLIEST


def test_amendment_excluded_by_earliest_original():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    original = _obs(start=start, end=end, value=100,
                    accession="0000320193-27-000040", form="10-Q", filed=date(2026, 10, 1),
                    cik="320193")
    amendment = _obs(start=start, end=end, value=200,
                     accession="0000320193-27-000041", form="10-Q/A", filed=date(2026, 11, 1),
                     cik="320193")
    result = _select([original, amendment], policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000040"
    assert result.changed_value_observed is True
    assert any(r.reason_code is AccessionRefusalCode.AMENDMENT_NOT_ORIGINAL
               and r.accession_number == "0000320193-27-000041"
               for r in result.rejected)


def test_latest_eligible_can_select_later_amendment():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    original = _obs(start=start, end=end, value=100,
                    accession="0000320193-27-000050", form="10-Q", filed=date(2026, 10, 1),
                    cik="320193")
    amendment = _obs(start=start, end=end, value=200,
                     accession="0000320193-27-000051", form="10-Q/A", filed=date(2026, 11, 1),
                     cik="320193")
    result = _select([original, amendment], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000051"
    assert result.selected_evidence is not None
    assert result.selected_evidence.form == "10-Q/A"
    assert result.changed_value_observed is True


def test_unknown_amendment_role_is_never_original():
    obs = _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=100,
               accession="0000320193-27-000060", form="SC 13G", filed=date(2026, 10, 1),
               cik="320193")
    result = _select([obs], policy=AccessionPolicy.EARLIEST_ORIGINAL)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.selected is None
    assert any(r.reason_code is AccessionRefusalCode.AMENDMENT_UNKNOWN for r in result.rejected)


# ---------------------------------------------------------------------------
# identity / grouping
# ---------------------------------------------------------------------------
def test_different_cik_cannot_be_merged():
    observations = _aapl()
    other = _obs(start=observations[0].provenance.period_start,
                 end=observations[0].provenance.period_end, value=416_161_000_000,
                 accession="0000000001-25-000001", form="10-K", filed=date(2025, 10, 31),
                 cik="1")
    result = _select(observations + [other], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.selected is None
    assert result.refusal_code is AccessionRefusalCode.MULTIPLE_CANDIDATE_GROUPS


def test_different_period_cannot_be_merged():
    first = _obs(start=date(2026, 1, 1), end=date(2026, 6, 30), value=100,
                 accession="0000320193-27-000070", form="10-Q", filed=date(2026, 7, 15),
                 cik="320193")
    second = _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=200,
                  accession="0000320193-27-000071", form="10-Q", filed=date(2026, 10, 15),
                  cik="320193")
    result = _select([first, second], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.refusal_code is AccessionRefusalCode.MULTIPLE_CANDIDATE_GROUPS


def test_different_dimensions_cannot_be_merged():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    consolidated = _obs(start=start, end=end, value=100,
                        accession="0000320193-27-000080", form="10-Q", filed=date(2026, 10, 15),
                        cik="320193")
    segment = _obs(start=start, end=end, value=100,
                   accession="0000320193-27-000081", form="10-Q", filed=date(2026, 10, 15),
                   cik="320193", dimensions=(("StatementBusinessSegmentsAxis", "Cloud"),))
    result = _select([consolidated, segment], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.refusal_code is AccessionRefusalCode.MULTIPLE_CANDIDATE_GROUPS


def test_different_concept_or_unit_is_rejected_not_merged():
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    revenue = _obs(start=start, end=end, value=100,
                   accession="0000320193-27-000090", form="10-Q", filed=date(2026, 10, 15),
                   cik="320193")
    other_concept = _obs(start=start, end=end, value=100,
                         accession="0000320193-27-000091", form="10-Q", filed=date(2026, 10, 15),
                         cik="320193", concept="OperatingIncomeLoss")
    other_unit = _obs(start=start, end=end, value=100,
                      accession="0000320193-27-000092", form="10-Q", filed=date(2026, 10, 15),
                      cik="320193", unit="EUR")

    result = _select([revenue, other_concept, other_unit],
                     policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000090"
    assert any(r.reason_code is AccessionRefusalCode.CONCEPT_MISMATCH
               and r.accession_number == "0000320193-27-000091" for r in result.rejected)
    assert any(r.reason_code is AccessionRefusalCode.UNIT_MISMATCH
               and r.accession_number == "0000320193-27-000092" for r in result.rejected)


# ---------------------------------------------------------------------------
# malformed / cutoff contamination
# ---------------------------------------------------------------------------
def _baseline_valid():
    return _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=100,
                accession="0000320193-27-000100", form="10-Q", filed=date(2026, 10, 15),
                cik="320193")


def test_nan_and_infinity_refuse_when_eligible():
    for bad in (float("nan"), float("inf"), float("-inf")):
        obs = _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=bad,
                   accession="0000320193-27-000101", form="10-Q", filed=date(2026, 10, 15),
                   cik="320193")
        result = _select([obs], policy=AccessionPolicy.LATEST_ELIGIBLE)
        assert result.status is AccessionSelectionStatus.REFUSED
        assert result.selected is None
        assert any(r.reason_code is AccessionRefusalCode.NON_FINITE_VALUE
                   for r in result.rejected)


def test_nan_candidate_does_not_replace_valid_candidate():
    valid = _baseline_valid()
    nan = _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=float("nan"),
               accession="0000320193-27-000102", form="10-Q", filed=date(2026, 10, 15),
               cik="320193")
    result = _select([valid, nan], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000100"
    assert any(r.reason_code is AccessionRefusalCode.NON_FINITE_VALUE for r in result.rejected)


def test_naive_availability_cannot_bypass_validation():
    valid = _baseline_valid()
    naive = _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=100,
                 accession="0000320193-27-000103", form="10-Q", filed=date(2026, 10, 15),
                 cik="320193", availability=datetime(2026, 11, 1))  # naive
    result = _select([valid, naive], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert any(r.reason_code is AccessionRefusalCode.OBSERVATION_INVALID
               and r.accession_number == "0000320193-27-000103" for r in result.rejected)


def test_malformed_future_observations_do_not_contaminate():
    valid = _baseline_valid()
    future_time = datetime(2027, 6, 1, tzinfo=UTC)
    future_nan = _obs(start=date(2027, 1, 1), end=date(2027, 3, 31), value=float("nan"),
                      accession="0000320193-27-000104", form="10-Q", filed=date(2027, 4, 15),
                      cik="320193", availability=future_time)
    future_instant = _obs(start=None, end=date(2027, 3, 31), value=123,
                          accession="0000320193-27-000105", form="10-Q", filed=date(2027, 4, 15),
                          cik="320193", availability=future_time)
    future_reversed = _obs(start=date(2027, 3, 31), end=date(2027, 1, 1), value=5,
                           accession="0000320193-27-000106", form="10-Q", filed=date(2027, 4, 15),
                           cik="320193", availability=future_time)
    result = _select([valid, future_nan, future_instant, future_reversed],
                     policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000100"
    reasons = {r.reason_code for r in result.rejected}
    assert reasons == {AccessionRefusalCode.POST_CUTOFF}


# ---------------------------------------------------------------------------
# determinism / contracts
# ---------------------------------------------------------------------------
def test_input_order_permutations_are_identical():
    observations = _nvda()
    baseline_latest = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE)
    baseline_earliest = _select(observations, policy=AccessionPolicy.EARLIEST_ORIGINAL)
    seen = 0
    for order in permutations(observations):
        latest = _select(list(order), policy=AccessionPolicy.LATEST_ELIGIBLE)
        earliest = _select(list(order), policy=AccessionPolicy.EARLIEST_ORIGINAL)
        assert latest == baseline_latest
        assert earliest == baseline_earliest
        seen += 1
    assert seen == 6


def test_exact_duplicates_collapse_but_preserve_evidence():
    obs = _baseline_valid()
    result = _select([obs, obs], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert len(result.inspected) == 2
    assert result.repeated_in_later_filings is False
    assert result.restatement_status is RestatementStatus.UNKNOWN


def test_refused_result_never_exposes_selected_numeric_observation():
    result = _select(_two_values_same_period(same_time=True),
                      policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.selected is None
    assert result.selected_evidence is None


def test_policy_version_and_invalid_inputs_are_stable():
    result = _select(_aapl(), policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.policy_version == POLICY_VERSION

    bad_policy = select_accession_per_period(
        _aapl(), concept="Revenues", unit="USD", cutoff=CUTOFF, policy="NOT_A_POLICY"
    )
    assert bad_policy.status is AccessionSelectionStatus.REFUSED
    assert bad_policy.refusal_code is AccessionRefusalCode.INVALID_POLICY

    bad_cutoff = _select(_aapl(), policy=AccessionPolicy.LATEST_ELIGIBLE,
                         cutoff=datetime(2027, 1, 1))  # naive
    assert bad_cutoff.status is AccessionSelectionStatus.REFUSED
    assert bad_cutoff.refusal_code is AccessionRefusalCode.INVALID_CUTOFF


def test_invalid_observation_object_is_not_silently_ignored():
    result = _select([object()], policy=AccessionPolicy.LATEST_ELIGIBLE)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.selected is None
    assert any(r.reason_code is AccessionRefusalCode.OBSERVATION_INVALID
               for r in result.rejected)

# ---------------------------------------------------------------------------
# T261: candidate-only selection_filter
# ---------------------------------------------------------------------------
def _filter_pair(*, first_value=100, second_value=100, same_ordering=False):
    start, end = date(2026, 1, 1), date(2026, 9, 30)
    first = _obs(start=start, end=end, value=first_value,
                 accession="0000320193-27-000201", form="10-Q",
                 filed=date(2026, 10, 1), cik="320193",
                 availability=CUTOFF if same_ordering else None)
    second = _obs(start=start, end=end, value=second_value,
                  accession="0000320193-27-000202", form="10-Q",
                  filed=date(2026, 10, 1) if same_ordering else date(2026, 11, 1),
                  cik="320193",
                  availability=CUTOFF if same_ordering else None)
    return [first, second]


def _first_accession(obs):
    return obs.provenance.accession_number.endswith("000201")


def test_selection_filter_none_matches_unfiltered_selection():
    observations = _filter_pair(first_value=100, second_value=100)
    assert _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE,
                   selection_filter=None) == _select(
        observations, policy=AccessionPolicy.LATEST_ELIGIBLE)


def test_selection_filter_selects_earlier_and_preserves_inspected():
    observations = _filter_pair(first_value=100, second_value=100)
    result = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE,
                     selection_filter=_first_accession)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000201"
    assert [e.accession_number for e in result.inspected] == [
        "0000320193-27-000201", "0000320193-27-000202"
    ]
    assert any(r.reason_code is AccessionRefusalCode.SELECTION_EXCLUDED
               and r.accession_number == "0000320193-27-000202"
               for r in result.rejected)
    assert result.repeated_in_later_filings is True
    assert result.changed_value_observed is False
    assert result.restatement_status is RestatementStatus.KNOWN_UNCHANGED


def test_selection_filter_cannot_hide_changed_later_value():
    observations = _filter_pair(first_value=100, second_value=200)
    result = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE,
                     selection_filter=_first_accession)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000201"
    assert result.changed_value_observed is True
    assert result.restatement_status is RestatementStatus.CHANGED_OBSERVED
    assert any(r.reason_code is AccessionRefusalCode.SELECTION_EXCLUDED
               and r.accession_number == "0000320193-27-000202"
               for r in result.rejected)


def test_selection_filter_no_match_refuses_without_selection():
    observations = _filter_pair()
    result = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE,
                     selection_filter=lambda obs: False)
    assert result.status is AccessionSelectionStatus.REFUSED
    assert result.refusal_code is AccessionRefusalCode.NO_SELECTABLE_CANDIDATE
    assert result.selected is None
    assert len(result.inspected) == 2
    assert {r.reason_code for r in result.rejected} == {
        AccessionRefusalCode.SELECTION_EXCLUDED
    }


def test_selection_filter_equal_ordering_remains_unresolved():
    observations = _filter_pair(first_value=100, second_value=100,
                                same_ordering=True)
    result = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE,
                     selection_filter=_first_accession)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.repeated_in_later_filings is False
    assert result.changed_value_observed is False
    assert result.restatement_status is RestatementStatus.UNKNOWN


def test_selection_filter_does_not_hide_invalid_or_unknown_availability():
    observations = _filter_pair()
    naive = _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=500,
                 accession="0000320193-27-000203", form="10-Q",
                 filed=date(2026, 10, 1), cik="320193",
                 availability=datetime(2026, 10, 15))
    observations.append(naive)
    result = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE,
                     selection_filter=_first_accession)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert any(r.reason_code in {
        AccessionRefusalCode.AVAILABILITY_UNKNOWN,
        AccessionRefusalCode.OBSERVATION_INVALID,
    } and r.accession_number == "0000320193-27-000203"
               for r in result.rejected)


def test_selection_filter_post_cutoff_malformed_excluded_before_validation():
    observations = _filter_pair()
    future = _obs(start=date(2026, 1, 1), end=date(2026, 9, 30),
                  value=float("nan"), accession="0000320193-27-000204",
                  form="10-Q", filed=date(2026, 12, 1), cik="320193",
                  availability=datetime(2027, 2, 1, tzinfo=UTC))
    observations.append(future)
    result = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE,
                     selection_filter=_first_accession)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert all(e.accession_number != "0000320193-27-000204"
               for e in result.inspected)
    assert any(r.reason_code is AccessionRefusalCode.POST_CUTOFF
               and r.accession_number == "0000320193-27-000204"
               for r in result.rejected)


def test_selection_filter_permutations_are_deterministic():
    observations = _filter_pair(first_value=100, second_value=200)
    baseline = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE,
                       selection_filter=_first_accession)
    for order in permutations(observations):
        assert _select(list(order), policy=AccessionPolicy.LATEST_ELIGIBLE,
                       selection_filter=_first_accession) == baseline


def test_selection_filter_exact_duplicates_are_deterministic():
    observations = _filter_pair(first_value=100, second_value=100)
    observations.append(observations[0])
    result = _select(observations, policy=AccessionPolicy.LATEST_ELIGIBLE,
                     selection_filter=_first_accession)
    assert result.status is AccessionSelectionStatus.SELECTED
    assert result.selected is not None
    assert result.selected.accession_number == "0000320193-27-000201"
    assert any(r.reason_code is AccessionRefusalCode.SELECTION_EXCLUDED
               and r.accession_number == "0000320193-27-000202"
               for r in result.rejected)
