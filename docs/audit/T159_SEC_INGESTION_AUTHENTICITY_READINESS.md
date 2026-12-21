# T159 — Production SEC Ingestion & Authenticity-Chain Readiness Audit (Role A)

READ-ONLY audit. No source, test, or config changed. Only this document and `T159_PROGRESS.md` were added.

## 1. Executive verdict

**BLOCKED — AUTHENTICITY MODEL INSUFFICIENT.**

The qualification architecture (T33–T158) is real, layered, and fail-closed, and production
currently emits **no SOLVED** (it is unqualified by construction). But a genuine production SEC
ingestion → independently attested evidence chain **does not exist**:

1. **No production signing key.** `analysis/production_signer.py::production_signer_info()` reports
   `UNAVAILABLE_NO_KEY` unless `UVE_EVIDENCE_SIGNING_KEY`/`..._MODULUS` are provisioned;
   `sign_context()` raises `SignerUnavailable`. `sign_context()` has **no production caller**.
2. **The verifier trusts a test-only public key by default.** `analysis/evidence_context_builder.py:74-116`
   (`_ATTESTATION_PUBLIC_N`, `_trusted_public_key()`): with no production key and no
   `UVE_REQUIRE_PRODUCTION_SIGNER`, the verifier trusts the key whose **private half lives in
   `tests/support/t33_provenance.py`**. Authenticity is therefore not independently established in
   the default deployment.
3. **SEC ingestion exists but is annual-only and not wired to production.** `analysis/sec_evidence_ingestion.py`
   (T47) fetches `companyfacts` via the real `data/sec_edgar_client.py`, but only `10-K`/`20-F`
   (`_ANNUAL_FORM_PREFIXES`), returns `EVIDENCE_READY_UNQUALIFIED` (never `QUALIFIED`), and
   `sec_edgar_client` states "imported by no production module."
4. **The production entry point passes no SEC evidence.** `telegram_bot/telegram_bot.py:158-165` calls
   `build_qualification_context(data, ticker=…, cutoff=…)` with no observations/snapshot/context → the
   builder returns `UNAVAILABLE_NO_EVIDENCE`.
5. **No quarterly (10-Q) SEC ingestion.** `grep "10-Q"` in the SEC ingestion/bridge/client returns
   nothing.

## 2. Repository integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged; read-only audit).
- Protected hashes match the T159 baseline: `analysis/valuation_qualification.py` `c3ed1aa0`,
  `tests/test_valuation_qualification.py` `1adc6f94`, `analysis/fcf_evidence_bundle.py` `cf50fa75`,
  `analysis/nwc_derivation.py` `2a36c253`, `analysis/quarterly_fact_normalizer.py` `375cf515`,
  `analysis/ttm_composer.py` `70865b50`.
- Worktree preserves all accumulated T16–T158 changes (modified production files + untracked modules
  + audit docs). No reset/clean/stash/checkout performed.

## 3. Existing architecture inventory (exact files/functions)

| Concern | File / function | Status |
|---|---|---|
| SEC HTTP + raw bytes + SHA-256 | `data/sec_edgar_client.py` (`SecOutcome`, `SecRawEvidenceStore`, divergences) | Implemented & tested; **"imported by no production module"** |
| SEC submissions/CIK | `data/industry_resolver.py` (`resolve_identity`, SEC EDGAR `submissions`), `data/identity_resolver.py` | Implemented |
| Fact extraction → `FilingFactObservation` | `data/filing_facts.py` (`extract_facts`), `SecProvenance` (cik/accession/form/filed/period/source_sha256) | Implemented |
| Concept mapping (`MappingDecision`) | `data/sec_concept_resolver.py` (`resolve_concept`, `MappingDecision`), `analysis/sec_concept_mapping_composer.py` | Implemented |
| PIT cutoff / admissibility | `data/pit_cutoff_resolver.py` (M4) | Implemented |
| Independent SEC ingestion | `analysis/sec_evidence_ingestion.py` (`ingest` → `SecIngestionResult`) | **Annual-only; returns EVIDENCE_READY_UNQUALIFIED; not production-wired** |
| Evidence context + attestation | `analysis/evidence_context_builder.py` (`build_qualification_context`, `_validate_context`, `ProvenanceAttestation`, `_trusted_public_key`) | Implemented; verifier default = test key |
| Signing | `analysis/production_signer.py` (`sign_context`, `production_signer_info`, `verifier_trust_anchor`) | Capability only; no key; no caller |
| TTM/NWC/FCF bundle + qualification | `analysis/{quarterly_fact_normalizer,ttm_composer,nwc_derivation,fcf_composer,fcf_evidence_bundle,valuation_qualification}.py` | Implemented (T137–T158), test-driven |
| Share-count evidence (T137) | `analysis/{share_count_evidence,share_evidence_adapter,share_evidence_bridge,share_fact_producer,share_mapping_composer,share_mapping_verifier,qualification_share_input}.py` | Implemented; **not in production graph** (grep in main/telegram/providers/models empty) |
| Final qualification | `analysis/final_qualification.py`, `models/base.py:2570`, `models/reverse_dcf.py:352,482` | Implemented; consumes context |

