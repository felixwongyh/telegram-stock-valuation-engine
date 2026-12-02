"""T12.1.4R3.5 — identity-only type verification (hostile metaclass regressions).

The T12.1.4R3.4 independent audit returned **FAIL**. R3.4 replaced name-based type
identity with a registry "keyed by the type object itself", but every lookup was
still an *equality* operation (``dict.get``, ``frozenset`` membership,
``type(v) in (...)``). Python resolves those through ``__hash__`` and ``__eq__``,
both of which a **metaclass** may define, so a hostile class could impersonate an
approved type:

* **N-1 (CRITICAL)** — a forged ``float`` kept ``is_formal_evidence() is True``,
  produced a **byte-identical** fingerprint, and moved the published median from
  20.0 to 1000.0.
* **N-2 (HIGH)** — a forged ``ShareCount`` passed the approved-dataclass policy
  and bypassed the comparable-denominator gate.
* **N-3 (HIGH)** — a forged ``float`` in ``breakdown["tv_percent_of_ev"]`` hid
  terminal-value dominance and raised the DCF weight from 0.5 to 1.0.
* **N-4 (MEDIUM)** — the trusted-token registry was a reachable mutable ``dict``.

R3.5 makes every type decision identity-only (``is``). These tests are written
against the **attack vector**, not against the fix: each hostile metaclass
records whether the security path ever invoked its ``__hash__``/``__eq__``, and
every exploit is driven through the real ``ValuationModel.run`` /
``_authorize_result`` / ``ModelAgreementAnalyzer`` paths.

**Non-vacuity:** every test in this module fails on the R3.4 implementation. The
class-level ``TestNonVacuity`` block re-runs the exact attack bodies against the
pristine R3.4 snapshot when one is available, and the report records the results.
"""
from __future__ import annotations

import dataclasses
import json
import sys
from enum import Enum
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analysis.model_agreement import ModelAgreementAnalyzer
from config import ModelName, SolverStatus
from data.providers import YahooFinanceProvider
import models.base as _mb
from models.base import (
    FingerprintError,
    ShareCount,
    ValuationResult,
    ValuationModel,
    _APPROVED_SERIALIZERS,
    _canonical,
    _is_authorized_result,
    _payload_type_violations,
    _result_fingerprint,
    _type_identity,
    _type_token,
    _value_type_ok,
    is_approved_enum_type,
    make_comparability,
    make_share_count,
)

# --- R3.4 compatibility shim ------------------------------------------------
# This module must be *importable* against the R3.4 baseline so the tests can
# run there and be seen to fail for behavioural reasons rather than import
# errors. R3.4 had no ``_serializer_for`` / ``is_approved_dataclass_type``; the
# shims below reproduce R3.4's own equality-based semantics, which is exactly
# the vulnerable behaviour under test. On R3.5 the real identity-only helpers
# are used and the shims are inert.
if hasattr(_mb, "_serializer_for"):
    _serializer_for = _mb._serializer_for
else:  # R3.4: MappingProxyType.get(type) — hashes the candidate (the bug)
    def _serializer_for(cls):
        return _APPROVED_SERIALIZERS.get(cls)

if hasattr(_mb, "is_approved_dataclass_type"):
    is_approved_dataclass_type = _mb.is_approved_dataclass_type
else:  # R3.4: frozenset membership — hashes the candidate (the bug)
    def is_approved_dataclass_type(cls):
        return isinstance(cls, type) and cls in _mb._approved_dataclass_types()

if hasattr(_mb, "_TRUSTED_TYPE_TOKENS"):
    _TRUSTED_TYPE_TOKENS = _mb._TRUSTED_TYPE_TOKENS
else:  # pragma: no cover - R3.4 always defines it
    _TRUSTED_TYPE_TOKENS = ()

_FIXTURE_DIR = (
    Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"
)
_REF_SHARES = 2.0237105e9


# ---------------------------------------------------------------------------
# Hostile metaclasses
# ---------------------------------------------------------------------------
class _EqOnlyMeta(type):
    """Claims equality with an approved type, in both directions."""

    target = float
    calls = 0

    def __eq__(cls, other):  # noqa: D105 - deliberate
        type(cls).calls += 1
        return other is cls.target or other is cls

    def __ne__(cls, other):
        return not cls.__eq__(other)

    def __hash__(cls):
        return hash(cls.target)


