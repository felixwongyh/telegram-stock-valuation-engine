# TASK QUEUE

Statuses: `TODO` / `IN_PROGRESS` / `DONE` / `BLOCKED` / `NOT_TESTED`

| ID | Task | Status | Notes |
| --- | --- | --- | --- |
| BOOT-1 | Startup GitHub/repo verification | DONE | main @ 730702d, clean |
| BOOT-2 | Environment bootstrap (CI pins) | DONE | pytest/numpy/scipy/pandas installed |
| BOOT-3 | Work branch `agent/reverse-dcf-stress-test` | DONE | created off main |
| BOOT-4 | Cache-pollution cleanup | DONE | 9 extras backed up, not deleted |
| BOOT-5 | Recovery system (docs/agent_state + reports tree) | IN_PROGRESS | files being written |
| BOOT-6 | Baseline full-suite run + record | IN_PROGRESS | background log |
| BOOT-7 | Baseline frozen 50-ticker status snapshot | TODO | status tally + false-solved inventory |
| T01 | Mathematical correctness (independent cross-check) | TODO | forward DCF math re-implemented independently |
| T02 | Reverse-valuation correctness (fwd/rev consistency) | TODO | |
| T03 | Financial data quality (missing/degenerate inputs) | TODO | |
| T04 | Cross-industry coverage | TODO | |
| T05 | Market-regime stress | TODO | |
| T06 | Extreme cases (NaN/inf/units) | TODO | |
| T07 | Evidence quality | TODO | |
| T08 | **False-SOLVED adversarial stress (highest priority)** | TODO | False Solved must be 0 |
| T09 | Historical backtest | TODO | no look-ahead / survivorship |
| T10 | Mutation testing of guards | TODO | each guard's removal must fail a test |
| T11 | Regression | TODO | |
| T12 | Data/cache isolation | TODO | |
| RES-01..05 | Resilience (interrupt, wipe, push-fail, context loss, repeat) | TODO | |

## Notes on priority

Per protocol §0 and §12: False-SOLVED prevention (T08) outranks coverage
breadth. Mathematical correctness (T01) must be established independently —
production code may not be its own oracle.
