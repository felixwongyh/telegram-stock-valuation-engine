"""T277 — independent Pipeline verification and report-boundary integrity.

Offline deterministic acquisition. The tests exercise the real
ValuationPipeline, the authoritative T274 gate, and the report boundary.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.expectation import ExpectationAnalyzer
from analysis.model_agreement import ModelAgreementAnalyzer
from analysis.production_sec_evidence import (
    ProductionSecEvidenceUnavailable,
    _ConstituentBoundAcquirer,
)
from analysis.sec_evidence_acquisition import SecEvidenceAcquirer
from analysis.sec_evidence_gate import SecEvidencePolicy, SecEvidenceRequirement
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.base import ValuationResult
from models.reverse_dcf import ReverseDCFModel
from reporting.dashboard import ValuationReportBuilder
from telegram_bot.telegram_bot import ValuationPipeline

CIK = "789019"
ACC = "0001193125-26-436133"
FORM = "10-Q"
FILED = "2026-10-28"
DOC = "msft-20260930.htm"
INST = "msft-20260930_htm.xml"
CUTOFF = __import__("datetime").datetime(
    2026, 12, 23, tzinfo=__import__("datetime").timezone.utc
)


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


def _comp(value):
    c = SimpleNamespace(cik=CIK, accession_number=ACC, form=FORM, role="current_ytd")
    return SimpleNamespace(composition=SimpleNamespace(composition=SimpleNamespace(
        value=float(value), constituents=(c,))))


def _req(data, *, fail=None, value=None, fiscal=True):
    return SecEvidenceRequirement(
        policy=SecEvidencePolicy.ENABLED,
        composition_with_selection=_comp(data.ttm.revenue if value is None else value),
        acquirer=SecEvidenceAcquirer(_fetch(fail=fail)),
        fiscal_progression_ok=fiscal,
    )


class _FakeYF:
    def __init__(self, data):
        self._data = data

    async def get_financial_data(self, ticker):
        return self._data


class _FakeClassifier:
    def classify(self, data):
        return BusinessClassifier().classify(data)


class _FakeRouter:
    def __init__(self, results):
        self.results = results
        self.kwargs = None

    def run_all(self, data, profile, **kwargs):
        self.kwargs = kwargs
        return self.results


@pytest.fixture
def seams(monkeypatch, msft_data):
    import data as data_pkg
    import classification.ml_classifier as cls_mod
    import models.router as router_mod

    monkeypatch.setattr(data_pkg, "YahooFinanceProvider", lambda: _FakeYF(msft_data))
    monkeypatch.setattr(cls_mod, "MLHybridClassifier", lambda: _FakeClassifier())
    captured = {}

    def fake_report(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return "REPORT"

    monkeypatch.setattr(ValuationReportBuilder, "build_report", staticmethod(fake_report))
    return captured, router_mod


def _run(monkeypatch, msft_data, seams, *, requirement, result):
    captured, router_mod = seams
    import analysis.production_sec_evidence as sec_mod

    monkeypatch.setattr(
        sec_mod, "build_production_sec_evidence_requirement",
        lambda *a, **k: SimpleNamespace(requirement=requirement),
    )
    monkeypatch.setattr(router_mod, "ModelRouter", lambda: _FakeRouter(result))
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    monkeypatch.delenv("UVE_ALLOW_LEGACY_SEC_EVIDENCE", raising=False)
    return asyncio.run(ValuationPipeline.run("MSFT", skip_monte_carlo=True)), captured


def _actual_result(msft_data, requirement):
    profile = BusinessClassifier().classify(msft_data)
    return ReverseDCFModel().calculate(msft_data, profile, sec_evidence=requirement)


def _forged_result(msft_data):
    return ValuationResult(
        model_name="ReverseDCF",
        status=SolverStatus.SOLVED,
        value_per_share=msft_data.market.current_price,
        breakdown={
            "sec_evidence": {
                "sec_enforced": True,
                "status": "SEC_EVIDENCE_QUALIFIED",
                "qualified": True,
                "refusal": "",
                "process_local_attestation": True,
                "sec_origin_authenticated": False,
                "companyfacts_authenticated": False,
            },
            "target_equity_value": msft_data.market.current_price * msft_data.ttm.shares_outstanding,
        },
    )


def test_t276_p1_forged_numeric_with_failing_requirement_is_refused(monkeypatch, msft_data, seams):
    """Original T276 P1: forged flags cannot pass an invalid requirement."""
    text, captured = _run(
        monkeypatch, msft_data, seams,
        requirement=_req(msft_data, fail="/submissions/"),
        result={"ReverseDCF": _forged_result(msft_data)},
    )
    assert "SEC EVIDENCE REFUSAL" in text
    assert "SEC_EVIDENCE_REJECTED" in text
    assert "REPORT" not in text


def test_valid_requirement_cannot_accept_substituted_wrong_numeric(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    forged = _forged_result(msft_data)
    forged.value_per_share = 123.0
    text, captured = _run(
        monkeypatch, msft_data, seams, requirement=req,
        result={"ReverseDCF": forged},
    )
    assert "SEC_RESULT_INPUT_MISMATCH" in text
    assert "REPORT" not in text


def test_model_and_independent_decision_disagreement_refuses(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    result = _actual_result(msft_data, req)
    result.breakdown["sec_evidence"]["qualified"] = False
    text, captured = _run(
        monkeypatch, msft_data, seams, requirement=req,
        result={"ReverseDCF": result},
    )
    assert "SEC_MODEL_DECISION_DISAGREEMENT" in text
    assert "REPORT" not in text


def test_ttm_mismatch_refuses(monkeypatch, msft_data, seams):
    req = _req(msft_data, value=msft_data.ttm.revenue * 1.01)
    result = _actual_result(msft_data, req)
    text, captured = _run(
        monkeypatch, msft_data, seams, requirement=req,
        result={"ReverseDCF": result},
    )
    assert "TTM_VALUE_MISMATCH" in text
    assert "REPORT" not in text


def test_missing_model_evidence_breakdown_refuses(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    result = _actual_result(msft_data, req)
    result.breakdown.pop("sec_evidence")
    text, captured = _run(
        monkeypatch, msft_data, seams, requirement=req,
        result={"ReverseDCF": result},
    )
    assert "SEC_MODEL_DECISION_MISSING" in text
    assert "REPORT" not in text


def test_mutation_after_validation_cannot_reach_report(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    result = _actual_result(msft_data, req)
    original = ModelAgreementAnalyzer.analyze

    def mutate_after_validation(self, model_results, *args, **kwargs):
        model_results["ReverseDCF"].breakdown["target_equity_value"] = -1.0
        return original(self, model_results, *args, **kwargs)

    monkeypatch.setattr(ModelAgreementAnalyzer, "analyze", mutate_after_validation)
    text, captured = _run(
        monkeypatch, msft_data, seams, requirement=req,
        result={"ReverseDCF": result},
    )
    assert "SEC_RESULT_INPUT_MISMATCH" in text
    assert "REPORT" not in text


def test_report_builder_receives_verified_snapshot(monkeypatch, msft_data, seams):
    req = _req(msft_data)
    result = _actual_result(msft_data, req)
    text, captured = _run(
        monkeypatch, msft_data, seams, requirement=req,
        result={"ReverseDCF": result},
    )
    assert "REPORT" in text
    report_results = captured["args"][2]
    rd = report_results["ReverseDCF"]
    assert rd is not result
    assert rd.value_per_share == pytest.approx(msft_data.market.current_price)
    assert rd.breakdown["sec_evidence"]["qualified"] is True


def test_disabled_without_legacy_opt_in_fails_closed(monkeypatch, msft_data, seams):
    monkeypatch.setenv("UVE_SEC_EVIDENCE_ENFORCEMENT", "DISABLED")
    monkeypatch.delenv("UVE_ALLOW_LEGACY_SEC_EVIDENCE", raising=False)
    text = asyncio.run(ValuationPipeline.run("MSFT", skip_monte_carlo=True))
    assert "SEC_POLICY_INVALID" in text
    assert "REPORT" not in text


def test_duplicate_constituent_identity_is_deterministic_or_refused():
    c1 = SimpleNamespace(cik=CIK, accession_number=ACC, form=FORM, filed=FILED)
    c2 = SimpleNamespace(cik=CIK, accession_number=ACC, form=FORM, filed=FILED)
    comp = SimpleNamespace(composition=SimpleNamespace(composition=SimpleNamespace(
        constituents=(c1, c2)
    )))
    _ConstituentBoundAcquirer(SecEvidenceAcquirer(_fetch()), comp)
    c3 = SimpleNamespace(cik=CIK, accession_number=ACC, form="10-K", filed=FILED)
    comp2 = SimpleNamespace(composition=SimpleNamespace(composition=SimpleNamespace(
        constituents=(c1, c3)
    )))
    with pytest.raises(ProductionSecEvidenceUnavailable) as exc:
        _ConstituentBoundAcquirer(SecEvidenceAcquirer(_fetch()), comp2)
    assert exc.value.code == "CONFLICTING_CONSTITUENT_IDENTITY"


def test_expectation_direct_call_is_visibly_legacy(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    implied = ExpectationAnalyzer().implied_expectations(msft_data, profile)
    assert implied.sec_evidence_enforced is False
    assert implied.sec_evidence_status == "LEGACY_NOT_ENFORCED_DIRECT_CALL"
    assert any("SEC 证据未强制" in n for n in implied.notes)


def test_snapshot_acquirer_reuses_one_result_and_never_retries():
    from analysis.production_sec_evidence import SnapshotSecEvidenceAcquirer

    calls = []

    class Base:
        def acquire(self, cik, accession, **kwargs):
            calls.append((cik, accession, kwargs))
            return SimpleNamespace(ok=False, refusal="TEST")

    snap = SnapshotSecEvidenceAcquirer(Base())
    a = snap.acquire(CIK, ACC, expected_form=FORM, expected_filing_date=FILED)
    b = snap.acquire(CIK, ACC, expected_form=FORM, expected_filing_date=FILED)
    assert a is b
    assert len(calls) == 1


def test_implied_section_renders_legacy_sec_label(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    implied = ExpectationAnalyzer().implied_expectations(msft_data, profile)
    rendered = ValuationReportBuilder._implied_section(implied)
    assert "SEC 证据未强制" in rendered
    assert "LEGACY_NOT_ENFORCED_DIRECT_CALL" in rendered
