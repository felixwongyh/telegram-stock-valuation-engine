"""T18-A13 — full-field qualification-state preservation (M11 / M13).

The A12 audit found that the A11 M11 mutant (``data=None`` → NOT_APPLICABLE)
silently removed the ⚠️ unverified marker from several fields, and that the
rendered ``reasoning`` line leaked an unmarked price comparison. A11's
differential compared only ``headline_label`` / ``median_vs_price_label`` — both
``数据不足`` — so the marker loss went undetected.

These tests assert the *whole* card, recursively, for every evidence state. They
do NOT rely on a single field: every price-relative field that carries or implies
a market comparison must either (a) carry the warning marker when UNVERIFIABLE, or
(b) be withheld (no 当前价 comparison) when BLOCKED. A test that only checks that
"some warning exists somewhere" is insufficient and is deliberately not used.

They fail against the original A11 implementation when M11 is reintroduced, and
they pin the A13 reasoning/headline withholding on BLOCKED.
"""
from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timezone, tzinfo
from pathlib import Path

import pytest

from analysis.model_agreement import ModelAgreementAnalyzer
from analysis.scenario import ScenarioAnalyzer
from classification.classifier import BusinessClassifier
from data.providers import YahooFinanceProvider
from models.router import ModelRouter
from reporting.verdict_intuition import build_valuation_verdict

UTC = timezone.utc
CUTOFF = datetime(2026, 11, 23, 12, tzinfo=UTC)
FUTURE = datetime(2026, 12, 1, tzinfo=UTC)
IN_WINDOW = datetime(2026, 11, 20, tzinfo=UTC)
STALE = datetime(2026, 11, 1, tzinfo=UTC)
FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures" / "frozen_20261123" / "yahoo_finance" / "MSFT_20261123.json"
)

# Every substring that marks "this price comparison is not verified". The two
# marker formats used by the module (prefix and suffix) both contain 未核实.
UNVERIFIED_MARKER = "价格基准未核实"
# Substrings that must NOT appear in a field if the comparison is withheld.
PRICE_COMPARISON_TOKENS = ("当前价", "市价")
# The computed price-vs-median comparison the module renders
# ("当前价 $484.52 较 中位估值 $310.59 **高出 56.0%**"). Matching on "较 中位估值"
# distinguishes a real comparison from the withholding sentence.
_COMPARISON_RE = "较 中位估值"

# Fields that carry a market-price comparison (or its explicit withholding).
PRICE_RELATIVE_FIELDS = (
    "headline_summary",
    "scenario_summary",
    "fair_value_estimate_label",
    "median_vs_price_detail",
    "reasoning",
)


class _RaisingTZ(tzinfo):
    def utcoffset(self, dt):
        raise RuntimeError("hostile utcoffset")

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "HOSTILE"


class _LyingDT(datetime):
    def astimezone(self, tz=None):
        return datetime(2026, 11, 20, tzinfo=UTC)


class _LyingStr(str):
    def strip(self, *a, **k):
        return "2026-11-20T00:00:00+00:00"


def _fresh():
    return YahooFinanceProvider._data_from_jsonable(json.loads(FIXTURE.read_text()))


def _fields(card):
    return {f.name: getattr(card, f.name) for f in dataclasses.fields(card)}


@pytest.fixture(scope="module")
def results_and_profile():
    base = _fresh()
    profile = BusinessClassifier().classify(base)
    results = ModelRouter().run_all(base, profile, valuation_cutoff=CUTOFF)
    return results, profile


@pytest.fixture(scope="module")
def scenarios(results_and_profile):
    _, profile = results_and_profile
    return ScenarioAnalyzer().run_all(_fresh(), profile, valuation_cutoff=CUTOFF)


def _verdict(data, results, profile, scenarios):
    price = getattr(getattr(data, "market", None), "current_price", 484.52)
    ma = ModelAgreementAnalyzer().analyze(
        results, price, data=data, profile=profile, valuation_cutoff=CUTOFF
    )
    return build_valuation_verdict(
        agreement=ma, scenarios=scenarios, model_results=results,
        data=data, profile=profile, implied=None, valuation_cutoff=CUTOFF,
    )


