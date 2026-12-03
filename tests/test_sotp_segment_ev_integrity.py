"""T10 — SOTP segment-EV / multiple integrity gate.

The T9 adversarial audit found that the verified-revenue gate protected
``SOTPSegment.revenue`` but not ``SOTPSegment.segment_ev``. A segment could carry
the filing's own revenue (passing every existing check) while the enterprise
value that SOTP actually *sums* was forged — 1000× inflated — and the result
still returned SOLVED with ``peer_valid=True``, reaching the Model Agreement
consensus median.

Two further bypasses were found and closed while repairing the first:

* **Multiple-magnitude forgery** — a self-consistent ``EV = revenue × 1e9``
  passes any EV-vs-revenue identity because the caller controls both sides. The
  multiple's magnitude is the tell.
* **Adjustment-line injection** — an ``is_adjustment=True`` segment is excluded
  from the business parts (and therefore from the provenance gate) yet used to
  be summed into ``total_ev``, so it smuggled arbitrary EV past every check.

Governing principle (T9): 宁可少一只 Solved，也不能多一只错误的 Solved。

Every test here is an *attack that must fail*, paired with a positive control
proving the gate is not a blanket refusal. Fixtures are the frozen 2026-11-23
snapshot, read only. ``_StatedResolver`` is synthetic test infrastructure — not
a real filing — and states a fixed revenue table independent of the claim.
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

_ACCESSION = "0000000000-99-000010"
_PERIOD = "2025-09-30"

#: The two labels the resolver below states a revenue for. Fixed and independent
#: of whatever the segment claims, so value-binding tests are not vacuous.
_STATED = {"data processing": 1.0e10, "transactions": 8.0e9}


class _StatedResolver:
    """Test-only resolver: verifies one synthetic accession, states its revenue.

    This is fabricated infrastructure. It exists to exercise the positive path
    (a set that genuinely passes) so the negative tests can be attributed to the
    specific dimension under test rather than to "nothing ever validates".
    """

    authority = "t10_synthetic_resolver"

    def verify(self, *, reference, ticker, claimed_period, label=None):
        from analysis.segment_provenance import SourceVerification

        if _ACCESSION not in (reference or ""):
            return SourceVerification(
                reference_kind="sec_accession",
                reasons=["t10 resolver: accession not in synthetic registry"],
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
            reasons=["t10 synthetic evidence (not a real filing)"],
        )


@pytest.fixture(scope="module")
def v_data():
    from data.providers import YahooFinanceProvider

    return YahooFinanceProvider._data_from_jsonable(
        json.loads((FIXTURE_DIR / "V_20261123.json").read_text())
    )


@pytest.fixture
def conglomerate_profile(v_data):
    """High-confidence, non-hybrid Conglomerate: the shape that can reach SOLVED.

    ``applicable_models`` comes from the routing table, not from the classifier:
    overriding ``business_type`` alone left the profile carrying FinTech's model
    set, so SOTP returned MODEL_INELIGIBLE. That coupled these tests to the
    optional ML extras, which CI does not install.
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


def _seg(label, *, segment_ev, revenue, multiple, basis="EV/Revenue", activity=""):
    return {
        "label": label,
        "segment_ev": segment_ev,
        "revenue": revenue,
        "applied_multiple": multiple,
        "multiple_basis": basis,
        "source": f"SEC: {_ACCESSION}",
        "as_of": _PERIOD,
        "activity": activity,
    }


def _valid_pair():
    """Two segments whose EV genuinely equals verified revenue × multiple."""
    return [
        _seg("Data Processing", segment_ev=3.0e11, revenue=1.0e10, multiple=30.0,
             basis="EV/EBIT", activity="Card network data processing"),
        _seg("Transactions", segment_ev=1.0e11, revenue=8.0e9, multiple=12.5,
             activity="Cross-border money transfer"),
    ]


def _model(verifier=None):
    from models.sotp import SOTPModel

    model = SOTPModel()
    model._source_verifier = verifier if verifier is not None else _StatedResolver()
    return model


def _run(data, profile, segments, verifier=None):
    return _model(verifier).run(data, profile, segments=segments)


def _state(result):
    return result.breakdown["sotp_state"]


def _assert_refused(result):
    """The full consequence set of a refused segment set."""
    assert _state(result) == "INSUFFICIENT_DATA"
    assert result.breakdown["display_only"] is True
    assert (result.comparability or {}).get("peer_valid") is False
    assert result.status.value not in ("Solved", "Approximate")


