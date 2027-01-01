"""T304 — TTM constituent values must match facts in the acquired instance."""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import date
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.sec_evidence_acquisition import (
    AcquisitionStatus,
    SecEvidenceAcquirer,
)
from analysis.sec_evidence_gate import (
    SecEvidencePolicy,
    SecEvidenceRequirement,
    enforce_production_sec_evidence,
    evaluate_ttm_sec_evidence,
)
from analysis.sec_ttm_composition import (
    TtmCompositionStatus,
    compose_ttm,
)
from analysis.ttm_production_identity import (
    ProductionIssuanceContext,
    ProductionRequestIdentity,
    ProductionTtmCapability,
    _acquirer_state,
    _payload,
)
from analysis.ttm_fact_verification import (
    TTM_FACT_AMBIGUOUS,
    TTM_FACT_MISMATCH,
    TTM_FACT_UNVERIFIED,
)
from analysis.expectation import ExpectationAnalyzer
from classification.classifier import BusinessClassifier
from config import SolverStatus
from models.reverse_dcf import ReverseDCFModel
from tests._t225_artifact_fixtures import build_instance_xml
from tests.test_sec_ttm_composition import CUTOFF, _calendar_triple

DOC = "issuer-20260930.htm"
INST = "issuer-20260930_htm.xml"


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _fetch_for(observation, *, instance_bytes: bytes, form: str | None = None,
               index_items: list[dict] | None = None):
    cik = str(observation.provenance.cik).zfill(10)
    acc = observation.provenance.accession_number
    filed = observation.provenance.filed.isoformat()
    actual_form = form or observation.provenance.form
    items = index_items or [{"name": INST, "type": "EX-101.INS"}]

    def fetch(url: str) -> bytes:
        if url.endswith(f"CIK{cik}.json"):
            return json.dumps({"cik": cik, "filings": {"recent": {
                "accessionNumber": [acc], "form": [actual_form],
                "filingDate": [filed], "primaryDocument": [DOC],
            }}}).encode()
        if url.endswith("index.json"):
            return json.dumps({"directory": {"item": items}}).encode()
        if url.endswith(DOC):
            return b"<html>primary</html>"
        if url.endswith(INST):
            return instance_bytes
        raise RuntimeError("404")

    return fetch


def _instance_for(observation, *, value=None, concept="Revenues", unit="USD",
                  dimensions=(), form=None, extra_facts=()):
    return build_instance_xml(
        concept_prefix="us-gaap",
        concept_local=concept,
        unit_prefix="iso4217",
        unit_local=unit,
        value=str(observation.value if value is None else value),
        entity=str(observation.provenance.cik),
        period=(
            "duration",
            observation.provenance.period_start.isoformat(),
            observation.provenance.period_end.isoformat(),
        ),
        dimensions=dimensions,
        extra_facts=extra_facts,
    )


def _instance_with_two_contexts(observation, first_value, second_value, *, extra_facts=()):
    body = _instance_for(observation, value=first_value, extra_facts=extra_facts).decode()
    context_start = body.index("<xbrli:context")
    context_end = body.index("</xbrli:context>") + len("</xbrli:context>")
    context = body[context_start:context_end]
    # T348: extra facts (comparatives in the same filing) occupy c2..cN, so the
    # duplicate context uses an id that can never collide with them.
    second_context = context.replace('id="c1"', 'id="c99"', 1)
    body = body[:context_end] + second_context + body[context_end:]
    second_fact = (
        f'<us-gaap:Revenues contextRef="c99" unitRef="u" decimals="-6">'
        f'{second_value}</us-gaap:Revenues>'
    )
    return body.replace("</xbrli:xbrl>", second_fact + "</xbrli:xbrl>").encode()


