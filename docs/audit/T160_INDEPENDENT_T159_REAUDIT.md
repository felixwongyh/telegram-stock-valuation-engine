# T160 — Role B Independent Security Audit of T159 and RA-4 Sequencing

**Role:** Independent security auditor (Role B). READ-ONLY. Only this doc + `T160_PROGRESS.md` added.
**Governing rule:** It is better to refuse a valid valuation than to emit an incorrect SOLVED valuation.

---

## 1. Repository integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** (unchanged).
- T159 docs present: `docs/audit/T159_SEC_INGESTION_AUTHENTICITY_READINESS.md`, `T159_PROGRESS.md`.
- Protected hashes **match**: `valuation_qualification.py` `c3ed1aa0`, `test_valuation_qualification.py` `1adc6f94`, `fcf_evidence_bundle.py` `cf50fa75`, `nwc_derivation.py` `2a36c253`, `quarterly_fact_normalizer.py` `375cf515`, `ttm_composer.py` `70865b50`.
- No source/test/config changed; worktree preserved; no reset/checkout/clean/stash/commit/push. No key generated, no signature/attestation produced, no env changed.

## 2. Overall verdict: **ACCEPT T159 — RA-4 MUST BE RESEQUENCED**
T159's factual findings are correct and independently reproduced. Its *proposed* smallest next task (RA-4 = provision key + enable `UVE_REQUIRE_PRODUCTION_SIGNER` + connect a `sign_context()` caller) is **not the safest order**: connecting a signing caller before the signing-input contract and the SEC authenticity chain would let a caller convert caller-controlled content into a trusted attestation.

## 3. T159 finding-by-finding verdict
| T159 claim | Independent check | Verdict |
|---|---|---|
| No production signing key; `sign_context()` raises `SignerUnavailable` | `production_signer_info()` → `UNAVAILABLE_NO_KEY` (probe) | **CONFIRMED** |
| Verifier trusts a test-only key by default | `_trusted_public_key()` returns `_ATTESTATION_PUBLIC_N` with no env (probe) | **CONFIRMED** |
| SEC ingestion annual-only, not production-wired, returns `EVIDENCE_READY_UNQUALIFIED` | `_ANNUAL_FORM_PREFIXES=("10-K","20-F")`; status enum; not imported by `main.py`/`telegram_bot`/`providers`/`models` | **CONFIRMED** |
| Production entry passes no SEC evidence → `UNAVAILABLE_NO_EVIDENCE` | `telegram_bot.py:166` `build_qualification_context(data, ticker, cutoff)` only | **CONFIRMED** |
| No 10-Q ingestion | no `10-Q` in ingestion forms | **CONFIRMED** |

## 4. Test-key trust-anchor analysis (severity: **HIGH**)
- **Default trusted key:** `_trusted_public_key()` (`evidence_context_builder.py:83-110`) returns the built-in test key `(_ATTESTATION_PUBLIC_N, _ATTESTATION_PUBLIC_E)` when no env is set — whose **private half is `tests/support/t33_provenance.py::_D/_N`** (probe: `default trust anchor is test key: True`).
- **Env config is optional:** default `require_production_signer()` is `False`; default `production_signer_status()` is `UNAVAILABLE_NO_KEY`.
- **Production execution can use the test anchor** in the default config (no `UVE_ATTESTATION_PUBLIC_MODULUS`, no `UVE_REQUIRE_PRODUCTION_SIGNER`).
- **Fail-closed when opted in:** with `UVE_REQUIRE_PRODUCTION_SIGNER=1` and no production key, `_trusted_public_key()` → **`None`** (verify returns False) and `sign_context()` → **`SignerUnavailable`** (probe).
- **Test-key attestation acceptance:** it verifies under the default config (test key trusted) but is **refused** under production-like config (`require_production_signer=1` no-key → None; or a provisioned prod key, against which a test-key signature fails).
- **Key identity pinning:** the trust anchor is the operator env (`UVE_ATTESTATION_PUBLIC_MODULUS`); an in-process caller cannot substitute it without controlling the environment. Verifier behavior *does* differ between test (test key) and production (prod key / None) — but only via env, not a code "is test" branch.
- **Severity rationale:** HIGH — a **fail-open default** that trusts a non-production key. It is not CRITICAL because the test private key lives outside the production import graph (`tests/`), so a proper deployment cannot mint it; the defect is that the default does not fail closed.

## 5. Signing boundary analysis
- **What is signed:** `evidence_context_digest(context)` = SHA-256 of `evidence_context_payload(context)` (`evidence_context_builder.py:158-186`), which includes `schema, ticker, security_identifier, fx_conversions, cutoff, share_basis, share_concept, currency, policy, require_concept_mapping, facts, mappings, derived, derived_mappings, source_records, provenance_digest, valuation_input_digest`. `ProvenanceAttestation.verify` (`:225`) does textbook RSA `pow(sig,e,N)==digest`.
- **Binds (content):** company ticker/security_identifier, CIK/periods/units **as carried in `facts`**, raw observation values, `mappings`, `source_records`, cutoff, currency, share basis, derived blocks. The digest **changes** if any of these change (so no value-substitution replay within a signed payload).
- **Does NOT bind (provenance):** whether the `facts`/`source_records`/`mappings` were *obtained from SEC* vs *fabricated by the caller*. The attestation proves "this exact payload was signed by the key", **not** "this payload is genuine SEC data". There is no SEC-accession-to-document, raw-byte-hash, or ingestion-origin field validated by the signer, and no attestation purpose/version/replay-nonce.
- **Omitted trust fields:** ingestion provenance marker, SEC authenticity evidence, MappingDecision source/version attestation, attestation purpose/version. These omissions are exactly what permit the attack in §6.

