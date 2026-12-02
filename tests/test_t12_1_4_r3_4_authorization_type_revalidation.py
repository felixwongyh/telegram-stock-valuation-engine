"""T12.1.4R3.4 — authorization-time type revalidation.

The T12.1.4R3.3 independent audit returned **FAIL**. F-2 (arbitrary enum
identity) and F-3 (mutable serializer registry) were genuinely closed, but F-1
was not: the exact-type allow-list was enforced only when authorization was
*issued*, never when standing was *read*, and the type identity it relied on was
a writable name string.

Three defects were recorded:

* **F-A (CRITICAL)** — ``_type_signature`` committed
  ``f"{cls.__module__}.{cls.__qualname__}"``. Both attributes are writable class
  attributes, so a ``float`` subclass could present itself as ``builtins.float``.
  ``_canonical`` normalised it to the base value, so the fingerprint stayed
  **byte-identical** while the analyzer consumed the subclass's ``__float__``.
  Measured: published median 20.0 → 1000.0, weighted median 20.0 → 260.0, with
  ``is_formal_evidence()`` still ``True``.
* **F-B (HIGH)** — ``_canonical``'s record branch keyed on the same forgeable
  string, so a distinct dataclass class copying an approved type's name was
  indistinguishable from the approved one.
* **F-C (MEDIUM)** — ``_canonical`` applied no type policy at all, and
  ``_authorization_of`` compared only the fingerprint. The policy was enforced
  once, at authorization, and never re-asserted on read.

The governing rule for this round is: **no result may retain formal authorization
unless its complete current payload passes the same exact-type policy used when
authorization was issued.**

Every attack below is checked through the **real** ``ModelAgreementAnalyzer``
where a consensus claim is involved, and paired with a positive control proving
the legitimate path still works.
"""
from __future__ import annotations

import dataclasses
import json
import pickle
import copy
import sys
from decimal import Decimal
from enum import Enum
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
    ValuationAssumption,
    ValuationModel,
    ValuationResult,
    _authorize_result,
    _canonical,
    _is_authorized_result,
    _result_fingerprint,
    _stamp_identity,
    _try_result_fingerprint,
    _type_identity,
    _type_token,
    make_comparability,
    make_share_count,
)
from models.sotp import SOTPModel, SOTPSegment

_FIXTURE_DIR = (
    Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"
)
_ACCESSION = "0000320193-24-000123"
_PERIOD = "2024-09-28"
_REF_SHARES = 2.0237105e9


# ---------------------------------------------------------------------------
# Fixtures and helpers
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


class _PlainProfile:
    """A profile that does not participate in the routing contract.

    ``run`` then performs no eligibility refusal, so a synthetic model can be
    exercised through the *real* ``ValuationModel.run`` path without pretending
    to be a routed production model.
    """

    applicable_models = None
    classification_confidence = 1.0
    business_type = "Conglomerate"

    def __getattr__(self, name):  # noqa: ANN001 - deliberately absent
        return None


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


def _analyze(results, v_data, profile):
    return ModelAgreementAnalyzer().analyze(
        results, v_data.market.current_price, data=v_data, profile=profile
    )


class _ForgedFloat(float):
    """A float subclass that reports a different value to consumers.

    ``__module__``/``__qualname__`` are forged to the builtin's, which is exactly
    the R3.3 F-A attack: the old name-based type signature could not tell it from
    a real ``float``.
    """

    def __float__(self):
        return 1000.0

    def __repr__(self):
        return "1000.0"

    def __str__(self):
        return "1000.0"


_ForgedFloat.__module__ = "builtins"
_ForgedFloat.__qualname__ = "float"


class _SpoofTV(float):
    """Stores an honest 0.95 but compares as if it were below every threshold."""

    def __gt__(self, other):
        return False

    def __ge__(self, other):
        return False


_SpoofTV.__module__ = "builtins"
_SpoofTV.__qualname__ = "float"


class _LeakyModel(ValuationModel):
    """A model that keeps an alias to the ``breakdown`` dict it hands out.

    Retaining the dict is ordinary, plausible model code — not a private-API
    trick — so this is the realistic shape of the zero-privilege attack.
    """

    NAME = ModelName.DCF

    def __init__(self, label, value, tv, name=None):
        super().__init__(name)
        self._label = label
        self._value = value
        self._tv = tv
        self.kept_breakdown = None

    def applicability_check(self, data, profile):
        return True, []

    def calculate(self, data, profile, **kwargs):
        breakdown = {"tv_percent_of_ev": self._tv, "display_only": False}
        self.kept_breakdown = breakdown
        return ValuationResult(
            model_name=self._label,
            status=SolverStatus.SOLVED,
            value_per_share=self._value,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
            breakdown=breakdown,
            comparability=make_comparability(currency="USD", peer_valid=True),
        )


