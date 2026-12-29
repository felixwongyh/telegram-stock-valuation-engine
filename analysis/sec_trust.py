"""T339 — trust-policy scaffolding for the F-8 delegated source trust.

This module deliberately implements **only** ``OFF`` and ``SHADOW``. ``REQUIRED``
exists solely as a reserved enum value for forward schema compatibility and is not
reachable through configuration in T339.

Nothing here authenticates SEC origin. There is no external signer, no KMS/HSM, no
replay store, and no AAS integration yet. ``SHADOW`` may record that no trust
evidence is available; it never changes a valuation decision.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import Mapping, Sequence

ENV_SEC_TRUST_POLICY = "UVE_SEC_TRUST_POLICY"

#: Claim vocabulary for reports/docs. Kept in one place so no consumer can
#: accidentally upgrade delegated trust into SEC cryptographic authentication.
SEC_TRUST_CLAIM = (
    "Delegated SEC source trust (TLS + controlled CA profile); SEC-origin "
    "cryptographic authentication is NOT established."
)


class SecTrustPolicy(str, Enum):
    """Operational trust policy.

    ``REQUIRED`` is reserved and unreachable in T339; it must not be added to the
    environment parser until an external attestation service exists.
    """

    OFF = "OFF"
    SHADOW = "SHADOW"
    REQUIRED = "REQUIRED"


class SecTrustConfigError(RuntimeError):
    """Trust policy configuration is invalid or reserved (fail closed)."""


@dataclass(frozen=True)
class SecTrustConfig:
    policy: SecTrustPolicy = SecTrustPolicy.OFF


@dataclass(frozen=True)
class SecTrustShadowRecord:
    """What SHADOW actually observed. Never proof of SEC origin."""

    policy: SecTrustPolicy
    attestations_present: int
    verified: bool
    detail: str


def resolve_sec_trust_policy(environ: Mapping[str, str] | None = None) -> SecTrustConfig:
    """Resolve ``OFF``/``SHADOW``; refuse ``REQUIRED`` and unknown values.

    ``REQUIRED`` is intentionally unreachable: accepting it would imply the
    external attestation/replay machinery exists, which it does not in T339.
    """
    env = os.environ if environ is None else environ
    raw = str(env.get(ENV_SEC_TRUST_POLICY, "OFF") or "OFF").strip().upper()
    try:
        policy = SecTrustPolicy(raw)
    except ValueError as exc:
        raise SecTrustConfigError(
            f"{ENV_SEC_TRUST_POLICY}={raw!r} is not OFF or SHADOW"
        ) from exc
    if policy is SecTrustPolicy.REQUIRED:
        raise SecTrustConfigError(
            f"{ENV_SEC_TRUST_POLICY}=REQUIRED is reserved and not enabled in T339"
        )
    return SecTrustConfig(policy=policy)


def shadow_verify(
    policy: SecTrustPolicy,
    attestations: Sequence[object] = (),
) -> SecTrustShadowRecord:
    """Record available trust material without changing any decision.

    There is no external signature verifier in T339, so ``verified`` is always
    ``False`` even when objects are present. Callers must not treat presence as
    verification.
    """
    count = len(tuple(attestations))
    if policy is SecTrustPolicy.OFF:
        return SecTrustShadowRecord(
            policy=policy, attestations_present=count, verified=False,
            detail="trust policy OFF; no external trust evaluation performed",
        )
    if policy is SecTrustPolicy.SHADOW:
        return SecTrustShadowRecord(
            policy=policy, attestations_present=count, verified=False,
            detail=(
                "SHADOW records only; no external signature verification exists in "
                "T339 and no valuation decision is changed"
            ),
        )
    raise SecTrustConfigError("REQUIRED is not implemented in T339")


__all__ = [
    "ENV_SEC_TRUST_POLICY",
    "SEC_TRUST_CLAIM",
    "SecTrustConfig",
    "SecTrustConfigError",
    "SecTrustPolicy",
    "SecTrustShadowRecord",
    "resolve_sec_trust_policy",
    "shadow_verify",
]
