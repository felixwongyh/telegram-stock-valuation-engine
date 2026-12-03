"""T12.1 — formal-evidence API and model-weight ordering.

T12R (independent adversarial audit) found two bounded maintenance risks:

1. ``is_success()`` returns True for an APPROXIMATE diagnostic result, so a
   consumer testing only status would publish a fabricated multiple. The
   defence lived entirely in two ad-hoc flag checks.
2. ``model_weights`` was populated *before* the share-basis and comparability
   gates, so a model excluded from the median could still be published with a
   weight (demonstrably: ``{"DCF": 1.0, "SOTP": 1.0}`` with ``n_solved == 1``).

T12.1 closes both: ``is_success()`` keeps its "was a number produced?" meaning,
and a separate ``is_formal_evidence()`` answers "does that number have formal
standing?". Weights are built only from the set that survives every gate.

Governing principle: 宁可少一只 Solved，也不能多一只错误的 Solved。
"""
from __future__ import annotations

import json
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests._snapshot_support import snapshot_pinned


@pytest.fixture(scope="module", autouse=True)
def _pin_snapshot_env():
    with snapshot_pinned():
        yield

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _result(model_name, value, *, status=None, breakdown=None, quality=90,
            currency="USD", period="TTM", valuation_date="2024-01-01",
            peer_valid=None):
    from config import SolverStatus
    from models.base import make_comparability
    from tests._identity_support import stamped

    return stamped(
        model_name,
        status=status or SolverStatus.SOLVED,
        value_per_share=value,
        breakdown=breakdown or {},
        data_quality_score=quality,
        comparability=make_comparability(
            currency=currency,
            financial_period=period,
            valuation_date=valuation_date,
            peer_valid=peer_valid,
        ),
    )


def _market(currency="USD", as_of="2024-01-01"):
    return SimpleNamespace(
        market=SimpleNamespace(
            currency=currency, as_of=as_of, current_price=None,
            market_cap=None, shares_outstanding=None,
        ),
        ttm=None,
    )


@pytest.fixture(scope="module")
def v_data():
    from data.providers import YahooFinanceProvider

    return YahooFinanceProvider._data_from_jsonable(
        json.loads((FIXTURE_DIR / "V_20261123.json").read_text())
    )


@pytest.fixture
def conglomerate_profile(v_data):
    from classification.classifier import MODELS_BY_TYPE, BusinessType
    from classification.ml_classifier import MLHybridClassifier

    profile = MLHybridClassifier().classify(v_data)
    profile.business_type = "Conglomerate"
    profile.is_hybrid_classification = False
    profile.classification_confidence = 0.90
    profile.classification_status = "confident"
    profile.applicable_models = list(MODELS_BY_TYPE[BusinessType.CONGLOMERATE])
    return profile


def _stated_resolver():
    """Revenue-only resolver: attests revenue, never a multiple (T12 shape)."""
    from tests.test_sotp_external_multiple_fail_closed import _StatedResolver

    return _StatedResolver()


def _external_sotp(v_data, profile, *, multiple=180.0, second=198.0):
    """An external SOTP whose revenue is attested but whose multiples are not.

    This is the hardest attacker: revenue reconciles against the resolver, EV is
    exactly revenue × multiple, so only the *multiple evidence* dimension is
    missing. T12 maps it to APPROXIMATE / display-only.
    """
    from models.sotp import SOTPModel

    model = SOTPModel()
    model._source_verifier = _stated_resolver()
    segs = [
        {"label": "Data Processing", "segment_ev": 1.0e10 * multiple,
         "revenue": 1.0e10, "applied_multiple": multiple,
         "multiple_basis": "EV/Revenue", "source": "SEC: 0000000000-99-000020",
         "as_of": "2025-09-30", "independent": True,
         "activity": "Card network data processing"},
        {"label": "Transactions", "segment_ev": 8.0e9 * second,
         "revenue": 8.0e9, "applied_multiple": second,
         "multiple_basis": "EV/Revenue", "source": "SEC: 0000000000-99-000020",
         "as_of": "2025-09-30", "independent": True,
         "activity": "Cross-border money transfer"},
    ]
    return model.run(v_data, profile, segments=segs)


# ---------------------------------------------------------------------------
# 1. APPROXIMATE: is_success True, is_formal_evidence False
# ---------------------------------------------------------------------------
def test_01_approximate_diagnostic_separates_success_from_formal_evidence(
    v_data, conglomerate_profile
):
    """The two questions must not collapse: a calculation completed (success)
    while the figure has no formal standing (not formal evidence)."""
    res = _external_sotp(v_data, conglomerate_profile)

    assert res.status.name == "APPROXIMATE"
    assert res.is_success() is True
    assert res.is_formal_evidence() is False
    assert res.breakdown["display_only"] is True
    assert res.breakdown["formal_evidence"] is False