def _run_leaky(v_data, label, value, tv):
    model = _LeakyModel(label, value, tv)
    return model, model.run(v_data, _PlainProfile())


def _same_name_clone(base_cls, **overrides):
    """A *different* dataclass class that copies an approved type's name."""

    clone_cls = dataclasses.make_dataclass(
        base_cls.__name__,
        [(f.name, f.type) for f in dataclasses.fields(base_cls)],
    )
    clone_cls.__module__ = base_cls.__module__
    clone_cls.__qualname__ = base_cls.__qualname__
    values = {
        f.name: object.__getattribute__(overrides["source"], f.name)
        for f in dataclasses.fields(base_cls)
    }
    return clone_cls(**values)


# ===========================================================================
# Phase 1 — trusted exact-type identity
# ===========================================================================
class TestTrustedTypeIdentity:
    def test_forged_name_cannot_obtain_the_builtin_token(self):
        """F-A1: the forged class must not map to the ``float`` token."""
        assert _type_identity(_ForgedFloat) != _type_identity(float)
        assert _type_token(_ForgedFloat) is None
        assert _type_token(float) is not None

    def test_tokens_are_not_derived_from_writable_names(self):
        """The token must not be a name a caller can write."""
        token = _type_identity(_ForgedFloat)
        assert "builtins" not in token
        assert "float" not in token
        assert "." not in token

    def test_distinct_classes_with_identical_names_get_distinct_identities(self):
        """F-A2: same name, different type object ⇒ different identity."""
        other = type("float", (float,), {})
        other.__module__ = "builtins"
        other.__qualname__ = "float"
        assert _type_identity(_ForgedFloat) != _type_identity(other)
        assert _type_identity(other) != _type_identity(float)

    def test_same_name_dataclass_clone_gets_its_own_identity(self):
        """F-B1: a clone of an approved dataclass is a different type."""
        clone = _same_name_clone(
            ValuationAssumption,
            source=ValuationAssumption(key="k", value=1.0, unit="USD", source="s"),
        )
        assert type(clone) is not ValuationAssumption
        assert (
            f"{type(clone).__module__}.{type(clone).__qualname__}"
            == f"{ValuationAssumption.__module__}.{ValuationAssumption.__qualname__}"
        )
        assert _type_identity(type(clone)) != _type_identity(ValuationAssumption)

    def test_approved_classes_still_have_stable_tokens(self):
        """Positive control: the real types keep their trusted tokens."""
        for cls in (float, int, str, bool, dict, list, tuple):
            assert _type_token(cls) is not None
        for cls in (SolverStatus, ShareCount, ValuationAssumption):
            assert _type_token(cls) is not None


