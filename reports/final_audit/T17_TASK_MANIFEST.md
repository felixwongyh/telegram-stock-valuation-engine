# T17 — Fail-Closed Remediation & Independent Re-Audit

## Phase 0 — Safe start (verified)

| Item | Value |
|---|---|
| Branch | `agent/reverse-dcf-stress-test` |
| HEAD (local) | `7c9fe75` |
| HEAD (remote) | `7c9fe75` (identical) |
| `origin/main` | `730702d` (untouched) |
| Unpushed commits | 0 |
| Untracked, preserved | `.agent_tmp/`, `docs/design/` |
| Full suite baseline | 2703 passed, 25 skipped, 10 xfailed |

Nothing cleaned. No `git clean`, no reset. AMD backup located at
`.agent_tmp/cache_backup/AMD_20261123.json` (101,458 bytes, schema v5).

## Defects to remediate

| ID | Sev | Defect | Target phase |
|---|---|---|---|
| T16-01 | HIGH | `_final_status` default-allows SOLVED | 1 |
| T16-03 | HIGH | No currency consistency guard | 2 |
| T16-05 | MED | Eligibility clause 10 accepts non-solving verdicts | 3 |
| T16-04 | MED | No data staleness guard | 4 |
| KI-06 | MED | Runner hardcodes a sibling checkout | 5 |
| KI-05 | MED | AMD absent from frozen snapshot | 6 |
| T16-02/06 | MED | Freeze opt-in; pin-without-freeze allows live fetch | 7 |
| — | — | 10 strict xfails must be individually resolved | 8 |

## Root causes established during Phase 0 (independently, before any change)

1. **T16-01** — `benchmark/report.py::_final_status` ends `return SOLVED`; only two
   verdicts are denied. Confirmed by 5 xfails in the adversarial suite.
2. **T16-02/T16-06 root cause (proven)** — `is_archival_cache()` returns True when
   `UVE_SNAPSHOT_ID` is pinned, but `_cache_frozen()` requires `UVE_FREEZE_CACHE`
   separately. A pinned ID therefore protects a file from TTL deletion while
   still permitting a **live fetch on miss that is written under the pinned ID**.
   This is exactly how `.agent_tmp/cache_backup/AMD_20261123.json` came to hold
   2026-12-06 data under a 20261123 name.
3. **KI-05 provenance (measured)** — the AMD backup's FY2025 revenue
   (34,639,000,000) and period end (2025-12-31) match the committed
   `data/shadow_snapshots/shadow-20261128/AMD/statement.json` exactly, so the data
   is genuine AMD, not fabricated. But `saved_at`/`as_of` are **2026-12-06**,
   later than the frozen 20261123 vintage. Restoring it verbatim would mix
   vintages — a reproducibility defect of its own.
4. **AMD is load-bearing in a committed test** — `tests/test_status_matrix.py`
   asserts AMD is the *only* missing ticker (31 Solved). Restoring AMD must
   deliberately re-earn that expectation (32 Solved), not silently absorb it.

## Binding constraints for this pass

- 宁可少一只 Solved，也不能多一只错误的 Solved.
- No merge to `main`. No PR. No force-push. No deletion of untracked files.
- A passing test is not evidence a defect is fixed; each fix needs a mutation that
  restores the old behaviour and is detected.
- Fail closed on every ambiguous input.
