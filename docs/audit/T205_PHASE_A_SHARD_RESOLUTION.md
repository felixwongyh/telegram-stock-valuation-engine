# T205 — Eliminate Remaining Order-Dependent SEC Shard Preflight

**Verdict: FIXED — Phase A now resolves each observation's own filing date, independent of mutable loaded records.
Tier-1 only; no production wiring, qualification, signer or trust-boundary change.**

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `69738b315a101b06ac6f69cc839033cf2673fb14` (parent
`74d7a95…`). Hardening of `analysis/submissions_accession_binder.py` only.

---

## Defect repaired
T204's two-phase `bind()` still had, in Phase A:
```python
if any(r.accession == accn for r in self._records):
    continue
```
`self._records` grows as earlier observations load historical shards. So if an observation Y's accession appeared in a
shard S1 loaded for another observation X, Y's **own** filing-date range resolution was skipped. A historical
record-match was wrongly treated as proof that Y's filing-date shard had been checked — an order-dependent bypass.

## Why Phase A is now independent of mutable loaded records
- The original `filings.recent` accession set is captured once at load time (`self._recent_accessions`).
- Phase A decides "needs historical lookup" only by membership in that **immutable** recent set — never by the mutable
  `self._records`.
- For every valid observation absent from recent, its **own** filing date is resolved against the SEC
  `filingFrom`/`filingTo` ranges via a pure resolver `_resolve_shard(filed)` that does not read loaded records.
- Required shard names and range errors are collected across the whole bundle **before** any fetch/Phase B; each
  required shard is then fetched **at most once** by its exact SEC `name` (`_load_shard`, idempotent via
  `_loaded_shards`).
- Any ambiguous/missing range, malformed metadata, or required-shard fetch/parse failure refuses the whole bundle
  (nothing BOUND).
- Phase B then evaluates every observation against recent + all loaded relevant shards (exactly one record per
  accession; >1 → `AMBIGUOUS_ACCESSION`; exact form/filingDate/reportDate).

`_ensure_shards_for` was split into `_resolve_shard` (pure) + `_load_shard` (fetch/parse once).

## X/Y overlapping-range counterexample
Fixture: recent empty; S1 range `2023-01-01..2023-12-31`; S2 range `2022-01-01..2023-06-30`; S1 contains X
(filed 2023-09-15) and Y (filed 2023-05-15); Y's date falls in **both** S1 and S2; Y not in recent.
- X's date → S1 only. Y's date → S1 **and** S2 → `SHARD_RANGE_AMBIGUOUS`.
- `[X, Y]` and `[Y, X]`: **both REFUSED** with `SHARD_RANGE_AMBIGUOUS`; identical overall status and reasons; no BOUND.
- In `[X, Y]`, S1 (which contains Y) **is** fetched for X, yet Y is still refused — proving Y's presence in an
  already-loaded shard does not bypass its own filing-date range validation.

## Own-range-resolution demonstration
X → S1 (loaded); Y also appears in S1 but Y's own date selects S2 → Y is resolved to S2 and loaded → duplicate across
S1+S2 → `AMBIGUOUS_ACCESSION`, Y REFUSED (both orders). Pre-fix this returned BOUND (Y was skipped because it appeared
in S1).

## Shard-resolution and fetch counts (verified)
- recent-only bundle → **0** historical fetches.
- multiple observations selecting the same shard → **1** fetch.
- observations selecting different shards → **1** fetch each.
- required-shard failure / malformed range / overlapping range → whole bundle refused, no BOUND, both orders.
- three-observation permutations (Y ambiguous) → all REFUSED.

## Tests and lint
- New `tests/test_t205_phase_a_shard_resolution.py`: **12 passed** (X/Y both orders, identical status/reasons,
  3-permutation property, own-range resolution, fetch counts, shard-failure/malformed/overlap both orders, generator
  once, duplicate-across-recent-and-shard preserved).
- T202 (18) + T203 (28) + T204 (13): unchanged/pass → 71.
- Focused regressions T183/T185/T188/T191/T193/T195/T196/T197/T47/T59/T64/T169: **251 passed**.
- Full suite: top-level **4165 / 21**, stress **183 / 1**, audit **1673 / 3** → **6021 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## Scope protection
No production ingestion wiring; no qualification/SOLVED, provenance/signer, SEC client trust-boundary, or Tier-2
change; no new QUALIFIED/SOLVED path; no refusal weakened; no every-shard fetch; no silent range selection/dedup.

## Remaining limitations
- Tier 1 only: filing-metadata binding; no filing-document/XBRL verification.
- Uniqueness bounded to `recent` + every relevant shard loaded for the bundle (a recent-only bundle does not fetch
  historical shards).
- Not wired into production ingestion; production signer key still not provisioned; no QUALIFIED/SOLVED path.