def _acquire(observation, *, value=None, concept="Revenues", unit="USD",
             dimensions=(), form=None, duplicate=None, extra_facts=()):
    body = _instance_for(
        observation, value=value, concept=concept, unit=unit,
        dimensions=dimensions, form=form, extra_facts=extra_facts,
    )
    if duplicate is not None:
        body = _instance_with_two_contexts(
            observation,
            observation.value if value is None else value,
            duplicate,
            extra_facts=extra_facts,
        )
    return SecEvidenceAcquirer(_fetch_for(observation, instance_bytes=body, form=form)).acquire(
        observation.provenance.cik, observation.provenance.accession_number,
        expected_form=form or observation.provenance.form,
    )


def _cws(observations):
    result = compose_ttm(list(observations), metric=__import__(
        "analysis.metric_reconciliation", fromlist=["CanonicalMetric"]
    ).CanonicalMetric.REVENUE, cutoff=CUTOFF)
    assert result.status is TtmCompositionStatus.COMPOSED
    selections = tuple(
        SimpleNamespace(
            selected=obs,
            requested_concept=obs.provenance.concept,
            requested_unit=obs.provenance.unit,
            issuer_cik=obs.provenance.cik,
            period_start=obs.provenance.period_start,
            period_end=obs.provenance.period_end,
        )
        for obs in observations
    )
    return SimpleNamespace(composition=result, selections=selections, mode="CURRENT")


class _MapAcquirer:
    def __init__(self, evidence):
        self._evidence = dict(evidence)
    def __deepcopy__(self, memo):
        return self


    def acquire(self, cik, accession, **kwargs):
        return self._evidence[(str(cik).zfill(10), str(accession))]


def _evidence_map(observations, *, values=None, concepts=None, units=None,
                  dimensions=None, forms=None, duplicates=None):
    """One acquirer entry per filing, carrying every fact that filing reports.

    T348: a single 10-Q reports the current YTD *and* its prior-year comparative
    under one accession. Keying one entry per accession with only one fact would
    make the comparative unverifiable, so facts sharing an accession are merged
    into a single instance (one context per fact). Accessions with a single fact
    behave exactly as before.
    """
    grouped: dict = {}
    for idx, obs in enumerate(observations):
        key = (str(obs.provenance.cik).zfill(10), obs.provenance.accession_number)
        grouped.setdefault(key, []).append((idx, obs))

    out = {}
    for key, members in grouped.items():
        primary_idx, primary = members[0]
        extras = []
        for idx, obs in members[1:]:
            extras.append({
                "value": (values or {}).get(idx, obs.value),
                "concept_local": (concepts or {}).get(idx, "Revenues"),
                "period": (
                    "duration",
                    obs.provenance.period_start.isoformat(),
                    obs.provenance.period_end.isoformat(),
                ),
                "dimensions": (dimensions or {}).get(idx, ()),
            })
        out[key] = _acquire(
            primary,
            value=(values or {}).get(primary_idx),
            concept=(concepts or {}).get(primary_idx, "Revenues"),
            unit=(units or {}).get(primary_idx, "USD"),
            dimensions=(dimensions or {}).get(primary_idx, ()),
            form=(forms or {}).get(primary_idx),
            duplicate=(duplicates or {}).get(primary_idx),
            extra_facts=tuple(extras),
        )
    return out




def _source_from_observations(observations):
    cik = str(observations[0].provenance.cik).zfill(10)
    facts = {}
    for obs in observations:
        p = obs.provenance
        row = {
            "accn": p.accession_number, "fy": int(getattr(p, "fiscal_year", 0) or 0),
            "fp": getattr(p, "fiscal_period", "FY") or "FY",
            "form": getattr(p, "form", "10-K") or "10-K",
            "filed": p.filed.isoformat(), "end": p.period_end.isoformat(),
            "val": float(obs.value),
        }
        if getattr(p, "period_start", None) is not None:
            row["start"] = p.period_start.isoformat()
        facts.setdefault("us-gaap", {}).setdefault(p.concept, {}).setdefault(
            "units", {}).setdefault(p.unit, []).append(row)
    return json.dumps({"cik": cik, "entityName": "TEST", "facts": facts}).encode()

