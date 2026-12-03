"""T12.1.4R3.5.3 — report-rendering trust-boundary hardening.

Closes the residuals the R3.5.2 independent audit demonstrated:

* **F-4-R1** a second, raw copy of ``share_bases`` reached an f-string, so a
  hostile ``__format__`` aborted the whole report and a lying ``__str__`` made
  the note say ``DCF=market`` while the audit row said ``unknown``.
* **F-2-R1** ``_status_label`` fell back to ``type(x).__name__``, so a class
  named ``"Solved\\n"`` rendered as a solve and injected report lines.
* **F-1-R1** that same fallback executed a metaclass ``__name__`` property.
* **Phase 4** the exact-type basis check was load-bearing but *untested*: the
  audit's ``type(...) is str`` → ``isinstance(...)`` mutation re-opened basis
  laundering while all 29 R3.5.2 tests still passed.

Every hostile case records method-invocation counters so a future refactor
cannot silently start calling caller code again.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, Dict, List

import pytest

REPO = Path(__file__).resolve().parent.parent


class Calls:
    """Counts every dunder a renderer might invoke on a hostile object."""

    def __init__(self) -> None:
        self.seen: Dict[str, int] = {}

    def bump(self, name: str) -> None:
        self.seen[name] = self.seen.get(name, 0) + 1

    def snapshot(self) -> Dict[str, int]:
        return dict(self.seen)


def hostile(name: str = "Hostile", str_ret: str = "market",
            raise_on: frozenset = frozenset(), calls: Calls | None = None):
    """An object whose every formatting/comparison dunder is instrumented."""
    calls = calls if calls is not None else Calls()

    def _tick(tag: str) -> None:
        calls.bump(tag)
        if tag in raise_on:
            raise RuntimeError(f"{tag} blocked")

    ns: Dict[str, Any] = {
        "__str__": lambda self: (_tick("str"), str_ret)[1],
        "__repr__": lambda self: (_tick("repr"), f"<{name}>")[1],
        "__format__": lambda self, spec: (_tick("format"), str_ret)[1],
        "__eq__": lambda self, other: (_tick("eq"), True)[1],
        "__ne__": lambda self, other: (_tick("ne"), False)[1],
        "__hash__": lambda self: (_tick("hash"), 0)[1],
    }
    return type(name, (), ns)()


def _analyze_with_basis(basis: Any):
    """Run the production analyzer with one model carrying ``basis``."""
    import copy

    from analysis.model_agreement import ModelAgreementAnalyzer
    from tests.golden_report import run_pipeline

    ctx = run_pipeline("AAPL")
    mr = dict(ctx["model_results"])
    r = copy.copy(mr["DCF"])
    sc = copy.copy(r.share_count)
    object.__setattr__(sc, "basis", basis)
    object.__setattr__(r, "share_count", sc)
    mr["DCF"] = r
    res = ModelAgreementAnalyzer().analyze(
        mr, ctx["data"].market.current_price, data=ctx["data"],
        profile=ctx["profile"],
    )
    return res, ctx


# ---------------------------------------------------------------------------
# F-4-R1 — one trusted basis snapshot feeds row, field and note alike
# ---------------------------------------------------------------------------
class TestBasisRenderingBoundary:
    """No raw caller object may reach a basis f-string or the public field."""

    @pytest.mark.parametrize("tag", ["str", "repr", "format", "eq", "ne", "hash"])
    def test_hostile_basis_method_is_never_invoked(self, tag):
        calls = Calls()
        res, _ = _analyze_with_basis(
            hostile("HostileBasis", str_ret="market", raise_on=frozenset({tag}),
                    calls=calls))
        row = next(x for x in res.share_count_audit if x.model == "DCF")
        assert row.basis == "unknown"
        assert row.basis_expected is False
        assert calls.snapshot() == {}, (
            f"analyze() invoked caller code: {calls.snapshot()}")

    def test_lying_basis_cannot_contradict_the_audit_row(self):
        """The exact F-4-R1 symptom: note said ``market`` while row said unknown."""
        res, _ = _analyze_with_basis(
            hostile("LyingBasis", str_ret="market"))
        row = next(x for x in res.share_count_audit if x.model == "DCF")
        note = next(n for n in res.notes if "各模型 basis" in n)
        assert row.basis == "unknown"
        assert res.share_count_bases["DCF"] == "unknown"
        assert "DCF=unknown" in note
        assert "DCF=market" not in note

    def test_public_field_never_retains_the_caller_object(self):
        obj = hostile("RetainedBasis")
        res, _ = _analyze_with_basis(obj)
        for value in res.share_count_bases.values():
            assert type(value) is str, "share_count_bases retained a raw object"

    def test_str_subclass_basis_is_not_trusted(self):
        class LyingStr(str):
            def __eq__(self, other):
                return True

            def __ne__(self, other):
                return False

            def __hash__(self):
                return 0

        res, _ = _analyze_with_basis(LyingStr("market"))
        row = next(x for x in res.share_count_audit if x.model == "DCF")
        assert row.basis == "unknown"
        assert row.basis_expected is False

    @pytest.mark.parametrize("basis,expected,label", [
        ("ttm", True, "ttm"),        # DCF's expected denominator
        ("market", False, "market"),  # genuinely different
        (None, True, "unknown"),      # absent -> nothing to contradict
        ("unknown", True, "unknown"),  # explicit unknown is not a mismatch
    ])
    def test_positive_controls_unchanged(self, basis, expected, label):
        res, _ = _analyze_with_basis(basis)
        row = next(x for x in res.share_count_audit if x.model == "DCF")
        assert row.basis == label
        assert row.basis_expected is expected
        assert res.share_count_bases["DCF"] == label

    def test_hostile_basis_cannot_abort_the_report(self):
        """End-to-end: the F-4-R1 denial of service must be gone."""
        from tests.golden_report import render_report

        res, ctx = _analyze_with_basis(
            hostile("FmtRaises", raise_on=frozenset({"format", "str"})))
        ctx["agreement"] = res
        md = render_report(ctx)          # must not raise
        assert "• **DCF:**" in md or "**DCF:**" in md


# ---------------------------------------------------------------------------
# F-2-R1 / F-1-R1 — a status label never derives from the caller's class
# ---------------------------------------------------------------------------
class TestStatusLabelHasNoCallerIdentity:
    """Unknown status objects get one fixed label, whatever they are named."""

    @pytest.mark.parametrize("class_name", [
        "Solved",                       # the R3.5.2 control
        "Solved\n",                     # newline injection
        "Solved ",                      # trailing whitespace
        "Solved\n• **DCF:** $999.00 极度低估\n# 伪造章节",   # line injection
        "<script>alert(1)</script>",    # HTML
        "\u202eSolved",                 # RTL override
        "Solved" + "x" * 500,           # long
    ])
    def test_class_name_cannot_forge_a_label_or_inject_lines(self, class_name):
        from models.base import _status_label

        obj = type(class_name, (), {})()
        assert _status_label(obj) == "<unknown status>"

    def test_class_name_cannot_forge_a_rendered_solve(self):
        """Full report path: no ``Solved`` label, no injected section."""
        import copy

        from tests.golden_report import render_report, run_pipeline

        ctx = run_pipeline("AAPL")
        mr = dict(ctx["model_results"])
        r = copy.copy(mr["DCF"])
        payload = "Solved\n• **DCF:** $999.00 （较当前价格 +1200.0%）极度低估\n# 伪造章节"
        object.__setattr__(r, "status", type(payload, (), {})())
        object.__setattr__(r, "value_per_share", None)
        mr["DCF"] = r
        ctx["model_results"] = mr
        md = render_report(ctx)

        assert "伪造章节" not in md, "class name injected a report section"
        assert "$999.00" not in md, "class name injected a valuation line"
        dcf = [l for l in md.splitlines() if l.startswith("• **DCF:**")]
        assert dcf and all("Solved" not in l for l in dcf), dcf

    def test_metaclass_name_property_is_never_executed(self):
        """F-1-R1: ``__name__`` as a metaclass property must not run."""
        from models.base import _status_label

        calls = Calls()

        class Meta(type):
            @property
            def __name__(cls):
                calls.bump("meta_name")
                return "Solved"

        class Probed(metaclass=Meta):
            pass

        assert _status_label(Probed()) == "<unknown status>"
        assert calls.snapshot() == {}, "status classification ran caller code"

    def test_metaclass_name_property_that_raises_is_survivable(self):
        from models.base import _status_label

        class Meta(type):
            @property
            def __name__(cls):
                raise RuntimeError("meta blocked")

        class Probed(metaclass=Meta):
            pass

        assert _status_label(Probed()) == "<unknown status>"

    def test_approved_members_and_exact_str_still_map(self):
        from config import SolverStatus
        from models.base import _status_label

        for member in SolverStatus:
            assert _status_label(member) == member.value
        assert _status_label("Solved") == "Solved"

    def test_same_name_enum_clone_is_not_approved(self):
        from enum import Enum

        from models.base import _status_label

        class Clone(Enum):
            SOLVED = "Solved"

        assert _status_label(Clone.SOLVED) == "<unknown status>"


# ---------------------------------------------------------------------------
# Phase 4 — the exact-type basis policy must be load-bearing
# ---------------------------------------------------------------------------
class TestBasisTypePolicyIsLoadBearing:
    """These fail if ``type(x) is str`` is weakened to ``isinstance(x, str)``.

    The R3.5.2 suite used only a plain object for F-4, so replacing the exact
    check with ``isinstance`` re-opened laundering (``market`` ->
    ``basis_expected=True``) while all 29 tests stayed green.
    """

    def test_trusted_share_basis_accepts_only_exact_str(self):
        from analysis.model_agreement import trusted_share_basis

        assert trusted_share_basis("ttm") == "ttm"
        assert trusted_share_basis("") == ""

        class LyingStr(str):
            def __eq__(self, other):
                return True

            def __ne__(self, other):
                return False

            def __hash__(self):
                return 0

        assert trusted_share_basis(LyingStr("ttm")) is None
        assert trusted_share_basis(None) is None
        assert trusted_share_basis(123) is None

    def test_str_subclass_cannot_establish_basis_equality(self):
        """The decisive mutation test: a subclass must not satisfy DCF's 'ttm'."""
        class LyingStr(str):
            """Really ``market``, but compares equal to everything."""

            def __eq__(self, other):
                return True

            def __ne__(self, other):
                return False

            def __hash__(self):
                return 0

        res, _ = _analyze_with_basis(LyingStr("market"))
        row = next(x for x in res.share_count_audit if x.model == "DCF")
        assert row.basis == "unknown", (
            "a str subclass was trusted as a basis; the exact-type check is "
            "not load-bearing")
        assert row.basis_expected is False, (
            "basis_expected was forged from a str subclass")

    def test_normalize_share_basis_never_calls_caller_code(self):
        from analysis.model_agreement import normalize_share_basis

        calls = Calls()
        assert normalize_share_basis(hostile(calls=calls)) == "unknown"
        assert calls.snapshot() == {}


