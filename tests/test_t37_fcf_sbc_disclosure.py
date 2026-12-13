"""T37 — R-4: SBC-adjusted FCF must be disclosed, never labelled as raw FCF."""

from __future__ import annotations

from tests.audit import test_t18_a04_valuation_qualification as t18
from analysis.valuation_input_identity import valuation_data_fingerprint


def test_sbc_adjusted_fcf_is_disclosed_separately_from_raw():
    data = t18._model_data()
    data.ttm.stock_based_compensation = 8_000_000_000.0
    result = t18._run(data, None)
    method = result.breakdown["fcf_methodology"]
    assert method["sbc_applied"] is True
    assert method["raw_reported_fcf"] is not None
    assert method["sbc_adjusted_fcf"] is not None
    assert method["raw_reported_fcf"] != method["sbc_adjusted_fcf"]
    # The adjusted figure is labelled as such — never "raw reported FCF".
    assert method["sbc_adjusted_fcf"] == result.breakdown["base_fcf"]


def test_projection_vs_reported_names_the_basis():
    data = t18._model_data()
    data.ttm.stock_based_compensation = 8_000_000_000.0
    result = t18._run(data, None)
    pv = result.breakdown.get("projection_vs_reported_fcf")
    assert pv is not None
    assert pv["reported_ttm_basis"] == "sbc_adjusted"
    assert pv["reported_ttm_raw"] is not None
    assert pv["reported_ttm_raw"] != pv["reported_ttm_sbc_adjusted"]


def test_no_sbc_means_raw_equals_adjusted_and_basis_is_raw():
    data = t18._model_data()
    data.ttm.stock_based_compensation = 0.0
    result = t18._run(data, None)
    method = result.breakdown["fcf_methodology"]
    assert method["sbc_applied"] is False
    assert method["raw_reported_fcf"] == method["sbc_adjusted_fcf"]


def test_changing_sbc_changes_the_bound_input_identity():
    # A different SBC treatment must not reuse an attestation bound to the old
    # data snapshot: the valuation-input fingerprint changes with SBC.
    with_sbc = t18._model_data()
    with_sbc.ttm.stock_based_compensation = 8_000_000_000.0
    without_sbc = t18._model_data()
    without_sbc.ttm.stock_based_compensation = 0.0
    fp_with = valuation_data_fingerprint(with_sbc, valuation_cutoff=t18.CUTOFF)
    fp_without = valuation_data_fingerprint(without_sbc, valuation_cutoff=t18.CUTOFF)
    assert fp_with != fp_without


def test_methodology_states_definition_and_solve_basis():
    data = t18._model_data()
    result = t18._run(data, None)
    method = result.breakdown["fcf_methodology"]
    assert "operating_cash_flow" in method["definition"]
    assert "operating margin" in method["solve_basis"]
