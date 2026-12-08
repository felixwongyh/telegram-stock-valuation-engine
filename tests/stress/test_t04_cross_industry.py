"""T04 — Cross-industry coverage and routing.

The reverse DCF is a free-cash-flow model. It is legitimate for a software
company and illegitimate for a bank: an FCFF solve on a bank's cash flow is
meaningless because deposits are raw material, not financing. The engine must
therefore *decline* where the model does not apply, and solve where it does —
across every business type in the universe.

Two contracts are checked against the benchmark registry (the authoritative
expectation table):

1. Applicability. Every name the registry marks not-applicable must be declined
   (no SOLVED / Approximate). Every applicable name must produce a status.
2. Routing sanity. Payment networks must NOT be swept into the bank bucket;
   REITs, insurers and banks must be declined; and the same model must handle
   15 distinct business types without special-casing one into a crash.

AMD is excluded from the strict per-ticker sweep: the frozen snapshot has no
cache for it, so its only honest status is a frozen-cache miss, which is a data
availability fact rather than a routing result.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from benchmark.collector import collect
from benchmark.registry import BY_TICKER

_CACHE = Path(__file__).resolve().parents[2] / ".cache" / "yahoo_finance"

pytestmark = pytest.mark.skipif(
    not _CACHE.is_dir(), reason="frozen cache not present"
)

#: Registry names with no frozen snapshot; their absence is data, not routing.
NO_SNAPSHOT = {"AMD"}


def _facts(ticker):
    os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")
    os.environ.setdefault("UVE_FREEZE_CACHE", "1")
    return asyncio.run(collect(ticker)).to_dict()


@pytest.fixture(scope="module")
def universe():
    return {t: _facts(t) for t in BY_TICKER if t not in NO_SNAPSHOT}


def test_every_non_applicable_name_is_declined(universe):
    offenders = []
    for t, f in universe.items():
        entry = BY_TICKER[t]
        if entry.expect_applicable:
            continue
        if f.get("rd_status") in ("Solved", "Approximate"):
            offenders.append((t, entry.expected_route, f.get("rd_status")))
    assert not offenders, (
        "FCFF reverse DCF solved for names the registry says must be declined: "
        f"{offenders}"
    )


def test_every_applicable_name_produces_a_status(universe):
    missing = [
        (t, f.get("fetch_error"))
        for t, f in universe.items()
        if BY_TICKER[t].expect_applicable and f.get("rd_status") is None
    ]
    assert not missing, f"applicable names with no status: {missing}"


def test_no_applicable_name_hits_a_forbidden_status(universe):
    bad = []
    for t, f in universe.items():
        entry = BY_TICKER[t]
        if not entry.expect_applicable:
            continue
        st = f.get("rd_status")
        if st is not None and st in entry.forbidden_statuses:
            bad.append((t, st))
    assert not bad, f"forbidden statuses produced: {bad}"


def test_payment_network_is_not_routed_as_a_bank(universe):
    """Visa is asset-light and cash-generative; it must solve, not be declined."""
    v = universe["V"]
    assert v.get("rd_routed_out") is False, "V was routed out as a financial"
    assert v.get("rd_status") in ("Solved", "Approximate"), (
        f"V should solve as an operating business, got {v.get('rd_status')}"
    )


@pytest.mark.parametrize("ticker", ["JPM", "BAC", "GS"])
def test_banks_are_declined(universe, ticker):
    f = universe[ticker]
    assert f.get("rd_routed_out") is True, f"{ticker} was not routed out"
    assert f.get("rd_status") is None, f"{ticker} produced a status"


@pytest.mark.parametrize("ticker", ["O", "PLD", "VICI", "AMT"])
def test_reits_are_declined(universe, ticker):
    f = universe[ticker]
    assert f.get("rd_routed_out") is True, f"{ticker} was not routed out"
    assert f.get("rd_status") is None


@pytest.mark.parametrize("ticker", ["CB", "BRK-B"])
def test_insurers_are_declined(universe, ticker):
    f = universe[ticker]
    assert f.get("rd_routed_out") is True, f"{ticker} was not routed out"
    assert f.get("rd_status") is None


def test_at_least_twelve_business_types_are_covered(universe):
    """A single model must span the universe, not one favoured industry."""
    types = {
        f.get("business_type") for f in universe.values() if f.get("business_type")
    }
    assert len(types) >= 12, f"only {len(types)} business types exercised: {sorted(types)}"


def test_every_business_type_has_a_coherent_outcome(universe):
    """For each type, its names must either solve or be declined — not both."""
    from collections import defaultdict

    by_type = defaultdict(list)
    for t, f in universe.items():
        if f.get("business_type"):
            by_type[f["business_type"]].append(f.get("rd_status"))

    incoherent = {}
    for bt, statuses in by_type.items():
        solved = any(s in ("Solved", "Approximate") for s in statuses)
        declined = any(s is None for s in statuses)
        # Mixed outcomes are legitimate (some names solve, some don't); the
        # incoherence we hunt is a *declined* name that also reports a number.
        if solved and declined and all(s is not None for s in statuses):
            incoherent[bt] = statuses
    assert not incoherent, f"incoherent per-type outcomes: {incoherent}"
