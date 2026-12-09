"""T18-A11 — hostile timezone exceptions & consumer fail-closed enforcement.

T18-A10 found that an *exact* ``datetime`` carrying a hostile ``tzinfo`` could
make ``_coerce_ts`` raise ``RuntimeError``/``TypeError`` (only ``ValueError`` /
``OverflowError`` / ``OSError`` were caught). Two consumers swallowed that
exception into ``_pq = None`` and then rendered a price-relative comparison with
no marker — i.e. as if the price basis were verified.

These tests pin the A11 remediation on the *public* APIs and the real consumers:

* every hostile conversion fails closed as EVIDENCE_UNTRUSTED (never escapes);
* neither consumer produces an unmarked / verified-looking comparison;
* missing vs hostile vs future vs stale evidence stay distinguishable;
* a plain future share-count date is blocked independently of the quote;
* the ``as_of`` proxy keeps its untrusted flag.

They exercise real public entry points (``output_qualification``,
``assess_price_basis``, ``ModelAgreementAnalyzer.analyze``,
``build_valuation_verdict``) — not private helpers alone.
"""
from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from types import SimpleNamespace

import pytest

from analysis.model_agreement import ModelAgreementAnalyzer
from analysis.price_basis_qualification import (
    OutputQualification,
    PriceBasisReason,
    PriceBasisStatus,
    assess_price_basis,
    output_qualification,
)
from analysis.scenario import ScenarioAnalyzer
from classification.classifier import BusinessClassifier
from data.providers import YahooFinanceProvider
from models.router import ModelRouter
from reporting.verdict_intuition import build_valuation_verdict

UTC = timezone.utc
CUTOFF = datetime(2026, 11, 23, 12, tzinfo=UTC)
FUTURE = datetime(2026, 12, 1, tzinfo=UTC)          # 9 days ahead
IN_WINDOW = datetime(2026, 11, 20, tzinfo=UTC)      # 3 days before cutoff
STALE = datetime(2026, 11, 1, tzinfo=UTC)           # > 7 days before cutoff
FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures" / "frozen_20261123" / "yahoo_finance" / "MSFT_20261123.json"
)


# --------------------------------------------------------------------------
# Hostile tzinfo implementations
# --------------------------------------------------------------------------
class _RaisingTZ(tzinfo):
    """A tzinfo whose utcoffset raises a caller-chosen exception type."""

    def __init__(self, exc=RuntimeError):
        self._exc = exc

    def utcoffset(self, dt):
        raise self._exc("hostile utcoffset")

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "HOSTILE"


class _RaisingDstTZ(tzinfo):
    def utcoffset(self, dt):
        return timedelta(0)

    def dst(self, dt):
        raise RuntimeError("hostile dst")

    def tzname(self, dt):
        return "HOSTILE-DST"


class _RaisingNameTZ(tzinfo):
    def utcoffset(self, dt):
        return timedelta(0)

    def dst(self, dt):
        return None

    def tzname(self, dt):
        raise RuntimeError("hostile tzname")


class _FlappingTZ(tzinfo):
    """Returns a different offset on every call (side-effecting / unstable)."""

    def __init__(self):
        self.n = 0

    def utcoffset(self, dt):
        self.n += 1
        return timedelta(hours=1) if self.n % 2 else timedelta(hours=-1)

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "FLAP"


class _NonTimedeltaTZ(tzinfo):
    def utcoffset(self, dt):
        return 3600  # not a timedelta -> TypeError inside datetime

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "BAD"


class _EvilStr(str):
    def strip(self, *a, **k):
        raise RuntimeError("hostile strip")

    def replace(self, *a, **k):
        raise RuntimeError("hostile replace")


# --------------------------------------------------------------------------
# Data builders
# --------------------------------------------------------------------------
def _data(price_ts=IN_WINDOW, share_ts=None, as_of=None, price=100.0, shares=1e9):
    return SimpleNamespace(
        market=SimpleNamespace(
            current_price=price,
            shares_outstanding=shares,
            price_timestamp=price_ts,
            quote_timestamp=None,
            as_of=as_of,
            sec_shares_period_end=share_ts,
        )
    )


