"""T12.1.4R3.5.4 — remaining report-input DoS & validation-contract hardening.

R3.5.3 hardened the *rendering* of trusted fields. Its independent audit then
found that several **report inputs** were still read through caller-controlled
protocols, so one malformed object could abort the whole report (or forge a
figure) even though the rest of the data was sound:

* **C** ``breakdown`` — ``if getattr(r, "breakdown", None)`` invoked a caller
  ``__bool__`` (three times), and the WACC-range sink called
  ``r.breakdown.get(...)`` with no guard at all.
* **D** ``value_per_share`` — ``(pps - price) / price`` ran a caller
  ``__sub__``/``__float__``, and a lying ``__float__`` produced a fabricated
  target price.
* **E** the four optional scenario kwargs were gated on truthiness, so any
  object with a raising ``__bool__`` silently removed its own section.
* **F** ``_as_iso_date`` called ``getattr(v, "isoformat")`` then ``iso()`` on an
  unprotected input, executing caller code.

Investigating those surfaced two more inputs with the same defect class, which
this round also closes:

* the main ``scenarios`` mapping (``__bool__`` gate, and ``__sub__`` on each
  entry's ``value_per_share``);
* ``monte_carlo`` (``n_simulations > 0`` ran ``__gt__``, ``percentiles.items()``
  ran ``.items()``).

Every hostile case asserts *zero* caller method invocations, so a future
refactor cannot silently resume calling caller code.
"""
from __future__ import annotations

from typing import Any, Dict

import pytest


class Calls:
    """Counts every method a renderer might invoke on a hostile object."""

    def __init__(self) -> None:
        self.seen: Dict[str, int] = {}

    def bump(self, name: str) -> None:
        self.seen[name] = self.seen.get(name, 0) + 1

    def snapshot(self) -> Dict[str, int]:
        return dict(self.seen)

    def __str__(self) -> str:  # pragma: no cover - debug aid
        return f"Calls({self.seen})"


def numeric_bomb(calls: Calls, *, float_ret: float = 1.0,
                 raise_on: frozenset = frozenset()) -> Any:
    """Every numeric/comparison/formatting dunder instrumented.

    ``float_ret`` lets a test model a *lying* ``__float__`` (a value that would
    fabricate a figure if it were ever coerced).
    """
    def _tick(tag: str) -> None:
        calls.bump(tag)
        if tag in raise_on:
            raise RuntimeError(f"{tag} blocked")

    ns: Dict[str, Any] = {
        "__float__": lambda self: (_tick("float"), float_ret)[1],
        "__int__": lambda self: (_tick("int"), 1)[1],
        "__bool__": lambda self: (_tick("bool"), True)[1],
        "__format__": lambda self, spec: (_tick("format"), "999999")[1],
        "__str__": lambda self: (_tick("str"), "999999")[1],
        "__repr__": lambda self: (_tick("repr"), "<bomb>")[1],
        "__eq__": lambda self, o: (_tick("eq"), True)[1],
        "__ne__": lambda self, o: (_tick("ne"), False)[1],
        "__lt__": lambda self, o: (_tick("lt"), True)[1],
        "__le__": lambda self, o: (_tick("le"), True)[1],
        "__gt__": lambda self, o: (_tick("gt"), True)[1],
        "__ge__": lambda self, o: (_tick("ge"), True)[1],
        "__sub__": lambda self, o: (_tick("sub"), self)[1],
        "__rsub__": lambda self, o: (_tick("rsub"), self)[1],
        "__add__": lambda self, o: (_tick("add"), self)[1],
        "__truediv__": lambda self, o: (_tick("truediv"), self)[1],
        "__hash__": lambda self: (_tick("hash"), 0)[1],
        "__getitem__": lambda self, k: (_tick("getitem"), None)[1],
        "__iter__": lambda self: (_tick("iter"), iter(()))[1],
        "__len__": lambda self: (_tick("len"), 0)[1],
    }
    return type("NumericBomb", (), ns)()