_AUTO_SOURCE = object()


def _req(cws, evidence, *, source=_AUTO_SOURCE, preserve_observation_digests=False, identity=None):
    if identity is None:
        identity = ProductionRequestIdentity(
            request_id="test-request", ticker="MSFT", cutoff=CUTOFF,
            metric=__import__(
                "analysis.metric_reconciliation", fromlist=["CanonicalMetric"]
            ).CanonicalMetric.REVENUE,
        )
    acquirer = _MapAcquirer(evidence)
    observations = [item.selected for item in cws.selections]
    if source is _AUTO_SOURCE:
        source = _source_from_observations(observations)
    if source is None:
        source_bytes = None
    elif isinstance(source, str):
        source_bytes = source.encode()
    else:
        source_bytes = bytes(source)
    import hashlib
    digest = "" if source_bytes is None else hashlib.sha256(source_bytes).hexdigest()
    if not preserve_observation_digests:
        for obs in observations:
            object.__setattr__(obs.provenance, "source_sha256", digest)
        for constituent in cws.composition.composition.constituents:
            object.__setattr__(constituent, "source_sha256", digest)
    object.__setattr__(
        cws.composition, "alignment_evidence",
        ("prior_ytd.end == current_ytd.end - 1 calendar year",),
    )
    object.__setattr__(
        cws.composition.composition, "alignment_evidence",
        ("prior_ytd.end == current_ytd.end - 1 calendar year",),
    )
    context = ProductionIssuanceContext(
        request_identity=identity, nonce="test-nonce",
        acquirer_token="test-token", acquirer_id=None,
    )
    payload = _payload(
        cws, identity, source_bytes, digest, _acquirer_state(acquirer),
        context.nonce, __import__("hashlib").sha256(context.acquirer_token.encode()).hexdigest(),
        id(acquirer),
    )
    mac, epoch = signer._sign(payload)
    capability = ProductionTtmCapability(
        mac=mac, epoch=epoch, request_identity=identity, source_bytes=source_bytes,
        source_sha256=digest,
        acquirer_state=_acquirer_state(acquirer),
        acquirer_token_hash=__import__("hashlib").sha256(context.acquirer_token.encode()).hexdigest(),
    )
    _req_result = SecEvidenceRequirement(
        policy=SecEvidencePolicy.ENABLED,
        composition_with_selection=cws,
        acquirer=acquirer,
        fiscal_progression_ok=True,
        fact_source_sha256=digest,
        capability=capability,
    )
    object.__setattr__(_req_result, "_test_context", context)
    return _req_result


def _evaluate(req):
    return enforce_production_sec_evidence(
        req, request_context=getattr(req, "_test_context", None)
    )


# ---------------------------------------------------------------------------
# Positive control + numeric identity
# ---------------------------------------------------------------------------

def test_genuine_observations_match_acquired_instance():
    obs = _calendar_triple()
    cws = _cws(obs)
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs)), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is True
    assert report.ttm_value == pytest.approx(1100.0)
    assert report.fact_verification is not None and report.fact_verification.ok


def test_fabricated_value_with_genuine_provenance_is_mismatch():
    obs = _calendar_triple()
    cws = _cws(obs)
    # The acquired instance states 999 for current_ytd, while the Company Facts
    # observation/composition says 800.
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs, values={1: 999})),
        fiscal_progression_ok=True, expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_MISMATCH
    assert report.ttm_value is None


def test_observation_value_mutated_after_composition_is_refused():
    obs = _calendar_triple()
    cws = _cws(obs)
    object.__setattr__(obs[1], "value", 801.0)
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs)), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal in (TTM_FACT_MISMATCH, TTM_FACT_UNVERIFIED)


def test_fact_absent_from_instance_is_unverified():
    obs = _calendar_triple()
    cws = _cws(obs)
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs, concepts={1: "OtherConcept"})),
        fiscal_progression_ok=True, expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_UNVERIFIED