# ---------------------------------------------------------------------------
# 2. Formal SOLVED result with valid evidence
# ---------------------------------------------------------------------------
def test_02_genuine_solved_result_is_formal_evidence():
    """The API must not be a blanket refusal: a real SOLVED result qualifies."""
    from config import SolverStatus

    solved = _result("DCF", 100.0)
    assert solved.is_success() is True
    assert solved.is_formal_evidence() is True

    # APPROXIMATE that is NOT display-only is a completed calc with formal
    # standing (e.g. a low-confidence peer bucket) — unchanged behaviour.
    approx = _result("P/E", 100.0, status=SolverStatus.APPROXIMATE)
    assert approx.is_success() is True
    assert approx.is_formal_evidence() is True

    # A refusal is neither.
    refused = _result("SOTP", None, status=SolverStatus.INSUFFICIENT_DATA)
    assert refused.is_success() is False
    assert refused.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# 3. Display-only SOTP cannot become formal through a mutable flag
# ---------------------------------------------------------------------------
def test_03_display_only_sotp_cannot_become_formal_by_rewriting_flags(
    v_data, conglomerate_profile
):
    """No single boolean (or pair) a caller can set may confer eligibility.

    The authoritative signal is the segment-provenance assessment, which is
    computed from evidence. Rewriting the convenience flags is not enough.
    """
    import copy

    res = _external_sotp(v_data, conglomerate_profile)
    assert res.is_formal_evidence() is False

    for mutate in (
        lambda b: b.breakdown.__setitem__("display_only", False),
        lambda b: b.breakdown.__setitem__("formal_evidence", True),
        lambda b: (b.breakdown.__setitem__("display_only", False),
                   b.breakdown.__setitem__("formal_evidence", True)),
        lambda b: (b.breakdown.pop("display_only", None),
                   b.breakdown.pop("formal_evidence", None)),
    ):
        forged = copy.deepcopy(res)
        mutate(forged)
        assert forged.is_formal_evidence() is False, (
            "a rewritten flag conferred formal standing"
        )


# ---------------------------------------------------------------------------
# 4. External unverified multiple remains excluded
# ---------------------------------------------------------------------------
def test_04_external_unverified_multiple_stays_out_of_the_median(
    v_data, conglomerate_profile
):
    from analysis.model_agreement import ModelAgreementAnalyzer
    from models.router import ModelRouter

    base = {
        k: v for k, v in ModelRouter().run_all(v_data, conglomerate_profile).items()
        if k != "SOTP"
    }
    before = ModelAgreementAnalyzer().analyze(
        base, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )

    with_sotp = dict(base)
    with_sotp["SOTP"] = _external_sotp(v_data, conglomerate_profile)
    after = ModelAgreementAnalyzer().analyze(
        with_sotp, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )

    assert "SOTP" in after.display_only_models
    assert "SOTP" not in after.model_weights
    assert after.median_value == before.median_value
    assert after.median_value_weighted == before.median_value_weighted
    assert after.n_solved == before.n_solved


# ---------------------------------------------------------------------------
# 5. Comparability rejection happens before final weight construction
# ---------------------------------------------------------------------------
def test_05_comparability_rejection_precedes_weight_construction():
    """The excluded model must never be *published* with a weight — the map is
    built from the surviving pool, not patched afterwards."""
    from analysis.model_agreement import ModelAgreementAnalyzer

    # The vehicle is a plain multiple model, not SOTP: since T12.1.3 a bare SOTP
    # result with no verifier-issued assessment is refused by the *formal-evidence*
    # gate before the comparability gate is ever consulted. This test is about the
    # latter, so it must use a model that reaches it.
    results = {
        "DCF": _result("DCF", 100.0),
        "P/E": _result("P/E", 300.0, peer_valid=False),
    }
    ma = ModelAgreementAnalyzer().analyze(results, data=_market())

    assert ma.comparability_excluded_models == ["P/E"]
    assert "P/E" not in ma.model_weights
    assert ma.model_weights == {"DCF": 1.0}
    assert ma.median_value == pytest.approx(100.0)
    assert ma.n_solved == 1


# ---------------------------------------------------------------------------
# 6. No excluded model remains in model_weights (every exclusion dimension)
# ---------------------------------------------------------------------------
def test_06_no_excluded_model_remains_in_model_weights():
    from analysis.model_agreement import ModelAgreementAnalyzer

    cases = {
        "peer_valid": {"P/E": _result("P/E", 300.0, peer_valid=False)},
        "currency": {"P/B": _result("P/B", 300.0, currency="EUR")},
        "period": {"EV/Sales": _result("EV/Sales", 300.0, period="ANNUAL")},
        "quality": {"EV/EBITDA": _result("EV/EBITDA", 300.0, quality=10)},
    }
    for dimension, extra in cases.items():
        results = {"DCF": _result("DCF", 100.0), **extra}
        ma = ModelAgreementAnalyzer().analyze(results, data=_market())
        excluded = [n for n in extra if n in ma.comparability_excluded_models]
        assert excluded, f"{dimension}: expected an exclusion"
        for name in excluded:
            assert name not in ma.model_weights, (
                f"{dimension}: {name} excluded from the median but still weighted"
            )
        assert set(ma.model_weights) == {"DCF"}