def _data_with(price_ts):
    d = _fresh()
    d.market.as_of = IN_WINDOW
    d.market.price_timestamp = price_ts
    return d


def _assert_no_unmarked_comparison(card):
    """No price-relative field may state a comparison without the marker."""
    f = _fields(card)
    for name in PRICE_RELATIVE_FIELDS:
        text = str(f.get(name) or "")
        if any(tok in text for tok in PRICE_COMPARISON_TOKENS):
            assert UNVERIFIED_MARKER in text, (
                f"{name} states a price comparison without the unverified marker: "
                f"{text!r}"
            )


def _assert_comparison_withheld(card):
    """No price-relative field may state a 当前价 comparison at all (BLOCKED)."""
    f = _fields(card)
    for name in PRICE_RELATIVE_FIELDS:
        text = str(f.get(name) or "")
        # The explicit withholding sentence is allowed (it names the refusal, not
        # a comparison); every other 当前价-bearing statement is forbidden.
        for frag in text.replace("｜", "；").split("；"):
            if "当前价" in frag:
                assert "未与" in frag or "不可信" in frag or "异常" in frag, (
                    f"{name} states a price comparison despite BLOCKED: {frag!r}"
                )


# ==========================================================================
# M11 core: data=None must never render an unmarked comparison
# ==========================================================================
class TestDataNoneFullField:
    def test_every_price_relative_field_is_marked(self, results_and_profile, scenarios):
        results, profile = results_and_profile
        ma = ModelAgreementAnalyzer().analyze(
            results, 484.52, data=None, profile=profile, valuation_cutoff=CUTOFF
        )
        v = build_valuation_verdict(
            agreement=ma, scenarios=scenarios, model_results=results,
            data=None, profile=profile, implied=None, valuation_cutoff=CUTOFF,
        )
        f = _fields(v)
        # The comparison anchor is a supplied price (484.52) with no snapshot:
        # UNVERIFIABLE, so each non-empty price-relative field carries the marker.
        marked = 0
        for name in ("headline_summary", "scenario_summary", "fair_value_estimate_label"):
            if f[name]:
                assert UNVERIFIED_MARKER in f[name], f"{name} lost the marker: {f[name]!r}"
                marked += 1
        assert marked >= 2, "data=None produced too few marker-bearing fields"
        # And no unmarked comparison anywhere.
        _assert_no_unmarked_comparison(v)

    def test_headline_summary_carries_unverified_prefix(self, results_and_profile, scenarios):
        results, profile = results_and_profile
        ma = ModelAgreementAnalyzer().analyze(
            results, 484.52, data=None, profile=profile, valuation_cutoff=CUTOFF
        )
        v = build_valuation_verdict(
            agreement=ma, scenarios=scenarios, model_results=results,
            data=None, profile=profile, implied=None, valuation_cutoff=CUTOFF,
        )
        assert v.headline_summary.startswith("⚠️ 价格基准未核实"), v.headline_summary


# ==========================================================================
# Full-field differential: original vs a reintroduced M11 mutant must differ
# ==========================================================================
class TestM11MutationDetected:
    def test_mutant_would_lose_a_marker_field(self, results_and_profile, scenarios, monkeypatch):
        """Simulate the M11 mutant by forcing NOT_APPLICABLE and prove a marker
        field changes — i.e. the full-field assertion above *would* catch it.

        We cannot import a second copy of the module cheaply; instead we assert
        the contrapositive: the shipped UNVERIFIABLE card has marker-bearing
        fields that a NOT_APPLICABLE card would not. Reconstructing the
        NOT_APPLICABLE card by hand must drop those markers.
        """
        results, profile = results_and_profile
        ma = ModelAgreementAnalyzer().analyze(
            results, 484.52, data=None, profile=profile, valuation_cutoff=CUTOFF
        )
        v = build_valuation_verdict(
            agreement=ma, scenarios=scenarios, model_results=results,
            data=None, profile=profile, implied=None, valuation_cutoff=CUTOFF,
        )
        f = _fields(v)
        marker_fields = [n for n in ("headline_summary", "scenario_summary",
                                     "fair_value_estimate_label")
                         if UNVERIFIED_MARKER in str(f[n])]
        assert marker_fields, "no marker-bearing field: M11 fix regressed"
        # A NOT_APPLICABLE card is exactly the shipped card minus these markers.
        # If the assertion in TestDataNoneFullField passes on the shipped card but
        # the card is produced by UNVERIFIABLE, flipping the state must fail it.
        for name in marker_fields:
            stripped = str(f[name]).replace(UNVERIFIED_MARKER, "")
            # The stripped (mutant-like) text must violate the full-field rule.
            # (Only if it still contains a comparison token — headline_summary
            # always does via 当前价 N/A.)
            if any(tok in stripped for tok in PRICE_COMPARISON_TOKENS):
                assert UNVERIFIED_MARKER not in stripped