def test_duplicate_conflicting_facts_are_ambiguous():
    obs = _calendar_triple()
    cws = _cws(obs)
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs, duplicates={1: "999"})),
        fiscal_progression_ok=True, expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_AMBIGUOUS


def test_same_concept_period_with_dimension_is_refused():
    obs = _calendar_triple()
    cws = _cws(obs)
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(
            obs, dimensions={1: [("us-gaap:StatementBusinessSegmentsAxis",
                                   "us-gaap:CloudMember")]},
        )),
        fiscal_progression_ok=True, expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_UNVERIFIED


def test_unit_mismatch_is_refused():
    obs = _calendar_triple()
    cws = _cws(obs)
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs, units={1: "EUR"})),
        fiscal_progression_ok=True, expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_UNVERIFIED


def test_wrong_accession_identity_is_refused():
    obs = _calendar_triple()
    cws = _cws(obs)
    wrong_obs = copy.deepcopy(obs[1])
    object.__setattr__(
        wrong_obs.provenance, "accession_number", "0000320193-23-999999"
    )
    wrong_ev = _acquire(wrong_obs)
    evidence = _evidence_map(obs)
    evidence[(str(obs[1].provenance.cik).zfill(10),
              obs[1].provenance.accession_number)] = wrong_ev
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(evidence), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.ttm_value is None


def test_wrong_issuer_cik_is_refused():
    obs = _calendar_triple()
    cws = _cws(obs)
    wrong_obs = copy.deepcopy(obs[1])
    object.__setattr__(wrong_obs.provenance, "cik", "999999")
    wrong_ev = _acquire(wrong_obs)
    evidence = _evidence_map(obs)
    evidence[(str(obs[1].provenance.cik).zfill(10),
              obs[1].provenance.accession_number)] = wrong_ev
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(evidence), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.ttm_value is None


def test_wrong_period_fact_is_unverified():
    obs = _calendar_triple()
    cws = _cws(obs)
    wrong_obs = copy.deepcopy(obs[1])
    object.__setattr__(wrong_obs.provenance, "period_start", date(2022, 1, 1))
    object.__setattr__(wrong_obs.provenance, "period_end", date(2022, 6, 30))
    wrong_ev = _acquire(wrong_obs)
    evidence = _evidence_map(obs)
    evidence[(str(obs[1].provenance.cik).zfill(10),
              obs[1].provenance.accession_number)] = wrong_ev
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(evidence), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_UNVERIFIED


def test_amended_filing_cannot_assert_original():
    obs = _calendar_triple()
    cws = _cws(obs)
    amended = _acquire(obs[1], form="10-Q/A")
    object.__setattr__(obs[1].provenance, "form", "10-Q/A")
    object.__setattr__(cws.composition.composition.constituents[0], "form", "10-Q/A")
    evidence = _evidence_map(obs)
    evidence[(str(obs[1].provenance.cik).zfill(10),
              obs[1].provenance.accession_number)] = amended
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(evidence), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_UNVERIFIED


def test_amended_acquisition_cannot_pass_with_original_assertion():
    obs = _calendar_triple()
    cws = _cws(obs)
    amended_ev = _acquire(obs[1], form="10-Q/A")
    evidence = _evidence_map(obs)
    evidence[(str(obs[1].provenance.cik).zfill(10),
              obs[1].provenance.accession_number)] = amended_ev
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(evidence), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.ttm_value is None


def test_source_digest_mutation_is_refused():
    obs = _calendar_triple()
    cws = _cws(obs)
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs)), fiscal_progression_ok=True,
        expected_source_sha256="b" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_MISMATCH


def test_composition_value_mutation_after_qualification_is_refused():
    obs = _calendar_triple()
    cws = _cws(obs)
    object.__setattr__(cws.composition.composition, "value", 9999.0)
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs)), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_MISMATCH


