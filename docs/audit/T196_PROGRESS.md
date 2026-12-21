# T196 Progress — Balance-Sheet Producer Key Collision (Fail Closed)

## Status
**COMPLETE — FIXED — BALANCE-SHEET KEY COLLISIONS FAIL CLOSED.** Committed to `agent/t18-a03-m5-phase1a-fix2`.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `05832bac8dc9975f470c9468d399582a7c571870` (parent `aa7654b…`);
protected hashes unchanged.

## Defect
`_balance_sheet_context_facts` keyed `balance_sheet:<metric>:<period>` (no accession) and did
`facts[key] = fact` (last-wins). Two accepted observations with the same metric+period silently overwrote each other
before the T183 single-accession selector saw them (probe: composer accepted both cash facts; only one key survived).

## Fix
- `_balance_sheet_context_facts(composition)` → `(facts, collision)`; `_fact_identity(prov, fact)` distinguishes a
  duplicate from a collision.
- Identical identity → dedupe; distinct identity on the same key → `({}, True)` (emit no balance-sheet facts).
- Three call sites in `ingest_sec_evidence` propagate `BALANCE_SHEET_FACT_KEY_COLLISION`; on the `EVIDENCE_READY` path
  it appends to `refusal_reasons` → `RECONCILIATION_REFUSED`. Annual observations remain.

## Refusal propagation
`BALANCE_SHEET_FACT_KEY_COLLISION` in `reasons`; no balance-sheet facts emitted; annual preserved in
`observations`/`annual_observations`; conflicting observations remain in `composition` (not silently discarded).

## Tests
- New `tests/test_t196_balance_sheet_key_collision.py`: 11 passed.
- T195 weak assertion strengthened (scope expansion, required) + tuple-return adaptation.
- T196 + T195 + T193 + T191 + T188 + T185 + T183: 129 passed.
- Focused ingestion/qualification regression: 382 passed.
- Full suite: top-level 4073/21, stress 183/1, audit 1673/3 → **5929 passed / 25 skipped**.
- Ruff E4,E7,E9,F on changed files: All checks passed.

## Qualification safety
No new `balance_sheet:` producer beyond the collision correction; no synthetic production evidence; no attestation
change; no new SOLVED/QUALIFIED path. Caller-injected ingestion remains `independent=False`; `qualified` is always False.

## Repo
Only authorized T196 files staged (plus the required T195 test strengthening); pre-existing untracked T161–T195 docs
preserved. No merge/PR/deploy/signing.
