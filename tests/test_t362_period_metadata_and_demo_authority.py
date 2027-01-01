"""T362 — F-3 (unreadable newer period metadata) and F-4 (demo authority).

T361 reproduced two false-SOLVED paths that survived T360:

* **F-3** — a newer row carrying consumed quarterly values was excluded from
  the stale-window analysis whenever its ``period_type`` was not the exact
  string ``"quarterly"`` (``"Q"``, ``"annual"``, ``"3M"``, missing, garbage),
  so an old TTM window stayed eligible. The TTM's own ``period_end`` label
  could also override the window the source rows actually support.
* **F-4** — a demo/synthetic record reached ``SolverStatus.SOLVED``: the
  eligibility gate accepted "unknown construction provenance" behind a caller
  boolean (``allow_unknown_ttm_provenance``) whose value was serialised as
  ``unknown_provenance_allowed`` and trusted by the final qualification gate.

Every assertion below runs the production functions (the model, the clause
evaluator, the window audit and the final gate). Source-string searches appear
only where the *absence* of an identifier is the property under test.
"""

from __future__ import annotations

import asyncio
import copy
from datetime import datetime

import pytest

from classification.classifier import BusinessClassifier
from config import DataSource, SolverStatus
from data import DataValidator, FinancialNormalizer, SyntheticDataProvider
from data.models import FinancialStatement
from data.ttm_integrity import (
    ANNUAL_PERIOD_TYPES,
    QUARTERLY_PERIOD_TYPES,
    check_production_ttm,
    classify_period_type,
)
from models.reverse_dcf import ReverseDCFModel
from models.solved_eligibility import check_solved_eligibility

QUOTE_INSTANT = datetime(2027, 1, 1)
QUARTER_ENDS = ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")
NEXT_QUARTER = "2026-12-31"
_SUMMED = (
    "revenue", "gross_profit", "operating_income", "ebit", "ebitda", "net_income",
    "depreciation_amortization", "capex", "operating_cash_flow", "free_cash_flow",
    "interest_expense", "income_tax", "stock_based_compensation",
)


# ---------------------------------------------------------------------------
# Fixtures: a production-shaped record that really does solve
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def base_data():
    raw = SyntheticDataProvider().get_financial_data("AAPL")
    data = FinancialNormalizer.normalize_all(raw)
    DataValidator().validate(data)
    return data


@pytest.fixture(scope="module")
def profile(base_data):
    return BusinessClassifier().classify(base_data)


def _quarter(end, ttm, *, scale=0.25, period_type="quarterly"):
    stmt = FinancialStatement(
        period_end=end, period_type=period_type, currency=ttm.currency,
        shares_outstanding=ttm.shares_outstanding,
    )
    for name in _SUMMED:
        value = getattr(ttm, name, None)
        setattr(stmt, name, None if value is None else float(value) * scale)
    return stmt


def _production(data, ends=QUARTER_ENDS):
    """A record the production path can accept: declared source + real quarters."""
    d = copy.deepcopy(data)
    d.source = DataSource.YAHOO_FINANCE
    d.market.price_timestamp = QUOTE_INSTANT
    for stmt in d.annual_income:
        stmt.period_end = ends[-1]
    quarters = [_quarter(end, d.ttm) for end in ends]
    d.quarterly_income = quarters
    rebuilt = FinancialNormalizer.compute_ttm_from_quarters(quarters)
    assert rebuilt is not None
    d.ttm = rebuilt
    return d


def _run(data, profile):
    return ReverseDCFModel().calculate(data, profile)


def _eligibility(result):
    return result.breakdown.get("solved_eligibility") or {}


def _window(result):
    return result.breakdown["data_authenticity"]["ttm_window"]


