# TASK QUEUE

Statuses: `TODO` / `IN_PROGRESS` / `DONE` / `BLOCKED` / `NOT_TESTED`

| ID | Task | Status | Notes |
| --- | --- | --- | --- |
| BOOT-1 | Startup GitHub/repo verification | DONE | main @ 730702d, clean |
| BOOT-2 | Environment bootstrap (CI pins) | DONE | pytest/numpy/scipy/pandas installed |
| BOOT-3 | Work branch `agent/reverse-dcf-stress-test` | DONE | created off main |
| BOOT-4 | Cache-pollution cleanup | DONE | 9 extras backed up, not deleted |
| BOOT-5 | Recovery system (docs/agent_state + reports tree) | DONE | files being written |
| BOOT-6 | Baseline full-suite run + record | DONE | background log |
| BOOT-7 | Baseline frozen 50-ticker status snapshot | DONE | status tally + false-solved inventory |
| T01 | Mathematical correctness (independent cross-check) | DONE | forward DCF math re-implemented independently |
| T02 | Reverse-valuation correctness (fwd/rev consistency) | DONE | |
| T03 | Financial data quality (missing/degenerate inputs) | DONE | |
| T04 | Cross-industry coverage | DONE | |
| T05 | Market-regime stress | DONE | |
| T06 | Extreme cases (NaN/inf/units) | DONE | |
| T07 | Evidence quality | DONE | |
| T08 | **False-SOLVED adversarial stress (highest priority)** | DONE | False Solved must be 0 |
| T09 | SOLVED-eligibility gate | DONE | 10 clauses, each broken alone must demote. NOTE: originally scoped as 'historical backtest'; no historical price series exists in the frozen snapshot, so the suite gates SOLVED-eligibility instead. A true backtest remains NOT DONE. |
| T10 | Mutation testing of guards | DONE | each guard's removal must fail a test |
| T11 | Regression | DONE | |
| T12 | Data/cache isolation | DONE | |
| RES-01..05 | Resilience (interrupt, wipe, push-fail, context loss, repeat) | DONE | |

## Notes on priority

Per protocol §0 and §12: False-SOLVED prevention (T08) outranks coverage
breadth. Mathematical correctness (T01) must be established independently —
production code may not be its own oracle.
