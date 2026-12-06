"""T11 — Formal regression over the whole universe.

Every other suite samples. This one runs all 49 frozen tickers end to end
(`collect` -> `build_report`) and asserts the aggregate contract holds:

  * no ticker raises, and none lands in DATA_ERROR,
  * every ticker gets an explicit final status,
  * the status distribution is exactly what the snapshot produces (a change
    here means a valuation moved, which must be a deliberate decision, not drift),
  * the run is reproducible: a second pass over a sample agrees bit for bit.

The expected distribution below is the recorded state of the frozen snapshot.
When a real model change moves a number, this table is updated in the same
commit as the change — that is the point of a regression gate.
"""

from __future__ import annotations

import asyncio
import os
from collections import Counter
from pathlib import Path

import pytest

from benchmark.collector import collect
from benchmark.registry import BY_TICKER, tickers
from benchmark.report import build_report

_CACHE = Path(__file__).resolve().parents[2] / ".cache" / "yahoo_finance"

pytestmark = pytest.mark.skipif(
    not _CACHE.is_dir(), reason="frozen cache not present"
)

#: Registry names with no frozen snapshot (see T04).
NO_SNAPSHOT = {"AMD"}

#: Recorded distribution of final_status for the 20261123 snapshot, captured
#: 2026-12-03 at commit f2286dd. No earlier baseline was ever written down, so
#: this is the first authoritative record. The four DATA_QUALITY_WARNING names
#: are DUK, GOOGL, META, ORCL (see T07).
EXPECTED = {
    "SOLVED": 17,
    "SOLVED_OUTSIDE_ECONOMIC_BAND": 10,
    "NO_SOLUTION_MATHEMATICAL": 9,
    "MODEL_NOT_APPLICABLE": 9,
    "DATA_QUALITY_WARNING": 4,
}


@pytest.fixture(scope="module")
def report():
    os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")
    os.environ.setdefault("UVE_FREEZE_CACHE", "1")
    facts = {}
    for t in tickers():
        if t in NO_SNAPSHOT:
            continue
        facts[t] = asyncio.run(collect(t)).to_dict()
    return facts, build_report(facts)


def test_no_ticker_produced_a_data_error(report):
    _, rep = report
    bad = [e["ticker"] for e in rep["entries"] if e["final_status"] == "DATA_ERROR"]
    assert not bad, f"DATA_ERROR on {bad}"


def test_every_ticker_has_an_explicit_status(report):
    _, rep = report
    missing = [e["ticker"] for e in rep["entries"] if not e.get("final_status")]
    assert not missing, f"no final_status for {missing}"


def test_status_distribution_matches_the_recorded_snapshot(report):
    _, rep = report
    got = Counter(e["final_status"] for e in rep["entries"])
    assert dict(got) == EXPECTED, (
        "status distribution drifted; if a model change caused this, update "
        f"EXPECTED in the same commit. got={dict(got)} expected={EXPECTED}"
    )


def test_report_covers_the_whole_frozen_universe(report):
    facts, rep = report
    assert len(rep["entries"]) == len(facts) == len(BY_TICKER) - len(NO_SNAPSHOT)


def test_solved_names_always_carry_an_implied_growth(report):
    """A SOLVED verdict without a growth number is a status with no content."""
    _, rep = report
    offenders = [
        e["ticker"]
        for e in rep["entries"]
        if e["final_status"] == "SOLVED"
        and e.get("implied_revenue_cagr") is None
    ]
    assert not offenders, f"SOLVED without implied growth: {offenders}"


def test_repeat_pass_is_bitwise_identical(report):
    facts, _ = report
    for t in ["NVDA", "KO", "DUK", "JPM"]:
        again = asyncio.run(collect(t)).to_dict()
        for k in ("rd_status", "rd_implied_revenue_cagr", "rd_wacc", "price"):
            assert again.get(k) == facts[t].get(k), (
                f"{t}.{k} changed between passes: {again.get(k)} != {facts[t].get(k)}"
            )
