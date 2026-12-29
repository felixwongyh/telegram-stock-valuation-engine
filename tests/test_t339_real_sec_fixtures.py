"""T339 — executable tests against real, digest-pinned SEC artifacts.

The fixtures are real SEC bytes (see tests/_f8_sec_fixtures.py). These tests do
not claim SEC-origin authentication; they prove what the existing T304 matcher and
fiscal-progression code actually do with real filings.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_evidence_acquisition import AcquisitionStatus, SecEvidenceAcquirer
from analysis.sec_ttm_composition import (
    TtmComposition,
    TtmConstituent,
    fiscal_progression_state,
)
from analysis.sec_ttm_integration import TtmIntegrationMode, select_triple_and_compose
from analysis.tier2_fact_matcher import MatchStatus, bind_artifact_instance, verify_observation
from analysis.ttm_fact_verification import TTM_FACT_UNVERIFIED, verify_ttm_fact_binding
from data.filing_artifact_bundle import (
    ArtifactRole,
    FilingArtifactIdentity,
    RetrievedFilingArtifact,
)
from data.filing_facts import extract_facts
from data.filing_instance_facts import parse_consolidated_facts
from tests import _f8_sec_fixtures as fx

CUTOFF = datetime(2026, 12, 28, tzinfo=UTC)
CONCEPT = "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"

AAPL = {
    "cik": "0000320193",
    "fy": "0000320193-25-000079",
    "cur": "0000320193-26-000020",
    "q3_prior_original": "0000320193-25-000073",
    "instance_url": "https://www.sec.gov/Archives/edgar/data/320193/000032019326000020/aapl-20260627_htm.xml",
}
MSFT = {"cik": "0000789019", "fy": "0001193125-26-323660", "cur": "0001193125-26-436133"}
DECK = {
    "cik": "0000910521",
    "fy": "0001628280-26-037664",
    "cur": "0000910521-26-000022",
    "cutoff": datetime(2026, 10, 29, tzinfo=UTC),
}


def _facts(cik: str):
    raw = fx.companyfacts(cik)
    return extract_facts(
        json.loads(raw), source_evidence_id="real-sec", source_sha256=hashlib.sha256(raw).hexdigest(),
        expected_cik=cik,
    ), hashlib.sha256(raw).hexdigest()


def _ttm(cik: str, cutoff: datetime = CUTOFF):
    extraction, sha = _facts(cik)
    return select_triple_and_compose(
        extraction.observations, metric=CanonicalMetric.REVENUE, concept=CONCEPT,
        unit="USD", cutoff=cutoff, mode=TtmIntegrationMode.CURRENT,
    ), sha


def _acquire(cik: str, accession: str, *, instance_override: bytes | None = None):
    override = {AAPL["instance_url"]: instance_override} if instance_override else None
    acquirer = SecEvidenceAcquirer(fx.fetch_for(cik, accession, override=override))
    return acquirer.acquire(cik, accession)


def _bound(evidence):
    identity = FilingArtifactIdentity(
        cik=evidence.cik, accession=evidence.accession, role=ArtifactRole.XBRL_INSTANCE,
        url="", sha256=hashlib.sha256(evidence.instance_bytes).hexdigest(),
        byte_length=len(evidence.instance_bytes), source_id="fixture",
        retrieved_at=None, http_status=200, filename=evidence.instance_document,
    )
    bundle = SimpleNamespace(
        cik=evidence.cik, accession=evidence.accession, form=evidence.form,
        xbrl_instance=RetrievedFilingArtifact(identity=identity, body=evidence.instance_bytes),
    )
    result = bind_artifact_instance(bundle)
    assert result.ok and result.bound is not None
    return result.bound


def _consolidated_revenue_element(clean: str):
    parsed = parse_consolidated_facts(clean)
    fact = next(
        f for f in parsed.facts
        if f.concept.local_name == "RevenueFromContractWithCustomerExcludingAssessedTax"
        and not f.context.dimensions
        and str(f.value) == "364357000000"
        and str(f.context.period.start) == "2025-09-28"
        and str(f.context.period.end) == "2026-06-27"
    )
    pattern = re.compile(
        r'<us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax\b[^>]*'
        r'contextRef="' + re.escape(fact.context_id) + r'"[^>]*>'
        r'364357000000</us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax>'
    )
    match = pattern.search(clean)
    assert match is not None
    return match


def test_msft_exact_calendar_ttm_is_composed_without_proof():
    result, sha = _ttm(MSFT["cik"])
    assert result.status.value == "COMPOSED"
    composition = result.composition.composition
    assert composition.value == pytest.approx(346_445_000_000.0)
    assert composition.fiscal_progression_proof is None
    assert fiscal_progression_state(result.composition) is True
    by_role = {c.role: c for c in composition.constituents}
    assert by_role["current_ytd"].period_end.isoformat() == "2026-09-30"
    assert by_role["prior_ytd"].period_end.isoformat() == "2025-09-30"
    assert (by_role["current_ytd"].period_end - by_role["current_ytd"].period_start) == (
        by_role["prior_ytd"].period_end - by_role["prior_ytd"].period_start
    )
    assert sha == hashlib.sha256(fx.companyfacts(MSFT["cik"])).hexdigest()


def test_aapl_52_53_week_ttm_requires_and_carries_signed_proof():
    result, _ = _ttm(AAPL["cik"])
    assert result.status.value == "COMPOSED"
    composition = result.composition.composition
    assert composition.value == pytest.approx(466_823_000_000.0)
    proof = composition.fiscal_progression_proof
    assert proof is not None
    assert proof.prior_original_observation.provenance.accession_number == AAPL["q3_prior_original"]
    assert fiscal_progression_state(result.composition) is True


def test_real_ttm_full_fact_binding_fails_closed_on_annual_parse_issues():
    result, sha = _ttm(AAPL["cik"])
    evidence = {
        "prior_fy": _acquire(AAPL["cik"], AAPL["fy"]),
        "current_ytd": _acquire(AAPL["cik"], AAPL["cur"]),
        "prior_ytd": _acquire(AAPL["cik"], AAPL["cur"]),
    }
    assert all(e.status is AcquisitionStatus.ACQUIRED for e in evidence.values())
    decision = verify_ttm_fact_binding(result, evidence, expected_source_sha256=sha)
    assert decision is not None
    assert decision.ok is False
    assert decision.applicable is True
    assert decision.refusal == TTM_FACT_UNVERIFIED
    assert "parse issues" in decision.detail
    assert decision.verified_roles == ()


def test_real_full_ttm_fact_binding_positive_on_clean_filings():
    result, sha = _ttm(DECK["cik"], DECK["cutoff"])
    assert result.status.value == "COMPOSED"
    composition = result.composition.composition
    assert composition.value == pytest.approx(5_527_289_000.0)
    assert composition.fiscal_progression_proof is None
    assert fiscal_progression_state(result.composition) is True
    evidence = {
        "prior_fy": _acquire(DECK["cik"], DECK["fy"]),
        "current_ytd": _acquire(DECK["cik"], DECK["cur"]),
        "prior_ytd": _acquire(DECK["cik"], DECK["cur"]),
    }
    assert all(e.status is AcquisitionStatus.ACQUIRED for e in evidence.values())
    decision = verify_ttm_fact_binding(result, evidence, expected_source_sha256=sha)
    assert decision is not None
    assert decision.ok is True
    assert set(decision.verified_roles) == {"prior_fy", "current_ytd", "prior_ytd"}


def test_real_clean_instance_matcher_positive_then_tampered_value_refused():
    result, _ = _ttm(AAPL["cik"])
    current = result.selections[1].selected
    evidence = _acquire(AAPL["cik"], AAPL["cur"])
    bound = _bound(evidence)
    matched = verify_observation(current, bound, strict_dimensions=True)
    assert matched.status is MatchStatus.MATCHED

    clean = evidence.instance_bytes.decode("utf-8")
    match = _consolidated_revenue_element(clean)
    tampered = (clean[:match.start()] + match.group(0).replace("364357000000", "364357000001")
                + clean[match.end():]).encode("utf-8")
    evidence_bad = _acquire(AAPL["cik"], AAPL["cur"], instance_override=tampered)
    refused = verify_observation(current, _bound(evidence_bad), strict_dimensions=True)
    assert refused.status is not MatchStatus.MATCHED


def test_real_duplicate_conflicting_fact_is_ambiguous():
    result, _ = _ttm(AAPL["cik"])
    current = result.selections[1].selected
    evidence = _acquire(AAPL["cik"], AAPL["cur"])
    clean = evidence.instance_bytes.decode("utf-8")
    match = _consolidated_revenue_element(clean)
    context = re.search(
        r'<context id="' + re.escape("c-1") + r'">.*?</context>',
        clean, re.S,
    )
    assert context is not None
    new_context = context.group(0).replace('id="c-1"', 'id="c-amb"')
    duplicate = (
        match.group(0)
        .replace('contextRef="c-1"', 'contextRef="c-amb"')
        .replace('id="f-58"', 'id="f-amb"')
        .replace("364357000000", "364357000001")
    )
    mutated = clean.replace("</xbrl>", new_context + duplicate + "</xbrl>").encode("utf-8")
    evidence_bad = _acquire(AAPL["cik"], AAPL["cur"], instance_override=mutated)
    decision = verify_observation(current, _bound(evidence_bad), strict_dimensions=True)
    assert decision.status is MatchStatus.AMBIGUOUS


def test_real_nil_or_missing_fact_cannot_match():
    result, _ = _ttm(AAPL["cik"])
    current = result.selections[1].selected
    evidence = _acquire(AAPL["cik"], AAPL["cur"])
    clean = evidence.instance_bytes.decode("utf-8")
    _consolidated_revenue_element(clean)
    pattern = re.compile(
        r'<us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax\b[^>]*'
        r'contextRef="c-1"[^>]*>364357000000</us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax>'
    )
    mutated = pattern.sub("", clean).encode("utf-8")
    evidence_bad = _acquire(AAPL["cik"], AAPL["cur"], instance_override=mutated)
    decision = verify_observation(current, _bound(evidence_bad), strict_dimensions=True)
    assert decision.status is MatchStatus.NO_MATCH


def test_real_wrong_observation_identity_cannot_match():
    result, _ = _ttm(AAPL["cik"])
    current = result.selections[1].selected
    evidence = _acquire(AAPL["cik"], AAPL["cur"])
    bound = _bound(evidence)
    wrong = dataclasses.replace(
        current,
        provenance=dataclasses.replace(
            current.provenance, accession_number="0000320193-25-000073"
        ),
    )
    decision = verify_observation(wrong, bound, strict_dimensions=True)
    assert decision.status is MatchStatus.IDENTITY_MISMATCH


def test_real_cost_annual_duration_mismatch_is_not_fiscal_qualification():
    extraction, _ = _facts("0000909832")
    annual = [
        o for o in extraction.observations
        if o.provenance.form == "10-K"
        and o.provenance.concept == "RevenueFromContractWithCustomerExcludingAssessedTax"
        and o.provenance.period_start is not None
    ]
    fy2023 = next(o for o in annual if o.provenance.period_end == date(2023, 9, 3))
    fy2022 = next(o for o in annual if o.provenance.period_end == date(2022, 8, 28))
    current = TtmConstituent(
        role="current_ytd", accession_number=fy2023.provenance.accession_number,
        form="10-K", filed=fy2023.provenance.filed,
        period_start=fy2023.provenance.period_start, period_end=fy2023.provenance.period_end,
        value=fy2023.value, unit="USD", cik=fy2023.provenance.cik,
        source_sha256=fy2023.provenance.source_sha256, availability=None,
        concept=fy2023.provenance.concept, taxonomy=getattr(fy2023.provenance, "taxonomy", None),
        dimensions=tuple(fy2023.provenance.dimensions or ()),
    )
    prior = TtmConstituent(
        role="prior_ytd", accession_number=fy2022.provenance.accession_number,
        form="10-K", filed=fy2022.provenance.filed,
        period_start=fy2022.provenance.period_start, period_end=fy2022.provenance.period_end,
        value=fy2022.value, unit="USD", cik=fy2022.provenance.cik,
        source_sha256=fy2022.provenance.source_sha256, availability=None,
        concept=fy2022.provenance.concept, taxonomy=getattr(fy2022.provenance, "taxonomy", None),
        dimensions=tuple(fy2022.provenance.dimensions or ()),
    )
    composition = TtmComposition(
        metric=CanonicalMetric.REVENUE, value=current.value, unit="USD", currency="USD",
        ttm_start=prior.period_start, ttm_end=current.period_end, method="ytd",
        constituents=(current, prior), cutoff=CUTOFF,
    )
    current_days = (current.period_end - current.period_start).days
    prior_days = (prior.period_end - prior.period_start).days
    assert current_days > 0 and prior_days > 0
    assert current_days != prior_days
    assert prior.period_end != date(current.period_end.year - 1, current.period_end.month,
                                    current.period_end.day)
    assert fiscal_progression_state(composition) is False
    assert fiscal_progression_state(SimpleNamespace(
        composition=SimpleNamespace(composition=composition), selections=()
    )) is False


def test_real_proof_own_filing_artifact_identity_is_not_independently_bound():
    """Known limitation (O-7): the proof names its own accession, but T304 verifies
    only FY/CUR/PY evidence roles. This test records the gap rather than hiding it.
    """
    result, _ = _ttm(AAPL["cik"])
    proof = result.composition.composition.fiscal_progression_proof
    assert proof is not None
    own = proof.prior_original_observation
    assert own.provenance.accession_number == AAPL["q3_prior_original"]
    assert own.provenance.source_sha256 == hashlib.sha256(
        fx.companyfacts(AAPL["cik"])
    ).hexdigest()
    evidence_roles = {AAPL["fy"], AAPL["cur"]}
    assert own.provenance.accession_number not in evidence_roles
