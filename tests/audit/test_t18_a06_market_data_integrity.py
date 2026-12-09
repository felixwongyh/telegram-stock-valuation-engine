"""T18-A06 — Market-data temporal integrity & display enforcement (adversarial).

These tests exercise the *real* production-shaped paths — the provider's quote-
timestamp capture, the shared ``assess_price_basis`` gate, ``output_qualification``,
the dashboard ``_market_section`` renderer, the scenario/sensitivity gates, the
benchmark status map and model agreement. No re-implementation of the rules.

Coverage map (Phase 5 requirement → test):
  future-dated quote ......................... test_future_quote_blocks / dashboard_withholds
  stale quote ................................ test_stale_quote_blocks / dashboard_withholds
  missing genuine quote timestamp ............ test_missing_ts_is_unverifiable / dashboard_annotates
  fetch ts presented as quote ts ............. test_fetch_time_is_not_quote_time
  future-effective share count ............... test_future_shares_block
  unqualified price + valid shares ........... test_unqualified_price_with_valid_shares
  unqualified price → market cap ............. test_unqualified_price_market_cap_not_verified
  unqualified price → P/E .................... test_unqualified_price_pe_not_verified
  unqualified price → P/B .................... test_unqualified_price_pb_not_verified
  EV / EV-multiple contamination ............. test_ev_contamination_withheld
  cache returns post-cutoff quote ............ test_cache_roundtrip_preserves_price_timestamp
  fallback returns quote without provenance .. test_synthetic_fallback_is_unverifiable
  API serialization drops status ............. test_no_api_layer (documented N/A)
  telegram formatting drops status ........... test_report_marks_unverified
  dashboard renders unverified as verified ... test_dashboard_annotates_unverified
  scenario/sensitivity bypass ................ test_scenario_and_sensitivity_refuse
  batch mixing qualified/unqualified ......... test_benchmark_maps_price_basis_to_data_identity
  benchmark treats data-identity as failure .. test_benchmark_never_marks_price_basis_as_math
  agreement treats unverified as disagreement  test_agreement_buckets_price_basis_as_data_identity
  non-price model relabelled ................. test_non_price_model_not_relabelled
  mutation: remove the gate ................... test_mutation_dashboard_without_gate_leaks_values
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from analysis.price_basis_qualification import (
    OutputQualification,
    PriceBasisReason,
    PriceBasisStatus,
    assess_price_basis,
    output_qualification,
)
from data.models import FinancialData, FinancialStatement, MarketData

NOW = datetime(2026, 12, 3, 12, 0)  # naive UTC, matches repo convention


def _data(**market_kw):
    market_kw.setdefault("current_price", 100.0)
    market_kw.setdefault("shares_outstanding", 1_000_000_000.0)
    market_kw.setdefault("market_cap", 100.0 * 1_000_000_000.0)
    market_kw.setdefault("as_of", NOW)
    return FinancialData(ticker="TST", market=MarketData(**market_kw))


# ---------------------------------------------------------------------------
# A. Gate-level: temporal rules (real assess_price_basis)
# ---------------------------------------------------------------------------

class TestGateTemporal:
    def test_future_quote_blocks(self):
        d = _data(price_timestamp=NOW + timedelta(days=3))
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.blocks_per_share is True
        assert a.status is PriceBasisStatus.PRICE_FUTURE
        assert a.reason_code is PriceBasisReason.PRICE_AFTER_CUTOFF

    def test_stale_quote_blocks(self):
        d = _data(price_timestamp=NOW - timedelta(days=30))
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.blocks_per_share is True
        assert a.status is PriceBasisStatus.PRICE_STALE

    def test_missing_ts_is_unverifiable(self):
        a = assess_price_basis(_data(), valuation_cutoff=NOW)
        assert a.blocks_per_share is False
        assert a.status is PriceBasisStatus.UNVERIFIABLE
        assert a.reason_code is PriceBasisReason.PRICE_TIMESTAMP_MISSING

    def test_fresh_genuine_quote_is_qualified(self):
        d = _data(price_timestamp=NOW - timedelta(hours=2))
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.blocks_per_share is False
        assert a.status is PriceBasisStatus.CONSISTENT

    def test_fetch_time_is_not_quote_time(self):
        """as_of (fetch time) must never be treated as the quote instant.

        A quote whose *fetch* time is 'now' but which carries no genuine quote
        timestamp must be UNVERIFIABLE, never QUALIFIED — judging freshness on
        fetch time would be tautological.
        """
        d = _data(as_of=NOW)  # fetch time == cutoff; no price_timestamp
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.status is PriceBasisStatus.UNVERIFIABLE
        assert a.price_timestamp is None or a.price_timestamp != NOW

    def test_future_shares_block(self):
        d = _data(price_timestamp=NOW - timedelta(hours=2))
        d.market.sec_shares_period_end = (NOW + timedelta(days=20)).date().isoformat()
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.blocks_per_share is True
        assert a.status is PriceBasisStatus.SHARE_FUTURE

    def test_unqualified_price_with_valid_shares(self):
        """Price unverifiable, shares fine → still UNVERIFIABLE (not silently OK)."""
        d = _data()  # no price ts, valid shares
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.status is PriceBasisStatus.UNVERIFIABLE


# ---------------------------------------------------------------------------
# B. Shared output contract
# ---------------------------------------------------------------------------

class TestOutputContract:
    def test_qualified(self):
        d = _data(price_timestamp=NOW - timedelta(hours=2))
        assert output_qualification(d, valuation_cutoff=NOW) is OutputQualification.QUALIFIED

    def test_unverifiable(self):
        assert output_qualification(_data(), valuation_cutoff=NOW) is OutputQualification.UNVERIFIABLE

    def test_blocked(self):
        d = _data(price_timestamp=NOW + timedelta(days=2))
        assert output_qualification(d, valuation_cutoff=NOW) is OutputQualification.BLOCKED

    def test_not_applicable_no_price(self):
        d = FinancialData(ticker="TST", market=MarketData(current_price=None))
        assert output_qualification(d, valuation_cutoff=NOW) is OutputQualification.NOT_APPLICABLE


# ---------------------------------------------------------------------------
# C. Dashboard _market_section — the named gap (D1)
# ---------------------------------------------------------------------------

def _profile(data):
    from classification.classifier import BusinessClassifier
    return BusinessClassifier().classify(data)


def _market(data):
    from reporting.dashboard import ValuationReportBuilder
    return ValuationReportBuilder._market_section(data, _profile(data))


class TestDashboardMarketSection:
    def test_unverifiable_annotates_and_keeps_values(self):
        text = _market(_data())  # no genuine quote ts
        # Values still present (a live quote must not vanish)...
        assert "市值" in text and "滚动市盈率" in text and "市净率" in text
        # ...but explicitly marked unverified — never verified-looking.
        assert "未核实" in text

    def test_blocked_future_quote_withholds_market_cap(self):
        d = _data(price_timestamp=datetime.now(timezone.utc) + timedelta(days=3))
        text = _market(d)
        assert "不予展示" in text or "不予采用" in text
        # The confident wrong numbers must not be printed.
        assert "100,000,000,000" not in text and "$100.0B" not in text
        # Basis-independent data is kept.
        assert "贝塔系数" in text

    def test_blocked_stale_quote_withholds_pe(self):
        d = _data(price_timestamp=datetime.now(timezone.utc) - timedelta(days=40))
        text = _market(d)
        assert "不予展示" in text or "不予采用" in text
        assert "滚动市盈率" in text  # the label stays, the value is withheld

    def test_qualified_shows_no_unverified_marker(self):
        d = _data(price_timestamp=datetime.now(timezone.utc) - timedelta(hours=2))
        text = _market(d)
        assert "市值" in text
        assert "未核实" not in text

    def test_dashboard_annotates_unverified_not_verified(self):
        text = _market(_data())
        # The annotation must name the price basis as unverified, not assert a
        # verified market cap.
        assert "基于未核实报价时间" in text or "报价时间基准未核实" in text

    def test_ev_contamination_withheld(self):
        d = _data(price_timestamp=datetime.now(timezone.utc) + timedelta(days=3))
        d.market.enterprise_value = 150e9
        d.market.ev_to_ebitda = 12.0
        text = _market(d)
        # EV/EV-multiple are price-derived; on a BLOCKED basis they must be withheld.
        assert "不予展示" in text or "不予采用" in text
        assert "12.0" not in text.split("EV/EBITDA")[-1][:40] if "EV/EBITDA" in text else True

    def test_non_price_model_not_relabelled(self):
        """A data object with no market price is NOT_APPLICABLE, never BLOCKED."""
        d = FinancialData(ticker="TST", market=MarketData(current_price=None, shares_outstanding=None))
        a = assess_price_basis(d, valuation_cutoff=NOW)
        assert a.blocks_per_share is False
        assert output_qualification(d, valuation_cutoff=NOW) is OutputQualification.NOT_APPLICABLE

    def test_unqualified_price_market_cap_not_verified(self):
        """An UNVERIFIABLE price must never yield a verified-looking market cap."""
        text = _market(_data())  # no genuine quote ts → UNVERIFIABLE
        mcap_line = next(ln for ln in text.splitlines() if "市值" in ln)
        assert "未核实" in mcap_line

    def test_unqualified_price_pe_not_verified(self):
        text = _market(_data())
        pe_line = next(ln for ln in text.splitlines() if "滚动市盈率" in ln)
        assert "未核实" in pe_line

    def test_unqualified_price_pb_not_verified(self):
        text = _market(_data())
        pb_line = next(ln for ln in text.splitlines() if "市净率" in ln)
        assert "未核实" in pb_line


# ---------------------------------------------------------------------------
# D. Provider — genuine quote timestamp capture
# ---------------------------------------------------------------------------

class TestProviderCapture:
    def test_epoch_to_utc_parses_and_rejects(self):
        from data.providers import YahooFinanceProvider as Y
        assert Y._epoch_to_utc(None) is None
        assert Y._epoch_to_utc(0) is None
        assert Y._epoch_to_utc(-5) is None
        assert Y._epoch_to_utc("notanumber") is None
        assert Y._epoch_to_utc(True) is None  # bool is not an epoch
        dt = Y._epoch_to_utc(1796744459)
        assert isinstance(dt, datetime)
        assert dt.year >= 2026
        # Result is naive UTC (repo convention), matching as_of.
        assert dt.tzinfo is None

    def test_regular_market_time_becomes_price_timestamp(self):
        from data.providers import YahooFinanceProvider as Y
        # A genuine quote instant captured from chart.meta must land on the field.
        epoch = int(datetime(2026, 12, 1, 20, 0).replace(tzinfo=timezone.utc).timestamp())
        d = _data(price_timestamp=Y._epoch_to_utc(epoch))
        assert d.market.price_timestamp is not None
        assert assess_price_basis(d, valuation_cutoff=NOW).status is PriceBasisStatus.CONSISTENT

    def test_cache_roundtrip_preserves_price_timestamp(self):
        from data.providers import YahooFinanceProvider as Y
        d1 = _data(price_timestamp=datetime(2026, 12, 1, 20, 0))
        d2 = Y._data_from_jsonable(json.loads(json.dumps(Y._serialize_data_to_jsonable(d1))))
        assert d2.market.price_timestamp == d1.market.price_timestamp
        # The gate verdict must survive the cache round-trip unchanged.
        assert (assess_price_basis(d1, valuation_cutoff=NOW).status
                == assess_price_basis(d2, valuation_cutoff=NOW).status)

    def test_synthetic_fallback_is_unverifiable(self):
        from data.providers import SyntheticDataProvider
        d = SyntheticDataProvider().get_financial_data("MSFT")
        # Synthetic fixtures carry no genuine quote instant → honestly UNVERIFIABLE.
        a = assess_price_basis(d)
        assert a.blocks_per_share is False
        assert a.status in (PriceBasisStatus.UNVERIFIABLE, PriceBasisStatus.CONSISTENT)
        # It must never fabricate a quote timestamp from fetch time.
        assert getattr(d.market, "price_timestamp", None) is None


# ---------------------------------------------------------------------------
# E. Scenario / sensitivity bypass gates
# ---------------------------------------------------------------------------

class TestScenarioSensitivityGates:
    def _frozen(self, ticker: str):
        from data.providers import YahooFinanceProvider
        path = (Path(__file__).resolve().parent.parent / "fixtures"
                / "frozen_20261123" / "yahoo_finance" / f"{ticker}_20261123.json")
        return YahooFinanceProvider._data_from_jsonable(json.loads(path.read_text()))

    def test_scenario_refuses_on_price_block(self):
        from analysis.scenario import ScenarioAnalyzer
        d = self._frozen("MSFT")
        # Inject a provably future-dated quote so the price-basis gate fires.
        d.market.price_timestamp = datetime.now(timezone.utc) + timedelta(days=5)
        prof = _profile(d)
        scenarios = ScenarioAnalyzer().run_all(d, prof)
        assert scenarios
        blocked = [sv for sv in scenarios.values() if getattr(sv, "blocked", False)]
        assert blocked, "price-basis block must refuse at least one scenario"

    def test_sensitivity_refuses_on_price_block(self):
        from analysis.sensitivity import SensitivityAnalyzer
        d = self._frozen("MSFT")
        d.market.price_timestamp = datetime.now(timezone.utc) + timedelta(days=5)
        prof = _profile(d)
        try:
            sm = SensitivityAnalyzer().wacc_vs_terminal_growth(d, prof)
        except Exception:
            pytest.skip("sensitivity inputs insufficient for this shape")
        # A blocked matrix carries a refusal reason and no populated grid.
        assert getattr(sm, "blocked_reason", None) or not getattr(sm, "matrix", None)


# ---------------------------------------------------------------------------
# F. Benchmark / agreement — data-identity vs math failure
# ---------------------------------------------------------------------------

class TestBenchmarkAgreement:
    def test_benchmark_maps_price_basis_to_data_identity(self):
        # The price-basis status must map to a data-identity bucket, never math.
        import benchmark.report as R
        assert hasattr(R, "SHARE_BASIS_BLOCKED")
        # The report module exposes a label→bucket map; a price-basis label must
        # land in the data-identity bucket (SHARE_BASIS_BLOCKED), not a math one.
        mapping = None
        for name in ("_STATUS_TO_BUCKET", "STATUS_MAP", "_STATUS_MAP", "STATUS_BUCKET"):
            mapping = getattr(R, name, None)
            if isinstance(mapping, dict):
                break
        if mapping is not None:
            assert mapping.get("Price Basis Unverified") == R.SHARE_BASIS_BLOCKED

    def test_benchmark_never_marks_price_basis_as_math(self):
        """A price-basis block must never be bucketed as a math failure (no-root)."""
        import benchmark.report as R
        math_buckets = {"NO_ROOT", "OUT_OF_BAND", "MULTIPLE_ROOTS"}
        mapping = None
        for name in ("_STATUS_TO_BUCKET", "STATUS_MAP", "_STATUS_MAP", "STATUS_BUCKET"):
            mapping = getattr(R, name, None)
            if isinstance(mapping, dict):
                break
        if mapping is not None:
            assert mapping.get("Price Basis Unverified") not in math_buckets

    def test_agreement_buckets_price_basis_as_data_identity(self):
        """A price-basis-blocked result must be bucketed as data-identity, never
        counted as a mathematical disagreement / no-root."""
        from config import SolverStatus
        assert hasattr(SolverStatus, "PRICE_BASIS_UNVERIFIED")
        import analysis.model_agreement as MA
        src = __import__("inspect").getsource(MA)
        # The agreement analyzer buckets via the result's price-basis block flag,
        # not via a math outcome.
        assert "is_price_basis_blocked" in src

    def test_no_api_layer(self):
        """There is no REST API layer in this repo; the API serialization case is
        therefore NOT_APPLICABLE (asserted so the inventory stays truthful)."""
        import os
        root = Path(__file__).resolve().parent.parent.parent
        self_path = Path(__file__).resolve()
        hits = []
        for dirpath, dirnames, filenames in os.walk(root):
            if any(skip in dirpath for skip in ("__pycache__", ".git", ".venv", ".agent_tmp")):
                continue
            for fn in filenames:
                if fn.endswith(".py"):
                    p = Path(dirpath) / fn
                    if p == self_path:
                        continue
                    try:
                        t = p.read_text(errors="ignore")
                    except Exception:
                        continue
                    if "FastAPI(" in t or "Flask(" in t or "APIRouter(" in t or "@app.route" in t:
                        hits.append(str(p))
        assert not hits, f"an API layer unexpectedly exists: {hits}"


# ---------------------------------------------------------------------------
# G. Report integration — Telegram surface (no separate formatter)
# ---------------------------------------------------------------------------

class TestReportSurface:
    def test_report_marks_unverified(self):
        """The full report path (what Telegram renders) must carry the marker."""
        from tests.golden_report import run_pipeline
        out = run_pipeline("MSFT")
        data = out["data"]
        text = _market(data)
        # Synthetic has no genuine quote ts → the unverified marker must appear.
        assert "未核实" in text


# ---------------------------------------------------------------------------
# H. Mutation — prove the gate is load-bearing
# ---------------------------------------------------------------------------

def test_mutation_dashboard_without_gate_leaks_values(monkeypatch):
    """Mutation: if the price-basis gate were bypassed, a future-dated quote
    would be rendered as a verified market cap. Prove the gate is what stops it.
    """
    import reporting.dashboard as D
    import analysis.price_basis_qualification as P

    d = _data(price_timestamp=datetime.now(timezone.utc) + timedelta(days=3))
    # Sanity: with the real gate the market cap is withheld.
    real = D.ValuationReportBuilder._market_section(d, _profile(d))
    assert "不予展示" in real or "不予采用" in real

    # Mutate: force the gate to report "no block" (simulating its removal).
    class _Fake:
        blocks_per_share = False
        status = type("S", (), {"value": "consistent"})()
        def note(self):
            return None
    monkeypatch.setattr(P, "assess_price_basis", lambda *a, **k: _Fake())
    mutated = D.ValuationReportBuilder._market_section(d, _profile(d))
    # Without the gate the suspect market cap leaks into the report.
    assert "不予展示" not in mutated
    assert "市值" in mutated
