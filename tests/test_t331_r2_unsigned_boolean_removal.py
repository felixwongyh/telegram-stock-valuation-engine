"""T331-R2 — remove the unsigned capability fiscal boolean.

T331 found that ``ProductionTtmCapability.fiscal_progression_ok`` (and its
verifier/payload plumbing) still existed. T331-R1 discovered the same identifier
is *also* used as a derived qualification-matrix dimension, so the scope is:

* delete the unsigned boolean from the production capability and its
  authorization/verifier path (payload, constructors, verifier parameter);
* keep the derived fiscal qualification dimension, but derive it Gate-side from
  the retained composition and the signed proof digest;
* prove the retained requirement transport cannot independently authorize
  production TTM;
* preserve signed fiscal-proof verification and exact-calendar validation.

These tests exercise real production functions (Gate, verifier, builder,
qualification matrix) rather than source-string searches.
"""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.metric_reconciliation import CanonicalMetric
from analysis.production_sec_evidence import build_production_sec_evidence_requirement
from analysis.sec_evidence_gate import (
    SecEvidencePolicy,
    SecEvidenceRequirement,
    enforce_production_sec_evidence,
    evaluate_ttm_sec_evidence,
)
from analysis.sec_evidence_qualification import (
    EvidenceTrustStatus,
    SecEvidenceRefusal,
    qualify_sec_evidence,
)
from analysis.sec_ttm_composition import (
    TtmRefusalCode,
    fiscal_progression_state,
    fiscal_proof_digest,
    compose_ttm,
)
from analysis.ttm_production_identity import (
    ProductionRequestIdentity,
    ProductionTtmCapability,
    _issue_test_capability,
    _payload,
    verify_capability,
)

import tests.test_sec_ttm_composition as C
import tests.test_t268_sec_evidence_qualification as T268
import tests.test_t275_telegram_sec_gate_integration as T275
import tests.test_t304_ttm_fact_verification as T304
import tests.test_t306_ttm_identity_digest as T306
import tests.test_t310_issuance_boundary as T310


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _valid_requirement(data):
    """Real production-shaped requirement (exact-calendar composition + MAC)."""
    return T310._requirement(data)


def _decide(req, data, *, context=None):
    return enforce_production_sec_evidence(
        req,
        expected_ttm_value=float(data.ttm.revenue),
        expected_request_identity=getattr(req.capability, "request_identity", None),
        request_context=context or getattr(req, "_test_context", None),
    )


def _replace(req, **changes):
    """``dataclasses.replace`` that keeps the fixture's request context."""
    new = dataclasses.replace(req, **changes)
    if hasattr(req, "_test_context"):
        object.__setattr__(new, "_test_context", req._test_context)
    return new


def _sign_capability(req, context, *, proof_digest=""):
    """Sign a capability over ``req``'s composition with an explicit digest."""
    source = req.capability.source_bytes
    digest = hashlib.sha256(source).hexdigest()
    acquirer_state = __import__(
        "analysis.ttm_production_identity", fromlist=["_acquirer_state"]
    )._acquirer_state(req.acquirer)
    payload = _payload(
        req.composition_with_selection, req.capability.request_identity,
        source, digest, acquirer_state, context.nonce,
        hashlib.sha256(context.acquirer_token.encode()).hexdigest(),
        context.acquirer_id, fiscal_proof_digest=proof_digest,
    )
    mac, epoch = signer._sign(payload)
    return ProductionTtmCapability(
        mac=mac, epoch=epoch, request_identity=req.capability.request_identity,
        source_bytes=source, source_sha256=digest, acquirer_state=acquirer_state,
        acquirer_token_hash=hashlib.sha256(context.acquirer_token.encode()).hexdigest(),
        fiscal_proof_digest=proof_digest,
    )


def _proof_composition():
    """Real 52/53-week composition backed by a canonical signed proof."""
    observations, proof = C._proof_case()
    fy, cy, py = observations
    result = compose_ttm(
        observations, metric=CanonicalMetric.REVENUE, cutoff=C.PROOF_CUTOFF,
        fiscal_progression_proof=proof,
    )
    assert result.status.name == "COMPOSED"
    selections = tuple(
        SimpleNamespace(
            selected=obs, requested_concept=obs.provenance.concept,
            requested_unit=obs.provenance.unit, issuer_cik=obs.provenance.cik,
            period_start=obs.provenance.period_start,
            period_end=obs.provenance.period_end,
        )
        for obs in observations
    )
    cws = SimpleNamespace(composition=result, selections=selections, mode="CURRENT")
    return cws, (fy, cy, py)


