"""T07 — Evidence quality.

A status is only as good as the evidence behind it. For every warning the engine
emits, the reader must be able to see *why*: which input tripped it and what the
numbers were. A DATA_QUALITY_WARNING with no recorded evidence is an
unfalsifiable claim.

This suite checks the four names the frozen universe actually flags
(DUK, GOOGL, META, ORCL) plus the structural invariants:

  * a warning's `fcf_base_quality` names a reason and carries its inputs,
  * the reason agrees with the arithmetic (negative base <=> negative_base_fcf,
    high capex intensity <=> heavy_capex),
  * the evidence survives the trip into `TickerReport`,
  * the FCF source says which convention produced the base.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from benchmark.report import build_entry
from classification.classifier import BusinessClassifier
from data.normalizer import FinancialNormalizer
from data.providers import YahooFinanceProvider
from data.validator import DataValidator
from models.reverse_dcf import ReverseDCFModel

_CACHE = Path(__file__).resolve().parents[2] / ".cache" / "yahoo_finance"

pytestmark = pytest.mark.skipif(
    not _CACHE.is_dir(), reason="frozen cache not present"
)

WARNING_NAMES = ["DUK", "GOOGL", "META", "ORCL"]


def _load(ticker):
    os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")
    os.environ.setdefault("UVE_FREEZE_CACHE", "1")
    d = asyncio.run(YahooFinanceProvider().get_financial_data(ticker))
    d = FinancialNormalizer.normalize_all(d)
    d = DataValidator.validate(d)
    return d, BusinessClassifier().classify(d)


@pytest.fixture(scope="module")
def warned():
    out = {}
    for t in WARNING_NAMES:
        d, p = _load(t)
        out[t] = ReverseDCFModel().calculate(d, p)
    return out


def test_every_warning_carries_a_reason_and_its_inputs(warned):
    for t, r in warned.items():
        q = r.breakdown.get("fcf_base_quality") or {}
        assert q, f"{t}: DATA_QUALITY_WARNING with no evidence block"
        assert q.get("reason"), f"{t}: evidence block has no reason"
        assert "base_fcf" in q, f"{t}: evidence block omits the base FCF"
        assert "operating_cash_flow" in q, f"{t}: evidence block omits OCF"
        assert "capex" in q, f"{t}: evidence block omits capex"
        assert q.get("note"), f"{t}: evidence block has no human note"


def test_negative_base_reason_matches_arithmetic(warned):
    for t, r in warned.items():
        q = r.breakdown["fcf_base_quality"]
        base = q.get("base_fcf")
        if q["reason"] == "negative_base_fcf":
            assert base is not None and base < 0, (
                f"{t}: reason says negative base but base_fcf={base}"
            )
        if base is not None and base < 0:
            assert q["reason"] == "negative_base_fcf", (
                f"{t}: negative base but reason={q['reason']}"
            )


def test_heavy_capex_reason_matches_intensity(warned):
    for t, r in warned.items():
        q = r.breakdown["fcf_base_quality"]
        if q["reason"] == "heavy_capex":
            ratio = q.get("capex_to_ocf")
            assert ratio is not None and ratio >= 0.5, (
                f"{t}: heavy_capex but capex/OCF={ratio}"
            )
            assert q.get("base_fcf") is not None and q["base_fcf"] > 0


def test_warning_evidence_survives_into_ticker_report():
    """End to end through the REAL collector, not a hand-built facts dict."""
    from benchmark.collector import collect

    for t in WARNING_NAMES:
        facts = asyncio.run(collect(t)).to_dict()
        assert facts.get("rd_growth_band_verdict") == "DATA_QUALITY_WARNING", (
            f"{t}: collector did not reproduce the warning"
        )
        entry = build_entry(t, facts)
        assert entry.fcf_base_quality.get("reason"), (
            f"{t}: evidence lost between breakdown and TickerReport"
        )
        assert entry.fcf_base_quality.get("base_fcf") is not None
        assert entry.fcf_source, f"{t}: FCF convention not recorded"


def test_fcf_source_names_the_convention(warned):
    for t, r in warned.items():
        src = r.breakdown.get("fcf_source")
        assert src in ("reported", "derived_ocf_capex") or \
            src.endswith("+sbc_normalized"), f"{t}: unknown fcf_source {src!r}"


def test_no_warning_is_emitted_without_evidence(warned):
    """The converse: no name outside the flagged set gets a warning block."""
    for t in ("MSFT", "KO"):
        d, p = _load(t)
        r = ReverseDCFModel().calculate(d, p)
        assert r.breakdown.get("growth_band_verdict") != "DATA_QUALITY_WARNING", (
            f"{t}: unexpectedly flagged as DATA_QUALITY_WARNING"
        )