# ---------------------------------------------------------------------------
# F-3: the accepted period-type vocabulary is explicit
# ---------------------------------------------------------------------------
class TestPeriodTypeVocabulary:
    def test_quarterly_spellings_are_accepted(self):
        for value in ("quarterly", "quarter", "Q", "q", "3M", " QUARTERLY "):
            assert classify_period_type(value) == "quarterly", value

    def test_annual_spellings_are_not_quarters(self):
        for value in ("annual", "Annual", "FY", "year", "12M"):
            assert classify_period_type(value) == "annual", value

    def test_unreadable_labels_are_unknown_not_quarterly(self):
        for value in (None, "", "   ", "weird", "TTM", "instant", "4M", "QTR-2026"):
            assert classify_period_type(value) == "unknown", value

    def test_the_two_sets_do_not_overlap(self):
        assert not (QUARTERLY_PERIOD_TYPES & ANNUAL_PERIOD_TYPES)

    def test_production_snapshot_uses_the_canonical_value(self):
        # The vocabulary must contain what real inputs carry, otherwise the
        # classification above would refuse production data.
        assert "quarterly" in QUARTERLY_PERIOD_TYPES
        assert "annual" in ANNUAL_PERIOD_TYPES


# ---------------------------------------------------------------------------
# F-3: a newer consumed row blocks SOLVED whatever its label says
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "period_type",
    ["Q", "annual", "3M", None, "", "weird", "TTM", "quarterly"],
)
def test_newer_consumed_row_blocks_solved(base_data, profile, period_type):
    """T361's exact bypass: every label must fail closed, none may pass."""
    d = _production(base_data)
    newer = _quarter(NEXT_QUARTER, d.ttm, scale=0.25, period_type=period_type)
    d.quarterly_income = list(d.quarterly_income) + [newer]

    result = _run(d, profile)

    assert result.status is not SolverStatus.SOLVED
    assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
    assert _eligibility(result)["checks"]["ttm_window_integrity"] is False
    codes = _window(result)["blocking_codes"]
    assert codes, "a newer consumed row must leave a named blocking finding"
    assert (
        "TTM_STALE_WINDOW" in codes
        or "TTM_PERIOD_METADATA_AMBIGUOUS" in codes
        or "MIXED_PERIOD_TYPES" in codes
    )


def test_quarterly_label_reports_the_skipped_quarter(base_data):
    """A readable quarterly label keeps the precise diagnosis (stale window)."""
    d = _production(base_data)
    d.quarterly_income = list(d.quarterly_income) + [
        _quarter(NEXT_QUARTER, d.ttm, period_type="quarterly")
    ]

    report = check_production_ttm(d, d.ttm)

    assert report["usable"] is False
    assert report["omitted_quarters"] == [NEXT_QUARTER]
    assert report["ambiguous_period_rows"] == []
    assert "TTM_STALE_WINDOW" in report["blocking_codes"]


@pytest.mark.parametrize("period_type", ["annual", None, "weird"])
def test_unreadable_label_is_reported_as_ambiguous(base_data, period_type):
    """The row is not silently dropped: it is named as unreadable metadata."""
    d = _production(base_data)
    d.quarterly_income = list(d.quarterly_income) + [
        _quarter(NEXT_QUARTER, d.ttm, period_type=period_type)
    ]

    report = check_production_ttm(d, d.ttm)

    assert report["usable"] is False
    assert [row["period_end"] for row in report["ambiguous_period_rows"]] == [
        NEXT_QUARTER
    ]
    assert report["lags_latest_quarter"] is True
    assert "TTM_PERIOD_METADATA_AMBIGUOUS" in report["blocking_codes"]


def test_mixed_period_types_in_the_window_are_blocking(base_data, profile):
    """A window mixing spellings cannot be summed with confidence."""
    d = _production(base_data)
    d.quarterly_income[1].period_type = "Q"

    result = _run(d, profile)

    assert "MIXED_PERIOD_TYPES" in _window(result)["blocking_codes"]
    assert result.status is not SolverStatus.SOLVED