class _OrderedAcquirer:
    """Return evidence in call order (the proof fixture reuses one accession)."""

    def __init__(self, evidence):
        self._evidence = list(evidence)
        self._index = 0

    def acquire(self, cik, accession, **kwargs):
        evidence = self._evidence[self._index]
        self._index += 1
        return evidence


def _calendar_cws(data):
    observations = T306._scaled(data)
    return T304._cws(observations), observations


def _replace_constituent(cws, role, **changes):
    composition = cws.composition.composition
    parts = tuple(
        dataclasses.replace(c, **changes) if c.role == role else c
        for c in composition.constituents
    )
    new_comp = dataclasses.replace(composition, constituents=parts)
    new_result = dataclasses.replace(cws.composition, composition=new_comp)
    return SimpleNamespace(composition=new_result, selections=())


def _evidence_only_requirement(composition_with_selection):
    return SecEvidenceRequirement(
        policy=SecEvidencePolicy.ENABLED,
        composition_with_selection=composition_with_selection,
        acquirer=T304._MapAcquirer({}),
        fiscal_progression_ok=True,
    )


# ---------------------------------------------------------------------------
# 1. capability structure
# ---------------------------------------------------------------------------
class TestCapabilityStructure:
    def test_capability_has_no_fiscal_boolean_dataclass_field(self):
        names = {f.name for f in dataclasses.fields(ProductionTtmCapability)}
        assert "fiscal_progression_ok" not in names
        # The identity/source/proof bindings are retained.
        assert {"mac", "epoch", "request_identity", "source_bytes",
                "source_sha256", "fiscal_proof_digest"} <= names

    def test_capability_instance_exposes_no_fiscal_boolean(self, msft_data):
        req = _valid_requirement(msft_data)
        cap = req.capability
        assert hasattr(cap, "fiscal_progression_ok") is False
        assert getattr(cap, "fiscal_progression_ok", None) is None

    def test_capability_cannot_be_constructed_with_fiscal_boolean(self):
        identity = ProductionRequestIdentity(
            request_id="r", ticker="X",
            cutoff=datetime(2026, 1, 1, tzinfo=timezone.utc),
            metric=CanonicalMetric.REVENUE,
        )
        with pytest.raises(TypeError):
            ProductionTtmCapability(
                mac="m", epoch="e", request_identity=identity,
                source_bytes=None, source_sha256="",
                fiscal_progression_ok=True,  # removed field
            )

    def test_canonical_payload_has_no_fiscal_boolean_field(self):
        identity = ProductionRequestIdentity(
            request_id="r", ticker="X",
            cutoff=datetime(2026, 1, 1, tzinfo=timezone.utc),
            metric=CanonicalMetric.REVENUE,
        )
        document = json.loads(_payload(None, identity, None, ""))
        assert "fiscal_progression_ok" not in document
        assert "fiscal_proof_digest" in document

    def test_production_verifier_has_no_expected_fiscal_parameter(self):
        params = inspect.signature(verify_capability).parameters
        assert "expected_fiscal_progression_ok" not in params
        with pytest.raises(TypeError):
            verify_capability(None, None, expected_fiscal_progression_ok=True)

    def test_payload_and_test_issuer_have_no_fiscal_parameter(self):
        assert "fiscal_progression_ok" not in inspect.signature(_payload).parameters
        assert "fiscal_progression_ok" not in inspect.signature(
            _issue_test_capability).parameters

    def test_payload_still_binds_proof_digest_and_source_identity(self):
        identity = ProductionRequestIdentity(
            request_id="r", ticker="X",
            cutoff=datetime(2026, 1, 1, tzinfo=timezone.utc),
            metric=CanonicalMetric.REVENUE,
        )
        with_digest = _payload(None, identity, None, "", fiscal_proof_digest="a" * 64)
        without_digest = _payload(None, identity, None, "", fiscal_proof_digest="")
        assert with_digest != without_digest
        document = json.loads(with_digest)
        assert document["request"]["request_id"] == "r"
        assert document["source"]["sha256"] == ""
        assert document["fiscal_proof_digest"] == "a" * 64


