# T136 — Qualification Input Architecture Audit (read-only)

Role A. Read-only. **No source/test changes.** Rule: **宁可少一只 SOLVED，也不能多一只错误的
SOLVED.** Verdict: **ARCHITECTURAL BLOCKERS REMAIN.**

## 1. Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged). No source/test modified.
- Verified: ingestion `c20f994c`, bridge `2ebb5a69`, builder `b1cdfa67`, qualification `598730d4`,
  D4 `57638118`, PIT gate `003eb0d4`, telegram `e4403721`; `production_signer_status() ==
  UNAVAILABLE_NO_KEY`.

## 2. Exact builder contract (`build_qualification_context` → `_validate_context`)
Observations path (when `qualification_context`/`qualified_snapshot` absent):
1. `_mapping_binding_issues`: `observations` and `mappings` must be **1:1** (no orphan/unmapped).
2. `data.ticker` required and == `target_ticker` (`TARGET_TICKER_MISSING`/`TARGET_TICKER_CONFLICT`).
3. `data.market.security_identifier` required (`SECURITY_IDENTITY_UNVERIFIABLE`).
4. Build `ValuationEvidenceContext(cutoff, facts=observations, mappings, ticker, currency,
   security_identifier, share_basis, share_concept)` + `source_records` + `provenance_digest` +
   `valuation_input_digest`.
5. `_validate_context` requires, in order: `provenance_digest` present+match; `source_records`
   present and per-observation `cik/period_end/filed/source_sha256/unit` == source record;
   **`provenance_attestation` (a `ProvenanceAttestation`) present and `verify(context)` true**
   (else `CONTEXT_PROVENANCE_UNATTESTED`); context CIKs == target CIK; context periods ∩ statement
   periods; **`data.ttm.period_end` ∈ context periods** (else `CONTEXT_TTM_PERIOD_MISMATCH`);
   `market.as_of`/`price_timestamp` == cutoff; then `qualify_valuation_inputs(context)`.

`qualify_valuation_inputs`: required **`revenue`**, **`shares_outstanding`** (each via `qualify_fact`
= observation + mapping + cutoff + policy), and **`free_cash_flow`** (DERIVED from component facts via
`qualify_derived_fcf`). Missing → `MISSING_EVIDENCE`; never silently qualified.

**Why annual-only is rejected (confirmed):** (a) no `provenance_attestation` → `UNATTESTED`;
(b) no `shares_outstanding` observation (share evidence unwired) → `MISSING_EVIDENCE`;
(c) `ttm.period_end` ∉ annual context periods → `TTM_PERIOD_MISMATCH`; (d) no derived FCF sources →
`MISSING_EVIDENCE`. Existing test `test_builder_context_fails_closed_on_annual_only_bridge` asserts
`REJECTED` — **must not be weakened.**

## 3. TTM Evidence readiness — **PARTIAL / conditional (no SEC quarterly/TTM)**
- SEC ingestion is **annual-only**: `_ANNUAL_FORM_PREFIXES = ("10-K","20-F")`, durations
  300–400 days. **No 10-Q / quarterly** path; **no quarterly→TTM composer** in ingestion or bridge.
- Quarterly revenue/op-income/D&A/tax/OCF/capex: **not provided** by SEC.
- The **TTM** the model consumes (`data.ttm.*`) is the **provider** value (Yahoo), **not** SEC-
  authenticated. The builder only checks `ttm.period_end ∈ context periods`; `qualify_valuation_inputs`
  qualifies the **annual** observation, not the provider TTM value.
- Missing: quarterly ingestion + TTM composition (period-overlap, fiscal-year boundary, restatement,
  PIT). **Do not assume annual substitutes for TTM**; do not fabricate quarterly facts.

## 4. Share Count Evidence readiness (D1–D4) — **accepted, but not wired into qualification**
- D1 `bridge_share_fact` → `BridgedShareFactProvenance` (Phase C chain re-verified).
- D2 `share_evidence_to_observation(evidence, fact)` → `FilingFactObservation` (shares; re-runs D1
  verification). D3 `compose_share_mapping` → `MappingDecision`. D4 `verify_share_mapping` →
  re-derives from authenticated evidence + fact.
- Diluted selection: `WeightedAverageNumberOfDilutedSharesOutstanding` (weighted_avg_diluted),
  basic = `...Basic`, period-end = `Entity/CommonStockSharesOutstanding`; **basis must match** the
  builder's `target_share_basis` (default `"ttm"` — a **mismatch** vs the D2 basis must be passed
  explicitly).