# ---------------------------------------------------------------------------
# 7. Median, consensus and n_solved use only the final eligible set
# ---------------------------------------------------------------------------
def test_07_median_consensus_and_n_solved_use_the_same_surviving_set():
    from analysis.model_agreement import ModelAgreementAnalyzer

    results = {
        "DCF": _result("DCF", 100.0),
        "P/E": _result("P/E", 200.0),
        "SOTP": _result("SOTP", 1000.0, peer_valid=False),
    }
    ma = ModelAgreementAnalyzer().analyze(results, current_price=100.0, data=_market())

    # The 1000 outlier is excluded from every statistic and from the weight map.
    assert "SOTP" not in ma.model_weights
    assert set(ma.model_weights) == {"DCF", "P/E"}
    assert ma.median_value == pytest.approx(150.0)
    assert ma.mean_value == pytest.approx(150.0)
    assert ma.high_value == pytest.approx(200.0)
    assert ma.n_solved == 2
    # Every published weight belongs to a model that entered the median.
    assert set(ma.model_weights) == {
        n for n, v in ma.values.items()
        if v is not None and n not in ma.comparability_excluded_models
        and n not in ma.display_only_models
        and n not in ma.share_count_excluded_models
        and n not in ma.outliers_removed
    }


def test_07b_iqr_outlier_is_not_published_with_a_weight():
    """The IQR filter removes a model from the median; the published weight map
    must follow, or the report shows a weight for a model that shaped nothing."""
    from analysis.model_agreement import ModelAgreementAnalyzer

    results = {
        "DCF": _result("DCF", 100.0),
        "P/E": _result("P/E", 101.0),
        "EV/EBITDA": _result("EV/EBITDA", 102.0),
        "P/B": _result("P/B", 103.0),
        "EV/Sales": _result("EV/Sales", 500.0),
    }
    ma = ModelAgreementAnalyzer().analyze(results, current_price=100.0, data=_market())

    assert ma.outliers_removed == ["EV/Sales"]
    assert "EV/Sales" not in ma.model_weights
    assert set(ma.model_weights) == {"DCF", "P/E", "EV/EBITDA", "P/B"}
    # The weighted median is computed from the same survivors, so the published
    # weights and the estimate agree by construction.
    assert ma.median_value == pytest.approx(101.5)
    assert ma.median_value_weighted == pytest.approx(101.5)


# ---------------------------------------------------------------------------
# 8. Existing non-SOTP models preserve their original formal eligibility
# ---------------------------------------------------------------------------
def test_08_non_sotp_models_keep_their_formal_eligibility(v_data, conglomerate_profile):
    from analysis.model_agreement import ModelAgreementAnalyzer
    from models.router import ModelRouter

    results = ModelRouter().run_all(v_data, conglomerate_profile)
    ma = ModelAgreementAnalyzer().analyze(
        results, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )

    for name, r in results.items():
        if name == "SOTP" or r.value_per_share is None:
            continue
        if not r.is_success():
            continue
        # No non-SOTP model may be silently demoted by the new API.
        assert r.is_formal_evidence() is True, f"{name} lost formal standing"
        assert name not in ma.display_only_models, name


# ---------------------------------------------------------------------------
# 9. Repeated execution does not retain stale weights
# ---------------------------------------------------------------------------
def test_09_repeated_analysis_does_not_retain_stale_weights():
    """A fresh analyzer per call must not accumulate state across runs, and a
    second run with the same input must produce an identical weight map."""
    from analysis.model_agreement import ModelAgreementAnalyzer

    results = {
        "DCF": _result("DCF", 100.0),
        "SOTP": _result("SOTP", 300.0, peer_valid=False),
    }
    analyzer = ModelAgreementAnalyzer()
    first = analyzer.analyze(results, data=_market())
    second = analyzer.analyze(results, data=_market())

    assert first.model_weights == second.model_weights == {"DCF": 1.0}

    # Now feed the *same* analyzer a clean set: no stale SOTP may reappear, and
    # no stale exclusion may persist.
    clean = {"DCF": _result("DCF", 100.0)}
    third = analyzer.analyze(clean, data=_market())
    assert third.model_weights == {"DCF": 1.0}
    assert third.comparability_excluded_models == []


# ---------------------------------------------------------------------------
# 10. Randomized input ordering does not change eligibility or membership
# ---------------------------------------------------------------------------
def test_10_randomized_ordering_is_stable():
    from analysis.model_agreement import ModelAgreementAnalyzer

    def build():
        return {
            "DCF": _result("DCF", 100.0),
            "P/E": _result("P/E", 102.0),
            "EV/EBITDA": _result("EV/EBITDA", 101.0),
            "SOTP": _result("SOTP", 300.0, peer_valid=False),
            "ADR": _result("ADR", 310.0, currency="EUR"),
        }

    baseline = None
    for seed in range(12):
        items = list(build().items())
        random.Random(seed).shuffle(items)
        ma = ModelAgreementAnalyzer().analyze(dict(items), data=_market())
        snapshot = (
            sorted(ma.model_weights),
            sorted(ma.comparability_excluded_models),
            ma.n_solved,
            round(ma.median_value, 6),
        )
        if baseline is None:
            baseline = snapshot
        else:
            assert snapshot == baseline, f"seed {seed} changed the outcome"
