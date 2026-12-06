# TEST COVERAGE (stress-test protocol view)

Maps protocol suites T01–T12 + RES to status. A suite is `PASS` only after it has
actually run and produced a report under `reports/stress_tests/`.

| Suite | Description | Status | Report |
| --- | --- | --- | --- |
| Baseline | Existing repo suite on clean cache | PASS (2479p/25s/0f) | RECOVERY_LOG |
| T01 | Mathematical correctness (independent) | NOT_TESTED | — |
| T02 | Reverse-valuation correctness | NOT_TESTED | — |
| T03 | Financial data quality | NOT_TESTED | — |
| T04 | Cross-industry | NOT_TESTED | — |
| T05 | Market regimes | NOT_TESTED | — |
| T06 | Extreme cases | NOT_TESTED | — |
| T07 | Evidence quality | NOT_TESTED | — |
| T08 | False-SOLVED adversarial | NOT_TESTED | — |
| T09 | Backtest | NOT_TESTED | — |
| T10 | Mutation | NOT_TESTED | — |
| T11 | Regression | NOT_TESTED | — |
| T12 | Data/cache isolation | NOT_TESTED | — |
| RES-01..05 | Resilience | NOT_TESTED | — |
