"""T47 — production evidence-attestation signer (RA-4).

Why this module exists
----------------------
T40/T42/T44/T46 recorded RA-4: production has a *verifier* for the T33 evidence
attestation (an RSA public key in ``analysis.evidence_context_builder``) but **no
production signing capability**. The only private key lives in the isolated test
support (``tests/support/t33_provenance.py``), and by design the production import
graph contains no signing key and no issuance helper. Production therefore cannot
mint a qualified evidence context and stays ``UNAVAILABLE_NO_EVIDENCE`` →
``UNQUALIFIED``.

This module adds the missing *production signer capability* while keeping the
fail-closed posture:

* A production RSA private key is loaded from an explicitly provisioned
  environment (``UVE_EVIDENCE_SIGNING_KEY`` / ``UVE_EVIDENCE_SIGNING_MODULUS``).
  It is never hard-coded and never read from the test support module.
* When no key is provisioned the signer reports ``UNAVAILABLE_NO_KEY`` and
  :func:`sign_context` raises :class:`SignerUnavailable`. It never fabricates a
  key and never falls back to the test key.
* The signer refuses to sign unless its modulus is the same modulus the verifier
  will trust (``UVE_ATTESTATION_PUBLIC_MODULUS``); a signature the verifier would
  reject is not produced.

The capability alone does not make production ready: an operator must provision a
real key pair, publish the public half to the verifier, and rotate it. Until that
operational configuration exists, ``production_signer_status()`` is not
``AVAILABLE`` and Production Readiness remains BLOCKED.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple

from config import get_logger

log = get_logger("analysis.production_signer")

#: Minimum modulus size accepted for a production signing key. A SHA-256 digest
#: is 256 bits; anything smaller cannot carry a full digest and is refused.
MIN_MODULUS_BITS = 1024

ENV_PRIVATE_EXPONENT = "UVE_EVIDENCE_SIGNING_KEY"
ENV_MODULUS = "UVE_EVIDENCE_SIGNING_MODULUS"
ENV_PUBLIC_EXPONENT = "UVE_EVIDENCE_SIGNING_PUBLIC_EXPONENT"
ENV_VERIFIER_MODULUS = "UVE_ATTESTATION_PUBLIC_MODULUS"
ENV_VERIFIER_EXPONENT = "UVE_ATTESTATION_PUBLIC_EXPONENT"
ENV_REQUIRE_PRODUCTION_SIGNER = "UVE_REQUIRE_PRODUCTION_SIGNER"

DEFAULT_PUBLIC_EXPONENT = 65537


class ProductionSignerStatus(str, Enum):
    #: A production key is provisioned and matches the verifier trust anchor.
    AVAILABLE = "AVAILABLE"
    #: No production key is provisioned (the normal, fail-closed state).
    UNAVAILABLE_NO_KEY = "UNAVAILABLE_NO_KEY"
    #: A key is present but malformed, too small, or does not match the verifier.
    UNAVAILABLE_INVALID_KEY = "UNAVAILABLE_INVALID_KEY"


class SignerUnavailable(RuntimeError):
    """No usable production signing key is provisioned (fail-closed)."""


@dataclass(frozen=True)
class ProductionSignerInfo:
    status: ProductionSignerStatus
    modulus: Optional[int] = None
    public_exponent: Optional[int] = None
    reason: str = ""

    @property
    def available(self) -> bool:
        return self.status is ProductionSignerStatus.AVAILABLE


def _parse_hex_int(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    text = value.strip().lower()
    if text.startswith("0x"):
        text = text[2:]
    if not text:
        return None
    try:
        number = int(text, 16)
    except ValueError:
        return None
    return number if number > 0 else None


def production_signer_info() -> ProductionSignerInfo:
    """Inspect the provisioned production signing key (never raises).

    Returns ``UNAVAILABLE_NO_KEY`` when no key is provisioned, and
    ``UNAVAILABLE_INVALID_KEY`` when a key exists but is malformed, too small,
    or its modulus is not the one the verifier is configured to trust.
    """
    private_raw = os.environ.get(ENV_PRIVATE_EXPONENT)
    modulus_raw = os.environ.get(ENV_MODULUS)
    private_exponent = _parse_hex_int(private_raw)
    modulus = _parse_hex_int(modulus_raw)
    if private_exponent is None or modulus is None:
        # Distinguish "not provisioned" from "provisioned but malformed": a
        # non-empty value that does not parse is an invalid key, never "absent".
        if (private_raw or "").strip() or (modulus_raw or "").strip():
            return ProductionSignerInfo(
                ProductionSignerStatus.UNAVAILABLE_INVALID_KEY,
                reason=(
                    f"production key present but malformed ({ENV_PRIVATE_EXPONENT} / "
                    f"{ENV_MODULUS} is not a positive hex integer)"
                ),
            )
        return ProductionSignerInfo(
            ProductionSignerStatus.UNAVAILABLE_NO_KEY,
            reason=(
                f"no production key provisioned ({ENV_PRIVATE_EXPONENT} / "
                f"{ENV_MODULUS} unset)"
            ),
        )
    if modulus.bit_length() < MIN_MODULUS_BITS:
        return ProductionSignerInfo(
            ProductionSignerStatus.UNAVAILABLE_INVALID_KEY,
            reason=f"modulus is only {modulus.bit_length()} bits (< {MIN_MODULUS_BITS})",
        )
    public_exponent = _parse_hex_int(os.environ.get(ENV_PUBLIC_EXPONENT)) or DEFAULT_PUBLIC_EXPONENT
    # The signer must use the same modulus the verifier trusts, or the
    # signature it produces would be rejected. Refuse rather than emit a
    # signature that cannot verify.
    verifier_modulus = _parse_hex_int(os.environ.get(ENV_VERIFIER_MODULUS))
    if verifier_modulus is None:
        return ProductionSignerInfo(
            ProductionSignerStatus.UNAVAILABLE_INVALID_KEY,
            reason=(
                f"verifier trust anchor {ENV_VERIFIER_MODULUS} is not configured; "
                "a production signature could not be verified"
            ),
        )
    if verifier_modulus != modulus:
        return ProductionSignerInfo(
            ProductionSignerStatus.UNAVAILABLE_INVALID_KEY,
            reason="signing modulus does not match the verifier trust anchor",
        )
    return ProductionSignerInfo(
        ProductionSignerStatus.AVAILABLE,
        modulus=modulus,
        public_exponent=public_exponent,
        reason="production signing key provisioned and matches the verifier",
    )


def production_signer_status() -> ProductionSignerStatus:
    return production_signer_info().status


def production_signer_available() -> bool:
    return production_signer_info().available


def require_production_signer() -> bool:
    """True when the deployment has opted into production-only attestation."""
    return str(os.environ.get(ENV_REQUIRE_PRODUCTION_SIGNER, "")).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def sign_context(context: object) -> object:
    """Sign the complete canonical evidence context with the production key.

    Raises :class:`SignerUnavailable` when no usable production key is
    provisioned. Never falls back to the test key. The returned
    :class:`~analysis.evidence_context_builder.ProvenanceAttestation` verifies
    only against the configured production public key.
    """
    info = production_signer_info()
    if not info.available:
        raise SignerUnavailable(info.reason or "no production signing key")

    from analysis.evidence_context_builder import (
        ProvenanceAttestation,
        evidence_context_digest,
    )

    digest = int(evidence_context_digest(context), 16)
    if digest >= int(info.modulus or 0):
        raise SignerUnavailable("evidence digest exceeds the signing modulus")
    signature = pow(digest, _parse_hex_int(os.environ.get(ENV_PRIVATE_EXPONENT)) or 0, int(info.modulus))
    return ProvenanceAttestation(format(signature, "x"))


def verifier_trust_anchor() -> Optional[Tuple[int, int]]:
    """The (modulus, exponent) the verifier must trust, or ``None`` if unset."""
    modulus = _parse_hex_int(os.environ.get(ENV_VERIFIER_MODULUS))
    if modulus is None:
        return None
    exponent = _parse_hex_int(os.environ.get(ENV_VERIFIER_EXPONENT)) or DEFAULT_PUBLIC_EXPONENT
    return modulus, exponent


__all__ = [
    "ENV_PRIVATE_EXPONENT",
    "ENV_MODULUS",
    "ENV_PUBLIC_EXPONENT",
    "ENV_VERIFIER_MODULUS",
    "ENV_VERIFIER_EXPONENT",
    "ENV_REQUIRE_PRODUCTION_SIGNER",
    "MIN_MODULUS_BITS",
    "ProductionSignerInfo",
    "ProductionSignerStatus",
    "SignerUnavailable",
    "production_signer_available",
    "production_signer_info",
    "production_signer_status",
    "require_production_signer",
    "sign_context",
    "verifier_trust_anchor",
]