## 6. Fabricated-context attack analysis (the critical question)
- **`sign_context(context)` (`production_signer.py`) signs ANY object** — it computes `evidence_context_digest(context)` and returns `pow(digest, D, N)`; it does **not** validate that `context` came from validated ingestion (no `_validate_context`, no ingestion-origin check).
- Therefore: an untrusted caller who builds internally-consistent but **fabricated** `facts`/`source_records`/`mappings`, and a "production caller" that invokes `sign_context()` on it, yields an attestation that **verifies** — because it is a valid signature over the fabricated content. **The current design does NOT prevent this.**
- **Exact missing trust boundary:** a *signing-input contract* (accept only an independently-validated ingestion result — a type/marker the caller cannot fabricate) plus a *SEC authenticity chain* (facts proven to originate from SEC-fetched bytes, not caller input). A production key must sign **ingestion output**, never arbitrary caller content.

## 7. SEC authenticity assessment
- `data/sec_edgar_client.py` records **raw-byte SHA-256** (content-addressed `<root>/raw/<sha256>.bin`), is **write-once** (never overwrites), and surfaces **divergences**; "imported by no production module".
- This establishes **transport/source integrity** (the bytes are preserved and tamper-evident), **not independent source authenticity**: it does not prove the bytes were served by SEC vs a caller-supplied store, and it is not wired to the qualification path. No accession→filing→raw-document→fact lineage is enforced end-to-end.

## 8. MappingDecision trust analysis
- `MappingDecision` is produced by application code (`data/sec_concept_resolver.resolve_concept`, composers) and versioned via taxonomy fields, but the `observations`+`mappings` branch accepts **caller-supplied** mappings; `_mapping_binding_issues` checks binding consistency, and the **attestation is the only authenticity gate** — which is unresolved in production. Mapping provenance remains an **upstream trust assumption** (matches T159 §7).

## 9. RA-4 sequencing assessment
Proposed (T159 §11) RA-4 as the single smallest next task = provision key + publish `UVE_ATTESTATION_PUBLIC_MODULUS` + enable `UVE_REQUIRE_PRODUCTION_SIGNER` + connect a `sign_context()` caller. **Unsafe as ordered** because steps G (provision key) and H (connect caller) precede C (signing-input contract) and D (SEC authenticity chain) — the caller would have no independently-validated evidence to sign and could sign caller content (§6).

Recommended dependency-justified order:
1. **A. Remove test-key trust from production defaults** (fail closed by default; tests opt in explicitly). — closes the HIGH finding, no caller/key.
2. **C. Signing-input contract** (accept only validated ingestion results). Depends on D producing them.
3. **D. SEC authenticity chain** (CIK→accession→filing→raw bytes→SHA-256→fact lineage; period/unit/form/amendment). Independent of the signer; can proceed in parallel with C design.
4. **E. MappingDecision provenance/versioning**; **F. Attestation contents/purpose/replay/cutoff**.
5. **G. Provision production key**; **H. Connect caller** only after C+D enforced.
6. **I. Negative tests** proving caller-fabricated content cannot obtain a trusted attestation.

## 10. Smallest safe next task
**A — remove the test-key trust from production defaults** (make `_trusted_public_key()` fail closed unless a production anchor is configured, with an explicit test-only opt-in for the suite). It is small, self-contained, closes the HIGH default-trust finding, and does **not** connect a caller or provision a key. It must not weaken any T137–T158 qualification logic.

## 11. Existing qualification protections (must remain intact)
T137 share-count, T139 normalizer, T140 TTM composer, T142/T143 NWC, T144/T146 FCF composer, T149/T150 bundle+lineage, T151–T158 qualification + T155/T157 fiscal-calendar/q.value controls — all present and hashed-stable (`valuation_qualification` `c3ed1aa0`, test `1adc6f94`). None may be bypassed on integration. **No production integration is authorized by this audit.**

## 12. Production-readiness conclusion
**Not production-ready (BLOCKED — AUTHENTICITY MODEL INSUFFICIENT), as T159 concluded.** Fail-closed behavior holds (no SOLVED, no fabricated evidence in production), but: no production key, test-key default trust (HIGH), no production SEC ingestion wiring, no 10-Q ingestion, and — critically — `sign_context()` will sign any context, so a caller connecting it today would launder caller-controlled content. RA-4 must be resequenced; the next authorized task is **A**.

No source/test/config changed; T152–T159 documents untouched; no commit/push/branch change.

**Report SHA256:** `1782646d71d9eae45697187094f36496ea3d85baa5c74c5b2798750c22c7b23e`
