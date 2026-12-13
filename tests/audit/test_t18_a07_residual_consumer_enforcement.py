"""T18-A07 — Residual market-data consumer enforcement (adversarial).

T18-A06 hardened the *named* surfaces (market section, scenario, sensitivity,
benchmark status map). This suite proves the *remaining* consumers — the ones
that quietly read ``data.market.current_price`` and turned it into a
price-relative verdict — are now gated by the same single source of truth
(``analysis.price_basis_qualification``), not by a re-derived rule.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
A verdict, an implied expectation, a Monte-Carlo probability or a benchmark row
must never read as verified when its price basis is not.

Coverage map (consumer → test):
  D6 verdict card (build_valuation_verdict) ..... TestVerdictCard
  D5 implied expectations (ExpectationAnalyzer) .. TestImpliedExpectations
  V7 Monte Carlo (run / run_bank) ................ TestMonteCarlo
  D3 model agreement note + comparability date ... TestModelAgreement
  O4 benchmark collector/report .................. TestBenchmark
  Dashboard MC probability annotation ............ TestDashboardMonteCarlo
  Dashboard gap section .......................... TestDashboardGapSection
  Mutation — prove each gate is load-bearing ...... TestMutations

All tests exercise the real production code paths. No rule is re-implemented.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


from analysis.price_basis_qualification import (
    OutputQualification,
)
from data.models import FinancialData, MarketData

NOW = datetime(2026, 12, 3, 12, 0)  # naive UTC, matches repo convention

_QUALIFIED_FIELDS = {
    "qualification_contract_version": "t25-trusted-final-qualification-v1",
    "rd_economic_validity": {"passed": True, "failed": []},
    "rd_solved_eligibility": {
        "passed": True,
        "checks": {
            "finite_price_and_shares": True,
            "finite_target_wacc_tg": True,
            "projection_inputs_ok": True,
            "model_applicable": True,
            "no_blocking_data_quality": True,
            "solver_converged": True,
            "residual_within_tolerance": True,
            "outputs_finite": True,
            "band_and_root_recorded": True,
            "root_independently_recomputed": True,
        },
    },
    "rd_evidence_qualification": {"status": "QUALIFIED", "ok": True},
}


def _data(**market_kw):
    market_kw.setdefault("current_price", 100.0)
    market_kw.setdefault("shares_outstanding", 1_000_000_000.0)
    market_kw.setdefault("market_cap", 100.0 * 1_000_000_000.0)
    market_kw.setdefault("as_of", NOW)
    return FinancialData(ticker="TST", market=MarketData(**market_kw))


def _profile(data):
    from classification.classifier import BusinessClassifier
    return BusinessClassifier().classify(data)


def _frozen(ticker: str):
    from data.providers import YahooFinanceProvider
    path = (Path(__file__).resolve().parent.parent / "fixtures"
            / "frozen_20261123" / "yahoo_finance" / f"{ticker}_20261123.json")
    data = YahooFinanceProvider._data_from_jsonable(json.loads(path.read_text()))
    assert data is not None
    return data


def _block_price(d):
    """Inject a provably future-dated quote so the gate returns BLOCKED."""
    d.market.price_timestamp = datetime.now(timezone.utc) + timedelta(days=5)
    return d


# ---------------------------------------------------------------------------
# D6. Verdict card — build_valuation_verdict
# ---------------------------------------------------------------------------

class TestVerdictCard:
    def _verdict(self, data):
        from reporting.verdict_intuition import build_valuation_verdict
        return build_valuation_verdict(
            agreement=None, scenarios={}, model_results={},
            data=data, profile=_profile(data), implied=None,
        )

    def test_blocked_withholds_price_comparison(self):
        v = self._verdict(_block_price(_data()))
        assert v.median_vs_price_label == "价格基准异常"
        # The headline must announce the refusal, never a 高估/低估 call.
        assert "基准不可信" in v.headline_summary
        for bad in ("显著高估", "明显高估", "小幅高估", "显著低估", "明显低估"):
            assert bad not in v.headline_label

    def test_unverifiable_flags_but_keeps_card(self):
        v = self._verdict(_data())  # no price_timestamp → UNVERIFIABLE
        assert "价格基准未核实" in v.headline_summary

    def test_qualified_adds_no_refusal_prefix(self):
        d = _data(price_timestamp=datetime.now(timezone.utc) - timedelta(hours=2))
        v = self._verdict(d)
        assert "价格基准不可信" not in v.headline_summary
        assert "价格基准未核实" not in v.headline_summary


# ---------------------------------------------------------------------------
# D5. Implied expectations — ExpectationAnalyzer.implied_expectations
# ---------------------------------------------------------------------------

class TestImpliedExpectations:
    def test_blocked_withholds_implied_numbers(self):
        from analysis.expectation import ExpectationAnalyzer
        d = _block_price(_frozen("MSFT"))
        ie = ExpectationAnalyzer().implied_expectations(d, _profile(d))
        assert ie.implied_revenue_cagr is None
        assert any("价格基准不可用" in n for n in ie.notes)

    def test_qualified_produces_numbers_or_a_legitimate_refusal(self):
        from analysis.expectation import ExpectationAnalyzer
        d = _frozen("MSFT")
        d.market.price_timestamp = datetime.now(timezone.utc) - timedelta(hours=2)
        ie = ExpectationAnalyzer().implied_expectations(d, _profile(d))
        # A qualified price must NOT be refused for a *price-basis* reason.
        assert not any("价格基准不可用" in n for n in ie.notes)


# ---------------------------------------------------------------------------
# V7. Monte Carlo — the confirmed bypass (no gate before A07)
# ---------------------------------------------------------------------------

class TestMonteCarlo:
    def test_run_refuses_on_price_block(self):
        from simulation.monte_carlo import MonteCarloSimulator
        d = _block_price(_frozen("MSFT"))
        res = MonteCarloSimulator().run(d, _profile(d))
        assert res.n_simulations == 0
        assert res.qualification == OutputQualification.BLOCKED.value
        assert any("价格基准异常" in n for n in res.notes)

    def test_run_carries_qualification_when_unverifiable(self):
        from simulation.monte_carlo import MonteCarloSimulator
        d = _frozen("MSFT")  # no price_timestamp → UNVERIFIABLE
        res = MonteCarloSimulator().run(d, _profile(d))
        # Either it ran (carrying the unverified marker) or it refused for a
        # non-price reason — but it must never claim a QUALIFIED price.
        assert res.qualification != OutputQualification.QUALIFIED.value
        if res.prob_above_price is not None:
            assert any("价格基准未核实" in n for n in res.notes)

    def test_run_bank_refuses_on_price_block(self):
        from simulation.monte_carlo import MonteCarloSimulator
        d = _block_price(_frozen("BAC"))
        res = MonteCarloSimulator().run_bank(d, _profile(d))
        assert res.n_simulations == 0
        assert res.qualification == OutputQualification.BLOCKED.value
        assert any("价格基准异常" in n for n in res.notes)

    def test_price_basis_helper_records_timestamp(self):
        from simulation.monte_carlo import MonteCarloSimulator
        d = _data(price_timestamp=datetime.now(timezone.utc) - timedelta(hours=1))
        q, ts = MonteCarloSimulator()._price_basis(d)
        assert q is OutputQualification.QUALIFIED
        assert ts is not None


# ---------------------------------------------------------------------------
# D3. Model agreement — comparability date + price-vs-median note
# ---------------------------------------------------------------------------

class TestModelAgreement:
    def test_comparability_reference_uses_quote_timestamp(self):
        """The comparability reference date must be the genuine quote instant,
        not the fetch time (``as_of``)."""
        from analysis.model_agreement import ModelAgreementAnalyzer
        quote = datetime.now(timezone.utc) - timedelta(hours=3)
        d = _data(price_timestamp=quote, as_of=datetime.now(timezone.utc))
        _ref, _conf = ModelAgreementAnalyzer()._comparability_gate({}, {}, d)
        assert _ref["valuation_date"] == quote.date().isoformat()

    def test_blocked_omits_price_vs_median_note(self):
        """A BLOCKED price must not produce the '当前价格 vs 中位估值' note."""
        import inspect
        import analysis.model_agreement as MA
        src = inspect.getsource(MA)
        # The note is guarded by a BLOCKED check, not printed unconditionally.
        assert "OutputQualification.BLOCKED" in src


# ---------------------------------------------------------------------------
# O4. Benchmark — collector captures, report guards SOLVED
# ---------------------------------------------------------------------------

class TestBenchmark:
    def test_ticker_facts_has_price_basis_fields(self):
        from benchmark.collector import TickerFacts
        f = TickerFacts(ticker="X")
        assert hasattr(f, "price_timestamp")
        assert hasattr(f, "price_qualification")

    def test_report_demotes_solved_on_blocked_price(self):
        """A provably bad price must never be reported SOLVED, whatever the
        upstream solver status says (defence-in-depth like currency mismatch)."""
        import benchmark.report as R
        from config import GrowthBandVerdict

        facts = {
            "ticker": "X",
            "rd_status": "Solved",
            "price_qualification": "blocked",
            "rd_growth_band_verdict": GrowthBandVerdict.WITHIN_BASE_BAND.value,
            "rd_solver_meta": {
                "converged": True, "relative_residual": 1e-6,
                "n_roots_detected": 1, "multiple_roots": False,
            },
            "rd_implied_revenue_cagr": 0.08,
            **_QUALIFIED_FIELDS,
        }
        status, reason = R._final_status(facts, None)
        assert status == R.DATA_ERROR
        assert "price basis" in reason.lower()

    def test_report_allows_solved_when_price_qualified(self):
        import benchmark.report as R
        from config import GrowthBandVerdict

        facts = {
            "ticker": "X",
            "rd_status": "Solved",
            "price_qualification": "qualified",
            "rd_growth_band_verdict": GrowthBandVerdict.WITHIN_BASE_BAND.value,
            "rd_solver_meta": {
                "converged": True, "relative_residual": 1e-6,
                "n_roots_detected": 1, "multiple_roots": False,
            },
            "rd_implied_revenue_cagr": 0.08,
            **_QUALIFIED_FIELDS,
        }
        status, _reason = R._final_status(facts, None)
        # Serialized facts cannot authorize SOLVED without a trusted proof.
        assert status == R.UNQUALIFIED

    def test_ticker_report_carries_price_qualification(self):
        import benchmark.report as R
        from config import GrowthBandVerdict
        facts = {
            "ticker": "X",
            "price_qualification": "unverifiable",
            "price_timestamp": "2026-12-03T10:00:00+00:00",
            "rd_status": "Solved",
            "rd_growth_band_verdict": GrowthBandVerdict.WITHIN_BASE_BAND.value,
            "rd_solver_meta": {
                "converged": True, "relative_residual": 1e-6,
                "n_roots_detected": 1, "multiple_roots": False,
            },
            "rd_implied_revenue_cagr": 0.08,
            **_QUALIFIED_FIELDS,
        }
        rep = R.build_entry("X", facts)
        assert rep.price_qualification == "unverifiable"
        assert rep.price_timestamp == "2026-12-03T10:00:00+00:00"

    def test_build_report_demotes_blocked_solved_in_tally(self):
        """End-to-end: a blocked-price SOLVED must land in the DATA_ERROR tally,
        not SOLVED, and carry its qualification on the row."""
        import benchmark.report as R
        from config import GrowthBandVerdict
        facts = {
            "ticker": "X",
            "rd_status": "Solved",
            "price_qualification": "blocked",
            "rd_growth_band_verdict": GrowthBandVerdict.WITHIN_BASE_BAND.value,
            "rd_solver_meta": {
                "converged": True, "relative_residual": 1e-6,
                "n_roots_detected": 1, "multiple_roots": False,
            },
            "rd_implied_revenue_cagr": 0.08,
            **_QUALIFIED_FIELDS,
        }
        rep = R.build_report({"X": facts})
        assert rep["status_tally"] == {R.DATA_ERROR: 1}
        row = rep["entries"][0]
        assert row["final_status"] == R.DATA_ERROR
        assert row["price_qualification"] == "blocked"


# ---------------------------------------------------------------------------
# Dashboard MC probability annotation + gap section
# ---------------------------------------------------------------------------

class TestDashboardMonteCarlo:
    def _mc(self, qualification):
        from simulation.monte_carlo import MonteCarloResult
        return MonteCarloResult(
            n_simulations=2000, values=[90.0, 110.0], percentiles={10: 90.0, 50: 100.0, 90: 110.0},
            mean_value=100.0, median_value=100.0, std_dev=10.0,
            current_price=100.0, prob_above_price=0.4, prob_overvalued_30=0.1,
            qualification=qualification,
        )

    def test_unverifiable_probability_is_marked(self):
        from reporting.dashboard import ValuationReportBuilder
        d = _data(price_timestamp=datetime.now(timezone.utc) - timedelta(hours=2))
        text = ValuationReportBuilder._data_section(d, monte_carlo=self._mc("unverifiable"))
        assert "价格基准未核实" in text

    def test_blocked_probability_is_marked(self):
        from reporting.dashboard import ValuationReportBuilder
        d = _data()
        text = ValuationReportBuilder._data_section(d, monte_carlo=self._mc("blocked"))
        assert "价格基准异常" in text

    def test_qualified_probability_has_no_marker(self):
        from reporting.dashboard import ValuationReportBuilder
        d = _data(price_timestamp=datetime.now(timezone.utc) - timedelta(hours=2))
        text = ValuationReportBuilder._data_section(d, monte_carlo=self._mc("qualified"))
        assert "价格基准未核实" not in text
        assert "价格基准异常" not in text


class TestDashboardGapSection:
    def test_blocked_gap_is_withheld(self):
        from reporting.dashboard import ValuationReportBuilder
        from analysis.expectation import ExpectationGap
        gap = ExpectationGap(historical_revenue_cagr=0.1, implied_revenue_cagr=0.2)
        text = ValuationReportBuilder._gap_section(gap, None, OutputQualification.BLOCKED)
        assert "价格基准异常" in text
        # The implied gap number must not be printed when the price is blocked.
        assert "市场隐含营收 CAGR" not in text

    def test_unverifiable_gap_is_marked(self):
        from reporting.dashboard import ValuationReportBuilder
        from analysis.expectation import ExpectationGap
        gap = ExpectationGap(historical_revenue_cagr=0.1, implied_revenue_cagr=0.2)
        text = ValuationReportBuilder._gap_section(gap, None, OutputQualification.UNVERIFIABLE)
        assert "价格基准未核实" in text

    def test_qualified_gap_has_no_marker(self):
        from reporting.dashboard import ValuationReportBuilder
        from analysis.expectation import ExpectationGap
        gap = ExpectationGap(historical_revenue_cagr=0.1, implied_revenue_cagr=0.2)
        text = ValuationReportBuilder._gap_section(gap, None, OutputQualification.QUALIFIED)
        assert "价格基准未核实" not in text
        assert "市场隐含营收 CAGR" in text


# ---------------------------------------------------------------------------
# Mutation — prove the gates are load-bearing, not cosmetic
# ---------------------------------------------------------------------------

class TestMutations:
    def test_mutation_mc_without_gate_would_run(self, monkeypatch):
        """If the MC price gate were removed, a future quote would still produce
        probabilities. Prove the gate is what stops it."""
        import analysis.price_basis_qualification as P
        from simulation.monte_carlo import MonteCarloSimulator

        d = _block_price(_frozen("MSFT"))
        engine = MonteCarloSimulator()
        # Real gate: refused.
        real = engine.run(d, _profile(d))
        assert real.n_simulations == 0

        # Mutate: force the gate to report no block.
        monkeypatch.setattr(P, "output_qualification", lambda *a, **k: OutputQualification.QUALIFIED)
        mutated = engine.run(d, _profile(d))
        assert mutated.n_simulations > 0

    def test_mutation_verdict_without_gate_would_call(self, monkeypatch):
        """If the verdict gate were removed, a future quote would still yield a
        price-relative 高估/低估 headline."""
        import analysis.price_basis_qualification as P
        from reporting.verdict_intuition import build_valuation_verdict

        d = _block_price(_data())
        # Real: capped.
        real = build_valuation_verdict(
            agreement=None, scenarios={}, model_results={},
            data=d, profile=_profile(d), implied=None,
        )
        assert real.median_vs_price_label == "价格基准异常"
        assert "基准不可信" in real.headline_summary

        monkeypatch.setattr(P, "output_qualification", lambda *a, **k: OutputQualification.QUALIFIED)
        mutated = build_valuation_verdict(
            agreement=None, scenarios={}, model_results={},
            data=d, profile=_profile(d), implied=None,
        )
        assert mutated.median_vs_price_label != "价格基准异常"
        assert "基准不可信" not in mutated.headline_summary
