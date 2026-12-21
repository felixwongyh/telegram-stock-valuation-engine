# T204 Progress — Order-Independent SEC Submissions Bundle Binding

## Status
**FIXED.** Deterministic two-phase binding in `analysis/submissions_accession_binder.py`. No production wiring, no
qualification/signer/trust-boundary change, no Tier-2 authenticity claim.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `74d7a95d297ad3845bb4cce5b508adabe2fb783e` (parent `3f6ec3b…`).

## Reproduced defect
Pre-fix, `bind()` processed observations sequentially and lazily fetched a shard on first miss. `[A, B]` (A in recent,
B's shard reveals a duplicate A) marked A BOUND before the shard loaded → bundle could be BOUND; `[B, A]` marked A
AMBIGUOUS. Order-dependent.

## Fix (two-phase)
- **Phase A:** materialize once; reject empty/None/invalid; `_preflight` (CIK + metadata); for each valid unresolved
  accession fetch the single range-matching shard (exact SEC name, at most once). Any required-shard failure refuses the
  whole bundle (no BOUND).
- **Phase B:** evaluate every observation against recent + all fetched relevant shards; exactly-one-record per
  accession (>1 → `AMBIGUOUS_ACCESSION`); exact form/filingDate/reportDate. BOUND only if all valid.
- `_find()` split into `_preflight()` + fetch-free evaluator.

## Results
- `[A, B]` and `[B, A]`: both REFUSED, `AMBIGUOUS_ACCESSION`, A REFUSED; identical status/reasons.
- 6-permutation property test: all REFUSED, A AMBIGUOUS.
- Fetch counts: recent-only 0; same-shard 1; different shards 1 each.
- Shard failure / malformed / overlapping range → whole bundle refused in both orders; recent-valid obs not BOUND.
- Generator materialized once.

## Bounded uniqueness (explicit)
Uniqueness across `recent` + every relevant shard loaded for the bundle only; a recent-only bundle does not fetch
historical shards (bounded trade-off). Unsafe/unresolvable ranges refuse rather than guess.

## Tests
- New `tests/test_t204_order_independent_binding.py` (13) + T203 (28) + T202 (18) = 59 passed.
- Focused regressions T183/T185/T188/T191/T193/T195/T196/T197/T47/T59/T64/T169 = 251 passed.
- Full suite: 4153/21 + 183/1 + 1673/3 → **6009 passed / 25 skipped, 0 failed**; Ruff clean.

## Remaining limitations
Tier 1 only; bounded historical uniqueness; not wired into production; production signer key not provisioned; no
QUALIFIED/SOLVED path introduced.