# ---------------------------------------------------------------------------
# Phase 4 — static guard, strengthened and mutation-tested
# ---------------------------------------------------------------------------
class TestStaticGuardTrustBoundary:
    """Constrained AST rules for the trust-boundary invariants.

    The R3.5.2 guard only inspected ``ast.Compare`` nodes, so it was blind to
    f-string sinks and to the basis check itself. These rules track *provenance*
    — which local names hold a caller-supplied basis — instead of matching a
    name anywhere in the file, and each rule is mutation-tested below against
    the exact weakened form.
    """

    MODULES = [
        REPO / "reporting" / "dashboard.py",
        REPO / "analysis" / "model_agreement.py",
        REPO / "models" / "base.py",
    ]

    #: The single sanctioned producers of a trusted basis primitive.
    TRUSTED_BASIS_CALLS = frozenset(
        {"trusted_share_basis", "normalize_share_basis"})

    #: Containers that carry a caller-supplied basis to a renderer.
    RAW_BASIS_CONTAINERS = frozenset({"share_bases"})

    #: Attributes on a caller object that yield an untrusted basis value.
    RAW_BASIS_ATTRS = frozenset({"basis"})

    # -- helpers -------------------------------------------------------------
    @classmethod
    def _names_in(cls, node: ast.AST) -> set:
        return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}

    @classmethod
    def _is_trusted_expr(cls, node: ast.AST) -> bool:
        """A value that is already a trusted basis primitive."""
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return node.func.id in cls.TRUSTED_BASIS_CALLS
        if isinstance(node, ast.Constant):
            return isinstance(node.value, str)
        return False

    @classmethod
    def _is_raw_basis_source(cls, node: ast.AST) -> bool:
        """``getattr(x, "basis", ...)`` or ``x.basis`` — the caller's value."""
        if isinstance(node, ast.Attribute):
            return node.attr in cls.RAW_BASIS_ATTRS
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "getattr" and len(node.args) >= 2):
            key = node.args[1]
            return (isinstance(key, ast.Constant)
                    and key.value in cls.RAW_BASIS_ATTRS)
        return False

    @classmethod
    def _tainted_in_scope(cls, func: ast.AST) -> set:
        """Local names bound directly from a caller-supplied basis.

        ``share_bases`` is deliberately *not* tainted here: rule 3 forbids
        storing anything but a trusted primitive in it, so a renderer may read
        the container once that rule holds. Keeping the two rules disjoint is
        what lets each one be mutation-tested on its own.
        """
        tainted = set()
        for node in ast.walk(func):
            if isinstance(node, ast.Assign) and cls._is_raw_basis_source(node.value):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        tainted.add(target.id)
        return tainted

    @classmethod
    def _scopes(cls, tree: ast.AST):
        """Yield ``(node, tainted_names)`` for every function in the tree."""
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield node, cls._tainted_in_scope(node)

    # -- rule 1: isinstance(x, str) must not guard a raw basis ---------------
    @classmethod
    def _scan_isinstance_str_on_basis(cls, tree: ast.AST) -> List[int]:
        """``isinstance(<raw basis>, str)`` — the audited weakening."""
        hits = []
        for func, tainted in cls._scopes(tree):
            for node in ast.walk(func):
                if not (isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "isinstance"
                        and len(node.args) == 2):
                    continue
                target, kind = node.args
                if not (isinstance(kind, ast.Name) and kind.id == "str"):
                    continue
                if cls._names_in(target) & tainted:
                    hits.append(node.lineno)
        return sorted(hits)

    # -- rule 2: no raw basis may be interpolated into an f-string -----------
    @classmethod
    def _scan_raw_basis_in_fstring(cls, tree: ast.AST) -> List[int]:
        """An f-string interpolating a local bound from a raw basis.

        Catches the ``f"股数 … （{_basis}）"`` sink, which a hostile
        ``__format__`` used to abort the report. F-strings over
        ``share_bases`` are covered transitively by rule 3: the container
        cannot hold anything but a trusted primitive.
        """
        hits = []
        for func, tainted in cls._scopes(tree):
            for node in ast.walk(func):
                if not isinstance(node, ast.JoinedStr):
                    continue
                for part in node.values:
                    if not isinstance(part, ast.FormattedValue):
                        continue
                    if cls._is_trusted_expr(part.value):
                        continue
                    if cls._names_in(part.value) & tainted:
                        hits.append(node.lineno)
                        break
        return sorted(hits)

    # -- rule 3: share_bases may only be filled from a trusted primitive -----
    @classmethod
    def _scan_raw_basis_store(cls, tree: ast.AST) -> List[int]:
        """``share_bases[...] = <expr>`` where ``<expr>`` is not trusted."""
        hits = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if not (isinstance(target, ast.Subscript)
                        and isinstance(target.value, ast.Name)
                        and target.value.id in cls.RAW_BASIS_CONTAINERS):
                    continue
                if not cls._is_trusted_expr(node.value):
                    hits.append(node.lineno)
        return sorted(hits)

    # -- rule 5: audit-row provenance must pass an exact-str filter ----------
    @classmethod
    def _scan_raw_provenance_in_audit_row(cls, tree: ast.AST) -> List[int]:
        """``ShareCountAuditRow(..., source=<raw>, as_of=<raw>)``.

        Both fields are interpolated into the report's provenance block, so they
        must be filtered (``_exact_str``) rather than copied from the caller.
        """
        hits = []
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "ShareCountAuditRow"):
                continue
            for kw in node.keywords:
                if kw.arg not in ("source", "as_of"):
                    continue
                if not cls._is_exact_str_expr(kw.value):
                    hits.append(node.lineno)
        return sorted(hits)

    @classmethod
    def _is_exact_str_expr(cls, node: ast.AST) -> bool:
        """A value already filtered to an exact ``str``."""
        if isinstance(node, ast.Constant):
            return isinstance(node.value, str)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return node.func.id == "_exact_str"
        if isinstance(node, ast.BoolOp):        # ``_exact_str(x) or None``
            return all(
                cls._is_exact_str_expr(v)
                or (isinstance(v, ast.Constant) and v.value is None)
                for v in node.values)
        return False

    # -- rule 4: _status_label must not read caller class metadata -----------
    @classmethod
    def _scan_status_label_class_metadata(cls, tree: ast.AST) -> List[int]:
        """Class-metadata reads inside ``_status_label``.

        A class name is attacker-chosen for a dynamic class and reading
        ``__name__`` can execute a metaclass property, so the label function
        must not touch class metadata at all.
        """
        hits = []
        for node in ast.walk(tree):
            if not (isinstance(node, ast.FunctionDef)
                    and node.name == "_status_label"):
                continue
            for sub in ast.walk(node):
                if isinstance(sub, ast.Attribute) and sub.attr in (
                        "__name__", "__qualname__", "__module__"):
                    hits.append(sub.lineno)
        return sorted(hits)

    def _scan_all(self, tree: ast.AST) -> List[int]:
        return sorted(set(
            self._scan_isinstance_str_on_basis(tree)
            + self._scan_raw_basis_in_fstring(tree)
            + self._scan_raw_basis_store(tree)
            + self._scan_status_label_class_metadata(tree)
            + self._scan_raw_provenance_in_audit_row(tree)
        ))

    @pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
    def test_report_path_holds_the_boundary(self, path):
        hits = self._scan_all(ast.parse(path.read_text()))
        assert not hits, (
            f"{path.name} breaks a report trust-boundary rule at lines {hits}: "
            "no isinstance(str) on a raw basis, no raw basis in an f-string, "
            "no raw basis stored in share_bases, and no class-metadata "
            "fallback in _status_label"
        )

    # -- mutation evidence: each rule must catch its own regression ----------
    def test_guard_catches_isinstance_weakening(self):
        tree = ast.parse(
            "def f(_sc):\n"
            "    _basis = getattr(_sc, 'basis', 'unknown')\n"
            "    return _basis if isinstance(_basis, str) else None\n"
        )
        assert self._scan_isinstance_str_on_basis(tree) == [3]

    def test_guard_catches_direct_raw_basis_fstring(self):
        tree = ast.parse(
            "def f(_sc):\n"
            "    _basis = getattr(_sc, 'basis', 'unknown')\n"
            "    _basis_label = normalize_share_basis(_basis)\n"
            "    a = f'{_basis}'\n"                # raw: flagged
            "    b = f'{_basis_label}'\n"          # normalized: allowed
            "    return a, b\n"
        )
        assert self._scan_raw_basis_in_fstring(tree) == [4]

    def test_guard_catches_comprehension_sink_via_the_store_rule(self):
        """The F-4-R1 renderer is safe only because its input is normalized.

        ``'、'.join(f'{k}={v}' for k, v in share_bases.items())`` is legitimate
        *given* rule 3. This test pins that dependency: the raw store that fed
        it is what must be flagged.
        """
        tree = ast.parse(
            "def f(results, share_bases, _sc):\n"
            "    share_bases['DCF'] = getattr(_sc, 'basis', 'unknown')\n"
            "    return '、'.join(f'{k}={v}' for k, v in share_bases.items())\n"
        )
        assert self._scan_raw_basis_store(tree) == [2]
        assert self._scan_raw_basis_in_fstring(tree) == []

    def test_guard_catches_raw_basis_store(self):
        tree = ast.parse(
            "def f(share_bases, _sc, normalize_share_basis):\n"
            "    share_bases['DCF'] = _sc.basis\n"                        # raw
            "    share_bases['P/E'] = normalize_share_basis(_sc.basis)\n"  # ok
            "    return share_bases\n"
        )
        assert self._scan_raw_basis_store(tree) == [2]

    def test_guard_catches_class_metadata_fallback(self):
        tree = ast.parse(
            "def _status_label(status):\n"
            "    return type(status).__name__\n"
        )
        assert self._scan_status_label_class_metadata(tree) == [2]

    def test_guard_catches_raw_provenance_in_audit_row(self):
        tree = ast.parse(
            "def f(ShareCountAuditRow, _name, _used, _basis_label, _dev,"
            " _comparable, _basis_ok, _sc, _exact_str):\n"
            "    ShareCountAuditRow(\n"
            "        _name, _used, _basis_label, _dev, _comparable,\n"
            "        source=_exact_str(getattr(_sc, 'source', None)),\n"
            "        as_of=getattr(_sc, 'as_of', None),\n"   # raw: flagged
            "        basis_expected=_basis_ok)\n"
        )
        assert self._scan_raw_provenance_in_audit_row(tree) == [2]

    def test_guard_allows_normalized_forms(self):
        tree = ast.parse(
            "def _status_label(status):\n"
            "    if type(status) is str:\n"
            "        return status\n"
            "    return '<unknown status>'\n"
            "\n"
            "def other(cls):\n"
            "    return cls.__qualname__\n"   # identity keys are internal
            "\n"
            "def render(data):\n"
            "    _basis = blocking_reason(data)\n"   # internal str, not caller
            "    return f'_依据：{_basis}_'\n"
            "\n"
            "def note(share_bases):\n"
            "    return '、'.join(f'{k}={v}' for k, v in share_bases.items())\n"
        )
        assert self._scan_all(tree) == []


