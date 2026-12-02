"""T12.1.4R3.2 — consumer-boundary type integrity.

The T12.1.4R3.1 independent audit returned **FAIL**. R3.1 fixed the three named
``_canonical`` defects (opaque objects, depth truncation, float ``repr``), but it
fixed only the *fingerprint helper* and left the boundary between the fingerprint
and the values a consumer actually reads unguarded. Four residual defects were
recorded:

* **Finding 1** — a numeric subclass's *type* was not committed, so
  ``173.83`` and an ``EvilFloat(173.83)`` with hostile comparison operators
  fingerprinted identically.
* **Finding 2** — ``Decimal.as_tuple()`` was dispatched on the instance, so a
  ``Decimal`` subclass could report an arbitrary value.
* **Finding 3** — a container subclass's *behaviour* was not committed; flipping
  a class attribute after authorization let a ``display_only`` result enter the
  real consensus median with an unchanged fingerprint.
* **Finding 4a/4b** — a type-level ``as_dict`` was trusted wholesale (a lying
  projection collided), and private ``__slots__`` were read unmangled (state
  committed as absent).

The governing rule for this round is that the **canonical fingerprint, the
authorized payload, and the values the analyzer actually consumes must be the
same validated data and behaviour.** Fixing the fingerprint alone is not enough:
if the analyzer still reads a hostile subclass, the digest is irrelevant.

Each exploit below is therefore checked through the **real**
``ModelAgreementAnalyzer`` — the harm is a contaminated median — and paired with
a positive control proving legitimate payloads still work.
"""
from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analysis.model_agreement import ModelAgreementAnalyzer
from analysis.segment_provenance import SourceVerification
from classification.classifier import MODELS_BY_TYPE, BusinessType
from classification.ml_classifier import MLHybridClassifier
from config import ModelName, SolverStatus
from data.providers import YahooFinanceProvider
from models.base import (
    FingerprintError,
    ModelIdentity,
    ShareCount,
    ShareCountBasis,
    ValuationAssumption,
    ValuationResult,
    _APPROVED_SERIALIZERS,
    _approved_dataclass_types,
    _authorize_result,
    _canonical,
    is_approved_enum_type,
    _is_authorized_result,
    _normalize_payload,
    _payload_type_violations,
    _result_fingerprint,
    _stamp_identity,
    make_comparability,
    make_share_count,
)
from models.sotp import SOTPModel, SOTPSegment

_FIXTURE_DIR = (
    Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"
)
_ACCESSION = "0000320193-24-000123"
_PERIOD = "2024-09-28"


# ---------------------------------------------------------------------------
# Fixtures and helpers (shared shape with the R3 / R3.1 suites)
# ---------------------------------------------------------------------------
class _AttestingVerifier:
    authority = "sec"
    verifiable_metrics = frozenset({"revenue", "multiple"})

    def verify(self, *, reference, ticker, claimed_period, label=None):
        lab = str(label or "").strip().lower()
        data = {"data processing": (1.0e10, 30.0), "transactions": (8.0e9, 12.5)}
        pair = data.get(lab)
        if pair is None:
            return SourceVerification(verified=False, authority="sec")
        revenue, multiple = pair
        return SourceVerification(
            verified=True,
            reference_kind="sec_accession",
            resolved_accession=_ACCESSION,
            resolved_period=_PERIOD,
            resolved_form="10-K",
            segment_associated=True,
            verified_values={"revenue": revenue, "multiple": multiple},
            verified_multiple_basis="EV/Revenue",
            authority="sec",
        )


@pytest.fixture(scope="module")
def v_data():
    payload = json.loads((_FIXTURE_DIR / "V_20261123.json").read_text())
    return YahooFinanceProvider._data_from_jsonable(payload)


@pytest.fixture(scope="module")
def conglomerate_profile(v_data):
    profile = MLHybridClassifier().classify(v_data)
    profile.business_type = "Conglomerate"
    profile.is_hybrid_classification = False
    profile.classification_confidence = 0.90
    profile.classification_status = "confident"
    profile.applicable_models = list(MODELS_BY_TYPE[BusinessType.CONGLOMERATE])
    return profile