def test_constituent_list_mutation_is_refused():
    obs = _calendar_triple()
    cws = _cws(obs)
    object.__setattr__(cws.composition.composition, "constituents", ())
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs)), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_UNVERIFIED


def test_instance_bytes_mutation_after_acquisition_is_refused():
    obs = _calendar_triple()
    cws = _cws(obs)
    evidence = _evidence_map(obs)
    key = (str(obs[1].provenance.cik).zfill(10), obs[1].provenance.accession_number)
    ev = evidence[key]
    object.__setattr__(ev, "instance_bytes", ev.instance_bytes + b"tampered")
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(evidence), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_UNVERIFIED


def test_multiple_xbrl_instances_fail_closed():
    obs = _calendar_triple()
    cws = _cws(obs)
    body = _instance_for(obs[1])
    fetch = _fetch_for(
        obs[1], instance_bytes=body,
        index_items=[
            {"name": INST, "type": "EX-101.INS"},
            {"name": "second_htm.xml", "type": "EX-101.INS"},
        ],
    )
    ev = SecEvidenceAcquirer(fetch).acquire(
        obs[1].provenance.cik, obs[1].provenance.accession_number
    )
    assert ev.status is AcquisitionStatus.REFUSED
    evidence = _evidence_map(obs)
    evidence[(str(obs[1].provenance.cik).zfill(10),
              obs[1].provenance.accession_number)] = ev
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(evidence), fiscal_progression_ok=True,
        expected_source_sha256="a" * 64,
    )
    assert report.qualified is False


def test_equivalent_duplicate_facts_are_accepted():
    obs = _calendar_triple()
    cws = _cws(obs)
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs, duplicates={1: "800"})),
        fiscal_progression_ok=True, expected_source_sha256="a" * 64,
    )
    assert report.qualified is True
    assert report.ttm_value == pytest.approx(1100.0)


def test_decimal_precision_boundary_is_exact():
    obs = _calendar_triple()
    cws = _cws(obs)
    # The observation says 800.5; the acquired instance states 800.
    object.__setattr__(obs[1], "value", 800.5)
    object.__setattr__(cws.composition.composition.constituents[0], "value", 800.5)
    object.__setattr__(cws.composition.composition, "value", 1100.5)
    report = evaluate_ttm_sec_evidence(
        cws, policy=SecEvidencePolicy.ENABLED,
        acquirer=_MapAcquirer(_evidence_map(obs, values={1: 800})),
        fiscal_progression_ok=True, expected_source_sha256="a" * 64,
    )
    assert report.qualified is False
    assert report.refusal == TTM_FACT_MISMATCH


# ---------------------------------------------------------------------------
# Full Pipeline positive/negative controls
# ---------------------------------------------------------------------------

def test_reverse_dcf_fact_failure_returns_no_numeric(msft_data):
    obs = _calendar_triple()
    target = float(msft_data.ttm.revenue)
    factor = target / 1100.0
    for observation in obs:
        object.__setattr__(observation, "value", float(observation.value) * factor)
    req = _req(_cws(obs), _evidence_map(obs, values={1: float(obs[1].value) + 1.0}))
    profile = BusinessClassifier().classify(msft_data)
    result = ReverseDCFModel().calculate(
        msft_data, profile, sec_evidence=req, sec_request_context=getattr(req, "_test_context", None)
    )
    assert result.status is SolverStatus.INSUFFICIENT_DATA
    assert result.value_per_share is None
    assert result.breakdown["sec_evidence"]["refusal"] == TTM_FACT_MISMATCH