# ---------------------------------------------------------------------------
# F-3: the TTM label cannot overrule the audited window
# ---------------------------------------------------------------------------
def test_forged_ttm_label_cannot_extend_the_window(base_data, profile):
    """A label claiming a period the rows do not contain is a contradiction."""
    d = _production(base_data)
    d.ttm.period_end = "TTM(2027-03-31)"  # later than every audited row

    result = _run(d, profile)

    assert result.status is not SolverStatus.SOLVED
    window = _window(result)
    assert window["label_contradicts_window"] is True
    assert window["window_end"] == QUARTER_ENDS[-1]
    assert window["audited_window_end"] == QUARTER_ENDS[-1]
    assert "TTM_PERIOD_LABEL_CONTRADICTS_WINDOW" in window["blocking_codes"]


def test_forged_label_cannot_hide_a_skipped_quarter(base_data, profile):
    """Relabelling the TTM forward does not make an omitted quarter disappear."""
    d = _production(base_data)
    # A distinct quarter (as a real one would be), so the carried TTM no longer
    # equals the sum of the newest four rows.
    d.quarterly_income = list(d.quarterly_income) + [
        _quarter(NEXT_QUARTER, d.ttm, scale=0.31, period_type="quarterly")
    ]
    d.ttm.period_end = f"TTM({NEXT_QUARTER})"  # claims the row it never summed

    result = _run(d, profile)

    assert result.status is not SolverStatus.SOLVED
    # Either the value no longer recomputes (construction unproven) or the
    # label contradicts the audited window; both are refusals.
    assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False or (
        _window(result)["label_contradicts_window"] is True
    )


# ---------------------------------------------------------------------------
# F-3 positive controls
# ---------------------------------------------------------------------------
def test_clean_four_quarter_window_still_solves(base_data, profile):
    result = _run(_production(base_data), profile)

    assert result.status is SolverStatus.SOLVED
    window = _window(result)
    assert window["blocking_codes"] == []
    assert window["omitted_quarters"] == []
    assert window["ambiguous_period_rows"] == []
    assert window["label_contradicts_window"] is False


def test_newer_row_without_consumed_values_is_disclosed_not_blocking(base_data, profile):
    """An empty newer row is unavailable input, not a skipped statement."""
    d = _production(base_data)
    placeholder = FinancialStatement(
        period_end=NEXT_QUARTER, period_type="quarterly",
        currency=d.ttm.currency,
    )
    d.quarterly_income = list(d.quarterly_income) + [placeholder]

    result = _run(d, profile)

    assert result.status is SolverStatus.SOLVED
    report = check_production_ttm(d, d.ttm)
    assert report["unavailable_quarters"] == [NEXT_QUARTER]
    assert report["omitted_quarters"] == []


def test_52_53_week_fiscal_calendar_is_supported(base_data, profile):
    """A retail-style calendar (period ends a few days off quarter) still solves."""
    d = _production(base_data)
    ends = ("2026-01-03", "2026-04-04", "2026-07-04", "2026-10-03")
    quarters = [_quarter(end, d.ttm) for end in ends]
    d.quarterly_income = quarters
    d.ttm = FinancialNormalizer.compute_ttm_from_quarters(quarters)
    for stmt in d.annual_income:
        stmt.period_end = ends[-1]

    result = _run(d, profile)

    assert result.status is SolverStatus.SOLVED
    assert _window(result)["blocking_codes"] == []