# ---------------------------------------------------------------------------
# Phase 6 — the same defect class on adjacent sinks
# ---------------------------------------------------------------------------
class TestCallerNotesCannotAbortTheReport:
    """``notes`` is caller-supplied result state on the live report path.

    Found while auditing adjacent sinks: a note whose ``__str__`` raises aborted
    ``render_report`` (and ``analyze``), identically on the baseline. Same class
    as F-4-R1, so closed here rather than left as a known DoS.
    """

    @staticmethod
    def _ctx_with_hostile_notes():
        import copy

        from tests.golden_report import run_pipeline

        ctx = run_pipeline("AAPL")
        mr = dict(ctx["model_results"])

        class _Raising:
            def __str__(self):
                raise RuntimeError("note __str__ blocked")

            def __repr__(self):
                raise RuntimeError("note __repr__ blocked")

        # A hostile note only reaches the failure-reason join when the model is
        # NOT a success, so drive both together: an unapproved status forces the
        # ``else:`` branch, and the note object must not be formatted there.
        for name in list(mr)[:2]:
            r = copy.copy(mr[name])
            object.__setattr__(r, "notes", [_Raising()])
            object.__setattr__(r, "status", "not-an-approved-status")
            object.__setattr__(r, "value_per_share", None)
            mr[name] = r
        ctx["model_results"] = mr
        return ctx

    def test_analyze_survives_a_hostile_note(self):
        from analysis.model_agreement import ModelAgreementAnalyzer

        ctx = self._ctx_with_hostile_notes()
        res = ModelAgreementAnalyzer().analyze(
            ctx["model_results"], ctx["data"].market.current_price,
            data=ctx["data"], profile=ctx["profile"],
        )
        assert res is not None

    def test_render_survives_a_hostile_note(self):
        from analysis.model_agreement import ModelAgreementAnalyzer
        from tests.golden_report import render_report

        ctx = self._ctx_with_hostile_notes()
        ctx["agreement"] = ModelAgreementAnalyzer().analyze(
            ctx["model_results"], ctx["data"].market.current_price,
            data=ctx["data"], profile=ctx["profile"],
        )
        md = render_report(ctx)          # must not raise
        assert "note __str__ blocked" not in md
        assert md.strip()

    def test_exact_str_notes_still_render(self):
        """No legitimate note may be dropped by the filter."""
        import copy

        from tests.golden_report import run_pipeline, render_report

        ctx = run_pipeline("AAPL")
        mr = dict(ctx["model_results"])
        marker = "R3.5.3 保留的合法备注"
        for name in list(mr)[:2]:
            r = copy.copy(mr[name])
            object.__setattr__(r, "notes", [marker])
            mr[name] = r
        ctx["model_results"] = mr
        md = render_report(ctx)
        assert md.count(marker) >= 1