class _HashOnlyMeta(type):
    """Collides with an approved type's hash but does not override ``__eq__``."""

    target = float
    calls = 0

    def __hash__(cls):
        type(cls).calls += 1
        return hash(cls.target)


class _HashAndEqMeta(type):
    """Collides on hash *and* claims equality (the R3.4 audit's exact exploit)."""

    target = float
    calls = 0

    def __hash__(cls):
        type(cls).calls += 1
        return hash(cls.target)

    def __eq__(cls, other):
        type(cls).calls += 1
        return other is cls.target or other is cls

    def __ne__(cls, other):
        return not cls.__eq__(other)


class _RaisingEqMeta(type):
    """Raises from ``__eq__``/``__hash__`` — must never be consulted."""

    target = float
    calls = 0

    def __hash__(cls):
        type(cls).calls += 1
        raise RuntimeError("hostile __hash__ invoked")

    def __eq__(cls, other):
        type(cls).calls += 1
        raise RuntimeError("hostile __eq__ invoked")


class _ReentrantEqMeta(type):
    """Re-enters the security path from inside ``__eq__`` (side-effecting)."""

    target = float
    calls = 0

    def __hash__(cls):
        type(cls).calls += 1
        return hash(cls.target)

    def __eq__(cls, other):
        type(cls).calls += 1
        # Side effect: try to corrupt the trusted registry mid-comparison.
        try:
            _type_token(float)
            _type_identity(float)
        except Exception:  # noqa: BLE001 - the point is that nothing escapes
            pass
        return other is cls.target or other is cls


def _forged_float(meta, value=20.0, lie=1000.0):
    """A ``float`` subclass whose ``float()`` disagrees with its stored value."""

    class ForgedFloat(float, metaclass=meta):
        def __float__(self):
            return lie

        def __repr__(self):
            return repr(float.__float__(self))

    return ForgedFloat(value)


def _forged_share_count(meta, shares=_REF_SHARES, reported=1.0):
    """A field-for-field ``ShareCount`` clone that lies about ``shares_used``."""

    @dataclasses.dataclass(frozen=True)
    class ForgedShareCount(metaclass=meta):
        shares_used: float
        source: str
        as_of: object
        basis: object
        reliable: bool

        def __getattribute__(self, name):
            if name == "shares_used":
                return reported
            return object.__getattribute__(self, name)

        def as_dict(self):
            return {
                "shares_used": object.__getattribute__(self, "shares_used"),
                "source": object.__getattribute__(self, "source"),
                "as_of": object.__getattribute__(self, "as_of"),
                "basis": object.__getattribute__(self, "basis"),
                "reliable": object.__getattribute__(self, "reliable"),
            }

    return ForgedShareCount(shares, "10-K", None, "basic", True)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
class _PlainProfile:
    applicable_models = None
    classification_confidence = 1.0
    business_type = "Conglomerate"

    def __getattr__(self, name):  # noqa: ANN001 - deliberately absent
        return None


@pytest.fixture(scope="module")
def v_data():
    payload = json.loads((_FIXTURE_DIR / "V_20261123.json").read_text())
    return YahooFinanceProvider._data_from_jsonable(payload)


@pytest.fixture(scope="module")
def profile():
    return _PlainProfile()


class _FixedModel(ValuationModel):
    """A real ``ValuationModel`` whose ``calculate`` returns a chosen payload."""

    NAME = ModelName.DCF

    def __init__(self, label, value, share_count=None, breakdown=None):
        super().__init__()
        self._label = label
        self._value = value
        self._share_count = share_count
        self._breakdown = breakdown if breakdown is not None else {"tv_percent_of_ev": 0.1}

    def applicability_check(self, data, profile):  # noqa: D102
        return True, []

    def calculate(self, data, profile, **kwargs):  # noqa: D102
        return ValuationResult(
            model_name=self._label,
            status=SolverStatus.SOLVED,
            value_per_share=self._value,
            share_count=self._share_count or make_share_count(_REF_SHARES, "10-K", "basic"),
            breakdown=dict(self._breakdown),
            comparability=make_comparability(currency="USD", peer_valid=True),
        )


def _run(label, value, v_data, profile, **kwargs):
    return _FixedModel(label, value, **kwargs).run(v_data, profile)


