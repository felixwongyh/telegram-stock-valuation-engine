"""Economic-validity clauses for the Reverse DCF SOLVED gate.

A converged root is not a financial result. These tests pin the three economic
conditions that the live campaign showed were missing: positive base FCF,
projection/reported FCF caliber reconciliation, and non-extreme growth.
"""

from __future__ import annotations

from config import GrowthBandVerdict
from models.reverse_dcf import ReverseDCFModel


def _gate(base_fcf, gap, verdict="SOLVED_WITHIN_BASE_BAND"):
    return ReverseDCFModel()._economic_solved_gate(
        base_fcf=base_fcf,
        fcf_reconciliation_gap=gap,
        growth_band_verdict=verdict,
    )


def test_positive_base_and_reconciled_fcf_pass():
    assert _gate(1_000.0, 0.05) == []


def test_negative_base_fcf_is_rejected():
    assert "positive_base_fcf" in _gate(-1.0, 0.05)


def test_zero_or_missing_base_fcf_is_rejected():
    assert "positive_base_fcf" in _gate(0.0, 0.05)
    assert "positive_base_fcf" in _gate(None, 0.05)


def test_missing_reconciliation_evidence_is_rejected():
    assert "fcf_reconciliation_unverified" in _gate(1_000.0, None)


def test_material_fcf_caliber_mismatch_is_rejected():
    assert "fcf_caliber_mismatch" in _gate(1_000.0, 0.51)
    assert "fcf_caliber_mismatch" not in _gate(1_000.0, 0.50)


def test_extreme_implied_growth_is_rejected():
    failures = _gate(1_000.0, 0.05, GrowthBandVerdict.EXTREME_GROWTH.value)
    assert "extreme_implied_growth" in failures


def test_live_campaign_false_solved_shapes_are_rejected():
    # MSFT 144%, GOOGL 984% with negative base, META 3285%.
    assert "fcf_caliber_mismatch" in _gate(47_401_000_000.0, 1.4436)
    assert "positive_base_fcf" in _gate(-10_662_000_000.0, 9.8411)
    assert "fcf_caliber_mismatch" in _gate(1_706_000_000.0, 32.8465)