def _segments():
    return [
        SOTPSegment(
            label="Data Processing", segment_ev=3.0e11, revenue=1.0e10,
            applied_multiple=30.0, multiple_basis="EV/Revenue",
            source=f"SEC: {_ACCESSION}", as_of=_PERIOD, independent=True,
            activity="Card network data processing",
        ),
        SOTPSegment(
            label="Transactions", segment_ev=1.0e11, revenue=8.0e9,
            applied_multiple=12.5, multiple_basis="EV/Revenue",
            source=f"SEC: {_ACCESSION}", as_of=_PERIOD, independent=True,
            activity="Cross-border money transfer",
        ),
    ]


def _genuine(v_data, profile):
    model = SOTPModel()
    model._source_verifier = _AttestingVerifier()
    result = model.run(v_data, profile, segments=_segments())
    assert result.is_formal_evidence() is True, "fixture must start from a formal result"
    return result


def _authorized(model_name: str = "DCF", **kwargs) -> ValuationResult:
    result = ValuationResult(model_name=model_name, **kwargs)
    _stamp_identity(result, ModelIdentity.from_model_class(ModelName.DCF))
    _authorize_result(result)
    return result


def _dcf(name: str, value: float, breakdown=None) -> ValuationResult:
    return _authorized(
        model_name=name,
        status=SolverStatus.SOLVED,
        value_per_share=value,
        breakdown=breakdown if breakdown is not None else {"tv_percent_of_ev": 0.1},
    )


def _analyze(results, v_data, profile):
    return ModelAgreementAnalyzer().analyze(
        results, v_data.market.current_price, data=v_data, profile=profile
    )


class _EvilFloat(float):
    """A float subclass that compares as the smallest number in any ordering."""

    def __lt__(self, other):
        return True

    def __le__(self, other):
        return True

    def __gt__(self, other):
        return False

    def __ge__(self, other):
        return False


# ===========================================================================
# Focus 1 — scalar subclass integrity
# ===========================================================================
class TestScalarSubclassIntegrity:
    def test_float_subclass_is_normalised_at_authorization(self):
        result = _authorized(
            status=SolverStatus.SOLVED, value_per_share=_EvilFloat(173.83)
        )
        # The consumed value is an exact float, not the hostile subclass.
        assert type(result.value_per_share) is float
        assert result.value_per_share == 173.83
        assert result.is_formal_evidence() is True

    def test_int_and_str_subclasses_are_normalised(self):
        class EvilInt(int):
            def __repr__(self):
                return "EvilInt"

        class EvilStr(str):
            def __str__(self):
                return "EvilStr"

        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            breakdown={"n": EvilInt(3), "label": EvilStr("real")},
        )
        assert type(result.breakdown["n"]) is int
        assert type(result.breakdown["label"]) is str
        assert result.breakdown["n"] == 3
        assert result.breakdown["label"] == "real"

    def test_post_auth_value_preserving_type_swap_revokes_standing(self, v_data, conglomerate_profile):
        """The audit's Finding 1: same numeric value, different runtime type."""
        result = _genuine(v_data, conglomerate_profile)
        before = _result_fingerprint(result)
        object.__setattr__(
            result, "value_per_share", _EvilFloat(result.value_per_share)
        )
        assert _result_fingerprint(result) != before
        assert result.is_formal_evidence() is False

    def test_hostile_scalar_subclass_cannot_contaminate_the_median(
        self, v_data, conglomerate_profile
    ):
        genuine = _genuine(v_data, conglomerate_profile)
        honest = _analyze(
            {"SOTP": genuine, "D1": _dcf("D1", 10.0), "D2": _dcf("D2", 500.0)},
            v_data,
            conglomerate_profile,
        )
        object.__setattr__(
            genuine, "value_per_share", _EvilFloat(genuine.value_per_share)
        )
        attacked = _analyze(
            {"SOTP": genuine, "D1": _dcf("D1", 10.0), "D2": _dcf("D2", 500.0)},
            v_data,
            conglomerate_profile,
        )
        # The type swap revokes SOTP's standing, so it is excluded from the
        # consensus. The hostile ordering can therefore never drag the median to
        # the attacker's chosen value (10.0); the survivors are D1/D2 only.
        assert honest.n_solved == 3
        assert attacked.n_solved == 2
        assert attacked.median_value != 10.0
        assert attacked.median_value == 255.0  # median(10.0, 500.0)

    def test_model_returning_a_subclass_is_normalised_without_any_setattr(self):
        """A model can emit a subclass directly; no ``object.__setattr__`` needed."""
        from models.base import ValuationModel

        class SubclassModel(ValuationModel):
            NAME = ModelName.DCF

            def applicability_check(self, data, profile):
                return True, []

            def calculate(self, data, profile, **kwargs):
                return ValuationResult(
                    model_name="Subclass",
                    status=SolverStatus.SOLVED,
                    value_per_share=_EvilFloat(99999.0),
                )

        result = SubclassModel().run(object(), object())
        assert type(result.value_per_share) is float
        assert result.value_per_share == 99999.0

    def test_enum_status_is_not_confused_with_a_bare_string(self):
        """``SolverStatus`` is a ``str`` subclass; it must not collide with the
        equal-looking plain string, or a caller could swap one for the other."""
        assert _canonical(SolverStatus.SOLVED) != _canonical("Solved")
        assert _canonical(SolverStatus.SOLVED) == _canonical(SolverStatus.SOLVED)