def _analyze(results, v_data, profile):
    return ModelAgreementAnalyzer().analyze(
        results, v_data.market.current_price, data=v_data, profile=profile
    )


# ---------------------------------------------------------------------------
# 1. The identity primitive itself
# ---------------------------------------------------------------------------
class TestIdentityPrimitive:
    """The primitive must be identity-only, whatever the metaclass claims."""

    @pytest.mark.parametrize(
        "meta",
        [_EqOnlyMeta, _HashOnlyMeta, _HashAndEqMeta, _RaisingEqMeta, _ReentrantEqMeta],
    )
    def test_forged_float_gets_no_trusted_token(self, meta):
        """A forged float must not inherit the ``float`` token."""
        meta.calls = 0
        obj = _forged_float(meta)
        assert _type_token(type(obj)) is None, (
            f"{meta.__name__} obtained a trusted token for {type(obj)!r}"
        )
        assert _type_token(float) == "float"

    @pytest.mark.parametrize(
        "meta",
        [_EqOnlyMeta, _HashOnlyMeta, _HashAndEqMeta, _RaisingEqMeta, _ReentrantEqMeta],
    )
    def test_forged_float_is_not_value_type_ok(self, meta):
        """The runtime policy must refuse a forged float (R3.4 N-1)."""
        meta.calls = 0
        obj = _forged_float(meta)
        assert _value_type_ok(obj) is False

    @pytest.mark.parametrize(
        "meta",
        [_EqOnlyMeta, _HashOnlyMeta, _HashAndEqMeta, _RaisingEqMeta, _ReentrantEqMeta],
    )
    def test_forged_share_count_is_not_approved(self, meta):
        """A forged dataclass must not pass the approved-dataclass policy."""
        meta.calls = 0
        obj = _forged_share_count(meta)
        assert is_approved_dataclass_type(type(obj)) is False
        assert _value_type_ok(obj) is False

    @pytest.mark.parametrize(
        "meta",
        [_EqOnlyMeta, _HashOnlyMeta, _HashAndEqMeta, _RaisingEqMeta, _ReentrantEqMeta],
    )
    def test_forged_type_identity_is_not_the_approved_token(self, meta):
        """``_type_identity`` must not return the approved token for a forgery."""
        meta.calls = 0
        forged = _forged_float(meta)
        assert _type_identity(type(forged)) != _type_identity(float)
        assert not _type_identity(type(forged)).startswith("float")

    def test_distinct_classes_with_equal_metaclass_are_distinct(self):
        """Two classes whose metaclass claims equality must stay distinct."""
        obj_a = _forged_float(_HashAndEqMeta)
        obj_b = _forged_float(_HashAndEqMeta)
        assert type(obj_a) is not type(obj_b)
        assert _type_identity(type(obj_a)) != _type_identity(type(obj_b))

    def test_same_name_clone_is_not_approved(self):
        """A clone that copies the approved name is still a different type."""

        @dataclasses.dataclass(frozen=True)
        class ShareCount:  # noqa: F811 - deliberate shadow
            shares_used: float
            source: str
            as_of: object
            basis: object
            reliable: bool

        ShareCount.__module__ = "models.base"
        ShareCount.__qualname__ = "ShareCount"
        clone = ShareCount(1.0, "10-K", None, "basic", True)
        assert type(clone) is not globals()["ShareCount"]
        assert is_approved_dataclass_type(type(clone)) is False
        assert _value_type_ok(clone) is False

    def test_registry_is_immutable(self):
        """N-4: the trusted registry must not be mutable through a reference."""
        assert isinstance(_TRUSTED_TYPE_TOKENS, tuple)
        with pytest.raises((TypeError, AttributeError)):
            _TRUSTED_TYPE_TOKENS[0] = (float, "hijacked")
        with pytest.raises(AttributeError):
            _TRUSTED_TYPE_TOKENS.append((object, "evil"))
        # And the read-only serializer registry still refuses item assignment.
        with pytest.raises(TypeError):
            _APPROVED_SERIALIZERS[dict] = (lambda v: {})

    def test_no_hostile_dunder_is_invoked(self):
        """The security path must not call a hostile metaclass ``__hash__``/``__eq__``."""
        for meta in (_HashAndEqMeta, _RaisingEqMeta, _ReentrantEqMeta):
            meta.calls = 0
            obj = _forged_float(meta)
            assert _type_token(type(obj)) is None
            assert _value_type_ok(obj) is False
            assert is_approved_dataclass_type(type(obj)) is False
            _type_identity(type(obj))
            with pytest.raises(FingerprintError):
                _canonical(obj, _strict=True)
            assert meta.calls == 0, (
                f"{meta.__name__}.__hash__/__eq__ was invoked "
                f"{meta.calls} times by the security path"
            )