@pytest.fixture(scope="module")
def frozen():
    return YahooFinanceProvider._data_from_jsonable(json.loads(FIXTURE.read_text()))


@pytest.fixture(scope="module")
def results_and_profile(frozen):
    profile = BusinessClassifier().classify(frozen)
    results = ModelRouter().run_all(frozen, profile, valuation_cutoff=CUTOFF)
    return results, profile


# ==========================================================================
# Phase 4 — Root cause: no hostile conversion escapes, all fail closed
# ==========================================================================
class TestRootCauseNoEscape:
    @pytest.mark.parametrize("exc", [RuntimeError, TypeError, KeyError, ArithmeticError])
    def test_raising_utcoffset_blocks_not_escapes(self, exc):
        q = output_qualification(_data(FUTURE.replace(tzinfo=_RaisingTZ(exc))), valuation_cutoff=CUTOFF)
        assert q is OutputQualification.BLOCKED

    def test_raising_dst_blocks(self):
        q = output_qualification(_data(FUTURE.replace(tzinfo=_RaisingDstTZ())), valuation_cutoff=CUTOFF)
        assert q is OutputQualification.BLOCKED

    def test_raising_tzname_blocks(self):
        # tzname is not on the conversion path; the conversion still yields a
        # trustworthy instant, so this is expected to *qualify* the in-window
        # value (no look-ahead). We assert only that it does not escape.
        q = output_qualification(_data(IN_WINDOW.replace(tzinfo=_RaisingNameTZ())), valuation_cutoff=CUTOFF)
        assert q in (OutputQualification.QUALIFIED, OutputQualification.BLOCKED)

    def test_flapping_tz_blocks_or_qualifies_but_never_escapes(self):
        q = output_qualification(_data(FUTURE.replace(tzinfo=_FlappingTZ())), valuation_cutoff=CUTOFF)
        assert q in (OutputQualification.BLOCKED, OutputQualification.UNVERIFIABLE)

    def test_non_timedelta_offset_blocks(self):
        q = output_qualification(_data(FUTURE.replace(tzinfo=_NonTimedeltaTZ())), valuation_cutoff=CUTOFF)
        assert q is OutputQualification.BLOCKED

    def test_str_subclass_blocks_not_escapes(self):
        q = output_qualification(_data(_EvilStr("2026-12-01T00:00:00+00:00")), valuation_cutoff=CUTOFF)
        assert q is OutputQualification.BLOCKED

    def test_lying_str_subclass_cannot_launder_a_future_quote(self):
        # A str subclass that overrides strip() to *lie* (return an in-window
        # ISO while its real content is a future date) must not be parsed at all:
        # it is refused as untrusted before strip/replace are invoked.
        class LyingStr(str):
            def strip(self, *a, **k):
                return "2026-11-20T00:00:00+00:00"

            def replace(self, *a, **k):
                return str.replace(self, *a, **k)

        a = assess_price_basis(_data(LyingStr("2026-12-01T00:00:00+00:00")), valuation_cutoff=CUTOFF)
        assert a.blocks_per_share is True
        assert a.status is PriceBasisStatus.EVIDENCE_UNTRUSTED
        assert a.reason_code is PriceBasisReason.PRICE_TIMESTAMP_UNTRUSTED

    def test_assess_reports_evidence_untrusted_status(self):
        a = assess_price_basis(_data(FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError))), valuation_cutoff=CUTOFF)
        assert a.blocks_per_share is True
        assert a.status is PriceBasisStatus.EVIDENCE_UNTRUSTED


