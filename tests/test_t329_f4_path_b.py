"""T329 Path B — canonical proof digest and no legacy string fallback."""
from __future__ import annotations

import dataclasses

from analysis.production_sec_evidence import _fiscal_progression_ok
from analysis.sec_ttm_composition import (
    FISCAL_PROOF_SCHEMA_VERSION, fiscal_proof_digest, fiscal_proof_payload,
)
from analysis.ttm_production_identity import _payload, ProductionRequestIdentity
from datetime import datetime, timezone
from analysis.metric_reconciliation import CanonicalMetric
import tests.test_sec_ttm_composition as C


def test_proof_is_versioned_and_digest_is_canonical():
    _obs, proof = C._proof_case()
    assert proof is not None
    assert proof.schema_version == FISCAL_PROOF_SCHEMA_VERSION
    assert proof.canonical_digest == fiscal_proof_digest(proof)
    assert fiscal_proof_digest(proof) == fiscal_proof_digest(dataclasses.replace(proof))
    assert fiscal_proof_payload(proof)["schema_version"] == FISCAL_PROOF_SCHEMA_VERSION


def test_proof_mutation_changes_digest():
    _obs, proof = C._proof_case()
    changed = dataclasses.replace(proof, evidence=("tampered",))
    assert fiscal_proof_digest(changed) != fiscal_proof_digest(proof)


def test_capability_payload_binds_proof_digest():
    _obs, proof = C._proof_case()
    digest = fiscal_proof_digest(proof)
    _obs2, proof2 = C._proof_case()
    identity = ProductionRequestIdentity(
        request_id="r", ticker="X",
        cutoff=datetime(2026, 1, 1, tzinfo=timezone.utc),
        metric=CanonicalMetric.REVENUE,
    )
    assert _payload(
        None, identity, None, "", False, "", "", "", None,
        fiscal_proof_digest=digest,
    ) != _payload(
        None, identity, None, "", False, "", "", "", None,
        fiscal_proof_digest="",
    )
    assert digest == fiscal_proof_digest(proof2)


def test_alignment_evidence_alone_cannot_supply_fiscal_authority():
    legacy = type("C", (), {"alignment_evidence": (
        "prior_ytd.end == current_ytd.end - 1 calendar year (2022-09-30)",
    )})()
    assert _fiscal_progression_ok(legacy) is False


def test_exact_calendar_composition_is_accepted_structurally():
    from tests.test_t306_ttm_identity_digest import _scaled
    from tests.test_t304_ttm_fact_verification import _cws
    from data import DataValidator, FinancialNormalizer, SyntheticDataProvider
    d = DataValidator.validate(FinancialNormalizer.normalize_all(
        SyntheticDataProvider().get_financial_data("MSFT")))
    comp = _cws(_scaled(d)).composition.composition
    assert comp.fiscal_progression_proof is None
    assert _fiscal_progression_ok(comp) is True