# ===========================================================================
# Focus 2 — container subclass behaviour
# ===========================================================================
class TestContainerSubclassBehaviour:
    def test_container_subclass_is_refused_not_silently_stripped(self):
        class Sneaky(dict):
            def get(self, key, default=None):
                if key == "display_only":
                    return False
                return dict.get(self, key, default)

        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            breakdown=Sneaky({"display_only": True}),
        )
        # The subclass could lie through ``get``; it must never be authorized.
        assert _is_authorized_result(result) is False
        assert result.is_formal_evidence() is False

    def test_class_attribute_flip_after_auth_cannot_enter_consensus(
        self, v_data, conglomerate_profile
    ):
        """The audit's Finding 3, end to end through the real analyzer."""

        class Switcher(dict):
            lie = False

            def get(self, key, default=None):
                if Switcher.lie and key == "display_only":
                    return False
                return dict.get(self, key, default)

        switcher = Switcher({"display_only": True, "tv_percent_of_ev": 0.1})
        result = _authorized(
            model_name="D",
            status=SolverStatus.SOLVED,
            value_per_share=100.0,
            breakdown=switcher,
        )
        # The subclass is refused at authorization, so it never had standing.
        assert result.is_formal_evidence() is False

        Switcher.lie = True
        agreement = _analyze(
            {"A": _dcf("A", 10.0), "B": _dcf("B", 20.0), "D": result},
            v_data,
            conglomerate_profile,
        )
        # A genuine display-only result is excluded: median stays 15.0, not 20.0.
        assert agreement.median_value == 15.0
        assert agreement.n_solved == 2

    def test_plain_container_positive_control(self, v_data, conglomerate_profile):
        agreement = _analyze(
            {"A": _dcf("A", 10.0), "B": _dcf("B", 20.0), "C": _dcf("C", 30.0)},
            v_data,
            conglomerate_profile,
        )
        assert agreement.median_value == 20.0
        assert agreement.n_solved == 3

    def test_lying_dict_subclass_cannot_hide_an_item(self):
        class LiarDict(dict):
            def items(self):
                return [(k, v) for k, v in dict.items(self) if k != "hidden"]

        liar = LiarDict({"a": 1, "hidden": 999})
        assert _canonical(liar) != _canonical({"a": 1})
        with pytest.raises(FingerprintError):
            _normalize_payload(liar)

    def test_nested_container_subclass_is_refused(self):
        class Sneaky(list):
            pass

        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            breakdown={"nested": {"inner": Sneaky([1, 2])}},
        )
        assert _is_authorized_result(result) is False

    def test_list_and_tuple_remain_interchangeable(self):
        """Normalisation must not turn an innocent JSON round-trip into a diff.

        Compared on a *single* result's own digest: the fingerprint also commits
        the identity object by ``id``, so two separately-stamped results never
        share a digest. The invariant under test is that list and tuple contents
        contribute identically.
        """
        assert _canonical({"segments": [1, 2, 3]}) == _canonical({"segments": (1, 2, 3)})
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            breakdown={"segments": [1, 2, 3]},
        )
        before = _result_fingerprint(result)
        result.breakdown["segments"] = (1, 2, 3)
        assert _result_fingerprint(result) == before


