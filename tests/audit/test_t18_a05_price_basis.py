"""T18-A05 — Universal enforcement & price-basis qualification (adversarial).

These tests exercise the *real* gate and the *real* ``run`` path, not a
re-implementation. They pin:

* price-basis temporal rules (future / stale price, future share count);
* that absence of a market / timestamp is recorded but non-blocking (a live
  quote is legitimately timestamp-less, and a non-price model is untouched);
* that the gate only ever withholds a per-share figure — it never assigns SOLVED;
* that SOLVED isolation holds: qualification and price-basis are preconditions,
  and an infeasible-but-in-basis snapshot is still NO_SOLUTION_IN_RANGE;
* that the D1 evidence-availability marker is explicit and does not change status.

The gate is deliberately narrow: currency (price vs cash-flow) and mixed-currency
are covered by the T16-03/T17 guard and are NOT re-tested here.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from analysis.price_basis_qualification import (
    PriceBasisReason,
    PriceBasisStatus,
    assess_price_basis,
)
from config import SolverStatus
from data.models import FinancialData, FinancialStatement, MarketData

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def _data(**market_kw):
    market_kw.setdefault("current_price", 100.0)
    market_kw.setdefault("shares_outstanding", 1_000_000_000.0)
    market_kw.setdefault("as_of", NOW)
    return FinancialData(ticker="TST", market=MarketData(**market_kw))


# ---------------------------------------------------------------------------
# A. Price-basis assessment — price as-of integrity
# ---------------------------------------------------------------------------

class TestPriceAsOf:
    def test_live_quote_without_timestamp_is_unverifiable_not_blocking(self):
        """A live quote carries no quote time here; absence is recorded, not blocked."""
        a = assess_price_basis(_data(), valuation_cutoff=NOW)
        assert a.status is PriceBasisStatus.UNVERIFIABLE
        assert a.reason_code is PriceBasisReason.PRICE_TIMESTAMP_MISSING
        assert a.blocks_per_share is False

    def test_future_price_is_blocked(self):
        d = _data()
        d.market.price_timestamp = NOW + timedelta(days=3)
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.status is PriceBasisStatus.PRICE_FUTURE
        assert a.reason_code is PriceBasisReason.PRICE_AFTER_CUTOFF
        assert a.blocks_per_share is True

    def test_price_just_inside_future_tolerance_is_not_blocked(self):
        d = _data()
        d.market.price_timestamp = NOW + timedelta(minutes=30)  # < 1h tolerance
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.blocks_per_share is False

    def test_stale_price_is_blocked(self):
        d = _data()
        d.market.price_timestamp = NOW - timedelta(days=30)
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.status is PriceBasisStatus.PRICE_STALE
        assert a.reason_code is PriceBasisReason.PRICE_BEFORE_STALE_WINDOW
        assert a.blocks_per_share is True

    def test_fresh_price_within_window_is_consistent(self):
        d = _data()
        d.market.price_timestamp = NOW - timedelta(hours=2)
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.status is PriceBasisStatus.CONSISTENT
        assert a.blocks_per_share is False

    def test_no_cutoff_means_no_temporal_claim_is_made(self):
        """Live path: with no cutoff, a genuine timestamp is not judged future/stale."""
        d = _data()
        d.market.price_timestamp = NOW - timedelta(days=400)
        a = assess_price_basis(d)  # no cutoff
        assert a.blocks_per_share is False


# ---------------------------------------------------------------------------
# B. Share-count integrity — future shares
# ---------------------------------------------------------------------------

class TestShareCount:
    def test_future_share_count_is_blocked(self):
        d = _data()
        d.market.sec_shares_period_end = (NOW + timedelta(days=10)).date().isoformat()
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.status is PriceBasisStatus.SHARE_FUTURE
        assert a.reason_code is PriceBasisReason.SHARE_AFTER_CUTOFF
        assert a.blocks_per_share is True

    def test_past_share_count_is_not_a_future_violation(self):
        d = _data()
        d.market.sec_shares_period_end = (NOW - timedelta(days=90)).date().isoformat()
        d.market.price_timestamp = NOW - timedelta(hours=1)
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.status is PriceBasisStatus.CONSISTENT
        assert a.blocks_per_share is False


# ---------------------------------------------------------------------------
# C. Absence is non-blocking (never relabel a non-price / missing-input model)
# ---------------------------------------------------------------------------

class TestAbsence:
    def test_no_market_snapshot_is_non_blocking(self):
        class D:
            pass

        a = assess_price_basis(D(), valuation_cutoff=NOW)
        assert a.blocks_per_share is False

    def test_missing_price_is_non_blocking(self):
        d = _data(current_price=None)
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.blocks_per_share is False
        assert a.reason_code is PriceBasisReason.PRICE_OR_SHARES_INVALID

    def test_non_finite_price_is_non_blocking_here(self):
        d = _data(current_price=float("nan"))
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.blocks_per_share is False


# ---------------------------------------------------------------------------
# D. The gate withholds a value but never assigns SOLVED; SOLVED isolation
# ---------------------------------------------------------------------------

class _StubModel:
    """Minimal ValuationModel that always 'solves' to a fixed per-share value."""

    def _make(self):
        from config import ModelName
        from models.base import ValuationModel, ValuationResult

        class Stub(ValuationModel):
            NAME = ModelName.DCF

            def applicability_check(self, data, profile):
                return True, []

            def calculate(self, data, profile, **kwargs):
                return ValuationResult(
                    model_name="Stub",
                    status=SolverStatus.SOLVED,
                    value_per_share=123.45,
                )

        return Stub()

    def run(self, data):
        return self._make().run(data, object())


def test_gate_withholds_value_on_future_price_and_never_solves():
    d = _data()
    # ``run()`` defaults the cutoff to the real clock, so anchor to it.
    d.market.price_timestamp = datetime.now(timezone.utc) + timedelta(days=3)
    r = _StubModel().run(d)
    assert r.status is SolverStatus.PRICE_BASIS_UNVERIFIED
    assert r.value_per_share is None
    assert r.is_price_basis_blocked
    assert (r.price_basis or {}).get("blocks_per_share") is True


def test_gate_does_not_touch_a_valid_live_result():
    r = _StubModel().run(_data())  # no quote timestamp -> non-blocking
    assert r.status is SolverStatus.SOLVED
    assert r.value_per_share == 123.45
    # The assessment is still attached for audit.
    assert r.price_basis is not None
    assert r.price_basis.get("gate_status") == PriceBasisStatus.UNVERIFIABLE.value


def test_gate_never_upgrades_a_declined_result():
    """A model that declined must not be relabelled by the gate."""
    from config import ModelName
    from models.base import ValuationModel, ValuationResult

    class Decliner(ValuationModel):
        NAME = ModelName.DCF

        def applicability_check(self, data, profile):
            return True, []

        def calculate(self, data, profile, **kwargs):
            return ValuationResult(
                model_name="Decliner",
                status=SolverStatus.NO_SOLUTION_IN_RANGE,
                value_per_share=None,
            )

    d = _data()
    d.market.price_timestamp = datetime.now(timezone.utc) + timedelta(days=3)  # would block if there were a value
    r = Decliner().run(d, object())
    assert r.status is SolverStatus.NO_SOLUTION_IN_RANGE


# ---------------------------------------------------------------------------
# E. D1 — evidence-availability marker is explicit and status-neutral
# ---------------------------------------------------------------------------

class TestEvidenceMarker:
    def test_solved_without_context_records_unavailable(self):
        from classification.ml_classifier import MLHybridClassifier
        from data import DataValidator, FinancialNormalizer, SyntheticDataProvider
        from models.reverse_dcf import ReverseDCFModel

        data = SyntheticDataProvider().get_financial_data("AAPL")
        data = FinancialNormalizer.normalize_all(data)
        data = DataValidator.validate(data)
        prof = MLHybridClassifier().classify(data)
        r = ReverseDCFModel().run(data, prof)
        if r.status is SolverStatus.SOLVED or r.status is SolverStatus.APPROXIMATE:
            eq = r.breakdown.get("evidence_qualification") or {}
            assert eq.get("status") == "UNAVAILABLE_NO_EVIDENCE"
        # The marker never changes the status: it is a precondition note, not an
        # outcome. (Status is whatever the solver/math decided.)
        assert r.status is not SolverStatus.PRICE_BASIS_UNVERIFIED


# ---------------------------------------------------------------------------
# F. Determinism — repeated assessment is stable
# ---------------------------------------------------------------------------

def test_assessment_is_deterministic():
    d = _data()
    d.market.price_timestamp = NOW - timedelta(days=30)
    runs = [assess_price_basis(d, valuation_cutoff=NOW).describe() for _ in range(5)]
    assert all(r == runs[0] for r in runs)


# ---------------------------------------------------------------------------
# G. Universal enforcement — scenario & sensitivity paths (which call
#    ``.calculate()`` directly and therefore bypass ``run``)
# ---------------------------------------------------------------------------

class TestScenarioSensitivityEnforcement:
    def test_scenario_gate_results_withholds_on_future_price(self):
        from analysis.scenario import ScenarioAnalyzer, ScenarioValuation

        d = _data()
        d.market.price_timestamp = datetime.now(timezone.utc) + timedelta(days=3)
        results = {
            "bear": ScenarioValuation("bear", 50.0, 0.09, 0.02),
            "base": ScenarioValuation("base", 100.0, 0.08, 0.025),
            "bull": ScenarioValuation("bull", 150.0, 0.07, 0.03),
        }
        out = ScenarioAnalyzer()._gate_results(d, results)
        for sv in out.values():
            assert sv.value_per_share is None
            assert sv.blocked is True
            assert (sv.price_basis or {}).get("blocks_per_share") is True

    def test_scenario_gate_results_keeps_values_when_basis_is_live(self):
        from analysis.scenario import ScenarioAnalyzer, ScenarioValuation

        d = _data()  # no quote timestamp -> non-blocking
        results = {"base": ScenarioValuation("base", 100.0, 0.08, 0.025)}
        out = ScenarioAnalyzer()._gate_results(d, results)
        assert out["base"].value_per_share == 100.0
        assert out["base"].blocked is False

    def test_sensitivity_matrix_withheld_on_future_price(self):
        from analysis.sensitivity import SensitivityAnalyzer

        d = _data()
        d.market.price_timestamp = datetime.now(timezone.utc) + timedelta(days=3)
        blocked = SensitivityAnalyzer()._blocked_matrix(d, "grid")
        assert blocked is not None
        assert blocked.blocked_reason

    def test_sensitivity_matrix_published_when_basis_is_live(self):
        from analysis.sensitivity import SensitivityAnalyzer

        d = _data()
        assert SensitivityAnalyzer()._blocked_matrix(d, "grid") is None