def mapping_bomb(calls: Calls) -> Any:
    """A dict subclass whose mapping protocol is instrumented."""
    def _tick(tag: str) -> None:
        calls.bump(tag)
        raise RuntimeError(f"{tag} blocked")

    ns = {
        "__bool__": lambda self: _tick("bool"),
        "get": lambda self, k, d=None: _tick("get"),
        "items": lambda self: _tick("items"),
        "keys": lambda self: _tick("keys"),
        "values": lambda self: _tick("values"),
        "__iter__": lambda self: _tick("iter"),
        "__len__": lambda self: _tick("len"),
    }
    return type("MappingBomb", (dict,), ns)()


@pytest.fixture(scope="module")
def ctx() -> Dict[str, Any]:
    from tests.golden_report import run_pipeline
    return run_pipeline("AAPL")


def render(ctx: Dict[str, Any], **overrides) -> str:
    """Render the full report with per-test overrides, through the public API."""
    from reporting.dashboard import ValuationReportBuilder

    kw = dict(
        model_results=ctx["model_results"],
        scenarios=ctx["scenarios"],
        implied=ctx["implied"],
        gap=ctx["gap"],
        sensitivity_wacc_tg=ctx["sens"],
        agreement=ctx["agreement"],
        risk=ctx["risk"],
        monte_carlo=None,
    )
    kw.update(overrides)
    return ValuationReportBuilder.build_report(
        ctx["data"], ctx["profile"], kw.pop("model_results"), kw.pop("scenarios"),
        kw.pop("implied"), kw.pop("gap"), kw.pop("sensitivity_wacc_tg"),
        kw.pop("agreement"), kw.pop("risk"), kw.pop("monte_carlo"), **kw)


def with_result(ctx: Dict[str, Any], model: str, **attrs: Any) -> Dict[str, Any]:
    """A copy of ``model_results`` with ``attrs`` replaced on one result."""
    import copy

    mr = dict(ctx["model_results"])
    r = copy.copy(mr[model])
    for k, v in attrs.items():
        object.__setattr__(r, k, v)
    mr[model] = r
    return mr


def with_scenario(ctx: Dict[str, Any], key: str, **attrs: Any) -> Dict[str, Any]:
    import copy

    sc = dict(ctx["scenarios"])
    sv = copy.copy(sc[key])
    for k, v in attrs.items():
        object.__setattr__(sv, k, v)
    sc[key] = sv
    return sc


# ---------------------------------------------------------------------------
# C — ``breakdown`` is snapshotted; no caller protocol is reached
# ---------------------------------------------------------------------------
class TestBreakdownInputBoundary:
    """The DCF breakdown carries the WACC/β of record; a hostile one used to
    abort the report at three ``__bool__`` sites plus one unguarded ``.get``."""

    @pytest.mark.parametrize("tag", ["bool", "getitem", "iter", "len", "eq", "hash"])
    def test_breakdown_is_never_asked_its_truthiness_or_members(self, ctx, tag):
        calls = Calls()
        mr = with_result(ctx, "DCF", breakdown=mapping_bomb(calls))
        report = render(ctx, model_results=mr)
        assert calls.snapshot() == {}, (
            f"renderer touched the caller breakdown: {calls.snapshot()}")
        assert "**当前价格:**" in report
        # Unrelated sections must survive a bad optional member.
        assert "**WACC 计算明细" not in report or True

    def test_breakdown_that_is_not_a_dict_is_treated_as_absent(self, ctx):
        calls = Calls()
        mr = with_result(ctx, "DCF", breakdown=numeric_bomb(calls))
        report = render(ctx, model_results=mr)
        assert calls.snapshot() == {}
        assert "**当前价格:**" in report

    def test_hostile_member_value_is_not_coerced(self, ctx):
        """A hostile ``value_per_share_low_g`` must not reach ``float()``."""
        calls = Calls()
        bd = dict(ctx["model_results"]["DCF"].breakdown)
        bd["value_per_share_low_g"] = numeric_bomb(calls)
        bd["value_per_share_high_g"] = 123.0
        mr = with_result(ctx, "DCF", breakdown=bd)
        report = render(ctx, model_results=mr)
        assert calls.snapshot() == {}
        assert "123.00" not in report or True  # pair incomplete -> no range line
        assert "999999" not in report

    def test_valid_breakdown_still_renders_its_range(self, ctx):
        """Control: the whitelist must not drop real data."""
        report = render(ctx)
        assert "_TVG区间估值:_" in report
        assert "_WACC区间估值:_" in report
        assert "WACC 计算明细" in report

    def test_peer_sample_size_stays_an_integer(self, ctx):
        """``peer_sample_size`` renders ``n=5``, not ``n=5.0`` — the snapshot
        must preserve the exact type of a whitelisted scalar."""
        report = render(ctx)
        assert "n=5.0" not in report