# ---------------------------------------------------------------------------
# 2. authorization behaviour (real Gate / verifier)
# ---------------------------------------------------------------------------
class TestAuthorizationBehavior:
    def test_digest_without_matching_proof_is_refused(self, msft_data):
        req = _valid_requirement(msft_data)
        # The composition has no fiscal proof; a signed capability that carries
        # a proof digest anyway must be refused by the verifier.
        cap = _sign_capability(req, req._test_context, proof_digest="d" * 64)
        decision = _decide(_replace(req, capability=cap), msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None
        assert decision.refusal == "TTM_FISCAL_PROOF_MISMATCH"

    def test_arbitrary_non_null_proof_object_is_refused(self, msft_data):
        req = _valid_requirement(msft_data)
        inner = req.composition_with_selection.composition.composition
        object.__setattr__(inner, "fiscal_progression_proof", object())
        # Derivation fails closed (no exception), and the Gate refuses.
        assert fiscal_progression_state(req.composition_with_selection) is False
        decision = _decide(req, msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None
        assert decision.refusal == "TTM_FISCAL_PROOF_MISMATCH"

    def test_fabricated_alignment_string_does_not_authorize(self, msft_data):
        cws, _ = _calendar_cws(msft_data)
        # Shift the prior comparable endpoint so exact calendar fails, then add
        # the legacy alignment string that older code trusted.
        broken = _replace_constituent(
            cws, "prior_ytd",
            period_end=cws.composition.composition.constituents[2].period_end.replace(day=1),
        )
        inner = broken.composition.composition
        object.__setattr__(
            inner, "alignment_evidence",
            ("prior_ytd.end == current_ytd.end - 1 calendar year",),
        )
        assert fiscal_progression_state(broken) is False
        decision = enforce_production_sec_evidence(_evidence_only_requirement(broken))
        assert decision.qualified is False
        assert decision.ttm_value is None
        assert decision.refusal == "FISCAL_PROGRESSION_REQUIRED"

    def test_valid_signed_proof_qualifies(self):
        cws, (fy, cy, py) = _proof_composition()
        assert fiscal_progression_state(cws) is True
        report = evaluate_ttm_sec_evidence(
            cws, policy=SecEvidencePolicy.ENABLED,
            acquirer=_OrderedAcquirer(
                [T304._acquire(cy), T304._acquire(fy), T304._acquire(py)]),
            fiscal_progression_ok=True, expected_source_sha256="a" * 64,
        )
        assert report.qualified is True
        assert report.ttm_value == pytest.approx(1100.0)

    def test_52_53_week_progression_without_proof_is_refused(self):
        """A non-exact calendar progression is authorized only by the signed proof.

        The same 52/53-week observations that qualify with a canonical proof must
        fail closed once the proof is removed: no boolean, no digest and no
        alignment string stands in for it.
        """
        observations, proof = C._proof_case()
        refused = compose_ttm(
            observations, metric=CanonicalMetric.REVENUE, cutoff=C.PROOF_CUTOFF,
            fiscal_progression_proof=None,
        )
        # The composition layer itself refuses a non-exact calendar with no proof.
        assert refused.status.name == "REFUSED"
        assert refused.composition is None
        assert refused.refusal.code is TtmRefusalCode.FISCAL_ALIGNMENT_FAILED

        # The same observations with the signed proof do compose.
        proven = compose_ttm(
            observations, metric=CanonicalMetric.REVENUE, cutoff=C.PROOF_CUTOFF,
            fiscal_progression_proof=proof,
        )
        assert proven.status.name == "COMPOSED"
        assert proven.composition is not None
        assert proven.composition.fiscal_progression_proof is not None

        # A caller declaring the dimension cannot resurrect the refusal.
        wrapped = SimpleNamespace(composition=refused, selections=(), mode="CURRENT")
        decision = enforce_production_sec_evidence(_evidence_only_requirement(wrapped))
        assert decision.qualified is False
        assert decision.ttm_value is None

    def test_exact_calendar_no_proof_qualifies(self, msft_data):
        req = _valid_requirement(msft_data)
        assert req.composition_with_selection.composition.composition.fiscal_progression_proof is None
        decision = _decide(req, msft_data)
        assert decision.qualified is True
        assert decision.ttm_value == pytest.approx(float(msft_data.ttm.revenue))

    @pytest.mark.parametrize("role,change", [
        ("current_ytd", {"period_start": None}),
        ("prior_ytd", {"period_end": None}),
        ("prior_ytd", {"period_end": "not-a-date"}),
    ])
    def test_malformed_or_missing_endpoint_dates_fail_closed(
        self, msft_data, role, change,
    ):
        cws, _ = _calendar_cws(msft_data)
        broken = _replace_constituent(cws, role, **change)
        assert fiscal_progression_state(broken) is False
        decision = enforce_production_sec_evidence(_evidence_only_requirement(broken))
        assert decision.qualified is False
        assert decision.ttm_value is None

    def test_unequal_durations_fail_closed(self, msft_data):
        cws, _ = _calendar_cws(msft_data)
        current = cws.composition.composition.constituents[0]
        broken = _replace_constituent(
            cws, "current_ytd", period_start=current.period_start + timedelta(days=1),
        )
        assert broken.composition.composition.constituents[0].period_start != current.period_start
        assert fiscal_progression_state(broken) is False
        decision = enforce_production_sec_evidence(_evidence_only_requirement(broken))
        assert decision.qualified is False
        assert decision.ttm_value is None

    def test_non_positive_duration_fails_closed(self, msft_data):
        cws, _ = _calendar_cws(msft_data)
        current = cws.composition.composition.constituents[0]
        broken = _replace_constituent(
            cws, "current_ytd", period_start=current.period_end,
        )
        assert fiscal_progression_state(broken) is False

    def test_invalid_chronology_fail_closed(self, msft_data):
        cws, _ = _calendar_cws(msft_data)
        current = cws.composition.composition.constituents[0]
        # prior comparable endpoint equal to the current endpoint: not shifted.
        broken = _replace_constituent(
            cws, "prior_ytd", period_end=current.period_end,
        )
        assert fiscal_progression_state(broken) is False
        decision = enforce_production_sec_evidence(_evidence_only_requirement(broken))
        assert decision.qualified is False


# ---------------------------------------------------------------------------
# 3. requirement boundary
# ---------------------------------------------------------------------------
class TestRequirementBoundary:
    def test_caller_true_cannot_authorize_unproven_composition(self, msft_data):
        cws, _ = _calendar_cws(msft_data)
        broken = _replace_constituent(
            cws, "prior_ytd",
            period_end=cws.composition.composition.constituents[2].period_end.replace(day=1),
        )
        req = SecEvidenceRequirement(
            policy=SecEvidencePolicy.ENABLED,
            composition_with_selection=broken,
            acquirer=T304._MapAcquirer({}),
            fiscal_progression_ok=True,  # caller-supplied authorization attempt
        )
        decision = enforce_production_sec_evidence(req)
        assert decision.qualified is False
        assert decision.ttm_value is None
        assert decision.refusal == "FISCAL_PROGRESSION_REQUIRED"

    def test_declared_false_vetoes_valid_evidence(self, msft_data):
        req = _valid_requirement(msft_data)
        decision = _decide(
            _replace(req, fiscal_progression_ok=False), msft_data,
        )
        assert decision.qualified is False
        assert decision.refusal == "TTM_FISCAL_PROOF_MISMATCH"

    def test_replacement_with_test_only_capability_is_refused(self, msft_data):
        req = _valid_requirement(msft_data)
        context = req._test_context
        test_cap = _issue_test_capability(
            req.composition_with_selection,
            request_identity=req.capability.request_identity,
            source_bytes=req.capability.source_bytes,
            source_sha256=req.capability.source_sha256,
            acquirer_state=req.capability.acquirer_state,
            context_nonce=context.nonce,
            acquirer_token_hash=req.capability.acquirer_token_hash,
            acquirer_id=id(req.acquirer),
        )
        decision = _decide(_replace(req, capability=test_cap), msft_data)
        assert decision.qualified is False
        assert decision.refusal == "TTM_CAPABILITY_TEST_ONLY"

    def test_composition_replacement_with_valid_capability_is_refused(self, msft_data):
        req = _valid_requirement(msft_data)
        parts = list(req.composition_with_selection.composition.composition.constituents)
        replaced_comp = dataclasses.replace(
            req.composition_with_selection.composition.composition,
            constituents=tuple(parts[:-1]),
        )
        replaced_result = dataclasses.replace(
            req.composition_with_selection.composition, composition=replaced_comp,
        )
        cws = SimpleNamespace(
            composition=replaced_result,
            selections=req.composition_with_selection.selections,
            mode=getattr(req.composition_with_selection, "mode", None),
        )
        bad = dataclasses.replace(req, composition_with_selection=cws)
        object.__setattr__(bad, "_test_context", req._test_context)
        decision = _decide(bad, msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None

    def test_production_builder_derives_fiscal_from_validated_evidence(self, msft_data):
        client = T275._FakeCompanyFactsClient(T275._payload())
        build = build_production_sec_evidence_requirement(
            msft_data, ticker="MSFT", cutoff=T275.CUTOFF, client=client,
        )
        # The build annotation and the Gate-side derivation agree, and both come
        # from the composed evidence rather than a hardcoded flag.
        assert build.fiscal_progression_ok is True
        assert fiscal_progression_state(build.composition) is True
        assert build.requirement.fiscal_progression_ok is True

    def test_qualification_matrix_labels_unchanged(self):
        binding = T268._bind()
        observation = T268._obs()
        attested = qualify_sec_evidence(
            observation, binding=binding, artifact_bytes=T268.ARTIFACT,
            fiscal_progression_ok=True,
        )
        assert attested.status is EvidenceTrustStatus.PROCESS_ATTESTED
        assert attested.fiscal_progression_ok is True

        rejected = qualify_sec_evidence(
            observation, binding=binding, artifact_bytes=T268.ARTIFACT,
            fiscal_progression_ok=False,
        )
        assert rejected.status is EvidenceTrustStatus.REJECTED
        assert rejected.refusal_code is SecEvidenceRefusal.FISCAL_PROGRESSION_REQUIRED
        assert rejected.fiscal_progression_ok is False


# ---------------------------------------------------------------------------
# 4. cross-boundary regressions (F-2 / F-3 / T329-T330 fiscal proof)
# ---------------------------------------------------------------------------
class TestCrossBoundaryRegressions:
    def test_f2_test_only_capability_still_cannot_authorize(self, msft_data):
        req = _valid_requirement(msft_data)
        context = req._test_context
        test_cap = _issue_test_capability(
            req.composition_with_selection,
            request_identity=req.capability.request_identity,
            source_bytes=req.capability.source_bytes,
            source_sha256=req.capability.source_sha256,
            acquirer_state=req.capability.acquirer_state,
            context_nonce=context.nonce,
            acquirer_token_hash=req.capability.acquirer_token_hash,
            acquirer_id=id(req.acquirer),
        )
        assert test_cap.test_only is True
        ok, code, _ = verify_capability(
            test_cap, req.composition_with_selection,
            expected_request_identity=req.capability.request_identity,
            expected_source_sha256=req.capability.source_sha256,
            expected_acquirer_state=req.capability.acquirer_state,
            expected_context_nonce=context.nonce,
            expected_acquirer_token_hash=req.capability.acquirer_token_hash,
            expected_acquirer_id=id(req.acquirer),
        )
        assert (ok, code) == (False, "TTM_CAPABILITY_TEST_ONLY")

    def test_f3_source_observation_binding_still_active(self, msft_data):
        req = _valid_requirement(msft_data)
        selected = req.composition_with_selection.selections[1].selected
        object.__setattr__(selected, "value", float(selected.value) + 1.0)
        decision = _decide(req, msft_data)
        assert decision.qualified is False
        assert decision.refusal == "TTM_SOURCE_OBSERVATION_MISMATCH"

    def test_f3_constituent_identity_binding_still_active(self, msft_data):
        req = _valid_requirement(msft_data)
        parts = list(req.composition_with_selection.composition.composition.constituents)
        parts[0] = dataclasses.replace(parts[0], accession_number="0000320193-99-000001")
        replaced_comp = dataclasses.replace(
            req.composition_with_selection.composition.composition,
            constituents=tuple(parts),
        )
        replaced_result = dataclasses.replace(
            req.composition_with_selection.composition, composition=replaced_comp,
        )
        cws = SimpleNamespace(
            composition=replaced_result,
            selections=req.composition_with_selection.selections,
            mode=getattr(req.composition_with_selection, "mode", None),
        )
        bad = dataclasses.replace(req, composition_with_selection=cws)
        object.__setattr__(bad, "_test_context", req._test_context)
        decision = _decide(bad, msft_data)
        assert decision.qualified is False
        assert decision.refusal == "TTM_SOURCE_CONSTITUENT_MISMATCH"

    def test_t329_proof_digest_is_canonical(self):
        _obs, proof = C._proof_case()
        assert fiscal_proof_digest(proof) == fiscal_proof_digest(
            dataclasses.replace(proof))
        assert fiscal_proof_digest(dataclasses.replace(proof, evidence=("x",))) != (
            fiscal_proof_digest(proof))

    def test_t330_exact_calendar_positive_and_negative(self, msft_data):
        cws, _ = _calendar_cws(msft_data)
        assert fiscal_progression_state(cws) is True
        inner = cws.composition.composition
        shifted = _replace_constituent(
            cws, "prior_ytd",
            period_end=inner.constituents[0].period_end,
        )
        assert fiscal_progression_state(shifted) is False
