# T205 Progress — Eliminate Remaining Order-Dependent SEC Shard Preflight

## Status
**FIXED.** Phase A resolves each observation's own filing date, independent of mutable loaded records. Tier-1 only;
no production wiring, no qualification/signer change.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `69738b315a101b06ac6f69cc839033cf2673fb14` (parent `74d7a95…`).

## Defect
T204 Phase A used `if any(r.accession == accn for r in self._records): continue`. `self._records` grows as shards load
for earlier observations, so an accession found in an already-loaded historical shard skipped its own filing-date
range resolution — an order-dependent bypass (could yield a false BOUND).

## Fix
- Capture the original `filings.recent` accession set (`_recent_accessions`) once at load.
- Phase A decides "needs historical lookup" only by membership in the immutable recent set.
- Resolve each non-recent observation's own `filed` date via a pure `_resolve_shard(filed)` (reads only SEC
  `filingFrom`/`filingTo`), collecting required shard names + range errors across the bundle before any fetch.
- Fetch each required shard at most once by exact SEC name (`_load_shard`, idempotent via `_loaded_shards`).
- Any ambiguous/missing range, malformed metadata, or fetch/parse failure → refuse whole bundle (no BOUND).
- `_ensure_shards_for` split into `_resolve_shard` + `_load_shard`.

## Results
- X/Y overlap: `[X, Y]` and `[Y, X]` both REFUSED `SHARD_RANGE_AMBIGUOUS`, identical status/reasons, no BOUND; S1
  fetched for X yet Y still refused (own-range resolution not bypassed).
- Own-range: Y in S1 but date→S2 → duplicate S1+S2 → `AMBIGUOUS_ACCESSION` (both orders).
- Fetch counts: recent-only 0; same-shard 1; different shards 1 each; 3-permutation all REFUSED.
- Generator consumed once; duplicate-across-recent-and-shard preserved.

## Tests
- New `tests/test_t205_phase_a_shard_resolution.py` (12) + T204 (13) + T203 (28) + T202 (18) = 71 passed.
- Focused regressions T183/T185/T188/T191/T193/T195/T196/T197/T47/T59/T64/T169 = 251 passed.
- Full suite: 4165/21 + 183/1 + 1673/3 → **6021 passed / 25 skipped, 0 failed**; Ruff clean.

## Remaining limitations
Tier 1 only; bounded historical uniqueness (recent + relevant loaded shards only); not wired into production;
production signer key not provisioned; no QUALIFIED/SOLVED path.