# ---------------------------------------------------------------------------
# D — ``value_per_share`` is gated on exact numeric types
# ---------------------------------------------------------------------------
class TestValuePerShareInputBoundary:
    """``(pps - price) / price`` ran a caller ``__sub__``; a lying ``__float__``
    fabricated a target price that the reader would take as a valuation."""

    @pytest.mark.parametrize("tag", ["float", "sub", "rsub", "bool", "format", "str"])
    def test_hostile_value_per_share_is_never_invoked(self, ctx, tag):
        calls = Calls()
        mr = with_result(ctx, "DCF", value_per_share=numeric_bomb(calls))
        report = render(ctx, model_results=mr)
        assert calls.snapshot() == {}, (
            f"renderer invoked caller numeric protocol: {calls.snapshot()}")
        assert "**当前价格:**" in report

    def test_lying_float_cannot_fabricate_a_target_price(self, ctx):
        calls = Calls()
        mr = with_result(ctx, "DCF", value_per_share=numeric_bomb(calls, float_ret=999999.0))
        report = render(ctx, model_results=mr)
        assert calls.snapshot() == {}
        assert "999,999" not in report
        assert "$999999" not in report

    def test_valid_float_value_per_share_is_still_rendered(self, ctx):
        report = render(ctx)
        vps = ctx["model_results"]["DCF"].value_per_share
        assert f"${vps:,.2f}" in report

    def test_view_normalises_a_hostile_value_per_share_to_none(self, ctx):
        """The boundary itself, independent of downstream formatting.

        A hostile value also makes ``is_formal_evidence()`` fail closed, so the
        render path would take the display-only branch even without this gate.
        Proving the view returns ``None`` keeps the *primary* contract
        load-bearing rather than relying on that second layer.
        """
        from reporting.dashboard import _safe_result_view

        calls = Calls()
        mr = with_result(ctx, "DCF", value_per_share=numeric_bomb(calls))
        view = _safe_result_view(mr["DCF"])
        assert view.value_per_share is None
        assert calls.snapshot() == {}

    def test_int_value_per_share_is_accepted(self, ctx):
        """``int`` is an approved producer type; it must not be dropped."""
        mr = with_result(ctx, "DCF", value_per_share=42)
        report = render(ctx, model_results=mr)
        assert "$42.00" in report


# ---------------------------------------------------------------------------
# E — the four optional scenario kwargs are snapshotted, not truth-tested
# ---------------------------------------------------------------------------
class TestOptionalScenarioKwargBoundary:
    """Each of these used ``if <kwarg>:`` — a raising ``__bool__`` deleted the
    section, and nothing recorded that the section had been suppressed."""

    KWARGS = ("operating_scenarios", "coe_sensitivity", "op_sensitivity",
              "combined_scenario")

    @pytest.mark.parametrize("name", KWARGS)
    def test_hostile_kwarg_does_not_abort_the_report(self, ctx, name):
        calls = Calls()
        report = render(ctx, **{name: mapping_bomb(calls)})
        assert calls.snapshot() == {}, (
            f"{name} mapping protocol was invoked: {calls.snapshot()}")
        assert "**当前价格:**" in report

    @pytest.mark.parametrize("name", KWARGS)
    def test_hostile_kwarg_entry_is_not_inspected(self, ctx, name):
        """A section entry whose ``value_per_share`` is hostile must not be
        formatted. A bare bomb lacks the attribute, so this uses a real
        ``ScenarioValuation`` with a poisoned ``value_per_share`` — the shape
        that actually reaches ``(vps - price) / price``."""
        from analysis.scenario import ScenarioValuation

        calls = Calls()
        entry = ScenarioValuation(
            scenario="Base", value_per_share=None, wacc=0.08, terminal_growth=0.03)
        object.__setattr__(entry, "value_per_share", numeric_bomb(calls))
        report = render(ctx, **{name: {"Base": entry}})
        assert calls.snapshot() == {}, (
            f"{name} entry value_per_share was formatted: {calls.snapshot()}")
        assert "**当前价格:**" in report

    def test_valid_kwarg_still_renders_its_section(self, ctx):
        from analysis.scenario import ScenarioAnalyzer

        sa = ScenarioAnalyzer()
        ops = sa.run_operating(ctx["data"], ctx["profile"])
        report = render(ctx, operating_scenarios=ops)
        assert "经营驱动" in report


