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
import os
from pathlib import Path

import pytest

os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")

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
    from classification.ml_classifier import MLHybridClassifier

    profile = MLHybridClassifier().classify(v_data)
    profile.business_type = "Conglomerate"
    profile.is_hybrid_classification = False
    profile.classification_confidence = 0.90
    profile.classification_status = "confident"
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
    """The T12 consequence set: a number exists, but no formal standing."""
    assert _state(result) == "APPROXIMATE"
    assert result.breakdown["display_only"] is True
    assert result.breakdown["formal_evidence"] is False
    assert result.breakdown["multiple_evidence_verified"] is False
    assert (result.comparability or {}).get("peer_valid") is False
    # A reference number is still produced — this is not a blanket refusal.
    assert result.value_per_share is not None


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
    original = sotp_module.assess_segment_set

    def mutate_after_assessment(*args, **kwargs):
        assessment = original(*args, **kwargs)
        # Simulate a caller holding a reference and editing the segment after it
        # was validated — the EV is inflated without touching the evidence.
        args[0][0].segment_ev = 9.0e13
        return assessment

    monkeypatch.setattr(sotp_module, "assess_segment_set", mutate_after_assessment)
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
    from classification.ml_classifier import MLHybridClassifier
    from models.sotp import SOTPModel

    profile = MLHybridClassifier().classify(v_data)
    res = SOTPModel().run(v_data, profile)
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
