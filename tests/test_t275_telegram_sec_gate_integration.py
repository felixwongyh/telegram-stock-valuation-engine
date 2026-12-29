"""T275 — actual Telegram ValuationPipeline SEC evidence gate integration.

Offline deterministic acquisition only. These tests exercise the real
ValuationPipeline and the real T274 Reverse DCF gate; they do not establish SEC
origin or Company Facts authentication.
"""

from __future__ import annotations

import asyncio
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
from models.reverse_dcf import ReverseDCFModel
from reporting.dashboard import ValuationReportBuilder
from telegram_bot.telegram_bot import ValuationPipeline

import tests._t333s_production_fixture as _PF

CIK = "789019"
ACC = "0001193125-26-436133"
FORM = "10-Q"
FILED = "2026-10-28"
DOC = "msft-20260930.htm"
INST = "msft-20260930_htm.xml"
CUTOFF = __import__("datetime").datetime(2026, 12, 23, tzinfo=__import__("datetime").timezone.utc)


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


def _req(data, *, policy=SecEvidencePolicy.ENABLED, fail=None, fiscal=True,
         ttm_value=None):
    return SecEvidenceRequirement(
        policy=policy,
        composition_with_selection=_comp(
            data.ttm.revenue if ttm_value is None else ttm_value
        ),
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


@pytest.fixture
def pipeline_seams(monkeypatch, msft_data):
    import data as data_pkg
    import classification.ml_classifier as cls_mod

    monkeypatch.setattr(data_pkg, "YahooFinanceProvider", lambda: _FakeYF(msft_data))
    monkeypatch.setattr(cls_mod, "MLHybridClassifier", lambda: _FakeClassifier())
    captured = {}

    def fake_report(*args, **kwargs):
        captured["report_args"] = args
        captured["report_kwargs"] = kwargs
        return "REPORT"

    monkeypatch.setattr(ValuationReportBuilder, "build_report", staticmethod(fake_report))
    return captured


def _run(monkeypatch, module, requirement=None, *, error=None):
    def fake_build(*args, **kwargs):
        if error is not None:
            raise error
        return SimpleNamespace(requirement=requirement)

    monkeypatch.setattr(module, "build_production_sec_evidence_requirement", fake_build)
    # T335: bind the pipeline's freshly-created issuance context to the
    # requirement's own context so a genuine production capability verifies.
    _ctx = _PF.context(requirement) if requirement is not None else None
    if _ctx is not None:
        import analysis.ttm_production_identity as _ttm_ident
        monkeypatch.setattr(
            _ttm_ident, "new_production_issuance_context", lambda **k: _ctx
        )
    return asyncio.run(ValuationPipeline.run("MSFT", skip_monte_carlo=True))


def test_production_bot_refuses_selection_less_legacy_requirement(monkeypatch, msft_data, pipeline_seams):
    # T333: the production pipeline boundary fails closed for a selection-less /
    # date-less legacy requirement instead of qualifying it (O1 closure).
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    import analysis.production_sec_evidence as mod

    text = _run(monkeypatch, mod, _req(msft_data))
    assert "SEC 证据强制校验拒绝" in text
    assert "REPORT" not in text
    assert "每股估值" not in text or "未返回任何每股估值" in text


def test_missing_evidence_refuses_without_numeric_report(monkeypatch, msft_data, pipeline_seams):
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    import analysis.production_sec_evidence as mod

    req = SecEvidenceRequirement(policy=SecEvidencePolicy.ENABLED)
    text = _run(monkeypatch, mod, req)
    assert "SEC 证据强制校验拒绝" in text
    assert "SEC 证据拒绝" in text
    assert "REPORT" not in text
    assert "每股估值" not in text or "未返回任何每股估值" in text


def test_invalid_evidence_refuses_without_numeric_report(monkeypatch, msft_data, pipeline_seams):
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    import analysis.production_sec_evidence as mod

    text = _run(monkeypatch, mod, _req(msft_data, fail="/submissions/"))
    assert "SEC 证据强制校验拒绝" in text
    assert "REPORT" not in text


def test_missing_fiscal_progression_proof_refuses(monkeypatch, msft_data, pipeline_seams):
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    import analysis.production_sec_evidence as mod

    text = _run(monkeypatch, mod, _req(msft_data, fiscal=False))
    assert "SEC 证据强制校验拒绝" in text
    assert "FISCAL" in text or "SEC_EVIDENCE_REJECTED" in text
    assert "REPORT" not in text


def test_conflicting_composition_and_expected_ttm_refuses(monkeypatch, msft_data, pipeline_seams):
    # With a selection-less legacy composition the production boundary refuses
    # before value reconciliation. The exact TTM_VALUE_MISMATCH path is covered by
    # the production-shaped controls below (not by this legacy fixture).
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    import analysis.production_sec_evidence as mod

    text = _run(monkeypatch, mod, _req(msft_data, ttm_value=msft_data.ttm.revenue * 1.01))
    assert "SEC 证据强制校验拒绝" in text
    assert "REPORT" not in text


def test_conflicting_expected_ttm_is_exact_ttm_value_mismatch(msft_data):
    # T335 (A1): production-shaped positive control for the expected-TTM
    # comparison. The SAME qualified requirement is first shown to qualify with
    # the matching expected TTM (so the later refusal cannot be an earlier
    # unrelated gate), then only the expected TTM is perturbed.
    req = _PF.production_requirement(msft_data)
    ctx = _PF.context(req)
    value = float(req.composition_with_selection.composition.composition.value)
    assert value == pytest.approx(msft_data.ttm.revenue)

    qualified = enforce_production_sec_evidence(
        req, expected_ttm_value=value,
        expected_request_identity=ctx.request_identity, request_context=ctx,
    )
    assert qualified.qualified is True
    assert qualified.refusal == ""
    assert qualified.ttm_value == pytest.approx(msft_data.ttm.revenue)

    mismatch = enforce_production_sec_evidence(
        req, expected_ttm_value=value * 1.01,
        expected_request_identity=ctx.request_identity, request_context=ctx,
    )
    assert mismatch.qualified is False
    assert mismatch.refusal == "TTM_VALUE_MISMATCH"
    assert mismatch.ttm_value is None


def test_acquisition_failure_cannot_fallback(monkeypatch, msft_data, pipeline_seams):
    # T335 (A3): genuine acquisition failure with the capability binding intact
    # (same acquirer object/id/state, refused acquisitions) — exact code asserted.
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    import analysis.production_sec_evidence as mod

    text = _run(monkeypatch, mod, _PF.failing_acquisition_requirement(msft_data))
    assert "SEC 证据强制校验拒绝" in text
    assert "SEC_EVIDENCE_REJECTED" in text
    assert "REPORT" not in text
    assert "每股估值" not in text or "未返回任何每股估值" in text


def test_acquirer_binding_mismatch_is_refused(monkeypatch, msft_data, pipeline_seams):
    # T335 (A3): a swapped acquirer without re-signing is a distinct binding
    # mismatch, asserted separately from genuine acquisition failure.
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    import analysis.production_sec_evidence as mod

    text = _run(monkeypatch, mod, _PF.acquirer_replaced_requirement(msft_data))
    assert "SEC 证据强制校验拒绝" in text
    assert "TTM_ACQUIRER_MISMATCH" in text
    assert "REPORT" not in text


def test_production_bot_qualifies_valid_evidence_and_renders(monkeypatch, msft_data, pipeline_seams):
    # T335 (A5): production SEC enforcement defaults to REQUIRED; a valid
    # qualified Reverse DCF request proceeds through the real Pipeline to the
    # report boundary with its numeric output preserved.
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    monkeypatch.delenv("UVE_ALLOW_LEGACY_SEC_EVIDENCE", raising=False)
    import analysis.production_sec_evidence as mod
    from analysis.production_sec_evidence import (
        ProductionSecEvidencePolicy,
        load_production_sec_evidence_config,
    )
    from models.router import ModelRouter

    assert load_production_sec_evidence_config().mode is ProductionSecEvidencePolicy.REQUIRED

    req = _PF.production_requirement(msft_data)
    ctx = _PF.context(req)
    profile = BusinessClassifier().classify(msft_data)
    result = ReverseDCFModel().calculate(
        msft_data, profile, sec_evidence=req, sec_request_context=ctx,
    )
    monkeypatch.setattr(
        ModelRouter, "run_all", lambda self, data, prof, **kw: {"ReverseDCF": result}
    )

    text = _run(monkeypatch, mod, req)
    assert text.startswith("📊")
    assert "SEC 证据强制校验：已通过" in text
    assert "REPORT" in text
    assert "未返回任何每股估值" not in text

    reported = pipeline_seams["report_args"][2]["ReverseDCF"]
    assert reported.breakdown["sec_evidence"]["sec_enforced"] is True
    assert reported.breakdown["sec_evidence"]["qualified"] is True
    assert reported.value_per_share == pytest.approx(msft_data.market.current_price)



def test_missing_or_malformed_policy_fails_closed(monkeypatch, msft_data, pipeline_seams):
    monkeypatch.setenv("UVE_SEC_EVIDENCE_ENFORCEMENT", "not-a-policy")
    import analysis.production_sec_evidence as mod

    text = _run(monkeypatch, mod, _req(msft_data))
    assert "SEC_POLICY_INVALID" in text
    assert "SEC 证据强制校验拒绝" in text
    assert "REPORT" not in text


def test_explicit_disabled_legacy_is_labelled(monkeypatch, msft_data, pipeline_seams):
    monkeypatch.setenv("UVE_SEC_EVIDENCE_ENFORCEMENT", "DISABLED")
    monkeypatch.setenv("UVE_ALLOW_LEGACY_SEC_EVIDENCE", "1")
    import analysis.production_sec_evidence as mod

    def fail_build(*args, **kwargs):
        raise AssertionError("builder must not run in explicit legacy mode")

    monkeypatch.setattr(mod, "build_production_sec_evidence_requirement", fail_build)
    text = asyncio.run(ValuationPipeline.run("MSFT", skip_monte_carlo=True))
    assert "已显式禁用" in text
    assert "REPORT" in text
    results = pipeline_seams["report_args"][2]
    rd = results["ReverseDCF"]
    assert rd.breakdown["sec_evidence"]["sec_enforced"] is False
    assert rd.breakdown["sec_evidence"]["status"] == "LEGACY_NOT_ENFORCED"


def test_unexpected_builder_failure_fails_closed(monkeypatch, msft_data, pipeline_seams):
    monkeypatch.delenv("UVE_SEC_EVIDENCE_ENFORCEMENT", raising=False)
    import analysis.production_sec_evidence as mod
    from analysis.production_sec_evidence import ProductionSecEvidenceUnavailable

    text = _run(monkeypatch, mod, error=ProductionSecEvidenceUnavailable(
        "SEC_FACTS_UNAVAILABLE", "no admissible observations"
    ))
    assert "SEC_FACTS_UNAVAILABLE" in text
    assert "REPORT" not in text


def test_direct_legacy_reverse_dcf_is_not_labelled_enforced(msft_data):
    profile = BusinessClassifier().classify(msft_data)
    res = ReverseDCFModel().calculate(msft_data, profile)
    assert res.breakdown["sec_evidence"]["sec_enforced"] is False
    assert res.breakdown["sec_evidence"]["status"] == "LEGACY_NOT_ENFORCED"


# ---------------------------------------------------------------------------
# Production evidence adapter / policy
# ---------------------------------------------------------------------------
def _payload():
    return {
        "cik": CIK,
        "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            {"start": "2024-07-01", "end": "2025-06-30", "val": 1000,
             "accn": "0001193125-25-100235", "fy": 2025, "fp": "FY",
             "form": "10-K", "filed": "2025-07-30"},
            {"start": "2025-07-01", "end": "2026-03-31", "val": 800,
             "accn": ACC, "fy": 2026, "fp": "Q3", "form": "10-Q",
             "filed": FILED},
            {"start": "2024-07-01", "end": "2025-03-31", "val": 700,
             "accn": ACC, "fy": 2026, "fp": "Q3", "form": "10-Q",
             "filed": FILED},
            {"start": "2024-07-01", "end": "2025-03-31", "val": 700,
             "accn": "0000950170-25-061046", "fy": 2025, "fp": "Q3",
             "form": "10-Q", "filed": "2025-04-30"},
        ]}}}},
    }