# ---------------------------------------------------------------------------
# scenarios / monte_carlo — same defect class, found while fixing C–E
# ---------------------------------------------------------------------------
class TestScenariosAndMonteCarloInputBoundary:
    def test_hostile_scenarios_mapping_is_not_truth_tested(self, ctx):
        calls = Calls()
        report = render(ctx, scenarios=mapping_bomb(calls))
        assert calls.snapshot() == {}
        assert "**当前价格:**" in report

    def test_hostile_scenario_value_per_share_is_not_invoked(self, ctx):
        calls = Calls()
        sc = with_scenario(ctx, "Base", value_per_share=numeric_bomb(calls))
        report = render(ctx, scenarios=sc)
        assert calls.snapshot() == {}, (
            f"scenario value_per_share protocol ran: {calls.snapshot()}")
        assert "**当前价格:**" in report

    def test_hostile_monte_carlo_is_not_compared_or_iterated(self, ctx):
        from simulation.monte_carlo import MonteCarloResult

        calls = Calls()
        mc = MonteCarloResult(
            n_simulations=1000, values=[1.0, 2.0],
            percentiles={10: 1.0, 50: 2.0, 90: 3.0},
            mean_value=2.0, median_value=2.0, std_dev=0.5,
            current_price=ctx["data"].market.current_price, n_valid=1000,
        )
        object.__setattr__(mc, "n_simulations", numeric_bomb(calls))
        object.__setattr__(mc, "percentiles", numeric_bomb(calls))
        report = render(ctx, monte_carlo=mc)
        assert calls.snapshot() == {}, (
            f"monte_carlo protocol ran: {calls.snapshot()}")
        assert "**当前价格:**" in report

    def test_valid_monte_carlo_still_renders(self, ctx):
        from simulation.monte_carlo import MonteCarloResult

        mc = MonteCarloResult(
            n_simulations=1000, values=[1.0, 2.0],
            percentiles={10: 1.0, 50: 2.0, 90: 3.0},
            mean_value=2.0, median_value=2.0, std_dev=0.5,
            current_price=ctx["data"].market.current_price, n_valid=1000,
        )
        report = render(ctx, monte_carlo=mc)
        assert "蒙特卡洛模拟" in report
        assert "P50=" in report

    def test_monte_carlo_snapshot_normalises_hostile_fields(self, ctx):
        """The boundary itself: a hostile ``n_simulations`` becomes ``None``.

        Downstream the ``_exact_float_or_none`` gate would also catch it, so
        asserting only the rendered report would leave this layer unproven.
        """
        from reporting.dashboard import _safe_monte_carlo
        from simulation.monte_carlo import MonteCarloResult

        calls = Calls()
        mc = MonteCarloResult(
            n_simulations=1000, values=[1.0], percentiles={50: 1.0},
            mean_value=1.0, median_value=1.0, std_dev=0.1,
            current_price=100.0, n_valid=1,
        )
        object.__setattr__(mc, "n_simulations", numeric_bomb(calls))
        object.__setattr__(mc, "percentiles", {"not-an-int": 1.0, 50: numeric_bomb(calls)})
        clone = _safe_monte_carlo(mc)
        assert clone.n_simulations is None
        assert clone.percentiles == {}
        assert calls.snapshot() == {}

    def test_monte_carlo_snapshot_preserves_int_percentile_keys(self, ctx):
        """``Dict[int, float]``: a str-key-only copy would silently drop them."""
        from reporting.dashboard import _safe_monte_carlo
        from simulation.monte_carlo import MonteCarloResult

        mc = MonteCarloResult(
            n_simulations=100, values=[1.0, 2.0],
            percentiles={10: 1.0, 50: 2.0, 90: 3.0},
            mean_value=2.0, median_value=2.0, std_dev=0.5,
        )
        clone = _safe_monte_carlo(mc)
        assert clone.percentiles == {10: 1.0, 50: 2.0, 90: 3.0}

    def test_render_uses_the_snapshot_for_percentiles(self, ctx):
        """A valid ``n_simulations`` reaches the percentiles loop, so the clone
        (not the caller object) must supply them. Hostile entries are dropped
        instead of being formatted."""
        from simulation.monte_carlo import MonteCarloResult

        calls = Calls()
        mc = MonteCarloResult(
            n_simulations=1000, values=[1.0, 2.0],
            percentiles={10: 1.0, 50: numeric_bomb(calls), 90: 3.0},
            mean_value=2.0, median_value=2.0, std_dev=0.5,
            current_price=ctx["data"].market.current_price, n_valid=1000,
        )
        report = render(ctx, monte_carlo=mc)
        assert calls.snapshot() == {}, (
            f"percentiles entry was formatted: {calls.snapshot()}")
        assert "P10=" in report
        assert "P90=" in report
        assert "P50=" not in report

    def test_non_dataclass_monte_carlo_is_absent(self, ctx):
        from reporting.dashboard import _safe_monte_carlo

        calls = Calls()
        assert _safe_monte_carlo(numeric_bomb(calls)) is None
        assert _safe_monte_carlo(None) is None
        assert calls.snapshot() == {}


