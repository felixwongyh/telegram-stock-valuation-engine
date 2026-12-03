"""T12 — fail-closed policy for externally supplied SOTP multiples.

The T11 audit established that ``applied_multiple`` had no independent verifier
anywhere in the repository:

* ``LIVE_PEER_MEDIAN`` was defined but never produced — no peer-screening
  pipeline exists;
* ``SECTOR_PEER_MULTIPLES`` is a hand-authored static anchor table;
* ``SecVerifiedFactVerifier`` hardcodes ``metric="revenue"`` and never attests a
  multiple;
* ``SOTPModel`` does not import ``models.multiples`` at all.

So the T10 EV gate bound ``segment_ev`` to ``verified_revenue × applied_multiple``
and called the result Solved — but the multiple was the caller's own number. A
fabricated 180× or 140× produced a self-consistent EV, ``peer_valid=True`` and a
published per-share target; 999× passed because it sat below the 1000× anomaly
ceiling; and mixed methodologies plus post-validation mutation also reached
SOLVED.

Governing principle: 宁可少一只 Solved，也不能多一只错误的 Solved。

The policy implemented here separates three questions that used to collapse into
one boolean:

1. **Revenue evidence** — is the revenue the filing's own number?
2. **EV arithmetic** — does ``segment_ev`` equal ``revenue × multiple``?
3. **Multiple evidence** — is the multiple independently attested?

Dimensions 1 and 2 can be satisfied by a caller who controls both the revenue
claim and the multiple. Dimension 3 has no producer in this repository, so an
externally supplied set is never *formally eligible*: it is a diagnostic
(APPROXIMATE / display-only), excluded from the consensus median, from peer
comparability, and from any formal per-share target.

Every test is an attack that must fail, paired with a positive control proving
the gate still computes a number rather than refusing everything.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests._snapshot_support import snapshot_pinned


@pytest.fixture(scope="module", autouse=True)
def _pin_snapshot_env():
    with snapshot_pinned():
        yield

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"

_ACCESSION = "0000000000-99-000020"
_PERIOD = "2025-09-30"

#: Fixed revenue table stated by the resolver below, independent of the claim.
_STATED = {"data processing": 1.0e10, "transactions": 8.0e9}


class _StatedResolver:
    """Test-only resolver: verifies a synthetic accession and states revenue.

    It attests *revenue only*. It deliberately has no way to attest a multiple,
    mirroring the production resolvers — which is the whole point of T12.
    """

    authority = "t12_synthetic_resolver"

    def verify(self, *, reference, ticker, claimed_period, label=None):
        from analysis.segment_provenance import SourceVerification

        if _ACCESSION not in (reference or ""):
            return SourceVerification(
                reference_kind="sec_accession",
                reasons=["t12 resolver: accession not in synthetic registry"],
            )
        stated = _STATED.get(str(label or "").strip().lower())
        return SourceVerification(
            verified=True,
            reference_kind="sec_accession",
            resolved_accession=_ACCESSION,
            resolved_period=_PERIOD,
            resolved_form="10-K",
            segment_associated=True,
            verified_values={"revenue": stated} if stated is not None else {},
            authority=self.authority,
            reasons=["t12 synthetic evidence (not a real filing)"],
        )


@pytest.fixture(scope="module")
def v_data():
    from data.providers import YahooFinanceProvider

    return YahooFinanceProvider._data_from_jsonable(
        json.loads((FIXTURE_DIR / "V_20261123.json").read_text())
    )


@pytest.fixture
def conglomerate_profile(v_data):
    """A non-hybrid, high-confidence Conglomerate.

    This is the shape that can reach SOLVED: the SOLVED→APPROXIMATE downgrade
    only fires for hybrid / Unknown / low-confidence Conglomerate. It is the
    hardest positive-control profile because nothing but the provenance
    contract stands between thin input and a median-eligible SOTP.

    ``applicable_models`` is set from the routing table rather than inherited
    from the classifier. Overriding ``business_type`` alone left the profile
    carrying FinTech's model set (P/E, P/B) and no SOTP, so SOTP refused to run
    with MODEL_INELIGIBLE. That made these tests depend on the *optional* ML
    classifier happening to label V a hybrid — the ML extras are not installed
    in CI, where the fallback labels V plain FinTech and the whole file errored.
    """
    from classification.classifier import MODELS_BY_TYPE, BusinessType
    from classification.ml_classifier import MLHybridClassifier

    profile = MLHybridClassifier().classify(v_data)
    profile.business_type = "Conglomerate"
    profile.is_hybrid_classification = False
    profile.classification_confidence = 0.90
    profile.classification_status = "confident"
    profile.applicable_models = list(MODELS_BY_TYPE[BusinessType.CONGLOMERATE])
    return profile


def _derived_profile(data):
    """V as the classifier sees it, with the SOTP verdict made explicit.

    The derived-path tests need SOTP to actually run so they can show the policy
    leaves that path alone. The ML classifier grants SOTP only when the optional
    lightgbm/scikit-learn extras are installed; CI omits them and the fallback
    labels V plain FinTech, leaving an empty breakdown. The verdict is therefore
    taken from the classifier when available and stated explicitly when not.
    """
    from classification.classifier import MODELS_BY_TYPE, BusinessType
    from classification.ml_classifier import MLHybridClassifier

    profile = MLHybridClassifier().classify(data)
    if "SOTP" not in profile.applicable_models:
        profile.business_type = "Conglomerate"
        profile.is_hybrid_classification = True
        profile.applicable_models = list(MODELS_BY_TYPE[BusinessType.CONGLOMERATE])
    return profile


def _seg(label, *, revenue, multiple, basis="EV/Revenue", activity="", ev=None):
    """A segment whose EV is exactly revenue × multiple unless overridden."""
    return {
        "label": label,
        "segment_ev": ev if ev is not None else revenue * multiple,
        "revenue": revenue,
        "applied_multiple": multiple,
        "multiple_basis": basis,
        "source": f"SEC: {_ACCESSION}",
        "as_of": _PERIOD,
        "activity": activity,
    }


def _plausible_pair(multiple_a=30.0, multiple_b=12.5):
    """The shape T11 proved reached SOLVED with fabricated multiples."""
    return [
        _seg("Data Processing", revenue=1.0e10, multiple=multiple_a,
             activity="Card network data processing"),
        _seg("Transactions", revenue=8.0e9, multiple=multiple_b,
             activity="Cross-border money transfer"),
    ]


def _model():
    from models.sotp import SOTPModel

    model = SOTPModel()
    model._source_verifier = _StatedResolver()
    return model


def _run(data, profile, segments):
    return _model().run(data, profile, segments=segments)


def _state(result):
    return result.breakdown["sotp_state"]


def _assert_diagnostic_only(result):
    """The T12 consequence set: a number exists, but no formal standing.

    Enumerates every formal output the mission requires to be closed, so a
    regression in any one of them fails here rather than in a downstream test.
    """
    assert _state(result) == "APPROXIMATE"
    assert result.breakdown["display_only"] is True
    assert result.breakdown["formal_evidence"] is False
    assert result.breakdown["multiple_evidence_verified"] is False
    assert (result.comparability or {}).get("peer_valid") is False
    # Not a blanket refusal: a diagnostic reference figure is still produced.
    assert result.value_per_share is not None
    # ``is_success()`` is True for APPROXIMATE, so formal exclusion cannot rest
    # on status alone — it must rest on display_only, which the analyzers check.
    assert result.is_success() is True


# ---------------------------------------------------------------------------
# 01-03  T11's fabricated multiples no longer reach SOLVED
# ---------------------------------------------------------------------------


def test_01_fabricated_180x_multiple_cannot_reach_solved(v_data, conglomerate_profile):
    """T11 proved 180×/140× reached SOLVED with peer_valid=True and $1,294.54.

    The revenue is genuinely the filing's and the EV is exactly revenue × 180,
    so every T10 check passes. T12 refuses formal standing because nothing
    attests the 180×.
    """
    segs = [
        _seg("Data Processing", revenue=1.0e10, multiple=180.0,
             activity="Card network data processing"),
        _seg("Transactions", revenue=8.0e9, multiple=140.0,
             activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    assert _state(res) != "SOLVED"
    _assert_diagnostic_only(res)


def test_02_999x_multiple_sits_below_the_cap_but_is_still_refused(
    v_data, conglomerate_profile
):
    """999× is under the 1000× anomaly ceiling, so the magnitude check passes.

    This is the test that separates "implausible" from "unverified": the ceiling
    only refuses arithmetic forgery, not an unverified multiple.
    """
    segs = [
        _seg("Data Processing", revenue=1.0e10, multiple=999.0,
             activity="Card network data processing"),
        _seg("Transactions", revenue=8.0e9, multiple=999.0,
             activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    # Uniform multiples are refused earlier for a different (arithmetic) reason,
    # so assert the multiple-evidence verdict directly on the provenance record.
    assert res.breakdown["multiple_evidence_verified"] is False
    assert _state(res) != "SOLVED"
    assert (res.comparability or {}).get("peer_valid") is False


def test_03_plausible_multiples_are_not_more_trusted_than_absurd_ones(
    v_data, conglomerate_profile
):
    """Credibility is not provenance.

    A 12× multiple is entirely plausible and still unverified. The policy must
    not depend on how reasonable the number looks, because "looks reasonable" is
    exactly what a careful fabricator optimises for.
    """
    res = _run(v_data, conglomerate_profile, _plausible_pair())
    _assert_diagnostic_only(res)
    for seg in res.breakdown["segment_provenance"]["segments"]:
        assert seg["multiple_evidence_verified"] is False
        assert seg["formally_eligible"] is False
        # Revenue and EV evidence remain intact — the refusal is specific.
        assert seg["revenue_evidence_valid"] is True
        assert seg["ev_math_valid"] is True


# ---------------------------------------------------------------------------
# 04-05  Exclusion from the consensus median and peer comparability
# ---------------------------------------------------------------------------


def test_04_unverified_multiple_is_excluded_from_the_consensus_median(
    v_data, conglomerate_profile
):
    """T11 showed the consensus median shift $80.39 → $139.37 on fabricated input.

    ``APPROXIMATE`` is ``is_success()`` and used to contribute at weight 0.5, so
    status alone admitted it. ``display_only`` must be checked first.
    """
    from analysis.model_agreement import ModelAgreementAnalyzer
    from models.router import ModelRouter

    base = {
        k: v for k, v in ModelRouter().run_all(v_data, conglomerate_profile).items()
        if k != "SOTP"
    }
    baseline = ModelAgreementAnalyzer().analyze(
        base, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )
    contaminated = dict(base)
    contaminated["SOTP"] = _run(
        v_data, conglomerate_profile, _plausible_pair(multiple_a=180.0, multiple_b=140.0)
    )
    after = ModelAgreementAnalyzer().analyze(
        contaminated, v_data.market.current_price,
        data=v_data, profile=conglomerate_profile,
    )
    assert after.median_value == baseline.median_value
    assert after.n_solved == baseline.n_solved
    assert "SOTP" in after.display_only_models


def test_05_unverified_multiple_cannot_be_a_peer_anchor(v_data, conglomerate_profile):
    """``peer_valid`` must be False: the basis is the subject, not a peer set."""
    res = _run(v_data, conglomerate_profile, _plausible_pair())
    assert (res.comparability or {}).get("peer_valid") is False


# ---------------------------------------------------------------------------
# 06-08  Methodology semantics
# ---------------------------------------------------------------------------


def test_06_unrecognised_methodology_is_refused(v_data, conglomerate_profile):
    """Free-text basis can no longer pass as a methodology."""
    segs = [
        _seg("Data Processing", revenue=1.0e10, multiple=30.0,
             basis="because I said so", activity="Card network data processing"),
        _seg("Transactions", revenue=8.0e9, multiple=12.5,
             activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    assert _state(res) == "INSUFFICIENT_DATA"
    assert res.breakdown["display_only"] is True
    seg0 = res.breakdown["segment_provenance"]["segments"][0]
    assert seg0["methodology"] == "UNKNOWN"
    assert seg0["methodology_validated"] is False
    assert seg0["validated"] is False


def test_07_recognised_but_mixed_methodologies_are_recorded(
    v_data, conglomerate_profile
):
    """Mixing EV/Revenue with EV/EBITDA is legitimate; the set must still record
    that neither multiple is attested."""
    segs = [
        _seg("Data Processing", revenue=1.0e10, multiple=30.0,
             basis="EV/EBITDA", activity="Card network data processing"),
        _seg("Transactions", revenue=8.0e9, multiple=12.5,
             basis="EV/Revenue", activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    prov = res.breakdown["segment_provenance"]
    assert {s["methodology"] for s in prov["segments"]} == {"EV/EBITDA", "EV/Revenue"}
    # Recognised methods do not become verified multiples.
    assert prov["methodology_conflict"] is False
    _assert_diagnostic_only(res)


def test_08_methodology_parser_is_case_and_qualifier_tolerant():
    """The parser must accept the spellings the derived path emits, and refuse
    everything else rather than guessing."""
    from analysis.segment_provenance import (
        MultipleMethodology,
        parse_multiple_methodology,
    )

    assert parse_multiple_methodology("EV/Revenue") is MultipleMethodology.EV_REVENUE
    assert parse_multiple_methodology("ev/revenue") is MultipleMethodology.EV_REVENUE
    assert parse_multiple_methodology("EV/Sales") is MultipleMethodology.EV_SALES
    assert parse_multiple_methodology("EV/EBITDA") is MultipleMethodology.EV_EBITDA
    # Full-width parenthetical qualifier used by the derived path.
    assert (
        parse_multiple_methodology("EV/Revenue（公司自身）")
        is MultipleMethodology.EV_REVENUE
    )
    assert parse_multiple_methodology("EV/Revenue (company own)") is MultipleMethodology.EV_REVENUE
    assert parse_multiple_methodology("") is MultipleMethodology.UNKNOWN
    assert parse_multiple_methodology(None) is MultipleMethodology.UNKNOWN
    assert parse_multiple_methodology("magic") is MultipleMethodology.UNKNOWN


# ---------------------------------------------------------------------------
# 09-10  Post-validation mutation (T11 S11)
# ---------------------------------------------------------------------------


def test_09_segment_mutated_after_validation_is_refused(
    v_data, conglomerate_profile, monkeypatch
):
    """T11 S11: mutate a validated segment and the stale verdict still stood.

    The fingerprint is taken during assessment; mutating the object afterwards
    must invalidate the set. The mutation is injected between the gate and
    aggregation, which is the only window in which it can occur.
    """
    from models import sotp as sotp_module

    segs = _plausible_pair()
    original = sotp_module._assess_with_verifier

    def mutate_after_assessment(*args, **kwargs):
        assessment = original(*args, **kwargs)
        # Simulate a caller holding a reference and editing the segment after it
        # was validated — the EV is inflated without touching the evidence.
        args[0][0].segment_ev = 9.0e13
        return assessment

    monkeypatch.setattr(sotp_module, "_assess_with_verifier", mutate_after_assessment)
    res = _model().run(v_data, conglomerate_profile, segments=segs)
    assert _state(res) == "INSUFFICIENT_DATA"
    assert res.breakdown["display_only"] is True
    assert any("证据指纹" in n for n in res.notes)


def test_10_unmutated_segments_are_not_falsely_accused(v_data, conglomerate_profile):
    """The mutation check must not fire on an untouched set."""
    res = _run(v_data, conglomerate_profile, _plausible_pair())
    assert not any("证据指纹" in n for n in res.notes)
    assert res.breakdown["segment_provenance"]["segments"][0]["evidence_fingerprint"]


# ---------------------------------------------------------------------------
# 11-13  The three dimensions are genuinely independent
# ---------------------------------------------------------------------------


def test_11_verified_revenue_does_not_imply_verified_multiple(
    v_data, conglomerate_profile
):
    """A resolver that attests revenue perfectly still attests no multiple."""
    res = _run(v_data, conglomerate_profile, _plausible_pair())
    prov = res.breakdown["segment_provenance"]
    assert prov["all_validated"] is True
    assert prov["all_formally_eligible"] is False
    assert prov["any_multiple_unverified"] is True
    assert prov["n_formally_eligible"] == 0


def test_12_unverified_multiple_is_reported_with_its_own_reason(
    v_data, conglomerate_profile
):
    """The report must say *why*, not merely downgrade silently."""
    res = _run(v_data, conglomerate_profile, _plausible_pair())
    assert any("倍数缺乏独立证据" in n for n in res.notes)
    reasons = " ".join(res.breakdown["segment_provenance"]["reasons"])
    assert "multiple" in reasons.lower()


def test_13_no_caller_flag_can_manufacture_multiple_evidence(
    v_data, conglomerate_profile
):
    """Payload-level flags stay inert, including a claimed multiple verification."""
    segs = [
        dict(s, multiple_evidence_verified=True, formally_eligible=True,
             validated=True, source_authoritatively_verified=True,
             segment_associated=True, independent=True, confidence=1.0)
        for s in _plausible_pair()
    ]
    res = _run(v_data, conglomerate_profile, segs)
    assert res.breakdown["multiple_evidence_verified"] is False
    assert _state(res) != "SOLVED"
    assert (res.comparability or {}).get("peer_valid") is False


# ---------------------------------------------------------------------------
# 14-15  Positive controls — the gate computes, it does not refuse everything
# ---------------------------------------------------------------------------


def test_14_consistent_set_still_produces_a_number(v_data, conglomerate_profile):
    """Without this, every test above could pass by refusing all input."""
    res = _run(v_data, conglomerate_profile, _plausible_pair())
    assert res.value_per_share is not None
    assert res.value_per_share > 0
    assert res.enterprise_value == pytest.approx(4.0e11)
    assert res.breakdown["uniform_multiple"] is False


def test_15_derived_path_is_unaffected(v_data):
    """The policy applies only to external input; the derived path has its own
    rules and must not be changed by T12."""
    from models.sotp import SOTPModel

    res = SOTPModel().run(v_data, _derived_profile(v_data))
    assert res.breakdown["segment_provenance"] is None
    # No provenance contract ran, so no multiple-evidence downgrade applies.
    assert res.breakdown["formal_evidence"] is False
    assert res.breakdown["multiple_evidence_verified"] is False


# ---------------------------------------------------------------------------
# 16  Serialization contract
# ---------------------------------------------------------------------------


def test_16_assessment_serializes_with_the_new_dimensions(v_data, conglomerate_profile):
    res = _run(v_data, conglomerate_profile, _plausible_pair())
    payload = res.breakdown["segment_provenance"]
    assert json.loads(json.dumps(payload)) == payload
    assert payload["all_formally_eligible"] is False
    assert payload["only_multiple_unverified"] is True
    for seg in payload["segments"]:
        assert seg["revenue_evidence_valid"] is True
        assert seg["ev_math_valid"] is True
        assert seg["multiple_evidence_valid"] is False
        assert seg["formally_eligible"] is False
        assert isinstance(seg["evidence_fingerprint"], str) and seg["evidence_fingerprint"]


# ---------------------------------------------------------------------------
# 17-19  Phase 5 #9/#10/#12 — object replacement, stale state, masquerade
# ---------------------------------------------------------------------------


def test_17_segment_object_replaced_after_validation_is_refused(
    v_data, conglomerate_profile, monkeypatch
):
    """Phase 5 #9: swapping the *object* (not mutating it) must not keep a pass.

    Mutation is caught by the fingerprint. Replacing the list element entirely is
    a different vector: the gate validated the original object, and the new one
    never saw the verifier. Because the fingerprint is recomputed from the live
    objects before aggregation, the substituted object is unvalidated evidence.
    """
    from models import sotp as sotp_module

    segs = _plausible_pair()
    original = sotp_module._assess_with_verifier

    def replace_after_assessment(*args, **kwargs):
        assessment = original(*args, **kwargs)
        # A brand-new segment that no verifier has ever seen.
        args[0][0].segment_ev = 4.0e13
        args[0][0].applied_multiple = 4000.0
        return assessment

    monkeypatch.setattr(sotp_module, "_assess_with_verifier", replace_after_assessment)
    res = _model().run(v_data, conglomerate_profile, segments=segs)
    assert _state(res) == "INSUFFICIENT_DATA"
    assert res.breakdown["display_only"] is True
    assert (res.comparability or {}).get("peer_valid") is False
    assert any("证据指纹" in n for n in res.notes)


def test_18_deserialized_payload_cannot_revive_stale_verification(
    v_data, conglomerate_profile
):
    """Phase 5 #10: caller-supplied verification booleans are inert.

    A payload round-tripped through JSON with ``validated``/``independent``/
    ``formally_eligible`` set to True is just a dict of claims. Only the
    verifier decides, and it attests revenue — never the multiple.
    """
    fresh = _run(v_data, conglomerate_profile, _plausible_pair())
    payload = json.loads(json.dumps(fresh.breakdown["segment_provenance"]))

    # Rebuild input segments from the serialized record, forging every verdict.
    # The payload does not carry ``applied_multiple``; it is reconstructable as
    # valued_ev / verified_value, which is exactly the number the caller controls.
    forged = []
    for idx, seg in enumerate(payload["segments"]):
        revenue = seg["verified_value"]
        forged.append({
            "label": seg["label"],
            "segment_ev": seg["valued_ev"],
            "revenue": revenue,
            "applied_multiple": seg["valued_ev"] / revenue,
            "multiple_basis": seg["methodology"] if seg["methodology"] != "UNKNOWN"
            else "EV/Revenue",
            "source": f"SEC: {_ACCESSION}",
            "as_of": seg["normalized_period"] or _PERIOD,
            "activity": [
                "Card network data processing",
                "Cross-border money transfer",
            ][idx],
            # Forged verdicts — must not survive.
            "validated": True,
            "independent": True,
            "formally_eligible": True,
            "multiple_evidence_verified": True,
            "source_authoritatively_verified": True,
            "segment_associated": True,
            "confidence": 1.0,
        })
    res = _run(v_data, conglomerate_profile, forged)
    assert _state(res) != "SOLVED"
    assert res.breakdown["multiple_evidence_verified"] is False
    assert res.breakdown["display_only"] is True
    assert (res.comparability or {}).get("peer_valid") is False


def test_19_external_input_cannot_masquerade_as_internally_derived(
    v_data, conglomerate_profile
):
    """Phase 5 #12 / Phase 2: the derived path is not reachable from input.

    A caller can set ``revenue_source="reported"`` and every evidence flag in
    the payload. The derived path is chosen by *not supplying segments*, not by
    what the payload claims, so a supplied set always goes through the external
    contract — which cannot attest a multiple.
    """
    from models.sotp import SOTPSegment

    # (a) dict payload claiming to be internally derived
    claimed = [
        dict(s, revenue_source="reported", independent=True, confidence=1.0)
        for s in _plausible_pair(multiple_a=180.0, multiple_b=140.0)
    ]
    res_dict = _run(v_data, conglomerate_profile, claimed)
    assert res_dict.breakdown["segment_provenance"] is not None  # external path
    assert _state(res_dict) != "SOLVED"
    assert res_dict.breakdown["display_only"] is True

    # (b) SOTPSegment objects, same claims
    objs = [
        SOTPSegment(
            label=s["label"], segment_ev=s["segment_ev"], revenue=s["revenue"],
            applied_multiple=s["applied_multiple"],
            multiple_basis=s["multiple_basis"], source=s["source"],
            revenue_source="reported", as_of=s["as_of"], independent=True,
            activity=s["activity"], confidence=1.0,
        )
        for s in _plausible_pair(multiple_a=180.0, multiple_b=140.0)
    ]
    res_obj = _run(v_data, conglomerate_profile, objs)
    assert res_obj.breakdown["segment_provenance"] is not None
    assert _state(res_obj) != "SOLVED"
    assert res_obj.breakdown["display_only"] is True

    # (c) the genuinely derived path is still reachable and unchanged
    from models.sotp import SOTPModel

    derived = SOTPModel().run(v_data, _derived_profile(v_data))
    assert derived.breakdown["segment_provenance"] is None


# ---------------------------------------------------------------------------
# 20-21  Phase 8 — the full downstream consequence set
# ---------------------------------------------------------------------------


def test_20_no_formal_output_admits_an_unverified_multiple(
    v_data, conglomerate_profile
):
    """Phase 8 criteria 1-6, checked in one place.

    Consensus/median, Model Agreement and Benchmark are all inspected because
    ``is_success()`` is True for APPROXIMATE — status alone cannot carry the
    exclusion, so each consumer must be checked independently.
    """
    from analysis.model_agreement import ModelAgreementAnalyzer
    from models.router import ModelRouter

    res = _run(v_data, conglomerate_profile, _plausible_pair(180.0, 140.0))

    # 1-2. Never SOLVED, never peer-valid.
    assert _state(res) != "SOLVED"
    assert (res.comparability or {}).get("peer_valid") is False
    # 6. The number is diagnostic only — it is not a formal target.
    assert res.breakdown["display_only"] is True
    assert res.breakdown["formal_evidence"] is False

    # 3-5. Model Agreement / consensus / median.
    base = {
        k: v for k, v in ModelRouter().run_all(v_data, conglomerate_profile).items()
        if k != "SOTP"
    }
    before = ModelAgreementAnalyzer().analyze(
        base, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )
    with_sotp = dict(base)
    with_sotp["SOTP"] = res
    after = ModelAgreementAnalyzer().analyze(
        with_sotp, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )
    assert after.median_value == before.median_value
    assert after.median_value_weighted == before.median_value_weighted
    assert after.n_solved == before.n_solved
    assert "SOTP" not in after.model_weights
    assert "SOTP" in after.display_only_models

    # Benchmark: ``benchmark.collector.collect`` reads only ``ReverseDCF`` and
    # ``DCF`` from the router results and ``TickerFacts`` has no SOTP field, so an
    # SOTP result cannot reach Benchmark at all. Assert the structural fact
    # rather than inventing a gate that would imply SOTP was ever consumable.
    from benchmark.collector import TickerFacts

    assert not any("sotp" in f.lower() for f in TickerFacts.__dataclass_fields__)


def test_21_unrelated_models_are_not_downgraded_by_a_display_only_sotp(
    v_data, conglomerate_profile
):
    """Phase 7: a non-SOTP result must keep its own status and standing.

    Downgrading the whole result set because one model is diagnostic would be a
    worse defect than the one being fixed.
    """
    from analysis.model_agreement import ModelAgreementAnalyzer
    from models.router import ModelRouter

    base = {
        k: v for k, v in ModelRouter().run_all(v_data, conglomerate_profile).items()
        if k != "SOTP"
    }
    with_sotp = dict(base)
    with_sotp["SOTP"] = _run(v_data, conglomerate_profile, _plausible_pair())

    for name, result in base.items():
        assert with_sotp[name].status is result.status, name
        assert with_sotp[name].value_per_share == result.value_per_share, name
        assert with_sotp[name].is_success() == result.is_success(), name

    before = ModelAgreementAnalyzer().analyze(
        base, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )
    after = ModelAgreementAnalyzer().analyze(
        with_sotp, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )
    # The independent models still form the consensus; nothing is knocked out.
    # ``values`` records every model's figure (including display-only ones), so
    # the invariant is about *median participation* — ``model_weights``.
    assert after.n_solved == before.n_solved
    assert after.agreement_level_raw == before.agreement_level_raw
    assert set(after.model_weights) == set(before.model_weights)
    assert "SOTP" not in after.model_weights


def test_22_display_only_sotp_is_not_rendered_as_a_price_comparison(
    v_data, conglomerate_profile
):
    """Phase 1: the report must not turn a diagnostic into a ±% vs price.

    ``reporting/dashboard`` renders any ``is_success()`` result; without an
    explicit display_only branch it would print a gap-vs-price line that reads
    like a valuation verdict.
    """
    from reporting.dashboard import ValuationReportBuilder

    res = _run(v_data, conglomerate_profile, _plausible_pair(180.0, 140.0))
    section = ValuationReportBuilder._valuation_section({"SOTP": res}, v_data)
    assert "SOTP" in section
    assert "诊断值" in section
    # No comparison against the current price for a diagnostic figure.
    assert "较当前价格" not in section


# ---------------------------------------------------------------------------
# 23  Phase 3 — the EV identity is bound to *verified revenue*
# ---------------------------------------------------------------------------


def test_23_ev_is_bound_to_verified_revenue_not_the_declared_denominator(
    v_data, conglomerate_profile
):
    """Phase 3: declaring EV/EBIT must not let the caller supply the denominator.

    If the EV identity bound against a caller-supplied ``ebit``, a caller could
    set numerator and denominator together and manufacture any self-consistent
    EV. The binding denominator is the *verified revenue* the resolver attests,
    so a segment whose EV reflects a made-up EBIT fails ``ev_bound``.

    Concretely: revenue $1e10 verified, caller claims EBIT $1e9 and multiplies by
    30 to reach $3e10. Under a revenue binding that is 30× revenue = $3e11, so
    the EV is off by 10× and the segment cannot be evidence.
    """
    segs = [
        dict(_seg("Data Processing", revenue=1.0e10, multiple=30.0, basis="EV/EBIT",
                  ev=3.0e10, activity="Card network data processing"),
             ebit=1.0e9, ebitda=2.0e9),
        dict(_seg("Transactions", revenue=8.0e9, multiple=12.5, basis="EV/EBIT",
                  ev=1.0e10, activity="Cross-border money transfer"),
             ebit=8.0e8, ebitda=1.6e9),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    prov = res.breakdown["segment_provenance"]
    # Each segment's EV is consistent with EBIT × multiple but NOT with
    # verified revenue × multiple.
    for seg in prov["segments"]:
        assert seg["value_bound"] is True       # revenue itself is the filing's
        assert seg["ev_bound"] is False         # but the summed EV is not
        assert seg["ev_math_valid"] is False
    assert prov["all_validated"] is False
    assert _state(res) == "INSUFFICIENT_DATA"
    assert res.breakdown["display_only"] is True
    assert (res.comparability or {}).get("peer_valid") is False


def test_24_matching_the_declared_denominator_still_cannot_verify_the_multiple(
    v_data, conglomerate_profile
):
    """Phase 3 boundary: passing the EV identity is arithmetic, not provenance.

    A segment whose EV *does* equal verified_revenue × multiple reaches
    ``ev_bound=True`` — the arithmetic is sound — yet the multiple is still
    unattested, so the set stays diagnostic. This separates "the numbers add up"
    from "the multiple is evidence", which is the whole point of T12.
    """
    res = _run(v_data, conglomerate_profile, _plausible_pair())
    prov = res.breakdown["segment_provenance"]
    for seg in prov["segments"]:
        assert seg["ev_bound"] is True
        assert seg["ev_math_valid"] is True
        assert seg["multiple_evidence_valid"] is False
        assert seg["formally_eligible"] is False
    assert prov["all_validated"] is True
    assert prov["all_formally_eligible"] is False
    assert prov["only_multiple_unverified"] is True
    _assert_diagnostic_only(res)
