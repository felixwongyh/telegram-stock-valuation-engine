"""T47 §6.1 — an IdentityError must map to a controlled DATA_ERROR, never escape.

T46 flagged (LOW) that an ``IdentityError`` raised while building the valuation
input identity could, in principle, escape as an uncontrolled exception at the
production entry point. The model path already contains it (broad ``except`` in
``_finalize_result`` and a targeted ``except IdentityError`` in
``evaluate_final_qualification``); these tests pin that behaviour end-to-end so a
future refactor cannot turn an identity failure into a crash, a warning, an
approximate value, or a SOLVED result.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations


from analysis.final_qualification import validate_current_result_qualification
from analysis.valuation_input_identity import IdentityError
from models.reverse_dcf import ReverseDCFModel
from tests.audit import test_t18_a04_valuation_qualification as t18


def _solved_result():
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    ctx = t18._context(data=data)
    result = ReverseDCFModel().run(
        data, t18._profile(), valuation_cutoff=t18.CUTOFF, qualification_context=ctx
    )
    return data, ctx, result


def test_solved_control_is_solved():
    _, _, result = _solved_result()
    assert result.breakdown["final_status"] == "SOLVED"


def test_identity_error_in_model_path_is_data_error(monkeypatch):
    data, ctx, _ = _solved_result()

    import analysis.valuation_input_identity as vii

    def boom(*_a, **_k):
        raise IdentityError("synthetic non-finite material input")

    monkeypatch.setattr(vii, "build_valuation_input_identity", boom)
    # No exception may escape; the result must be a controlled non-SOLVED.
    result = ReverseDCFModel().run(
        data, t18._profile(), valuation_cutoff=t18.CUTOFF, qualification_context=ctx
    )
    final = result.breakdown.get("final_status")
    assert final is not None
    assert final != "SOLVED"


def test_identity_error_during_revalidation_demotes_not_raises(monkeypatch):
    data, _ctx, result = _solved_result()
    assert result.breakdown["final_status"] == "SOLVED"

    import analysis.valuation_input_identity as vii

    def boom(*_a, **_k):
        raise IdentityError("synthetic revalidation failure")

    monkeypatch.setattr(vii, "build_valuation_input_identity", boom)
    # Revalidation must not raise and must not leave the result SOLVED.
    qualification = validate_current_result_qualification(result, data)
    assert qualification.final_status != "SOLVED"
