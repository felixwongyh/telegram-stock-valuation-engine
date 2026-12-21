# T163 — Eliminate the Residual Production Test-Key Trust Path (Role A)

**Verdict: IMPLEMENTED.** The permanently compromised built-in test key is **removed from the verifier
entirely**; no environment-variable combination restores it. Tests provision the test key only by
explicitly configuring it as the production anchor. (Production signing integration remains
unauthorized; SEC authenticity remains BLOCKED.)

## Repository
- Branch `agent/t18-a03-m5-phase1a-fix2`; before HEAD `1c9c6d9`.
- Protected files unchanged (hashes verified): `analysis/valuation_qualification.py` `c3ed1aa0`,
  `analysis/fcf_evidence_bundle.py` `cf50fa75`, `analysis/nwc_derivation.py` `2a36c253`,
  `analysis/quarterly_fact_normalizer.py` `375cf515`, `analysis/ttm_composer.py` `70865b50`,
  `tests/test_valuation_qualification.py` `1adc6f94`.

## The T162 finding and the fix
T161 left a residual path: `UVE_TRUST_TEST_ATTESTATION_KEY=1` + no `UVE_REQUIRE_PRODUCTION_SIGNER`
activated the built-in compromised test public key. An ordinary production process could therefore
trust the test key if the flag were accidentally set.

**Fix (T163): remove the opt-in path and the built-in key entirely.** `_trusted_public_key()` now:
1. Returns the provisioned production anchor (`UVE_ATTESTATION_PUBLIC_MODULUS`) — the **only** key
   that can ever be trusted.
2. Returns `None` if that var is configured but malformed (no fallback).
3. Returns `None` under `UVE_REQUIRE_PRODUCTION_SIGNER`.
4. Otherwise `None` (fail-closed default).

Removed: `_ATTESTATION_PUBLIC_N`/`_ATTESTATION_PUBLIC_E` constants, `ENV_TRUST_TEST_ATTESTATION_KEY`,
`_test_attestation_trust_enabled()`. The `production_signer` import-failure path also returns `None`.

## How tests use the test key now
`tests/conftest.py` autouse fixture provisions the test-support key's **public modulus** as the
production anchor (`UVE_ATTESTATION_PUBLIC_MODULUS`/`_EXPONENT`) via `monkeypatch` (auto-restored → no
leakage). This is the legitimate "explicit test-scoped anchor" mechanism; it does not weaken the
production trust logic (only an explicitly provisioned anchor is ever trusted). Per-file opt-in
fixtures (`test_t37`, `test_t18_a04`) were removed; `test_t47` cleanup no longer references the old
flag.

## Behaviour matrix (`_trusted_public_key()`)
| Configuration | Result |
|---|---|
| No anchor, no opt-in (default) | `None` |
| `UVE_TRUST_TEST_ATTESTATION_KEY=1` (old opt-in), no anchor | `None` (inert) |
| `PYTEST_CURRENT_TEST` set, no anchor | `None` |
| Valid `UVE_ATTESTATION_PUBLIC_MODULUS` | that key |
| Malformed `UVE_ATTESTATION_PUBLIC_MODULUS` | `None` |
| `UVE_REQUIRE_PRODUCTION_SIGNER=1` (± opt-in) | `None` |

## Evidence a non-test process cannot trust the test key
`tests/test_t163_test_key_opt_in_hardening.py` spawns **clean subprocesses** (all `UVE_*` stripped) and
proves: no env → `None`; old opt-in (`1/true/yes/on`) → `None`; `PYTEST_CURRENT_TEST` + opt-in → `None`;
valid anchor → the key; malformed anchor → `None`; prod-only + opt-in → `None`; a test-style
attestation cannot verify (`False`). An in-process import smoke confirms `hasattr(_ATTESTATION_PUBLIC_N)`
and `ENV_TRUST_TEST_ATTESTATION_KEY` are both gone.

## Test commands and results (fresh)
- `pytest tests/test_t161_verifier_trust_anchor.py tests/test_t163_test_key_opt_in_hardening.py tests/test_t37_material_metric_qualification.py tests/audit/test_t18_a04_valuation_qualification.py tests/test_t47_production_signer.py tests/test_t47_identity_error.py tests/test_t33_complete_evidence_binding.py tests/test_t23_final_qualification.py` → **134 passed**.
- Previously-affected qualification files (t25/t27/t29/t31/t39/t41/t43) → **214 passed**.
- Full suite partitioned: top-level **3832 passed / 21 skipped**; stress **183 passed / 1 skipped**;
  audit **1673 passed / 3 skipped** → **5688 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on all changed files → **All checks passed**.

## Changed files
- `analysis/evidence_context_builder.py` — removed built-in key + opt-in; anchor-only fail-closed.
- `tests/conftest.py` — provision test key as anchor (replaces opt-in).
- `tests/test_t161_verifier_trust_anchor.py` — rewritten for anchor-only mechanism.
- `tests/test_t163_test_key_opt_in_hardening.py` — new subprocess hardening tests.
- `tests/audit/test_t18_a04_valuation_qualification.py` — removed obsolete fixture (E741 fix retained).

## Remaining limitations
- The committed test private key is still compromised; it must never be provisioned as a production
  anchor. The permanent fix (rotate/remove it, provision a real production key) is a separate task.
- No production key created; no production signing caller; SEC ingestion authenticity unchanged.
- **Not** a production-readiness claim. Production signing integration is unauthorized and SEC
  authenticity remains BLOCKED.

---

## Correction (T165) — this report's "no env combination restores the test key" claim was inaccurate

T164 independently showed that although T163 removed the built-in key constants and the
`UVE_TRUST_TEST_ATTESTATION_KEY` opt-in, the **production anchor variable**
`UVE_ATTESTATION_PUBLIC_MODULUS` could still be set to the former committed test modulus, which restored
trust (and `UVE_REQUIRE_PRODUCTION_SIGNER=1` did not prevent it). Additionally `tests/conftest.py`
provisioned that modulus through the same production env var.

T165 fixes the underlying boundary:
- All committed test key material is removed; the test key is generated **ephemerally at runtime**
  (in-memory only) in `tests/support/t33_provenance.py`.
- Test trust is injected by a scoped `monkeypatch` of the verifier lookup in `tests/conftest.py` —
  it never sets `UVE_ATTESTATION_PUBLIC_MODULUS`.
- The production verifier rejects the known-compromised modulus even when configured as the anchor
  (secondary safeguard).

This historical T163 claim is corrected, not rewritten. See
`docs/audit/T165_TEST_PRODUCTION_TRUST_SEPARATION.md`.