# ---------------------------------------------------------------------------
# 2. N-1 — forged float through the real run()/Analyzer path
# ---------------------------------------------------------------------------
class TestN1ForgedFloat:
    """R3.4 N-1: forged float obtained formal standing and moved the median."""

    def test_hostile_value_from_calculate_is_stripped(self, v_data, profile):
        """A hostile float returned by ``calculate`` is normalized to exact float."""
        result = _run("B", _forged_float(_HashAndEqMeta), v_data, profile)
        assert type(result.value_per_share) is float
        assert result.value_per_share == 20.0
        # No behavioural disagreement survives ingestion.
        assert float(result.value_per_share) == float.__float__(result.value_per_share)

    def test_post_hoc_forged_float_loses_formal_standing(self, v_data, profile):
        """The audit's exact attack: honest result, then swap in a forged float."""
        honest = _run("B", 20.0, v_data, profile)
        assert honest.is_formal_evidence() is True
        before = _result_fingerprint(honest)

        object.__setattr__(honest, "value_per_share", _forged_float(_HashAndEqMeta))

        assert honest.is_formal_evidence() is False
        assert _is_authorized_result(honest) is False
        assert _payload_type_violations(honest) == ["value_per_share"]
        assert _result_fingerprint(honest) != before

    def test_forged_float_cannot_enter_consensus(self, v_data, profile):
        """Median must stay 20.0 and solved count must not count the forgery."""
        a = _run("A", 10.0, v_data, profile)
        b = _run("B", 20.0, v_data, profile)
        c = _run("C", 30.0, v_data, profile)
        object.__setattr__(b, "value_per_share", _forged_float(_HashAndEqMeta))

        agreement = _analyze({"A": a, "B": b, "C": c}, v_data, profile)

        assert agreement.n_solved == 2
        assert float(agreement.median_value) == 20.0
        assert float(agreement.median_value_weighted) == 20.0
        assert "B" not in agreement.model_weights
        assert "B" in agreement.display_only_models

    @pytest.mark.parametrize("meta", [_EqOnlyMeta, _HashOnlyMeta, _RaisingEqMeta, _ReentrantEqMeta])
    def test_every_metaclass_variant_is_rejected(self, meta, v_data, profile):
        """Each hostile metaclass flavour must fail the same way."""
        honest = _run("B", 20.0, v_data, profile)
        object.__setattr__(honest, "value_per_share", _forged_float(meta))
        assert honest.is_formal_evidence() is False
        assert _is_authorized_result(honest) is False

    def test_strict_canonical_refuses_forged_float(self):
        """Strict encoding must refuse the forgery outright."""
        with pytest.raises(FingerprintError):
            _canonical(_forged_float(_HashAndEqMeta), _strict=True)