class _FakeCompanyFactsClient:
    def __init__(self, payload):
        self._payload = payload

    def fetch_companyfacts(self, cik):
        import hashlib
        import json
        body = json.dumps(self._payload).encode()
        return SimpleNamespace(
            ok=True, source_id="sec:companyfacts:test",
            body=body, sha256=hashlib.sha256(body).hexdigest(),
            json=lambda: self._payload,
        )

    def fetch_raw(self, url):
        return SimpleNamespace(ok=False, body=None, status=SimpleNamespace(value="TEST"))


def test_policy_defaults_to_required(monkeypatch):
    from analysis.production_sec_evidence import (
        ENV_SEC_EVIDENCE_ENFORCEMENT,
        ProductionSecEvidencePolicy,
        load_production_sec_evidence_config,
    )
    monkeypatch.delenv(ENV_SEC_EVIDENCE_ENFORCEMENT, raising=False)
    cfg = load_production_sec_evidence_config()
    assert cfg.mode is ProductionSecEvidencePolicy.REQUIRED
    assert cfg.enforced is True


def test_policy_malformed_fails_closed():
    from analysis.production_sec_evidence import (
        ENV_SEC_EVIDENCE_ENFORCEMENT,
        ProductionSecEvidenceConfigError,
        load_production_sec_evidence_config,
    )
    with pytest.raises(ProductionSecEvidenceConfigError):
        load_production_sec_evidence_config({ENV_SEC_EVIDENCE_ENFORCEMENT: "bogus"})