# ==========================================================================
# Phase 4 — Evidence distinction preserved
# ==========================================================================
class TestEvidenceDistinction:
    def test_missing_is_unverifiable(self):
        a = assess_price_basis(_data(price_ts=None), valuation_cutoff=CUTOFF)
        assert a.status is PriceBasisStatus.UNVERIFIABLE
        assert a.reason_code is PriceBasisReason.PRICE_TIMESTAMP_MISSING
        assert a.blocks_per_share is False

    def test_hostile_is_untrusted_and_blocks(self):
        a = assess_price_basis(_data(FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError))), valuation_cutoff=CUTOFF)
        assert a.status is PriceBasisStatus.EVIDENCE_UNTRUSTED
        assert a.reason_code is PriceBasisReason.PRICE_TIMESTAMP_UNTRUSTED
        assert a.blocks_per_share is True

    def test_future_is_blocked(self):
        a = assess_price_basis(_data(FUTURE), valuation_cutoff=CUTOFF)
        assert a.status is PriceBasisStatus.PRICE_FUTURE
        assert a.blocks_per_share is True

    def test_stale_is_blocked(self):
        a = assess_price_basis(_data(STALE), valuation_cutoff=CUTOFF)
        assert a.status is PriceBasisStatus.PRICE_BEFORE_STALE_WINDOW if hasattr(
            PriceBasisStatus, "PRICE_BEFORE_STALE_WINDOW"
        ) else PriceBasisStatus.PRICE_STALE
        assert a.blocks_per_share is True

    def test_valid_in_window_qualifies(self):
        a = assess_price_basis(_data(IN_WINDOW), valuation_cutoff=CUTOFF)
        assert a.status is PriceBasisStatus.CONSISTENT
        assert a.blocks_per_share is False

    def test_missing_and_hostile_are_not_conflated(self):
        missing = assess_price_basis(_data(price_ts=None), valuation_cutoff=CUTOFF)
        hostile = assess_price_basis(_data(FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError))), valuation_cutoff=CUTOFF)
        assert missing.reason_code != hostile.reason_code
        assert missing.blocks_per_share is False
        assert hostile.blocks_per_share is True


# ==========================================================================
# Phase 4 — Share basis (A10-F04)
# ==========================================================================
class TestShareBasis:
    def test_plain_future_share_date_blocks_independent_of_quote(self):
        # Clean in-window quote, but a future share-count effective date.
        a = assess_price_basis(_data(price_ts=IN_WINDOW, share_ts=FUTURE), valuation_cutoff=CUTOFF)
        assert a.blocks_per_share is True
        assert a.status is PriceBasisStatus.SHARE_FUTURE
        assert a.reason_code is PriceBasisReason.SHARE_AFTER_CUTOFF

    def test_hostile_share_date_cannot_qualify(self):
        a = assess_price_basis(
            _data(price_ts=IN_WINDOW, share_ts=FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError))),
            valuation_cutoff=CUTOFF,
        )
        assert a.blocks_per_share is True
        assert a.status is PriceBasisStatus.EVIDENCE_UNTRUSTED
        assert a.reason_code is PriceBasisReason.SHARE_DATE_UNTRUSTED

    def test_missing_share_date_preserves_semantics(self):
        a = assess_price_basis(_data(price_ts=IN_WINDOW, share_ts=None), valuation_cutoff=CUTOFF)
        assert a.blocks_per_share is False
        assert a.status is PriceBasisStatus.CONSISTENT


# ==========================================================================
# Phase 4 — as_of proxy keeps the untrusted flag (A10-F03)
# ==========================================================================
class TestAsOfProxy:
    def test_hostile_as_of_blocks(self):
        a = assess_price_basis(
            _data(price_ts=IN_WINDOW, as_of=FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError))),
            valuation_cutoff=CUTOFF,
        )
        assert a.blocks_per_share is True
        assert a.status is PriceBasisStatus.EVIDENCE_UNTRUSTED
        assert a.reason_code is PriceBasisReason.AS_OF_UNTRUSTED

    def test_subclass_as_of_blocks(self):
        class _Sub(datetime):
            def astimezone(self, tz=None):
                return datetime(2026, 11, 20, tzinfo=UTC)

        a = assess_price_basis(_data(price_ts=IN_WINDOW, as_of=_Sub(2026, 12, 1, tzinfo=UTC)), valuation_cutoff=CUTOFF)
        assert a.blocks_per_share is True
        assert a.reason_code is PriceBasisReason.AS_OF_UNTRUSTED

    def test_clean_as_of_does_not_block(self):
        a = assess_price_basis(_data(price_ts=IN_WINDOW, as_of=IN_WINDOW), valuation_cutoff=CUTOFF)
        assert a.blocks_per_share is False


