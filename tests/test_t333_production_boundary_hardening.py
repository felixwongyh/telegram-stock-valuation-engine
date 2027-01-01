"""T333 — production-boundary hardening (renders T332 O1 and O2 closed).

O1 — selection-less production Gate boundary
    A hand-built requirement without FY/CUR/PY ``selections`` can no longer skip
    capability verification and reach ``SEC_EVIDENCE_QUALIFIED`` on a caller
    ``fiscal_progression_ok=True``. Production (``require_capability=True``)
    refuses missing selection records and a non-derivable fiscal state; a
    caller flag never substitutes for source-derived state or a capability.

O2 — signed fiscal-proof production capability path
    ``verify_capability`` now reconstructs the fiscal proof from the exact source
    bytes (never from the caller proof object) and recomposes a 52/53-week
    composition from the source-derived role observations, then compares the
    re-derived canonical digest with the digest bound into the production MAC.

These tests exercise the real Gate, verifier, proof derivation, production
builder and capability signing. They do NOT establish SEC-origin authentication
or an external trust anchor.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import tests._t225_artifact_fixtures as FX
import tests.test_sec_ttm_composition as C
import tests.test_t304_ttm_fact_verification as T304
import tests.test_t310_issuance_boundary as T310
from analysis import sec_artifact_signer as signer
from analysis import ttm_production_identity as ttm
from analysis.production_sec_evidence import build_production_sec_evidence_requirement
from analysis.sec_evidence_acquisition import SecEvidenceAcquirer
from analysis.sec_evidence_gate import (
    SecEvidencePolicy,
    SecEvidenceRequirement,
    enforce_production_sec_evidence,
    evaluate_ttm_sec_evidence,
)
from analysis.sec_artifact_signer import _sign
from analysis.sec_ttm_composition import fiscal_proof_digest
from data.filing_facts import FilingAvailabilityPolicy, extract_facts

PROOF_CUTOFF = datetime(2027, 1, 1, tzinfo=timezone.utc)
CIK = "320193"
CUR_ACC = "0000320193-26-000020"
OWN_ACC = "0000320193-25-000073"
FY_ACC = "0000320193-25-000079"


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


# ---------------------------------------------------------------------------
# O1 fixtures: a real exact-calendar composition (real dates) and a real
# PROCESS_ATTESTED acquirer built from per-observation artifact instances.
# ---------------------------------------------------------------------------
def _calendar_material():
    fy, cy, py = C._calendar_triple()
    result = C._compose([fy, cy, py])
    assert result.status.name == "COMPOSED"
    acquirer = T304._MapAcquirer(T304._evidence_map([fy, cy, py]))
    selections = tuple(
        SimpleNamespace(
            selected=o,
            requested_concept=o.provenance.concept,
            requested_unit=o.provenance.unit,
            issuer_cik=o.provenance.cik,
            period_start=o.provenance.period_start,
            period_end=o.provenance.period_end,
        )
        for o in (fy, cy, py)
    )
    return result, selections, acquirer, float(result.composition.value)


def _selection_less(result):
    # Exactly the T332 O1 shape: a ``composition`` attribute and NO ``selections``.
    return SimpleNamespace(composition=result)


class _O1Attack:
    def _req(self, cws, acquirer, *, fiscal=True):
        return SecEvidenceRequirement(
            policy=SecEvidencePolicy.ENABLED,
            composition_with_selection=cws,
            acquirer=acquirer,
            fiscal_progression_ok=fiscal,
        )


class TestO1SelectionLessBoundary(_O1Attack):
    def test_t332_attack_is_refused_without_numeric(self):
        result, _sel, acquirer, value = _calendar_material()
        dec = enforce_production_sec_evidence(
            self._req(_selection_less(result), acquirer), expected_ttm_value=value,
        )
        assert dec.qualified is False
        assert dec.refusal == "TTM_SELECTION_RECORDS_MISSING"
        assert dec.ttm_value is None

    def test_caller_true_cannot_rescue_missing_selections(self):
        result, _sel, acquirer, value = _calendar_material()
        dec = enforce_production_sec_evidence(
            self._req(_selection_less(result), acquirer, fiscal=True), expected_ttm_value=value,
        )
        assert dec.qualified is False
        assert dec.refusal == "TTM_SELECTION_RECORDS_MISSING"
        assert dec.ttm_value is None

    def test_caller_true_cannot_skip_capability_when_selections_present(self):
        result, selections, acquirer, value = _calendar_material()
        cws = SimpleNamespace(composition=result, selections=selections)
        dec = enforce_production_sec_evidence(
            self._req(cws, acquirer, fiscal=True), expected_ttm_value=value,
        )
        assert dec.qualified is False
        assert dec.refusal == "TTM_CAPABILITY_MISSING"
        assert dec.ttm_value is None

    def test_empty_selection_tuple_is_refused(self):
        result, _sel, acquirer, value = _calendar_material()
        cws = SimpleNamespace(composition=result, selections=())
        dec = enforce_production_sec_evidence(
            self._req(cws, acquirer), expected_ttm_value=value,
        )
        assert dec.qualified is False
        assert dec.refusal == "TTM_SELECTION_RECORDS_MISSING"
        assert dec.ttm_value is None

    def test_non_derivable_fiscal_state_is_refused(self):
        acquirer = T304._MapAcquirer(T304._evidence_map(C._calendar_triple()))
        # A composition with constituents but no fiscal structure at all.
        bare = SimpleNamespace(
            composition=SimpleNamespace(
                composition=SimpleNamespace(value=1100.0, constituents=(), cutoff=PROOF_CUTOFF),
            ),
        )
        dec = enforce_production_sec_evidence(
            self._req(bare, acquirer, fiscal=True), expected_ttm_value=1100.0,
        )
        assert dec.qualified is False
        assert dec.refusal == "FISCAL_PROGRESSION_REQUIRED"
        assert dec.ttm_value is None

    def test_documented_legacy_non_production_path_is_unchanged(self):
        # `require_capability=False` is the explicitly documented legacy seam.
        # It may still qualify process-attested evidence, but it is NOT the
        # production boundary (`enforce_production_sec_evidence`).
        result, _sel, acquirer, _value = _calendar_material()
        report = evaluate_ttm_sec_evidence(
            _selection_less(result),
            policy=SecEvidencePolicy.ENABLED,
            acquirer=acquirer,
            require_capability=False,
        )
        assert report.qualified is True

    def test_valid_production_builder_output_still_qualifies(self, msft_data):
        req = T310._requirement(msft_data)
        dec = enforce_production_sec_evidence(
            req,
            expected_ttm_value=float(msft_data.ttm.revenue),
            expected_request_identity=req.capability.request_identity,
            request_context=getattr(req, "_test_context", None),
        )
        assert dec.qualified is True
        assert dec.refusal == ""


# ---------------------------------------------------------------------------
# O2 fixtures: a genuine 52/53-week Path B composition built by the real
# production builder, with a production capability signed over the exact
# source bytes / request / acquirer context, plus a two-fact current-filing
# instance so fact verification can bind the shared-accession comparative.
# ---------------------------------------------------------------------------
def _proof_payload():
    entries = [
        {"start": "2024-09-29", "end": "2025-09-27", "val": 1000,
         "accn": FY_ACC, "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-10-31"},
        {"start": "2025-09-28", "end": "2026-06-27", "val": 800,
         "accn": CUR_ACC, "fy": 2026, "fp": "Q3", "form": "10-Q", "filed": "2026-07-31"},
        {"start": "2024-09-29", "end": "2025-06-28", "val": 700,
         "accn": CUR_ACC, "fy": 2026, "fp": "Q3", "form": "10-Q", "filed": "2026-07-31"},
        {"start": "2024-09-29", "end": "2025-06-28", "val": 700,
         "accn": OWN_ACC, "fy": 2025, "fp": "Q3", "form": "10-Q", "filed": "2025-08-01"},
    ]
    return {"cik": CIK, "facts": {"us-gaap": {"Revenues": {"units": {"USD": entries}}}}}


class _FakeFactsClient:
    def __init__(self, payload):
        self.payload = payload
        self.body = json.dumps(payload).encode()
        self.sha256 = hashlib.sha256(self.body).hexdigest()

    def fetch_companyfacts(self, cik):
        return SimpleNamespace(
            ok=True, source_id="sec:companyfacts:test", body=self.body,
            sha256=self.sha256, json=lambda: self.payload,
        )

    def fetch_raw(self, url):  # no artifact HTTP in these tests
        return SimpleNamespace(ok=False, body=None, status=SimpleNamespace(value="TEST"))


class _MapAcquirer:
    def __init__(self, mapping):
        self._mapping = mapping

    def acquire(self, cik, accession, **kwargs):
        return self._mapping[(str(cik).zfill(10), str(accession))]


def _two_fact_instance(first, second):
    body = FX.build_instance_xml(
        entity=str(first.provenance.cik),
        period=("duration", first.provenance.period_start.isoformat(),
                first.provenance.period_end.isoformat()),
        value=str(first.value),
    ).decode()
    ce = body.index("</xbrli:context>") + len("</xbrli:context>")
    second_context = body[body.index("<xbrli:context"):ce].replace('id="c1"', 'id="c2"', 1)
    second_context = re.sub(
        r"<xbrli:startDate>.*?</xbrli:endDate>",
        f"<xbrli:startDate>{second.provenance.period_start.isoformat()}</xbrli:startDate>"
        f"<xbrli:endDate>{second.provenance.period_end.isoformat()}</xbrli:endDate>",
        second_context, count=1,
    )
    body = body[:ce] + second_context + body[ce:]
    second_fact = (
        f'<us-gaap:Revenues contextRef="c2" unitRef="u" decimals="-6">{second.value}</us-gaap:Revenues>'
    )
    return body.replace("</xbrli:xbrl>", second_fact + "</xbrli:xbrl>").encode()


def _evidence(observation, instance):
    acquirer = SecEvidenceAcquirer(
        T304._fetch_for(observation, instance_bytes=instance, form=observation.provenance.form)
    )
    return acquirer.acquire(
        observation.provenance.cik, observation.provenance.accession_number,
        expected_form=observation.provenance.form,
    )


class _ProofCase:
    """Builder-produced 52/53-week Path B composition + production capability."""

    def __init__(self):
        self.client = _FakeFactsClient(_proof_payload())
        data = SimpleNamespace(
            ttm=SimpleNamespace(currency="USD", revenue=1100.0),
            market=SimpleNamespace(currency="USD"),
        )
        self.context = ttm.new_production_issuance_context(ticker="AAPL", cutoff=PROOF_CUTOFF)
        build = build_production_sec_evidence_requirement(
            data, ticker="AAPL", cutoff=PROOF_CUTOFF,
            cik_resolver=lambda _t: CIK, client=self.client,
            issuance_context=self.context,
        )
        self.cws = build.composition
        self.composition = build.composition.composition.composition
        self.proof_digest = fiscal_proof_digest(self.composition.fiscal_progression_proof)
        assert self.composition.fiscal_progression_proof is not None  # real Path B proof
        # Acquire real per-constituent artifacts (shared-accession comparative
        # needs a two-fact current-filing instance).
        extraction = extract_facts(
            self.client.payload, source_evidence_id="retained",
            source_sha256=self.client.sha256, expected_cik=CIK.zfill(10),
            policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
        )
        by = {(str(o.provenance.accession_number), o.provenance.period_end.isoformat()): o
              for o in extraction.observations}
        cur_obs = by[(CUR_ACC, "2026-06-27")]
        py_obs = by[(CUR_ACC, "2025-06-28")]
        fy_obs = by[(FY_ACC, "2025-09-27")]
        ev_cur = _evidence(cur_obs, _two_fact_instance(cur_obs, py_obs))
        ev_fy = _evidence(fy_obs, T304._instance_for(fy_obs))
        self.acquirer = _MapAcquirer({(CIK.zfill(10), CUR_ACC): ev_cur, (CIK.zfill(10), FY_ACC): ev_fy})
        self.context.acquirer_id = id(self.acquirer)
        self.capability = self._sign(proof_digest=self.proof_digest)
        self.requirement = dataclasses.replace(
            build.requirement, acquirer=self.acquirer, capability=self.capability,
        )
        self.expected_ttm = 1100.0

    def _sign(self, *, proof_digest):
        acq_state = ttm._acquirer_state(self.acquirer)
        token_hash = hashlib.sha256(self.context.acquirer_token.encode()).hexdigest()
        payload = ttm._payload(
            self.cws, self.context.request_identity, self.client.body, self.client.sha256,
            acq_state, self.context.nonce, token_hash, self.context.acquirer_id,
            fiscal_proof_digest=proof_digest,
        )
        mac, epoch = _sign(payload)
        return ttm.ProductionTtmCapability(
            mac=mac, epoch=epoch, request_identity=self.context.request_identity,
            source_bytes=self.client.body, source_sha256=self.client.sha256,
            acquirer_state=acq_state, acquirer_token_hash=token_hash,
            fiscal_proof_digest=proof_digest,
        )

    def enforce(self, *, requirement=None, expected_ttm=None, request_context="default"):
        ctx = self.context if request_context == "default" else request_context
        return enforce_production_sec_evidence(
            requirement or self.requirement,
            expected_ttm_value=self.expected_ttm if expected_ttm is None else expected_ttm,
            expected_request_identity=self.context.request_identity,
            request_context=ctx,
        )

    def variant(self, *, composition=None):
        cws = self.cws if composition is None else SimpleNamespace(
            composition=SimpleNamespace(composition=composition), selections=self.cws.selections,
            mode=getattr(self.cws, "mode", None),
        )
        return dataclasses.replace(self.requirement, composition_with_selection=cws)


class TestO2SignedProofProductionPath:
    def test_exact_calendar_production_capability_still_qualifies(self, msft_data):
        req = T310._requirement(msft_data)
        dec = enforce_production_sec_evidence(
            req, expected_ttm_value=float(msft_data.ttm.revenue),
            expected_request_identity=req.capability.request_identity,
            request_context=getattr(req, "_test_context", None),
        )
        assert dec.qualified is True and dec.refusal == ""

    def test_valid_52_53_week_signed_proof_production_capability_qualifies(self):
        case = _ProofCase()
        dec = case.enforce()
        assert dec.qualified is True
        assert dec.status == "SEC_EVIDENCE_QUALIFIED"
        assert dec.refusal == ""
        assert dec.ttm_value == 1100.0

    def test_forged_proof_object_is_refused(self):
        case = _ProofCase()
        forged = case.variant(composition=dataclasses.replace(
            case.composition, fiscal_progression_proof=object()))
        dec = case.enforce(requirement=forged)
        assert dec.qualified is False
        assert dec.refusal == "TTM_FISCAL_PROOF_MISMATCH"
        assert dec.ttm_value is None

    def test_modified_proof_field_is_refused(self):
        case = _ProofCase()
        tampered = dataclasses.replace(
            case.composition.fiscal_progression_proof,
            prior_ytd_end=case.composition.fiscal_progression_proof.prior_ytd_end - timedelta(days=1),
        )
        dec = case.enforce(requirement=case.variant(
            composition=dataclasses.replace(case.composition, fiscal_progression_proof=tampered)))
        assert dec.qualified is False
        assert dec.refusal == "TTM_FISCAL_PROOF_MISMATCH"
        assert dec.ttm_value is None

    def test_proof_digest_without_matching_source_derivation_is_refused(self):
        case = _ProofCase()
        wrong = case._sign(proof_digest="f" * 64)
        dec = case.enforce(requirement=dataclasses.replace(case.requirement, capability=wrong))
        assert dec.qualified is False
        assert dec.refusal == "TTM_FISCAL_PROOF_MISMATCH"
        assert dec.ttm_value is None

    def test_proof_from_another_source_cannot_be_replayed(self):
        case = _ProofCase()
        # Different source bytes but the legitimate capability's source digest.
        mutated = json.loads(case.client.body.decode())
        mutated["facts"]["us-gaap"]["Revenues"]["units"]["USD"][3]["val"] = 701
        other = json.dumps(mutated).encode()
        cws = SimpleNamespace(
            composition=SimpleNamespace(composition=case.composition),
            selections=case.cws.selections,
            mode=getattr(case.cws, "mode", None),
        )
        req = dataclasses.replace(
            case.requirement, composition_with_selection=cws,
            capability=dataclasses.replace(case.capability, source_bytes=other),
        )
        dec = case.enforce(requirement=req)
        assert dec.qualified is False
        assert dec.refusal in {"TTM_SOURCE_BYTES_MISMATCH", "TTM_SOURCE_DIGEST_MISMATCH"}
        assert dec.ttm_value is None

    def test_changed_request_identity_is_refused(self):
        case = _ProofCase()
        other_identity = ttm.new_production_request_identity(ticker="OTHER", cutoff=PROOF_CUTOFF)
        dec = enforce_production_sec_evidence(
            case.requirement, expected_ttm_value=case.expected_ttm,
            expected_request_identity=other_identity, request_context=case.context,
        )
        assert dec.qualified is False
        assert dec.refusal in {"TTM_CAPABILITY_REQUEST_MISMATCH", "TTM_CAPABILITY_INVALID"}
        assert dec.ttm_value is None

    def test_test_only_capability_is_refused(self):
        case = _ProofCase()
        test_cap = ttm._issue_test_capability(
            case.cws, request_identity=case.context.request_identity,
            source_bytes=case.client.body, source_sha256=case.client.sha256,
        )
        dec = case.enforce(requirement=dataclasses.replace(case.requirement, capability=test_cap))
        assert dec.qualified is False
        assert dec.refusal == "TTM_CAPABILITY_TEST_ONLY"
        assert dec.ttm_value is None

    def test_same_total_constituent_substitution_is_refused(self):
        case = _ProofCase()
        consts = list(case.composition.constituents)
        # Offset one constituent +40 and another -40: total unchanged.
        consts[0] = dataclasses.replace(consts[0], value=consts[0].value + 40)
        consts[1] = dataclasses.replace(consts[1], value=consts[1].value - 40)
        dec = case.enforce(requirement=case.variant(
            composition=dataclasses.replace(case.composition, constituents=tuple(consts))))
        assert dec.qualified is False
        assert dec.refusal in {"TTM_SOURCE_CONSTITUENT_MISMATCH", "TTM_SOURCE_OBSERVATION_MISMATCH"}
        assert dec.ttm_value is None


# ---------------------------------------------------------------------------
# Part D — downstream suppression: refusals carry no numeric, valid renders do.
# ---------------------------------------------------------------------------
class TestDownstreamSuppression:
    def test_o1_refusal_suppresses_all_reverse_dcf_numeric(self, msft_data):
        from classification.classifier import BusinessClassifier
        from config import SolverStatus
        from models.reverse_dcf import ReverseDCFModel

        result, _sel, acquirer, value = _calendar_material()
        req = SecEvidenceRequirement(
            policy=SecEvidencePolicy.ENABLED,
            composition_with_selection=_selection_less(result),
            acquirer=acquirer, fiscal_progression_ok=True,
        )
        profile = BusinessClassifier().classify(msft_data)
        res = ReverseDCFModel().calculate(msft_data, profile, sec_evidence=req)
        assert res.status is SolverStatus.INSUFFICIENT_DATA
        assert res.value_per_share is None
        assert "implied_expectations" not in res.breakdown
        assert res.breakdown["sec_evidence"]["qualified"] is False
