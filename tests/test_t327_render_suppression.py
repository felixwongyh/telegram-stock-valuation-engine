"""T327 — field-level Dashboard and final-report suppression for F-3 refusals.

T326 confirmed the constituent-identity refusal at the Gate. This module closes
the remaining evidence gap: an actual production Pipeline F-3 refusal must not
leak numeric valuation output through the Dashboard/report rendering path.

The report text produced here comes from the real Pipeline + real report
builder (``tests.test_t281_requirement_mutation_guard._run_real_report``), and
the structured view comes from the real Dashboard sanitizer
(``reporting.dashboard._safe_result_view``).
"""

from __future__ import annotations

import dataclasses

import tests.test_t281_requirement_mutation_guard as T281
import tests.test_t319_f2_f3_amendments as T319

from reporting.dashboard import _safe_result_view

# Keys whose numeric value would constitute a leaked valuation/implied/GVA total.
_NUMERIC_VALUATION_MARKERS = (
    "value_per_share",
    "per_share",
    "intrinsic",
    "fair_value",
    "median_value",
    "implied_revenue_cagr",
    "implied_fcf",
    "fcf_cagr",
    "gva",
    "growth_value",
    "solver_meta",
    "ttm_value",
)

# Text fragments that must never appear in a refused report.
_FORBIDDEN_REPORT_FRAGMENTS = (
    "211915000000",
    "211,915,000,000",
    "211.9",
    "Implied Revenue CAGR",
    "implied_fcf",
    "growth_value_attribution",
    "GVA",
    "solver_meta",
    "per share",
    "📊",
)


def _numeric_valuation_leaves(node, path="view"):
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            child = f"{path}.{key}"
            low = str(key).lower()
            if (
                any(marker in low for marker in _NUMERIC_VALUATION_MARKERS)
                and isinstance(value, (int, float))
                and not isinstance(value, bool)
            ):
                found.append((child, value))
            found.extend(_numeric_valuation_leaves(value, child))
    elif isinstance(node, (list, tuple)):
        for index, value in enumerate(node):
            found.extend(_numeric_valuation_leaves(value, f"{path}[{index}]"))
    return found


def _as_mapping(view):
    if isinstance(view, dict):
        return view
    if dataclasses.is_dataclass(view):
        return dataclasses.asdict(view)
    attrs = getattr(view, "__dict__", None)
    return attrs if isinstance(attrs, dict) else {}


def test_refused_report_contains_no_numeric_valuation(monkeypatch, msft_data):
    bad = T319._same_total_substitution(T319._valid_req(msft_data))
    text = T281._run_real_report(monkeypatch, msft_data, bad)

    # The refusal is explicit and named.
    assert "SEC EVIDENCE REFUSAL" in text
    assert "TTM_SOURCE_CONSTITUENT_MISMATCH" in text

    leaked = [frag for frag in _FORBIDDEN_REPORT_FRAGMENTS if frag in text]
    assert leaked == [], f"refused report leaked: {leaked}"


def test_dashboard_view_drops_numeric_valuation_on_refusal(msft_data):
    from classification.classifier import BusinessClassifier
    from models.reverse_dcf import ReverseDCFModel

    bad = T319._same_total_substitution(T319._valid_req(msft_data))
    profile = BusinessClassifier().classify(msft_data)
    result = ReverseDCFModel().calculate(
        msft_data,
        profile,
        sec_evidence=bad,
        sec_request_context=getattr(bad, "_test_context", None),
    )
    assert result.value_per_share is None

    view = _safe_result_view(result)
    assert getattr(view, "value_per_share", None) is None
    assert _numeric_valuation_leaves(_as_mapping(view)) == []


def test_qualified_control_report_keeps_numeric_valuation(monkeypatch, msft_data):
    good = T319._valid_req(msft_data)
    text = T281._run_real_report(monkeypatch, msft_data, good)

    # The success presentation is not accidentally suppressed ...
    assert "📊" in text
    assert "SEC EVIDENCE REFUSAL" not in text
    # ... and the refusal reason does not appear.
    assert "TTM_SOURCE_CONSTITUENT_MISMATCH" not in text


def test_qualified_control_dashboard_view_keeps_numeric_value(msft_data):
    from classification.classifier import BusinessClassifier
    from models.reverse_dcf import ReverseDCFModel

    good = T319._valid_req(msft_data)
    profile = BusinessClassifier().classify(msft_data)
    result = ReverseDCFModel().calculate(
        msft_data,
        profile,
        sec_evidence=good,
        sec_request_context=getattr(good, "_test_context", None),
    )
    assert result.value_per_share is not None

    view = _safe_result_view(result)
    assert getattr(view, "value_per_share", None) is not None
    assert _numeric_valuation_leaves(_as_mapping(view)) != []
