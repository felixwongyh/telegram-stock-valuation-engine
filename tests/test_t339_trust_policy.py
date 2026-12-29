"""T339 — OFF/SHADOW trust-policy scaffolding only."""
from __future__ import annotations

import pytest

from analysis.production_sec_evidence import load_production_sec_evidence_config
from analysis.sec_trust import (
    ENV_SEC_TRUST_POLICY,
    SEC_TRUST_CLAIM,
    SecTrustConfigError,
    SecTrustPolicy,
    resolve_sec_trust_policy,
    shadow_verify,
)


def test_default_is_off():
    assert resolve_sec_trust_policy({}).policy is SecTrustPolicy.OFF


def test_shadow_is_accepted_but_never_verified():
    policy = resolve_sec_trust_policy({ENV_SEC_TRUST_POLICY: "SHADOW"}).policy
    record = shadow_verify(policy, [object()])
    assert record.attestations_present == 1
    assert record.verified is False
    assert "NOT established" in SEC_TRUST_CLAIM


def test_required_is_unreachable_and_unknown_is_refused():
    with pytest.raises(SecTrustConfigError):
        resolve_sec_trust_policy({ENV_SEC_TRUST_POLICY: "REQUIRED"})
    with pytest.raises(SecTrustConfigError):
        resolve_sec_trust_policy({ENV_SEC_TRUST_POLICY: "ENFORCED"})


def test_off_shadow_do_not_change_production_evidence_config_decision():
    off = load_production_sec_evidence_config({})
    shadow = load_production_sec_evidence_config({ENV_SEC_TRUST_POLICY: "SHADOW"})
    assert off.mode is shadow.mode
    assert off.enforced is shadow.enforced
    assert off.trust_policy is SecTrustPolicy.OFF
    assert shadow.trust_policy is SecTrustPolicy.SHADOW


def test_required_also_cannot_be_smuggled_through_production_config():
    # T341 (F-5): the loader converts the trust-config error into the production
    # configuration refusal the Pipeline already handles, so the refusal is the
    # same decision but it cannot escape the pipeline as an unhandled exception.
    from analysis.production_sec_evidence import ProductionSecEvidenceConfigError

    with pytest.raises(ProductionSecEvidenceConfigError):
        load_production_sec_evidence_config({ENV_SEC_TRUST_POLICY: "REQUIRED"})
    with pytest.raises(SecTrustConfigError):
        resolve_sec_trust_policy({ENV_SEC_TRUST_POLICY: "REQUIRED"})