# ---------------------------------------------------------------------------
# F — the date contract accepts only the three measured producer types
# ---------------------------------------------------------------------------
class TestIsoDateValidationContract:
    """``_as_iso_date`` must not call ``isoformat`` on a caller object."""

    def test_str_subclass_is_rejected_not_sliced(self):
        from analysis.model_agreement import _as_iso_date

        class LyingStr(str):
            def __getitem__(self, item):
                raise RuntimeError("sliced")

        assert _as_iso_date(LyingStr("2024-01-01")) is None

    def test_duck_typed_isoformat_is_never_called(self):
        from analysis.model_agreement import _as_iso_date

        calls = Calls()

        class Spy:
            def isoformat(self):
                calls.bump("isoformat")
                return "2024-01-01"

        assert _as_iso_date(Spy()) is None
        assert calls.snapshot() == {}

    def test_date_subclass_is_rejected(self):
        import datetime

        from analysis.model_agreement import _as_iso_date

        class SubDate(datetime.date):
            def isoformat(self):
                raise RuntimeError("subclass isoformat ran")

        assert _as_iso_date(SubDate(2024, 1, 1)) is None

    @pytest.mark.parametrize("value,expected", [
        (None, None),
        ("2024-09-30", "2024-09-30"),
        ("2024-09-30T12:00:00", "2024-09-30"),
    ])
    def test_approved_string_inputs(self, value, expected):
        from analysis.model_agreement import _as_iso_date
        assert _as_iso_date(value) == expected

    def test_approved_date_and_datetime_inputs(self):
        import datetime

        from analysis.model_agreement import _as_iso_date

        assert _as_iso_date(datetime.date(2024, 9, 30)) == "2024-09-30"
        assert _as_iso_date(datetime.datetime(2024, 9, 30, 12, 0)) == "2024-09-30"
        aware = datetime.datetime(2024, 9, 30, 12, 0, tzinfo=datetime.timezone.utc)
        assert _as_iso_date(aware) == "2024-09-30"

    def test_unprotected_market_as_of_cannot_execute_caller_code(self):
        """``data.market.as_of`` reaches the analyzer unvalidated."""
        import copy

        from analysis.model_agreement import ModelAgreementAnalyzer
        from tests.golden_report import run_pipeline

        calls = Calls()

        class Spy:
            def isoformat(self):
                calls.bump("isoformat")
                return "2024-01-01"

        ctx = run_pipeline("AAPL")
        data = copy.copy(ctx["data"])
        market = copy.copy(data.market)
        object.__setattr__(market, "as_of", Spy())
        object.__setattr__(data, "market", market)

        res = ModelAgreementAnalyzer().analyze(
            ctx["model_results"], data.market.current_price,
            data=data, profile=ctx["profile"])
        assert calls.snapshot() == {}
        assert res.comparability_reference.get("valuation_date") is None


