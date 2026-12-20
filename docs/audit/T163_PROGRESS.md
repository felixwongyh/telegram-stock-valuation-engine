# T163 Progress — Eliminate Residual Production Test-Key Trust Path

## Status
**IMPLEMENTED** (committed + pushed on `agent/t18-a03-m5-phase1a-fix2`; see final report for SHA).

## Change
`analysis/evidence_context_builder.py::_trusted_public_key()` now trusts **only** a provisioned
production anchor (`UVE_ATTESTATION_PUBLIC_MODULUS`); malformed anchor → `None`;
`UVE_REQUIRE_PRODUCTION_SIGNER` → `None`; otherwise `None`. The built-in test key constants, the
`UVE_TRUST_TEST_ATTESTATION_KEY` opt-in, and `_test_attestation_trust_enabled()` are **removed**. No
environment-variable combination restores the compromised test key.

Tests provision the test-support key as an explicit anchor via a `tests/conftest.py` autouse fixture
(monkeypatch-scoped, no leakage). Obsolete per-file opt-in fixtures removed.

## Verification (fresh)
- t161 + t163 + affected provenance/signer/qualification: **134 passed**.
- Previously-affected qualification files: **214 passed**.
- Full suite: top-level **3832 / 21 skipped**, stress **183 / 1 skipped**, audit **1673 / 3 skipped**
  → **5688 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed**.

## Constraints honored
Protected qualification/financial files untouched; no production key/signature/caller; SEC ingestion
unchanged; T137–T158 checks intact; T161 work preserved; no merge/PR/deploy.

## Limitation
Committed test key remains compromised; must never be provisioned as a production anchor. Production
signing integration unauthorized; SEC authenticity BLOCKED. Not a production-readiness claim.

## Correction (T165)
The claim "no environment-variable combination restores the test key" was inaccurate: the production
anchor variable could still trust the former committed test modulus. T165 removes all committed key
material (ephemeral runtime key), separates test trust from production config (monkeypatch injection),
and denies the known-compromised modulus. See `docs/audit/T165_TEST_PRODUCTION_TRUST_SEPARATION.md`.