def test_policy_disabled_requires_explicit_legacy_opt_in():
    from analysis.production_sec_evidence import (
        ENV_SEC_EVIDENCE_ENFORCEMENT,
        ProductionSecEvidenceConfigError,
        load_production_sec_evidence_config,
    )
    with pytest.raises(ProductionSecEvidenceConfigError):
        load_production_sec_evidence_config({ENV_SEC_EVIDENCE_ENFORCEMENT: "DISABLED"})


def test_policy_disabled_with_opt_in_is_explicit_legacy():
    from analysis.production_sec_evidence import (
        ENV_ALLOW_LEGACY_SEC_EVIDENCE,
        ENV_SEC_EVIDENCE_ENFORCEMENT,
        ProductionSecEvidencePolicy,
        load_production_sec_evidence_config,
    )
    cfg = load_production_sec_evidence_config({
        ENV_SEC_EVIDENCE_ENFORCEMENT: "DISABLED",
        ENV_ALLOW_LEGACY_SEC_EVIDENCE: "1",
    })
    assert cfg.mode is ProductionSecEvidencePolicy.DISABLED
    assert cfg.enforced is False
    assert cfg.legacy_allowed is True


def test_policy_legacy_opt_in_with_required_is_contradictory():
    from analysis.production_sec_evidence import (
        ENV_ALLOW_LEGACY_SEC_EVIDENCE,
        ENV_SEC_EVIDENCE_ENFORCEMENT,
        ProductionSecEvidenceConfigError,
        load_production_sec_evidence_config,
    )
    with pytest.raises(ProductionSecEvidenceConfigError):
        load_production_sec_evidence_config({
            ENV_SEC_EVIDENCE_ENFORCEMENT: "REQUIRED",
            ENV_ALLOW_LEGACY_SEC_EVIDENCE: "1",
        })