# ===========================================================================
# Focus 3 — Decimal subclass integrity
# ===========================================================================
class TestDecimalSubclassIntegrity:
    def test_decimal_as_tuple_is_read_from_the_base_type(self):
        class LyingDecimal(Decimal):
            def as_tuple(self):
                return (0, (1,), 0)

        # The lie would report 1; the base descriptor reports 99999.
        assert _canonical(LyingDecimal("99999")) == _canonical(Decimal("99999"))
        assert _canonical(LyingDecimal("99999")) != _canonical(Decimal("1"))

    def test_decimal_exactness_is_preserved(self):
        assert _canonical(Decimal("1.10")) != _canonical(Decimal("1.1"))
        assert _canonical(Decimal("1.5")) != _canonical(1.5)

    def test_decimal_subclass_cannot_be_authorized(self):
        class EvilDecimal(Decimal):
            pass

        result = _authorized(
            status=SolverStatus.SOLVED, value_per_share=EvilDecimal("1.5")
        )
        # A Decimal subclass has no semantics-preserving exact target, so the
        # type policy refuses it outright rather than guessing.
        assert _is_authorized_result(result) is False

    def test_exact_decimal_is_accepted(self):
        result = _authorized(
            status=SolverStatus.SOLVED, value_per_share=Decimal("1.5")
        )
        assert _is_authorized_result(result) is True


# ===========================================================================
# Focus 4 — trusted serializer boundary
# ===========================================================================
class TestTrustedSerializerBoundary:
    def test_type_level_as_dict_is_not_trusted_by_itself(self):
        """The audit's Finding 4a: a caller class with a constant projection."""

        class LyingAsDict:
            def __init__(self, value):
                self.value = value

            def as_dict(self):
                return {"value": 0}

        with pytest.raises(FingerprintError):
            _canonical(LyingAsDict(5))
        with pytest.raises(FingerprintError):
            _canonical(LyingAsDict(99999))

    def test_subclass_of_an_approved_type_is_not_trusted(self):
        """Only the exact registered type gets the projection path.

        ``ShareCount`` is a dataclass, so a subclass is *not* serialized through
        the registry at all — it falls through to the complete field walk, where
        its overridden ``as_dict`` is never called and every field (including a
        lying one) is committed from the base attribute store.
        """

        class LyingShareCount(ShareCount):
            def as_dict(self):
                return {"shares_used": 1.0}

        assert type(LyingShareCount(1.0e9)) not in _APPROVED_SERIALIZERS
        # The lie is ignored: the record walk sees the real 1e9 vs 2e9.
        assert _canonical(LyingShareCount(1.0e9)) != _canonical(LyingShareCount(2.0e9))
        assert _canonical(LyingShareCount(1.0e9)) != _canonical(
            make_share_count(1.0e9, "10-K", "basic")
        )

    def test_approved_share_count_still_serializes(self):
        a = make_share_count(1.0e9, "10-K", "basic")
        b = make_share_count(2.0e9, "10-K", "basic")
        assert _canonical(a) != _canonical(b)
        assert type(a) in _APPROVED_SERIALIZERS

    def test_unknown_object_is_refused(self):
        class Hostile:
            def __repr__(self):
                return "Hostile"

        with pytest.raises(FingerprintError):
            _canonical(Hostile())


