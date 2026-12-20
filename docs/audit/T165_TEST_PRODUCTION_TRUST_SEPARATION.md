# T165 — Eliminate Test-Key / Production Trust-Anchor Conflation (Role A)

**Verdict: IMPLEMENTED.** Test verification is now separated from production trust-anchor
configuration; the committed compromised private key is removed (ephemeral runtime key); the
production verifier denies the known-compromised modulus even if configured as the anchor.
**SEC authenticity remains BLOCKED** until independently verified genuine ingestion/provenance exist.
This is not a production-readiness claim and does not authorize production signing.

## Repository
- Branch `agent/t18-a03-m5-phase1a-fix2`; before HEAD `00220525fe04c1df25560ff5660742fbc8ab032f`.
- Protected files unchanged (verified): `valuation_qualification.py` `c3ed1aa0`,
  `fcf_evidence_bundle.py` `cf50fa75`, `nwc_derivation.py` `2a36c253`,
  `quarterly_fact_normalizer.py` `375cf515`, `ttm_composer.py` `70865b50`,
  `test_valuation_qualification.py` `1adc6f94`.

## T164 findings resolved
1. The committed test key can no longer be configured as the anchor → **removed the committed key**
   (ephemeral runtime keygen) and **denied the known-compromised modulus** in `_trusted_public_key`.
2. `tests/conftest.py` no longer provisions the test modulus via `UVE_ATTESTATION_PUBLIC_MODULUS` →
   test trust is injected by a **scoped `monkeypatch`** of the verifier lookup (auto-restored).
3. `UVE_REQUIRE_PRODUCTION_SIGNER=1` still cannot enable test trust (wrapper and real verifier both
   return `None`).

## Implementation
- `tests/support/t33_provenance.py` — replaced the committed static key with a **stdlib RSA key
  generator** (Miller–Rabin + egcd) producing a fresh ~1200-bit key pair at import, in memory only.
  No key material is written to disk, env, or the repo. `issue_context_attestation` signs with the
  ephemeral private exponent; `TEST_PUBLIC_KEY` exposes the public half to tests.
- `tests/conftest.py` — autouse fixture replaces the module attribute
  `analysis.evidence_context_builder._trusted_public_key` with a wrapper that honours a real production
  anchor / production-only mode / malformed anchor, and only falls back to the ephemeral test key when
  no production trust is configured. `monkeypatch` restores it after each test; **no env var is set**.
- `analysis/evidence_context_builder.py` — added `_KNOWN_COMPROMISED_TEST_MODULUS`; `_trusted_public_key`
  returns `None` when the configured anchor equals it (secondary safeguard; the primary fix is the
  absence of any committed private key).
- `tests/test_t161_verifier_trust_anchor.py` — rewritten to exercise the **real** verifier (captured at
  import, before the conftest patch), including the denylist.
- `tests/test_t163_test_key_opt_in_hardening.py` — corrected docstring + a subprocess test proving the
  former committed modulus is rejected.
- `tests/test_t165_trust_separation.py` — new focused regression suite (below).

## Before/after trust-boundary behaviour matrix (`_trusted_public_key`)
| Configuration | Before (T163) | After (T165) |
|---|---|---|
| No anchor, no opt-in (default) | `None` | `None` |
| `UVE_TRUST_TEST_ATTESTATION_KEY=1` | `None` | `None` |
| `PYTEST_CURRENT_TEST` set, no anchor | `None` | `None` |
| Anchor = **former committed test modulus** | **trusted (compromised!)** | `None` (denylist) |
| Anchor = ephemeral random modulus | trusted | trusted (random, never committed) |
| `UVE_REQUIRE_PRODUCTION_SIGNER=1` (± opt-in) | `None` | `None` |
| Malformed anchor | `None` | `None` |
| Test trust source | env `UVE_ATTESTATION_PUBLIC_MODULUS` | scoped monkeypatch (no env) |

## Evidence: no committed compromised private key remains usable
- `tests/test_t165_trust_separation.py::test_no_committed_private_key_material` — source scan asserts
  `tests/support/t33_provenance.py` has no `_D = <digits>` / `_N = <digits>` literal and does not
  contain the known-compromised modulus.
- `test_clean_process_former_committed_modulus_rejected` (subprocess) — configuring the former modulus
  as the anchor yields `None`.
- The private exponent is generated at runtime and never leaves process memory.

## Evidence: test-only injection does not alter production trust configuration
- `test_production_verifier_and_env_are_clean_during_test_fixture` — while the autouse fixture is
  active, `UVE_ATTESTATION_PUBLIC_MODULUS` and `UVE_TRUST_TEST_ATTESTATION_KEY` are unset and the real
  verifier is fail-closed. (This asserts the in-fixture state, not post-teardown state; monkeypatch
  restoration itself is covered by pytest's guarantee and the subprocess isolation tests.)
- `test_test_only_injection_not_inherited_by_subprocess` — in-process verifier returns the ephemeral
  key, but a clean subprocess returns `None`.

## Subprocess regression results
`tests/test_t163_test_key_opt_in_hardening.py` + `tests/test_t165_trust_separation.py` spawn clean
processes (all `UVE_*` stripped): no anchor → `None`; old opt-in (`1/true/yes/on`) → `None`;
`PYTEST_CURRENT_TEST` → `None`; former committed modulus → `None`; prod-only + opt-in → `None`;
real test signature cannot verify (`False`); a different key rejected; malformed anchor → `None`.

## Test commands and results (fresh)
- Focused (t165 + t161 + t163 + t47 + t47_identity + t37 + t18_a04 + t33 + t23) → **152 passed**.
- Previously-affected qualification files (t25/t27/t29/t31/t39/t41/t43) → **214 passed**.
- Full suite partitioned: top-level **3850 passed / 21 skipped**; stress **183 passed / 1 skipped**;
  audit **1673 passed / 3 skipped** → **5706 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on all changed Python files → **All checks passed**.

## Remaining limitations
- The production verifier still trusts *any* syntactically valid, non-denylisted anchor — genuine
  anchor authenticity (who provisioned it) is out of scope. The denylist covers only the one known
  compromised modulus.
- No production key/signature/caller created; no SEC ingestion authenticity implemented.
- Ephemeral test key is regenerated per process (nondeterministic); tests must not depend on a fixed key.

## Statement
Production signing integration remains **unauthorized**, and **SEC authenticity remains BLOCKED**
until independently verified genuine ingestion and provenance are implemented. No merge/PR/deploy.
