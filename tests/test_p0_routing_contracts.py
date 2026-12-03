"""The three P0 routing contracts from CLASSIFIER_MODEL_ROUTING_CONSISTENCY.

P0-1  Model eligibility is an execution contract, not a router-side courtesy:
      a model that routing did not authorize must refuse to compute, on every
      path (model boundary, scenario engine, Monte Carlo).

P0-2  A derived "sum-of-parts" that scales every business line by one shared
      multiple is not a sum-of-parts: Σ(revenue_i × m) ≡ m × Σrevenue_i, so the
      answer is independent of the segment mix. Such a result is display-only.

P0-3  When business identity evidence is insufficient (no sector and no
      industry, or a tied top score) the system must fail closed instead of
      publishing a confident prototype.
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


def _load(ticker: str):
    from data.providers import YahooFinanceProvider

    path = FIXTURE_DIR / f"{ticker}_20261123.json"
    return YahooFinanceProvider._data_from_jsonable(json.loads(path.read_text()))


def _profile(data):
    from classification.classifier import BusinessClassifier

    return BusinessClassifier().classify(data)


def _ml_profile(data):
    from classification.ml_classifier import MLHybridClassifier

    return MLHybridClassifier().classify(data)


def _sotp_profile(data):
    """A profile that authorizes SOTP, for the arithmetic-invariant tests.

    The P0-2 tests assert properties of the SOTP *calculation* — that a uniform
    multiple collapses to the whole, that the value ignores the segment mix.
    They are not tests of the classifier, but SOTP only executes when the
    business type admits a sum-of-parts and routing authorizes it. Both came
    from the ML classifier, which labels V a hybrid only when the optional
    lightgbm/scikit-learn extras are installed — CI does not install them, so
    the fallback labeled V plain FinTech and SOTP returned an empty breakdown.
    The precondition is therefore established explicitly.
    """
    profile = _ml_profile(data)
    profile.business_type = "Conglomerate"
    if "SOTP" not in profile.applicable_models:
        profile.applicable_models = list(profile.applicable_models) + ["SOTP"]
    return profile


# --------------------------------------------------------------------- P0-1


def test_p0_1_a_model_outside_the_eligible_set_refuses_to_run():
    """V is a payment network: routing never authorizes DCF for it."""
    from config import SolverStatus
    from models.dcf import DCFModel

    data = _load("V")
    profile = _ml_profile(data)
    assert "DCF" not in profile.applicable_models

    result = DCFModel().run(data, profile)
    assert result.status is SolverStatus.MODEL_INELIGIBLE
    assert result.value_per_share is None
    assert "DCF" in " ".join(result.notes)


def test_p0_1_an_authorized_model_still_runs():
    """The contract must not block models that routing did authorize."""
    from models.dcf import DCFModel

    data = _load("MSFT")
    profile = _ml_profile(data)
    assert "DCF" in profile.applicable_models

    result = DCFModel().run(data, profile)
    assert result.status.value != "Model Ineligible"


def test_p0_1_scenario_engine_refuses_an_ineligible_model():
    """The scenario engine used to instantiate Bank RIM regardless of routing."""
    from analysis.scenario import ScenarioAnalyzer

    data = _load("BRK-B")
    profile = _ml_profile(data)
    assert "Bank RIM" not in profile.applicable_models

    band = ScenarioAnalyzer().run_all(data, profile)
    assert band
    assert all(s.scenario_kind == "ineligible" for s in band.values())
    assert all(s.value_per_share is None for s in band.values())


def test_p0_1_monte_carlo_refuses_an_ineligible_model():
    """A non-bank must never receive a Bank RIM distribution."""
    from simulation.monte_carlo import MonteCarloSimulator

    data = _load("BRK-B")
    profile = _ml_profile(data)

    result = MonteCarloSimulator().run_bank(data, profile)
    assert result.n_simulations == 0
    assert result.values == []
    assert result.percentiles == {}
    assert any("Bank RIM" in n for n in result.notes)


def test_p0_1_sensitivity_matrices_are_dcf_wrappers_and_inherit_eligibility():
    """Both matrices are DCF grids; an ineligible DCF must withhold them.

    The bot called ``wacc_vs_terminal_growth`` unconditionally, so V — routed to
    P/E, P/B and SOTP with no DCF — still received a 7×7 grid of DCF per-share
    values. A wrapper cannot be more eligible than the model it wraps.
    """
    from analysis.sensitivity import SensitivityAnalyzer

    data = _load("V")
    profile = _ml_profile(data)
    assert "DCF" not in profile.applicable_models

    for builder in ("wacc_vs_terminal_growth", "growth_vs_margin"):
        matrix = getattr(SensitivityAnalyzer(steps=3), builder)(data, profile)
        assert matrix.values == []
        assert matrix.blocked_reason is not None


def test_p0_1_sensitivity_matrices_still_render_for_an_eligible_company():
    from analysis.sensitivity import SensitivityAnalyzer

    data = _load("MSFT")
    profile = _ml_profile(data)
    assert "DCF" in profile.applicable_models

    matrix = SensitivityAnalyzer(steps=3).wacc_vs_terminal_growth(data, profile)
    assert matrix.values
    assert matrix.blocked_reason is None


# --------------------------------------------------------------------- P0-2


def test_p0_2_one_shared_multiple_is_not_a_sum_of_parts():
    """V's four revenue lines all use the same multiple → mix-invariant."""
    from models.sotp import SOTP_INSUFFICIENT, SOTPModel

    data = _load("V")
    profile = _sotp_profile(data)

    result = SOTPModel().run(data, profile)
    assert result.breakdown["sotp_state"] == SOTP_INSUFFICIENT
    assert result.breakdown["uniform_multiple"] is True
    assert result.breakdown["display_only"] is True
    assert not result.is_success()