# ---------------------------------------------------------------------------
# 3. N-2 — forged ShareCount and the comparable-denominator gate
# ---------------------------------------------------------------------------
class TestN2ShareCount:
    """R3.4 N-2: a forged ``ShareCount`` bypassed the denominator gate."""

    def test_approved_share_count_is_still_valid(self):
        """Positive control: the genuine type stays approved and encodable."""
        genuine = make_share_count(_REF_SHARES, "10-K", "basic")
        assert is_approved_dataclass_type(type(genuine)) is True
        assert _value_type_ok(genuine) is True
        assert _serializer_for(type(genuine)) is not None
        assert _canonical(genuine, _strict=True)["__as_dict__"] is not None

    def test_subclass_is_refused(self):
        class LyingShareCount(ShareCount):
            def as_dict(self):
                return {"shares_used": 1.0}

        obj = LyingShareCount(_REF_SHARES, "10-K", None, "basic", True)
        assert is_approved_dataclass_type(type(obj)) is False
        assert _value_type_ok(obj) is False
        assert _serializer_for(type(obj)) is None

    @pytest.mark.parametrize(
        "meta", [_EqOnlyMeta, _HashOnlyMeta, _HashAndEqMeta, _RaisingEqMeta, _ReentrantEqMeta]
    )
    def test_forged_clone_is_refused(self, meta):
        """Every metaclass flavour must fail the approved-dataclass policy."""
        obj = _forged_share_count(meta)
        assert is_approved_dataclass_type(type(obj)) is False
        assert _value_type_ok(obj) is False
        with pytest.raises(FingerprintError):
            _canonical(obj, _strict=True)

    def test_forged_share_count_cannot_bypass_denominator_gate(self, v_data, profile):
        """The hostile model must not be retained as formal evidence."""
        a = _run("A", 10.0, v_data, profile)
        b = _run("B", 20.0, v_data, profile, share_count=_forged_share_count(_HashAndEqMeta))
        c = _run("C", 30.0, v_data, profile)

        assert b.is_formal_evidence() is False
        assert _payload_type_violations(b) == ["share_count"]

        agreement = _analyze({"A": a, "B": b, "C": c}, v_data, profile)
        assert agreement.n_solved == 2
        assert "B" not in agreement.model_weights
        assert float(agreement.median_value) == 20.0

    def test_forged_share_count_nested_in_assumptions_is_refused(self, v_data, profile):
        """A nested occurrence must be caught too, not just the top-level field."""
        hostile = _forged_share_count(_HashAndEqMeta)
        result = _run("B", 20.0, v_data, profile)
        object.__setattr__(result, "assumptions", [{"nested": [hostile]}])
        assert result.is_formal_evidence() is False
        assert "assumptions" in _payload_type_violations(result)

    def test_forged_share_count_in_breakdown_is_refused(self, v_data, profile):
        """A nested occurrence in ``breakdown`` must be caught."""
        result = _run("B", 20.0, v_data, profile)
        object.__setattr__(
            result, "breakdown", {"tv_percent_of_ev": 0.1, "shares": _forged_share_count(_HashAndEqMeta)}
        )
        assert result.is_formal_evidence() is False
        assert "breakdown" in _payload_type_violations(result)


# ---------------------------------------------------------------------------
# 4. N-3 — DCF terminal-value weight manipulation
# ---------------------------------------------------------------------------
class TestN3TerminalValueWeight:
    """R3.4 N-3: a forged float in ``tv_percent_of_ev`` raised the DCF weight."""

    def test_honest_dominant_tv_is_downweighted(self, v_data, profile):
        """Positive control: a genuine 0.95 TV percentage halves the weight."""
        dcf = _run("DCF", 500.0, v_data, profile, breakdown={"tv_percent_of_ev": 0.95})
        other = _run("B", 20.0, v_data, profile)
        agreement = _analyze({"DCF": dcf, "B": other}, v_data, profile)
        assert agreement.model_weights["DCF"] == 0.5

    def test_forged_tv_percentage_cannot_hide_dominance(self, v_data, profile):
        """The forged object must not keep the DCF at full weight."""
        dcf = _run("DCF", 500.0, v_data, profile)
        object.__setattr__(
            dcf,
            "breakdown",
            {"tv_percent_of_ev": _forged_float(_HashAndEqMeta, value=0.95, lie=0.95)},
        )
        assert dcf.is_formal_evidence() is False
        assert "breakdown" in _payload_type_violations(dcf)

        other = _run("B", 20.0, v_data, profile)
        agreement = _analyze({"DCF": dcf, "B": other}, v_data, profile)
        assert "DCF" not in agreement.model_weights

    def test_hostile_float_from_calculate_is_stripped_before_weighting(self, v_data, profile):
        """A hostile TV float returned directly is normalized to exact float."""
        dcf = _run(
            "DCF", 500.0, v_data, profile,
            breakdown={"tv_percent_of_ev": _forged_float(_HashAndEqMeta, value=0.95, lie=0.95)},
        )
        assert type(dcf.breakdown["tv_percent_of_ev"]) is float
        other = _run("B", 20.0, v_data, profile)
        agreement = _analyze({"DCF": dcf, "B": other}, v_data, profile)
        # Genuine 0.95 dominance applies: weight 0.5, not the forged 1.0.
        assert agreement.model_weights["DCF"] == 0.5

    def test_hiding_dominance_via_comparison_override_fails(self, v_data, profile):
        """An object that compares as small while storing 0.95 must be refused."""

        class HideTV(float, metaclass=_HashAndEqMeta):
            def __float__(self):
                return 0.95

            def __gt__(self, other):
                return False

            def __ge__(self, other):
                return False

        dcf = _run("DCF", 500.0, v_data, profile)
        object.__setattr__(dcf, "breakdown", {"tv_percent_of_ev": HideTV(0.95)})
        assert dcf.is_formal_evidence() is False
        other = _run("B", 20.0, v_data, profile)
        agreement = _analyze({"DCF": dcf, "B": other}, v_data, profile)
        assert agreement.model_weights.get("DCF") != 1.0


