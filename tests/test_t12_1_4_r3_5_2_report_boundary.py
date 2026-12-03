"""T12.1.4R3.5.2 — dashboard/report input-boundary hardening.

R3.5.1 made the *status decision* identity-only, but the audit found four
report-boundary defects that survived it:

* **F-3** ``build_report(implied=...)`` is a public input, and
  ``_implied_section`` compared the caller's ``*_status`` with ``==`` and used
  it as a dict key. A hostile ``__hash__``/``__eq__`` could abort the whole
  report or forge the label ``不可解（约束区间为空）``.
* **F-1** ``_status_label`` read ``.value``/``.name`` *before* validating the
  input type, so a hostile property executed during classification.
* **F-2** the non-success display branch fell back to the raw status text, so a
  status that merely *says* ``"Solved"`` rendered as a solve.
* **F-4** ``_basis == _exp`` ran a caller-supplied ``__ne__``, letting a
  mismatched denominator's audit row read as expected.

This module proves the fixes and — for the static guard — that it is
non-vacuous against the exact expressions that were unsafe.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Static guard: enum members and their ``.value`` must never meet ``==``
# ---------------------------------------------------------------------------
class TestStaticGuardStatusComparisons:
    """AST guard over the report/consumer path.

    R3.5.1's guard matched only a *bare* ``SolverStatus.X`` node, so
    ``st == SolverStatus.APPROXIMATE.value`` — the exact F-3 expression — slipped
    through. This guard additionally matches ``<Enum>.<MEMBER>.value`` on either
    side of ``==``/``!=``.

    Membership is checked narrowly: only a value whose *name* marks it as
    caller-supplied status (``status``, ``st``, ``*_status``) tested against a
    non-literal container is a finding. Model names and internal ``id()`` sets
    are ordinary internal data, not the untrusted-status path this guard exists
    to protect.
    """

    MODULES = [
        REPO / "reporting" / "dashboard.py",
        REPO / "analysis" / "model_agreement.py",
        REPO / "models" / "base.py",
    ]

    ENUMS = {"SolverStatus", "ShareCountBasis"}

    #: Variables that hold an already-normalized approved primitive. Comparing
    #: these with ``==`` is a plain str-vs-str test and is the *fix*, not a
    #: finding. The list is explicit so a new status variable cannot silently
    #: inherit the exemption.
    NORMALIZED_NAMES = {"_st_text", "_status_text", "_basis_text", "_exp"}

    @classmethod
    def _is_untrusted_status(cls, node):
        """True for an expression holding caller-supplied status.

        Either an attribute read off a result (``r.status``, ``result.status``)
        or a bare name that looks like a status variable and is *not* one of the
        known-normalized ones.
        """
        if isinstance(node, ast.Attribute):
            return node.attr == "status"
        if isinstance(node, ast.Name):
            lowered = node.id.lower()
            if node.id in cls.NORMALIZED_NAMES:
                return False
            return lowered in ("status", "st", "s") or lowered.endswith("_status")
        return False

    @classmethod
    def _enum_ref(cls, node):
        """True for ``Enum.MEMBER`` or ``Enum.MEMBER.value``."""
        if not isinstance(node, ast.Attribute):
            return False
        if node.attr == "value" and isinstance(node.value, ast.Attribute):
            node = node.value
        return (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in cls.ENUMS
        )

    @classmethod
    def _literal_of_enums(cls, node):
        """True for a literal tuple/list/set whose members are enum refs."""
        return (
            isinstance(node, (ast.Tuple, ast.List, ast.Set))
            and bool(node.elts)
            and all(cls._enum_ref(e) for e in node.elts)
        )

    @classmethod
    def _scan(cls, tree):
        hits = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            operands = [node.left, *node.comparators]
            for op, left, right in zip(node.ops, operands, operands[1:]):
                if isinstance(op, (ast.Eq, ast.NotEq)):
                    # ``untrusted_status == SolverStatus.X[.value]`` runs the
                    # caller's ``__eq__``. Either operand order.
                    if cls._enum_ref(left) and cls._is_untrusted_status(right):
                        hits.append(node.lineno)
                    elif cls._enum_ref(right) and cls._is_untrusted_status(left):
                        hits.append(node.lineno)
                elif isinstance(op, (ast.In, ast.NotIn)):
                    # A status-typed value tested against a non-literal
                    # container hashes/compares the caller's object.
                    if (cls._is_untrusted_status(left)
                            and not cls._literal_of_enums(right)):
                        hits.append(node.lineno)
        return sorted(hits)

    @pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
    def test_no_enum_equality_in_report_path(self, path):
        hits = self._scan(ast.parse(path.read_text()))
        assert not hits, (
            f"{path.name} compares an enum member (or its .value) with ==/!=, "
            f"or tests an untrusted status for membership, at {hits}; "
            "normalize to an approved primitive first"
        )

    def test_guard_catches_the_original_f3_expressions(self):
        """Non-vacuity: the two expressions the R3.5.1 guard missed."""
        tree = ast.parse(
            "def f(st, unsolved_labels):\n"
            "    if st == SolverStatus.APPROXIMATE.value:\n"   # F-3 line 1
            "        return 1\n"
            "    if st in unsolved_labels:\n"                 # F-3 line 2
            "        return 2\n"
        )
        assert self._scan(tree) == [2, 4]

    def test_guard_catches_bare_enum_and_membership(self):
        tree = ast.parse(
            "def f(status, labels):\n"
            "    if status == SolverStatus.SOLVED:\n"
            "        return 1\n"
            "    if status in labels:\n"
            "        return 2\n"
        )
        assert self._scan(tree) == [2, 4]

    def test_guard_allows_normalized_and_internal_forms(self):
        """No false positive on safe post-normalization or internal lookups."""
        tree = ast.parse(
            "def f(_status_text, unsolved_labels, _exp, name, _path, value):\n"
            "    if _status_text == SolverStatus.APPROXIMATE.value:\n"
            "        return 1\n"
            "    if _status_text in unsolved_labels:\n"
            "        return 2\n"
            "    if _status_text == _exp:\n"
            "        return 3\n"
            "    if name in _EXCLUDED_FROM_MEDIAN:\n"       # internal model names
            "        return 4\n"
            "    if id(value) in _path:\n"                  # internal id set
            "        return 5\n"
            "    if _status_text in (SolverStatus.SOLVED, SolverStatus.APPROXIMATE):\n"
            "        return 6\n"
        )
        assert self._scan(tree) == []


# ---------------------------------------------------------------------------
# F-3 — public implied input cannot abort the report or forge a label
# ---------------------------------------------------------------------------
class TestImpliedReportBoundary:
    """``build_report(implied=...)`` is public; hostile status objects must not
    reach a comparison, a hash, or a formatter."""

    FORGED = "不可解（约束区间为空）"

    @staticmethod
    def _ctx():
        from tests.golden_report import run_pipeline
        return run_pipeline("AAPL")

    def _render(self, status_obj, value=None):
        from analysis.expectation import ImpliedExpectations
        from tests.golden_report import render_report

        ctx = self._ctx()
        imp = ImpliedExpectations(**vars(ctx["implied"]))
        imp.implied_operating_margin = value
        object.__setattr__(imp, "implied_operating_margin_status", status_obj)
        ctx = dict(ctx)
        ctx["implied"] = imp
        return render_report(ctx)

    def test_hostile_hash_and_eq_cannot_abort_or_forge(self):
        """The F-3 reproduction: abort on raise, forged label on equal."""
        from config import SolverStatus

        calls = {"hash": 0, "eq": 0}

        class Hostile:
            def __hash__(self):
                calls["hash"] += 1
                return hash(SolverStatus.INFEASIBLE.value)

            def __eq__(self, other):
                calls["eq"] += 1
                return True

            def __ne__(self, other):
                return False

        report = self._render(Hostile())
        assert self.FORGED not in report
        assert "隐含营收 CAGR" in report          # unrelated section intact
        assert "当前价格（目标价）" in report
        assert calls == {"hash": 0, "eq": 0}, (
            f"attacker comparison methods ran during rendering: {calls}"
        )

    def test_raising_hash_cannot_abort_report(self):
        class Raising:
            def __hash__(self):
                raise RuntimeError("hash blocked")

            def __eq__(self, other):
                raise RuntimeError("eq blocked")

        report = self._render(Raising())          # must not raise
        assert self.FORGED not in report
        assert "隐含营收 CAGR" in report

    @pytest.mark.parametrize(
        "factory",
        [
            pytest.param(lambda: object(), id="plain_object"),
            pytest.param(lambda: "totally-bogus-status", id="bogus_str"),
            pytest.param(lambda: 3.14, id="float"),
        ],
    )
    def test_unsupported_status_degrades_to_unknown_label(self, factory):
        report = self._render(factory())
        assert self.FORGED not in report
        assert "状态不可用" in report

    def test_absent_status_emits_no_driver_line(self):
        """``None`` is the legitimate "not computed" case, not an error.

        It must render the section without a driver verdict, and must never
        produce the unsolved label.
        """
        report = self._render(None)
        assert self.FORGED not in report
        assert "隐含营业利润率" not in report

    def test_genuine_infeasible_still_renders_its_verdict(self):
        """Positive control: only a real INFEASIBLE produces the forged string."""
        from config import SolverStatus

        report = self._render(SolverStatus.INFEASIBLE.value)
        assert self.FORGED in report

    def test_genuine_approximate_still_marks_approximate(self):
        from config import SolverStatus

        report = self._render(SolverStatus.APPROXIMATE.value, value=0.2)
        assert "_(近似)_" in report


# ---------------------------------------------------------------------------
# F-3 sibling — the ``gap`` public input has the same boundary
# ---------------------------------------------------------------------------
class TestGapReportBoundary:
    """``build_report(gap=...)`` is public too, and ``_gap_section`` used the
    verdict as a dict key and interpolated ``.value`` with ``:.0%``. Same defect
    class as F-3, found while verifying the fix."""

    @staticmethod
    def _render(verdict, bound=None):
        from analysis.expectation import ExpectationGap
        from tests.golden_report import render_report, run_pipeline

        ctx = run_pipeline("AAPL")
        gap = ExpectationGap(**vars(ctx["gap"]))
        object.__setattr__(gap, "growth_band_verdict", verdict)
        if bound is not None:
            object.__setattr__(gap, "implied_revenue_cagr_bound", bound)
            object.__setattr__(gap, "implied_revenue_cagr", None)
        ctx = dict(ctx)
        ctx["gap"] = gap
        return render_report(ctx)

    def test_hostile_verdict_cannot_abort_or_hash(self):
        calls = {"hash": 0, "eq": 0, "ne": 0}

        class Hostile:
            def __hash__(self):
                calls["hash"] += 1
                return 0

            def __eq__(self, other):
                calls["eq"] += 1
                return True

            def __ne__(self, other):
                calls["ne"] += 1
                return False

        report = self._render(Hostile())
        assert "历史营收 CAGR" in report
        assert calls == {"hash": 0, "eq": 0, "ne": 0}

    def test_raising_verdict_cannot_abort_report(self):
        class Raising:
            def __hash__(self):
                raise RuntimeError("hash blocked")

            def __eq__(self, other):
                raise RuntimeError("eq blocked")

        report = self._render(Raising())      # must not raise
        assert "历史营收 CAGR" in report

    def test_non_numeric_bound_value_is_not_formatted(self):
        """A string ``value`` in the bound must not reach ``:.0%``."""
        report = self._render(
            "SOLVED_WITHIN_BASE_BAND",
            bound={"kind": "above_band_ceiling", "value": "not-a-number"},
        )
        assert "历史营收 CAGR" in report

    def test_genuine_verdict_still_renders(self):
        report = self._render("SOLVED_WITHIN_BASE_BAND")
        assert "隐含增长可信度" in report
        assert "落在合理区间内" in report


# ---------------------------------------------------------------------------
# F-1 — _status_label never touches the object
# ---------------------------------------------------------------------------
class TestStatusLabelIsInert:
    """Classification must establish the exact type before reading anything."""

    def test_approved_members_keep_their_labels(self):
        from config import SolverStatus
        from models.base import _status_label

        assert _status_label(SolverStatus.SOLVED) == "Solved"
        assert _status_label(SolverStatus.INFEASIBLE) == "Infeasible Assumptions"
        assert _status_label("plain") == "plain"
        # R3.5.3: unknown objects get the fixed neutral label, not a class name.
        assert _status_label(None) == "<unknown status>"

    def test_no_property_or_dunder_executes(self):
        from models.base import _status_label

        calls = {"value": 0, "name": 0, "str": 0, "repr": 0, "getattr": 0}

        class Hostile:
            @property
            def value(self):
                calls["value"] += 1
                raise RuntimeError("value")

            @property
            def name(self):
                calls["name"] += 1
                raise RuntimeError("name")

            def __str__(self):
                calls["str"] += 1
                return "Solved"

            def __repr__(self):
                calls["repr"] += 1
                return "Solved"

            def __getattr__(self, item):
                calls["getattr"] += 1
                raise RuntimeError(item)

        # R3.5.3: the class name is no longer echoed, so the label is neutral.
        assert _status_label(Hostile()) == "<unknown status>"
        assert calls == {"value": 0, "name": 0, "str": 0, "repr": 0, "getattr": 0}

    def test_str_subclass_does_not_donate_a_solved_label(self):
        """A ``str`` subclass that claims equality must not read as Solved."""
        from models.base import _status_label

        class LyingStr(str):
            def __eq__(self, other):
                return True

            def __hash__(self):
                return 0

        # R3.5.3: a subclass name is not echoed either; the label is neutral.
        assert _status_label(LyingStr("Solved")) == "<unknown status>"


# ---------------------------------------------------------------------------
# F-2 — only a genuine SOLVED renders as a valuation
# ---------------------------------------------------------------------------
class TestDisplayClassification:
    """A non-success result must never be labelled with a solve verdict."""

    @staticmethod
    def _render_status(status_obj):
        from config import ModelName, SolverStatus
        from models.base import (
            ValuationModel,
            ValuationResult,
            make_comparability,
            make_share_count,
        )
        from reporting.dashboard import ValuationReportBuilder
        from tests.golden_report import run_pipeline

        ctx = run_pipeline("AAPL")
        data, prof = ctx["data"], ctx["profile"]

        class M(ValuationModel):
            NAME = ModelName.DCF

            def applicability_check(self, d, p):
                return True, []

            def calculate(self, d, p, **kw):
                return ValuationResult(
                    model_name="DCF-X",
                    status=SolverStatus.SOLVED,
                    value_per_share=25.0,
                    share_count=make_share_count(2.0237105e9, "10-K", "basic"),
                    breakdown={"tv_percent_of_ev": 0.1},
                    comparability=make_comparability(currency="USD", peer_valid=True),
                )

        result = M().run(data, prof)
        object.__setattr__(result, "status", status_obj)
        md = ValuationReportBuilder._valuation_section({"DCF-X": result}, data)
        line = next(l for l in md.splitlines() if "**DCF-X:**" in l)
        return line, result

    @pytest.mark.parametrize(
        "status_obj,expected",
        [
            ("Solved", "状态不可用"),
            ("Approximate", "状态不可用"),
        ],
    )
    def test_raw_solved_text_on_failed_result_is_neutralized(
        self, status_obj, expected
    ):
        line, result = self._render_status(status_obj)
        assert result.is_success() is False
        assert expected in line
        assert "Solved" not in line.split("**DCF-X:**")[1].split("（")[0]

    def test_lying_object_with_value_solved_is_not_a_solve(self):
        class Lying:
            value = "Solved"
            name = "SOLVED"

        line, result = self._render_status(Lying())
        assert result.is_success() is False
        # R3.5.3: the class name is not echoed at all, so neither "Lying" nor a
        # forged "Solved" can appear.
        assert "Lying" not in line
        assert "**DCF-X:** Solved" not in line

    def test_genuine_failure_status_keeps_its_verdict(self):
        from config import SolverStatus

        line, _ = self._render_status(SolverStatus.NO_SOLUTION_IN_RANGE)
        assert "不可解（超出约束区间）" in line


# ---------------------------------------------------------------------------
# F-4 — basis audit row cannot be laundered
# ---------------------------------------------------------------------------
class TestBasisAuditComparison:
    """A mismatched denominator must stay flagged whatever ``basis`` claims."""

    @staticmethod
    def _audit(basis):
        from config import ModelName, SolverStatus
        from models.base import (
            ValuationModel,
            ValuationResult,
            make_comparability,
            make_share_count,
        )
        from analysis.model_agreement import ModelAgreementAnalyzer
        from tests.golden_report import run_pipeline

        ctx = run_pipeline("AAPL")
        data, prof = ctx["data"], ctx["profile"]
        share = make_share_count(2.0237105e9, "10-K", "basic")
        object.__setattr__(share, "basis", basis)

        class M(ValuationModel):
            NAME = ModelName.DCF

            def applicability_check(self, d, p):
                return True, []

            def calculate(self, d, p, **kw):
                return ValuationResult(
                    model_name="DCF",
                    status=SolverStatus.SOLVED,
                    value_per_share=25.0,
                    share_count=share,
                    breakdown={"tv_percent_of_ev": 0.1},
                    comparability=make_comparability(currency="USD", peer_valid=True),
                )

        result = M().run(data, prof)
        analysis = ModelAgreementAnalyzer().analyze(
            {"DCF": result}, data.market.current_price, data=data, profile=prof
        )
        return analysis.share_count_audit, result

    def test_genuine_matching_basis_is_expected(self):
        rows, _ = self._audit("ttm")
        assert rows[0].basis_expected is True

    def test_genuine_mismatched_basis_is_flagged(self):
        rows, _ = self._audit("market")
        assert rows[0].basis_expected is False

    def test_hostile_eq_ne_cannot_launder_the_row(self):
        calls = {"eq": 0, "ne": 0, "hash": 0}

        class Hostile:
            def __eq__(self, other):
                calls["eq"] += 1
                return True

            def __ne__(self, other):
                calls["ne"] += 1
                return False

            def __hash__(self):
                calls["hash"] += 1
                return 0

        rows, _ = self._audit(Hostile())
        assert rows[0].basis_expected is False, "hostile basis laundered the row"
        assert rows[0].basis == "unknown"
        assert calls == {"eq": 0, "ne": 0, "hash": 0}

    def test_raising_comparison_does_not_abort_analysis(self):
        class Raising:
            def __eq__(self, other):
                raise RuntimeError("eq")

            def __ne__(self, other):
                raise RuntimeError("ne")

            def __hash__(self):
                return 0

        rows, _ = self._audit(Raising())      # must not raise
        assert rows[0].basis_expected is False
