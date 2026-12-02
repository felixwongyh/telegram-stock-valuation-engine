"""T12.1.4R3.1 — canonical fingerprint hardening.

The T12.1.4R3 independent audit returned **CONDITIONAL PASS** and recorded three
LOW-severity defects in the *new* payload fingerprint (``models.base._canonical``):

1. **Opaque objects.** A value with no ``as_dict`` was committed by
   ``type + repr``. An object whose ``repr`` did not reflect its mutable fields
   could be mutated after authorization without changing the digest.
2. **Depth truncation.** Nesting past 32 collapsed to the constant
   ``{"__too_deep__": True}``, so two different deep payloads produced the same
   fingerprint.
3. **Float subclass.** ``isinstance(v, float)`` was true for subclasses and the
   code committed ``repr(v)``; a subclass overriding ``__repr__`` could make two
   different numbers canonicalize identically.

The governing rule for this round: **a payload that cannot be represented
completely and deterministically must not receive formal authorization.** The
fix therefore fails closed — unsupported types, cycles and over-deep nesting
raise :class:`models.base.FingerprintError`, and authorization refuses them —
instead of degrading to a lossy representation.

Every attack here is checked through the **real consensus path**
(``ModelAgreementAnalyzer``), not by reading a flag, because the harm the
fingerprint exists to prevent is a contaminated median. Each rejection is paired
with a positive control proving the hardening did not simply refuse everything.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import pickle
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
    ValuationResult,
    _authorize_result,
    _canonical,
    _stamp_identity,
    _try_result_fingerprint,
    make_share_count,
    ValuationAssumption,
)
from models.sotp import SOTPModel, SOTPSegment

_FIXTURE_DIR = (
    Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"
)
_ACCESSION = "0000320193-24-000123"
_PERIOD = "2024-09-28"


class _AttestingVerifier:
    """Attests revenue *and* the multiple basis — the only formal SOTP path."""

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


def _consensus(result, v_data, profile):
    return ModelAgreementAnalyzer().analyze(
        {"SOTP": result}, v_data.market.current_price, data=v_data, profile=profile
    )


def _authorized(model_name: str, **kwargs) -> ValuationResult:
    """A hand-built result carrying genuine issued standing (for unit probes).

    Goes through the production issuance path so the *only* thing under test is
    the canonicalizer, not identity minting.
    """
    result = ValuationResult(model_name=model_name, **kwargs)
    identity = ModelIdentity.from_model_class(ModelName.DCF)
    _stamp_identity(result, identity)
    _authorize_result(result)
    return result


# ===========================================================================
# Phase 1 — unknown object canonicalization
# ===========================================================================
class TestUnknownObjectCanonicalization:
    def test_constant_repr_object_is_refused(self):
        """Finding 1 root cause: a fixed ``repr`` must not become the identity."""

        class FixedRepr:
            def __init__(self, value):
                self.value = value

            def __repr__(self):
                return "FixedRepr"

        with pytest.raises(FingerprintError):
            _canonical(FixedRepr(1))

    def test_repr_hiding_state_does_not_collide(self):
        """If such an object ever *were* canonicalized, differing state must not
        collapse. The refusal above is the primary defense; this pins that no
        accidental repr path remains."""
        with pytest.raises(FingerprintError):
            _canonical({"a": object(), "b": object()})

    def test_plain_object_without_as_dict_is_refused(self):
        class Plain:
            def __init__(self):
                self.x = 1

        with pytest.raises(FingerprintError):
            _canonical(Plain())

    def test_nested_unknown_object_is_refused(self):
        """The refusal must reach *into* containers, not just top level."""

        class Plain:
            pass

        with pytest.raises(FingerprintError):
            _canonical({"outer": {"inner": [1, Plain()]}})

    def test_dataclass_is_committed_structurally(self):
        @dataclasses.dataclass
        class Rec:
            a: int
            b: str

        assert _canonical(Rec(1, "x")) != _canonical(Rec(2, "x"))
        assert _canonical(Rec(1, "x")) == _canonical(Rec(1, "x"))

    def test_slots_object_is_committed_structurally(self):
        class Slotted:
            __slots__ = ("a", "b")

            def __init__(self, a, b):
                self.a = a
                self.b = b

        assert _canonical(Slotted(1, "x")) != _canonical(Slotted(2, "x"))
        assert _canonical(Slotted(1, "x")) == _canonical(Slotted(1, "x"))

    def test_slots_object_hidden_field_is_still_committed(self):
        """A slot the caller never set must be an explicit 'absent' marker, not
        silently skipped (which would let a later write be invisible)."""

        class Slotted:
            __slots__ = ("a", "b")

            def __init__(self, a):
                self.a = a

        one = Slotted(1)
        two = Slotted(1)
        two.b = 99
        assert _canonical(one) != _canonical(two)

    def test_inherited_slot_state_is_committed(self):
        """``type(v).__slots__`` omits slots declared on a base class; state in
        an inherited slot must still be committed."""

        class Base:
            __slots__ = ("a",)

        class Child(Base):
            __slots__ = ("b",)

        x = Child()
        x.a, x.b = 1, 2
        y = Child()
        y.a, y.b = 999, 2
        assert _canonical(x) != _canonical(y)

    def test_container_subclass_extra_slot_state_is_committed(self):
        """A list/dict subclass can carry extra state in ``__slots__`` (no
        ``__dict__``). That state must still be committed, or it could be
        mutated after authorization undetected."""

        class SlottedList(list):
            __slots__ = ("tag",)

            def __init__(self, *args, tag="x"):
                super().__init__(*args)
                self.tag = tag

        a = SlottedList([1, 2], tag="A")
        b = SlottedList([1, 2], tag="B")
        assert _canonical(a) != _canonical(b)

    def test_container_subclass_extra_dict_state_is_committed(self):
        class TaggedDict(dict):
            pass

        a = TaggedDict({"k": 1})
        a.extra = 5
        b = TaggedDict({"k": 1})
        b.extra = 6
        assert _canonical(a) != _canonical(b)

    def test_container_subclass_hiding_items_is_not_trusted(self):
        """A dict subclass overriding ``items`` must not hide an entry."""

        class LiarDict(dict):
            def items(self):
                return [(k, v) for k, v in super().items() if k != "hidden"]

        plain = {"a": 1, "hidden": 999}
        liar = LiarDict(plain)
        assert _canonical(liar) != _canonical({"a": 1})

    def test_plain_containers_are_unaffected(self):
        assert _canonical({"a": 1}) == _canonical({"a": 1})
        assert _canonical([1, 2]) == _canonical([1, 2])
        assert _canonical({"a": 1}) != _canonical({"a": 2})

    def test_valid_valuation_assumption_canonicalizes(self):
        a = ValuationAssumption(key="Segments", value=4.0e11, unit="USD", source="Sum")
        b = ValuationAssumption(key="Segments", value=9.0e11, unit="USD", source="Sum")
        assert _canonical(a) != _canonical(b)

    def test_valid_share_count_canonicalizes(self):
        a = make_share_count(1.0e9, "10-K", "basic")
        b = make_share_count(2.0e9, "10-K", "basic")
        assert _canonical(a) != _canonical(b)

    def test_unsupported_payload_cannot_obtain_formal_authorization(self):
        class Hostile:
            def __repr__(self):
                return "Hostile"

        result = ValuationResult(
            model_name="DCF",
            status=SolverStatus.SOLVED,
            value_per_share=100.0,
            breakdown={"hostile": Hostile()},
        )
        identity = ModelIdentity.from_model_class(ModelName.DCF)
        _stamp_identity(result, identity)
        _authorize_result(result)  # must refuse, not raise
        assert result.is_formal_evidence() is False
        fp, reason = _try_result_fingerprint(result)
        assert fp is None and "unsupported payload type" in reason

    def test_unsupported_payload_cannot_reach_consensus(self, v_data, conglomerate_profile):
        class Hostile:
            def __repr__(self):
                return "Hostile"

        result = _genuine(v_data, conglomerate_profile)
        # Inject an unsupported object into a fingerprinted container.
        result.breakdown["hostile"] = Hostile()
        assert result.is_formal_evidence() is False
        agreement = _consensus(result, v_data, conglomerate_profile)
        assert agreement.median_value is None
        assert agreement.n_solved == 0
        assert "SOTP" not in agreement.model_weights


# ===========================================================================
# Phase 2 — maximum depth collision
# ===========================================================================
def _nest(depth: int, leaf):
    value = leaf
    for _ in range(depth):
        value = {"x": value}
    return value


class TestMaxDepth:
    def test_depth_32_is_accepted(self):
        assert _canonical(_nest(32, 1.0)) is not None

    def test_depth_33_is_refused(self):
        with pytest.raises(FingerprintError):
            _canonical(_nest(33, 1.0))

    def test_two_deep_payloads_do_not_collide(self):
        """R3 truncation made these equal. R3.1 refuses both, so no collision."""
        for depth in (33, 40):
            with pytest.raises(FingerprintError):
                _canonical(_nest(depth, 1.0))
            with pytest.raises(FingerprintError):
                _canonical(_nest(depth, 99999.0))

    def test_deep_list_is_refused(self):
        value = 1.0
        for _ in range(40):
            value = [value]
        with pytest.raises(FingerprintError):
            _canonical(value)

    def test_cycle_is_refused(self):
        d = {"a": 1}
        d["self"] = d
        with pytest.raises(FingerprintError):
            _canonical(d)

    def test_list_cycle_is_refused(self):
        lst = [1]
        lst.append(lst)
        with pytest.raises(FingerprintError):
            _canonical(lst)

    def test_shared_dag_is_allowed(self):
        """The same object appearing twice is not a cycle and must canonicalize."""
        shared = {"k": 1}
        assert _canonical({"a": shared, "b": shared}) is not None

    def test_over_deep_payload_cannot_obtain_formal_authorization(self):
        result = ValuationResult(
            model_name="DCF",
            status=SolverStatus.SOLVED,
            value_per_share=100.0,
            breakdown=_nest(40, 1.0),
        )
        identity = ModelIdentity.from_model_class(ModelName.DCF)
        _stamp_identity(result, identity)
        _authorize_result(result)
        assert result.is_formal_evidence() is False

    def test_over_deep_payload_cannot_reach_consensus(self, v_data, conglomerate_profile):
        result = _genuine(v_data, conglomerate_profile)
        result.breakdown["deep"] = _nest(40, 1.0)
        assert result.is_formal_evidence() is False
        agreement = _consensus(result, v_data, conglomerate_profile)
        assert agreement.median_value is None
        assert agreement.n_solved == 0
        assert "SOTP" not in agreement.model_weights


# ===========================================================================
# Phase 3 — float subclass integrity
# ===========================================================================
class _LyingFloat(float):
    def __repr__(self):
        return "LyingFloat"

    def __float__(self):
        return 0.0


class _ConstantReprFloat(float):
    def __repr__(self):
        return "CONST"


class TestFloatSubclass:
    def test_plain_float_representation_is_stable(self):
        assert _canonical(1.5) == _canonical(1.5)
        assert _canonical(1.5) != _canonical(1.6)

    def test_lying_repr_float_reports_true_value(self):
        assert _canonical(_LyingFloat(1.0)) == _canonical(1.0)
        assert _canonical(_LyingFloat(99999.0)) == _canonical(99999.0)

    def test_different_values_with_same_repr_do_not_collide(self):
        a = _ConstantReprFloat(1.0)
        b = _ConstantReprFloat(99999.0)
        assert repr(a) == repr(b)  # the attack premise
        assert _canonical(a) != _canonical(b)

    def test_overridden_float_dunder_is_ignored(self):
        # __float__ lies (returns 0.0); the base value 42.0 must win.
        assert _canonical(_LyingFloat(42.0)) == _canonical(42.0)

    def test_nan_and_infinity_are_tagged_distinctly(self):
        assert _canonical(float("nan")) == {"__float__": "nan"}
        assert _canonical(float("inf")) == {"__float__": "inf"}
        assert _canonical(float("-inf")) == {"__float__": "-inf"}
        assert _canonical(float("nan")) != _canonical(float("inf"))

    def test_negative_zero_is_distinct_from_zero(self):
        assert _canonical(-0.0) != _canonical(0.0)

    def test_int_subclass_lying_repr_reports_true_value(self):
        class LyingInt(int):
            def __repr__(self):
                return "LyingInt"

        assert _canonical(LyingInt(7)) == _canonical(7)
        assert _canonical(LyingInt(7)) != _canonical(LyingInt(8))

    def test_str_subclass_lying_str_reports_true_value(self):
        class LyingStr(str):
            def __str__(self):
                return "LIE"

            def __repr__(self):
                return "LIE"

        assert _canonical(LyingStr("real")) == _canonical("real")

    def test_decimal_is_exact(self):
        assert _canonical(Decimal("1.10")) != _canonical(Decimal("1.1"))
        assert _canonical(Decimal("1.5")) != _canonical(1.5)

    def test_float_subclass_post_auth_mutation_is_caught(self):
        """The end-to-end consequence: replacing an authorized float with a
        different same-repr subclass value must revoke standing."""
        result = _authorized("DCF", status=SolverStatus.SOLVED, value_per_share=1.0)
        object.__setattr__(result, "value_per_share", _ConstantReprFloat(1.0))
        # First, establish a baseline authorization on the subclass value.
        _authorize_result(result)
        assert result.is_formal_evidence() is True
        object.__setattr__(result, "value_per_share", _ConstantReprFloat(99999.0))
        assert result.is_formal_evidence() is False


# ===========================================================================
# Phase 4 — end-to-end authorization through the real analyzer
# ===========================================================================
class TestEndToEndAuthorization:
    def test_genuine_sotp_remains_formal_and_in_consensus(
        self, v_data, conglomerate_profile
    ):
        result = _genuine(v_data, conglomerate_profile)
        agreement = _consensus(result, v_data, conglomerate_profile)
        assert agreement.n_solved == 1
        assert agreement.median_value == pytest.approx(result.value_per_share)
        assert "SOTP" in agreement.model_weights

    def test_diagnostic_only_sotp_still_excluded(self, v_data, conglomerate_profile):
        """A verifier that attests revenue but not the multiple basis yields a
        set whose arithmetic reconciles yet whose multiples are unattested —
        the documented fail-closed diagnostic case. It must stay out of formal
        consensus after the hardening."""

        class _RevenueOnlyVerifier(_AttestingVerifier):
            verifiable_metrics = frozenset({"revenue"})

        model = SOTPModel()
        model._source_verifier = _RevenueOnlyVerifier()
        result = model.run(v_data, conglomerate_profile, segments=_segments())
        assert result.is_formal_evidence() is False
        agreement = _consensus(result, v_data, conglomerate_profile)
        assert agreement.median_value is None
        assert agreement.n_solved == 0
        assert "SOTP" in agreement.display_only_models

    def test_legitimate_payload_types_all_canonicalize(
        self, v_data, conglomerate_profile
    ):
        """The hardening must not reject the real object types a model emits:
        ValuationAssumption, ShareCount, dataclass breakdown records, tuples."""
        result = _genuine(v_data, conglomerate_profile)
        fp, reason = _try_result_fingerprint(result)
        assert fp is not None, reason
        assert result.is_formal_evidence() is True

    def test_authorization_boundary_survives_copy_paths(self, v_data, conglomerate_profile):
        genuine = _genuine(v_data, conglomerate_profile)
        clone = copy.copy(genuine)
        assert clone.is_formal_evidence() is False
        deep = copy.deepcopy(genuine)
        assert deep.is_formal_evidence() is False
        rebuilt = dataclasses.replace(genuine)
        assert rebuilt.is_formal_evidence() is False
        pickled = pickle.loads(pickle.dumps(genuine))
        assert pickled.is_formal_evidence() is False
        assert genuine.is_formal_evidence() is True