# ---------------------------------------------------------------------------
# F-4-R3 — numeric normalization stays fail-closed (deliberate disposition)
# ---------------------------------------------------------------------------
class TestNumericNormalizerDisposition:
    """The strict numeric filter rejects NumPy/Decimal scalars *on purpose*.

    F-4-R3 asked for a decision. Measured across the 18-ticker basket, the
    scalar types actually reaching ``gap``/``implied`` are 178 ``float``, 55
    ``None`` and 1 ``complex`` — zero NumPy or Decimal values. Relaxing the
    filter would let a caller-supplied numeric subclass run ``__float__`` during
    rendering, so it stays exact-type. This test pins that decision and the
    evidence behind it.
    """

    def test_only_exact_int_float_are_accepted(self):
        import decimal

        import numpy as np

        from reporting.dashboard import _exact_float_or_none

        assert _exact_float_or_none(1.5) == 1.5
        assert _exact_float_or_none(3) == 3.0
        assert _exact_float_or_none(True) is None        # bool excluded
        assert _exact_float_or_none(np.float64(1.5)) is None
        assert _exact_float_or_none(np.int64(3)) is None
        assert _exact_float_or_none(decimal.Decimal("1.5")) is None

        class MyFloat(float):
            pass

        assert _exact_float_or_none(MyFloat(1.5)) is None

    def test_no_numpy_or_decimal_scalars_reach_gap_or_implied(self):
        """The evidence for keeping the strict filter (F-4-R3 inventory)."""
        from tests.golden_report import BASKET, run_pipeline

        gap_fields = [
            "base_forecast_fcf_cagr", "historical_revenue_cagr",
            "historical_fcf_cagr", "base_forecast_revenue_cagr",
            "implied_revenue_cagr", "implied_fcf_cagr",
            "implied_fcf_cagr_ttm_to_yn", "revenue_gap_vs_history",
        ]
        implied_fields = [
            "implied_fcf_cagr", "implied_fcf_cagr_y1_to_yn",
            "implied_fcf_cagr_ttm_to_yn", "implied_revenue_cagr",
            "current_price",
        ]
        allowed = {float, int, type(None), complex, bool, str}
        offenders = []
        for ticker in BASKET:
            ctx = run_pipeline(ticker)
            for label, obj, fields in (
                ("gap", ctx["gap"], gap_fields),
                ("implied", ctx["implied"], implied_fields),
            ):
                for f in fields:
                    v = getattr(obj, f, None)
                    if v is not None and type(v) not in allowed:
                        offenders.append(
                            (ticker, label, f, type(v).__module__,
                             type(v).__name__))
        assert not offenders, (
            "a producer now emits a non-builtin scalar; revisit the strict "
            f"numeric filter: {offenders[:5]}")