# --------------------------------------------------------------------------
# 01-02  Positive controls — the gate admits genuinely consistent evidence
# --------------------------------------------------------------------------


def test_01_consistent_pair_reaches_approximate_diagnostic(v_data, conglomerate_profile):
    """Baseline for every attack below: a consistent set is still *computed*.

    Without this control a blanket refusal would make the whole suite pass
    vacuously while destroying the model. T12: the set reconciles in revenue and
    EV, so it keeps a diagnostic number — but no source here can attest the
    multiples, so it is APPROXIMATE / display-only and never peer-valid.
    """
    res = _run(v_data, conglomerate_profile, _valid_pair())
    assert _state(res) == "APPROXIMATE"
    assert res.breakdown["display_only"] is True
    assert res.breakdown["formal_evidence"] is False
    assert res.breakdown["multiple_evidence_verified"] is False
    assert (res.comparability or {}).get("peer_valid") is False
    # $300B + $100B = $400B EV, minus net debt, less 10% conglomerate discount.
    assert res.enterprise_value == pytest.approx(4.0e11)
    assert res.value_per_share is not None


def test_02_every_segment_reports_ev_bound(v_data, conglomerate_profile):
    res = _run(v_data, conglomerate_profile, _valid_pair())
    for seg in res.breakdown["segment_provenance"]["segments"]:
        assert seg["ev_bound"] is True
        assert seg["expected_ev"] == pytest.approx(seg["valued_ev"])
        assert seg["validated"] is True


# --------------------------------------------------------------------------
# 03-08  The T9 core: verified revenue, forged enterprise value
# --------------------------------------------------------------------------