# ---------------------------------------------------------------------------
# F-4: demo / synthetic input can never be a production solve
# ---------------------------------------------------------------------------
class TestDemoInputHasNoAuthority:
    def test_synthetic_provider_cannot_solve(self, base_data, profile):
        raw = SyntheticDataProvider().get_financial_data("AAPL")
        data = FinancialNormalizer.normalize_all(raw)
        DataValidator().validate(data)

        result = ReverseDCFModel().calculate(data, profile)

        assert result.status is SolverStatus.APPROXIMATE
        assert _eligibility(result)["evidence"]["demo_input"] is True
        assert any("演示" in note or "demo" in note.lower() for note in result.notes)

    def test_synthetic_fallback_ticker_cannot_solve(self, base_data, profile):
        raw = SyntheticDataProvider().get_financial_data(
            "ZZZZ", allow_unknown_ticker=True
        )
        data = FinancialNormalizer.normalize_all(raw)
        DataValidator().validate(data)

        result = ReverseDCFModel().calculate(data, profile)

        assert result.status is not SolverStatus.SOLVED

    def test_synthetic_data_with_a_production_label_cannot_solve(self, base_data, profile):
        """Clearing the demo label buys nothing: the data itself proves nothing."""
        data = copy.deepcopy(base_data)
        data.source = DataSource.YAHOO_FINANCE

        result = _run(data, profile)

        assert result.status is not SolverStatus.SOLVED
        assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False

    def test_demo_label_on_a_production_record_only_demotes(self, base_data, profile):
        """The demo flag is a refusal signal: it can remove a solve, never add one."""
        d = _production(base_data)
        d.source = DataSource.SYNTHETIC

        result = _run(d, profile)

        assert result.status is SolverStatus.APPROXIMATE
        assert result.status is not SolverStatus.SOLVED

    def test_provider_synthetic_fallback_cannot_solve(self, base_data, profile, monkeypatch):
        """The earliest production boundary: Yahoo failing over to a fixture.

        ``YAHOO_ALLOW_SYNTHETIC_FALLBACK`` is the path a real run takes when the
        vendor is down. The record it returns must carry the demo marker from the
        provider itself - not from anything a caller supplies - and it must not
        reach SOLVED.
        """
        from data.providers import YahooFinanceProvider

        provider = YahooFinanceProvider(use_fallback=True, cache_enabled=False)

        def _vendor_down(ticker):
            raise RuntimeError("vendor unavailable")

        monkeypatch.setattr(provider, "_get_financial_data_sync", _vendor_down)
        data = asyncio.run(provider.get_financial_data("AAPL"))

        assert data.source is DataSource.SYNTHETIC
        assert any("SYNTHETIC" in note for note in data.notes)

        result = ReverseDCFModel().calculate(data, profile)

        assert result.status is not SolverStatus.SOLVED
        assert _eligibility(result)["evidence"]["demo_input"] is True


# ---------------------------------------------------------------------------
# F-4: no caller boolean can authorise unknown provenance
# ---------------------------------------------------------------------------
class TestNoBooleanBypass:
    def test_public_boolean_bypass_is_gone(self):
        with pytest.raises(TypeError):
            check_solved_eligibility(  # type: ignore[call-arg]
                price=1.0, shares=1.0, target_ev=1.0, wacc=0.09,
                terminal_growth=0.02, solver_meta={}, implied_revenue_cagr=0.1,
                value_per_share=1.0, growth_band_verdict=None,
                allow_unknown_ttm_provenance=True,
            )

    def test_unknown_provenance_is_refused_without_a_flag(self):
        result = check_solved_eligibility(
            price=100.0, shares=1_000.0, target_ev=100_000.0, wacc=0.09,
            terminal_growth=0.02,
            solver_meta={"converged": True, "relative_residual": 0.0},
            implied_revenue_cagr=0.05, value_per_share=100.0,
            growth_band_verdict=None,
            recompute_ev=lambda g: 100_000.0,
            ttm_provenance={"kind": "unknown"},
            ttm_integrity={"quarters_available": 0},
            share_count_audit={"verified": True},
        )

        assert result.checks["ttm_construction_genuine"] is False
        assert result.ok is False

    def test_clause15_refuses_ambiguous_rows_even_when_the_window_is_usable(self):
        """Belt and braces: the clause itself refuses, not only the window audit."""
        result = check_solved_eligibility(
            price=100.0, shares=1_000.0, target_ev=100_000.0, wacc=0.09,
            terminal_growth=0.02,
            solver_meta={"converged": True, "relative_residual": 0.0},
            implied_revenue_cagr=0.05, value_per_share=100.0,
            growth_band_verdict=None,
            recompute_ev=lambda g: 100_000.0,
            ttm_provenance={
                "kind": "quarterly_sum",
                "verified_against_quarters": True,
            },
            ttm_integrity={
                "quarters_available": 4,
                "usable": True,
                "ambiguous_period_rows": [
                    {"period_end": NEXT_QUARTER, "period_type": "annual"}
                ],
            },
            share_count_audit={"verified": True},
        )

        assert result.checks["ttm_window_integrity"] is False
        assert result.ok is False

    def test_quarterly_construction_without_arithmetic_is_refused(self):
        result = check_solved_eligibility(
            price=100.0, shares=1_000.0, target_ev=100_000.0, wacc=0.09,
            terminal_growth=0.02,
            solver_meta={"converged": True, "relative_residual": 0.0},
            implied_revenue_cagr=0.05, value_per_share=100.0,
            growth_band_verdict=None,
            recompute_ev=lambda g: 100_000.0,
            ttm_provenance={"kind": "quarterly_sum", "verified_against_quarters": None},
            ttm_integrity={"quarters_available": 4, "usable": True},
            share_count_audit={"verified": True},
        )

        assert result.checks["ttm_construction_genuine"] is False


