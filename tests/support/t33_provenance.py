"""Test-only RSA signer for the T33 evidence attestation (T165 — ephemeral key).

The previous static test key was permanently compromised (its private exponent
was committed). T165 removes all committed key material: this module now
generates a **fresh ephemeral key pair in process memory at import time** using
only the Python standard library. Nothing is written to disk, to environment
variables, or to the repository.

Test trust is injected into the verifier by a narrowly scoped monkeypatch in
``tests/conftest.py`` — never by configuring the production trust-anchor
environment variable. A clean subprocess never sees this key.
"""

from __future__ import annotations

import math
import secrets

from analysis.evidence_context_builder import (
    ProvenanceAttestation,
    evidence_context_digest,
)

_E = 65537
_PRIME_BITS = 600  # -> ~1200-bit modulus (>= production MIN_MODULUS_BITS=1024)
_MR_ROUNDS = 24

_SMALL_PRIMES = (
    2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71,
    73, 79, 83, 89, 97,
)


def _is_probable_prime(n: int) -> bool:
    if n < 2:
        return False
    for p in _SMALL_PRIMES:
        if n % p == 0:
            return n == p
    d = n - 1
    r = 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(_MR_ROUNDS):
        a = secrets.randbelow(n - 3) + 2
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(r - 1):
            x = (x * x) % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _gen_prime(bits: int) -> int:
    while True:
        candidate = secrets.randbits(bits) | (1 << (bits - 1)) | 1
        if _is_probable_prime(candidate):
            return candidate


def _egcd(a: int, b: int) -> tuple[int, int, int]:
    if b == 0:
        return (a, 1, 0)
    g, x, y = _egcd(b, a % b)
    return (g, y, x - (a // b) * y)


def _modinv(a: int, m: int) -> int:
    g, x, _ = _egcd(a % m, m)
    if g != 1:
        raise ValueError("modular inverse does not exist")
    return x % m


def _generate_keypair() -> tuple[int, int, int]:
    while True:
        p = _gen_prime(_PRIME_BITS)
        q = _gen_prime(_PRIME_BITS)
        if p == q:
            continue
        phi = (p - 1) * (q - 1)
        if math.gcd(_E, phi) == 1:
            n = p * q
            return n, _E, _modinv(_E, phi)


#: Fresh ephemeral key pair, generated once per test process (never committed).
_N, _E, _D = _generate_keypair()

#: The public half tests inject into the verifier (via monkeypatch only).
TEST_PUBLIC_KEY: tuple[int, int] = (_N, _E)


def issue_context_attestation(context):
    """Sign the complete canonical evidence context with the ephemeral test key."""
    digest = int(evidence_context_digest(context), 16)
    signature = pow(digest, _D, _N)
    return ProvenanceAttestation(format(signature, "x"))


__all__ = ["issue_context_attestation", "TEST_PUBLIC_KEY"]
