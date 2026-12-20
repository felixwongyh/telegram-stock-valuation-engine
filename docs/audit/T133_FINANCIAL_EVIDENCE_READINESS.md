# T133 — Financial Evidence Production Readiness Audit (read-only)

Role A. Design/readiness only — no source/test changes. Rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Accepted hashes verified: D4 verifier `57638118`, D4 test `5c87c45f`, D3 composer
  `0ffa3ab3`, D2 adapter `d95c0d8f`, D1 bridge `06bf8b71`, Phase C producer `cc834614`,
  observation composer `4d6d5919`. No source/test modified.

## 2. Genuine Revenue pipeline trace

`ingest_sec_evidence(data, *, cutoff, client=None, ...)` (`analysis/sec_evidence_ingestion.py:383`)
→ fetch (real `SecEdgarClient` when `client=None`) → extract → select annual (10-K/20-F, 300–400
day durations) → reconcile → `SecIngestionResult` (signed capability via `_EvidenceProvenance`).
- Source independence: only the production construction path (`client=None`) sets
  `independent=True`; a caller-supplied client is `independent=False`.
- `bridge_sec_evidence(result, *, cutoff, expected_cik, ticker, currency)` (line 150) requires
  `result.independent is True` **and** `verify_production_provenance(result)` (T66 capability),
  then maps `MATERIAL_INPUTS` to canonical observations + M3 mappings.
- `MATERIAL_INPUTS = {REVENUE, OPERATING_INCOME, DEPRECIATION_AMORTIZATION, INCOME_TAX, CAPEX}`.
- Currency: bridge `currency` vs observation `unit` → `CURRENCY_MISMATCH` refusal.

**Distinctions:** genuine SEC source ✓ → authenticated filing fact ✓ → mapped canonical
observation ✓ → but **qualified Evidence requires the production signer**, which is
**`UNAVAILABLE_NO_KEY`** (probe: `production_signer_status() == UNAVAILABLE_NO_KEY`). The only
private key lives in the isolated test graph. **So a genuine *qualified* Revenue Evidence cannot
be minted in production today** — the code path exists but is gated by an unprovisioned key.

## 3. Genuine FCF pipeline trace

- **No `CanonicalMetric.FCF`.** FCF is **derived** from authenticated components:
  `FCF = OCF − CapEx` (equivalently `NOPAT + D&A − CapEx − ΔNWC`; `evidence_context_builder.py:48`).
  The bridge produces `CAPEX`, `DEPRECIATION_AMORTIZATION`, `CHANGE_IN_NWC`, `OPERATING_INCOME`,
  `INCOME_TAX`; `OPERATING_CASH_FLOW` is not a canonical metric — FCF is bound at the builder to
  the qualified `free_cash_flow` verdict (`evidence_context_builder.py:402/424-447`,
  `EVIDENCE_FCF_RECONCILIATION_MISMATCH`). Period identity/provenance are retained via the
  component observations; no EBITDA/OCF/net-income substitution and no hardcoded CapEx.

## 4. SEC financial Evidence bridge assessment — **SAFE**

`bridge_sec_evidence` is fail-closed: cutoff required (tz-aware), `independent` required, T66
production-provenance capability required (`verify_production_provenance`), material mapping
refusals treated as refusals, incomplete annual evidence refused. `BridgeResult.qualified` is
**always False** (the bridge never mints qualification authority). Currency bound. **No
production caller** exists (grep: `bridge_sec_evidence(` has no caller outside its definition and
tests). It is not production-ready *because it is not called* — not because it is unsafe.

## 5. Qualification dependency assessment

- `build_qualification_context(data, *, ticker, cutoff, qualification_context, qualified_snapshot,
  observations, mappings, target_cik, target_ticker, target_share_basis)`
  (`evidence_context_builder.py:1644`) — deterministic order: explicit context → qualified
  snapshot → explicit M2/M3 observations; no branch invents evidence.
- `qualify_valuation_inputs(context)` (`valuation_qualification.py:523`) → per-input qualification.
- **Production caller** (`telegram_bot/telegram_bot.py:164-168`) calls
  `build_qualification_context(data, ticker=ticker, cutoff=valuation_cutoff)` with **no**
  `observations`/`mappings`/`qualification_context`/`qualified_snapshot`; the comment states "no
  SEC evidence source yet, so the builder returns an explicit unqualified result". → context is
  unqualified → `qualify_valuation_inputs(None)` fails closed.
- Required before a positive result: canonical REVENUE (+ OPERATING_INCOME/D&A/TAX/CAPEX/ΔNWC),
  qualified shares, derived FCF, matching currency, aligned period/basis, PIT availability, and a
  **signed** context (signer key).

## 6. Currency hard gate — **PASS**

`currency_consistency(data, context)` (`evidence_context_builder.py:288`) emits hard
`CURRENCY_MISMATCH:<...>` errors; the bridge independently refuses `CURRENCY_MISMATCH` when the
declared currency ≠ observation unit. `_valuation_currency` binds evidence units to the actual
valuation currency (market → TTM → single statement). No silent conversion path exists.

## 7. PIT policy — unified gate **ABSENT**