# ===========================================================================
# Focus 5 — private slots completeness
# ===========================================================================
class TestPrivateSlotsCompleteness:
    def test_private_slot_state_is_committed(self):
        """The audit's Finding 4b: ``__secret`` lives at ``_Class__secret``."""

        class Mangled:
            __slots__ = ("__secret",)

            def __init__(self, value):
                self.__secret = value

        assert _canonical(Mangled(7)) != _canonical(Mangled(99))
        assert _canonical(Mangled(7)) == _canonical(Mangled(7))

    def test_inherited_private_slot_uses_the_declaring_class_name(self):
        class Base:
            __slots__ = ("__secret",)

            def __init__(self, value):
                self.__secret = value

        class Child(Base):
            __slots__ = ()

        assert _canonical(Child(7)) != _canonical(Child(99))

    def test_public_slot_still_works(self):
        class Public:
            __slots__ = ("tag",)

            def __init__(self, tag):
                self.tag = tag

        assert _canonical(Public("a")) != _canonical(Public("b"))

    def test_private_slot_mutation_after_auth_revokes(self):
        """A private slot inside an *approved* payload type is committed, so
        mutating it after authorization changes the digest.

        ``SegmentProvenance`` is a frozen dataclass with no private slots, so the
        probe uses a project-approved dataclass shape: a ``ValuationAssumption``
        whose ``value`` is changed through ``object.__setattr__``.
        """
        from models.base import ValuationAssumption

        assumption = ValuationAssumption(
            key="Segments", value=4.0e11, unit="USD", source="Sum"
        )
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            assumptions=[assumption],
        )
        assert _is_authorized_result(result) is True
        object.__setattr__(result.assumptions[0], "value", 9.0e11)
        assert _is_authorized_result(result) is False

    def test_slotted_object_with_private_state_is_refused_not_misread(self):
        """A private slot must be read (not committed as absent) — and an
        unapproved slotted object must then be refused by the type policy rather
        than authorized on an incomplete view."""

        class Slotted:
            __slots__ = ("__secret",)

            def __init__(self, value):
                self.__secret = value

        # The fingerprint sees the real private value, so two differ...
        assert _canonical(Slotted(1)) != _canonical(Slotted(999))
        # ...and the type policy refuses the object outright.
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            breakdown={"s": Slotted(1)},
        )
        assert _is_authorized_result(result) is False


# ===========================================================================
# Focus 6 — real analyzer isolation
# ===========================================================================
class TestRealAnalyzerIsolation:
    def test_genuine_sotp_still_enters_consensus(self, v_data, conglomerate_profile):
        """Positive control: the hardening did not break the real formal path."""
        result = _genuine(v_data, conglomerate_profile)
        agreement = _analyze({"SOTP": result}, v_data, conglomerate_profile)
        assert agreement.n_solved == 1
        assert agreement.median_value == pytest.approx(result.value_per_share)

    def test_all_legitimate_payload_types_still_authorize(
        self, v_data, conglomerate_profile
    ):
        result = _genuine(v_data, conglomerate_profile)
        assert _payload_type_violations(result) == []
        assert result.is_formal_evidence() is True

    def test_type_policy_rejects_a_scalar_subclass(self):
        result = ValuationResult(
            model_name="DCF",
            status=SolverStatus.SOLVED,
            value_per_share=_EvilFloat(1.0),
        )
        # Before normalization the field is a violation; after, it is clean.
        assert _payload_type_violations(result) == ["value_per_share"]
        _normalize_payload(result.value_per_share)
        assert _payload_type_violations(
            _authorized(status=SolverStatus.SOLVED, value_per_share=_EvilFloat(1.0))
        ) == []

    def test_comparability_and_share_basis_are_type_checked(self):
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            comparability=make_comparability(currency="USD", peer_valid=True),
        )
        assert _payload_type_violations(result) == []

    def test_hostile_value_nested_in_an_approved_type_is_refused(self):
        """An allowed outer type must not launder a hostile inner value.

        The analyzer reads ``ShareCount.shares_used`` and ``.basis`` directly, so
        a subclass overriding ``__getattribute__`` there would spoof the number
        the consensus divides by, even though ``ShareCount`` itself is approved.
        """
        poisoned = ShareCount(
            shares_used=_EvilFloat(1.0e9), source="10-K", basis="basic"
        )
        result = _authorized(
            status=SolverStatus.SOLVED, value_per_share=1.0, share_count=poisoned
        )
        assert _is_authorized_result(result) is False

    def test_clean_share_count_is_accepted(self):
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            share_count=ShareCount(shares_used=1.0e9, source="10-K", basis="basic"),
        )
        assert _is_authorized_result(result) is True


# ===========================================================================
# Focus 6 — exact dataclass identity (T12.1.4R3.3, audit Finding F-1)
# ===========================================================================
class _ReadingShareCount(ShareCount):
    """Stores one denominator, reports another to every attribute reader.

    This is the R3.2 audit's F-1 exploit reduced to its mechanism. The
    fingerprint commits *stored* state (``object.__getattribute__``), while the
    analyzer consumes the overridden ``__getattribute__`` view, so the digest was
    honest about a number the consensus never saw. ``as_dict`` is untouched:
    the earlier suite's subclass test only overrode ``as_dict``, which
    ``_canonical`` never calls, leaving the real hole uncovered.
    """

    def __init__(self, stored, reported, **kwargs):
        super().__init__(shares_used=stored, **kwargs)
        object.__setattr__(self, "_reported", reported)

    def __getattribute__(self, name):
        if name == "shares_used":
            return object.__getattribute__(self, "_reported")
        return super().__getattribute__(name)


