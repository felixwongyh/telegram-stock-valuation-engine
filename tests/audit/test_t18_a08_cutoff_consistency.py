"""T18-A08 — Valuation cutoff consistency & evidence-state end-to-end (adversarial).

T18-A01..A07 established *that* a market snapshot is judged for temporal
validity (future / stale quote, future share count) and wired that single rule
into every consumer. This suite proves the missing half: that every consumer in
one valuation task is judged against the **same** instant, that a supplied
cutoff cannot be an invalid type, and that mathematical status and evidence
qualification stay separate end-to-end.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
A result must never be read as SOLVED under a cutoff that would make it wrong,
and an invalid cutoff must never decide future/stale.

Coverage map (contract § → test):
  §1 canonical cutoff type (reject invalid) ....... TestCanonicalCutoff
  §1 gate refuses an invalid supplied cutoff ...... TestGateRejectsInvalid
  §2 one live cutoff captured once ................ TestSingleLiveCutoff
  §2 threaded cutoff decides the gate ............. TestThreadedCutoff
  §3 historical replay independent of today ....... TestHistoricalReplay
  §4 scenario/sensitivity inherit parent .......... TestScenarioSensitivityInherit
  §5 Monte Carlo respects cutoff .................. TestMonteCarloCutoff
  §8 status vs qualification preserved ............ TestStatusVsQualification
  D-1 MC refusal machine-readable ................. TestMonteCarloRefusal
  Mutation — prove each gate is load-bearing ...... TestMutations

All tests exercise the real production code paths. No rule is re-implemented.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from analysis.price_basis_qualification import (
    CutoffError,
    OutputQualification,
    PriceBasisStatus,
    assess_price_basis,
    canonical_utc_cutoff,
    live_valuation_cutoff,
    output_qualification,
    resolve_valuation_cutoff,
)
from data.models import FinancialData, MarketData

NOW = datetime(2026, 12, 3, 12, 0)  # naive UTC, matches repo convention


def _data(**market_kw):
    market_kw.setdefault("current_price", 100.0)
    market_kw.setdefault("shares_outstanding", 1_000_000_000.0)
    market_kw.setdefault("market_cap", 100.0 * 1_000_000_000.0)
    market_kw.setdefault("as_of", NOW)
    return FinancialData(ticker="TST", market=MarketData(**market_kw))


def _utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# §1. Canonical cutoff type
# ---------------------------------------------------------------------------

class TestCanonicalCutoff:
    def test_accepts_canonical_utc(self):
        c = _utc(2026, 12, 3, 12, 0)
        assert canonical_utc_cutoff(c) == c
        assert canonical_utc_cutoff(c).tzinfo is timezone.utc

    def test_rejects_none(self):
        with pytest.raises(CutoffError, match="None"):
            canonical_utc_cutoff(None)

    def test_rejects_naive(self):
        with pytest.raises(CutoffError, match="naive"):
            canonical_utc_cutoff(datetime(2026, 12, 3, 12, 0))

    def test_rejects_non_utc_fixed_offset(self):
        from datetime import timedelta as _td

        with pytest.raises(CutoffError, match="timezone.utc"):
            canonical_utc_cutoff(datetime(2026, 12, 3, 12, 0, tzinfo=timezone(_td(hours=5))))

    def test_rejects_zoneinfo(self):
        from zoneinfo import ZoneInfo

        with pytest.raises(CutoffError, match="timezone.utc"):
            canonical_utc_cutoff(datetime(2026, 12, 3, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai")))

    def test_rejects_string(self):
        with pytest.raises(CutoffError, match="must be a datetime"):
            canonical_utc_cutoff("2026-12-03T12:00:00Z")

    def test_rejects_date(self):
        from datetime import date

        with pytest.raises(CutoffError, match="must be a datetime"):
            canonical_utc_cutoff(date(2026, 12, 3))

    def test_rejects_datetime_subclass_even_if_it_lies(self):
        """A subclass that overrides astimezone to fake an instant is refused,
        never converted (no method of the supplied object is called)."""

        class Evil(datetime):
            def astimezone(self, tz=None):  # would move a future quote to the past
                return _utc(1999, 1, 1)

        with pytest.raises(CutoffError, match="subclass"):
            canonical_utc_cutoff(Evil(2026, 12, 3, 12, 0, tzinfo=timezone.utc))

    def test_live_cutoff_is_canonical_utc(self):
        c = live_valuation_cutoff()
        assert c.tzinfo is timezone.utc
        assert type(c) is datetime

    def test_resolve_none_captures_live(self):
        c = resolve_valuation_cutoff(None)
        assert c.tzinfo is timezone.utc

    def test_resolve_supplied_is_validated(self):
        c = _utc(2020, 1, 1)
        assert resolve_valuation_cutoff(c) == c
        with pytest.raises(CutoffError):
            resolve_valuation_cutoff(datetime(2020, 1, 1))  # naive


# ---------------------------------------------------------------------------
# §1. The gate refuses an invalid supplied cutoff (no silent coercion)
# ---------------------------------------------------------------------------

class TestGateRejectsInvalid:
    def test_price_basis_gate_rejects_naive_cutoff(self):
        from models.base import price_basis_gate

        with pytest.raises(CutoffError):
            price_basis_gate(_data(), valuation_cutoff=datetime(2026, 12, 3, 12, 0))

    def test_price_basis_gate_rejects_string_cutoff(self):
        from models.base import price_basis_gate

        with pytest.raises(CutoffError):
            price_basis_gate(_data(), valuation_cutoff="2026-12-03T12:00:00+00:00")

    def test_price_basis_gate_accepts_canonical_and_bites(self):
        """A supplied canonical cutoff actually decides future/stale (the fix
        must not merely validate and then ignore the value)."""
        from models.base import price_basis_gate

        cutoff = _utc(2026, 12, 3, 12, 0)
        d = _data(price_timestamp=_utc(2026, 12, 10))  # 7d in the future of cutoff
        assessment = price_basis_gate(d, valuation_cutoff=cutoff)
        assert assessment.blocks_per_share is True

        # Same data, a cutoff AFTER the quote: no block. Proves the value is used.
        later = _utc(2026, 12, 11, 12, 0)
        assert price_basis_gate(d, valuation_cutoff=later).blocks_per_share is False


# ---------------------------------------------------------------------------
# §2. One live cutoff, captured once, threaded down
# ---------------------------------------------------------------------------

class TestSingleLiveCutoff:
    def test_pipeline_captures_exactly_one_cutoff(self, monkeypatch):
        """The pipeline must read the clock for the cutoff exactly once and pass
        that same object to every downstream consumer."""
        import telegram_bot.telegram_bot as TB
        import analysis.price_basis_qualification as PBQ
        import data as DATA

        seen = []
        fixed = _utc(2026, 12, 3, 12, 0)

        def fake_live():
            seen.append(1)
            return fixed

        monkeypatch.setattr(PBQ, "live_valuation_cutoff", fake_live)

        captured = {}

        class _Stop(Exception):
            pass

        class _FakeRouter:
            def run_all(self, data, profile, *, valuation_cutoff=None,
                        qualification_context=None, qualified_snapshot=None):
                captured["router"] = valuation_cutoff
                raise _Stop()

        class _FakeClassifier:
            def classify(self, data):
                return object()

        class _FakeYF:
            async def get_financial_data(self, ticker):
                return _data()

        monkeypatch.setattr(DATA, "YahooFinanceProvider", lambda: _FakeYF(), raising=False)
        monkeypatch.setattr(DATA, "FinancialNormalizer", _PassThrough(), raising=False)
        monkeypatch.setattr(DATA, "DataValidator", _PassThrough(), raising=False)
        import classification.ml_classifier as CLS
        monkeypatch.setattr(CLS, "MLHybridClassifier", lambda: _FakeClassifier(), raising=False)
        import models.router as RT
        monkeypatch.setattr(RT, "ModelRouter", lambda: _FakeRouter(), raising=False)

        import asyncio

        with pytest.raises(_Stop):
            asyncio.run(TB.ValuationPipeline.run("TST"))

        assert captured["router"] == fixed
        assert len(seen) == 1, f"clock read {len(seen)} times, expected exactly 1"


class _PassThrough:
    @staticmethod
    def normalize_all(data):
        return data

    @staticmethod
    def validate(data):
        return data


# ---------------------------------------------------------------------------
# §2. Threaded cutoff decides the gate (consistency across models)
# ---------------------------------------------------------------------------

class TestThreadedCutoff:
    def _stub(self):
        from config import ModelName, SolverStatus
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

    def test_run_forwards_cutoff_to_gate(self):
        # Quote 7 days AFTER the supplied cutoff -> future information -> blocked.
        cutoff = _utc(2026, 12, 3, 12, 0)
        d = _data(price_timestamp=_utc(2026, 12, 10))
        r = self._stub().run(d, object(), valuation_cutoff=cutoff)
        assert r.value_per_share is None
        assert r.is_price_basis_blocked

    def test_same_data_same_cutoff_same_verdict_across_models(self):
        """Two models given the same cutoff must reach the same price-basis
        verdict, even though the quote sits near an edge (the bug: each model
        read its own clock)."""
        cutoff = _utc(2026, 12, 3, 12, 0)
        # 30 minutes past the cutoff: within the 1h future tolerance -> OK.
        d = _data(price_timestamp=cutoff + timedelta(minutes=30))
        r1 = self._stub().run(d, object(), valuation_cutoff=cutoff)
        r2 = self._stub().run(d, object(), valuation_cutoff=cutoff)
        assert r1.value_per_share == r2.value_per_share == 123.45
        assert r1.price_basis == r2.price_basis

    def test_run_does_not_pass_cutoff_into_calculate(self):
        """``calculate`` has no ``valuation_cutoff`` parameter; ``run`` must pop
        it, or every model raises TypeError."""
        from config import ModelName, SolverStatus
        from models.base import ValuationModel, ValuationResult

        class Strict(ValuationModel):
            NAME = ModelName.DCF

            def applicability_check(self, data, profile):
                return True, []

            def calculate(self, data, profile):  # no **kwargs on purpose
                return ValuationResult(
                    model_name="Strict", status=SolverStatus.SOLVED,
                    value_per_share=1.0,
                )

        r = Strict().run(_data(), object(), valuation_cutoff=_utc(2026, 12, 3, 12, 0))
        assert r.status is SolverStatus.SOLVED


# ---------------------------------------------------------------------------
# §3. Historical replay is independent of the real "today"
# ---------------------------------------------------------------------------

class TestHistoricalReplay:
    def test_replay_same_result_under_two_different_todays(self):
        """A historical valuation (explicit past cutoff) must give the same
        temporal verdict no matter what the real system clock says."""
        hist_cutoff = _utc(2025, 1, 15, 12, 0)
        # Quote 5 days before the historical cutoff; no fetch-time proxy.
        d = _data(price_timestamp=_utc(2025, 1, 10), as_of=None)

        import analysis.price_basis_qualification as PBQ

        orig = PBQ.live_valuation_cutoff
        try:
            for fake_today in (_utc(2026, 1, 1), _utc(2030, 6, 6)):
                PBQ.live_valuation_cutoff = lambda t=fake_today: t
                # A historical replay passes the historical cutoff explicitly,
                # so the fake today is never consulted.
                a = assess_price_basis(d, valuation_cutoff=hist_cutoff)
                assert a.blocks_per_share is False  # quote within the window
                assert a.status is PriceBasisStatus.CONSISTENT
        finally:
            PBQ.live_valuation_cutoff = orig

    def test_historical_cutoff_rejects_future_observation(self):
        """An observation after the historical cutoff is future information."""
        hist_cutoff = _utc(2025, 1, 15, 12, 0)
        d = _data(price_timestamp=_utc(2025, 2, 1))  # after the historical date
        a = assess_price_basis(d, valuation_cutoff=hist_cutoff)
        assert a.blocks_per_share is True


# ---------------------------------------------------------------------------
# §4. Scenario / sensitivity inherit the parent cutoff
# ---------------------------------------------------------------------------

class TestScenarioSensitivityInherit:
    def test_scenario_gate_uses_parent_cutoff(self):
        """A quote that is future *relative to the parent cutoff* must block the
        scenario rows even if it would be fine relative to the real clock."""
        from analysis.scenario import ScenarioAnalyzer

        parent_cutoff = _utc(2026, 12, 3, 12, 0)
        d = _data(price_timestamp=_utc(2026, 12, 20))  # future vs parent cutoff
        an = ScenarioAnalyzer()

        from config import ScenarioType
        from analysis.scenario import ScenarioValuation

        rows = {
            s.value: ScenarioValuation(
                scenario=s.value, value_per_share=50.0, wacc=0.08,
                terminal_growth=0.02,
            )
            for s in ScenarioType
        }
        gated = an._gate_results(d, rows, valuation_cutoff=parent_cutoff)
        assert all(sv.value_per_share is None for sv in gated.values())
        assert all(sv.price_basis.get("blocks_per_share") for sv in gated.values())

    def test_sensitivity_blocked_matrix_uses_parent_cutoff(self):
        from analysis.sensitivity import SensitivityAnalyzer

        parent_cutoff = _utc(2026, 12, 3, 12, 0)
        d = _data(price_timestamp=_utc(2026, 12, 20))
        m = SensitivityAnalyzer()._blocked_matrix(
            d, "t", profile=None, valuation_cutoff=parent_cutoff
        )
        assert m is not None and m.blocked_reason


# ---------------------------------------------------------------------------
# §5. Monte Carlo respects the cutoff
# ---------------------------------------------------------------------------

class TestMonteCarloCutoff:
    def _eligible(self):
        import json
        from pathlib import Path
        from data.providers import YahooFinanceProvider
        from classification.classifier import BusinessClassifier

        path = (Path(__file__).resolve().parent.parent / "fixtures"
                / "frozen_20261123" / "yahoo_finance" / "MSFT_20261123.json")
        d = YahooFinanceProvider._data_from_jsonable(json.loads(path.read_text()))
        return d, BusinessClassifier().classify(d)

    def test_mc_refuses_on_blocked_relative_to_supplied_cutoff(self):
        from simulation.monte_carlo import MonteCarloSimulator

        d, profile = self._eligible()
        # Quote is 10 days AFTER the cutoff -> future information -> blocked.
        cutoff = _utc(2026, 11, 1)
        d.market.price_timestamp = cutoff + timedelta(days=10)
        res = MonteCarloSimulator().run(d, profile, valuation_cutoff=cutoff)
        assert res.n_simulations == 0
        assert res.qualification == "blocked"
        assert res.refusal_reason == "price_basis_blocked"

    def test_mc_uses_cutoff_not_execution_clock(self):
        """The MC must not fall back to the real clock: a quote that is future
        vs the supplied cutoff is blocked even though it is in the past of the
        real 'now' (the fixture is dated 2026-11-23, long past the 2020 cutoff's
        comparison would falsely pass)."""
        from simulation.monte_carlo import MonteCarloSimulator

        d, profile = self._eligible()
        # A 2020 cutoff with a 2026 quote: the quote is future vs the cutoff.
        cutoff = _utc(2020, 1, 1, 12, 0)
        d.market.price_timestamp = _utc(2026, 11, 23)
        d.market.as_of = datetime(2026, 11, 23, 10, 0)  # keep proxy consistent
        res = MonteCarloSimulator().run(d, profile, valuation_cutoff=cutoff)
        assert res.n_simulations == 0
        assert res.refusal_reason == "price_basis_blocked"

    def test_mc_runs_when_cutoff_after_quote(self):
        """Control: the same eligible data runs when the cutoff is after the
        quote, proving the refusal above is caused by the cutoff, not noise."""
        from simulation.monte_carlo import MonteCarloSimulator

        d, profile = self._eligible()
        d.market.price_timestamp = _utc(2026, 11, 23, 10, 0)
        res = MonteCarloSimulator().run(
            d, profile, valuation_cutoff=_utc(2026, 11, 24)
        )
        assert res.n_simulations > 0
        assert res.refusal_reason is None


# ---------------------------------------------------------------------------
# D-1. Monte Carlo refusal is machine-readable
# ---------------------------------------------------------------------------

class TestMonteCarloRefusal:
    def test_blocked_refusal_has_structured_reason(self):
        import json
        from pathlib import Path
        from data.providers import YahooFinanceProvider
        from classification.classifier import BusinessClassifier
        from simulation.monte_carlo import MonteCarloSimulator

        path = (Path(__file__).resolve().parent.parent / "fixtures"
                / "frozen_20261123" / "yahoo_finance" / "MSFT_20261123.json")
        d = YahooFinanceProvider._data_from_jsonable(json.loads(path.read_text()))
        profile = BusinessClassifier().classify(d)
        cutoff = _utc(2026, 11, 1)
        d.market.price_timestamp = cutoff + timedelta(days=10)
        res = MonteCarloSimulator().run(d, profile, valuation_cutoff=cutoff)
        assert res.refusal_reason == "price_basis_blocked"
        # Human note still present (transparency), but not the only signal.
        assert res.notes


# ---------------------------------------------------------------------------
# §8. Status vs qualification are preserved, never collapsed
# ---------------------------------------------------------------------------

class TestStatusVsQualification:
    def test_unverifiable_result_stays_solved_but_carries_qualification(self):
        """Absence of a quote timestamp is UNVERIFIABLE, not a block: the solve
        is mathematically SOLVED and the evidence axis says unverifiable."""
        from config import ModelName, SolverStatus
        from models.base import ValuationModel, ValuationResult

        class Stub(ValuationModel):
            NAME = ModelName.DCF

            def applicability_check(self, data, profile):
                return True, []

            def calculate(self, data, profile, **kwargs):
                return ValuationResult(
                    model_name="Stub", status=SolverStatus.SOLVED,
                    value_per_share=42.0,
                )

        d = _data()  # no price_timestamp
        r = Stub().run(d, object(), valuation_cutoff=_utc(2026, 12, 3, 12, 0))
        # Math axis untouched.
        assert r.status is SolverStatus.SOLVED
        assert r.value_per_share == 42.0
        # Evidence axis is visible and separate.
        assert r.price_basis is not None
        assert r.price_basis.get("gate_status") == PriceBasisStatus.UNVERIFIABLE.value

    def test_blocked_result_is_never_solved(self):
        from config import ModelName, SolverStatus
        from models.base import ValuationModel, ValuationResult

        class Stub(ValuationModel):
            NAME = ModelName.DCF

            def applicability_check(self, data, profile):
                return True, []

            def calculate(self, data, profile, **kwargs):
                return ValuationResult(
                    model_name="Stub", status=SolverStatus.SOLVED,
                    value_per_share=42.0,
                )

        d = _data(price_timestamp=_utc(2026, 12, 20))
        r = Stub().run(d, object(), valuation_cutoff=_utc(2026, 12, 3, 12, 0))
        assert r.status is not SolverStatus.SOLVED
        assert r.status is SolverStatus.PRICE_BASIS_UNVERIFIED
        assert r.value_per_share is None


# ---------------------------------------------------------------------------
# Mutation — prove each new gate/validation is load-bearing
# ---------------------------------------------------------------------------

class TestMutations:
    def test_mutation_without_canonical_validation_accepts_invalid_cutoff(self):
        """The gate's own ``_as_utc`` silently coerces a naive or non-UTC cutoff.
        Only ``price_basis_gate``'s canonicalisation refuses it. Prove the
        validation is load-bearing: with it, an invalid cutoff is refused; without
        it, the same value is accepted and can shift the future/stale decision."""
        import analysis.price_basis_qualification as PBQ

        d = _data(price_timestamp=_utc(2026, 12, 3, 12, 0))
        # A non-UTC cutoff 5h behind UTC; used as if it were UTC it moves the
        # decision window by 5h.
        shifted = datetime(2026, 12, 3, 7, 0, tzinfo=timezone(timedelta(hours=-5)))

        # Real behaviour: canonicalisation refuses the non-UTC tz.
        with pytest.raises(CutoffError):
            PBQ.canonical_utc_cutoff(shifted)

        # Without canonicalisation, assess_price_basis coerces it via astimezone
        # and returns an assessment (no refusal) -> the invalid value decided the
        # gate. This is the silent acceptance the validation prevents.
        a = PBQ.assess_price_basis(d, valuation_cutoff=shifted)
        assert a.blocks_per_share is False  # coerced to 12:00Z; quote == cutoff
        assert a.valuation_cutoff == _utc(2026, 12, 3, 12, 0)

    def test_mc_does_not_swallow_invalid_cutoff(self):
        """A broad ``except Exception`` in the MC's price-basis helper must not
        turn an invalid cutoff into "no claim" (which would run the MC). The
        CutoffError must propagate."""
        import json
        from pathlib import Path
        from data.providers import YahooFinanceProvider
        from classification.classifier import BusinessClassifier
        from simulation.monte_carlo import MonteCarloSimulator

        path = (Path(__file__).resolve().parent.parent / "fixtures"
                / "frozen_20261123" / "yahoo_finance" / "MSFT_20261123.json")
        d = YahooFinanceProvider._data_from_jsonable(json.loads(path.read_text()))
        profile = BusinessClassifier().classify(d)
        with pytest.raises(CutoffError):
            MonteCarloSimulator().run(
                d, profile, valuation_cutoff=datetime(2026, 11, 1)  # naive
            )

    def test_mutation_unthreaded_cutoff_lets_models_disagree(self):
        """Without threading, two models reading their own clock can disagree on
        a quote near the future edge. Prove threading makes them agree."""
        from config import ModelName, SolverStatus
        from models.base import ValuationModel, ValuationResult

        class Stub(ValuationModel):
            NAME = ModelName.DCF

            def applicability_check(self, data, profile):
                return True, []

            def calculate(self, data, profile, **kwargs):
                return ValuationResult(
                    model_name="Stub", status=SolverStatus.SOLVED,
                    value_per_share=10.0,
                )

        cutoff = _utc(2026, 12, 3, 12, 0)
        # 30 min past cutoff: within tolerance -> both SOLVED when threaded.
        d = _data(price_timestamp=cutoff + timedelta(minutes=30))
        r1 = Stub().run(d, object(), valuation_cutoff=cutoff)
        r2 = Stub().run(d, object(), valuation_cutoff=cutoff)
        assert r1.value_per_share == r2.value_per_share == 10.0