- Join: `observations["shares_outstanding"] = D2 observation`, `mappings["shares_outstanding"] = D3
  mapping` (1:1 required). Independent provenance: yes (D1/D2 re-verify Phase C). Can enter the
  builder safely: **yes** (typed observation + mapping), but the **wiring + basis alignment** are
  **missing**; period/price-date compatibility is not explicitly checked beyond `cutoff`.

## 5. Signing lifecycle — **sound, but unwired**
- **Signed object:** `evidence_context_digest(context)` = SHA-256 of `evidence_context_payload` =
  the **entire** context: `schema, ticker, security_identifier, fx_conversions, cutoff, share_basis,
  share_concept, currency, policy, require_concept_mapping, facts, mappings, derived,
  derived_mappings, source_records, provenance_digest, valuation_input_digest`.
- **Trust anchor:** `_trusted_public_key()` — (1) `UVE_ATTESTATION_PUBLIC_MODULUS` (production) →
  trusted; (2) `UVE_REQUIRE_PRODUCTION_SIGNER` + no production key → nothing trusted; (3) otherwise
  the test key. **Key identity:** `production_signer_info()` → `AVAILABLE` / `UNAVAILABLE_NO_KEY` /
  `UNAVAILABLE_INVALID_KEY` (size + match).
- **Signing-before-validation:** `sign_context` signs **any** context (attests its actual content,
  including incomplete ones). This is **not** a false-SOLVED risk because `_validate_context` still
  rejects incomplete/invalid contexts after the attestation. The design **supports** signing only a
  fully assembled+permitted context (identity/policy are in the payload), but **does not enforce**
  it — the caller must sign a complete context.
- **`sign_context` has no caller** (verified). **Test-only isolation:** `sign_context` never uses the
  test key; `UVE_REQUIRE_PRODUCTION_SIGNER` makes the verifier distrust it. No security-design
  amendment required; the signing **primitive** is sound — the **caller** is missing.

## 6. Missing dependencies
- M1: no production caller assembles **financial + share** observations into one context.
- M2: no `sign_context` caller (sign only a fully assembled+permitted context).
- M3: no production signing key (ops).
- M4: share evidence (D1–D4) not wired to `shares_outstanding` observation/mapping; basis alignment.
- M5: TTM: no SEC quarterly/TTM composition; provider TTM is not SEC-authenticated; period alignment.

## 7. Dependency graph
`SEC annual ingestion → bridge (annual obs/maps) → [SEC quarterly/TTM: ABSENT] → Share D1→D2→D3→D4
(shares obs+map) → combined observations (financial+shares) → context construction (builder) →
signing (sign_context: NO CALLER) → verification (_validate_context) → qualification
(qualify_valuation_inputs) → final qualification → dashboard.`

**Minimum sequence (dependency-ordered):**
- Ops prerequisite: provision production signing key + verifier trust anchor.
- Code 1: assemble share `shares_outstanding` observation+mapping from D1–D4 (basis-aligned).
- Code 2: assemble combined context (financial annual + shares) + `sign_context` **after** full
  assembly + `_validate_context` (the signing caller).
- Code 3: TTM alignment / quarterly composition so `ttm.period_end` binds to SEC evidence.
- Code 4: wire the adapter at the entry point; apply the T134 unified PIT gate.

## 8. Blockers
- **P0:** M1 (combined-context assembly), M2 (signing caller), M3 (key), M4 (share wiring),
  M5 (TTM alignment/composition) — no genuine SOLVED possible until all are addressed.
- **P1:** restatement handling; fiscal-boundary/period-overlap for TTM; dashboard revalidation of the
  signed result.
- **P2:** multi-currency; golden-set automation.

## 9. Recommended single next task (T137)
**Assemble the share-count `shares_outstanding` observation+mapping from the accepted D1–D4 chain
(basis-aligned), as a narrow pure adapter — not wired into production.**
- Scope: `analysis/qualification_share_input.py` (or similar) `+` tests; consumes `ShareCountEvidence`
  + bridged `ShareFact` → D2 `FilingFactObservation` + D3 `MappingDecision`, keyed as
  `shares_outstanding`, with explicit `target_share_basis`.
- Independently testable with the accepted D1–D4 fixtures; reuses (does not modify) D1–D4/D4 verifier.
- Preserves security (fail-closed; no signing, no key, no SOLVED); no production wiring; no refactor.
- Rationale: it is the **narrowest** missing dependency that the signing caller will consume; the
  signing caller (M2) and TTM (M5) remain blocked behind the ops key and further evidence work.

## 10. Verdict
**ARCHITECTURAL BLOCKERS REMAIN.** Passing tests ≠ production readiness. No commit/push/merge/PR/deploy.
