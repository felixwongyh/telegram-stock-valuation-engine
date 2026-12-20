"""T174 — conservative SEC D&A concept disambiguation (M3 composer).

Reproduces the T173 AAPL ambiguity (combined ``DepreciationDepletionAndAmortization``
vs pure ``Depreciation`` at the same annual period) with offline fixtures and proves
the scoped selection policy: combined measure selected; pure depreciation is never a
substitute and never summed; conflicting combined concepts remain ambiguous.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from analysis.sec_concept_mapping_composer import (
    CompositionStatus,
    compose_metric_observations,
)
from data.filing_facts import FilingFactObservation, SecProvenance
from tests.test_t55_sec_concept_mapping_composer import _fact

# T173 AAPL FY2026 (captured evidence): same accession / period, unit USD.
_END = date(2026, 9, 26)
_START = date(2025, 9, 28)
_ACCN = "0000320193-26-000026"
_FILED = date(2026, 11, 3)
_AVAIL = datetime(2026, 12, 1, 0, tzinfo=timezone.utc)  # safely after filed floor
_DDA = 13_423_000_000.0       # DepreciationDepletionAndAmortization (combined)
_DEP = 8_700_000_000.0        # Depreciation (component)


def _aapl(concept, value, *, unit="USD", frame="CY2026", period_end=_END,
          period_start=_START):
    prov = SecProvenance(
        cik="0000320193", accession_number=_ACCN, form="10-K", filed=_FILED,
        period_end=period_end, concept=concept, unit=unit,
        source_evidence_id="ev", source_sha256="a" * 64, frame=frame,
        period_start=period_start,
    )
    return FilingFactObservation(provenance=prov, value=value, availability=_AVAIL)


def _has_status(res, status):
    return any(r.status is status for r in res.refusals)


def _has_code(res, code):
    return any(code in (r.reason_codes or ()) for r in res.refusals)


# --------------------------------------------------------------------------- #
# Positive selection
# --------------------------------------------------------------------------- #
def test_combined_selected_when_component_present():
    res = compose_metric_observations([
        _aapl("us-gaap:DepreciationDepletionAndAmortization", _DDA),
        _aapl("us-gaap:Depreciation", _DEP),
    ])
    facts = res.annual.get("depreciation_amortization")
    assert facts is not None and len(facts) == 1
    assert facts[0].value == _DDA
    assert not _has_status(res, CompositionStatus.AMBIGUOUS_SELECTION)


def test_combined_and_component_never_summed():
    res = compose_metric_observations([
        _aapl("us-gaap:DepreciationDepletionAndAmortization", _DDA),
        _aapl("us-gaap:Depreciation", _DEP),
    ])
    values = [f.value for f in res.annual["depreciation_amortization"]]
    assert values == [_DDA]
    assert _DDA + _DEP not in values


def test_aapl_t173_combination_regression():
    # Exact captured T173 combination -> combined selected, component ignored.
    res = compose_metric_observations([
        _aapl("us-gaap:Depreciation", _DEP),
        _aapl("us-gaap:DepreciationDepletionAndAmortization", _DDA),
    ])
    facts = res.annual["depreciation_amortization"]
    assert len(facts) == 1 and facts[0].value == _DDA


def test_two_combined_same_value_selected():
    res = compose_metric_observations([
        _aapl("us-gaap:DepreciationDepletionAndAmortization", _DDA),
        _aapl("us-gaap:DepreciationAndAmortization", _DDA),
    ])
    facts = res.annual.get("depreciation_amortization")
    assert facts is not None and len(facts) == 1 and facts[0].value == _DDA


# --------------------------------------------------------------------------- #
# Component never substitutes; missing combined refused
# --------------------------------------------------------------------------- #
def test_pure_depreciation_does_not_replace_combined():
    res = compose_metric_observations([_aapl("us-gaap:Depreciation", _DEP)])
    assert "depreciation_amortization" not in res.annual
    assert _has_code(res, "COMBINED_DA_MISSING")


def test_different_period_component_cannot_be_substituted():
    other_end = date(2025, 9, 27)
    res = compose_metric_observations([
        _aapl("us-gaap:Depreciation", _DEP, period_end=other_end,
              period_start=date(2024, 9, 28)),
    ])
    assert "depreciation_amortization" not in res.annual
    assert _has_code(res, "COMBINED_DA_MISSING")


# --------------------------------------------------------------------------- #
# Ambiguity / unit / dimension fail-closed
# --------------------------------------------------------------------------- #
def test_multiple_conflicting_combined_ambiguous():
    res = compose_metric_observations([
        _aapl("us-gaap:DepreciationDepletionAndAmortization", _DDA),
        _aapl("us-gaap:DepreciationAndAmortization", _DDA - 1.0),
    ])
    assert "depreciation_amortization" not in res.annual
    assert _has_status(res, CompositionStatus.AMBIGUOUS_SELECTION)


def test_incompatible_unit_rejected():
    res = compose_metric_observations([
        _aapl("us-gaap:DepreciationDepletionAndAmortization", _DDA, unit="GBP"),
    ])
    assert "depreciation_amortization" not in res.annual
    assert _has_status(res, CompositionStatus.UNIT_INCOMPATIBLE)


def test_dimensional_context_rejected():
    res = compose_metric_observations([
        _aapl("us-gaap:DepreciationDepletionAndAmortization", _DDA, frame="CY2026Q4I-Segment"),
    ])
    assert "depreciation_amortization" not in res.annual
    assert _has_status(res, CompositionStatus.DIMENSIONAL_CONTEXT_UNSUPPORTED)


def test_combined_with_dimensional_plus_clean_component_still_selects_clean_combined():
    # A dimensional combined fact is refused; the clean combined fact remains eligible.
    res = compose_metric_observations([
        _aapl("us-gaap:DepreciationDepletionAndAmortization", _DDA, frame="CY2026Q4I-Segment"),
        _aapl("us-gaap:DepreciationDepletionAndAmortization", _DDA),
        _aapl("us-gaap:Depreciation", _DEP),
    ])
    facts = res.annual.get("depreciation_amortization")
    assert facts is not None and len(facts) == 1 and facts[0].value == _DDA


# --------------------------------------------------------------------------- #
# Generic path unchanged (non-D&A ambiguity still fails closed)
# --------------------------------------------------------------------------- #
def test_generic_metric_ambiguity_unchanged():
    res = compose_metric_observations([
        _fact("us-gaap:Revenues", 100.0),
        _fact("us-gaap:SalesRevenueNet", 90.0),
    ])
    assert "revenue" not in res.annual
    assert _has_status(res, CompositionStatus.AMBIGUOUS_SELECTION)