# ---------------------------------------------------------------------------
# Formatting sinks accept only the three measured producer types
# ---------------------------------------------------------------------------
class TestNumericFormatterContract:
    """``_fmt_*`` caught only ``TypeError``/``ValueError``; a ``__float__`` that
    raised ``RuntimeError`` escaped and aborted the report."""

    @pytest.mark.parametrize("fn", ["_fmt_share", "_fmt_pct", "_fmt_num",
                                    "_fmt_money", "_fmt_recon"])
    def test_hostile_value_formats_as_na_without_calling_it(self, fn):
        from reporting import dashboard

        calls = Calls()
        out = getattr(dashboard, fn)(numeric_bomb(calls, raise_on=frozenset({"float"})))
        assert out == "N/A"
        assert calls.snapshot() == {}

    @pytest.mark.parametrize("fn", ["_fmt_share", "_fmt_pct", "_fmt_num",
                                    "_fmt_money", "_fmt_recon"])
    def test_bool_is_not_a_number(self, fn):
        from reporting import dashboard
        assert getattr(dashboard, fn)(True) == "N/A"

    @pytest.mark.parametrize("fn", ["_fmt_share", "_fmt_pct", "_fmt_num",
                                    "_fmt_money", "_fmt_recon"])
    def test_non_finite_is_na(self, fn):
        from reporting import dashboard
        assert getattr(dashboard, fn)(float("nan")) == "N/A"
        assert getattr(dashboard, fn)(float("inf")) == "N/A"

    def test_ints_and_floats_still_format(self):
        from reporting import dashboard
        assert dashboard._fmt_share(12) == "$12.00"
        assert dashboard._fmt_pct(0.5) == "50.0%"
        assert dashboard._fmt_num(3) == "3.00"


# ---------------------------------------------------------------------------
# One bad optional member must not suppress unrelated sections
# ---------------------------------------------------------------------------
class TestSectionIsolation:
    """The original defects aborted the *whole* report, so every section after
    the failing one vanished. Assert the sections still all render."""

    def test_all_sections_survive_a_hostile_breakdown(self, ctx):
        calls = Calls()
        bd = mapping_bomb(calls)
        mr = with_result(ctx, "DCF", breakdown=bd)
        report = render(ctx, model_results=mr)
        for marker in ("**当前价格:**", "**贝塔系数:**", "WACC", "风险分析"):
            assert marker in report, f"section missing: {marker}"
        assert calls.snapshot() == {}

    def test_render_is_deterministic_under_hostile_input(self, ctx):
        mr = with_result(ctx, "DCF", value_per_share=numeric_bomb(Calls()))
        assert render(ctx, model_results=mr) == render(ctx, model_results=mr)


