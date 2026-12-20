"""T03 — Financial-data integrity and status correctness across the universe.

Runs every frozen-snapshot ticker through the full pipeline (provider ->
normalizer -> validator -> classifier -> reverse DCF -> report status) and checks
two things at scale:

1. **No false SOLVED.** A ticker reported `SOLVED` must have a within-band
   growth verdict. This is the mandate, enforced over the whole 49-name set.
2. **Stable status snapshot.** The per-ticker final status matches a committed
   golden file, so an accidental change in any ticker's classification is caught.

The golden file (`t03_status_golden.json`) was captured after the KI-02 fix and
manually spot-checked. If a change to the model legitimately moves a status, the
golden file must be updated *in the same commit* with a justification — never
silently regenerated to make the test pass.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest

from analysis.final_qualification import FINAL_QUALIFICATION_SCHEMA
from benchmark.report import SOLVED, _final_status
from config import GrowthBandVerdict

CACHE = Path(__file__).resolve().parents[2] / ".cache" / "yahoo_finance"
GOLDEN = Path(__file__).with_name("t03_status_golden.json")


def _cache_dir() -> Path:
    """Runtime cache dir: an isolated test cache when set, else ``CACHE``.

    The isolation fixture points ``UVE_ISOLATED_CACHE`` at a temp copy of the
    committed fixtures, so a stale/extra file in the developer's ``.cache``
    (e.g. a re-fetched ``AMD_20261123.json``) cannot change the pinned universe.
    """
    override = os.environ.get("UVE_ISOLATED_CACHE")
    return Path(override) if override else CACHE


pytestmark = pytest.mark.skipif(
    not _cache_dir().is_dir(), reason="frozen yahoo_finance cache not present"
)


def _tickers() -> list[str]:
    """Tickers from the *pinned* snapshot only.

    A bare ``*_*.json`` glob mixes vintages: once a later run leaves e.g.
    ``AMD_20261206.json`` in the directory, a pinned-20261123 run would pick AMD
    up and then fail the frozen-read for it (AMD has no 20261123 file). Worse, a
    ticker present in both vintages would be silently read at the wrong date.
    Scoping the glob to the snapshot id keeps the universe equal to what the
    frozen run can actually load (KI-05).
    """
    from data.providers import resolve_snapshot_id

    snapshot = resolve_snapshot_id()
    out = []
    for f in sorted(_cache_dir().glob(f"*_{snapshot}.json")):
        name = f.name.rsplit("_", 1)[0]
        if not name.startswith("^"):  # ^TNX is the risk-free rate, not a company
            out.append(name)
    return out


@pytest.fixture(scope="module")
def universe():
    """One pass over every ticker: {ticker: (solver_status, band_verdict, final_status)}."""
    from classification.classifier import BusinessClassifier
    from data.normalizer import FinancialNormalizer
    from data.providers import YahooFinanceProvider
    from data.validator import DataValidator
    from models.reverse_dcf import ReverseDCFModel

    os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")
    os.environ.setdefault("UVE_FREEZE_CACHE", "1")
    provider = YahooFinanceProvider()
    model = ReverseDCFModel()
    out = {}
    for t in _tickers():
        data = asyncio.run(provider.get_financial_data(t))
        data = FinancialNormalizer.normalize_all(data)
        data = DataValidator.validate(data)
        profile = BusinessClassifier().classify(data)
        r = model.calculate(data, profile)
        bd = r.breakdown
        facts = {
            "ticker": t,
            "rd_status": r.status.value,
            "rd_solver_meta": bd.get("solver_meta") or {},
            "rd_growth_band_verdict": bd.get("growth_band_verdict"),
            # T17/T16-01: the report now refuses SOLVED without a finite implied
            # CAGR, so the fixture must supply the value the real collector does.
            "rd_implied_revenue_cagr": bd.get("implied_revenue_cagr"),
            # T23: the fixture must carry the same M1–M5 evidence contract as
            # the collector; otherwise the report correctly fails closed.
            "qualification_contract_version": FINAL_QUALIFICATION_SCHEMA,
            "rd_economic_validity": bd.get("economic_validity") or {},
            "rd_solved_eligibility": bd.get("solved_eligibility") or {},
            "rd_evidence_qualification": bd.get("evidence_qualification") or {},
            "rd_financial_qualification": bd.get("financial_qualification") or {},
            "rd_fcf_base_quality": bd.get("fcf_base_quality") or {},
            "rd_base_fcf": bd.get("base_fcf"),
            "rd_projection_vs_reported_fcf": bd.get("projection_vs_reported_fcf") or {},
            "price": data.market.current_price,
            "shares_ttm": data.ttm.shares_outstanding if data.ttm else None,
            "revenue": data.ttm.revenue if data.ttm else None,
            "currency_mismatch": list(bd.get("currency_mismatch") or []),
            "price_qualification": bd.get("price_qualification"),
        }
        final, _reason = _final_status(facts, None)
        out[t] = (r.status.value, bd.get("growth_band_verdict"), final)
    return out


def test_universe_is_complete(universe):
    assert len(universe) >= 45, f"only {len(universe)} tickers ran"


def test_no_false_solved(universe):
    """The mandate: a SOLVED ticker must be within its plausibility band."""
    offenders = []
    for t, (_solver, verdict, final) in universe.items():
        if final == SOLVED and verdict != GrowthBandVerdict.WITHIN_BASE_BAND.value:
            offenders.append((t, verdict))
    assert not offenders, f"false SOLVED: {offenders}"


def test_no_ticker_is_blank(universe):
    """§1.1: every ticker carries an explicit status."""
    blank = [t for t, (_s, _v, final) in universe.items() if not final]
    assert not blank, f"blank status: {blank}"


def test_no_ticker_raised(universe):
    bad = [t for t, (s, _v, _f) in universe.items() if str(s).startswith("EXC")]
    assert not bad, f"pipeline raised for: {bad}"


def test_status_matches_golden(universe):
    """Per-ticker final status must match the reviewed golden snapshot."""
    golden = json.loads(GOLDEN.read_text())
    drift = []
    for t, (_solver, _verdict, final) in universe.items():
        want = golden.get(t, {}).get("final_status")
        if want != final:
            drift.append((t, want, final))
    assert not drift, (
        "status drift vs golden (update golden with justification if intended): "
        f"{drift}"
    )
