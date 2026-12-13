"""T18-A13-FIX1 — benchmark collector hostile-timestamp fail-closed (F-R1-2).

Pins the defect Role C found in the A13 audit: ``collect()`` called
``price_timestamp.isoformat()`` *outside* the fail-closed boundary, so a hostile
``tzinfo`` (or a ``datetime``/``str`` subclass) that raises during serialization
escaped ``collect()`` instead of producing a structured refusal.

Every test drives the real public entry points with real data flow; the only
substitution is a hostile ``market`` attribute (the attack itself) or a frozen
provider (no network).

Guarantees exercised for each failure case:
  * no uncaught hostile timestamp exception escapes ``collect()``;
  * the result is an explicit structured refusal (BLOCKED → DATA_ERROR);
  * no partial benchmark row is published;
  * no price-relative output and no SOLVED verdict;
  * invalid evidence is never converted into QUALIFIED.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone, tzinfo
from pathlib import Path

import pytest

from analysis.price_basis_qualification import OutputQualification
from benchmark.collector import (
    TickerFacts,
    _capture_price_timestamp,
    _serialize_price_timestamp,
    collect,
)
from benchmark.report import DATA_ERROR, SOLVED, _final_status

UTC = timezone.utc
CUTOFF = datetime(2026, 11, 23, 12, tzinfo=UTC)
IN_WINDOW = datetime(2026, 11, 20, tzinfo=UTC)
FUTURE = datetime(2026, 12, 1, tzinfo=UTC)
FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures" / "frozen_20261123" / "yahoo_finance" / "MSFT_20261123.json"
)


# --------------------------------------------------------------------------
# hostile tzinfo / value fixtures
# --------------------------------------------------------------------------
class _RaisingTZ(tzinfo):
    """tzinfo whose utcoffset raises a configurable exception type."""

    def __init__(self, exc):
        self._exc = exc

    def utcoffset(self, dt):
        raise self._exc

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "RAISING"


class _RaisingISO(datetime):
    """datetime subclass whose isoformat raises (serialization failure)."""

    def isoformat(self, *a, **k):
        raise RuntimeError("hostile isoformat")


class _RaisingStr(str):
    """str subclass whose accessor path can raise."""

    def __new__(cls, value):
        return super().__new__(cls, value)

    def __getattribute__(self, name):
        if name in ("strip", "replace"):
            raise RuntimeError("hostile str method")
        return super().__getattribute__(name)


def _fresh():
    from data.providers import YahooFinanceProvider

    return YahooFinanceProvider._data_from_jsonable(json.loads(FIXTURE.read_text()))


class _Market:
    """Delegating market wrapper overriding only ``price_timestamp``."""

    def __init__(self, base, price_timestamp):
        self._b = base
        self._pts = price_timestamp

    @property
    def price_timestamp(self):
        if isinstance(self._pts, BaseException):
            raise self._pts
        return self._pts

    def __getattr__(self, name):
        return getattr(self._b, name)


def _data_with(price_timestamp):
    d = _fresh()
    d.market.as_of = IN_WINDOW
    d.market = _Market(d.market, price_timestamp)
    return d


def _collect(data):
    """Run collect() with a frozen provider returning ``data`` (no network)."""
    from data.providers import YahooFinanceProvider

    async def fake_gfd(self, ticker, *a, **k):
        return data

    orig = YahooFinanceProvider.get_financial_data
    YahooFinanceProvider.get_financial_data = fake_gfd
    try:
        return asyncio.run(collect("MSFT", valuation_cutoff=CUTOFF, fetch=True))
    finally:
        YahooFinanceProvider.get_financial_data = orig


def _status_of(facts: TickerFacts):
    return _final_status(facts.to_dict(), None)


def _reason_of(facts: TickerFacts) -> str:
    return _final_status(facts.to_dict(), None)[1]


# ==========================================================================
# Serialization unit: _serialize_price_timestamp
# ==========================================================================
class TestSerialize:
    def test_canonical_utc(self):
        iso, bad = _serialize_price_timestamp(IN_WINDOW)
        assert iso == "2026-11-20T00:00:00+00:00"
        assert bad is False

    def test_missing(self):
        assert _serialize_price_timestamp(None) == (None, False)

    def test_naive_datetime(self):
        iso, bad = _serialize_price_timestamp(datetime(2026, 11, 20))
        assert iso == "2026-11-20T00:00:00"
        assert bad is False

    def test_datetime_subclass_valid_iso(self):
        class Sub(datetime):
            pass

        iso, bad = _serialize_price_timestamp(Sub(2026, 11, 20, tzinfo=UTC))
        assert iso.startswith("2026-11-20T00:00:00")
        assert bad is False

    def test_hostile_tz_valueerror(self):
        v = IN_WINDOW.replace(tzinfo=_RaisingTZ(ValueError("boom")))
        assert _serialize_price_timestamp(v) == (None, True)

    def test_hostile_tz_runtimeerror(self):
        v = FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError("boom")))
        assert _serialize_price_timestamp(v) == (None, True)

    def test_hostile_tz_typeerror(self):
        v = IN_WINDOW.replace(tzinfo=_RaisingTZ(TypeError("boom")))
        assert _serialize_price_timestamp(v) == (None, True)

    def test_isoformat_raises(self):
        assert _serialize_price_timestamp(_RaisingISO(2026, 12, 1, tzinfo=UTC)) == (None, True)

    def test_plain_str_passthrough(self):
        assert _serialize_price_timestamp("2026-11-20T00:00:00+00:00") == (
            "2026-11-20T00:00:00+00:00",
            False,
        )


# ==========================================================================
# Capture unit: _capture_price_timestamp — single read
# ==========================================================================
class TestCaptureSingleRead:
    def test_reads_property_exactly_once(self):
        class Counting:
            def __init__(self):
                self.reads = 0

            @property
            def price_timestamp(self):
                self.reads += 1
                return IN_WINDOW

        c = Counting()
        iso, bad = _capture_price_timestamp(c)
        assert c.reads == 1, f"price_timestamp read {c.reads} times (TOCTOU window)"
        assert iso == "2026-11-20T00:00:00+00:00" and bad is False

    def test_accessor_raise_is_untrusted_not_escape(self):
        class Raising:
            @property
            def price_timestamp(self):
                raise RuntimeError("hostile accessor")

        assert _capture_price_timestamp(Raising()) == (None, True)

    def test_changing_value_uses_first_read(self):
        """A property that changes value between reads: the captured first read wins."""
        seq = [IN_WINDOW, FUTURE]
        state = {"i": 0}

        class Flapping:
            @property
            def price_timestamp(self):
                v = seq[min(state["i"], len(seq) - 1)]
                state["i"] += 1
                return v

        iso, bad = _capture_price_timestamp(Flapping())
        assert iso == "2026-11-20T00:00:00+00:00"  # first read (clean)
        assert bad is False
        assert state["i"] == 1  # exactly one read


# ==========================================================================
# Public contract: collect() — no exception escapes, structured refusal
# ==========================================================================
class TestCollectFailClosed:
    @pytest.mark.parametrize(
        "pts",
        [
            IN_WINDOW.replace(tzinfo=_RaisingTZ(ValueError("v"))),
            FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError("r"))),
            IN_WINDOW.replace(tzinfo=_RaisingTZ(TypeError("t"))),
            _RaisingISO(2026, 12, 1, tzinfo=UTC),
            RuntimeError("accessor raises"),  # property access itself raises
        ],
        ids=["tz_valueerror", "tz_runtimeerror", "tz_typeerror", "isoformat_raises", "accessor_raises"],
    )
    def test_hostile_timestamp_never_raises_and_refuses(self, pts):
        facts = _collect(_data_with(pts))  # must NOT raise
        assert isinstance(facts, TickerFacts)
        assert facts.fetch_ok is True  # fetch succeeded; the *evidence* is hostile
        assert facts.price_qualification == OutputQualification.BLOCKED.value
        assert facts.price_timestamp is None
        status, reason = _status_of(facts)
        # The final-qualification contract records a blocked price basis as
        # SHARE_BASIS_BLOCKED; the legacy report mapping used DATA_ERROR. Both are
        # explicit refusals and neither may be published as a valuation.
        assert status in {DATA_ERROR, "SHARE_BASIS_BLOCKED"}, (
            f"hostile timestamp published as {status}"
        )
        assert status != SOLVED
        assert "price basis" in reason.lower() or "fetch failed" in reason.lower()

    def test_canonical_utc_is_qualified(self):
        facts = _collect(_data_with(IN_WINDOW))
        assert facts.fetch_ok is True
        assert facts.price_timestamp == "2026-11-20T00:00:00+00:00"
        assert facts.price_qualification == OutputQualification.QUALIFIED.value
        # A clean in-window quote must NOT be demoted to a definite-violation
        # refusal (the FIX1 guard must not fire on a good value). The reverse-DCF
        # economic gate may still reject the fixture for an unrelated reason.
        status, _ = _status_of(facts)
        assert status != "SHARE_BASIS_BLOCKED"
        assert status != SOLVED
        assert "price basis" not in _reason_of(facts).lower()

    def test_missing_timestamp_is_unverifiable_not_blocked(self):
        facts = _collect(_data_with(None))
        assert facts.price_timestamp is None
        assert facts.price_qualification == OutputQualification.UNVERIFIABLE.value
        # Absence is not a proven violation: the row is not refused by the basis
        # gate (UNVERIFIABLE is carried for transparency, not demoted to BLOCKED).
        status, _ = _status_of(facts)
        assert status != "SHARE_BASIS_BLOCKED"
        assert status != SOLVED

    def test_naive_datetime_captured(self):
        facts = _collect(_data_with(datetime(2026, 11, 20)))
        assert facts.price_timestamp == "2026-11-20T00:00:00"
        assert facts.price_qualification == OutputQualification.QUALIFIED.value

    def test_datetime_subclass_refused_not_qualified(self):
        class Sub(datetime):
            pass

        facts = _collect(_data_with(Sub(2026, 11, 20, tzinfo=UTC)))
        # Subclass is refused by the qualification gate (untrusted), never QUALIFIED.
        assert facts.price_qualification == OutputQualification.BLOCKED.value
        status, _ = _status_of(facts)
        assert status in {DATA_ERROR, "SHARE_BASIS_BLOCKED"}

    def test_hostile_str_subclass_refused(self):
        facts = _collect(_data_with(_RaisingStr("2026-12-01T00:00:00+00:00")))
        # str subclass is untrusted at the gate; row refused, never SOLVED.
        assert facts.price_qualification == OutputQualification.BLOCKED.value
        status, _ = _status_of(facts)
        assert status in {DATA_ERROR, "SHARE_BASIS_BLOCKED"}

    def test_flapping_hostile_then_clean_cannot_downgrade(self):
        """TOCTOU: first read (capture) is hostile, later reads (the gate) are clean.

        The collector must decide on the value it captured. Without the force-
        BLOCKED guard it would re-read a clean value at the gate and publish
        QUALIFIED — a silent downgrade of a definite defect. This is the exact
        attack the FIX1 guard closes.
        """
        clean = IN_WINDOW
        hostile = FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError("first read hostile")))
        state = {"n": 0}

        class _Flapping:
            def __init__(self, base):
                self._b = base

            @property
            def price_timestamp(self):
                state["n"] += 1
                return hostile if state["n"] == 1 else clean  # capture hostile, then clean

            def __getattr__(self, name):
                return getattr(self._b, name)

        d = _fresh()
        d.market.as_of = IN_WINDOW
        d.market = _Flapping(d.market)

        facts = _collect(d)  # must not raise, must not downgrade
        assert facts.price_qualification == OutputQualification.BLOCKED.value, (
            f"flapping hostile->clean downgraded to {facts.price_qualification!r}"
        )
        status, _ = _status_of(facts)
        assert status in {DATA_ERROR, "SHARE_BASIS_BLOCKED"}
        assert status != SOLVED
        assert facts.price_timestamp is None


# ==========================================================================
# No partial output: the failing row is replaced by an explicit refusal,
# and nothing is published mid-collection.
# ==========================================================================
class TestNoPartialOutput:
    def test_no_price_relative_fields_on_refusal(self):
        facts = _collect(_data_with(FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError("r")))))
        # A refused row must not carry a usable price-relative verdict.
        assert facts.price_timestamp is None
        status, _ = _status_of(facts)
        assert status in {DATA_ERROR, "SHARE_BASIS_BLOCKED"}
        assert status != SOLVED

    def test_run_benchmark_caller_converts_to_data_error(self):
        """Simulate run_benchmark.py's exact try/except handling of collect()."""
        data = _data_with(FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError("r"))))
        from data.providers import YahooFinanceProvider

        async def fake_gfd(self, ticker, *a, **k):
            return data

        orig = YahooFinanceProvider.get_financial_data
        YahooFinanceProvider.get_financial_data = fake_gfd
        try:
            try:
                f = asyncio.run(collect("MSFT", valuation_cutoff=CUTOFF, fetch=True))
            except Exception as e:  # noqa: BLE001 - mirrors run_benchmark.py:52-53
                f = TickerFacts(ticker="MSFT", fetch_error=f"{type(e).__name__}: {e}")
        finally:
            YahooFinanceProvider.get_financial_data = orig
        row = f.to_dict()
        status, _ = _final_status(row, None)
        assert status in {DATA_ERROR, "SHARE_BASIS_BLOCKED"}
        assert status != SOLVED