def test_p0_2_the_value_does_not_depend_on_the_segment_mix():
    """Collapsing the mix to a single line leaves the answer unchanged.

    This is the proof that the calculation carries no segment information: if
    the per-share value survives an arbitrary re-split, the split was never
    doing any work.
    """
    from classification.taxonomy import RevenueComposition, SegmentRevenue
    from models.sotp import SOTPModel

    data = _load("V")
    profile = _sotp_profile(data)
    original = SOTPModel().run(data, profile).value_per_share

    rc = data.revenue_composition
    data.revenue_composition = RevenueComposition(
        available=True,
        segments=[SegmentRevenue(label=rc.segments[0].label, pct=1.0)],
        as_of=rc.as_of,
        source=rc.source,
        note=rc.note,
    )
    collapsed = SOTPModel().run(data, profile).value_per_share

    assert abs(original - collapsed) / original < 0.01


def test_p0_2_uniform_multiple_wins_over_caller_supplied_independence():
    """A uniform multiple is refused even when the caller marks parts independent.

    ``_normalize_external_segments`` sets ``independent=True`` on everything it
    receives, so a caller-supplied pair sharing one multiple used to skip the
    invariant: the breakdown then contradicted itself (``uniform_multiple=True``
    alongside ``display_only=False``) and published a mix-invariant number as a
    solved SOTP. The uniform test is a property of the arithmetic, so it must be
    evaluated before the independence branch.
    """
    from models.sotp import SOTP_INSUFFICIENT, SOTPModel

    data = _load("V")
    profile = _sotp_profile(data)

    result = SOTPModel().run(
        data,
        profile,
        segments=[
            {"label": "A", "segment_ev": 3.0e11, "revenue": 1.0e10, "applied_multiple": 15.0},
            {"label": "B", "segment_ev": 1.5e11, "revenue": 1.0e10, "applied_multiple": 15.0},
        ],
    )

    assert result.breakdown["uniform_multiple"] is True
    assert result.breakdown["sotp_state"] == SOTP_INSUFFICIENT
    assert result.breakdown["display_only"] is True
    assert not result.is_success()
    # The two fields must never disagree.
    assert not (result.breakdown["uniform_multiple"] and not result.breakdown["display_only"])