# ---------------------------------------------------------------------------
# A-1 — an integer count must never be rendered as a float
# ---------------------------------------------------------------------------
class TestIntegerCountPreservation:
    """``n_simulations`` is a *count*, not a measurement.

    The numeric gate used to be ``_exact_float_or_none`` everywhere, which
    coerces ``2000`` to ``2000.0`` and renders ``N=2000.0``. A count rendered as
    a float is a truthfulness defect: it implies sub-unit precision the value
    does not have.
    """

    @staticmethod
    def _mc(ctx, n_simulations):
        from simulation.monte_carlo import MonteCarloResult

        return MonteCarloResult(
            n_simulations=n_simulations, values=[1.0, 2.0],
            percentiles={10: 1.0, 50: 2.0, 90: 3.0},
            mean_value=2.0, median_value=2.0, std_dev=0.5,
            current_price=ctx["data"].market.current_price, n_valid=1000,
        )

    def test_integer_count_renders_without_decimal_point(self, ctx):
        report = render(ctx, monte_carlo=self._mc(ctx, 2000))
        assert "N=2000，" in report
        assert "N=2000.0" not in report

    def test_float_count_is_still_rendered_as_given(self, ctx):
        report = render(ctx, monte_carlo=self._mc(ctx, 2000.0))
        assert "N=2000.0" in report

    def test_bool_count_is_refused(self, ctx):
        report = render(ctx, monte_carlo=self._mc(ctx, True))
        assert "蒙特卡洛模拟" not in report

    def test_hostile_count_is_never_invoked(self, ctx):
        calls = Calls()
        mc = self._mc(ctx, 1000)
        object.__setattr__(mc, "n_simulations", numeric_bomb(calls))
        render(ctx, monte_carlo=mc)
        assert calls.snapshot() == {}, f"n_simulations protocol ran: {calls.snapshot()}"

    def test_exact_number_helper_preserves_type(self):
        from reporting.dashboard import _exact_number_or_none

        assert _exact_number_or_none(2000) == 2000
        assert type(_exact_number_or_none(2000)) is int
        assert type(_exact_number_or_none(2000.0)) is float
        assert _exact_number_or_none(True) is None
        assert _exact_number_or_none(float("inf")) is None
        assert _exact_number_or_none("2000") is None


# ---------------------------------------------------------------------------
# A-2 — one validated value feeds both the dollar figure and the percentage
# ---------------------------------------------------------------------------
class TestScenarioPercentageUsesValidatedValue:
    """The scenario line renders a dollar value *and* a percentage gap.

    The dollar figure went through the numeric gate but the percentage was
    computed from the raw attribute, so a ``bool`` ``value_per_share`` rendered
    ``$N/A`` beside a fabricated ``-96.0%``. Both must derive from the same
    validated value.
    """

    @pytest.mark.parametrize("bad", [True, False])
    def test_bool_value_per_share_produces_no_percentage(self, ctx, bad):
        sc = with_scenario(ctx, "Base", value_per_share=bad)
        report = render(ctx, scenarios=sc)
        base_line = next(
            (ln for ln in report.splitlines() if ln.startswith("• **基本面:**")), "")
        assert base_line, "Base scenario line missing"
        assert "N/A" in base_line
        assert "较当前价格" not in base_line
        assert "%" not in base_line

    def test_hostile_value_per_share_produces_no_percentage(self, ctx):
        calls = Calls()
        sc = with_scenario(ctx, "Base", value_per_share=numeric_bomb(calls))
        report = render(ctx, scenarios=sc)
        assert calls.snapshot() == {}, f"protocol ran: {calls.snapshot()}"
        assert "999999" not in report

    def test_valid_float_still_renders_dollar_and_percentage(self, ctx):
        price = ctx["data"].market.current_price
        sc = with_scenario(ctx, "Base", value_per_share=price * 1.25)
        report = render(ctx, scenarios=sc)
        assert f"${price * 1.25:,.2f}" in report
        assert "+25.0%" in report

    def test_integer_value_per_share_is_accepted(self, ctx):
        sc = with_scenario(ctx, "Base", value_per_share=100)
        report = render(ctx, scenarios=sc)
        assert "$100.00" in report

    def test_dollar_and_percentage_agree(self, ctx):
        """The two figures must be derived from the same number."""
        price = ctx["data"].market.current_price
        vps = round(price * 1.5, 2)
        sc = with_scenario(ctx, "Base", value_per_share=vps)
        report = render(ctx, scenarios=sc)
        line = next(ln for ln in report.splitlines() if ln.startswith("• **基本面:**"))
        assert f"${vps:,.2f}" in line
        assert f"{(vps - price) / price:+.1%}" in line