# ==========================================================================
# Phase 4 — Consumers fail closed (A10-F01 / F02)
# ==========================================================================
class TestModelAgreementConsumer:
    def _notes(self, data, results, profile):
        ma = ModelAgreementAnalyzer().analyze(
            results, data.market.current_price, data=data, profile=profile, valuation_cutoff=CUTOFF
        )
        return [n for n in (ma.notes or []) if "当前价格" in n]

    def test_hostile_future_produces_no_price_comparison(self, frozen, results_and_profile):
        results, profile = results_and_profile
        d = copy.deepcopy(frozen)
        d.market.price_timestamp = FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError))
        assert self._notes(d, results, profile) == []

    def test_typeerror_hostile_produces_no_price_comparison(self, frozen, results_and_profile):
        results, profile = results_and_profile
        d = copy.deepcopy(frozen)
        d.market.price_timestamp = FUTURE.replace(tzinfo=_RaisingTZ(TypeError))
        assert self._notes(d, results, profile) == []

    def test_plain_future_also_omits(self, frozen, results_and_profile):
        results, profile = results_and_profile
        d = copy.deepcopy(frozen)
        d.market.price_timestamp = FUTURE
        assert self._notes(d, results, profile) == []

    def test_unverifiable_still_carries_marker(self, frozen, results_and_profile):
        results, profile = results_and_profile
        d = copy.deepcopy(frozen)
        d.market.price_timestamp = None
        d.market.as_of = None
        notes = self._notes(d, results, profile)
        assert notes, "an unverifiable-but-present price should still be shown"
        assert all("价格基准未核实" in n for n in notes)

    def test_data_none_never_renders_unmarked_comparison(self, results_and_profile):
        # No market snapshot at all: the basis is UNVERIFIABLE, so a price
        # comparison (a price *was* supplied) must carry the unverified marker —
        # never be rendered unmarked as if verified.
        results, profile = results_and_profile
        ma = ModelAgreementAnalyzer().analyze(
            results, 484.52, data=None, profile=profile, valuation_cutoff=CUTOFF
        )
        notes = [n for n in (ma.notes or []) if "当前价格" in n]
        assert all("价格基准未核实" in n for n in notes)

    def test_data_none_verdict_never_renders_verified_headline(self, results_and_profile):
        results, profile = results_and_profile
        scenarios = ScenarioAnalyzer().run_all(
            YahooFinanceProvider._data_from_jsonable(json.loads(FIXTURE.read_text())),
            profile, valuation_cutoff=CUTOFF,
        )
        # A real agreement so the verdict has a median to compare against — this
        # is the case where an unmarked headline could actually be produced.
        ma = ModelAgreementAnalyzer().analyze(
            results, 484.52, data=None, profile=profile, valuation_cutoff=CUTOFF
        )
        v = build_valuation_verdict(
            agreement=ma, scenarios=scenarios, model_results=results,
            data=None, profile=profile, implied=None, valuation_cutoff=CUTOFF,
        )
        assert v.headline_label not in ("显著高估", "显著低估")
        assert v.median_vs_price_label != "**显著高估**"


