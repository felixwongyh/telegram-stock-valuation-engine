"""Share-class / unit consistency: fail-closed protection for per-share output.

Berkshire Hathaway's Class-B quote (~$570) was paired with a Class-A-equivalent
share count (1,459,733), so every per-share model printed a figure ~1,500× too
high and still reported SOLVED. These tests pin the protection:

* BRK-B must be recognised and blocked, not silently "solved";
* the ~48 single-class names must be untouched (no false positives);
* the decision must be data-driven — no BRK-only hard-coding, no default 1:1
  ratio, no reliance on the ticker string alone.

The frozen snapshot is pinned so the numbers are not a function of the day the
suite runs.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tests._snapshot_support import snapshot_pinned


@pytest.fixture(scope="module", autouse=True)
def _pin_snapshot_env():
    with snapshot_pinned():
        yield

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"


def _load(ticker: str):
    from data.acquisition import adopt_declared_snapshot
    from data.providers import YahooFinanceProvider

    path = FIXTURE_DIR / f"{ticker}_20261123.json"
    data = YahooFinanceProvider._data_from_jsonable(json.loads(path.read_text()))
    # T366 / F-4.2: these pinned fixtures are read off disk rather than acquired
    # here, so the module declares them as its inputs (it already pins the
    # snapshot). Without the declaration the data is inert and cannot SOLVE.
    adopt_declared_snapshot(data, provider="yahoo", detail="frozen-fixture")
    return data


def _profile(data):
    from classification.classifier import BusinessClassifier

    return BusinessClassifier().classify(data)


def _universe() -> list[str]:
    return sorted(p.name.split("_")[0] for p in FIXTURE_DIR.glob("*_20261123.json"))


def _routed(ticker: str):
    """Run the real router (the gated funnel) and return its results."""
    from models.router import ModelRouter

    data = _load(ticker)
    return ModelRouter().run_all(data, _profile(data))


# --------------------------------------------------------------- positive: BRK-B


def test_brk_b_is_flagged_as_a_basis_mismatch():
    """The recorded defect is a *unit* error, so the gate must call it a mismatch."""
    from data.share_class import ShareBasisStatus, assess_share_basis

    a = assess_share_basis(_load("BRK-B"))
    assert a.status is ShareBasisStatus.MISMATCH
    assert a.blocks_per_share


def test_brk_b_no_per_share_model_survives_as_success():
    """P/E, P/B and SOTP previously returned SOLVED/Approximate with absurd values."""
    from models.router import ModelRouter

    data = _load("BRK-B")
    results = ModelRouter().run_all(data, _profile(data))
    assert results, "router produced no results at all"
    for name, r in results.items():
        assert not r.is_success(), f"{name} still reports a usable valuation: {r.status.value}"
        assert r.value_per_share is None, f"{name} still exposes a per-share value"


def test_brk_b_blocked_models_explain_themselves():
    """A decline must name its cause; a silent block is indistinguishable from a crash."""
    from models.router import ModelRouter

    data = _load("BRK-B")
    results = ModelRouter().run_all(data, _profile(data))
    blocked = [r for r in results.values() if r.value_per_share is None]
    assert blocked
    for r in blocked:
        joined = " ".join(r.notes)
        assert "share-basis gate" in joined, f"{r.model_name} blocked without a reason: {r.notes}"


def test_brk_b_market_section_withholds_derived_figures():
    """The dashboard must not print the wrong market cap / BVPS / P/E / P/B."""
    from reporting.dashboard import ValuationReportBuilder as V

    data = _load("BRK-B")
    text = V._market_section(data, _profile(data))
    assert "不予展示" in text
    # The specific wrong numbers from the audit must not appear anywhere:
    # BVPS 491,472.76; market cap $832M; P/B 0.00116; P/E 0.0124.
    assert "491,472" not in text
    assert "832,047,810" not in text and "$832M" not in text
    assert "0.00116" not in text and "0.0124" not in text
    # The price itself is sound and must still be shown.
    assert "570" in text


def test_brk_b_market_section_keeps_figures_independent_of_the_share_basis():
    """Withholding must be surgical: net debt / β / dividend yield do not depend
    on the share count, so hiding them would be a second, avoidable error."""
    from reporting.dashboard import ValuationReportBuilder as V

    text = V._market_section(_load("BRK-B"), _profile(_load("BRK-B")))
    assert "净债务" in text and "不予展示" not in text.split("净债务")[0].split("\n")[-1]
    assert "贝塔系数" in text
    assert "股息收益率" in text


def test_brk_b_monte_carlo_is_withheld():
    """Monte Carlo publishes per-share percentiles with no status field to demote."""
    from simulation.monte_carlo import MonteCarloSimulator

    data = _load("BRK-B")
    mc = MonteCarloSimulator().run(data, _profile(data))
    assert mc.n_simulations == 0
    assert mc.percentiles == {}
    assert any("share-basis gate" in n for n in mc.notes)


# ------------------------------------------------------- negative: no false positives


def test_no_single_class_name_is_blocked():
    """49 of 50 recorded names are ordinary single-class issuers and must pass."""
    from data.share_class import assess_share_basis

    blocked = [
        t for t in _universe()
        if t != "BRK-B" and assess_share_basis(_load(t)).blocks_per_share
    ]
    assert blocked == [], f"false positives on single-class names: {blocked}"


def test_normal_name_keeps_its_full_report():
    """A clean issuer must render every market figure, not the withheld branch."""
    from reporting.dashboard import ValuationReportBuilder as V

    data = _load("MSFT")
    text = V._market_section(data, _profile(data))
    assert "不予展示" not in text
    assert "滚动市盈率" in text and "市净率" in text


def test_guard_fires_only_on_brk_b_across_the_universe():
    """The whole recorded universe: exactly one blocked name, and it is BRK-B."""
    from data.share_class import assess_share_basis

    blocked = sorted(t for t in _universe() if assess_share_basis(_load(t)).blocks_per_share)
    assert blocked == ["BRK-B"]


# ------------------------------------------- data-driven, not BRK-hardcoded


def test_ticker_suffix_detection_is_general():
    from data.share_class import ticker_has_class_suffix

    for t in ("BRK-B", "BRK.B", "FOX-A", "GOOGL.B"):
        assert ticker_has_class_suffix(t), t
    for t in ("MSFT", "NVDA", "^TNX", "BRK", "-X", "X-"):
        assert not ticker_has_class_suffix(t), t


def test_a_multi_class_name_without_a_sourced_ratio_is_unverified_not_consistent():
    """Structure alone (no ratio) must fail closed — silence is not consent."""
    from data.models import FinancialData, MarketData
    from data.share_class import ClassSignal, ShareBasisStatus, ShareClassProfile, assess_share_basis

    data = FinancialData(ticker="FOO-A", market=MarketData(current_price=100.0, market_cap=1e10))
    prof = ShareClassProfile(ticker="FOO-A", price_class="A", count_class="B")
    prof.add(ClassSignal.TICKER_SUFFIX)
    a = assess_share_basis(data, profile=prof)
    assert a.status is ShareBasisStatus.UNVERIFIED
    assert a.blocks_per_share


def test_ratio_without_a_source_is_not_usable():
    """A ratio must carry provenance; an unsourced number is not evidence."""
    from data.models import FinancialData, MarketData
    from data.share_class import ShareBasisStatus, ShareClassProfile, assess_share_basis

    data = FinancialData(ticker="FOO-A", market=MarketData(current_price=100.0, market_cap=1e10))
    prof = ShareClassProfile(
        ticker="FOO-A", price_class="A", count_class="B",
        conversion_ratio=1500.0, ratio_source="",  # ratio present, provenance absent
    )
    assert not prof.ratio_usable
    assert assess_share_basis(data, profile=prof).status is ShareBasisStatus.UNVERIFIED


def test_sourced_ratio_certifies_a_multi_class_basis():
    """With a real, sourced ratio the basis is knowable and per-share may stand."""
    from data.models import FinancialData, MarketData
    from data.share_class import ClassSignal, ShareBasisStatus, ShareClassProfile, assess_share_basis

    data = FinancialData(ticker="FOO-A", market=MarketData(current_price=100.0, market_cap=1e10))
    prof = ShareClassProfile(
        ticker="FOO-A", price_class="A", count_class="B",
        conversion_ratio=2.0, ratio_source="10-K cover page",
    )
    prof.add(ClassSignal.TICKER_SUFFIX)
    assert assess_share_basis(data, profile=prof).status is ShareBasisStatus.CONSISTENT


def test_absent_ratio_is_never_defaulted_to_one():
    """The classic bug: treating an unknown ratio as 1:1 would let the defect through."""
    from data.share_class import ShareClassProfile

    prof = ShareClassProfile(ticker="BRK-B")
    assert prof.conversion_ratio is None
    assert not prof.ratio_usable


def test_economic_anomaly_needs_no_ticker_signal():
    """A "thousands" scaling bug has no class suffix; the economic anchor must still fire."""
    from data.models import FinancialData, FinancialStatement, MarketData
    from data.share_class import ShareBasisStatus, assess_share_basis

    # Implied P/E = 100 / 1e-4 = 1,000,000x — a unit error with a plain ticker.
    data = FinancialData(
        ticker="PLAIN",
        market=MarketData(current_price=10.0, market_cap=100.0),
        ttm=FinancialStatement(period_end="2026-09-30", net_income=0.0001),
    )
    assert assess_share_basis(data).status is ShareBasisStatus.MISMATCH


def test_sane_multiples_do_not_trip_the_economic_anchor():
    """The anchor must not fire on a merely expensive or cheap name."""
    from data.models import FinancialData, FinancialStatement, MarketData
    from data.share_class import ShareBasisStatus, assess_share_basis

    # P/E 300x, P/B 40x — extreme but real, and both inside the wide bands.
    data = FinancialData(
        ticker="PRICEY",
        market=MarketData(current_price=10.0, market_cap=1e9, book_value=2.5e7),
        ttm=FinancialStatement(period_end="2026-09-30", net_income=1e9 / 300),
    )
    assert assess_share_basis(data).status is ShareBasisStatus.CONSISTENT


def test_negative_book_value_yields_no_pb_anchor():
    """Negative equity is not a unit error; the P/B anchor must abstain."""
    from data.models import FinancialData, MarketData
    from data.share_class import economic_anomaly

    data = FinancialData(
        ticker="NEGEQ", market=MarketData(current_price=10.0, market_cap=1e9, book_value=-5e8)
    )
    assert economic_anomaly(data) is None


# --------------------------------------------------- the guard only ever demotes


def test_gate_never_upgrades_an_unsuccessful_result():
    """A model that already declined must not be turned into a success."""
    from config import SolverStatus
    from models.base import ValuationResult, ValuationModel

    class _Declining(ValuationModel):
        NAME = None  # type: ignore[assignment]

        def applicability_check(self, data, profile):
            return True, []

        def calculate(self, data, profile, **kwargs):
            return ValuationResult(model_name="X", status=SolverStatus.INSUFFICIENT_DATA,
                                   notes=["no inputs"])

    model = _Declining(name="X")
    profile = _profile(_load("BRK-B"))
    # The synthetic model is not part of any real routing decision, so it has to
    # be authorized explicitly; otherwise the eligibility contract (which runs
    # first) refuses it and this test would no longer be exercising the
    # share-basis gate at all.
    profile.applicable_models = list(profile.applicable_models) + [model.model_name]
    r = model.run(_load("BRK-B"), profile)
    assert r.status is SolverStatus.INSUFFICIENT_DATA
    assert r.value_per_share is None


def test_gate_leaves_a_clean_issuer_result_untouched():
    """On a single-class name the gate must be a no-op, value and status preserved."""
    from models.multiples import PEModel

    data = _load("MSFT")
    r = PEModel().run(data, _profile(data))
    if r.value_per_share is not None:
        assert r.is_success()
        assert not any("share-basis gate" in n for n in r.notes)


# ===========================================================================
# AUDIT §2 — Economic-anchor boundaries and the A/B evidence distinction.
#
# The anchor is an *inference*: "this multiple cannot be real, therefore the
# basis is probably wrong". That inference is only sound when the multiple is
# outside any band a real business can occupy. These tests pin both edges and
# — crucially — record where the anchor currently OVER-reaches, so the risk is
# visible rather than assumed away.
# ===========================================================================


def _synth(ticker="TEST", *, price=10.0, shares=100.0, net_income=None, book_value=None):
    """Build a FinancialData whose market cap is ``price * shares``.

    Defaults (10.0 × 100.0) give market_cap = 1000, so the ``_at_pe``/``_at_pb``
    helpers can set a multiple directly from the denominator.
    """
    from data.models import FinancialData, FinancialStatement, MarketData

    return FinancialData(
        ticker=ticker,
        market=MarketData(
            current_price=price,
            market_cap=price * shares,
            book_value=book_value,
        ),
        ttm=FinancialStatement(
            period_end="2026-09-30",
            net_income=net_income,
            shares_outstanding=shares,
        ),
    )


class TestEconomicAnchorPeBoundaries:
    """P/E band is documented as inclusive [1, 1000]."""

    def _at_pe(self, pe: float):
        # market_cap = 1000, so net_income = 1000 / pe
        return _synth(net_income=1000.0 / pe)

    @pytest.mark.parametrize("pe", [0.5, 0.999])
    def test_below_one_blocks(self, pe):
        from data.share_class import ShareBasisStatus, assess_share_basis

        assert assess_share_basis(self._at_pe(pe)).status is ShareBasisStatus.MISMATCH

    def test_exactly_one_is_inside_the_band(self):
        from data.share_class import ShareBasisStatus, assess_share_basis

        assert assess_share_basis(self._at_pe(1.0)).status is ShareBasisStatus.CONSISTENT

    def test_exactly_one_thousand_is_inside_the_band(self):
        from data.share_class import ShareBasisStatus, assess_share_basis

        assert assess_share_basis(self._at_pe(1000.0)).status is ShareBasisStatus.CONSISTENT

    @pytest.mark.parametrize("pe", [1000.1, 5000.0])
    def test_above_one_thousand_blocks(self, pe):
        from data.share_class import ShareBasisStatus, assess_share_basis

        assert assess_share_basis(self._at_pe(pe)).status is ShareBasisStatus.MISMATCH


class TestEconomicAnchorPbBoundaries:
    """P/B band is documented as inclusive [0.05, 100]."""

    def _at_pb(self, pb: float):
        # market_cap = 1000, so book_value = 1000 / pb
        return _synth(book_value=1000.0 / pb)

    @pytest.mark.parametrize("pb", [0.01, 0.0499])
    def test_below_low_edge_blocks(self, pb):
        from data.share_class import ShareBasisStatus, assess_share_basis

        assert assess_share_basis(self._at_pb(pb)).status is ShareBasisStatus.MISMATCH

    def test_low_edge_is_inside_the_band(self):
        from data.share_class import ShareBasisStatus, assess_share_basis

        assert assess_share_basis(self._at_pb(0.05)).status is ShareBasisStatus.CONSISTENT

    def test_high_edge_is_inside_the_band(self):
        from data.share_class import ShareBasisStatus, assess_share_basis

        assert assess_share_basis(self._at_pb(100.0)).status is ShareBasisStatus.CONSISTENT

    @pytest.mark.parametrize("pb", [100.1, 500.0])
    def test_above_high_edge_blocks(self, pb):
        from data.share_class import ShareBasisStatus, assess_share_basis

        assert assess_share_basis(self._at_pb(pb)).status is ShareBasisStatus.MISMATCH


class TestNegativeAndMissingInputs:
    def test_negative_net_income_gives_no_pe_anchor(self):
        """A loss-maker has no P/E; it must not be read as 'P/E < 1'."""
        from data.share_class import economic_anomaly

        assert economic_anomaly(_synth(net_income=-1e9)) is None

    def test_negative_book_value_gives_no_pb_anchor(self):
        from data.share_class import economic_anomaly

        assert economic_anomaly(_synth(book_value=-1e9)) is None

    def test_zero_net_income_and_zero_book_are_ignored(self):
        from data.share_class import economic_anomaly

        assert economic_anomaly(_synth(net_income=0.0, book_value=0.0)) is None

    def test_missing_market_cap_yields_no_anchor(self):
        from data.models import FinancialData, FinancialStatement, MarketData
        from data.share_class import economic_anomaly

        d = FinancialData(
            ticker="NOMCAP",
            market=MarketData(current_price=10.0, market_cap=None),
            ttm=FinancialStatement(period_end="2026-09-30", net_income=1e6),
        )
        assert economic_anomaly(d) is None


class TestAnchorFalsePositiveRisk:
    """DOCUMENTED RISK — these pin current behaviour, including over-reach.

    The anchor cannot distinguish "unit error" from "genuinely extreme but
    real". Where it currently blocks a plausible real business, the test says
    so explicitly (``xfail``/documented assertion) rather than pretending the
    behaviour is correct. Any change to the bands must update this class.
    """

    def test_one_off_divestiture_gain_is_currently_blocked(self):
        """$5B mcap vs $6B one-off gain ⇒ P/E 0.83. Real, yet blocked.

        This is a FALSE POSITIVE of the current anchor: a company that books a
        one-time gain larger than its market cap is not a share-class error.
        Pinned here so the limitation is on the record; resolving it needs a
        normalised-earnings input the snapshot does not carry.
        """
        from data.share_class import ShareBasisStatus, assess_share_basis

        d = _synth(price=50.0, shares=100e6, net_income=6e9, book_value=3e9)
        assert assess_share_basis(d).status is ShareBasisStatus.MISMATCH

    def test_cyclical_peak_earnings_is_currently_blocked(self):
        """A commodity peak can push P/E below 1. Blocked today — a false positive."""
        from data.share_class import ShareBasisStatus, assess_share_basis

        d = _synth(price=50.0, shares=200e6, net_income=12e9, book_value=8e9)
        assert assess_share_basis(d).status is ShareBasisStatus.MISMATCH

    def test_buyback_depleted_equity_is_currently_blocked(self):
        """Heavy buybacks can drive book equity near zero ⇒ huge P/B.

        P/B 150 on $0.2B book is a real balance-sheet outcome, not a unit error,
        yet it is blocked today. Documented false-positive class.
        """
        from data.share_class import ShareBasisStatus, assess_share_basis

        d = _synth(price=150.0, shares=200e6, net_income=3e9, book_value=0.2e9)
        assert assess_share_basis(d).status is ShareBasisStatus.MISMATCH

    def test_ordinary_expensive_name_passes(self):
        """Control: a merely expensive business must never be blocked."""
        from data.share_class import ShareBasisStatus, assess_share_basis

        d = _synth(price=100.0, shares=100e6, net_income=0.1e9, book_value=2e9)  # P/E 100, P/B 5
        assert assess_share_basis(d).status is ShareBasisStatus.CONSISTENT


class TestEvidenceClassesAreDistinguishable:
    """A (class structure known) and B (only an economic anomaly) must not be
    conflated: both block, but they are *different claims* and the report must
    be able to tell them apart."""

    def test_class_b_mismatch_carries_no_structural_signal(self):
        """B: no ticker suffix, no SEC facts — only the anomaly fired."""
        from data.share_class import ClassSignal, assess_share_basis

        d = _synth(net_income=1000.0 / 0.5)  # P/E 0.5, plain ticker
        a = assess_share_basis(d)
        assert ClassSignal.ECONOMIC_ANOMALY in a.profile.signals
        assert ClassSignal.TICKER_SUFFIX not in a.profile.signals
        assert ClassSignal.SEC_CLASS_FACTS not in a.profile.signals

    def test_class_a_mismatch_carries_a_structural_signal(self):
        """A: BRK-B is structural AND anomalous."""
        from data.share_class import ClassSignal, assess_share_basis

        a = assess_share_basis(_load("BRK-B"))
        assert ClassSignal.ECONOMIC_ANOMALY in a.profile.signals
        assert ClassSignal.TICKER_SUFFIX in a.profile.signals

    def test_structural_only_without_anomaly_is_unverified_not_mismatch(self):
        """A multi-class name trading sanely still cannot be certified → UNVERIFIED."""
        from data.models import FinancialData, FinancialStatement, MarketData
        from data.share_class import ShareBasisStatus, assess_share_basis

        d = FinancialData(
            ticker="FOO-A",
            market=MarketData(current_price=50.0, market_cap=5e9, book_value=2e9),
            ttm=FinancialStatement(period_end="2026-09-30", net_income=0.5e9,
                                   shares_outstanding=100e6),
        )
        assert assess_share_basis(d).status is ShareBasisStatus.UNVERIFIED

    def test_reason_text_distinguishes_the_two_evidence_classes(self):
        """A user must be able to tell 'unit error' from 'unknown class structure'."""
        from data.models import FinancialData, FinancialStatement, MarketData
        from data.share_class import blocking_reason

        anomaly_only = blocking_reason(_synth(net_income=1000.0 / 0.5))
        # A sane-multiple multi-class name exercises the structural branch: it is
        # not anomalous, so the only reason on record is the unverifiable basis.
        structural = blocking_reason(FinancialData(
            ticker="FOO-A",
            market=MarketData(current_price=50.0, market_cap=5e9, book_value=2e9),
            ttm=FinancialStatement(period_end="2026-09-30", net_income=0.5e9,
                                   shares_outstanding=100e6),
        ))
        assert "outside any plausible band" in anomaly_only
        assert "cannot be shown to match" in structural
        assert "cannot be shown to match" not in anomaly_only
        assert "outside any plausible band" not in structural

    def test_brk_b_reason_is_the_anomaly_branch_not_the_structural_one(self):
        """Audit finding: BRK-B is *both* structural and anomalous, and the module
        reports the anomaly first. That is correct (it is the stronger evidence),
        but it means the structural branch alone is only reachable for a
        multi-class name that trades sanely. Pinned so the ordering is deliberate."""
        from data.share_class import blocking_reason

        reason = blocking_reason(_load("BRK-B"))
        assert "outside any plausible band" in reason


# ===========================================================================
# AUDIT §3 — Bypass coverage. These encode the *audited* call graph so a future
# refactor cannot silently reopen a hole. Each test names the path it protects.
# ===========================================================================


class TestGateReachesEveryModelEntryPoint:
    """``ValuationModel.run`` is the only gated entry; every model must go
    through it. If a subclass ever overrides ``run`` the gate is lost."""

    def test_no_model_subclass_overrides_run(self):
        """A subclass ``run`` would bypass the gate entirely."""
        import inspect

        import models
        from models.base import ValuationModel

        offenders = []
        for _, obj in inspect.getmembers(models, inspect.isclass):
            if obj is ValuationModel or not issubclass(obj, ValuationModel):
                continue
            # Presence alone is not an override: several tests stub ``run`` and
            # restore it with ``Class.run = original``, which leaves the *base*
            # function in the subclass ``__dict__``. Only a different callable
            # bypasses the gate.
            if "run" in obj.__dict__ and obj.__dict__["run"] is not ValuationModel.run:
                offenders.append(obj.__name__)
        assert offenders == [], f"subclasses override run() and skip the gate: {offenders}"

    def test_router_goes_through_run_not_calculate(self):
        """The router funnel must call ``.run`` (gated), never ``.calculate``."""
        import inspect

        from models import router as router_mod

        src = inspect.getsource(router_mod.ModelRouter.run_all)
        assert ".run(" in src
        assert ".calculate(" not in src

    def test_every_routed_model_result_for_brk_b_is_blocked(self):
        """End-to-end through the funnel: nothing survives with a per-share value."""
        from models.router import ModelRouter

        data = _load("BRK-B")
        for name, r in ModelRouter().run_all(data, _profile(data)).items():
            assert r.value_per_share is None, f"{name} leaked {r.value_per_share}"


class TestNoUngatedPaths:
    """Regression coverage for the critical bypass.

    ``analysis/scenario.py`` builds every scenario from ``model.calculate(...)``
    (to vary WACC / β / ROE per scenario), which skips ``ValuationModel.run``
    and therefore the gate. It used to read ``value_per_share`` straight off the
    ungated result, so BRK-B emitted ~$495k–$562k per share into the report and
    the verdict card. Every public entry point now routes through
    ``ScenarioAnalyzer._gate_results``, which calls the same gate as ``run``.
    """

    def test_scenario_run_all_should_not_leak_per_share_for_brk_b(self):
        from analysis.scenario import ScenarioAnalyzer

        data = _load("BRK-B")
        scenarios = ScenarioAnalyzer().run_all(data, _profile(data))
        leaked = {k: v.value_per_share for k, v in scenarios.items()
                  if getattr(v, "value_per_share", None) is not None}
        assert leaked == {}, f"scenario per-share values bypass the gate: {leaked}"

    def test_cost_of_equity_sensitivity_should_not_leak(self):
        from analysis.scenario import ScenarioAnalyzer

        data = _load("BRK-B")
        res = ScenarioAnalyzer().run_cost_of_equity_sensitivity(data, _profile(data))
        leaked = {k: v.value_per_share for k, v in res.items()
                  if getattr(v, "value_per_share", None) is not None}
        assert leaked == {}, f"cost-of-equity sensitivity bypasses the gate: {leaked}"

    def test_operating_sensitivity_should_not_leak(self):
        from analysis.scenario import ScenarioAnalyzer

        data = _load("BRK-B")
        res = ScenarioAnalyzer().run_operating_sensitivity(data, _profile(data))
        leaked = {k: v.value_per_share for k, v in res.items()
                  if getattr(v, "value_per_share", None) is not None}
        assert leaked == {}, f"operating sensitivity bypasses the gate: {leaked}"

    def test_combined_scenario_should_not_leak(self):
        from analysis.scenario import ScenarioAnalyzer

        data = _load("BRK-B")
        res = ScenarioAnalyzer().run_combined_scenario(data, _profile(data))
        leaked = {k: v.value_per_share for k, v in res.items()
                  if getattr(v, "value_per_share", None) is not None}
        assert leaked == {}, f"combined scenario bypasses the gate: {leaked}"

    def test_verdict_card_must_not_assert_a_99pct_undervaluation(self):
        from analysis.model_agreement import ModelAgreementAnalyzer
        from analysis.scenario import ScenarioAnalyzer
        from models.router import ModelRouter
        from reporting.verdict_intuition import build_valuation_verdict

        data = _load("BRK-B")
        profile = _profile(data)
        card = build_valuation_verdict(
            agreement=ModelAgreementAnalyzer().analyze(ModelRouter().run_all(data, profile), data),
            scenarios=ScenarioAnalyzer().run_all(data, profile),
            model_results=ModelRouter().run_all(data, profile),
            data=data, profile=profile, implied=None,
        )
        # Today the card says "price is 99.9% below all scenarios" — a confident
        # undervaluation built entirely from the share-class bug.
        assert "99.9%" not in (card.scenario_summary or ""), card.scenario_summary

    def test_math_audit_must_not_certify_absurd_scenario_monotonicity(self):
        from analysis.model_agreement import ModelAgreementAnalyzer
        from analysis.scenario import ScenarioAnalyzer
        from models.router import ModelRouter
        from reporting.verdict_intuition import build_valuation_verdict

        data = _load("BRK-B")
        profile = _profile(data)
        card = build_valuation_verdict(
            agreement=ModelAgreementAnalyzer().analyze(ModelRouter().run_all(data, profile), data),
            scenarios=ScenarioAnalyzer().run_all(data, profile),
            model_results=ModelRouter().run_all(data, profile),
            data=data, profile=profile, implied=None,
        )
        ok_labels = {c.label for c in card.math_audit.checks if c.status == "ok"}
        assert "情景区间单调性" not in ok_labels, (
            "math_audit certified $495k–$562k scenarios as monotonic-and-OK"
        )


class TestGatedPathsAreCovered:
    """Positive coverage: the paths that ARE gated stay gated."""

    def test_telegram_pipeline_scenario_source_is_the_bypass(self):
        """Documents where the leak enters the report: the pipeline feeds
        ``ScenarioAnalyzer().run_all`` straight into the renderer."""
        import inspect

        from telegram_bot import telegram_bot

        src = inspect.getsource(telegram_bot.ValuationPipeline.run)
        assert "ScenarioAnalyzer()" in src
        assert "scenario_analyzer.run_all" in src

    def test_dashboard_scenario_section_prints_whatever_it_is_given(self):
        """The renderer has no gate of its own — it trusts the scenario objects,
        which is exactly why the leak above reaches the user."""
        import inspect

        from reporting.dashboard import ValuationReportBuilder

        src = inspect.getsource(ValuationReportBuilder._scenario_section)
        assert "value_per_share" in src
        assert "share_class" not in src and "blocking_reason" not in src


# ===========================================================================
# AUDIT §4 — Cache & provenance. The gate runs on ``FinancialData``, never on a
# cached ``ValuationResult`` (no such cache exists), so a pre-gate "Solved"
# cannot be replayed. These tests pin that property and the round-trip fidelity
# the gate depends on.
# ===========================================================================


class TestCacheAndProvenance:
    def test_no_valueresult_cache_exists(self):
        """If results were cached, a stale SOLVED could outlive the gate.

        The only cache in the data layer stores ``FinancialData``; the gate is
        re-evaluated on every run. Pin that so a future result-cache is a
        deliberate, visible change.
        """
        import inspect

        from data import providers

        src = inspect.getsource(providers)
        # The provider caches FinancialData; it must not persist ValuationResult.
        assert "ValuationResult" not in src, (
            "provider now references ValuationResult — a result cache would let a "
            "pre-gate SOLVED survive; re-audit §4"
        )

    def test_roundtrip_preserves_the_blocking_decision(self):
        """Serialize→deserialize must not lose the mismatch."""
        import json

        from data.providers import YahooFinanceProvider
        from data.share_class import ShareBasisStatus, assess_share_basis

        d1 = _load("BRK-B")
        blob = YahooFinanceProvider._serialize_data_to_jsonable(d1)
        d2 = YahooFinanceProvider._data_from_jsonable(json.loads(json.dumps(blob)))

        a1, a2 = assess_share_basis(d1), assess_share_basis(d2)
        assert a1.status is ShareBasisStatus.MISMATCH
        assert a2.status is ShareBasisStatus.MISMATCH
        assert a1.note() == a2.note()

    def test_roundtrip_preserves_the_inputs_the_gate_reads(self):
        import json

        from data.providers import YahooFinanceProvider

        d1 = _load("BRK-B")
        d2 = YahooFinanceProvider._data_from_jsonable(
            json.loads(json.dumps(YahooFinanceProvider._serialize_data_to_jsonable(d1)))
        )
        assert d1.market.market_cap == d2.market.market_cap
        assert d1.market.current_price == d2.market.current_price
        assert d1.ttm.net_income == d2.ttm.net_income
        assert d1.market.book_value == d2.market.book_value

    def test_roundtrip_preserves_field_provenance(self):
        import json

        from data.providers import YahooFinanceProvider

        d1 = _load("BRK-B")
        d2 = YahooFinanceProvider._data_from_jsonable(
            json.loads(json.dumps(YahooFinanceProvider._serialize_data_to_jsonable(d1)))
        )
        p1 = getattr(d1.ttm, "field_provenance", {}) or {}
        p2 = getattr(d2.ttm, "field_provenance", {}) or {}
        assert set(p1) == set(p2), "provenance keys changed across round-trip"
        assert p1, "fixture should carry provenance; got none"

    def test_ratio_never_defaults_to_one_after_roundtrip(self):
        """A missing ratio must stay missing — not become 1.0 — through a cache."""
        import json

        from data.share_class import build_profile

        d = _load("BRK-B")
        blob = __import__("data.providers", fromlist=["YahooFinanceProvider"]).YahooFinanceProvider._serialize_data_to_jsonable(d)
        d2 = __import__("data.providers", fromlist=["YahooFinanceProvider"]).YahooFinanceProvider._data_from_jsonable(json.loads(json.dumps(blob)))
        prof = build_profile(d2)
        assert prof.conversion_ratio is None
        assert not prof.ratio_usable

    def test_a_frozen_snapshot_still_blocks(self):
        """The snapshot is the archival source; the gate must fire on it too."""
        from data.share_class import ShareBasisStatus, assess_share_basis

        assert assess_share_basis(_load("BRK-B")).status is ShareBasisStatus.MISMATCH


# ===========================================================================
# AUDIT §5 — Negative controls. The gate must be invisible to sound data.
# ===========================================================================


class TestNegativeControls:
    def test_single_class_issuer_passes(self):
        from data.share_class import ShareBasisStatus, assess_share_basis

        assert assess_share_basis(_load("MSFT")).status is ShareBasisStatus.CONSISTENT

    def test_verified_same_class_passes(self):
        """A multi-class issuer WITH a sourced ratio is certified."""
        from data.models import FinancialData, FinancialStatement, MarketData
        from data.share_class import (ClassSignal, ShareBasisStatus,
                                      ShareClassProfile, assess_share_basis)

        d = FinancialData(
            ticker="FOO-A",
            market=MarketData(current_price=50.0, market_cap=5e9, book_value=2e9),
            ttm=FinancialStatement(period_end="2026-09-30", net_income=0.5e9),
        )
        prof = ShareClassProfile(ticker="FOO-A", price_class="A", count_class="A",
                                 conversion_ratio=1.0, ratio_source="10-K cover")
        prof.add(ClassSignal.TICKER_SUFFIX)
        assert assess_share_basis(d, profile=prof).status is ShareBasisStatus.CONSISTENT

    def test_multi_class_without_ratio_is_blocked(self):
        from data.models import FinancialData, FinancialStatement, MarketData
        from data.share_class import ShareBasisStatus, assess_share_basis

        d = FinancialData(
            ticker="FOO-A",
            market=MarketData(current_price=50.0, market_cap=5e9, book_value=2e9),
            ttm=FinancialStatement(period_end="2026-09-30", net_income=0.5e9),
        )
        assert assess_share_basis(d).status is ShareBasisStatus.UNVERIFIED

    def test_negative_equity_follows_existing_pb_math(self):
        """Negative book value must not be turned into an 'anomaly'; P/B is simply
        undefined and the existing model logic owns that case."""
        from data.share_class import economic_anomaly

        d = _synth(price=50.0, shares=100e6, net_income=0.5e9, book_value=-2e9)
        assert economic_anomaly(d) is None

    def test_plausible_expensive_and_cheap_names_pass(self):
        """P/E 5 and P/E 800, P/B 0.2 and P/B 50 — extreme but real: never blocked."""
        from data.share_class import ShareBasisStatus, assess_share_basis

        for pe, pb in [(5.0, 0.2), (800.0, 50.0), (2.0, 1.0), (900.0, 80.0)]:
            d = _synth(net_income=1000.0 / pe, book_value=1000.0 / pb)
            assert assess_share_basis(d).status is ShareBasisStatus.CONSISTENT, (pe, pb)

    def test_the_forty_nine_unchanged_names_still_pass(self):
        """Every fixture except BRK-B must remain CONSISTENT — the zero-collateral
        guarantee, restated as a gate-level assertion."""
        from data.share_class import ShareBasisStatus, assess_share_basis

        offenders = []
        for t in _universe():
            if t.startswith("^"):
                continue  # index yield feed, not an equity
            st = assess_share_basis(_load(t)).status
            if t == "BRK-B":
                assert st is not ShareBasisStatus.CONSISTENT, "BRK-B must block"
            elif st is not ShareBasisStatus.CONSISTENT:
                offenders.append((t, st.value))
        assert offenders == [], f"gate blocked sound names: {offenders}"


# ===========================================================================
# AUDIT §1 — Status semantics. The gate previously reused
# ``SolverStatus.INFEASIBLE`` ("Infeasible Assumptions"), a *math-infeasibility*
# label, so every consumer that branched on the string read a data-identity
# block as "no root in range". The repair gives the gate its own status
# (``SHARE_BASIS_UNVERIFIED``); these tests pin that separation end to end.
# ===========================================================================


class TestStatusIsDistinctFromMathFailure:
    """The gate must have its own status, and no consumer may conflate it with a
    math outcome or a fetch failure."""

    def test_gate_uses_a_dedicated_status(self):
        from config import SolverStatus
        from models.multiples import PEModel

        data = _load("BRK-B")
        r = PEModel().run(data, _profile(data))
        assert r.status is SolverStatus.SHARE_BASIS_UNVERIFIED
        assert r.status is not SolverStatus.INFEASIBLE
        assert r.is_share_basis_blocked

    def test_gate_status_is_not_a_math_status_value(self):
        """The string itself must not be one a solver emits for 'no root'."""
        from config import SolverStatus

        assert SolverStatus.SHARE_BASIS_UNVERIFIED.value == "Share Basis Unverified"
        assert SolverStatus.SHARE_BASIS_UNVERIFIED is not SolverStatus.INFEASIBLE
        assert SolverStatus.INFEASIBLE.value == "Infeasible Assumptions"

    def test_notes_carry_the_discriminator(self):
        """A human-readable reason still accompanies the structured verdict."""
        from models.multiples import PEModel

        data = _load("BRK-B")
        r = PEModel().run(data, _profile(data))
        assert any("share-basis gate" in n for n in r.notes), (
            "without this note the block is indistinguishable from a math failure"
        )

    def test_benchmark_must_not_report_a_share_class_block_as_math_failure(self):
        """A gated issuer must be recorded as SHARE_BASIS_BLOCKED, never as
        NO_SOLUTION_MATHEMATICAL ('math says no root in range')."""
        from benchmark.report import NO_SOLUTION, SHARE_BASIS_BLOCKED, _final_status

        facts = {
            "ticker": "FOO-A",
            "rd_status": "Share Basis Unverified",
            "rd_notes": ["share-basis gate: implied P/E = 0.01 is outside any plausible band"],
        }
        status, reason = _final_status(facts, None)
        assert status == SHARE_BASIS_BLOCKED
        assert status != NO_SOLUTION
        assert reason

    def test_benchmark_taxonomy_keeps_the_two_outcomes_distinct(self):
        from benchmark import report as br

        assert br.SHARE_BASIS_BLOCKED != br.NO_SOLUTION
        assert br.SHARE_BASIS_BLOCKED != br.DATA_ERROR
        assert br._STATUS_MAP["Share Basis Unverified"] == br.SHARE_BASIS_BLOCKED
        assert br._STATUS_MAP["Infeasible Assumptions"] == br.NO_SOLUTION

    def test_dashboard_label_is_not_math_flavoured(self):
        """The renderer must describe a basis block as a data-identity issue,
        not as 'unsolvable / empty constraint interval'."""
        from config import SolverStatus
        from reporting.dashboard import _MODEL_STATUS_LABELS

        gate_label = _MODEL_STATUS_LABELS[SolverStatus.SHARE_BASIS_UNVERIFIED.value]
        math_label = _MODEL_STATUS_LABELS[SolverStatus.INFEASIBLE.value]
        assert gate_label != math_label
        assert "不可解" not in gate_label, gate_label
        assert "口径" in gate_label, gate_label

    def test_gate_result_never_reports_as_solved_or_applicable(self):
        """The core §1 invariant, across every model the router runs.

        Note: this codebase has no ``NOT_APPLICABLE`` solver status — an
        applicability decline is ``INSUFFICIENT_DATA``. The invariant here is
        that a *gated* result carries ``SHARE_BASIS_UNVERIFIED``, never a
        usable status and never the math-failure label.
        """
        from config import SolverStatus

        for name, r in _routed("BRK-B").items():
            assert not r.is_success(), f"{name} reported success for BRK-B"
            assert r.value_per_share is None, f"{name} kept a per-share value"
            assert r.status is SolverStatus.SHARE_BASIS_UNVERIFIED, (
                f"{name} status {r.status.value!r} is not the gate's dedicated status"
            )

    def test_gate_is_not_a_fetch_failure(self):
        """A basis block must not masquerade as a data-fetch error: the data was
        fetched fine; it is internally inconsistent.

        ``INSUFFICIENT_DATA`` is also what an applicability decline uses, so a
        gated result must not carry it either — otherwise a reader cannot tell
        'we lack the inputs' from 'the inputs contradict each other'.
        """
        from config import SolverStatus

        for name, r in _routed("BRK-B").items():
            assert r.status is not SolverStatus.INSUFFICIENT_DATA, (
                f"{name} mislabelled a basis block as insufficient/fetch failure"
            )

    def test_gate_is_not_silently_dropped(self):
        """Every routed model must still appear in the results — a blocked model
        is reported, not removed."""
        routed = _routed("BRK-B")
        assert routed, "router returned nothing — the block was silently dropped"
        for name, r in routed.items():
            assert r.notes, f"{name} blocked with no explanation"


class TestImpliedExpectationsAreGated:
    """``ExpectationAnalyzer.implied_expectations`` used to call
    ``ReverseDCFModel.calculate`` directly, skipping ``run`` and therefore the
    gate. A dual-class unit error then produced a confident "Solved" implied
    margin / WACC / FCF CAGR — numbers that look like market expectations but are
    an artefact of the wrong share count. The main solve can decline while the
    implied sub-solves still converge, so the verdict itself must be consulted.
    """

    @staticmethod
    def _corrupt(ticker: str):
        """Reproduce the defect's shape: every count and the market cap are the
        wrong share class, while the quoted price is not."""
        import copy

        data = copy.deepcopy(_load(ticker))
        data.market.shares_outstanding /= 1000.0
        data.market.market_cap /= 1000.0
        if getattr(data.ttm, "shares_outstanding", None):
            data.ttm.shares_outstanding /= 1000.0
        return data

    @pytest.mark.parametrize("ticker", ["GOOGL", "MSFT"])
    def test_corrupted_counts_yield_no_implied_expectations(self, ticker):
        from analysis.expectation import ExpectationAnalyzer
        from data.share_class import assess_share_basis

        data = self._corrupt(ticker)
        assert assess_share_basis(data).blocks_per_share, "fixture is not corrupted"

        ie = ExpectationAnalyzer().implied_expectations(data, _profile(data))
        assert ie.implied_operating_margin is None
        assert ie.implied_wacc is None
        assert ie.implied_terminal_growth is None
        assert ie.implied_fcf_cagr is None
        assert any("股数口径" in n for n in ie.notes)

    @pytest.mark.parametrize("ticker", ["GOOGL", "MSFT"])
    def test_healthy_counts_still_produce_implied_expectations(self, ticker):
        from analysis.expectation import ExpectationAnalyzer
        from data.share_class import assess_share_basis

        data = _load(ticker)
        assert not assess_share_basis(data).blocks_per_share

        ie = ExpectationAnalyzer().implied_expectations(data, _profile(data))
        assert ie.implied_operating_margin is not None
        # T18 RDCF: GOOGL/MSFT have healthy share counts but their projection
        # FCF does not reconcile with reported FCF, so the economic gate refuses
        # SOLVED. The share basis is still healthy and implied drivers exist.
        assert ie.reverse_dcf_status in (
            "Solved",
            "Data Inconsistent (FCF Caliber)",
            "FCF Reconciliation Uncertainty (Projection vs Reported)",
            "Negative Base FCF (CapEx/Investment Cycle)",
        )

    def test_the_analyzer_no_longer_calls_calculate_directly(self):
        import inspect

        from analysis.expectation import ExpectationAnalyzer

        src = inspect.getsource(ExpectationAnalyzer.implied_expectations)
        # T18-A08: ``run`` now also receives ``valuation_cutoff=``, so match the
        # call prefix rather than the exact closed-arg form. The guarantee is
        # unchanged: the gated entry point ``run`` is used, never ``calculate``.
        assert ".run(data, profile" in src, (
            "implied_expectations bypasses the gated entry point again"
        )
        assert ".calculate(" not in src, (
            "implied_expectations must not call calculate() directly"
        )


class TestEconomicAnchorDoesNotInventAClassError:
    """The economic anchor may *block* on any absurd multiple, but only a market
    cap that is too small for the fundamentals is evidence about share identity.
    A genuine valuation extreme (near-zero earnings, asset-light book) trips both
    ratios on the high side and used to be reported as a "confirmed" unit/class
    mismatch — an economic anomaly disguised as a data error.
    """

    def test_high_side_extremes_block_but_are_not_confirmed(self):
        import copy

        from data.share_class import assess_share_basis, build_profile

        data = copy.deepcopy(_load("MSFT"))
        # Real multiples, real market cap: P/E 1200x and P/B 120x, ROE ≈ 10%.
        data.ttm.net_income = data.market.market_cap / 1200.0
        data.market.book_value = data.market.market_cap / 120.0

        a = assess_share_basis(data, profile=build_profile(data))
        assert a.blocks_per_share, "an absurd multiple must still be withheld"
        assert a.reason_code.value == "unit_anomaly_unconfirmed", (
            "a high-side valuation extreme was reported as a confirmed class mismatch"
        )
        assert a.confidence == "unverified"
        assert "not the same unit or share class" not in a.reasons[0]

    def test_low_side_corroboration_still_confirms(self):
        import copy

        from data.share_class import assess_share_basis, build_profile

        data = copy.deepcopy(_load("MSFT"))
        # Market cap (and its share count) understated by 1000x — both ratios
        # collapse far below band, which is the unit-error signature.
        data.market.market_cap /= 1000.0
        data.market.shares_outstanding /= 1000.0

        a = assess_share_basis(data, profile=build_profile(data))
        assert a.blocks_per_share
        assert a.reason_code.value == "confirmed_mismatch"
        assert a.confidence == "confirmed"

    def test_a_structural_class_signal_still_confirms_a_lone_anomaly(self):
        from data.share_class import assess_share_basis

        a = assess_share_basis(_load("BRK-B"))
        assert a.reason_code.value == "confirmed_mismatch"
        assert a.confidence == "confirmed"


class TestSensitivityMatricesAreGated:
    """Both sensitivity matrices divide an equity value by ``shares_outstanding``
    in every cell, so a dual-class unit error scales the whole grid. They used to
    compute per-share cells with no gate at all — for a non-financial dual-class
    issuer the report carried $904k–$2.25M per share. (BRK-B was masked only by
    an unrelated financial-institution check that suppresses the section.)
    """

    @staticmethod
    def _corrupt(ticker: str):
        import copy

        data = copy.deepcopy(_load(ticker))
        data.market.shares_outstanding /= 1000.0
        data.market.market_cap /= 1000.0
        if getattr(data.ttm, "shares_outstanding", None):
            data.ttm.shares_outstanding /= 1000.0
        return data

    @pytest.mark.parametrize("builder", ["wacc_vs_terminal_growth", "growth_vs_margin"])
    def test_blocked_basis_yields_no_per_share_cells(self, builder):
        from analysis.sensitivity import SensitivityAnalyzer
        from data.share_class import assess_share_basis

        data = self._corrupt("GOOGL")
        assert assess_share_basis(data).blocks_per_share

        sm = getattr(SensitivityAnalyzer(), builder)(data, _profile(data))
        assert sm.blocked_reason, "matrix was not withheld"
        assert sm.values == [], f"{builder} still carries per-share cells"

    @pytest.mark.parametrize("builder", ["wacc_vs_terminal_growth", "growth_vs_margin"])
    def test_blocked_matrix_renders_a_withheld_notice(self, builder):
        from analysis.sensitivity import SensitivityAnalyzer
        from reporting.dashboard import ValuationReportBuilder

        data = self._corrupt("GOOGL")
        sm = getattr(SensitivityAnalyzer(), builder)(data, _profile(data))
        rendered = ValuationReportBuilder._sensitivity_section(sm, _profile(data))
        assert "已撤下" in rendered
        # No per-share *figure* may survive (the title legitimately names the
        # unit, so match formatted amounts, not the bare "$").
        assert not re.search(r"\$\s?[\d,]+(?:\.\d+)?", rendered), (
            "a withheld matrix printed a dollar figure"
        )

    @pytest.mark.parametrize("builder", ["wacc_vs_terminal_growth", "growth_vs_margin"])
    def test_healthy_name_keeps_a_full_matrix(self, builder):
        from analysis.sensitivity import SensitivityAnalyzer

        data = _load("MSFT")
        sm = getattr(SensitivityAnalyzer(), builder)(data, _profile(data))
        assert not sm.blocked_reason
        cells = [v for row in sm.values for v in row if v is not None]
        assert cells, f"{builder} produced no cells for a healthy name"


class TestReverseDcfBasisFailureIsNotAMathFailure:
    """Reverse DCF cannot converge on a corrupted share count and reports
    ``No Solution In Range`` — a maths verdict for a data problem. Both the
    bucket accounting and the rendered label must attribute it to the basis.
    """

    @staticmethod
    def _corrupt(ticker: str):
        import copy

        data = copy.deepcopy(_load(ticker))
        data.market.shares_outstanding /= 1000.0
        data.market.market_cap /= 1000.0
        if getattr(data.ttm, "shares_outstanding", None):
            data.ttm.shares_outstanding /= 1000.0
        return data

    def test_reverse_dcf_status_is_share_driven_not_mathematical(self):
        from models.reverse_dcf import ReverseDCFModel

        # NVDA is a genuinely healthy control: positive base FCF and reconciled
        # projection FCF. GOOGL is now refused by the T18 economic gate for a
        # different reason (FCF caliber), so it cannot serve as the control.
        healthy = ReverseDCFModel().run(_load("NVDA"), _profile(_load("NVDA")))
        assert healthy.status.value == "Solved"

        corrupt = self._corrupt("GOOGL")
        blocked = ReverseDCFModel().run(corrupt, _profile(corrupt))
        assert blocked.status.value == "No Solution In Range"
        assert (blocked.share_basis or {}).get("blocks_per_share"), (
            "the failure carries no share-basis verdict, so it cannot be attributed"
        )

    def test_agreement_buckets_a_share_driven_failure_as_blocked(self):
        from analysis.model_agreement import ModelAgreementAnalyzer
        from models.router import ModelRouter

        data = self._corrupt("GOOGL")
        ag = ModelAgreementAnalyzer().analyze(
            ModelRouter().run_all(data, _profile(data)), data
        )
        assert ag.n_failed == 0, f"a basis block is still counted as a failure: {ag.failed_models}"
        assert "ReverseDCF" in [n for n, _ in ag.share_basis_blocked_models]

    def test_rendered_model_label_never_shows_a_maths_verdict(self):
        from models.router import ModelRouter
        from reporting.dashboard import ValuationReportBuilder

        data = self._corrupt("GOOGL")
        rendered = ValuationReportBuilder._valuation_section(
            ModelRouter().run_all(data, _profile(data)), data
        )
        assert "不可解" not in rendered, "a share-basis block is labelled as a maths failure"
        assert "股数口径" in rendered


class TestDownstreamConsumersKeepTheDistinction:
    """Every consumer that tallies model outcomes must keep a basis block out of
    its "failed" bucket. Otherwise a data-identity problem is reported to the
    reader as a mathematical failure — the §1 misclassification again, one layer
    further out."""

    def test_agreement_buckets_a_basis_block_apart_from_failures(self):
        from analysis.model_agreement import ModelAgreementAnalyzer
        from models.router import ModelRouter

        data = _load("BRK-B")
        profile = _profile(data)
        results = ModelRouter().run_all(data, profile)
        ma = ModelAgreementAnalyzer().analyze(
            results, data.market.current_price, data=data, profile=profile
        )
        blocked = {n for n, _ in ma.share_basis_blocked_models}
        failed = {n for n, _ in ma.failed_models}
        assert blocked, "no model was recorded as basis-blocked"
        assert not (blocked & failed), (
            f"a basis block was also counted as a math failure: {blocked & failed}"
        )
        assert ma.n_share_basis_blocked == len(blocked)
        assert ma.n_failed == len(failed)

    def test_agreement_denominator_excludes_basis_blocked_models(self):
        """The applicable denominator must not be inflated by models that could
        not produce a usable per-share figure."""
        from analysis.model_agreement import ModelAgreementAnalyzer
        from models.router import ModelRouter

        data = _load("BRK-B")
        profile = _profile(data)
        results = ModelRouter().run_all(data, profile)
        ma = ModelAgreementAnalyzer().analyze(
            results, data.market.current_price, data=data, profile=profile
        )
        assert ma.n_applicable == 0
        assert ma.n_applicable == (
            ma.n_total - ma.n_not_applicable - ma.n_display_only
            - ma.n_share_basis_blocked
        )

    def test_agreement_reports_no_consensus_for_a_blocked_name(self):
        from analysis.model_agreement import ModelAgreementAnalyzer
        from models.router import ModelRouter

        data = _load("BRK-B")
        profile = _profile(data)
        results = ModelRouter().run_all(data, profile)
        ma = ModelAgreementAnalyzer().analyze(
            results, data.market.current_price, data=data, profile=profile
        )
        assert ma.median_value is None, (
            "a consensus value was produced from a blocked share basis"
        )
        assert any("股数口径" in n for n in ma.notes)


class TestMachineReadableSurface:
    """The gate's verdict must be available to a machine consumer (an API, a
    JSON export, a monitoring job) — not only as prose in a note."""

    def test_describe_is_correct(self):
        from data.share_class import describe

        d = describe(_load("BRK-B"))
        assert d["gate_status"] == "mismatch"
        assert d["reason_code"] == "confirmed_mismatch"
        assert d["blocks_per_share"] is True
        assert "ticker_suffix" in d["signals"]
        assert d["conversion_ratio"] is None
        assert d["ratio_usable"] is False
        assert d["confidence"] == "confirmed"
        assert "P/E" in d["anomalies"]

    def test_describe_carries_the_reason_code_and_evidence(self):
        """A machine consumer needs the *why*, not just a boolean: the reason
        code separates a confirmed mismatch from an unverifiable basis, and the
        evidence list says what was actually observed."""
        from data.share_class import describe

        d = describe(_load("BRK-B"))
        assert set(d) >= {
            "gate_status", "reason_code", "blocks_per_share", "reason",
            "signals", "evidence_sources", "anomalies", "confidence",
        }
        assert d["reason_code"] in {
            "consistent", "confirmed_mismatch",
            "multi_class_unverified", "unit_anomaly_unconfirmed",
        }
        assert d["evidence_sources"], "no evidence recorded"

    def test_model_result_carries_the_structured_verdict(self):
        """The verdict must ride on the result object every consumer already
        holds, so no consumer has to parse a note string."""
        from models.multiples import PEModel

        data = _load("BRK-B")
        r = PEModel().run(data, _profile(data))
        assert r.share_basis is not None
        assert r.share_basis["gate_status"] == "mismatch"
        assert r.share_basis["blocks_per_share"] is True
        assert r.share_basis["reason_code"] == "confirmed_mismatch"

    def test_scenario_carries_the_structured_verdict(self):
        from analysis.scenario import ScenarioAnalyzer

        data = _load("BRK-B")
        scenarios = ScenarioAnalyzer().run_all(data, _profile(data))
        assert scenarios
        for sv in scenarios.values():
            assert sv.share_basis is not None, "scenario lost the gate verdict"
            assert sv.share_basis["blocks_per_share"] is True
            assert sv.blocked is True

    def test_consistent_result_also_carries_a_verdict(self):
        """Absence of a verdict must not be how "fine" is expressed — a consumer
        needs to distinguish 'verified consistent' from 'never checked'."""
        from models.multiples import PEModel

        data = _load("MSFT")
        r = PEModel().run(data, _profile(data))
        assert r.share_basis is not None
        assert r.share_basis["gate_status"] == "consistent"
        assert r.share_basis["blocks_per_share"] is False

    def test_describe_is_wired_into_a_production_output(self):
        """The verdict must reach a machine-readable production surface, not
        only a note string."""
        import inspect

        from reporting import dashboard
        from telegram_bot import telegram_bot

        blob = inspect.getsource(dashboard) + inspect.getsource(telegram_bot)
        assert "share_basis" in blob, (
            "gate verdict never reaches a machine-readable output"
        )

    def test_report_emits_a_parseable_gate_artifact(self):
        """A downstream job must be able to read the verdict as JSON from the
        rendered report, with no Chinese-prose parsing."""
        import json
        import re

        from models.router import ModelRouter
        from reporting.dashboard import ValuationReportBuilder as V

        data = _load("BRK-B")
        profile = _profile(data)
        results = ModelRouter().run_all(data, profile)
        section = V._share_basis_section(results, {})
        assert section, "no share-basis section was rendered"

        block = re.search(r"```json\n(.*?)\n```", section, re.S)
        assert block, "the verdict was not emitted as a JSON block"
        payload = json.loads(block.group(1))

        gate = payload["share_basis_gate"]
        assert gate["blocks_per_share"] is True
        assert gate["reason_code"] == "confirmed_mismatch"
        assert gate["confidence"] == "confirmed"
        assert "P/E" in gate["anomalies"]
        assert gate["affected"], "the artifact does not say which models were hit"
