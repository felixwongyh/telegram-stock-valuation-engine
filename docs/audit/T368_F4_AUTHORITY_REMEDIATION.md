# T368 — Role-A remediation of the T367 F-4 acquisition-authority bypasses

Verdict: **FIXED (F-4 not sealed — a fresh independent Role-B audit, T332/T369,
is mandatory before F-4 can be called CLOSED).**

Production readiness remains BLOCKED.

## 1. What T367 demonstrated

| # | Bypass | Root cause |
|---|---|---|
| T367-1 | `from data.acquisition import PROVIDER_CAPABILITY, claim` minted provider authority for any object | the capability token and `claim()` were ordinary public attributes of `data.acquisition` |
| T367-2/4 | `adopt_declared_snapshot(...)` granted authority on its own | the operator decision (`UVE_TRUST_FROZEN_SNAPSHOT` + frozen cache) was enforced only in the provider *wrapper* |
| T367-3 | a record kept authority after `field_provenance` was rewritten | `field_provenance` was in `_IDENTITY_EXCLUDED`, yet `ttm_construction_provenance()` and SOLVED eligibility read it |
| T367-5 | a genuine record for dataset A authorised a self-consistent fabrication describing dataset B | the gate verified the record's MAC but never compared it with the evidence's own facts |

## 2. What was changed

| File | Change |
|---|---|
| `data/_provider_authority.py` (new) | private issuer: `open_claim()`, `open_claim_with_facts()`. Imported only by `data.providers`. Holds the mint token; the record constructor still raises for everyone. |
| `data/acquisition.py` | removed exported `ProviderCapability` / `PROVIDER_CAPABILITY` / `_MINT` and the public `claim()`; made claim an internal helper. Added the facts projection (`qualification_facts`, `facts_fingerprint`), `operator_snapshot_trusted()`, `TRUSTED_SNAPSHOT_ENV` / `FREEZE_ENV`, and hardened `verify_serialized()` (empty facts fingerprint refused). `adopt_declared_snapshot()` now enforces the operator decision itself. `field_provenance` removed from `_IDENTITY_EXCLUDED`. Record schema → `t368-acquisition-record-v3`. |
| `data/providers.py` | imports `open_claim` from the private module; `_trusted_frozen_snapshot()` delegates to `operator_snapshot_trusted()`; claims are made after the preparation path has finished mutating the record. |
| `data/provenance.py` | `backfill_legacy_provenance()` — the same explicit `UNKNOWN_LEGACY` stamping used on cache read, now also applied at claim time so a legitimate JSON round trip cannot change the identity. |
| `models/reverse_dcf.py` | the model's evidence block carries the record's sealed facts projection (`qualification_facts`) for gate re-derivation. |
| `analysis/final_qualification.py` | gate re-derives the facts digest from the evidence, compares it with the record's MAC'd fingerprint (`hmac.compare_digest`), then cross-checks the TTM rows / consumed figures / share count against that projection (`_facts_binding_problem`). |
| `tests/_production_shape.py`, `tests/audit/test_t18_a04_valuation_qualification.py`, `tests/test_precision_fixes.py`, `tests/test_t366_acquisition_authority.py`, `tests/sec_guard_allowlist.py` | fixtures updated for the moved issuance; allowlist line numbers refreshed (no transport change). |
| `tests/test_t368_acquisition_authority_binding.py` (new) | 28 cases driving the real model and the real gate. |

## 3. Reference classification

| Identifier | Deleted | Retained (why) |
|---|---|---|
| `PROVIDER_CAPABILITY`, `ProviderCapability`, `claim` | public names in `data.acquisition` | the private class `_ProviderCapability` and the internal `claim()`/`open_claim()` remain in `data._provider_authority`, the single auditable issuance site |
| `facts_fingerprint` | — | retained: it is the binding between a record and the qualification facts the gate re-derives |
| `field_provenance` (in `_IDENTITY_EXCLUDED`) | the exclusion | retained inside the bound identity: it is consumed by the genuine-construction check |

No remaining boolean or caller-supplied flag can authorise production capability:
there is no public mint, and every record is verified against the bytes it was
sealed to *and* the facts the evidence claims.

## 4. Evidence

* Mutation checks (each guard disabled in turn, then restored):
  operator decision skipped → 3 failures; `field_provenance` re-excluded → 3
  failures; facts cross-check disabled → 1 failure; digest guard weakened → the
  dataset-A/B test fails.
* Full suite, one command: `pytest tests/ -q` → **7610 passed, 30 skipped**.
* `ruff check` (E4,E7,E9,F) on every changed file: passed. `git diff --check`: clean.

## 5. Honest limitations

* Arbitrary code with unrestricted import rights in this interpreter can still
  import `data._provider_authority` and claim invented data. No Python-level
  mechanism separates library code from an attacker in the same process; the
  guarantees are (a) the ordinary public surface cannot mint authority and
  (b) every record is cryptographically bound to data *and* facts.
* `field_provenance` inside the identity means a caller who mutates stamps on a
  sealed object loses authority — including "helpful" rewrites. That is the
  intended direction of failure.
* The gate still trusts the *shape* of the facts projection it is given; it
  re-derives its digest and cross-checks it against the rows/shares in the same
  evidence. A fabrication must therefore be self-consistent **and** describe the
  dataset a genuine record was sealed to.