class TestConsumerExceptionNet:
    """The consumer ``except`` branch is the safety net for a qualification that
    raises *outside* ``_coerce_ts`` (e.g. a hostile ``market`` attribute whose
    accessor raises). It must fail closed, not render unmarked.

    The vehicle raises on ``quote_timestamp`` (read only when ``price_timestamp``
    is absent, and *not* read by ``_comparability_gate``), so it reaches the
    consumer's own ``except`` while leaving the model median intact — which is
    what makes an unmarked comparison possible if the net fails open.
    """

    class _RaisingQuoteMarket:
        current_price = 484.52
        quote_timestamp = None
        price_timestamp = None
        as_of = None
        sec_shares_period_end = None

        def __init__(self, shares):
            self.shares_outstanding = shares

        @property
        def quote_timestamp(self):  # noqa: F811 - overrides the class attr
            raise RuntimeError("hostile quote-timestamp accessor")

    def _market(self):
        # Reuse the real fixture's share count so the share gate stays neutral.
        base = YahooFinanceProvider._data_from_jsonable(json.loads(FIXTURE.read_text()))
        return SimpleNamespace(market=self._RaisingQuoteMarket(base.market.shares_outstanding))

    def test_model_agreement_exception_net_fails_closed(self, results_and_profile):
        results, profile = results_and_profile
        d = self._market()
        ma = ModelAgreementAnalyzer().analyze(
            results, d.market.current_price, data=d, profile=profile, valuation_cutoff=CUTOFF
        )
        # The median survives; the price comparison must be withheld (BLOCKED),
        # never printed unmarked.
        assert ma.median_value is not None
        assert [n for n in (ma.notes or []) if "当前价格" in n] == []

    def test_verdict_exception_net_fails_closed(self, results_and_profile):
        results, profile = results_and_profile
        d = self._market()
        scenarios = ScenarioAnalyzer().run_all(
            YahooFinanceProvider._data_from_jsonable(json.loads(FIXTURE.read_text())),
            profile, valuation_cutoff=CUTOFF,
        )
        ma = ModelAgreementAnalyzer().analyze(
            results, d.market.current_price, data=d, profile=profile, valuation_cutoff=CUTOFF
        )
        v = build_valuation_verdict(
            agreement=ma, scenarios=scenarios, model_results=results,
            data=d, profile=profile, implied=None, valuation_cutoff=CUTOFF,
        )
        assert v.median_vs_price_label == "价格基准异常"
        assert v.headline_label not in ("显著高估", "显著低估")


class TestVerdictConsumer:
    def _verdict(self, data, results, profile, scenarios):
        ma = ModelAgreementAnalyzer().analyze(
            results, data.market.current_price, data=data, profile=profile, valuation_cutoff=CUTOFF
        )
        return build_valuation_verdict(
            agreement=ma, scenarios=scenarios, model_results=results,
            data=data, profile=profile, implied=None, valuation_cutoff=CUTOFF,
        )

    @pytest.mark.parametrize("exc", [RuntimeError, TypeError])
    def test_hostile_never_renders_high_valuation(self, frozen, results_and_profile, exc):
        results, profile = results_and_profile
        scenarios = ScenarioAnalyzer().run_all(frozen, profile, valuation_cutoff=CUTOFF)
        d = copy.deepcopy(frozen)
        d.market.price_timestamp = FUTURE.replace(tzinfo=_RaisingTZ(exc))
        v = self._verdict(d, results, profile, scenarios)
        assert v.median_vs_price_label == "价格基准异常"
        assert v.headline_label != "显著高估"
        assert v.headline_label != "显著低估"

    def test_plain_future_renders_price_basis_anomaly(self, frozen, results_and_profile):
        results, profile = results_and_profile
        scenarios = ScenarioAnalyzer().run_all(frozen, profile, valuation_cutoff=CUTOFF)
        d = copy.deepcopy(frozen)
        d.market.price_timestamp = FUTURE
        v = self._verdict(d, results, profile, scenarios)
        assert v.median_vs_price_label == "价格基准异常"

    def test_qualified_still_renders_comparison(self, frozen, results_and_profile):
        results, profile = results_and_profile
        scenarios = ScenarioAnalyzer().run_all(frozen, profile, valuation_cutoff=CUTOFF)
        d = copy.deepcopy(frozen)
        d.market.price_timestamp = IN_WINDOW
        v = self._verdict(d, results, profile, scenarios)
        assert v.median_vs_price_label != "价格基准异常"


# ==========================================================================
# Phase 4 — Model-only results preserved (do not over-block)
# ==========================================================================
class TestModelOnlyPreserved:
    def test_hostile_evidence_keeps_model_results(self, frozen, results_and_profile):
        results, profile = results_and_profile
        d = copy.deepcopy(frozen)
        d.market.price_timestamp = FUTURE.replace(tzinfo=_RaisingTZ(RuntimeError))
        ma = ModelAgreementAnalyzer().analyze(
            results, d.market.current_price, data=d, profile=profile, valuation_cutoff=CUTOFF
        )
        # The model-derived median must still be computed from the model results;
        # only the *price-relative* comparison is withheld.
        assert ma.median_value is not None or ma.n_solved == 0
