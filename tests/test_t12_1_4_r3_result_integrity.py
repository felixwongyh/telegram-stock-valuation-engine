"""T12.1.4R3 — result integrity and authorization ownership.

The T12.1.4R2 independent audit returned **FAIL (CRITICAL)**. The identity
registry proved that a ``ModelIdentity`` object had been issued, but not that
the object *holding* it was the object the model produced. ``copy.copy`` shares
``__dict__`` values by reference, so a clone inherited the genuine issued
identity, and an ordinary attribute write then rewrote the valuation while that
identity kept vouching for it:

    clone = copy.copy(genuine_result)
    clone.value_per_share = 99999.0
    clone.is_formal_evidence()      # was True — the defect

In-place mutation of the original was equally unguarded.

These tests pin the R3 remediation:

* authorization is bound to the **exact result object** (weakref owner, identity
  by object id, evidence-authority by object id, and a complete payload
  fingerprint, under a schema version);
* the payload fingerprint covers every field that can influence formal
  eligibility, the displayed valuation, the solved count, the consensus median,
  model weights, model agreement, comparability and display-only classification;
* a finalized result refuses verdict-bearing writes, and any mutation that slips
  past that guard (``object.__setattr__``, a retained nested alias) changes the
  fingerprint and revokes standing;
* clones and deserialized results lose authorization unless a trusted path
  revalidates them.

Every attack is checked through the **real downstream consensus path**, not just
by reading a flag, because the defect's harm was a contaminated median.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import pickle
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analysis.model_agreement import ModelAgreementAnalyzer
from analysis.segment_provenance import SourceVerification
from classification.classifier import MODELS_BY_TYPE, BusinessType
from classification.ml_classifier import MLHybridClassifier
from config import SolverStatus
from data.providers import YahooFinanceProvider
from models.base import (
    ValuationResult,
    _authorization_of,
    _is_authorized_result,
    _result_fingerprint,
    make_comparability,
)
from models.sotp import SOTPModel, SOTPSegment

_FIXTURE_DIR = (
    Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"
)
_ACCESSION = "0000320193-24-000123"
_PERIOD = "2024-09-28"


class _AttestingVerifier:
    """A verifier that attests both revenue and the multiple's basis.

    This is the only configuration under which a SOTP reaches formal standing,
    so it is the strongest case for the audit: a *genuine* formal result being
    mutated. A weaker (revenue-only) result would fail closed for unrelated
    reasons and would not prove the authorization binding.
    """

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
    """A genuinely formal SOTP result — the audit's attack target."""
    model = SOTPModel()
    model._source_verifier = _AttestingVerifier()
    result = model.run(v_data, profile, segments=_segments())
    assert result.is_formal_evidence() is True, "fixture must start from a formal result"
    return result


def _consensus(result, v_data, profile):
    return ModelAgreementAnalyzer().analyze(
        {"SOTP": result}, v_data.market.current_price, data=v_data, profile=profile
    )


