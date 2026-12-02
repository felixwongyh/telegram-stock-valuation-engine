"""T12.1.4R3.5.1 — ``_IdentityTypes`` API hardening and security-path guards.

R3.5 subclassed ``tuple`` and overrode only ``__contains__``. ``in`` became
identity-only, but ``index``, ``count`` and collection ``==``/``!=`` still fell
back to tuple equality and therefore ran a candidate's metaclass
``__hash__``/``__eq__`` (R3.5 audit I-1). No security path called them, so I-1
was informational — but it was a trap for future maintenance.

R3.5.1 replaces the tuple subclass with a standalone immutable sequence whose
every lookup uses ``is``. This module proves:

* the hostile-operation matrix (D3) invokes no attacker-defined comparison;
* no security-path module converts an approved identity collection into a
  hash/equality container for type recognition (D4 static guard);
* the serializer registry remains immutable and identity-only (D5).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SECURITY_PATH = [
    REPO / "models" / "base.py",
    REPO / "analysis" / "model_agreement.py",
    REPO / "analysis" / "segment_provenance.py",
    REPO / "analysis" / "verified_fact.py",
]

#: Names that hold approved-type identity collections.
IDENTITY_COLLECTION_NAMES = {
    "_EXACT_SCALARS",
    "_EXACT_CONTAINERS",
    "_TRUSTED_TYPE_TOKENS",
    "_APPROVED_SERIALIZERS",
}
IDENTITY_COLLECTION_FUNCS = {
    "_approved_dataclass_types",
    "_approved_enum_types",
}


def _collection_expression(node):
    """Return the collection name a node refers to, or ``None``.

    Recognises both the module globals and the ``_approved_*_types()`` calls.
    """
    if isinstance(node, ast.Name) and node.id in IDENTITY_COLLECTION_NAMES:
        return node.id
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in IDENTITY_COLLECTION_FUNCS
    ):
        return f"{node.func.id}()"
    return None


def _hashing_wrappers(tree):
    """``(kind, name, lineno)`` for every set/frozenset built from a collection."""
    hits = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            continue
        if node.func.id not in {"set", "frozenset"}:
            continue
        for arg in node.args:
            name = _collection_expression(arg)
            if name:
                hits.append((node.func.id, name, node.lineno))
    return hits


class TestNoHashConversionOnSecurityPath:
    """D4: no security-path module may convert approved types to a hash set."""

    @pytest.mark.parametrize("path", SECURITY_PATH, ids=lambda p: p.name)
    def test_no_set_or_frozenset_conversion(self, path):
        tree = ast.parse(path.read_text())
        hits = _hashing_wrappers(tree)
        assert not hits, (
            f"{path.name} converts an approved identity collection into a "
            f"hash/equality container ({{hits}}); use identity membership instead"
        )

    @pytest.mark.parametrize("path", SECURITY_PATH, ids=lambda p: p.name)
    def test_no_equality_based_type_membership(self, path):
        """A ``candidate in <approved collection>`` must go through ``is``.

        The approved collections now define identity-only ``__contains__``, so a
        plain ``in`` is safe *through the object*. What is not safe is bypassing
        it — ``in frozenset(...)``, ``in tuple(...)``, ``in dict(...)``.
        """
        tree = ast.parse(path.read_text())
        offenders = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            for op, comparator in zip(node.ops, node.comparators):
                if not isinstance(op, ast.In):
                    continue
                if isinstance(comparator, ast.Call) and isinstance(
                    comparator.func, ast.Name
                ):
                    if comparator.func.id in {"tuple", "list", "set", "frozenset", "dict"}:
                        offenders.append((comparator.func.id, node.lineno))
        assert not offenders, (
            f"{path.name} wraps an identity collection in a hash/equality "
            f"container before ``in`` ({{offenders}})"
        )


class TestIdentityTypesHostileOperations:
    """D3: inherited/hostile operations must not run attacker comparison code."""

    @pytest.fixture
    def counting_type(self):
        """A float subclass whose metaclass counts every comparison it receives."""
        calls = {"hash": 0, "eq": 0, "ne": 0}

        class _Meta(type):
            def __hash__(cls):
                calls["hash"] += 1
                return hash(float)

            def __eq__(cls, other):
                calls["eq"] += 1
                return other is float or cls is other

            def __ne__(cls, other):
                calls["ne"] += 1
                return not cls.__eq__(other)

        class _ForgedFloat(float, metaclass=_Meta):
            def __float__(self):
                return 1000.0

        return _ForgedFloat, calls

    def test_membership_is_identity_only(self, counting_type):
        from models.base import _IdentityTypes

        evil, calls = counting_type
        collection = _IdentityTypes((float, int, str))
        assert evil not in collection
        assert calls == {"hash": 0, "eq": 0, "ne": 0}

    def test_index_is_identity_only(self, counting_type):
        from models.base import _IdentityTypes

        evil, calls = counting_type
        collection = _IdentityTypes((float, int, str))
        with pytest.raises(ValueError):
            collection.index(evil)
        assert calls == {"hash": 0, "eq": 0, "ne": 0}
        assert collection.index(float) == 0

    def test_count_is_identity_only(self, counting_type):
        from models.base import _IdentityTypes

        evil, calls = counting_type
        collection = _IdentityTypes((float, int, str))
        assert collection.count(evil) == 0
        assert collection.count(float) == 1
        assert calls == {"hash": 0, "eq": 0, "ne": 0}

    def test_collection_equality_is_identity_only(self, counting_type):
        from models.base import _IdentityTypes

        evil, calls = counting_type
        a = _IdentityTypes((float, int))
        b = _IdentityTypes((float, int))
        assert a == b
        assert not (a != b)
        # Comparing against a plain tuple must not fall through to element ==.
        assert (a == (float, int)) is False
        assert calls == {"hash": 0, "eq": 0, "ne": 0}

    def test_repeated_lookups_are_stable(self, counting_type):
        from models.base import _IdentityTypes

        evil, calls = counting_type
        collection = _IdentityTypes((float, int, str))
        for _ in range(10):
            assert evil not in collection
            assert collection.count(evil) == 0
        assert calls == {"hash": 0, "eq": 0, "ne": 0}

    def test_same_name_clone_is_not_membership(self):
        """A distinct class with the same name/module must stay unapproved."""
        from models.base import _IdentityTypes

        collection = _IdentityTypes((float, int))

        clone = type("float", (), {"__module__": float.__module__})

        assert clone.__name__ == "float"
        assert clone is not float
        assert clone not in collection
        assert collection.count(clone) == 0

    def test_claimed_equality_is_not_membership(self, counting_type):
        """A type claiming equality with an approved type remains absent."""
        from models.base import _IdentityTypes

        evil, calls = counting_type
        collection = _IdentityTypes((float, int))
        assert evil not in collection
        assert collection.count(evil) == 0
        assert calls == {"hash": 0, "eq": 0, "ne": 0}


class TestIdentityTypesSemantics:
    """The replacement sequence must behave like an ordered immutable collection."""

    def test_length_iteration_indexing(self):
        from models.base import _IdentityTypes

        collection = _IdentityTypes((float, int, str))
        assert len(collection) == 3
        assert [t.__name__ for t in collection] == ["float", "int", "str"]
        assert collection[0] is float
        assert collection[-1] is str

    def test_slice_returns_identity_types(self):
        from models.base import _IdentityTypes

        collection = _IdentityTypes((float, int, str))
        sliced = collection[:2]
        assert isinstance(sliced, _IdentityTypes)
        assert sliced == _IdentityTypes((float, int))

    def test_duplicate_types_are_deterministic(self):
        from models.base import _IdentityTypes

        collection = _IdentityTypes((float, float, int))
        assert len(collection) == 3
        assert collection.count(float) == 2
        assert collection.index(float) == 0

    def test_mutation_is_rejected(self):
        from models.base import _IdentityTypes

        collection = _IdentityTypes((float,))
        for name in ("append", "extend", "insert", "pop", "remove", "clear", "sort", "reverse"):
            with pytest.raises(TypeError):
                getattr(collection, name)(int)

    def test_item_assignment_is_rejected(self):
        from models.base import _IdentityTypes

        collection = _IdentityTypes((float,))
        with pytest.raises(TypeError):
            collection[0] = int

    def test_unhashable(self):
        """Unhashable so it cannot be dropped into a set/dict key by accident."""
        from models.base import _IdentityTypes

        with pytest.raises(TypeError):
            hash(_IdentityTypes((float,)))


class TestNoEqualityStatusDecision:
    """R-1/R-2 guard: status/basis decisions must compare by identity.

    ``status``, ``share_basis`` members and friend enums are supplied by the
    result under evaluation. Comparing them with ``==``/``!=`` runs the *other*
    operand's ``__eq__`` — attacker code on the security path — and can make a
    forged object read as a completion state. ``is`` is the only safe test.
    """

    MODULES = [
        REPO / "models" / "base.py",
        REPO / "models" / "reverse_dcf.py",
        REPO / "analysis" / "model_agreement.py",
        REPO / "analysis" / "scenario.py",
        REPO / "analysis" / "sensitivity.py",
        REPO / "reporting" / "dashboard.py",
    ]

    ENUMS = {"SolverStatus", "ShareCountBasis"}

    @staticmethod
    def _is_enum_member(node):
        return isinstance(node, ast.Attribute) and isinstance(
            node.value, ast.Name
        ) and node.value.id in TestNoEqualityStatusDecision.ENUMS

    @classmethod
    def _membership_of_enum(cls, node):
        """True when ``node`` is a literal container holding an enum member."""
        if not isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return False
        return any(cls._is_enum_member(element) for element in node.elts)

    @classmethod
    def _scan(cls, tree):
        """Line numbers where an enum member is compared by equality."""
        hits = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            operands = [node.left, *node.comparators]
            for op, left, right in zip(node.ops, operands, operands[1:]):
                if isinstance(op, (ast.Eq, ast.NotEq)):
                    if cls._is_enum_member(left) or cls._is_enum_member(right):
                        hits.append(node.lineno)
                elif isinstance(op, (ast.In, ast.NotIn)):
                    # ``status in (SolverStatus.SOLVED, ...)`` — tuple
                    # membership runs ``==`` against each element.
                    if cls._membership_of_enum(right):
                        hits.append(node.lineno)
                    elif cls._is_enum_member(right):
                        hits.append(node.lineno)
        return hits

    def _offenders(self, path):
        return self._scan(ast.parse(path.read_text()))

    @pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
    def test_no_equality_against_status_enum(self, path):
        hits = self._offenders(path)
        assert not hits, (
            f"{path.name} compares an enum member with ==/!=/in at {hits}; "
            "use 'is'/'is not' so no attacker __eq__ runs"
        )

    def test_guard_detects_violations(self):
        """Non-vacuity: the checker must flag every equality form."""
        tree = ast.parse(
            "def f(status):\n"
            "    if status == SolverStatus.SOLVED:\n"
            "        return 1\n"
            "    if SolverStatus.APPROXIMATE != status:\n"
            "        return 2\n"
            "    if status in (SolverStatus.SOLVED, SolverStatus.APPROXIMATE):\n"
            "        return 3\n"
            "    if status not in {SolverStatus.SOLVED}:\n"
            "        return 4\n"
            "    if status is SolverStatus.SOLVED:\n"
            "        return 5\n"
            "    if status is not SolverStatus.APPROXIMATE:\n"
            "        return 6\n"
        )
        assert self._scan(tree) == [2, 4, 6, 8]


class TestNoBlindStatusValueRead:
    """R-2 guard: consumer code must not read ``.status.value`` unguarded.

    ``status`` on a result that crossed the consumer boundary may be any object;
    a blind ``.value`` read raises ``AttributeError`` and, inside a per-model
    loop, takes down the whole report. Display paths must go through
    :func:`models.base._status_label`.
    """

    MODULES = [
        REPO / "analysis" / "model_agreement.py",
        REPO / "reporting" / "dashboard.py",
        REPO / "analysis" / "scenario.py",
        REPO / "analysis" / "sensitivity.py",
    ]

    @staticmethod
    def _scan(tree):
        hits = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and node.attr == "value"
                and isinstance(node.value, ast.Attribute)
                and node.value.attr == "status"
            ):
                hits.append(node.lineno)
        return hits

    @pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
    def test_no_blind_status_value_read(self, path):
        hits = self._scan(ast.parse(path.read_text()))
        assert not hits, (
            f"{path.name} reads .status.value at {hits}; use _status_label() so "
            "a malformed status cannot crash the report"
        )

    def test_guard_detects_violations(self):
        tree = ast.parse(
            "def f(r):\n"
            "    x = r.status.value\n"
            "    y = _status_label(r.status)\n"
        )
        assert self._scan(tree) == [2]


class TestSerializerRegistryStillSound:
    """D5: re-confirm the registry remains immutable and identity-only."""

    def test_lookup_is_identity_only(self):
        from models.base import _APPROVED_SERIALIZERS

        calls = {"hash": 0, "eq": 0}

        class _Meta(type):
            def __hash__(cls):
                calls["hash"] += 1
                return hash(float)

            def __eq__(cls, other):
                calls["eq"] += 1
                return other is float or cls is other

        class _Forged(float, metaclass=_Meta):
            pass

        assert _APPROVED_SERIALIZERS.get(_Forged) is None
        assert _Forged not in _APPROVED_SERIALIZERS
        assert calls == {"hash": 0, "eq": 0}

    def test_mutation_is_rejected(self):
        from models.base import _APPROVED_SERIALIZERS

        with pytest.raises(TypeError):
            _APPROVED_SERIALIZERS[float] = object()
        with pytest.raises(TypeError):
            del _APPROVED_SERIALIZERS[float]

    def test_backing_store_is_private_and_immutable(self):
        from models.base import _APPROVED_SERIALIZERS

        items = _APPROVED_SERIALIZERS.items()
        assert isinstance(items, tuple), "backing store must be a tuple"


class TestStatusDecisionIsIdentityOnly:
    """R-1: the *grant* half of the status decision must not run ``==``.

    ``is_success()`` is consulted before the payload type policy in
    ``is_formal_evidence``, and by every consumer (analyzer, dashboard, scenario,
    sensitivity, monte carlo). An equality test there lets a caller-supplied
    object that merely *claims* equality with ``SolverStatus.SOLVED`` read as a
    completed calculation, and executes that object's ``__eq__`` on the
    security path.
    """

    @staticmethod
    def _result_with_status(status):
        from models.base import ValuationResult

        result = object.__new__(ValuationResult)
        object.__setattr__(result, "status", status)
        return result

    def test_claiming_status_is_not_success(self):
        from config import SolverStatus
        from models.base import ValuationResult

        calls = {"eq": 0, "ne": 0, "hash": 0}

        class _Claiming:
            """Not a ``SolverStatus``; claims equality with everything."""

            def __eq__(self, other):
                calls["eq"] += 1
                return True

            def __ne__(self, other):
                calls["ne"] += 1
                return False

            def __hash__(self):
                calls["hash"] += 1
                return 0

        result = self._result_with_status(_Claiming())
        assert result.status is not SolverStatus.SOLVED
        assert ValuationResult.is_success(result) is False
        assert calls == {"eq": 0, "ne": 0, "hash": 0}

    def test_str_subclass_status_is_not_success(self):
        from models.base import ValuationResult

        class _ClaimingStr(str):
            def __eq__(self, other):
                return True

            def __hash__(self):
                return 0

        result = self._result_with_status(_ClaimingStr("Solved"))
        assert ValuationResult.is_success(result) is False

    def test_str_subclass_status_that_would_encode_as_solved_is_not_success(self):
        """A forged ``Decimal``/``str`` carrying "Solved" must not read as solved."""
        from models.base import ValuationResult

        class _Forged(str):
            __slots__ = ()

        result = self._result_with_status(_Forged("Solved"))
        assert ValuationResult.is_success(result) is False

    @pytest.mark.parametrize(
        "member",
        ["SOLVED", "APPROXIMATE"],
    )
    def test_genuine_members_still_succeed(self, member):
        from config import SolverStatus
        from models.base import ValuationResult

        result = self._result_with_status(getattr(SolverStatus, member))
        assert ValuationResult.is_success(result) is True

    @pytest.mark.parametrize(
        "member",
        [
            "NO_SOLUTION_IN_RANGE",
            "INSUFFICIENT_DATA",
            "INFEASIBLE",
            "SHARE_BASIS_UNVERIFIED",
            "MODEL_INELIGIBLE",
            "CLASSIFICATION_UNVERIFIED",
            "DATA_QUALITY_ERROR",
        ],
    )
    def test_other_genuine_members_do_not_succeed(self, member):
        from config import SolverStatus
        from models.base import ValuationResult

        result = self._result_with_status(getattr(SolverStatus, member))
        assert ValuationResult.is_success(result) is False


class TestAnalyzerSurvivesHostileStatus:
    """R-2: one malformed result must not abort the agreement computation.

    Once R-1 made an unapproved status classify as "not a success", it fell into
    the failure bucket, whose reason text read ``r.status.value``. An arbitrary
    object has no ``.value``, so a single substituted status could raise out of
    ``analyze()`` and deny service for every other model in the basket.
    """

    def test_status_label_never_raises(self):
        from models.base import _status_label
        from config import SolverStatus

        class _Bare:
            pass

        class _RaisingValue:
            @property
            def value(self):
                raise RuntimeError("boom")

        assert _status_label(SolverStatus.SOLVED) == "Solved"
        # R3.5.3: an unknown object gets a fixed neutral label, never its own
        # class name — a class name is attacker-chosen and was forgeable.
        assert _status_label(_Bare()) == "<unknown status>"
        assert _status_label(_RaisingValue()) == "<unknown status>"
        assert _status_label(None) == "<unknown status>"

    def test_unapproved_status_does_not_abort_analysis(self):
        import json
        from pathlib import Path

        from analysis.model_agreement import ModelAgreementAnalyzer
        from config import ModelName, SolverStatus
        from data.providers import YahooFinanceProvider
        from models.base import (
            ValuationModel,
            ValuationResult,
            make_comparability,
            make_share_count,
        )

        fixture = (
            Path(__file__).resolve().parent
            / "fixtures"
            / "frozen_20261123"
            / "yahoo_finance"
            / "V_20261123.json"
        )
        data = YahooFinanceProvider._data_from_jsonable(
            json.loads(fixture.read_text())
        )

        class _Profile:
            applicable_models = None
            classification_confidence = 1.0
            business_type = "Conglomerate"

            def __getattr__(self, _name):
                return None

        def _run(name, value, status):
            class _Model(ValuationModel):
                NAME = ModelName.DCF

                def applicability_check(self, _d, _p):
                    return True, []

                def calculate(self, _d, _p, **_kw):
                    return ValuationResult(
                        model_name=name,
                        status=status,
                        value_per_share=value,
                        share_count=make_share_count(2.0237105e9, "10-K", "basic"),
                        breakdown={"tv_percent_of_ev": 0.1},
                        comparability=make_comparability(
                            currency="USD", peer_valid=True
                        ),
                    )

            return _Model().run(data, _Profile())

        # A bare string status is what a deserialized or hand-built result looks
        # like: not a success (so it reaches the failure bucket) and with no
        # ``.value`` to read for the reason text.
        good_a = _run("A", 10.0, SolverStatus.SOLVED)
        malformed = _run("X", 25.0, "Not Solved")
        good_b = _run("B", 30.0, SolverStatus.SOLVED)

        # Must not raise, and the two genuine results must still aggregate.
        agreement = ModelAgreementAnalyzer().analyze(
            {"A": good_a, "X": malformed, "B": good_b},
            data.market.current_price,
            data=data,
            profile=_Profile(),
        )
        assert agreement is not None
        assert set(agreement.model_weights) == {"A", "B"}
        assert "X" not in agreement.model_weights