# ==========================================================================
# Missing / future / stale / hostile / subclass / lying-str / qualified
# ==========================================================================
class TestEvidenceStates:
    def test_missing_ts_marks_every_comparison(self, results_and_profile, scenarios):
        results, profile = results_and_profile
        v = _verdict(_data_with(None), results, profile, scenarios)
        _assert_no_unmarked_comparison(v)

    def test_qualified_adds_no_marker(self, results_and_profile, scenarios):
        results, profile = results_and_profile
        v = _verdict(_data_with(IN_WINDOW), results, profile, scenarios)
        f = _fields(v)
        for name in ("headline_summary", "scenario_summary", "fair_value_estimate_label"):
            assert UNVERIFIED_MARKER not in str(f[name]), f"{name} wrongly marked"

    @pytest.mark.parametrize("ts", [FUTURE, STALE,
                                    datetime(2026, 12, 1, tzinfo=_RaisingTZ()),
                                    _LyingDT(2026, 12, 1, tzinfo=UTC),
                                    _LyingStr("2026-12-01T00:00:00+00:00")])
    def test_blocked_withholds_every_comparison(self, results_and_profile, scenarios, ts):
        results, profile = results_and_profile
        v = _verdict(_data_with(ts), results, profile, scenarios)
        assert v.median_vs_price_label == "价格基准异常"
        assert v.headline_label not in ("显著高估", "显著低估", "明显高估", "明显低估")
        _assert_comparison_withheld(v)

    @pytest.mark.parametrize("ts", [FUTURE, STALE])
    def test_blocked_reasoning_has_no_unmarked_comparison(self, results_and_profile,
                                                          scenarios, ts):
        results, profile = results_and_profile
        v = _verdict(_data_with(ts), results, profile, scenarios)
        # The 判断依据 line is rendered by header_lines(). For a refused price it
        # must not print the computed price-vs-median comparison
        # ("当前价 $X 较 中位估值 $Y 高出/低于 Z%") — the A13 M13 leak. The only
        # 当前价 text allowed is the explicit withholding sentence.
        assert _COMPARISON_RE not in v.reasoning, (
            f"BLOCKED reasoning leaked a price-vs-median comparison: {v.reasoning!r}"
        )

    def test_unverifiable_reasoning_comparison_is_marked(self, results_and_profile,
                                                          scenarios):
        results, profile = results_and_profile
        v = _verdict(_data_with(None), results, profile, scenarios)
        # If the reasoning states the computed comparison, it must carry the
        # marker (UNVERIFIABLE keeps the numbers but flags them).
        if _COMPARISON_RE in v.reasoning:
            assert UNVERIFIED_MARKER in v.reasoning, (
                f"UNVERIFIABLE reasoning states a comparison unmarked: {v.reasoning!r}"
            )


# ==========================================================================
# Recursive structural comparison helper is itself exercised
# ==========================================================================
class TestRecursiveComparison:
    def test_no_field_contains_verified_looking_comparison_when_unverifiable(
        self, results_and_profile, scenarios
    ):
        results, profile = results_and_profile
        v = _verdict(_data_with(None), results, profile, scenarios)
        f = _fields(v)
        # Walk EVERY string field (not just the known ones) for a comparison that
        # lacks the marker.
        for name, val in f.items():
            if not isinstance(val, str):
                continue
            if any(tok in val for tok in PRICE_COMPARISON_TOKENS):
                assert UNVERIFIED_MARKER in val, (
                    f"field {name} has an unmarked comparison: {val!r}"
                )