- Builder has a per-input `cutoff` gate (`_market_input_issues`, `timestamp > cutoff` issues) and
  requires `context.cutoff == cutoff`.
- There is **no combined max-of-inputs gate** across share (00:00) and financial (04:00)
  availability; the T129/T132 `combined_effective_availability`/`is_combined_available` helpers
  are **standalone** and not integrated. A unified production PIT gate is the exact place a
  future task must add: `effective = max(all required input availabilities)`; refuse if
  `cutoff < effective`; never rewrite a source timestamp.

## 8. Exact missing production callers / interfaces

- **Production signing key** (`UVE_EVIDENCE_SIGNING_KEY`/`UVE_EVIDENCE_SIGNING_MODULUS` +
  `UVE_ATTESTATION_PUBLIC_MODULUS`): currently `UNAVAILABLE_NO_KEY` → no qualified context can be
  minted. *(Ops prerequisite, not code.)*
- **Financial Evidence → Qualification adapter**: the production caller that chains
  `ingest_sec_evidence` → `bridge_sec_evidence` → `build_qualification_context(observations=
  bridge.observations, mappings=bridge.mappings)`; **absent**.
- **Unified PIT gate**: **absent** (per-input checks only).

## 9. Reusable existing modules (do not reinvent)

`analysis/sec_evidence_ingestion.py` (`ingest_sec_evidence`, `MATERIAL_INPUTS`,
`verify_production_provenance`); `analysis/sec_evidence_bridge.py` (`bridge_sec_evidence`,
`BridgeResult.observations/mappings`); `analysis/sec_concept_mapping_composer.py` (M3);
`analysis/metric_reconciliation.py` (`CanonicalMetric`, `ALLOWED_SEC_CONCEPTS`);
`analysis/evidence_context_builder.py` (`build_qualification_context`, `currency_consistency`,
FCF binding); `analysis/valuation_qualification.py` (`qualify_valuation_inputs`);
`analysis/share_mapping_verifier.py` (D4 `combined_effective_availability` — reuse for the
unified PIT gate); `analysis/production_signer.py`.

## 10. Trust gaps that could create false SOLVED (must not be crossed)

- A caller-supplied `client` / caller-created `SecIngestionResult` is not independent; the bridge
  already refuses (T66 capability). Never bypass `verify_production_provenance`.
- A fabricated observation + matching mapping must not become trusted — reuse the D4 pattern
  (derive from authenticated evidence, compare all identity fields).
- Never treat a test signing key as production; never fall back to it.
- Never qualify a cross-currency set as SOLVED; keep the hard `CURRENCY_MISMATCH` gate.
- Never admit an input before the combined max availability; never rewrite a 00:00 share timestamp.

## 11. Recommended dependency-ordered sequence + acceptance criteria

1. **Provision the production signing key + verifier trust anchor** (ops). *Acceptance:* real key
   pair; public half published to the verifier; `production_signer_status() == AVAILABLE`; test
   key never used in production.
2. **Unified PIT gate** (Role A, additive, standalone — no wiring): reuse
   `combined_effective_availability`; compute `effective = max(all required input availabilities)`;
   refuse if `cutoff < effective`; preserve timestamps. *Acceptance:* tests for 00:00+04:00,
   cutoff < / ≥ 04:00, preserved inputs, naive/missing refused; no source changes elsewhere.
3. **Financial Evidence → Qualification adapter** (Role A, **wiring — separate authorization**):
   `ingest_sec_evidence(client=None)` → `bridge_sec_evidence` → `build_qualification_context(
   observations=..., mappings=...)`, fail-closed when the signer is unavailable. *Acceptance:*
   end-to-end on a real filing; refuses when unsigned/independent false; currency + PIT enforced;
   no false SOLVED.
4. **FCF derivation disclosure** (small): document `FCF = OCF − CapEx` and the provenance chain;
   the builder already binds it; add a regression asserting no EBITDA/OCF substitution.
5. **Share Evidence → Qualification (D5/D6) + combined PIT integration** (later, separate auth).

## 12. Statuses

- Genuine Revenue producer: **PARTIAL** (ingest+bridge exist & are authentic; production signer
  `UNAVAILABLE_NO_KEY` blocks a qualified context; qualified path is test-key only).
- Genuine FCF producer: **PARTIAL** (derived `OCF − CapEx` from authenticated components; no
  direct FCF concept; builder binds it; production signing unavailable).
- SEC financial Evidence bridge: **SAFE** (fail-closed, authenticates, never mints qualification).
- Revenue production caller: **ABSENT**.
- FCF production caller: **ABSENT**.
- Qualification complete positive evidence path: **ABSENT**.
- Currency hard gate: **PASS**.
- Unified production PIT gate: **ABSENT**.
- Production SOLVED authorization: **NOT GRANTED**.
- M5: **PROHIBITED**.

## 13. Recommended next smallest Role A implementation task

**Unified PIT gate** (additive, standalone, no wiring, no signer dependency) — it is the missing
PIT piece the financial path needs, can be built and tested without provisioning the signing key
or touching Qualification, and reuses the accepted D4 `combined_effective_availability`. The
Revenue/FCF *qualified* path remains blocked on the ops signing-key provisioning and on separate
wiring authorization; the SEC bridge itself needs no correction.