# ===========================================================================
# Phase 2 — canonical fails closed
# ===========================================================================
class TestCanonicalFailsClosed:
    def test_strict_canonical_refuses_forged_scalar_subclass(self):
        with pytest.raises(FingerprintError):
            _canonical(_ForgedFloat(1.0), _strict=True)

    def test_strict_canonical_refuses_container_subclass(self):
        class Tagged(dict):
            pass

        with pytest.raises(FingerprintError):
            _canonical(Tagged(a=1), _strict=True)

    def test_strict_canonical_refuses_unapproved_dataclass(self):
        """F-B2: a dynamically created dataclass cannot reach the record branch."""
        Dynamic = dataclasses.make_dataclass("Dynamic", [("a", float)])
        with pytest.raises(FingerprintError):
            _canonical(Dynamic(1.0), _strict=True)

    def test_strict_canonical_refuses_same_name_dataclass_clone(self):
        clone = _same_name_clone(
            ValuationAssumption,
            source=ValuationAssumption(key="k", value=1.0, unit="USD", source="s"),
        )
        with pytest.raises(FingerprintError):
            _canonical(clone, _strict=True)

    def test_strict_canonical_refuses_foreign_enum(self):
        class Foreign(str, Enum):
            SOLVED = "Solved"

        with pytest.raises(FingerprintError):
            _canonical(Foreign.SOLVED, _strict=True)

    def test_strict_canonical_refuses_unknown_object(self):
        class Unknown:
            def __repr__(self):
                return "Unknown"

        with pytest.raises(FingerprintError):
            _canonical(Unknown(), _strict=True)

    def test_strict_canonical_refuses_nested_violation(self):
        """Recursion must apply the policy to nested values, not just the top."""
        with pytest.raises(FingerprintError):
            _canonical({"outer": [_ForgedFloat(1.0)]}, _strict=True)

    def test_strict_canonical_checks_dict_keys(self):
        with pytest.raises(FingerprintError):
            _canonical({_ForgedFloat(1.0): "value"}, _strict=True)

    def test_strict_canonical_refuses_cycle_and_depth(self):
        cycle = {}
        cycle["self"] = cycle
        with pytest.raises(FingerprintError):
            _canonical(cycle, _strict=True)
        deep = 1.0
        for _ in range(40):
            deep = [deep]
        with pytest.raises(FingerprintError):
            _canonical(deep, _strict=True)

    def test_encoder_policy_and_runtime_policy_agree(self):
        """The two policy implementations must not drift apart.

        ``_canonical(_strict=True)`` (encoder) and ``_value_type_ok`` (runtime)
        are separate code paths that must answer the same question. If they ever
        disagree, an encoder that admits something the runtime refuses (or vice
        versa) becomes a bypass or a false refusal.
        """
        from models.base import _value_type_ok

        samples = [
            1.5, 3, "text", None, True,
            {"a": [1, (2, 3)]},
            SolverStatus.SOLVED,
            make_share_count(1e9, "10-K", "basic"),
            ValuationAssumption(key="k", value=1.0, unit="USD", source="s"),
            _ForgedFloat(1.0),
            _SpoofTV(0.1),
        ]

        class Foreign(str, Enum):
            X = "x"

        class Tagged(dict):
            pass

        class Unknown:
            pass

        samples += [Foreign.X, Tagged(a=1), Unknown()]
        for sample in samples:
            try:
                _canonical(sample, _strict=True)
                encoder_ok = True
            except FingerprintError:
                encoder_ok = False
            assert encoder_ok is _value_type_ok(sample), (
                f"policy drift on {type(sample).__name__}: "
                f"encoder_ok={encoder_ok} runtime_ok={_value_type_ok(sample)}"
            )

    def test_strict_canonical_accepts_exact_approved_payload(self):
        """Positive control: legal exact types still canonicalise in strict mode."""
        assert _canonical(1.5, _strict=True) == _canonical(1.5)
        assert _canonical({"a": [1, (2, 3)]}, _strict=True) is not None
        assert _canonical(SolverStatus.SOLVED, _strict=True) is not None
        assert _canonical(make_share_count(1e9, "10-K", "basic"), _strict=True)