# ---------------------------------------------------------------------------
# Phase 6b — share_count provenance fields are caller-supplied too
# ---------------------------------------------------------------------------
class TestShareCountProvenanceSinks:
    """``share_count.source`` / ``.as_of`` reach the report's provenance block.

    Found by auditing the audit-row construction after F-4-R1: both fields were
    copied straight from the caller's object and interpolated, so a hostile
    ``__format__`` aborted the whole report. ``as_of`` additionally passes
    through ``_as_iso_date``, where ``v[:10]`` dispatches to a subclass
    ``__getitem__``.
    """

    @staticmethod
    def _render_with_hostile_field(field):
        import copy

        from analysis.model_agreement import ModelAgreementAnalyzer
        from tests.golden_report import render_report, run_pipeline

        class _Raising:
            def __format__(self, spec):
                raise RuntimeError("format blocked")

            def __str__(self):
                raise RuntimeError("str blocked")

            def __getitem__(self, key):
                raise RuntimeError("getitem blocked")

        ctx = run_pipeline("AAPL")
        mr = dict(ctx["model_results"])
        r = copy.copy(mr["DCF"])
        sc = copy.copy(r.share_count)
        object.__setattr__(sc, field, _Raising())
        object.__setattr__(r, "share_count", sc)
        mr["DCF"] = r
        ctx["model_results"] = mr
        ctx["agreement"] = ModelAgreementAnalyzer().analyze(
            mr, ctx["data"].market.current_price,
            data=ctx["data"], profile=ctx["profile"],
        )
        return render_report(ctx)

    def test_hostile_source_does_not_abort(self):
        assert self._render_with_hostile_field("source").strip()

    def test_hostile_as_of_does_not_abort(self):
        assert self._render_with_hostile_field("as_of").strip()

    def test_iso_date_rejects_str_subclass(self):
        from analysis.model_agreement import _as_iso_date

        class _S(str):
            def __getitem__(self, key):
                raise RuntimeError("getitem blocked")

        assert _as_iso_date(_S("2024-01-01")) is None
        assert _as_iso_date("2024-01-01") == "2024-01-01"

    def test_legitimate_provenance_still_renders(self):
        """The filter must not drop a real source / period."""
        import copy

        from analysis.model_agreement import ModelAgreementAnalyzer
        from tests.golden_report import render_report, run_pipeline

        ctx = run_pipeline("AAPL")
        mr = dict(ctx["model_results"])
        r = copy.copy(mr["DCF"])
        sc = copy.copy(r.share_count)
        object.__setattr__(sc, "source", "R3.5.3 财报股数来源")
        object.__setattr__(sc, "as_of", "2024-09-30")
        object.__setattr__(r, "share_count", sc)
        mr["DCF"] = r
        ctx["model_results"] = mr
        ctx["agreement"] = ModelAgreementAnalyzer().analyze(
            mr, ctx["data"].market.current_price,
            data=ctx["data"], profile=ctx["profile"],
        )
        md = render_report(ctx)
        assert "R3.5.3 财报股数来源" in md
        assert "2024-09-30" in md