def test_p0_2_distinct_multiples_remain_a_genuine_sum_of_parts(
    synthetic_source_verifier, sotp_with_verifier
):
    """Independently valued parts with different multiples must not be refused.

    The P0-2 invariant is arithmetic: distinct multiples make the result depend
    on how revenue is split, so ``uniform_multiple`` is False and the number is
    a genuine sum of parts rather than the mix-invariant whole-company figure.

    T12 adds a *separate* reason for ``display_only``: the multiples have no
    independent evidence. That is not the uniform-multiple defect — the two
    flags must be distinguished, so this test asserts both, and asserts the
    arithmetic one is clean.
    """
    from models.sotp import SOTPModel

    data = _load("V")
    profile = _sotp_profile(data)

    # Verified provenance is required, so this test injects the synthetic test
    # resolver from conftest (fabricated accession, not a real filing). The P0-2
    # invariant under test is the arithmetic one, not source authority.
    from tests.conftest import SYNTHETIC_SOTP_ACCESSION

    result = sotp_with_verifier(synthetic_source_verifier).run(
        data,
        profile,
        segments=[
            {"label": "Data Processing", "segment_ev": 3.0e11, "revenue": 1.0e10,
             "applied_multiple": 30.0, "multiple_basis": "EV/EBIT",
             "source": f"SEC: {SYNTHETIC_SOTP_ACCESSION}", "as_of": "2025-09-30",
             "activity": "Card network data processing"},
            {"label": "Transactions", "segment_ev": 1.0e11, "revenue": 8.0e9,
             "applied_multiple": 12.5, "multiple_basis": "EV/Revenue",
             "source": f"SEC: {SYNTHETIC_SOTP_ACCESSION}", "as_of": "2025-09-30",
             "activity": "Cross-border money transfer"},
        ],
    )
    assert result.breakdown["uniform_multiple"] is False
    assert result.breakdown["n_independent_segments"] == 2
    assert result.value_per_share is not None
    # Display-only now comes from the T12 multiple-evidence policy, not from the
    # uniform-multiple defect.
    assert result.breakdown["display_only"] is True
    assert result.breakdown["multiple_evidence_verified"] is False
    assert result.breakdown["sotp_state"] == "APPROXIMATE"


# --------------------------------------------------------------------- P0-3


def test_p0_3_missing_sector_and_industry_fails_closed():
    """Zero identity evidence must not become a confident Conglomerate + DCF."""
    from classification.classifier import CLASSIFICATION_STATUS_PENDING

    data = _load("BRK-B")
    data.market.sector = None
    data.market.industry = None

    profile = _profile(data)
    assert profile.classification_status == CLASSIFICATION_STATUS_PENDING


def test_p0_3_pending_validation_blocks_every_model():
    """The eligibility layer must refuse all models for an unverified identity."""
    from analysis.model_eligibility import block_reason_for

    data = _load("BRK-B")
    data.market.sector = None
    data.market.industry = None
    profile = _profile(data)

    for model in ("DCF", "P/E", "SOTP", "Bank RIM"):
        assert block_reason_for(profile, model) is not None


def test_p0_3_pending_validation_yields_no_published_value():
    """The DCF the old code would have run must now refuse."""
    from config import SolverStatus
    from models.dcf import DCFModel

    data = _load("BRK-B")
    data.market.sector = None
    data.market.industry = None
    profile = _profile(data)

    result = DCFModel().run(data, profile)
    assert result.status is SolverStatus.CLASSIFICATION_UNVERIFIED
    assert result.value_per_share is None


def test_p0_3_a_tied_top_score_is_not_reported_as_confident():
    """BRK-B scores Insurance and Conglomerate equally; enum order decided it."""
    from classification.classifier import CLASSIFICATION_STATUS_CONFIDENT

    data = _load("BRK-B")
    profile = _profile(data)

    assert profile.classification_status != CLASSIFICATION_STATUS_CONFIDENT
    assert profile.classification_confidence <= 0.50


def test_p0_3_sufficient_evidence_still_classifies_confidently():
    """A normal single-identity company must not be downgraded."""
    from classification.classifier import CLASSIFICATION_STATUS_CONFIDENT

    data = _load("MSFT")
    profile = _profile(data)
    assert profile.classification_status == CLASSIFICATION_STATUS_CONFIDENT
