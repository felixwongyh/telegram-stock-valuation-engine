"""T267 — process-local attestation signer for SEC artifact bindings.

Scope and threat boundary
-------------------------
This module provides a *process-local* keyed attestation for
``analysis.sec_submission_binding``. It is deliberately narrow:

* The HMAC-SHA256 secret is generated once per process (``secrets.token_bytes``)
  and held in a module-private closure. It is never written to disk, never
  logged, and never returned by any public function.
* Every attestation is bound to the process **epoch** (random per process) and
  to the signer **generation**. Rebinding to a new secret (``reset_signer``)
  or invalidating the signer (``invalidate_signer``) makes previously issued
  attestations fail verification.
* The underscore naming convention and ``__all__`` do **not** create a security
  boundary. Module-level names such as ``_sign`` and ``_ISSUER`` remain
  accessible to any Python importer in this process. This module is a
  **process-local capability mechanism, not a hardened secret-isolation
  mechanism**, and it is not an external SEC signature or proof of SEC origin.
  Verification additionally rejects non-exact binding types and never calls
  overridable methods, so a subclass cannot forge a binding without reaching
  the secret itself (which remains the documented capability boundary).

What this does NOT establish
----------------------------
A process-local HMAC is **not** an SEC digital signature and does **not** prove
SEC-origin authenticity, accession-to-filing-document authenticity, or
cryptographic integrity of a filing. It only proves that *this process* observed
the exact bound fields and content digest and attested to them. In Python, a
caller with import access to module internals can reach the secret; this module
therefore documents a **capability boundary** (private issuer + no public minting
API), not an absolute cryptographic guarantee.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from enum import Enum

SECRET_BYTES = 32


class SignerState(str, Enum):
    ACTIVE = "ACTIVE"
    INVALIDATED = "INVALIDATED"


class SignerInvalidated(RuntimeError):
    """The process-local signer has been invalidated (fail-closed)."""


class _Issuer:
    """Private holder of the process-local secret (never exposed publicly)."""

    __slots__ = ("_secret", "_epoch", "_generation", "_state")

    def __init__(self) -> None:
        self._rotate()

    def _rotate(self) -> None:
        self._secret = secrets.token_bytes(SECRET_BYTES)
        self._epoch = secrets.token_hex(16)
        self._generation = secrets.token_hex(8)
        self._state = SignerState.ACTIVE

    @property
    def epoch(self) -> str:
        return self._epoch

    @property
    def generation(self) -> str:
        return self._generation

    @property
    def state(self) -> SignerState:
        return self._state

    def sign(self, payload: bytes) -> str:
        if self._state is not SignerState.ACTIVE:
            raise SignerInvalidated("process-local signer is invalidated")
        message = self._epoch.encode() + b"\x00" + payload
        return hmac.new(self._secret, message, hashlib.sha256).hexdigest()

    def verify(self, payload: bytes, mac: str, epoch: str) -> bool:
        if self._state is not SignerState.ACTIVE:
            return False
        if not isinstance(mac, str) or not isinstance(epoch, str):
            return False
        if not hmac.compare_digest(epoch, self._epoch):
            return False
        message = self._epoch.encode() + b"\x00" + payload
        expected = hmac.new(self._secret, message, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, mac)

    def invalidate(self) -> None:
        self._state = SignerState.INVALIDATED

    def rotate(self) -> None:
        self._rotate()


_ISSUER = _Issuer()
# Test-only authority is cryptographically separate. Nothing signed here can
# verify under the production issuer, even if a test capability's flag is later
# mutated to False.
_TEST_ISSUER = _Issuer()


def process_epoch() -> str:
    """Return the current process epoch (non-secret; used for replay checks)."""
    return _ISSUER.epoch


def signer_generation() -> str:
    """Return the current signer generation token (non-secret)."""
    return _ISSUER.generation


def signer_state() -> SignerState:
    return _ISSUER.state


def signer_available() -> bool:
    return _ISSUER.state is SignerState.ACTIVE


def verify_payload(payload: bytes, mac: str, epoch: str) -> bool:
    """Verify a keyed attestation. Never raises on malformed input."""
    try:
        return _ISSUER.verify(payload, mac, epoch)
    except Exception:  # pragma: no cover - defensive
        return False


def invalidate_signer() -> None:
    """Invalidate the signer; all subsequent signing/verification fails closed."""
    _ISSUER.invalidate()
    _TEST_ISSUER.invalidate()


def rotate_signer() -> None:
    """Rotate the secret + epoch (simulates a fresh process / key rotation)."""
    _ISSUER.rotate()
    _TEST_ISSUER.rotate()


def _sign_test(payload: bytes) -> tuple[str, str]:
    """Private test-only issuance capability, on a separate issuer/key."""
    return _TEST_ISSUER.sign(payload), _TEST_ISSUER.epoch


def _sign(payload: bytes) -> tuple[str, str]:
    """Private issuance capability. Returns ``(mac, epoch)``.

    Only ``analysis.sec_submission_binding`` imports this. Public callers must
    use :func:`verify_payload`; there is no public minting API.
    """
    return _ISSUER.sign(payload), _ISSUER.epoch


__all__ = [
    "SECRET_BYTES",
    "SignerInvalidated",
    "SignerState",
    "invalidate_signer",
    "process_epoch",
    "rotate_signer",
    "signer_available",
    "signer_generation",
    "signer_state",
    "verify_payload",
]
