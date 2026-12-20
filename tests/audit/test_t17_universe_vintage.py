"""T17 Phase 3 — KI-05: the stress universe must come from the pinned snapshot.

``test_t03`` globbed ``*_*.json``, so it took the union of every vintage present
in the cache directory. Once a later live run leaves ``AMD_20261206.json``
behind, a pinned-20261123 run picks AMD up and then cannot load it (there is no
``AMD_20261123.json``), turning the whole module into setup errors. A ticker
present in *both* vintages would be even worse: it would be read at the wrong
date while the run still claimed the pinned snapshot.

The fix scopes the glob to ``*_<snapshot>.json``. These tests pin that contract.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "tests" / "stress" / "test_t03_data_integrity.py"


def _load_t03():
    spec = importlib.util.spec_from_file_location("_t03_under_test", MODULE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def t03():
    return _load_t03()


def test_universe_matches_the_pinned_snapshot(t03, monkeypatch):
    monkeypatch.setenv("UVE_SNAPSHOT_ID", "20261123")
    tickers = t03._tickers()
    assert tickers, "pinned universe must not be empty"
    # Every selected ticker must have a file for *that* snapshot.
    for t in tickers:
        assert (t03._cache_dir() / f"{t}_20261123.json").exists(), t


def test_universe_excludes_a_ticker_only_present_in_another_vintage(t03, monkeypatch):
    """AMD exists at 20261206 but not 20261123: it must not enter a pinned run."""
    monkeypatch.setenv("UVE_SNAPSHOT_ID", "20261123")
    tickers = t03._tickers()
    if (t03._cache_dir() / "AMD_20261123.json").exists():
        pytest.skip("AMD now has a 20261123 snapshot; the scenario no longer applies")
    assert "AMD" not in tickers


def test_universe_has_no_duplicate_tickers(t03, monkeypatch):
    monkeypatch.setenv("UVE_SNAPSHOT_ID", "20261123")
    tickers = t03._tickers()
    assert len(tickers) == len(set(tickers)), "a ticker was selected twice"


def test_risk_free_rate_ticker_is_excluded(t03, monkeypatch):
    monkeypatch.setenv("UVE_SNAPSHOT_ID", "20261123")
    assert not any(t.startswith("^") for t in t03._tickers())


def test_golden_universe_is_a_subset_of_the_pinned_universe(t03, monkeypatch):
    """The golden file records exactly the pinned company set; a mismatch means
    the golden was captured against a different universe."""
    import json

    monkeypatch.setenv("UVE_SNAPSHOT_ID", "20261123")
    golden = set(json.loads(t03.GOLDEN.read_text()))
    assert golden == set(t03._tickers())
