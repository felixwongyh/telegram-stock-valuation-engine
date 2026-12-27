"""T257 tests for the isolated SEC TTM selection/composition orchestrator.

The MSFT observation values are reconstructed from the T251/T255/T256 Company
Facts evidence so that the wrapper's expected TTM totals and windows match the
task. The AAPL/NVDA and NVDA changed-value examples use the periods, accessions
and values supplied by the task. These are Company Facts payload evidence, not
authenticated filing-document fixtures; ``source_sha256`` is a placeholder.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from itertools import permutations

import pytest
from dataclasses import FrozenInstanceError

from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_accession_selector import AccessionRefusalCode, RestatementStatus
from analysis.sec_ttm_integration import (
    TtmCompositionWithSelection,
    TtmIntegrationMode,
    TtmIntegrationRefusalCode,
    TtmIntegrationStatus,
    select_triple_and_compose,
)
from data.filing_facts import FilingFactObservation, SecProvenance

CONCEPT = "RevenueFromContractWithCustomerExcludingAssessedTax"
UNIT = "USD"
#: Placeholder payload digest only; not a filing-document or authenticated SEC hash.
SHA = "a" * 64
CUTOFF = datetime(2027, 1, 1, tzinfo=UTC)
_UNSET = object()


def _obs(
    *,
    start,
    end,
    value,
    accession,
    form,
    filed,
    cik,
    concept=CONCEPT,
    unit=UNIT,
    taxonomy="us-gaap",
    dimensions=(),
    availability=_UNSET,
    fiscal_year=None,
    fiscal_period=None,
):
    if availability is _UNSET:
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


def _run(
    observations,
    *,
    cutoff=CUTOFF,
    mode=TtmIntegrationMode.CURRENT,
    metric=CanonicalMetric.REVENUE,
    concept=CONCEPT,
    unit=UNIT,
):
    return select_triple_and_compose(
        observations,
        metric=metric,
        concept=concept,
        unit=unit,
        cutoff=cutoff,
        mode=mode,
    )


def _msft():
    # Classification: exact real Company Facts values and metadata for the
    # FY2026 / Q1 FY2027 triple from T251/T255/T256. source_sha256 is a placeholder.
    cik = "789019"
    return [
        # FY2026 exact reported value; filed 2026-07-29.
        _obs(start=date(2025, 7, 1), end=date(2026, 6, 30), value=331_839_000_000,
             accession="0001193125-26-323660", form="10-K", filed=date(2026, 7, 29),
             cik=cik),
        # Q1 FY2027 current YTD exact reported value; Q1 FY2026 prior comparable
        # is co-reported in the same 10-Q accession.
        _obs(start=date(2026, 7, 1), end=date(2026, 9, 30), value=92_279_000_000,
             accession="0001193125-26-436133", form="10-Q", filed=date(2026, 10, 28),
             cik=cik),
        _obs(start=date(2025, 7, 1), end=date(2025, 9, 30), value=77_673_000_000,
             accession="0001193125-26-436133", form="10-Q", filed=date(2026, 10, 28),
             cik=cik),
        # Earlier Q1 FY2026 comparative; exact repeated value retained for the
        # repeated-history path.
        _obs(start=date(2025, 7, 1), end=date(2025, 9, 30), value=77_673_000_000,
             accession="0001193125-25-256321", form="10-Q", filed=date(2025, 10, 29),
             cik=cik),
        # Classification: real metadata with synthetic/reconstructed values for
        # the 2026-10-01 scenario. The three values below are chosen to produce
        # the expected TTM 318,273,000,000; this is not an exact real-value regression.
        _obs(start=date(2024, 7, 1), end=date(2025, 6, 30), value=281_724_000_000,
             accession="0000950170-25-100235", form="10-K", filed=date(2025, 7, 30),
             cik=cik),
        # Q3 FY2026 current YTD and Q3 FY2025 prior comparable in one 10-Q.
        _obs(start=date(2025, 7, 1), end=date(2026, 3, 31), value=215_000_000_000,
             accession="0001193125-26-191507", form="10-Q", filed=date(2026, 4, 29),
             cik=cik),
        _obs(start=date(2024, 7, 1), end=date(2025, 3, 31), value=178_451_000_000,
             accession="0001193125-26-191507", form="10-Q", filed=date(2026, 4, 29),
             cik=cik),
    ]


def _minimal_triple(*, fy_value=1000, cur_value=300, py_value=250, cutoff=CUTOFF):
    return [
        _obs(start=date(2025, 1, 1), end=date(2025, 12, 31), value=fy_value,
             accession="0000320193-26-000001", form="10-K", filed=date(2026, 2, 15),
             cik="320193", availability=cutoff),
        _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=cur_value,
             accession="0000320193-26-000002", form="10-Q", filed=date(2026, 10, 15),
             cik="320193", availability=cutoff),
        _obs(start=date(2025, 1, 1), end=date(2025, 9, 30), value=py_value,
             accession="0000320193-26-000002", form="10-Q", filed=date(2026, 10, 15),
             cik="320193", availability=cutoff),
    ]


# ---------------------------------------------------------------------------
# A. MSFT CURRENT / BACKTEST
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("cutoff", [
    datetime(2026, 12, 23, tzinfo=UTC),
    datetime(2026, 11, 15, tzinfo=UTC),
])
def test_msft_current_latest_triple(cutoff):
    result = _run(_msft(), cutoff=cutoff)
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    composition = result.composition.composition
    assert composition is not None
    # Exact arithmetic: 92,279 + 331,839 - 77,673 = 346,445 (millions).
    assert composition.value == pytest.approx(346_445_000_000)
    assert composition.ttm_start == date(2025, 10, 1)
    assert composition.ttm_end == date(2026, 9, 30)
    assert composition.cutoff == cutoff
    assert len(result.selections) == 3
    fy, cur, py = result.selections
    assert fy.selected is not None and cur.selected is not None and py.selected is not None
    assert fy.selected.value == 331_839_000_000
    assert cur.selected.value == 92_279_000_000
    assert py.selected.value == 77_673_000_000
    assert fy.selected.accession_number == "0001193125-26-323660"
    assert cur.selected.accession_number == "0001193125-26-436133"
    assert py.selected.accession_number == "0001193125-26-436133"
    assert cur.selected.provenance.accession_number == py.selected.provenance.accession_number
    assert result.policy == "LATEST_ELIGIBLE"
    assert result.policy_version == "1.0"
    assert result.mode is TtmIntegrationMode.CURRENT
    assert result.vintage == "COHERENT_SEQUENCE"
    assert result.cutoff == cutoff
    assert all(sel.cutoff == cutoff for sel in result.selections)
    assert result.changed_history is False
    assert result.repeated_history is True


def test_msft_current_october_cutoff_uses_q3_triple():
    result = _run(_msft(), cutoff=datetime(2026, 10, 1, tzinfo=UTC))
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    composition = result.composition.composition
    assert composition is not None
    assert composition.value == pytest.approx(318_273_000_000)
    assert composition.ttm_start == date(2025, 4, 1)
    assert composition.ttm_end == date(2026, 3, 31)
    fy, cur, py = result.selections
    assert fy.selected is not None and cur.selected is not None and py.selected is not None
    assert fy.selected.accession_number == "0000950170-25-100235"
    assert cur.selected.accession_number == "0001193125-26-191507"
    assert py.selected.accession_number == "0001193125-26-191507"
    assert result.changed_history is False
    assert result.repeated_history is False


def test_msft_backtest_earliest_original():
    result = _run(_msft(), cutoff=datetime(2026, 12, 23, tzinfo=UTC),
                  mode=TtmIntegrationMode.BACKTEST)
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    composition = result.composition.composition
    assert composition is not None
    assert composition.value == pytest.approx(346_445_000_000)
    assert composition.ttm_start == date(2025, 10, 1)
    assert composition.ttm_end == date(2026, 9, 30)
    fy, cur, py = result.selections
    assert fy.selected is not None and cur.selected is not None and py.selected is not None
    assert cur.selected.accession_number == "0001193125-26-436133"
    assert py.selected.accession_number == "0001193125-25-256321"
    assert result.policy == "EARLIEST_ORIGINAL"
    assert result.vintage == "EARLIEST_ORIGINAL"
    assert result.changed_history is False
    assert result.repeated_history is True


# ---------------------------------------------------------------------------
# B. 52/53-week refusals
# ---------------------------------------------------------------------------
def _aapl_52_53():
    # Classification: real metadata with synthetic values. The fiscal dates are
    # real-ish, the PY end is calendar-shifted, and the values are synthetic;
    # this is not an exact real-value regression.
    return [
        _obs(start=date(2024, 9, 29), end=date(2025, 9, 27), value=416_161_000_000,
             accession="0000320193-25-000079", form="10-K", filed=date(2025, 10, 31),
             cik="320193"),
        _obs(start=date(2025, 9, 28), end=date(2026, 6, 27), value=300_000_000_000,
             accession="0000320193-26-000100", form="10-Q", filed=date(2026, 7, 31),
             cik="320193"),
        _obs(start=date(2024, 9, 29), end=date(2025, 6, 27), value=250_000_000_000,
             accession="0000320193-26-000100", form="10-Q", filed=date(2026, 7, 31),
             cik="320193"),
    ]


def _nvda_52_53():
    # Classification: real metadata with synthetic values. The fiscal dates are
    # real-ish, the PY end is calendar-shifted, and the values are synthetic;
    # this is not an exact real-value regression.
    return [
        _obs(start=date(2019, 1, 28), end=date(2020, 1, 26), value=10_000_000_000,
             accession="0001045810-20-000010", form="10-K", filed=date(2020, 2, 25),
             cik="1045810"),
        _obs(start=date(2020, 1, 27), end=date(2020, 7, 26), value=5_000_000_000,
             accession="0001045810-20-000100", form="10-Q", filed=date(2020, 8, 20),
             cik="1045810"),
        _obs(start=date(2019, 1, 28), end=date(2019, 7, 26), value=4_000_000_000,
             accession="0001045810-20-000100", form="10-Q", filed=date(2020, 8, 20),
             cik="1045810"),
    ]


@pytest.mark.parametrize("observations", [_aapl_52_53(), _nvda_52_53()])
def test_52_53_week_mismatches_refuse(observations):
    result = _run(observations, cutoff=datetime(2027, 1, 1, tzinfo=UTC))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.NO_TRIPLE.value


# ---------------------------------------------------------------------------
# C. changed-value history
# ---------------------------------------------------------------------------
def _nvda_changed_triple():
    # Classification: exact real Company Facts values and metadata for the 2017
    # changed-value examples (4,167 / 2,230 / 4,167). The FY and PY values and
    # accessions are synthetic coherence fixtures needed to exercise CURRENT/BACKTEST.
    return [
        _obs(start=date(2016, 1, 31), end=date(2017, 1, 29), value=5_000_000_000,
             accession="0001045810-17-000050", form="10-K", filed=date(2017, 3, 1),
             cik="1045810"),
        _obs(start=date(2017, 1, 30), end=date(2017, 7, 30), value=4_167_000_000,
             accession="0001045810-17-000123", form="10-Q", filed=date(2017, 8, 23),
             cik="1045810"),
        _obs(start=date(2017, 1, 30), end=date(2017, 7, 30), value=2_230_000_000,
             accession="0001045810-18-000010", form="10-K", filed=date(2018, 2, 28),
             cik="1045810"),
        _obs(start=date(2017, 1, 30), end=date(2017, 7, 30), value=4_167_000_000,
             accession="0001045810-18-000114", form="10-Q", filed=date(2018, 8, 16),
             cik="1045810"),
        _obs(start=date(2016, 1, 31), end=date(2016, 7, 30), value=1_000_000_000,
             accession="0001045810-18-000114", form="10-Q", filed=date(2018, 8, 16),
             cik="1045810"),
    ]


def _nvda_unrelated_changed_period():
    # Classification: exact real Company Facts period and values for 2014-2015
    # (4,681,507,000 / 4,682,000,000); accession numbers are synthetic metadata.
    return [
        _obs(start=date(2014, 1, 27), end=date(2015, 1, 25), value=4_681_507_000,
             accession="0001045810-15-000010", form="10-K", filed=date(2015, 3, 1),
             cik="1045810"),
        _obs(start=date(2014, 1, 27), end=date(2015, 1, 25), value=4_682_000_000,
             accession="0001045810-16-000010", form="10-K", filed=date(2016, 3, 1),
             cik="1045810"),
    ]


def test_nvda_changed_value_current_refuses():
    result = _run(_nvda_changed_triple(), cutoff=datetime(2019, 1, 1, tzinfo=UTC))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.VINTAGE_CHANGED_VALUE.value
    assert len(result.selections) == 3
    cur = result.selections[1]
    assert cur.changed_value_observed is True
    assert cur.restatement_status is RestatementStatus.CHANGED_OBSERVED


def test_nvda_changed_value_backtest_proceeds_with_warning():
    result = _run(_nvda_changed_triple(), cutoff=datetime(2019, 1, 1, tzinfo=UTC),
                  mode=TtmIntegrationMode.BACKTEST)
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    assert result.changed_history is True
    cur = result.selections[1]
    assert cur.selected is not None
    assert cur.selected.accession_number == "0001045810-17-000123"
    assert cur.changed_value_observed is True


def test_unrelated_changed_history_does_not_block_msft():
    baseline = _run(_msft(), cutoff=datetime(2026, 12, 23, tzinfo=UTC))
    result = _run(_msft() + _nvda_unrelated_changed_period(),
                  cutoff=datetime(2026, 12, 23, tzinfo=UTC))
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None and baseline.composition is not None
    assert result.composition.composition.value == baseline.composition.composition.value
    assert result.changed_history is False


# ---------------------------------------------------------------------------
# D. vintage/accession conflicts and ambiguity
# ---------------------------------------------------------------------------
def test_current_requires_cur_py_same_accession():
    observations = _msft()
    # Replace the PY observation's accession with a newer different 10-Q.
    observations[2] = _obs(
        start=date(2025, 7, 1), end=date(2025, 9, 30), value=77_673_000_000,
        accession="0001193125-26-999999", form="10-Q", filed=date(2026, 10, 29),
        cik="789019",
    )
    result = _run(observations, cutoff=datetime(2026, 12, 23, tzinfo=UTC))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.MISSING_PRIOR_COMPARABLE_YTD.value


def test_current_fy_filed_after_cur_refuses():
    observations = _msft()
    observations[0] = _obs(
        start=date(2025, 7, 1), end=date(2026, 6, 30), value=331_839_000_000,
        accession="0001193125-26-323660", form="10-K", filed=date(2027, 1, 15),
        cik="789019",
    )
    result = _run(observations, cutoff=datetime(2027, 2, 1, tzinfo=UTC))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.INCOMPATIBLE_VINTAGE.value


def test_multiple_issuer_triples_are_ambiguous():
    base = _minimal_triple()
    other = [
        _obs(start=date(2025, 1, 1), end=date(2025, 12, 31), value=1000,
             accession="0000000001-26-000001", form="10-K", filed=date(2026, 2, 15),
             cik="1", availability=CUTOFF),
        _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=300,
             accession="0000000001-26-000002", form="10-Q", filed=date(2026, 10, 15),
             cik="1", availability=CUTOFF),
        _obs(start=date(2025, 1, 1), end=date(2025, 9, 30), value=250,
             accession="0000000001-26-000002", form="10-Q", filed=date(2026, 10, 15),
             cik="1", availability=CUTOFF),
    ]
    result = _run(base + other)
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.AMBIGUOUS_TRIPLE.value


def test_identical_ordering_cur_conflict_is_unresolved_chronology():
    observations = _minimal_triple()
    observations[1] = _obs(
        start=date(2026, 1, 1), end=date(2026, 9, 30), value=300,
        accession="0000320193-26-000010", form="10-Q", filed=date(2026, 10, 15),
        cik="320193", availability=CUTOFF,
    )
    observations.append(_obs(
        start=date(2026, 1, 1), end=date(2026, 9, 30), value=300,
        accession="0000320193-26-000011", form="10-Q", filed=date(2026, 10, 15),
        cik="320193", availability=CUTOFF,
    ))
    # PY only in the lexicographically selected CUR accession.
    observations[2] = _obs(
        start=date(2025, 1, 1), end=date(2025, 9, 30), value=250,
        accession="0000320193-26-000010", form="10-Q", filed=date(2026, 10, 15),
        cik="320193", availability=CUTOFF,
    )
    result = _run(observations)
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.UNRESOLVED_CHRONOLOGY.value
    assert len(result.selections) == 3
    assert result.selections[1].restatement_status is RestatementStatus.UNKNOWN


def test_conflicting_cur_same_ordering_propagates_selector_refusal():
    observations = _minimal_triple()
    observations[1] = _obs(
        start=date(2026, 1, 1), end=date(2026, 9, 30), value=300,
        accession="0000320193-26-000020", form="10-Q", filed=date(2026, 10, 15),
        cik="320193", availability=CUTOFF,
    )
    observations.append(_obs(
        start=date(2026, 1, 1), end=date(2026, 9, 30), value=500,
        accession="0000320193-26-000021", form="10-Q", filed=date(2026, 10, 15),
        cik="320193", availability=CUTOFF,
    ))
    result = _run(observations)
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == "AMBIGUOUS_LATEST"


def test_amendment_only_current_and_backtest():
    observations = [
        _obs(start=date(2025, 1, 1), end=date(2025, 12, 31), value=1000,
             accession="0000320193-26-000030", form="10-K/A", filed=date(2026, 2, 15),
             cik="320193", availability=CUTOFF),
        _obs(start=date(2026, 1, 1), end=date(2026, 9, 30), value=300,
             accession="0000320193-26-000031", form="10-Q/A", filed=date(2026, 10, 15),
             cik="320193", availability=CUTOFF),
        _obs(start=date(2025, 1, 1), end=date(2025, 9, 30), value=250,
             accession="0000320193-26-000031", form="10-Q/A", filed=date(2026, 10, 15),
             cik="320193", availability=CUTOFF),
    ]
    current = _run(observations)
    assert current.status is TtmIntegrationStatus.REFUSED
    assert current.composition is None
    assert current.refusal_code == "AMENDMENT_NOT_ORIGINAL"
    assert len(current.selections) == 3

    backtest = _run(observations, mode=TtmIntegrationMode.BACKTEST)
    assert backtest.status is TtmIntegrationStatus.REFUSED
    assert backtest.composition is None
    assert backtest.refusal_code == "NO_ORIGINAL_CANDIDATE"


# ---------------------------------------------------------------------------
# E. point-in-time adversarial
# ---------------------------------------------------------------------------
def test_future_different_and_malformed_do_not_contaminate():
    cutoff = datetime(2026, 10, 1, tzinfo=UTC)
    observations = _msft()
    # Malformed definitely-post-cutoff observation for the selected Q3 period.
    observations.append(_obs(
        start=date(2025, 7, 1), end=date(2026, 3, 31), value=float("nan"),
        accession="0001193125-26-888888", form="10-Q", filed=date(2026, 11, 15),
        cik="789019", availability=datetime(2026, 12, 1, tzinfo=UTC),
    ))
    result = _run(observations, cutoff=cutoff)
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    assert result.composition.composition.value == pytest.approx(318_273_000_000)


def test_cutoff_equality_and_one_microsecond_after():
    cutoff = datetime(2026, 10, 20, tzinfo=UTC)
    observations = _minimal_triple(cutoff=cutoff)
    composed = _run(observations, cutoff=cutoff)
    assert composed.status is TtmIntegrationStatus.COMPOSED
    assert composed.composition is not None
    assert composed.composition.composition.value == pytest.approx(1050)

    later = _obs(
        start=date(2026, 1, 1), end=date(2026, 9, 30), value=500,
        accession="0000320193-26-000040", form="10-Q", filed=date(2026, 10, 15),
        cik="320193", availability=cutoff + timedelta(microseconds=1),
    )
    result = _run(observations + [later], cutoff=cutoff)
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    assert result.composition.composition.value == pytest.approx(1050)
    assert result.selections[1].selected is not None
    assert result.selections[1].selected.provenance.accession_number == "0000320193-26-000002"


def test_naive_and_missing_availability_are_not_treated_as_future():
    cutoff = datetime(2026, 10, 20, tzinfo=UTC)
    observations = _minimal_triple(cutoff=cutoff)
    naive = _obs(
        start=date(2026, 1, 1), end=date(2026, 9, 30), value=500,
        accession="0000320193-26-000050", form="10-Q", filed=date(2026, 10, 15),
        cik="320193", availability=datetime(2026, 10, 15),
    )
    missing = FilingFactObservation(
        provenance=SecProvenance(
            cik="320193", accession_number="0000320193-26-000051", form="10-Q",
            filed=date(2026, 10, 15), period_end=date(2026, 9, 30),
            concept=CONCEPT, unit=UNIT, source_evidence_id="synthetic-test",
            source_sha256=SHA, taxonomy="us-gaap", period_start=date(2026, 1, 1),
        ),
        value=500.0,
        availability=None,
    )
    result = _run(observations + [naive, missing], cutoff=cutoff)
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    assert result.composition.composition.value == pytest.approx(1050)
    assert result.selections[1].selected is not None
    assert result.selections[1].selected.provenance.accession_number == "0000320193-26-000002"


# ---------------------------------------------------------------------------
# F. result contract / determinism
# ---------------------------------------------------------------------------
def test_result_contract_and_immutability():
    result = _run(_msft(), cutoff=datetime(2026, 12, 23, tzinfo=UTC))
    assert isinstance(result, TtmCompositionWithSelection)
    assert len(result.selections) == 3
    for sel in result.selections:
        assert sel.inspected
        assert sel.selected_evidence is not None
        assert any(
            e.accession_number == sel.selected.accession_number
            for e in sel.inspected
        )
        assert sel.cutoff == result.cutoff
    assert result.composition is not None
    assert len(result.composition.composition.constituents) == 3
    with pytest.raises(FrozenInstanceError):
        result.status = TtmIntegrationStatus.REFUSED  # type: ignore[misc]

    refused = _run(_aapl_52_53())
    assert refused.status is TtmIntegrationStatus.REFUSED
    assert refused.composition is None
    assert refused.selections == ()


def test_exact_duplicates_and_input_permutations_are_deterministic():
    observations = _minimal_triple()
    observations.append(observations[1])  # exact duplicate CUR
    baseline = _run(observations)
    assert baseline.status is TtmIntegrationStatus.COMPOSED
    for order in permutations(observations):
        assert _run(list(order)) == baseline


def test_invalid_inputs_are_explicit():
    observations = _minimal_triple()
    assert _run(observations, mode="NOPE").refusal_code == TtmIntegrationRefusalCode.INVALID_MODE.value
    assert _run(observations, metric="revenue").refusal_code == TtmIntegrationRefusalCode.INVALID_METRIC.value
    assert _run(observations, concept="").refusal_code == TtmIntegrationRefusalCode.INVALID_CONCEPT.value
    assert _run(observations, unit="").refusal_code == TtmIntegrationRefusalCode.INVALID_UNIT.value
    naive_cutoff = _run(observations, cutoff=datetime(2026, 10, 15))
    assert naive_cutoff.refusal_code == TtmIntegrationRefusalCode.INVALID_CUTOFF.value
    bad_concept = _run(observations, concept="OperatingIncomeLoss")
    assert bad_concept.refusal_code == TtmIntegrationRefusalCode.INVALID_CONCEPT.value
    invalid_obs = _run([object()])
    assert invalid_obs.refusal_code == TtmIntegrationRefusalCode.OBSERVATION_INVALID.value
    for result in (naive_cutoff, bad_concept, invalid_obs):
        assert result.status is TtmIntegrationStatus.REFUSED
        assert result.composition is None
        assert result.selections == ()


def test_unknown_amendment_role_never_original():
    observations = _minimal_triple()
    observations[0] = _obs(
        start=date(2025, 1, 1), end=date(2025, 12, 31), value=1000,
        accession="0000320193-26-000060", form="SC 13G", filed=date(2026, 2, 15),
        cik="320193", availability=CUTOFF,
    )
    result = _run(observations, mode=TtmIntegrationMode.BACKTEST)
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None

# ---------------------------------------------------------------------------
# T261: CURRENT accession-constrained FY/PY selection
# ---------------------------------------------------------------------------
def _later_fy(value=1000, accession="0000320193-26-000003", filed=date(2026, 12, 1)):
    return _obs(start=date(2025, 1, 1), end=date(2025, 12, 31), value=value,
                accession=accession, form="10-K", filed=filed, cik="320193",
                availability=CUTOFF)


def _later_py(value=250, accession="0000320193-26-000004", filed=date(2026, 12, 15)):
    return _obs(start=date(2025, 1, 1), end=date(2025, 9, 30), value=value,
                accession=accession, form="10-Q", filed=filed, cik="320193",
                availability=CUTOFF)


def test_current_selects_earlier_fy_before_cur():
    observations = _minimal_triple() + [_later_fy()]
    result = _run(observations)
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    assert result.composition.composition.value == pytest.approx(1050)
    fy = result.selections[0]
    assert fy.selected is not None
    assert fy.selected.accession_number == "0000320193-26-000001"
    assert any(e.accession_number == "0000320193-26-000003" for e in fy.inspected)
    assert any(r.reason_code is AccessionRefusalCode.SELECTION_EXCLUDED
               and r.accession_number == "0000320193-26-000003"
               for r in fy.rejected)
    assert result.repeated_history is True
    assert result.changed_history is False


def test_current_changed_later_fy_refuses_vintage_changed_value():
    observations = _minimal_triple() + [_later_fy(value=1100)]
    result = _run(observations)
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.VINTAGE_CHANGED_VALUE.value
    assert result.selections[0].selected is not None
    assert result.selections[0].selected.accession_number == "0000320193-26-000001"
    assert result.changed_history is True


def test_current_selects_py_from_cur_accession_with_later_identical_py():
    observations = _minimal_triple() + [_later_py()]
    result = _run(observations)
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    assert result.composition.composition.value == pytest.approx(1050)
    cur, py = result.selections[1], result.selections[2]
    assert cur.selected is not None and py.selected is not None
    assert py.selected.accession_number == cur.selected.accession_number
    assert py.selected.accession_number == "0000320193-26-000002"
    assert any(e.accession_number == "0000320193-26-000004" for e in py.inspected)
    assert any(r.reason_code is AccessionRefusalCode.SELECTION_EXCLUDED
               and r.accession_number == "0000320193-26-000004"
               for r in py.rejected)
    assert result.repeated_history is True
    assert result.changed_history is False


def test_current_changed_later_py_refuses_vintage_changed_value():
    observations = _minimal_triple() + [_later_py(value=300)]
    result = _run(observations)
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.VINTAGE_CHANGED_VALUE.value
    py = result.selections[2]
    assert py.selected is not None
    assert py.selected.accession_number == "0000320193-26-000002"
    assert result.changed_history is True


def test_current_no_fy_filed_before_cur_refuses():
    observations = _minimal_triple()
    observations[0] = _later_fy(filed=date(2026, 12, 1))
    result = _run(observations)
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.INCOMPATIBLE_VINTAGE.value
    assert len(result.selections) == 3
    assert result.selections[0].refusal_code is AccessionRefusalCode.NO_SELECTABLE_CANDIDATE


def test_current_no_py_in_cur_accession_refuses():
    observations = _minimal_triple()
    observations[2] = _later_py(accession="0000320193-26-000005",
                                filed=date(2026, 10, 15))
    result = _run(observations)
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.MISSING_PRIOR_COMPARABLE_YTD.value
    assert result.selections[2].refusal_code is AccessionRefusalCode.NO_SELECTABLE_CANDIDATE


def test_current_multiple_fy_before_cur_preserves_ambiguity():
    observations = _minimal_triple() + [_later_fy(
        value=1100, accession="0000320193-26-000006", filed=date(2026, 2, 15))]
    result = _run(observations)
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == "AMBIGUOUS_LATEST"


def test_current_multiple_py_in_cur_accession_preserves_ambiguity():
    observations = _minimal_triple()
    observations.append(_obs(
        start=date(2025, 1, 1), end=date(2025, 9, 30), value=300,
        accession="0000320193-26-000002", form="10-Q",
        filed=date(2026, 10, 15), cik="320193", availability=CUTOFF,
    ))
    result = _run(observations)
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == "AMBIGUOUS_LATEST"


def test_backtest_remains_unconstrained_by_current_rules():
    observations = _minimal_triple() + [_later_fy(), _later_py()]
    result = _run(observations, mode=TtmIntegrationMode.BACKTEST)
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    assert result.composition.composition.value == pytest.approx(1050)
    fy, cur, py = result.selections
    assert fy.selected is not None and cur.selected is not None and py.selected is not None
    assert fy.selected.accession_number == "0000320193-26-000001"
    assert cur.selected.accession_number == "0000320193-26-000002"
    assert py.selected.accession_number == "0000320193-26-000002"


def test_new_fy_py_cases_are_input_order_invariant():
    cases = [
        _minimal_triple() + [_later_fy()],
        _minimal_triple() + [_later_py()],
    ]
    for observations in cases:
        baseline = _run(observations)
        for order in permutations(observations):
            assert _run(list(order)) == baseline

# ---------------------------------------------------------------------------
# T264: own-filing fiscal-progression proof through the integration path
# ---------------------------------------------------------------------------
def _proof_observations(*, aapl_like=True, prior_own_form="10-Q",
                        prior_own_fy=None, prior_own_fp=None,
                        omit_prior_own=False, conflicting_prior_own=False,
                        prior_start_override=None, prior_end_override=None,
                        current_end_override=None, current_filed_override=None,
                        prior_own_metadata=True):
    if aapl_like:
        fy_start, fy_end = date(2024, 9, 29), date(2025, 9, 27)
        cy_start, cy_end = date(2025, 9, 28), date(2026, 6, 27)
        py_start, py_end = date(2024, 9, 29), date(2025, 6, 28)
        fy_filed, cy_filed, prior_own_filed = date(2025, 10, 31), date(2026, 7, 31), date(2025, 8, 1)
        fy_year, current_year, own_year = 2025, 2026, 2025
        fy_acc, cy_acc, own_acc = "0000320193-25-000079", "0000320193-26-000020", "0000320193-25-000073"
    else:
        fy_start, fy_end = date(2025, 1, 27), date(2026, 1, 25)
        cy_start, cy_end = date(2026, 1, 26), date(2026, 10, 25)
        py_start, py_end = date(2025, 1, 27), date(2025, 10, 26)
        fy_filed, cy_filed, prior_own_filed = date(2026, 2, 25), date(2026, 12, 9), date(2025, 11, 19)
        fy_year, current_year, own_year = 2026, 2027, 2026
        fy_acc, cy_acc, own_acc = "0001045810-26-000021", "0001045810-26-000101", "0001045810-25-000230"
    if current_end_override is not None:
        cy_end = current_end_override
        if cy_filed <= cy_end:
            cy_filed = current_filed_override or (cy_end + timedelta(days=10))
    if current_filed_override is not None:
        cy_filed = current_filed_override
    if prior_start_override is not None:
        py_start = prior_start_override
    if prior_end_override is not None:
        py_end = prior_end_override
    if prior_own_fy is not None:
        own_year = prior_own_fy
    if prior_own_fp is None:
        prior_own_fp = "Q3"
    fy = _obs(start=fy_start, end=fy_end, value=1000, accession=fy_acc,
              form="10-K", filed=fy_filed, cik="320193" if aapl_like else "1045810",
              fiscal_year=fy_year, fiscal_period="FY", availability=CUTOFF)
    cy = _obs(start=cy_start, end=cy_end, value=800, accession=cy_acc,
              form="10-Q", filed=cy_filed, cik="320193" if aapl_like else "1045810",
              fiscal_year=current_year, fiscal_period="Q3", availability=CUTOFF)
    py = _obs(start=py_start, end=py_end, value=700, accession=cy_acc,
              form="10-Q", filed=cy_filed, cik="320193" if aapl_like else "1045810",
              fiscal_year=current_year, fiscal_period="Q3", availability=CUTOFF)
    observations = [fy, cy, py]
    if not omit_prior_own:
        own = _obs(start=py_start, end=py_end, value=700, accession=own_acc,
                   form=prior_own_form, filed=prior_own_filed,
                   cik="320193" if aapl_like else "1045810",
                   fiscal_year=own_year if prior_own_metadata else None,
                   fiscal_period=prior_own_fp if prior_own_metadata else None,
                   availability=CUTOFF)
        observations.append(own)
    if conflicting_prior_own:
        observations.append(_obs(start=py_start, end=py_end, value=700,
                                 accession="0000320193-25-000074",
                                 form="10-Q", filed=prior_own_filed, cik="320193",
                                 fiscal_year=own_year, fiscal_period=prior_own_fp,
                                 availability=CUTOFF))
    return observations


def test_aapl_like_52_53_week_proof_composes():
    result = _run(_proof_observations(aapl_like=True))
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    assert result.composition.composition.value == pytest.approx(1100.0)
    assert result.composition.composition.fiscal_progression_proof is not None
    assert result.composition.composition.ttm_start == date(2025, 6, 29)
    assert result.composition.composition.ttm_end == date(2026, 6, 27)


def test_nvda_like_52_53_week_proof_composes():
    result = _run(_proof_observations(aapl_like=False))
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    assert result.composition.composition.value == pytest.approx(1100.0)
    assert result.composition.composition.fiscal_progression_proof is not None
    assert result.composition.composition.ttm_start == date(2025, 10, 27)
    assert result.composition.composition.ttm_end == date(2026, 10, 25)


def test_proof_missing_prior_own_filing_refuses():
    # T266: discovery now surfaces the specific proof rejection, not NO_TRIPLE.
    result = _run(_proof_observations(omit_prior_own=True))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None
    assert result.refusal_code == TtmIntegrationRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED.value


def test_proof_comparative_only_metadata_refuses():
    result = _run(_proof_observations(omit_prior_own=True))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None


def test_proof_conflicting_prior_original_refuses():
    result = _run(_proof_observations(conflicting_prior_own=True))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None


def test_proof_amended_prior_filing_refuses():
    result = _run(_proof_observations(prior_own_form="10-Q/A"))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None


def test_proof_equal_duration_different_fiscal_period_refuses():
    result = _run(_proof_observations(prior_own_fp="Q2"))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None


def test_proof_malformed_prior_metadata_refuses():
    result = _run(_proof_observations(prior_own_metadata=False))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None


def test_proof_non_consecutive_fiscal_years_refuse():
    result = _run(_proof_observations(prior_own_fy=2024))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None


def test_proof_incompatible_anchor_refuses():
    result = _run(_proof_observations(prior_start_override=date(2024, 9, 30)))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None


def test_proof_unequal_duration_refuses():
    result = _run(_proof_observations(prior_end_override=date(2025, 6, 27)))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None


def test_proof_current_endpoint_outside_verified_fy_refuses():
    result = _run(_proof_observations(current_end_override=date(2026, 9, 28)))
    assert result.status is TtmIntegrationStatus.REFUSED
    assert result.composition is None


def test_exact_endpoint_fast_path_remains_without_metadata():
    result = _run(_minimal_triple())
    assert result.status is TtmIntegrationStatus.COMPOSED
    assert result.composition is not None
    assert result.composition.composition.fiscal_progression_proof is None


class TestT266DiscoveryProofDiagnostics:
    """T266: discovery surfaces the specific proof rejection, not NO_TRIPLE.

    Isolated-helper diagnostics only; no SEC-origin authenticity is asserted.
    """

    _CUT = datetime(2027, 1, 1, tzinfo=UTC)

    def _aapl_like(self, *, own=True, extra_own=False):
        fy = _obs(start=date(2024, 9, 29), end=date(2025, 9, 27), value=1000,
                  accession="0000320193-25-000079", form="10-K", filed=date(2025, 10, 31),
                  cik="320193", fiscal_year=2025, fiscal_period="FY", availability=self._CUT)
        cy = _obs(start=date(2025, 9, 28), end=date(2026, 6, 27), value=800,
                  accession="0000320193-26-000020", form="10-Q", filed=date(2026, 7, 31),
                  cik="320193", fiscal_year=2026, fiscal_period="Q3", availability=self._CUT)
        py = _obs(start=date(2024, 9, 29), end=date(2025, 6, 28), value=700,
                  accession="0000320193-26-000020", form="10-Q", filed=date(2026, 7, 31),
                  cik="320193", fiscal_year=2026, fiscal_period="Q3", availability=self._CUT)
        obs = [fy, cy, py]
        if own:
            obs.append(_obs(start=date(2024, 9, 29), end=date(2025, 6, 28), value=700,
                            accession="0000320193-25-000073", form="10-Q",
                            filed=date(2025, 7, 31), cik="320193",
                            fiscal_year=2025, fiscal_period="Q3", availability=self._CUT))
        if extra_own:
            obs.append(_obs(start=date(2024, 9, 29), end=date(2025, 6, 28), value=700,
                            accession="0000320193-25-000074", form="10-Q",
                            filed=date(2025, 8, 1), cik="320193",
                            fiscal_year=2025, fiscal_period="Q3", availability=self._CUT))
        return obs

    def test_c_missing_own_filing_specific_reason(self):
        r = _run(self._aapl_like(own=False), cutoff=self._CUT)
        assert r.status is TtmIntegrationStatus.REFUSED
        assert r.composition is None
        assert r.refusal_code == TtmIntegrationRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED.value
        assert "own-filing" in r.refusal_reason

    def test_j_conflicting_own_accessions_refused(self):
        r = _run(self._aapl_like(extra_own=True), cutoff=self._CUT)
        assert r.status is TtmIntegrationStatus.REFUSED
        assert r.composition is None
        assert r.refusal_code == TtmIntegrationRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED.value
        assert "accession" in r.refusal_reason

    def test_valid_own_filing_composes(self):
        r = _run(self._aapl_like(), cutoff=self._CUT)
        assert r.status is TtmIntegrationStatus.COMPOSED
        assert r.composition is not None