# ---------------------------------------------------------------------------
# F-4: the final qualification gate re-derives the verdict from evidence
# ---------------------------------------------------------------------------
def _gate(evidence):
    from analysis.final_qualification import _authenticity_evidence_problem

    return _authenticity_evidence_problem({"evidence": evidence})


def _genuine_evidence(**overrides):
    evidence = {
        "demo_input": False,
        "ttm_provenance": {
            "kind": "quarterly_sum",
            "verified_against_quarters": True,
            "annual_evidence": [],
            "imputed_fields": [],
            "window_end": QUARTER_ENDS[-1],
        },
        "ttm_window": {
            "quarters_available": 4,
            "window_end": QUARTER_ENDS[-1],
            "audited_window_end": QUARTER_ENDS[-1],
            "label_contradicts_window": False,
            "omitted_quarters": [],
            "ambiguous_period_rows": [],
            "blocking_codes": [],
        },
        "ttm_recompute": {"matches": True, "window_end": QUARTER_ENDS[-1]},
        "share_count": {"verified": True},
    }
    evidence.update(overrides)
    return evidence


class TestFinalGateRejectsUnprovenAuthority:
    def test_genuine_quarterly_evidence_passes(self):
        assert _gate(_genuine_evidence()) is None

    def test_demo_input_is_refused(self):
        problem = _gate(_genuine_evidence(demo_input=True))

        assert problem is not None and problem[0] == "DEMO_INPUT_NOT_QUALIFIABLE"

    def test_unknown_kind_with_the_old_boolean_is_refused(self):
        evidence = _genuine_evidence()
        evidence["ttm_provenance"] = {
            "kind": "unknown",
            "unknown_provenance_allowed": True,
            "annual_evidence": [],
        }

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_EVIDENCE_CONTRADICTED"

    def test_unknown_kind_with_annual_evidence_is_refused(self):
        evidence = _genuine_evidence()
        evidence["ttm_provenance"] = {
            "kind": "unknown",
            "annual_evidence": ["approx_period_end"],
        }

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_EVIDENCE_CONTRADICTED"

    def test_quarterly_sum_with_annual_evidence_is_refused(self):
        evidence = _genuine_evidence()
        evidence["ttm_provenance"] = {
            "kind": "quarterly_sum",
            "verified_against_quarters": True,
            "annual_evidence": ["derivation_method:TTM_FROM_LATEST_ANNUAL"],
        }

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_EVIDENCE_CONTRADICTED"

    def test_quarterly_sum_without_recompute_is_refused(self):
        evidence = _genuine_evidence()
        evidence["ttm_recompute"] = {"matches": False}

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_EVIDENCE_CONTRADICTED"

    def test_missing_evidence_block_is_refused(self):
        from analysis.final_qualification import _authenticity_evidence_problem

        assert _authenticity_evidence_problem({})[0] == "TTM_EVIDENCE_MISSING"

    def test_unverified_share_count_is_refused(self):
        problem = _gate(_genuine_evidence(share_count={"verified": None}))

        assert problem is not None and problem[0] == "SHARE_COUNT_EVIDENCE_CONTRADICTED"

    @pytest.mark.parametrize("bad", ["quarterly_sum", ["kind"], 42, None])
    def test_malformed_evidence_block_fails_closed(self, bad):
        """A non-mapping evidence block is missing evidence, not a pass."""
        from analysis.final_qualification import _authenticity_evidence_problem

        problem = _authenticity_evidence_problem({"evidence": bad})

        assert problem is not None and problem[0] == "TTM_EVIDENCE_MISSING"

    @pytest.mark.parametrize("bad", ["quarterly_sum", ["kind"], 7])
    def test_malformed_provenance_block_fails_closed(self, bad):
        evidence = _genuine_evidence()
        evidence["ttm_provenance"] = bad

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_EVIDENCE_MISSING"

    def test_a_production_looking_source_claim_confers_no_authority(self):
        """``source="yahoo"`` plus the old boolean still cannot authorise.

        The gate reads provenance structure, never a label: a serialized record
        that says it came from Yahoo, allows unknown provenance and admits it
        does not know how the TTM was built is refused.
        """
        evidence = _genuine_evidence()
        evidence["source"] = "yahoo"
        evidence["ttm_provenance"] = {
            "kind": "unknown",
            "source": "yahoo",
            "unknown_provenance_allowed": True,
            "annual_evidence": [],
        }

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_EVIDENCE_CONTRADICTED"

    def test_ambiguous_newer_row_is_refused(self):
        evidence = _genuine_evidence()
        evidence["ttm_window"] = {
            **evidence["ttm_window"],
            "ambiguous_period_rows": [{"period_end": NEXT_QUARTER,
                                       "period_type": "annual",
                                       "classification": "annual"}],
        }

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_PERIOD_METADATA_AMBIGUOUS"

    def test_label_contradiction_is_refused(self):
        evidence = _genuine_evidence()
        evidence["ttm_window"] = {
            **evidence["ttm_window"],
            "label_contradicts_window": True,
        }

        problem = _gate(evidence)

        assert problem is not None and (
            problem[0] == "TTM_PERIOD_LABEL_CONTRADICTS_WINDOW"
        )


# ---------------------------------------------------------------------------
# End-to-end: the model's own serialized evidence passes the final gate
# ---------------------------------------------------------------------------
def test_production_solve_serialises_evidence_the_gate_accepts(base_data, profile):
    result = _run(_production(base_data), profile)

    assert result.status is SolverStatus.SOLVED
    evidence = _eligibility(result)["evidence"]
    assert evidence["demo_input"] is False
    assert evidence["ttm_provenance"]["kind"] == "quarterly_sum"
    assert evidence["ttm_provenance"]["verified_against_quarters"] is True
    assert _gate(evidence) is None


def test_synthetic_serialised_evidence_is_refused_by_the_gate(base_data, profile):
    raw = SyntheticDataProvider().get_financial_data("AAPL")
    data = FinancialNormalizer.normalize_all(raw)
    DataValidator().validate(data)
    result = ReverseDCFModel().calculate(data, profile)

    evidence = _eligibility(result)["evidence"]

    assert evidence["demo_input"] is True
    assert _gate(evidence)[0] == "DEMO_INPUT_NOT_QUALIFIABLE"