def test_expectation_fact_failure_has_no_numeric_or_gva(msft_data):
    obs = _calendar_triple()
    target = float(msft_data.ttm.revenue)
    factor = target / 1100.0
    for observation in obs:
        object.__setattr__(observation, "value", float(observation.value) * factor)
    req = _req(_cws(obs), _evidence_map(obs, values={1: float(obs[1].value) + 1.0}))
    profile = BusinessClassifier().classify(msft_data)
    implied = ExpectationAnalyzer().implied_expectations(
        msft_data, profile, sec_evidence=req, sec_request_context=getattr(req, "_test_context", None), expected_ttm_value=target,

    )
    assert implied.implied_revenue_cagr is None
    assert implied.implied_fcf_cagr is None
    assert implied.solver_meta is None
    assert implied.sec_evidence_verified is False


def test_production_builder_binds_companyfacts_source_digest(msft_data):
    from analysis.production_sec_evidence import build_production_sec_evidence_requirement
    import tests.test_t275_telegram_sec_gate_integration as T275

    build = build_production_sec_evidence_requirement(
        msft_data, ticker="MSFT", cutoff=__import__("datetime").datetime(
            2026, 12, 23, tzinfo=__import__("datetime").timezone.utc),
        cik_resolver=lambda _t: T275.CIK,
        client=T275._FakeCompanyFactsClient(T275._payload()),
    )
    assert len(build.requirement.fact_source_sha256 or "") == 64
    assert len(build.requirement.composition_with_selection.selections) == 3


@pytest.fixture
def pipeline_seams(monkeypatch, msft_data):
    import data as data_pkg
    import classification.ml_classifier as cls_mod
    import tests.test_t275_telegram_sec_gate_integration as T275
    from reporting.dashboard import ValuationReportBuilder

    monkeypatch.setattr(data_pkg, "YahooFinanceProvider", lambda: T275._FakeYF(msft_data))
    monkeypatch.setattr(cls_mod, "MLHybridClassifier", lambda: T275._FakeClassifier())
    captured = {}

    def fake_report(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return "REPORT"

    monkeypatch.setattr(ValuationReportBuilder, "build_report", staticmethod(fake_report))
    return captured


def _run_pipeline(monkeypatch, requirement):
    import analysis.production_sec_evidence as sec_mod
    import analysis.ttm_production_identity as identity_mod
    bound_identity = getattr(
        getattr(requirement, "capability", None), "request_identity", None
    )
    if bound_identity is not None:
        monkeypatch.setattr(
            identity_mod, "new_production_request_identity",
            lambda **k: bound_identity,
        )
        monkeypatch.setattr(
            identity_mod, "new_production_issuance_context",
            lambda **k: getattr(requirement, "_test_context"),
        )
    monkeypatch.setattr(
        sec_mod, "build_production_sec_evidence_requirement",
        lambda *a, **k: SimpleNamespace(
            requirement=requirement,
            request_identity=bound_identity,
        ),
    )
    return asyncio.run(__import__(
        "telegram_bot.telegram_bot", fromlist=["ValuationPipeline"]
    ).ValuationPipeline.run("MSFT", skip_monte_carlo=True))


def test_full_pipeline_positive_control(monkeypatch, msft_data, pipeline_seams):
    obs = _calendar_triple()
    target = float(msft_data.ttm.revenue)
    factor = target / 1100.0
    for observation in obs:
        object.__setattr__(observation, "value", float(observation.value) * factor)
    req = _req(_cws(obs), _evidence_map(obs))
    text = _run_pipeline(monkeypatch, req)
    assert "📊" in text or "REPORT" in text
    assert "SEC_EVIDENCE_REJECTED" not in text


def test_full_pipeline_fact_failure_has_no_numeric_or_report(monkeypatch, msft_data, pipeline_seams):
    obs = _calendar_triple()
    target = float(msft_data.ttm.revenue)
    factor = target / 1100.0
    for observation in obs:
        object.__setattr__(observation, "value", float(observation.value) * factor)
    req = _req(_cws(obs), _evidence_map(obs, values={1: float(obs[1].value) + 1.0}))
    text = _run_pipeline(monkeypatch, req)
    assert "TTM_FACT" in text or "SEC_EVIDENCE_REJECTED" in text
    assert "📊" not in text
    assert "REPORT" not in text