def test_03_1000x_inflated_ev_is_refused(v_data, conglomerate_profile):
    """The exact T9 exploit: verified revenue, 1000× inflated segment EV."""
    segs = [
        _seg("Data Processing", segment_ev=3.0e14, revenue=1.0e10, multiple=30.0,
             basis="EV/EBIT", activity="Card network data processing"),
        _seg("Transactions", segment_ev=1.0e14, revenue=8.0e9, multiple=12.5,
             activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    _assert_refused(res)
    first = res.breakdown["segment_provenance"]["segments"][0]
    # Revenue still binds — the defect was never the revenue side.
    assert first["value_bound"] is True
    assert first["ev_bound"] is False
    assert any("does not equal verified revenue" in r for r in first["reasons"])


def test_04_modest_ev_inflation_is_also_refused(v_data, conglomerate_profile):
    """A 2× mismatch is not "close enough" — the binding tolerance is exact.

    Guards against fixing only the egregious case: a caller inflating EV by a
    factor small enough to look plausible must fail just the same.
    """
    segs = [
        _seg("Data Processing", segment_ev=6.0e11, revenue=1.0e10, multiple=30.0,
             basis="EV/EBIT", activity="Card network data processing"),
        _seg("Transactions", segment_ev=1.0e11, revenue=8.0e9, multiple=12.5,
             activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    _assert_refused(res)
    assert res.breakdown["segment_provenance"]["segments"][0]["ev_bound"] is False


def test_05_single_forged_segment_taints_the_whole_set(v_data, conglomerate_profile):
    """One bad part is enough: all_validated requires every segment to pass."""
    segs = _valid_pair()
    segs[1]["segment_ev"] = 1.0e14
    res = _run(v_data, conglomerate_profile, segs)
    _assert_refused(res)
    prov = res.breakdown["segment_provenance"]
    assert prov["segments"][0]["validated"] is True
    assert prov["segments"][1]["validated"] is False
    assert prov["all_validated"] is False


def test_06_forged_ev_never_reaches_the_consensus_median(v_data, conglomerate_profile):
    """End-to-end: the forged SOTP is excluded from Model Agreement.

    This is the consequence T9 measured ($133,458.70 reaching the median). The
    fixed model must not move the median at all.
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

    segs = [
        _seg("Data Processing", segment_ev=3.0e14, revenue=1.0e10, multiple=30.0,
             basis="EV/EBIT", activity="Card network data processing"),
        _seg("Transactions", segment_ev=1.0e14, revenue=8.0e9, multiple=12.5,
             activity="Cross-border money transfer"),
    ]
    results = dict(base)
    results["SOTP"] = _run(v_data, conglomerate_profile, segs)
    agreement = ModelAgreementAnalyzer().analyze(
        results, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )

    assert agreement.n_solved == baseline.n_solved
    assert agreement.median_value == pytest.approx(baseline.median_value)
    assert "SOTP" in agreement.display_only_models


def test_07_ev_mismatch_reason_names_both_numbers(v_data, conglomerate_profile):
    """The refusal must be auditable: a reader can see what did not add up."""
    segs = [
        _seg("Data Processing", segment_ev=3.0e14, revenue=1.0e10, multiple=30.0,
             basis="EV/EBIT", activity="Card network data processing"),
        _seg("Transactions", segment_ev=1.0e11, revenue=8.0e9, multiple=12.5,
             activity="Cross-border money transfer"),
    ]
    first = _run(v_data, conglomerate_profile, segs).breakdown[
        "segment_provenance"]["segments"][0]
    joined = " ".join(first["reasons"])
    assert "300,000,000,000,000" in joined   # the forged EV
    assert "300,000,000,000" in joined       # revenue × multiple
    assert first["expected_ev"] == pytest.approx(3.0e11)
    assert first["valued_ev"] == pytest.approx(3.0e14)


def test_08_missing_segment_ev_cannot_be_bound(v_data, conglomerate_profile):
    """No EV at all is not bindable — absence of evidence is not evidence."""
    from analysis.segment_provenance import _assess_with_verifier
    from models.sotp import SOTPSegment

    segs = [
        SOTPSegment(label="Data Processing", segment_ev=3.0e11, revenue=1.0e10,
                    applied_multiple=30.0, multiple_basis="EV/EBIT",
                    source=f"SEC: {_ACCESSION}", as_of=_PERIOD,
                    activity="Card network data processing"),
        SOTPSegment(label="Transactions", segment_ev=None, revenue=8.0e9,
                    applied_multiple=12.5, multiple_basis="EV/Revenue",
                    source=f"SEC: {_ACCESSION}", as_of=_PERIOD,
                    activity="Cross-border money transfer"),
    ]
    assessment = _assess_with_verifier(segs, verifier=_StatedResolver())
    assert assessment.all_validated is False
    assert assessment.segments[1].ev_bound is False


# --------------------------------------------------------------------------
# 09-13  Multiple-magnitude forgery (self-consistent but absurd)
# --------------------------------------------------------------------------


def test_09_absurd_uniform_multiple_is_refused(v_data, conglomerate_profile):
    """EV = revenue × 1e9 is arithmetically consistent; the multiple is the tell."""
    segs = [
        _seg("Data Processing", segment_ev=1.0e19, revenue=1.0e10, multiple=1.0e9,
             basis="EV/EBIT", activity="Card network data processing"),
        _seg("Transactions", segment_ev=8.0e18, revenue=8.0e9, multiple=1.0e9,
             activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    _assert_refused(res)
    prov = res.breakdown["segment_provenance"]["segments"][0]
    assert prov["valuation_basis_validated"] is False
    assert any("plausible ceiling" in r for r in prov["reasons"])


def test_10_absurd_non_uniform_multiples_are_refused(v_data, conglomerate_profile):
    """Distinct absurd multiples dodge the uniform-multiple check; EV binding
    plus the ceiling must still refuse them."""
    segs = [
        _seg("Data Processing", segment_ev=1.0e19, revenue=1.0e10, multiple=1.0e9,
             basis="EV/EBIT", activity="Card network data processing"),
        _seg("Transactions", segment_ev=4.0e18, revenue=8.0e9, multiple=5.0e8,
             activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    _assert_refused(res)


def test_11_multiple_at_the_ceiling_is_accepted(v_data, conglomerate_profile):
    """The ceiling must not reject a defensible-but-extreme real multiple."""
    segs = [
        _seg("Data Processing", segment_ev=1.0e13, revenue=1.0e10, multiple=1000.0,
             basis="EV/EBIT", activity="Card network data processing"),
        _seg("Transactions", segment_ev=8.0e12, revenue=8.0e9, multiple=1000.0,
             activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    # Uniform 1000× still trips the *arithmetic* invariant (one shared multiple),
    # so it lands INSUFFICIENT for that reason — but not for the ceiling.
    prov = res.breakdown["segment_provenance"]["segments"][0]
    assert prov["valuation_basis_validated"] is True
    assert not any("plausible ceiling" in r for r in prov["reasons"])


def test_12_non_positive_multiple_is_refused(v_data, conglomerate_profile):
    segs = [
        _seg("Data Processing", segment_ev=3.0e11, revenue=1.0e10, multiple=0.0,
             basis="EV/EBIT", activity="Card network data processing"),
        _seg("Transactions", segment_ev=1.0e11, revenue=8.0e9, multiple=12.5,
             activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    _assert_refused(res)
    assert any("not positive" in r for r in
               res.breakdown["segment_provenance"]["segments"][0]["reasons"])


def test_13_negative_multiple_is_refused(v_data, conglomerate_profile):
    segs = [
        _seg("Data Processing", segment_ev=-3.0e11, revenue=1.0e10, multiple=-30.0,
             basis="EV/EBIT", activity="Card network data processing"),
        _seg("Transactions", segment_ev=1.0e11, revenue=8.0e9, multiple=12.5,
             activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    _assert_refused(res)


# --------------------------------------------------------------------------
# 14-17  Adjustment-line EV injection
# --------------------------------------------------------------------------


def test_14_adjustment_segment_cannot_inject_ev(v_data, conglomerate_profile):
    """A cash/debt line is outside the business parts, hence outside the gate.

    It must not be summed into ``total_ev`` — that let it bypass the provenance
    contract entirely while still inflating the answer.
    """
    from models.sotp import SOTPSegment

    bomb = SOTPSegment(label="Cash Bridge", segment_ev=1.0e15,
                       is_adjustment=True, source="caller supplied")
    res = _run(v_data, conglomerate_profile, _valid_pair() + [bomb])
    _assert_refused(res)
    # The EV bridge already carries cash/debt from the market record; the
    # injected line must not appear in the total.
    assert res.enterprise_value == pytest.approx(4.0e11)


def test_15_adjustment_refusal_is_explained(v_data, conglomerate_profile):
    from models.sotp import SOTPSegment

    bomb = SOTPSegment(label="Cash Bridge", segment_ev=1.0e15,
                       is_adjustment=True, source="caller supplied")
    res = _run(v_data, conglomerate_profile, _valid_pair() + [bomb])
    assert any("调整项" in n for n in res.notes)


def test_16_dict_adjustment_flag_is_honoured(v_data, conglomerate_profile):
    """A dict ``is_adjustment`` must not be silently dropped by normalization.

    Dropping it turned the injected line into an ordinary business segment,
    which then had to pass the gate — but with the flag preserved the set is
    refused for the right reason.
    """
    sneaky = dict(
        _seg("Sneaky", segment_ev=1.0e15, revenue=1.0e10, multiple=30.0,
             basis="EV/EBIT", activity="Invented division"),
        is_adjustment=True,
    )
    res = _run(v_data, conglomerate_profile, _valid_pair() + [sneaky])
    _assert_refused(res)
    assert res.enterprise_value == pytest.approx(4.0e11)
    assert any("调整项" in n for n in res.notes)


def test_17_derived_path_is_unaffected_by_the_adjustment_rule(v_data):
    """The derived path emits no adjustments, so the new rule cannot bite it."""
    from models.sotp import SOTPModel

    res = SOTPModel().run(v_data, _derived_profile(v_data))
    assert res.breakdown["n_adjustment_segments"] == 0
    assert res.breakdown["segment_provenance"] is None


# --------------------------------------------------------------------------
# 18-20  Cross-cutting invariants
# --------------------------------------------------------------------------


def test_18_ev_binding_is_independent_of_value_binding():
    """The two dimensions answer different questions and must not collapse.

    ``value_bound`` ties revenue to the filing; ``ev_bound`` ties the summed EV
    to revenue × multiple. A segment can pass the first and fail the second —
    which is precisely the T9 defect.
    """
    from analysis.segment_provenance import _assess_with_verifier
    from models.sotp import SOTPSegment

    seg = SOTPSegment(
        label="Data Processing", segment_ev=3.0e14, revenue=1.0e10,
        applied_multiple=30.0, multiple_basis="EV/EBIT",
        source=f"SEC: {_ACCESSION}", as_of=_PERIOD,
        activity="Card network data processing",
    )
    prov = _assess_with_verifier([seg], verifier=_StatedResolver()).segments[0]
    assert prov.value_bound is True
    assert prov.ev_bound is False
    assert prov.validated is False


def test_19_ev_bound_serializes_as_json():
    from analysis.segment_provenance import _assess_with_verifier
    from models.sotp import SOTPSegment

    segs = [
        SOTPSegment(
            label="Data Processing", segment_ev=3.0e11, revenue=1.0e10,
            applied_multiple=30.0, multiple_basis="EV/EBIT",
            source=f"SEC: {_ACCESSION}", as_of=_PERIOD,
            activity="Card network data processing",
        ),
        SOTPSegment(
            label="Transactions", segment_ev=1.0e11, revenue=8.0e9,
            applied_multiple=12.5, multiple_basis="EV/Revenue",
            source=f"SEC: {_ACCESSION}", as_of=_PERIOD,
            activity="Cross-border money transfer",
        ),
    ]
    payload = _assess_with_verifier(segs, verifier=_StatedResolver()).as_dict()
    assert json.loads(json.dumps(payload)) == payload
    assert payload["all_validated"] is True
    for seg in payload["segments"]:
        assert {"ev_bound", "expected_ev", "valued_ev"} <= set(seg)


def test_20_negative_ev_cannot_offset_a_forged_positive(v_data, conglomerate_profile):
    """A negative part must not be used to cancel a forged positive one.

    Each segment is bound individually, so a −$100B line whose own EV does not
    match revenue × multiple fails on its own terms; the set is refused even
    though the *total* looks plausible.
    """
    from models.sotp import SOTPSegment

    segs = [
        SOTPSegment(label="Data Processing", segment_ev=3.0e11, revenue=1.0e10,
                    applied_multiple=30.0, multiple_basis="EV/EBIT",
                    source=f"SEC: {_ACCESSION}", as_of=_PERIOD,
                    activity="Card network data processing"),
        SOTPSegment(label="Transactions", segment_ev=-1.0e11, revenue=8.0e9,
                    applied_multiple=12.5, multiple_basis="EV/Revenue",
                    source=f"SEC: {_ACCESSION}", as_of=_PERIOD,
                    activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    _assert_refused(res)
    assert res.breakdown["segment_provenance"]["segments"][1]["ev_bound"] is False


def test_21_zero_ev_segments_are_not_evidence(v_data, conglomerate_profile):
    """A zero-EV part cannot bind to a positive revenue × multiple."""
    from models.sotp import SOTPSegment

    segs = [
        SOTPSegment(label="Data Processing", segment_ev=0.0, revenue=1.0e10,
                    applied_multiple=30.0, multiple_basis="EV/EBIT",
                    source=f"SEC: {_ACCESSION}", as_of=_PERIOD,
                    activity="Card network data processing"),
        SOTPSegment(label="Transactions", segment_ev=0.0, revenue=8.0e9,
                    applied_multiple=12.5, multiple_basis="EV/Revenue",
                    source=f"SEC: {_ACCESSION}", as_of=_PERIOD,
                    activity="Cross-border money transfer"),
    ]
    res = _run(v_data, conglomerate_profile, segs)
    _assert_refused(res)
    assert all(s["ev_bound"] is False
               for s in res.breakdown["segment_provenance"]["segments"])


def test_22_brk_b_class_share_case_still_gated(v_data):
    """A real multi-class issuer must not be regressed by the EV gate.

    BRK-B's two share classes make the share count ambiguous. The correct
    behaviour is an explicit refusal — not a silently wrong per-share value —
    and the new EV dimension must not change that verdict either way.
    """
    from classification.ml_classifier import MLHybridClassifier
    from data.providers import YahooFinanceProvider
    from models.sotp import SOTPModel

    path = FIXTURE_DIR / "BRK-B_20261123.json"
    if not path.exists():
        pytest.skip("BRK-B frozen fixture not present in this snapshot")
    data = YahooFinanceProvider._data_from_jsonable(json.loads(path.read_text()))
    profile = MLHybridClassifier().classify(data)
    res = SOTPModel().run(data, profile)
    # BRK-B classifies as Insurance (SOTP not applicable) and its share count
    # trips the share-basis gate. Either way the model must withhold, never
    # fabricate a per-share figure.
    assert res.is_success() is False
    assert res.value_per_share is None
    assert res.breakdown == {} or res.breakdown.get("segment_provenance") is None