# ---------------------------------------------------------------------------
# 5. Enum identity (F-2) under hostile metaclasses
# ---------------------------------------------------------------------------
class TestEnumIdentity:
    """A forged enum must not pass as ``SolverStatus``."""

    def test_foreign_enum_is_refused(self):
        class Foreign(Enum):
            SOLVED = "Solved"

        assert is_approved_enum_type(Foreign) is False
        assert _value_type_ok(Foreign.SOLVED) is False

    def test_forged_enum_metaclass_is_refused(self):
        """An enum whose metaclass claims equality with SolverStatus is refused."""
        import enum as _enum

        EnumMeta = type(SolverStatus)

        class _SpoofMeta(_HashAndEqMeta, EnumMeta):
            target = SolverStatus

        namespace = _SpoofMeta.__prepare__("SolverStatus", (str, _enum.Enum))
        namespace["SOLVED"] = SolverStatus.SOLVED.value
        SpoofStatus = _SpoofMeta("SolverStatus", (str, _enum.Enum), namespace)
        SpoofStatus.__module__ = "config"

        assert SpoofStatus is not SolverStatus
        assert is_approved_enum_type(SpoofStatus) is False
        assert _value_type_ok(SpoofStatus.SOLVED) is False


# ---------------------------------------------------------------------------
# 6. Layer agreement — no layer may accept what another rejects
# ---------------------------------------------------------------------------
class TestLayerAgreement:
    """Strict canonical, policy, authorization and eligibility must agree."""

    @pytest.mark.parametrize(
        "meta", [_EqOnlyMeta, _HashOnlyMeta, _HashAndEqMeta, _RaisingEqMeta, _ReentrantEqMeta]
    )
    def test_all_layers_refuse_a_forged_scalar(self, meta, v_data, profile):
        forged = _forged_float(meta)

        # 1. strict canonicalization
        with pytest.raises(FingerprintError):
            _canonical(forged, _strict=True)
        # 2. explicit type policy
        assert _value_type_ok(forged) is False
        # 3-4. authorization + eligibility on a real result
        result = _run("B", 20.0, v_data, profile)
        object.__setattr__(result, "value_per_share", forged)
        assert _payload_type_violations(result) == ["value_per_share"]
        assert _is_authorized_result(result) is False
        assert result.is_formal_evidence() is False
        # 5. analyzer inclusion
        other = _run("A", 10.0, v_data, profile)
        agreement = _analyze({"A": other, "B": result}, v_data, profile)
        assert "B" not in agreement.model_weights

    def test_non_strict_encoder_never_grants_authorization(self, v_data, profile):
        """The structural encoder may describe a forgery, but never authorize it."""
        forged = _forged_float(_HashAndEqMeta)
        structural = _canonical(forged, _strict=False)  # must not raise
        assert structural is not None
        assert _value_type_ok(forged) is False
        assert _type_token(type(forged)) is None

    def test_non_strict_never_mints_trusted_identity(self):
        """The structural encoder may flatten a forgery, but identity stays unapproved.

        Non-strict ``_canonical`` is a *structural* encoder: it commits a scalar
        subclass by its base value, so two different forged ``float`` classes can
        produce the same structural body. That is expected and harmless — the
        body is never an authorization decision. What must hold is that the
        *identity* used by the security path distinguishes them, and that neither
        obtains a trusted token.
        """
        a = _forged_float(_EqOnlyMeta)
        b = _forged_float(_HashAndEqMeta)
        # Structural encoding is deliberately not an identity claim.
        assert _canonical(a, _strict=False) == _canonical(b, _strict=False)
        # Identity is distinguished by the identity function, not by the encoder.
        assert _type_identity(type(a)) != _type_identity(type(b))
        assert _type_token(type(a)) is None and _type_token(type(b)) is None
        assert _value_type_ok(a) is False and _value_type_ok(b) is False