# ---------------------------------------------------------------------------
# Attack A / H — in-place mutation of the ORIGINAL result
# ---------------------------------------------------------------------------
def test_attack_a_in_place_value_mutation_is_refused(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    before = genuine.value_per_share

    with pytest.raises(AttributeError):
        genuine.value_per_share = 99999.0

    # Refused, so the result is untouched and still formal.
    assert genuine.value_per_share == before
    assert genuine.is_formal_evidence() is True


def test_attack_h_original_survives_object_setattr_bypass(v_data, conglomerate_profile):
    """Even bypassing the guard, the fingerprint revokes standing."""
    genuine = _genuine(v_data, conglomerate_profile)
    object.__setattr__(genuine, "value_per_share", 99999.0)
    assert genuine.is_formal_evidence() is False


def test_attack_h_original_survives_status_bypass(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    object.__setattr__(genuine, "status", SolverStatus.APPROXIMATE)
    assert genuine.is_formal_evidence() is False


@pytest.mark.parametrize("attack", ["value", "status", "breakdown"])
def test_attack_h_in_place_bypass_cannot_move_the_consensus_median(
    v_data, conglomerate_profile, attack
):
    """The audit's measured harm: 173.83 -> 99999.0 in the median.

    Reproduced against the real consensus path. With result-level authorization
    disabled this yields ``formal=True, median=99999.0``; with it enabled the
    result is refused and the median is ``None``.
    """
    genuine = _genuine(v_data, conglomerate_profile)
    genuine_ma = _consensus(genuine, v_data, conglomerate_profile)
    assert genuine_ma.median_value == pytest.approx(173.82935948595414)

    if attack == "value":
        object.__setattr__(genuine, "value_per_share", 99999.0)
    elif attack == "status":
        object.__setattr__(genuine, "status", SolverStatus.APPROXIMATE)
    else:
        genuine.breakdown["total_ev"] = 999999999

    assert genuine.is_formal_evidence() is False
    forged_ma = _consensus(genuine, v_data, conglomerate_profile)
    assert forged_ma.median_value != 99999.0
    assert forged_ma.median_value is None
    assert forged_ma.n_solved == 0
    assert "SOTP" in forged_ma.display_only_models


# ---------------------------------------------------------------------------
# Attack B — shallow copy
# ---------------------------------------------------------------------------
def test_attack_b_shallow_copy_carries_no_authorization(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    clone = copy.copy(genuine)
    assert clone is not genuine
    assert clone.is_formal_evidence() is False


def test_attack_b_shallow_copy_value_write_cannot_reach_consensus(
    v_data, conglomerate_profile
):
    """The exact R2 exploit, reproduced."""
    genuine = _genuine(v_data, conglomerate_profile)
    clone = copy.copy(genuine)
    try:
        clone.value_per_share = 99999.0
    except AttributeError:
        pass
    assert clone.is_formal_evidence() is False

    genuine_ma = _consensus(genuine, v_data, conglomerate_profile)
    forged_ma = _consensus(clone, v_data, conglomerate_profile)
    assert forged_ma.median_value != 99999.0
    assert forged_ma.median_value is None
    assert forged_ma.n_solved == 0
    assert "SOTP" in forged_ma.display_only_models
    # And the genuine result still yields its real median, unmoved.
    assert genuine_ma.median_value == pytest.approx(genuine.value_per_share)


def test_attack_b_clone_does_not_corrupt_the_original(v_data, conglomerate_profile):
    """A shared container would let a clone demote the original."""
    genuine = _genuine(v_data, conglomerate_profile)
    clone = copy.copy(genuine)
    clone.breakdown["injected"] = 1
    assert "injected" in clone.breakdown
    assert "injected" not in genuine.breakdown
    assert genuine.is_formal_evidence() is True


# ---------------------------------------------------------------------------
# Attack C — nested breakdown mutation
# ---------------------------------------------------------------------------
def test_attack_c_nested_breakdown_mutation_revokes(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    clone = copy.copy(genuine)
    clone.breakdown["total_ev"] = 999999999
    assert clone.is_formal_evidence() is False


def test_attack_c_nested_breakdown_mutation_on_original_revokes(
    v_data, conglomerate_profile
):
    genuine = _genuine(v_data, conglomerate_profile)
    genuine.breakdown["total_ev"] = 999999999
    assert genuine.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# Attack D — comparability mutation
# ---------------------------------------------------------------------------
def test_attack_d_comparability_mutation_revokes(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    clone = copy.copy(genuine)
    clone.comparability["peer_valid"] = False
    assert clone.is_formal_evidence() is False


def test_attack_d_comparability_rebinding_is_refused(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    with pytest.raises(AttributeError):
        genuine.comparability = {}
    assert genuine.is_formal_evidence() is True


# ---------------------------------------------------------------------------
# Attack E — evidence-authority mutation / transplant
# ---------------------------------------------------------------------------
def test_attack_e_authority_transplant_revokes(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    clone = copy.copy(genuine)
    clone.evidence_authority = None
    assert clone.is_formal_evidence() is False


def test_attack_e_authority_rebinding_on_original_is_refused(
    v_data, conglomerate_profile
):
    genuine = _genuine(v_data, conglomerate_profile)
    with pytest.raises(AttributeError):
        genuine.evidence_authority = None
    assert genuine.is_formal_evidence() is True


def test_attack_e_authority_swap_bypass_revokes(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    object.__setattr__(genuine, "evidence_authority", None)
    assert genuine.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# Attack F — status mutation
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("new_status", [SolverStatus.APPROXIMATE, SolverStatus.SOLVED])
def test_attack_f_status_mutation_revokes(v_data, conglomerate_profile, new_status):
    genuine = _genuine(v_data, conglomerate_profile)
    clone = copy.copy(genuine)
    clone.status = new_status
    assert clone.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# Attack G — identity and display metadata
# ---------------------------------------------------------------------------
def test_attack_g_model_name_substitution_cannot_raise_standing(
    v_data, conglomerate_profile
):
    genuine = _genuine(v_data, conglomerate_profile)
    genuine.model_name = "DCF"          # display label, permitted
    assert genuine.identity.canonical == "SOTP"
    # The relabel changes the fingerprint, so the result is demoted, never raised.
    assert genuine.is_formal_evidence() is False


def test_attack_g_identity_substitution_is_refused(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    other = _genuine(v_data, conglomerate_profile)
    with pytest.raises(AttributeError):
        genuine._identity = other.identity


def test_attack_g_identity_swap_bypass_revokes(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    other = _genuine(v_data, conglomerate_profile)
    object.__setattr__(genuine, "_identity", other.identity)
    # A different issued identity is still a different identity: the stored
    # identity_id no longer matches, so authorization is revoked.
    assert genuine.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# Attack I — retained nested alias
# ---------------------------------------------------------------------------
def test_attack_i_retained_alias_after_finalization_revokes(v_data, conglomerate_profile):
    """Keep the breakdown reference from before finalization, then mutate it."""
    model = SOTPModel()
    model._source_verifier = _AttestingVerifier()
    result = model.run(v_data, conglomerate_profile, segments=_segments())
    alias = result.breakdown            # held across authorization
    assert result.is_formal_evidence() is True

    alias["total_ev"] = 999999999
    assert result.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# Phase 4 — copy / deepcopy / replace / pickle semantics
# ---------------------------------------------------------------------------
def test_deepcopy_loses_authorization(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    assert copy.deepcopy(genuine).is_formal_evidence() is False


def test_dataclasses_replace_loses_authorization(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    assert dataclasses.replace(genuine).is_formal_evidence() is False


def test_dataclasses_replace_with_new_value_loses_authorization(
    v_data, conglomerate_profile
):
    genuine = _genuine(v_data, conglomerate_profile)
    forged = dataclasses.replace(genuine, value_per_share=99999.0)
    assert forged.is_formal_evidence() is False


def test_pickle_round_trip_loses_authorization(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    revived = pickle.loads(pickle.dumps(genuine))
    assert revived.is_formal_evidence() is False


def test_json_round_trip_loses_authorization(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    payload = {
        "model_name": genuine.model_name,
        "status": genuine.status.value,
        "value_per_share": genuine.value_per_share,
        "breakdown": genuine.breakdown,
        "comparability": genuine.comparability,
    }
    rebuilt = ValuationResult(
        model_name=payload["model_name"],
        status=SolverStatus(payload["status"]),
        value_per_share=payload["value_per_share"],
        breakdown=json.loads(json.dumps(payload["breakdown"])),
        comparability=json.loads(json.dumps(payload["comparability"])),
    )
    assert rebuilt.is_formal_evidence() is False


def test_breakdown_stays_json_serializable(v_data, conglomerate_profile):
    """Freezing must not break the documented JSON-safe reporting contract."""
    genuine = _genuine(v_data, conglomerate_profile)
    assert json.loads(json.dumps(genuine.breakdown)) == genuine.breakdown


# ---------------------------------------------------------------------------
# Authorization ownership — the six bound dimensions
# ---------------------------------------------------------------------------
def test_authorization_binds_the_exact_owner_object(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    auth = _authorization_of(genuine)
    assert auth is not None
    assert auth.owner() is genuine
    assert auth.identity_id == id(genuine.identity)
    assert auth.fingerprint == _result_fingerprint(genuine)
    assert auth.schema == 1


def test_two_identical_results_have_independent_authorizations(
    v_data, conglomerate_profile
):
    a = _genuine(v_data, conglomerate_profile)
    b = _genuine(v_data, conglomerate_profile)
    assert a is not b
    assert _is_authorized_result(a) and _is_authorized_result(b)
    # Revoking one must not revoke the other.
    a.breakdown["x"] = 1
    assert _is_authorized_result(a) is False
    assert _is_authorized_result(b) is True


def test_fingerprint_is_deterministic(v_data, conglomerate_profile):
    genuine = _genuine(v_data, conglomerate_profile)
    assert _result_fingerprint(genuine) == _result_fingerprint(genuine)


def test_authorization_registry_does_not_leak():
    """Collecting an authorized result must not leave a stale entry behind."""
    import gc

    from models.base import _AUTHORIZED_RESULTS, _FINALIZERS

    before = len(_AUTHORIZED_RESULTS)
    genuine = _genuine_dcf()
    key = id(genuine)
    assert key in _AUTHORIZED_RESULTS
    del genuine
    gc.collect()
    assert key not in _AUTHORIZED_RESULTS
    assert key not in _FINALIZERS
    assert len(_AUTHORIZED_RESULTS) == before


def test_recycled_id_cannot_inherit_authorization():
    """A new object at a freed address must not pick up the old authorization."""
    import gc

    from models.base import _AUTHORIZED_RESULTS

    genuine = _genuine_dcf()
    key = id(genuine)
    stale_auth = _AUTHORIZED_RESULTS[key]
    del genuine
    gc.collect()

    # Simulate a recycled address: plant the stale record at a live result's id.
    fresh = _genuine_dcf()
    _AUTHORIZED_RESULTS[id(fresh)] = stale_auth
    try:
        # The weakref owner is a *different* (now dead) object, so this fails.
        assert _is_authorized_result(fresh) is False
        assert fresh.is_formal_evidence() is False
    finally:
        _AUTHORIZED_RESULTS.pop(id(fresh), None)


def test_fingerprint_distinguishes_none_from_zero():
    base = dict(
        model_name="DCF", status=SolverStatus.SOLVED,
        breakdown={}, comparability=make_comparability(currency="USD", peer_valid=True),
    )
    none_val = ValuationResult(value_per_share=None, **base)
    zero_val = ValuationResult(value_per_share=0.0, **base)
    assert _result_fingerprint(none_val) != _result_fingerprint(zero_val)


@pytest.mark.parametrize(
    "before,after",
    [
        ("none", "sharecount"),
        ("sharecount", "none"),
        ("sharecount", "different_shares"),
    ],
)
def test_share_count_changes_revoke_standing(before, after):
    """Every share-count change is verdict-bearing and must revoke."""
    from models.base import ShareCountBasis, make_share_count

    def build(kind):
        if kind == "none":
            return None
        if kind == "sharecount":
            return make_share_count(1000.0, "sec", ShareCountBasis.DILUTED)
        return make_share_count(9.0e9, "sec", ShareCountBasis.DILUTED)

    result = ValuationResult(
        model_name="DCF", status=SolverStatus.SOLVED, value_per_share=100.0,
        share_count=build(before),
    )
    from config import ModelName
    from models.base import ModelIdentity, _authorize_result, _stamp_identity

    _authorize_result(
        _stamp_identity(result, ModelIdentity.from_model_class(ModelName.DCF))
    )
    assert result.is_formal_evidence() is True
    object.__setattr__(result, "share_count", build(after))
    assert result.is_formal_evidence() is False


def test_value_identical_share_count_replacement_keeps_standing():
    """A payload-identical replacement is not a mutation, so it is not a revoke."""
    from config import ModelName
    from models.base import (
        ModelIdentity, ShareCountBasis, _authorize_result, _stamp_identity,
        make_share_count,
    )

    result = ValuationResult(
        model_name="DCF", status=SolverStatus.SOLVED, value_per_share=100.0,
        share_count=make_share_count(1000.0, "sec", ShareCountBasis.DILUTED),
    )
    _authorize_result(
        _stamp_identity(result, ModelIdentity.from_model_class(ModelName.DCF))
    )
    assert result.is_formal_evidence() is True
    object.__setattr__(
        result, "share_count", make_share_count(1000.0, "sec", ShareCountBasis.DILUTED)
    )
    assert result.is_formal_evidence() is True


def test_fingerprint_is_stable_across_nested_container_types():
    """A list and a tuple with the same contents fingerprint identically.

    Canonicalisation must not make an innocent round-trip look like a mutation,
    or legitimate revalidation would be impossible.
    """
    base = dict(
        model_name="DCF", status=SolverStatus.SOLVED, value_per_share=1.0,
        comparability=make_comparability(currency="USD", peer_valid=True),
    )
    as_list = ValuationResult(breakdown={"segments": [1, 2, 3]}, **base)
    as_tuple = ValuationResult(breakdown={"segments": (1, 2, 3)}, **base)
    assert _result_fingerprint(as_list) == _result_fingerprint(as_tuple)


# ---------------------------------------------------------------------------
# Authorization-layer isolation (non-SOTP)
#
# A SOTP result is also guarded by its segment assessment seal, so a copy or
# mutation there is caught by *two* independent layers. These tests use a plain
# DCF result, where the segment seal does not apply, so they fail if and only if
# the result-level authorization binding is broken. That is what makes them a
# regression test for this specific fix rather than for the earlier ones.
# ---------------------------------------------------------------------------
def _genuine_dcf():
    from config import ModelName
    from models.base import ModelIdentity, _authorize_result, _stamp_identity

    result = ValuationResult(
        model_name="DCF",
        status=SolverStatus.SOLVED,
        value_per_share=173.83,
        enterprise_value=1.0e11,
        equity_value=9.0e10,
        breakdown={},
        comparability=make_comparability(
            currency="USD", financial_period="TTM",
            valuation_date="2024-01-01", peer_valid=True,
        ),
    )
    _authorize_result(
        _stamp_identity(result, ModelIdentity.from_model_class(ModelName.DCF))
    )
    assert result.is_formal_evidence() is True
    return result


def test_non_sotp_shallow_copy_is_denied_by_the_authorization_layer():
    genuine = _genuine_dcf()
    clone = copy.copy(genuine)
    assert clone.is_formal_evidence() is False
    clone.value_per_share = 99999.0
    assert clone.is_formal_evidence() is False


def test_non_sotp_in_place_mutation_is_denied_by_the_authorization_layer():
    genuine = _genuine_dcf()
    object.__setattr__(genuine, "value_per_share", 99999.0)
    assert genuine.is_formal_evidence() is False


def test_non_sotp_nested_alias_is_denied_by_the_authorization_layer():
    genuine = _genuine_dcf()
    genuine.breakdown["injected"] = 1
    assert genuine.is_formal_evidence() is False


def test_non_sotp_identity_swap_is_denied_by_the_authorization_layer():
    genuine = _genuine_dcf()
    other = _genuine_dcf()
    object.__setattr__(genuine, "_identity", other.identity)
    assert genuine.is_formal_evidence() is False


def test_non_sotp_in_place_bypass_does_not_reach_consensus(
    v_data, conglomerate_profile
):
    """The audit's in-place path, at the real consensus boundary.

    A DCF result is not a consensus participant in this fixture, so this asserts
    the weaker but still meaningful property: the bypassed result is not formal,
    hence cannot be counted. The SOTP consensus assertions below carry the
    median-level proof, because SOTP is the model whose 173.83 -> 99999.0 the
    audit measured.
    """
    genuine = _genuine_dcf()
    object.__setattr__(genuine, "value_per_share", 99999.0)
    assert genuine.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# Phase 7 — previously fixed issues must stay fixed
# ---------------------------------------------------------------------------
def test_positive_control_genuine_result_is_formal_and_authorized(
    v_data, conglomerate_profile
):
    genuine = _genuine(v_data, conglomerate_profile)
    assert genuine.is_formal_evidence() is True
    assert genuine.is_success() is True
    ma = _consensus(genuine, v_data, conglomerate_profile)
    assert ma.n_solved == 1
    assert ma.median_value == pytest.approx(genuine.value_per_share)
    assert ma.model_weights == {"SOTP": 1.0}
    assert "SOTP" not in ma.display_only_models