# ==========================================================================
# Production caller run_benchmark: end-to-end, no exception, DATA_ERROR row
# ==========================================================================
def _load_run_benchmark_module():
    """Load run_benchmark.py WITHOUT executing its module-level ``asyncio.run(main())``.

    ``run_benchmark.py`` runs the full 50-ticker benchmark at import time (line 63),
    so a plain ``import`` would regenerate ``benchmark/results/raw_facts.json`` and
    pollute other tests. We exec the module source with that trailing trigger
    removed, so the *real* ``main()`` loop and its exception handling are still
    exercised, but importing has no side effect.
    """
    import types
    from pathlib import Path

    src_path = Path(__file__).resolve().parents[2] / "benchmark" / "run_benchmark.py"
    src = src_path.read_text()
    trigger = "asyncio.run(main())"
    assert trigger in src, "run_benchmark.py layout changed; update this harness"
    src = src.replace(trigger, "", 1)
    mod = types.ModuleType("_rb_under_test")
    mod.__file__ = str(src_path)
    exec(compile(src, str(src_path), "exec"), mod.__dict__)  # noqa: S102 - test harness
    return mod


def test_run_benchmark_production_caller(monkeypatch):
    """Drive the real run_benchmark.main() with one hostile ticker; it must persist
    a DATA_ERROR row and never crash the whole run."""
    from data.providers import YahooFinanceProvider

    rb = _load_run_benchmark_module()
    data = _data_with(FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError("hostile"))))

    async def fake_gfd(self, ticker, *a, **k):
        return data

    monkeypatch.setattr(YahooFinanceProvider, "get_financial_data", fake_gfd)
    monkeypatch.setattr(rb, "tickers", lambda: ["MSFT"])

    written = {}
    monkeypatch.setattr(rb, "_flush", lambda out: written.update(out))

    asyncio.run(rb.main())  # must not raise

    assert "MSFT" in written
    status, _ = _final_status(written["MSFT"], None)
    assert status in {DATA_ERROR, "SHARE_BASIS_BLOCKED"}
    assert status != SOLVED