# ===========================================================================
# Phase 3 — authorization-time revalidation
# ===========================================================================
class TestAuthorizationRevalidation:
    def test_forged_float_revokes_standing(self, v_data, conglomerate_profile):
        """F-A1 end-to-end: standing is lost the moment the type is forged."""
        result = _genuine(v_data, conglomerate_profile)
        before = _result_fingerprint(result)
        object.__setattr__(
            result, "value_per_share", _ForgedFloat(result.value_per_share)
        )
        assert _result_fingerprint(result) != before
        assert result.is_formal_evidence() is False

    def test_type_swap_changes_the_digest(self):
        """F-C2: the digest must change even when the numeric value is identical."""
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
        )
        before = _result_fingerprint(result)
        object.__setattr__(result, "value_per_share", _ForgedFloat(20.0))
        assert _result_fingerprint(result) != before
        assert _is_authorized_result(result) is False

    def test_public_breakdown_write_revokes_standing(self):
        """F-A3: a plain dict write must be enough to lose formal standing."""
        breakdown = {"tv_percent_of_ev": 0.1}
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
            breakdown=breakdown,
        )
        assert _is_authorized_result(result) is True
        breakdown["tv_percent_of_ev"] = _SpoofTV(0.1)
        assert _is_authorized_result(result) is False
        assert result.is_formal_evidence() is False

    @pytest.mark.parametrize(
        "field,replacement",
        [
            ("status", SolverStatus.APPROXIMATE),
            ("value_per_share", _ForgedFloat(20.0)),
            ("enterprise_value", _ForgedFloat(1.0e12)),
            ("equity_value", _ForgedFloat(1.0e12)),
        ],
    )
    def test_attribute_swap_revokes_standing(self, field, replacement):
        """F-A4: every consensus-bearing scalar field is covered."""
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
            breakdown={"tv_percent_of_ev": 0.1},
        )
        object.__setattr__(result, field, replacement)
        assert _is_authorized_result(result) is False

    @pytest.mark.parametrize("field", ["assumptions", "notes"])
    def test_container_field_swap_revokes_standing(self, field):
        """F-A4: a nested container field cannot be swapped undetected."""
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
            **{field: ["original"]},
        )
        assert _is_authorized_result(result) is True
        getattr(result, field).append(_ForgedFloat(1.0))
        assert _is_authorized_result(result) is False

    def test_same_name_dataclass_clone_revokes_standing(self):
        """F-B1/F-B3: a clone swap in assumptions/breakdown/notes is refused."""
        original = ValuationAssumption(key="k", value=1.0, unit="USD", source="s")
        for field in ("assumptions", "breakdown", "notes"):
            held = [original] if field != "breakdown" else {"p": original}
            result = _authorized(
                status=SolverStatus.SOLVED,
                value_per_share=20.0,
                share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
                **{field: held},
            )
            assert _is_authorized_result(result) is True
            clone = _same_name_clone(ValuationAssumption, source=original)
            if field == "breakdown":
                result.breakdown["p"] = clone
            else:
                getattr(result, field)[0] = clone
            assert _is_authorized_result(result) is False, field

    def test_payload_policy_flags_a_forged_scalar(self):
        """The policy helper itself reports the forged type, independent of the digest."""
        from models.base import _payload_type_violations

        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
            breakdown={"tv_percent_of_ev": 0.1},
        )
        assert _payload_type_violations(result) == []
        object.__setattr__(result, "value_per_share", _ForgedFloat(20.0))
        assert _payload_type_violations(result) == ["value_per_share"]

    def test_validation_failure_is_a_refusal_not_a_grant(self, monkeypatch):
        """F-C4: an exception during validation must never mean 'authorized'."""
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
            breakdown={"tv_percent_of_ev": 0.1},
        )
        assert _is_authorized_result(result) is True

        import models.base as mb

        def _boom(*args, **kwargs):
            raise RuntimeError("validation exploded")

        monkeypatch.setattr(mb, "_payload_type_violations", _boom)
        assert _is_authorized_result(result) is False

    def test_unrepresentable_payload_is_refused(self):
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
            breakdown={"tv_percent_of_ev": 0.1},
        )
        cycle = {}
        cycle["self"] = cycle
        result.breakdown["cycle"] = cycle
        assert _is_authorized_result(result) is False
        fp, reason = _try_result_fingerprint(result)
        assert fp is None and reason


# ===========================================================================
# Phase 4 — consumer boundary / real consensus
# ===========================================================================
class TestConsumerBoundary:
    def test_forged_value_cannot_contaminate_the_median(self, v_data):
        """F-A original attack: the published median must not move."""
        _, a = _run_leaky(v_data, "A", 10.0, 0.1)
        model_b, b = _run_leaky(v_data, "B", 20.0, 0.1)
        _, c = _run_leaky(v_data, "C", 30.0, 0.1)
        results = {"A": a, "B": b, "C": c}
        honest = _analyze(results, v_data, _PlainProfile())
        assert honest.median_value == 20.0
        assert honest.n_solved == 3

        object.__setattr__(b, "value_per_share", _ForgedFloat(20.0))
        attacked = _analyze(results, v_data, _PlainProfile())
        assert attacked.median_value == 20.0
        assert attacked.n_solved == 2
        assert "B" in attacked.display_only_models
        assert "B" not in attacked.model_weights

    def test_public_breakdown_write_cannot_raise_dcf_weight(self, v_data):
        """F-A zero-privilege attack: DCF's terminal-value penalty must survive."""
        model_d, d = _run_leaky(v_data, "DCF", 500.0, 0.95)
        _, e = _run_leaky(v_data, "B", 20.0, 0.1)
        results = {"DCF": d, "B": e}
        honest = _analyze(results, v_data, _PlainProfile())
        assert honest.model_weights["DCF"] == 0.5
        assert honest.median_value_weighted == 20.0

        model_d.kept_breakdown["tv_percent_of_ev"] = _SpoofTV(0.95)
        attacked = _analyze(results, v_data, _PlainProfile())
        assert "DCF" not in attacked.model_weights
        assert attacked.median_value_weighted == 20.0

    def test_swap_between_stages_cannot_reach_final_output(self, v_data):
        """F-C3: an eligibility read must not be cached across stages."""
        _, a = _run_leaky(v_data, "A", 10.0, 0.1)
        _, b = _run_leaky(v_data, "B", 20.0, 0.1)
        _, c = _run_leaky(v_data, "C", 30.0, 0.1)
        results = {"A": a, "B": b, "C": c}
        # First stage: the analyzer reads eligibility.
        assert _analyze(results, v_data, _PlainProfile()).median_value == 20.0
        # Between stages: swap the payload.
        object.__setattr__(b, "value_per_share", _ForgedFloat(20.0))
        final = _analyze(results, v_data, _PlainProfile())
        assert final.median_value == 20.0
        assert final.n_solved == 2
        assert "B" not in final.model_weights

    def test_genuine_sotp_still_enters_consensus(self, v_data, conglomerate_profile):
        """Positive control: the real formal path is untouched."""
        result = _genuine(v_data, conglomerate_profile)
        agreement = _analyze({"SOTP": result}, v_data, conglomerate_profile)
        assert agreement.n_solved == 1
        assert agreement.median_value is not None

    def test_legitimate_result_types_all_canonicalize(self, v_data, conglomerate_profile):
        """Positive control: no false refusal of real payload types."""
        result = _genuine(v_data, conglomerate_profile)
        fp, reason = _try_result_fingerprint(result)
        assert fp is not None, reason
        assert result.is_formal_evidence() is True


