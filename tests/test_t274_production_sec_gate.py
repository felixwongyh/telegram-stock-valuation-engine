"""T274 — production Reverse DCF SEC evidence gate enforcement (A–H).

Offline deterministic evidence. Validates enforcement mechanics; does NOT
establish SEC-origin authenticity or companyfacts authentication.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.sec_evidence_acquisition import SecEvidenceAcquirer
from analysis.sec_evidence_gate import (
    SecEvidencePolicy,
    SecEvidenceRequirement,
    enforce_production_sec_evidence,
)
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.reverse_dcf import ReverseDCFModel
from models.router import ModelRouter

import tests._t333s_production_fixture as _PF

CIK = "320193"
ACC = "0000320193-26-000020"
FORM = "10-Q"
FILED = "2026-07-31"
DOC = "aapl.htm"
INST = "aapl_htm.xml"


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _fetch(*, fail=None):
    def fetch(url):
        if fail and fail in url:
            raise RuntimeError("network failure")
        if url.endswith(f"CIK{CIK.zfill(10)}.json"):
            return json.dumps({"cik": CIK, "filings": {"recent": {
                "accessionNumber": [ACC], "form": [FORM], "filingDate": [FILED],
                "primaryDocument": [DOC]}}}).encode()
        if url.endswith("index.json"):
            return json.dumps({"directory": {"item": [{"name": INST, "type": "EX-101.INS"}]}}).encode()
        if url.endswith(DOC):
            return b"<html>primary</html>"
        if url.endswith(INST):
            return b"<xbrl>instance</xbrl>"
        raise RuntimeError("404")
    return fetch


def _comp(ttm_value):
    c = SimpleNamespace(cik=CIK, accession_number=ACC, form=FORM, role="current_ytd")
    return SimpleNamespace(composition=SimpleNamespace(composition=SimpleNamespace(
        value=float(ttm_value), constituents=(c,))))


def _req(data, *, policy=SecEvidencePolicy.ENABLED, fail=None, fiscal=True):
    return SecEvidenceRequirement(
        policy=policy,
        composition_with_selection=_comp(data.ttm.revenue),
        acquirer=SecEvidenceAcquirer(_fetch(fail=fail)),
        fiscal_progression_ok=fiscal,
    )


def _profile(data):
    return BusinessClassifier().classify(data)


def test_a_selection_less_legacy_composition_is_refused_at_production_boundary(msft_data):
    # T333: a selection-less / date-less legacy composition (no FY/CUR/PY records,
    # no capability, no derivable fiscal state) can no longer be authorized at the
    # production boundary. This replaces the earlier assertion that encoded the O1
    # bypass (a caller fiscal flag + bare acquirer reaching QUALIFIED).
    profile = _profile(msft_data)
    res = ReverseDCFModel().calculate(msft_data, profile, sec_evidence=_req(msft_data))
    assert res.breakdown["sec_evidence"]["sec_enforced"] is True
    assert res.breakdown["sec_evidence"]["qualified"] is False
    assert res.status is SolverStatus.INSUFFICIENT_DATA
    assert res.value_per_share is None
    assert res.breakdown["sec_evidence"]["refusal"] in {
        "TTM_SELECTION_RECORDS_MISSING", "FISCAL_PROGRESSION_REQUIRED",
    }


def test_b_production_rejected_evidence_no_numeric(msft_data):
    # T335: genuine acquisition failure with an *unchanged* capability binding
    # (same acquirer object/id/state, refused acquisitions) exercises the
    # acquisition path and its exact production refusal code.
    profile = _profile(msft_data)
    req = _PF.failing_acquisition_requirement(msft_data)
    res = ReverseDCFModel().calculate(
        msft_data, profile, sec_evidence=req,
        sec_request_context=_PF.context(req),
    )
    assert res.status is SolverStatus.INSUFFICIENT_DATA
    assert res.value_per_share is None
    assert res.breakdown["sec_evidence"]["qualified"] is False
    assert res.breakdown["sec_evidence"]["refusal"] == "SEC_EVIDENCE_REJECTED"


def test_b2_acquirer_binding_mismatch_is_refused_separately(msft_data):
    # A swapped acquirer without re-signing is an acquirer-binding mismatch, a
    # distinct refusal from genuine acquisition failure.
    profile = _profile(msft_data)
    req = _PF.acquirer_replaced_requirement(msft_data)
    res = ReverseDCFModel().calculate(
        msft_data, profile, sec_evidence=req,
        sec_request_context=_PF.context(req),
    )
    assert res.status is SolverStatus.INSUFFICIENT_DATA
    assert res.value_per_share is None
    assert res.breakdown["sec_evidence"]["qualified"] is False
    assert res.breakdown["sec_evidence"]["refusal"] == "TTM_ACQUIRER_MISMATCH"



def test_b3_production_valid_evidence_independently_qualifies(msft_data):
    # T335 (A2): restore the focused positive control — a valid, correctly bound
    # production requirement qualifies through the real Gate and the Reverse DCF
    # model sees a qualified, numeric result at the market price.
    profile = _profile(msft_data)
    req = _PF.production_requirement(msft_data)
    ctx = _PF.context(req)

    decision = enforce_production_sec_evidence(
        req, expected_ttm_value=float(msft_data.ttm.revenue),
        expected_request_identity=ctx.request_identity, request_context=ctx,
    )
    assert decision.qualified is True
    assert decision.refusal == ""
    assert decision.ttm_value == pytest.approx(msft_data.ttm.revenue)

    res = ReverseDCFModel().calculate(
        msft_data, profile, sec_evidence=req, sec_request_context=ctx,
    )
    assert res.breakdown["sec_evidence"]["sec_enforced"] is True
    assert res.breakdown["sec_evidence"]["qualified"] is True
    assert res.value_per_share == pytest.approx(msft_data.market.current_price)


def test_c_production_missing_policy_fails_closed(msft_data):
    profile = _profile(msft_data)
    res = ReverseDCFModel().calculate(
        msft_data, profile, sec_evidence=SecEvidenceRequirement(policy=None))
    assert res.status is SolverStatus.INSUFFICIENT_DATA
    assert res.breakdown["sec_evidence"]["status"] == "POLICY_MISSING"


def test_d_legacy_path_explicitly_not_enforced(msft_data):
    profile = _profile(msft_data)
    res = ReverseDCFModel().calculate(msft_data, profile)
    assert res.breakdown["sec_evidence"]["sec_enforced"] is False
    assert res.breakdown["sec_evidence"]["status"] == "LEGACY_NOT_ENFORCED"


def test_e_lower_level_legacy_cannot_be_mistaken_for_enforced(msft_data):
    # A legacy result is labelled non-enforced; an enforcing request with no
    # evidence fails closed rather than falling back to a legacy numeric.
    dec = enforce_production_sec_evidence(SecEvidenceRequirement(policy=SecEvidencePolicy.ENABLED))
    assert dec.enforced is True and dec.qualified is False and dec.refusal == "MISSING_EVIDENCE"


def test_f_forged_requirement_flag_not_trusted(msft_data):
    forged = SimpleNamespace(policy=SecEvidencePolicy.ENABLED, qualified=True,
                             composition_with_selection=None, acquirer=None)
    dec = enforce_production_sec_evidence(forged)
    assert dec.qualified is False and dec.refusal == "MISSING_EVIDENCE"


def test_g_forged_binding_rejected_through_gate(msft_data):
    class Forged:
        pass
    req = SecEvidenceRequirement(
        policy=SecEvidencePolicy.ENABLED, composition_with_selection=_comp(msft_data.ttm.revenue),
        acquirer=SimpleNamespace(acquire=lambda *a, **k: SimpleNamespace(
            ok=True, status=SimpleNamespace(value="ACQUIRED"), submissions_source="recent",
            primary_binding=Forged(), instance_binding=Forged(),
            refusal_code=None)),
        fiscal_progression_ok=True)
    dec = enforce_production_sec_evidence(req)
    assert dec.qualified is False and dec.enforced is True


def test_h_router_threads_sec_evidence(msft_data):
    profile = _profile(msft_data)
    router = ModelRouter()
    res = router.run_single(msft_data, profile, "ReverseDCF",
                            sec_evidence=_req(msft_data, fail="/submissions/"))
    assert res is not None
    assert res.status is SolverStatus.INSUFFICIENT_DATA
    assert res.breakdown["sec_evidence"]["sec_enforced"] is True