## 4. Actual production call graph
`main.py` / `telegram_bot/telegram_bot.py` → `MLHybridClassifier().classify(data)` →
`valuation_cutoff = live_valuation_cutoff()` → `evidence_context_builder.build_qualification_context(data, ticker, cutoff)`
→ **no SEC source → `UNAVAILABLE_NO_EVIDENCE`** → `ModelRouter().run_all(..., qualification_context=None, qualified_snapshot=None)`
→ `models/reverse_dcf.py` `qualify_valuation_inputs(context)` (unqualified) → `models/base.py` `final_qualification`
(unqualified) → report. `data/providers.py:2817` `resolve_segments` feeds shadow segment revenue only.

Transitions: all fail-closed; **no transition produces a genuine SEC-traced, attested context in
production**. The only paths that can reach `QUALIFIED` are `observations`+`mappings` (caller-supplied,
requires an attestation verified against `_trusted_public_key()`) and `qualified_snapshot` — neither is
used by the production entry point.

## 5. Authenticity threat model
- A caller **can** supply `observations`+`mappings` (and a `ValuationEvidenceContext`) to
  `build_qualification_context`; acceptance requires `ProvenanceAttestation.verify()` against the
  trusted key (`_validate_context` → `CONTEXT_PROVENANCE_UNATTESTED` otherwise).
- **Weakness:** in default mode the trusted key is the test-support key whose private half is in
  `tests/support/t33_provenance.py`; a caller importing it could mint an accepted attestation.
  Production mode (`UVE_REQUIRE_PRODUCTION_SIGNER=1`, no prod key) makes `_trusted_public_key()` return
  `None` → fail-closed.
- SEC URL/domain and caller-supplied hashes are **not** treated as proof; binding is via the RSA
  attestation, but that attestation's trust anchor is unresolved in production (no key).
- Independently established today: raw-byte SHA-256 + write-once divergence detection (SEC client,
  but unused in prod), CIK/ticker conflict checks, period/unit/currency consistency, PIT eligibility.
  **Not** established in production: that a context's facts came from SEC at all (no ingestion wired).

## 6. Signing / key readiness
- `production_signer_info()` → `UNAVAILABLE_NO_KEY` (default); `sign_context()` → `SignerUnavailable`.
- `sign_context()` has **no production caller** (only `evidence_context_builder` imports
  `require_production_signer`/`verifier_trust_anchor`; `sec_evidence_ingestion` only reads
  `production_signer_status().value` for reporting). **Hard blocker.**

## 7. MappingDecision trust boundary
- Created by application code (`data/sec_concept_resolver.resolve_concept`, composers). Rules are
  app-controlled and versioned via taxonomy/version fields, but the `observations`+`mappings` branch
  accepts **caller-supplied** mappings; `_mapping_binding_issues` checks binding, and the attestation
  (not the mapping) is meant to prove authenticity. A caller supplying both observations and matching
  mappings is only rejected by the attestation gate — which is unresolved in production (no key).
  **Mapping provenance remains an upstream trust assumption.**

## 8. Quarterly ingestion assessment
- 10-K/20-F annual only. **No 10-Q / 10-Q/A / 10-K/A** ingestion (`grep 10-Q` empty).
- Q1/Q2/Q3 YTD → Q4 (annual−9M) → TTM is implemented in `ttm_composer`/`quarterly_fact_normalizer`
  (T139/T140) but from **caller-supplied** raw observations, not from SEC.
- Cross-FY / non-calendar / 52-53-week are handled by the qualifier/composer logic (T150C/T155) on
  caller-supplied raws; not exercised end-to-end from SEC.
- **Quarterly SEC ingestion: NOT available.**

## 9. Existing protection dependencies (must not be bypassed on integration)
T137 share-count evidence, T139 normalizer, T140 TTM composer, T142/T143 NWC, T144/T146 FCF composer,
T149/T150 FCF evidence bundle + lineage, T151–T158 qualification. All present and hashed-stable; any
production integration must feed them genuine `FilingFactObservation`s and go through
`build_qualification_context` + attestation, never bypass.

## 10. Prioritized blockers
1. **P0 — No production signing key / `sign_context` uncalled** (RA-4). Nothing can be attested.
2. **P0 — Verifier default trust = test-only key**; `UVE_REQUIRE_PRODUCTION_SIGNER` not set → authenticity
   not independent.
3. **P0 — SEC ingestion not wired to production**; `build_qualification_context` receives no SEC facts.
4. **P1 — Annual-only ingestion** (no 10-Q/amendments), so quarterly TTM cannot be SEC-sourced.
5. **P2 — MappingDecision provenance** remains an upstream assumption.

## 11. Smallest safe implementation sequence
1. **RA-4 (single smallest next task):** provision a production RSA key pair via the existing
   `UVE_EVIDENCE_SIGNING_KEY`/`..._MODULUS` contract, publish the public modulus
   (`UVE_ATTESTATION_PUBLIC_MODULUS`), enable `UVE_REQUIRE_PRODUCTION_SIGNER`, and give `sign_context()`
   a genuine production caller that signs only a context already built from independently validated
   evidence. Prove `production_signer_status()==AVAILABLE` and that a default (test-key) attestation is
   refused. This closes the authenticity hole without touching valuation logic.
2. Wire the existing annual `sec_evidence_ingestion.ingest` into `build_qualification_context` for one
   ticker/metric behind the production flag; keep all other results unqualified.
3. Add 10-Q/amendment ingestion before claiming quarterly readiness.

## 12. Production-readiness conclusion
**Not production-ready.** Fail-closed behavior is intact (no SOLVED, no fabricated evidence), but the
authenticity chain is insufficient: no production key, test-key default trust, and no production SEC
ingestion. Verdict: **BLOCKED — AUTHENTICITY MODEL INSUFFICIENT.**