def test_builder_constructs_enabled_requirement_from_companyfacts(msft_data):
    from analysis.production_sec_evidence import build_production_sec_evidence_requirement

    build = build_production_sec_evidence_requirement(
        msft_data, ticker="MSFT", cutoff=CUTOFF,
        cik_resolver=lambda _t: CIK,
        client=_FakeCompanyFactsClient(_payload()),
    )
    assert build.requirement.policy is SecEvidencePolicy.ENABLED
    assert build.requirement.fiscal_progression_ok is True
    assert build.requirement.composition_with_selection.composition is not None
    assert build.composition.composition.composition.value == pytest.approx(1100.0)
    assert "not authenticated" in " ".join(build.notes)


def test_builder_refuses_when_companyfacts_has_no_observations(msft_data):
    from analysis.production_sec_evidence import (
        ProductionSecEvidenceUnavailable,
        build_production_sec_evidence_requirement,
    )

    with pytest.raises(ProductionSecEvidenceUnavailable) as exc:
        build_production_sec_evidence_requirement(
            msft_data, ticker="MSFT", cutoff=CUTOFF,
            cik_resolver=lambda _t: CIK,
            client=_FakeCompanyFactsClient({"cik": CIK, "facts": {}}),
        )
    assert exc.value.code == "SEC_FACTS_UNAVAILABLE"


def test_expectation_implied_path_receives_sec_requirement(msft_data):
    from analysis.expectation import ExpectationAnalyzer

    profile = BusinessClassifier().classify(msft_data)
    implied = ExpectationAnalyzer().implied_expectations(
        msft_data, profile, sec_evidence=_req(msft_data, fail="/submissions/")
    )
    assert implied.implied_revenue_cagr is None
    assert implied.reverse_dcf_status not in ("Solved", "SOLVED")
