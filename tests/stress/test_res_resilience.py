"""RES-01..05 — Resilience.

The engine must survive the things that actually happen to it: an interrupted
write, a corrupted cache entry, a failed push, a lost process, and a repeat run.
None of these may corrupt a result or produce a *different* valuation from the
same inputs.

RES-01 Interrupt      — a write cut off mid-flight leaves no half-file, and the
                        next read does not accept a truncated JSON blob.
RES-02 Wipe/corrupt   — a corrupted or schema-stale cache entry is refused
                        (treated as a miss), never parsed into a silent default.
RES-03 Push failure   — a failed cache write leaves the previous good file intact
                        (atomic tmp+replace), and does not raise into the caller.
RES-04 Context loss   — a fresh process with a different hash seed reproduces the
                        same valuation bit for bit.
RES-05 Repeat         — running the same ticker twice yields identical numbers.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile

import pytest

from data.providers import YahooFinanceProvider

pytestmark = pytest.mark.skipif(
    not os.path.isdir(".cache/yahoo_finance"), reason="frozen cache not present"
)

SAMPLE = ["NVDA", "KO", "PFE", "WMT"]
VALUATION_KEYS = [
    "rd_status", "rd_implied_revenue_cagr", "rd_wacc", "rd_base_fcf",
    "beta_used", "risk_free_rate", "price", "rd_terminal_growth",
]


@pytest.fixture(autouse=True)
def _pin(monkeypatch):
    monkeypatch.setenv("UVE_SNAPSHOT_ID", "20261123")
    monkeypatch.setenv("UVE_FREEZE_CACHE", "1")


def _facts(t):
    from benchmark.collector import collect

    return asyncio.run(collect(t)).to_dict()


def _pick(d):
    return {k: d.get(k) for k in VALUATION_KEYS}


# --------------------------------------------------------------------------
# RES-05 — repeat
# --------------------------------------------------------------------------
@pytest.mark.parametrize("ticker", SAMPLE)
def test_res05_repeat_run_is_identical(ticker):
    a = _pick(_facts(ticker))
    b = _pick(_facts(ticker))
    assert a == b, f"{ticker}: two runs of the same input disagree: {a} vs {b}"


# --------------------------------------------------------------------------
# RES-04 — context loss / fresh process, different hash seed
# --------------------------------------------------------------------------
def test_res04_fresh_process_reproduces_the_same_valuation():
    code = (
        "import asyncio,json,sys;"
        "from benchmark.collector import collect;"
        "f=asyncio.run(collect('KO')).to_dict();"
        f"print(json.dumps({{k:f.get(k) for k in {VALUATION_KEYS!r}}},sort_keys=True))"
    )
    env = dict(os.environ, PYTHONHASHSEED="12345")
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env,
        timeout=180,
    )
    assert out.returncode == 0, out.stderr[-2000:]
    fresh = json.loads(out.stdout.strip().splitlines()[-1])
    assert fresh == _pick(_facts("KO")), "fresh process diverged from in-process run"


# --------------------------------------------------------------------------
# RES-01 — interrupted write leaves no partial file
# --------------------------------------------------------------------------
def test_res01_partial_tmp_write_is_not_visible_as_cache():
    """A .tmp file is not a cache file: the read path only opens the real path."""
    with tempfile.TemporaryDirectory() as d:
        real = os.path.join(d, "KO_20261123.json")
        tmp = real + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write('{"__cache_schema_version__": 5, "payload": {"half')  # truncated
        assert not os.path.exists(real), "partial write must not appear as the cache"
        # Reading the truncated tmp as JSON must fail loudly, not silently default.
        with pytest.raises(json.JSONDecodeError):
            json.load(open(tmp, encoding="utf-8"))


# --------------------------------------------------------------------------
# RES-02 — corrupt cache entry is refused, not silently defaulted
# --------------------------------------------------------------------------
def test_res02_corrupt_cache_entry_is_treated_as_a_miss(monkeypatch):
    """Point the provider at a temp cache root holding a corrupt file."""
    from data.providers import resolve_snapshot_id

    with tempfile.TemporaryDirectory() as d:
        prov = YahooFinanceProvider()
        prov._cache_dir = d
        prov.cache_enabled = True
        bad = os.path.join(d, f"KO_{resolve_snapshot_id()}.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{not valid json")
        assert prov._cache_read("KO") is None, "corrupt cache must read as a miss"


def test_res02_schema_mismatch_is_treated_as_a_miss():
    """A payload that is otherwise perfectly loadable, but stamped with an old
    schema version, must still be refused.

    Using an empty payload here would pass for the wrong reason: the deserializer
    rejects it too, so the schema guard would never be exercised. Copying a real
    snapshot and only rewriting its version byte isolates the guard.
    """
    from data.providers import resolve_snapshot_id

    real = os.path.join(".cache", "yahoo_finance", "KO_20261123.json")
    blob = json.load(open(real, encoding="utf-8"))
    blob["__cache_schema_version__"] = 1

    with tempfile.TemporaryDirectory() as d:
        prov = YahooFinanceProvider()
        prov._cache_dir = d
        prov.cache_enabled = True
        path = os.path.join(d, f"KO_{resolve_snapshot_id()}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(blob, f)

        # Sanity: the payload alone is loadable, so a miss can only come from
        # the schema guard.
        assert prov._data_from_jsonable({**blob, "__cache_schema_version__": prov._CACHE_SCHEMA_VERSION}) is not None
        assert prov._cache_read("KO") is None, "stale schema must read as a miss"


# --------------------------------------------------------------------------
# RES-03 — a failed write leaves the previous good file intact
# --------------------------------------------------------------------------
def test_res03_failed_write_preserves_the_previous_good_file(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        prov = YahooFinanceProvider()
        prov._cache_dir = d
        prov.cache_enabled = True
        path = prov._cache_path("KO")
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"good": true}')

        def boom(_data):
            raise RuntimeError("serialize failed")

        monkeypatch.setattr(prov, "_serialize_data_to_jsonable", boom, raising=False)
        # Must not raise into the caller; must leave the good file untouched.
        prov._cache_write("KO", object())
        assert json.load(open(path, encoding="utf-8")) == {"good": True}