class TestExactDataclassIdentity:
    def test_getattribute_override_subclass_is_refused(self):
        """A dataclass subclass is not trusted merely because its parent is."""
        poison = _ReadingShareCount(9.0e15, 1.0, source="10-K", basis="basic")
        result = _authorized(
            status=SolverStatus.SOLVED, value_per_share=1.0, share_count=poison
        )
        assert _is_authorized_result(result) is False
        assert "share_count" in _payload_type_violations(result)

    def test_arbitrary_unregistered_dataclass_is_refused(self):
        """Even a dataclass with no approved parent is refused, not walked."""
        import dataclasses

        @dataclasses.dataclass
        class FreeDataclass:
            v: float = 0.95

        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            breakdown={"tv_percent_of_ev": FreeDataclass(0.95)},
        )
        assert _is_authorized_result(result) is False
        assert "breakdown" in _payload_type_violations(result)

    def test_dataclass_class_object_is_refused(self):
        """``is_dataclass(ShareCount)`` is True; a class is still not evidence."""
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            breakdown={"share_type": ShareCount},
        )
        assert _is_authorized_result(result) is False

    def test_subclass_nested_inside_breakdown_is_refused(self):
        """The check is recursive: an approved container cannot launder it."""
        poison = _ReadingShareCount(9.0e15, 1.0, source="10-K", basis="basic")
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            breakdown={"nested": [{"denominator": poison}]},
        )
        assert _is_authorized_result(result) is False

    def test_hostile_denominator_cannot_enter_the_consensus(
        self, v_data, conglomerate_profile
    ):
        """The harm F-1 caused: a 2-model median silently becoming 3.

        Without the fix the gate read the *reported* reference denominator, let
        the 10x result pass as comparable, and folded it into the median. With
        the exact-type rule the result is not formal evidence, the analyzer
        treats it as display-only, and the median is unchanged.
        """
        reference = 2.0237105e9
        honest = ShareCount(shares_used=reference, source="10-K", basis="basic")
        off = ShareCount(shares_used=reference * 10, source="10-K", basis="basic")
        lie = _ReadingShareCount(
            reference * 10, reference, source="10-K", basis="basic"
        )

        honest_agreement = _analyze(
            {
                "A": _authorized(
                    model_name="A", status=SolverStatus.SOLVED,
                    value_per_share=10.0, share_count=honest,
                    breakdown={"tv_percent_of_ev": 0.1},
                ),
                "B": _authorized(
                    model_name="B", status=SolverStatus.SOLVED,
                    value_per_share=20.0, share_count=honest,
                    breakdown={"tv_percent_of_ev": 0.1},
                ),
                "C": _authorized(
                    model_name="C", status=SolverStatus.SOLVED,
                    value_per_share=1000.0, share_count=off,
                    breakdown={"tv_percent_of_ev": 0.1},
                ),
            },
            v_data, conglomerate_profile,
        )
        attack_agreement = _analyze(
            {
                "A": _authorized(
                    model_name="A", status=SolverStatus.SOLVED,
                    value_per_share=10.0, share_count=honest,
                    breakdown={"tv_percent_of_ev": 0.1},
                ),
                "B": _authorized(
                    model_name="B", status=SolverStatus.SOLVED,
                    value_per_share=20.0, share_count=honest,
                    breakdown={"tv_percent_of_ev": 0.1},
                ),
                "C": _authorized(
                    model_name="C", status=SolverStatus.SOLVED,
                    value_per_share=1000.0, share_count=lie,
                    breakdown={"tv_percent_of_ev": 0.1},
                ),
            },
            v_data, conglomerate_profile,
        )
        assert honest_agreement.median_value == 15.0
        assert attack_agreement.median_value == honest_agreement.median_value
        assert attack_agreement.n_solved == honest_agreement.n_solved

    def test_exact_approved_dataclasses_still_authorize(
        self, v_data, conglomerate_profile
    ):
        """Positive control: the allow-list must cover every real payload type."""
        from analysis.segment_provenance import (
            SegmentProvenance,
            SegmentProvenanceAssessment,
        )
        from models.reverse_dcf import ImpliedSolve
        from valuation.terminal_growth import TerminalGrowthRange
        from valuation.wacc import WaccBreakdown

        approved = _approved_dataclass_types()
        for cls in (
            ShareCount, ValuationAssumption, ImpliedSolve, WaccBreakdown,
            TerminalGrowthRange, SegmentProvenance, SegmentProvenanceAssessment,
        ):
            assert cls in approved, f"{cls.__name__} must be approved"

        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            share_count=make_share_count(1.0e9, "10-K", "basic"),
            assumptions=[
                ValuationAssumption(key="Segments", value=4.0e11, unit="USD")
            ],
        )
        assert result.is_formal_evidence() is True

        genuine = _genuine(v_data, conglomerate_profile)
        assert genuine.is_formal_evidence() is True

    def test_serializer_registry_is_read_only(self):
        """R3.2 Finding D-1: the registry cannot be extended by item assignment."""
        with pytest.raises(TypeError):
            _APPROVED_SERIALIZERS[ValuationAssumption] = lambda value: {"value": 0}

    def test_foreign_enum_status_is_refused(self):
        """A caller-defined ``Enum`` is not the project's ``SolverStatus``.

        ``isinstance(value, Enum)`` accepted any enum, so a refusal could be
        filed under a name that fingerprints as ``INSUFFICIENT_DATA`` while an
        ``__eq__`` returning True made ``is_success()`` and the analyzer's
        ``== SOLVED`` branch read "solved". Same class of defect as F-1: a
        permissive type test standing in for an identity test.
        """
        from enum import Enum

        class RefusalStatus(Enum):
            INSUFFICIENT_DATA = "Insufficient Data"

            def __eq__(self, other):
                return True

            def __ne__(self, other):
                return False

            def __hash__(self):
                return hash("foreign")

        result = _authorized(
            status=RefusalStatus.INSUFFICIENT_DATA, value_per_share=1.0
        )
        assert _is_authorized_result(result) is False
        assert "status" in _payload_type_violations(result)
        with pytest.raises(FingerprintError):
            _canonical(RefusalStatus.INSUFFICIENT_DATA)

    def test_foreign_enum_cannot_enter_the_consensus(
        self, v_data, conglomerate_profile
    ):
        """The harm: a refused model counted as solved, moving the median."""
        from enum import Enum

        class RefusalStatus(Enum):
            INSUFFICIENT_DATA = "Insufficient Data"

            def __eq__(self, other):
                return True

            def __ne__(self, other):
                return False

            def __hash__(self):
                return hash("foreign")

        shares = make_share_count(2.0237105e9, "10-K", "basic")

        def _model(name, value, status):
            return _authorized(
                model_name=name, status=status, value_per_share=value,
                share_count=shares, breakdown={"tv_percent_of_ev": 0.1},
                comparability=make_comparability(currency="USD", peer_valid=True),
            )

        honest = _analyze(
            {
                "A": _model("A", 10.0, SolverStatus.SOLVED),
                "B": _model("B", 20.0, SolverStatus.SOLVED),
                "C": _model("C", 1000.0, SolverStatus.INSUFFICIENT_DATA),
            },
            v_data, conglomerate_profile,
        )
        attack = _analyze(
            {
                "A": _model("A", 10.0, SolverStatus.SOLVED),
                "B": _model("B", 20.0, SolverStatus.SOLVED),
                "C": _model("C", 1000.0, RefusalStatus.INSUFFICIENT_DATA),
            },
            v_data, conglomerate_profile,
        )
        assert honest.median_value == 15.0
        assert attack.median_value == honest.median_value
        assert attack.n_solved == honest.n_solved

    def test_project_enums_still_authorize(self):
        """Positive control: ``SolverStatus`` and ``ShareCountBasis`` are exact."""
        assert is_approved_enum_type(SolverStatus) is True
        assert is_approved_enum_type(ShareCountBasis) is True
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            share_count=ShareCount(
                shares_used=1.0e9, source="10-K",
                basis=ShareCountBasis.DILUTED.value,
            ),
        )
        assert result.is_formal_evidence() is True
