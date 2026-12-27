# T207 Progress — Fail-Closed Missing Recent + T206 Test Amendments

## Status
**FIXED.** `filings.recent` is mandatory and structurally validated; missing/malformed recent refuses the whole bundle
(no BOUND). Four T206 test amendments implemented. Tier-1 only; no production wiring, no qualification/signer change.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `3942cb2b78b2a2398edf4da5f26047520881dbe0` (parent `69738b3…`).

## Source change (`analysis/submissions_accession_binder.py`)
- `_parallel_records(..., require_keys=False)` — new strict mode for the recent block (all five array keys present + lists).
- `_load`: `filings.recent` mandatory — missing key → `SUBMISSIONS_RECENT_MISSING`; present but not a dict / missing
  arrays / bad arrays / length mismatch → `SUBMISSIONS_RECENT_MALFORMED`; valid explicitly-empty recent accepted.
- Shard parsing unchanged (lenient), preserving T202 empty-shard contract. No broadened fetching; exact CIK/accession/
  form/date and whole-bundle refusal unchanged; T205 order independence + fetch-once preserved.

## T206 amendments (tests)
- A (T204): full `{accession: status}` map identical across all 6 permutations of a mixed bundle.
- B (T203): refused bindings carry no `submissions_source_id`/`submissions_sha256` (CIK/form/whole-bundle shard failure).
- C (T203): unparseable shard JSON → `SUBMISSIONS_SHARD_UNPARSABLE`, whole bundle refused (both orders), no BOUND.
- D (T203): missing recent refused (no BOUND, shard not fetched); malformed recent refused; empty-but-valid recent accepted.

## Results
- T202 (18) + T203 (36) + T204 (14) + T205 (12) = 80 passed.
- Focused T183/T185/T188/T191/T193/T195/T196/T197/T47/T59/T64/T169 = 251 passed.
- Full suite: 4174/21 + 183/1 + 1673/3 → **6030 passed / 25 skipped, 0 failed**; Ruff clean.

## Remaining limitations
Tier 1 only; bounded historical uniqueness (recent + relevant loaded shards); range metadata trusted; not wired into
production; no production signer / QUALIFIED / SOLVED path.