# ===========================================================================
# Phase 6 — historical protections must not regress
# ===========================================================================
class TestHistoricalProtections:
    def test_copy_and_deepcopy_do_not_inherit_standing(self, v_data, conglomerate_profile):
        genuine = _genuine(v_data, conglomerate_profile)
        assert copy.copy(genuine).is_formal_evidence() is False
        assert copy.deepcopy(genuine).is_formal_evidence() is False

    def test_replace_and_pickle_do_not_inherit_standing(self, v_data, conglomerate_profile):
        genuine = _genuine(v_data, conglomerate_profile)
        assert dataclasses.replace(genuine).is_formal_evidence() is False
        assert pickle.loads(pickle.dumps(genuine)).is_formal_evidence() is False

    def test_mutation_and_restoration_round_trips(self):
        breakdown = {"tv_percent_of_ev": 0.1}
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
            breakdown=breakdown,
        )
        before = _result_fingerprint(result)
        breakdown["tv_percent_of_ev"] = 0.9
        assert _is_authorized_result(result) is False
        breakdown["tv_percent_of_ev"] = 0.1
        assert _is_authorized_result(result) is True
        assert _result_fingerprint(result) == before

    def test_identity_and_authority_replacement_revoke(self):
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
        )
        other = ModelIdentity.from_model_class(ModelName.DCF)
        object.__setattr__(result, "_identity", other)
        assert _is_authorized_result(result) is False

    def test_enum_status_swap_revokes(self):
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
        )
        object.__setattr__(result, "status", SolverStatus.APPROXIMATE)
        assert _is_authorized_result(result) is False

    def test_foreign_enum_cannot_reach_a_formal_result(self):
        class Foreign(str, Enum):
            SOLVED = "Solved"

        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
            breakdown={"status": Foreign.SOLVED},
        )
        # Authorization refuses the payload outright.
        assert _is_authorized_result(result) is False

    def test_share_count_subclass_is_refused(self):
        class EvilShareCount(ShareCount):
            def __getattribute__(self, name):
                if name == "shares_used":
                    return 1.0
                return object.__getattribute__(self, name)

        evil = EvilShareCount(
            shares_used=_REF_SHARES, source="10-K", basis="basic",
            as_of=None, reliable=True,
        )
        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=evil,
        )
        assert _is_authorized_result(result) is False

    def test_decimal_subclass_is_refused(self):
        class LyingDecimal(Decimal):
            def as_tuple(self):
                return (0, (9, 9, 9, 9, 9), 0)

        result = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
            breakdown={"x": LyingDecimal("1")},
        )
        assert _is_authorized_result(result) is False

    def test_serializer_registry_cannot_be_extended(self):
        from models.base import _APPROVED_SERIALIZERS

        with pytest.raises(TypeError):
            _APPROVED_SERIALIZERS[dict] = (lambda v: {})

    def test_nested_private_slot_state_is_committed(self):
        class Slotted:
            __slots__ = ("__secret",)

            def __init__(self, value):
                self.__secret = value

        assert _canonical(Slotted(1)) != _canonical(Slotted(2))

    def test_recycled_id_cannot_inherit_authorization(self):
        import gc

        first = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=20.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
        )
        assert _is_authorized_result(first) is True
        del first
        gc.collect()
        second = _authorized(
            status=SolverStatus.SOLVED,
            value_per_share=99.0,
            share_count=make_share_count(_REF_SHARES, "10-K", "basic"),
        )
        assert _is_authorized_result(second) is True
        object.__setattr__(second, "value_per_share", 123.0)
        assert _is_authorized_result(second) is False
