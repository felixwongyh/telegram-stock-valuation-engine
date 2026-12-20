# T86 Progress — Exact ShareFact Provenance Binding

## Completed
- Inspected the real T66 boundary: `_EvidenceProvenance` minted only in
  `ingest_sec_evidence`; authenticates the **M3 composition**, not a `ShareFact`.
  No `ShareFact` producer is wired to T66; the composition has no share-count
  observation → fail closed.
- **Implemented fact-level binding** in `analysis/share_count_evidence.py`:
  - canonical payload (`_fact_binding_payload`) over value/unit/basis/scope/concept/
    cik/accession/period_end/period_start/availability/target_ticker/target_share_class/
    composition_digest; deterministic `_fact_digest` (sha256, sorted JSON; non-finite
    → None).
  - `ShareFactProvenance` (frozen, opaque, non-serialisable): `verify` checks marker →
    T66 upstream (`verify_production_provenance`) → composition digest → matching
    accepted observation → recomputed fact digest.
  - private `_mint_share_fact_provenance` refuses without a genuine upstream.
  - `_trusted_provenance` requires a genuine, correctly bound `ShareFactProvenance`.
- Builder gains optional `target_ticker`/`target_share_class`; still refuses every
  caller-supplied fact with `UNTRUSTED_PROVENANCE`.
- Tests `tests/test_t86_sharefact_binding.py` (34): caller/fixture/mock rejection;
  exact-content digest determinism + field sensitivity; creation/replacement/
  serialization; semantics separate from provenance.
- Mutation **4/4 caught** (drop value / ticker / composition_digest; always-trust
  gate); restored, hash verified.

## Regression (vs T84 5078)
- Top-level **3256 / 21** (+34); stress **165/1 + 18**; audit **1673/3**.
- **Total 5112 passed / 25 skipped / 0 failed.**
- Ruff on touched files: **All checks passed.**

## Integrity
- HEAD `fd99f4f`; only `analysis/share_count_evidence.py` changed (necessary
  amendment) + new test file; all other T82/T84 files unchanged; T76/T78/T80 hashes
  **OK**; no cache tracked; no production wiring/signer/M5.

## Final status
- Exact ShareFact content binding: **PASS** · T66 verification preserved: **PASS** ·
  Capability transplantation resistance: **NOT TESTABLE** (no genuine positive path) ·
  Caller/fixture/mock fail-closed: **PASS** · Genuine SEC ShareFact creation path:
  **NOT AVAILABLE** · Production SEC integration: **NOT AUTHORIZED** · Live
  qualification wiring: **NOT AUTHORIZED** · Production readiness: **BLOCKED** · M5:
  **PROHIBITED**.

## Remaining limitation
No production SEC share-count ingestion produces a trusted `ShareFact`, and the M3
composition has no share-count observation. The binding contract is implemented and
verified; the genuine creation path is NOT AVAILABLE. The system stays fail-closed
until an independently validated producer exists.