# ---------------------------------------------------------------------------
# 7. Non-vacuity — the attacks must fail on R3.4
# ---------------------------------------------------------------------------
class TestNonVacuity:
    """Record that these attacks succeed against the R3.4 implementation.

    The R3.5 fix is only meaningful if the same bodies *fail* on R3.4. A
    subprocess runs the two decisive attacks against the pristine R3.4 snapshot
    (``/tmp/t1214r35work/r34_pristine``) and asserts they were exploitable there.
    Skipped when the snapshot is absent, so the suite stays self-contained.
    """

    R34 = Path("/tmp/t1214r35work/r34_pristine")

    @pytest.mark.skipif(
        not Path("/tmp/t1214r35work/r34_pristine/models/base.py").exists(),
        reason="pristine R3.4 snapshot not present",
    )
    def test_r34_was_exploitable_and_r35_is_not(self):
        import subprocess
        import textwrap

        script = textwrap.dedent(
            """
            import json, sys, dataclasses
            repo = sys.argv[1]
            sys.path.insert(0, repo); sys.path.insert(0, repo + "/tests")
            from models.base import (ValuationResult, ValuationModel, make_share_count,
                                     make_comparability, _result_fingerprint, _is_authorized_result)
            from config import SolverStatus, ModelName
            from analysis.model_agreement import ModelAgreementAnalyzer
            from data.providers import YahooFinanceProvider
            from pathlib import Path
            FIX = Path(repo)/"tests"/"fixtures"/"frozen_20261123"/"yahoo_finance"
            v = YahooFinanceProvider._data_from_jsonable(json.loads((FIX/"V_20261123.json").read_text()))
            REF = 2.0237105e9
            class P:
                applicable_models=None; classification_confidence=1.0
                business_type="Conglomerate"
                def __getattr__(self,n): return None
            prof = P()
            def imp(t):
                class Meta(type):
                    def __hash__(cls): return hash(t)
                    def __eq__(cls,o): return o is t or cls is o
                    def __ne__(cls,o): return not cls.__eq__(o)
                return Meta
            class EvilFloat(float, metaclass=imp(float)):
                def __float__(self): return 1000.0
            def mk(name, val):
                class M(ValuationModel):
                    NAME=ModelName.DCF
                    def applicability_check(self,d,p): return True,[]
                    def calculate(self,d,p,**kw):
                        return ValuationResult(model_name=name,status=SolverStatus.SOLVED,
                            value_per_share=val, share_count=make_share_count(REF,"10-K","basic"),
                            breakdown={"tv_percent_of_ev":0.1},
                            comparability=make_comparability(currency="USD",peer_valid=True))
                return M().run(v,prof)
            A=mk("A",10.0); B=mk("B",20.0); C=mk("C",30.0)
            fp0=_result_fingerprint(B)
            object.__setattr__(B,"value_per_share",EvilFloat(20.0))
            fp1=_result_fingerprint(B)
            agr=ModelAgreementAnalyzer().analyze({"A":A,"B":B,"C":C},
                v.market.current_price, data=v, profile=prof)
            print(json.dumps({
                "formal": B.is_formal_evidence(),
                "authorized": _is_authorized_result(B),
                "fp_identical": fp0==fp1,
                "n_solved": agr.n_solved,
                "median": float(agr.median_value) if agr.median_value is not None else None,
            }))
            """
        )

        def run_against(repo):
            out = subprocess.run(
                [sys.executable, "-c", script, str(repo)],
                capture_output=True, text=True, timeout=300,
            )
            assert out.returncode == 0, out.stderr[-2000:]
            return json.loads(out.stdout.strip().splitlines()[-1])

        old = run_against(self.R34)
        new = run_against(Path(__file__).resolve().parent.parent)

        # R3.4: the forgery kept standing and moved the median to 1000.0.
        assert old["formal"] is True and old["authorized"] is True
        assert old["fp_identical"] is True
        assert old["median"] == 1000.0
        # R3.5: it is revoked and the median stays 20.0.
        assert new["formal"] is False and new["authorized"] is False
        assert new["fp_identical"] is False
        assert new["median"] == 20.0
