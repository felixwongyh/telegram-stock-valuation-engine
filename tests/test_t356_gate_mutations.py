"""T356 — M-1 Gate transport-policy mutation probe (positive control included)."""
from __future__ import annotations

import dataclasses

from analysis.sec_evidence_gate import enforce_production_sec_evidence
from tests.test_t341_f8_trust_boundary import _V4Case


def test_m1_transport_policy_mutation_is_refused(msft_data):
    case = _V4Case(msft_data)
    forged = dataclasses.replace(case.capability, transport_policy_sha256="f" * 64)
    req = dataclasses.replace(
        case.req, capability=forged, transport_policy_sha256="f" * 64,
    )
    decision = enforce_production_sec_evidence(
        req,
        expected_ttm_value=float(case.composition.value),
        expected_request_identity=case.context.request_identity,
        request_context=case.context,
    )
    assert decision.qualified is False
    assert decision.ttm_value is None
    assert decision.refusal in {
        "TTM_TRUST_BUNDLE_MISMATCH", "TTM_CAPABILITY_INVALID",
        "SEC_EVIDENCE_REJECTED", "TTM_TRANSPORT_POLICY_MISMATCH",
    }
