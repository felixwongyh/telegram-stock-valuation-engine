"""T292 — lock the six T291-identified GVA sanitizer behaviors.

Test-only: these tests exercise the T290 sanitizer and the T288 dashboard gate
without changing production code.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import pytest

from analysis import sec_artifact_signer as signer
from analysis.expectation import (
    ExpectationAnalyzer,
    ImpliedExpectations,
    _strip_gva,
    _suppress_refused_solver_meta,
)
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.base import ValuationResult
from models.reverse_dcf import ReverseDCFModel
from reporting.dashboard import ValuationReportBuilder

import tests.test_t290_gva_sanitizer_precision as T290

GVA = {
    "total": 987654321.0,
    "nopat": 700000000.0,
    "terminal": 287654321.0,
    "cancellation_ratio": 2.0,
    "g_lo": 0.01,
    "g_hi": 0.09,
}


class RaisingMapping(Mapping):
    """Mapping whose iteration/item access raises deterministically."""

    def __iter__(self):
        raise RuntimeError("adversarial mapping iteration")

    def __len__(self):
        return 1

    def __getitem__(self, key):
        raise RuntimeError("adversarial mapping item access")


@dataclass
class DataclassGVA:
    total: float
    payload: dict


class DuckGVA:
    def __init__(self, total: float, payload: dict):
        self.total = total
        self.payload = payload


def _contains_gva_payload(value) -> bool:
    if isinstance(value, Mapping):
        for key, item in value.items():
            normalized = "".join(
                ch for ch in str(key).casefold() if ch.isalnum()
            )
            if (
                "growthvalueattribution" in normalized
                or normalized == "gva"
                or normalized.startswith("gva")
            ):
                return True
            if _contains_gva_payload(item):
                return True
    elif isinstance(value, (list, tuple)):
        return any(_contains_gva_payload(item) for item in value)
    return False


def _result_with_meta(meta):
    return ValuationResult(
        model_name="ReverseDCF", status=SolverStatus.SOLVED, value_per_share=1.0,
        breakdown={
            "solver_meta": meta,
            "implied_expectations": {
                "implied_revenue_cagr": 0.25,
                "implied_operating_margin": 0.30,
                "implied_operating_margin_status": "SOLVED",
                "implied_fcf_margin": 0.25,
                "implied_fcf_margin_status": "SOLVED",
                "implied_wacc": 0.09,
                "implied_wacc_status": "SOLVED",
                "implied_terminal_growth": 0.02,
                "implied_terminal_growth_status": "SOLVED",
            },
        },
    )


def _run_refusal(data, profile, meta):
    result = _result_with_meta(meta)
    original = ReverseDCFModel.run
    ReverseDCFModel.run = lambda self, d, p, **kw: result
    try:
        imp = ExpectationAnalyzer().implied_expectations(
            data, profile, sec_evidence=T290._req(data, fail=True),
            expected_ttm_value=data.ttm.revenue,
        )
    finally:
        ReverseDCFModel.run = original
    return imp, result


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


# ---------------------------------------------------------------------------
# 1. Custom Mapping whose iteration/item access raises
# ---------------------------------------------------------------------------

def test_raising_mapping_fails_closed_and_does_not_restore_unsanitized_meta(
    msft_data,
):
    raising = RaisingMapping()
    assert _suppress_refused_solver_meta(raising) is None
    profile = BusinessClassifier().classify(msft_data)
    imp, result = _run_refusal(msft_data, profile, raising)
    assert imp.solver_meta is None
    assert result.breakdown["solver_meta"] is None
    assert not _contains_gva_payload(imp.solver_meta)
    assert not _contains_gva_payload(result.breakdown["solver_meta"])
    # The caller-owned object is not the retained output.
    assert result.breakdown["solver_meta"] is not raising


# ---------------------------------------------------------------------------
# 2. Dataclass and duck-typed objects
# ---------------------------------------------------------------------------

def test_dataclass_and_duck_objects_become_unsupported_markers(msft_data):
    dataclass_obj = DataclassGVA(total=GVA["total"], payload=GVA)
    duck_obj = DuckGVA(total=GVA["total"], payload=GVA)
    direct = _strip_gva({"dc": dataclass_obj, "duck": duck_obj, "keep": 1})
    assert direct["dc"] == "<unsupported>"
    assert direct["duck"] == "<unsupported>"
    assert direct["keep"] == 1
    assert not _contains_gva_payload(direct)

    profile = BusinessClassifier().classify(msft_data)
    imp, result = _run_refusal(
        msft_data, profile, {"dc": dataclass_obj, "duck": duck_obj, "keep": 1}
    )
    assert imp.solver_meta == {"dc": "<unsupported>", "duck": "<unsupported>", "keep": 1}
    assert result.breakdown["solver_meta"] == imp.solver_meta
    assert not _contains_gva_payload(imp.solver_meta)


def test_top_level_dataclass_and_duck_are_dropped_not_rendered():
    assert _suppress_refused_solver_meta(
        DataclassGVA(total=GVA["total"], payload=GVA)
    ) is None
    assert _suppress_refused_solver_meta(
        DuckGVA(total=GVA["total"], payload=GVA)
    ) is None


# ---------------------------------------------------------------------------
# 3. Non-string mapping keys
# ---------------------------------------------------------------------------

def test_non_string_keys_are_safe_and_do_not_create_dashboard_gva_alias():
    src = {
        1: {"gva": GVA},
        None: "none-key",
        b"gva": GVA,
        "gva": GVA,
        "keep": {"x": 1},
    }
    out = _strip_gva(src)
    assert out[1] == {}
    assert out[None] == "none-key"
    assert out[b"gva"] == GVA
    assert out["keep"] == {"x": 1}
    assert "gva" not in out
    assert not _contains_gva_payload({k: v for k, v in out.items() if k != b"gva"})

    # The dashboard only reads the exact string key. Non-string aliases must
    # not become a renderable GVA path.
    imp = _implied(solver_meta=out)
    text = ValuationReportBuilder._implied_section(imp)
    assert "增长价值归因" not in text
    assert "合计" not in text


# ---------------------------------------------------------------------------
# 4. Depth greater than 256
# ---------------------------------------------------------------------------

def test_depth_beyond_256_terminates_with_marker_and_no_gva():
    node = {"gva": GVA}
    for _ in range(300):
        node = {"n": node}
    out = _strip_gva(node)
    assert "<unsupported>" in str(out)
    assert not _contains_gva_payload(out)
    # Caller-owned metadata is not mutated.
    probe = node
    for _ in range(300):
        probe = probe["n"]
    assert probe == {"gva": GVA}


def test_suppress_refused_solver_meta_at_depth_beyond_256_fails_closed():
    node = {"gva": GVA}
    for _ in range(300):
        node = {"n": node}
    out = _suppress_refused_solver_meta(node)
    assert isinstance(out, dict)
    assert not _contains_gva_payload(out)
    assert "<unsupported>" in str(out)


# ---------------------------------------------------------------------------
# 5. Mutual recursion
# ---------------------------------------------------------------------------

def test_mutual_recursion_terminates_and_original_cycle_is_unchanged():
    a = {"keep": 1}
    b = {"gva": GVA, "a": a}
    a["b"] = b

    out = _strip_gva(a)
    assert not _contains_gva_payload(out)
    assert "<unsupported>" in str(out)
    # Original cyclic objects remain unchanged.
    assert a["b"] is b
    assert b["a"] is a
    assert b["gva"] == GVA


# ---------------------------------------------------------------------------
# 6. Dashboard exact-gate regression
# ---------------------------------------------------------------------------

def _implied(**overrides):
    values = dict(
        current_price=100.0,
        reverse_dcf_status="Solved",
        final_status="SOLVED",
        qualified=True,
        diagnostic_only=False,
        sec_evidence_enforced=True,
        sec_evidence_status="SEC_EVIDENCE_QUALIFIED",
        sec_evidence_verified=True,
        implied_fcf_cagr=0.20,
        implied_fcf_cagr_y1_to_yn=0.20,
        implied_fcf_cagr_ttm_to_yn=0.21,
        implied_revenue_cagr=0.25,
        implied_base_cagr_is_bound=False,
        implied_operating_margin=0.30,
        implied_operating_margin_status="Solved",
        implied_fcf_margin=0.25,
        implied_fcf_margin_status="Solved",
        implied_wacc=0.09,
        implied_wacc_status="Solved",
        implied_terminal_growth=0.02,
        implied_terminal_growth_status="Solved",
        solver_meta={"growth_value_attribution": GVA, "other": {"x": 1}},
    )
    values.update(overrides)
    return ImpliedExpectations(**values)


@pytest.mark.parametrize(
    "sec_enforced,qualified,expected",
    [
        (True, True, True),
        ("True", True, False),
        (True, "True", False),
        (1, True, False),
        (True, 1, False),
        (None, True, False),
        (True, None, False),
        (False, True, False),
        (True, False, False),
    ],
)
def test_dashboard_requires_exact_boolean_true_pair(sec_enforced, qualified, expected):
    text = ValuationReportBuilder._implied_section(
        _implied(sec_evidence_enforced=sec_enforced, qualified=qualified)
    )
    assert ("增长价值归因" in text) is expected


def test_dashboard_missing_flags_do_not_render_gva():
    imp = _implied()
    # Remove both flags from the caller-visible object; dataclass defaults are
    # None/False, which must fail closed.
    imp.sec_evidence_enforced = None
    imp.qualified = False
    text = ValuationReportBuilder._implied_section(imp)
    assert "增长价值归因" not in text


def test_dashboard_valid_qualified_result_retains_gva():
    text = ValuationReportBuilder._implied_section(_implied())
    assert "增长价值归因" in text
