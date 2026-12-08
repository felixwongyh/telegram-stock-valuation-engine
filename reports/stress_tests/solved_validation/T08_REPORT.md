# T08 — False-SOLVED Adversarial Stress

TEST ID: T08 (highest priority)
TEST NAME: Report-status false-SOLVED hunt
TEST DATE: 2026-12-03
GIT COMMIT: 5da0dba (pre-fix) → fix in this commit
ENVIRONMENT: Python 3.13.15; pytest 9.2.0
FILE: `reports/stress_tests/solved_validation/test_t08_false_solved.py`

TEST OBJECTIVE:
Attack `benchmark/report._final_status` with the values the solver *actually*
stores and confirm no "solved-but-unbelievable" or "solved-but-unsound" state is
reported as plain `SOLVED`.

TEST DATA: Real enum values from `config.GrowthBandVerdict`, plus the real MSFT
result under the frozen 20261123 snapshot.

## BUG FOUND — KI-02 (HIGH, false SOLVED)

BEFORE the fix, 3 of 10 tests failed:

```
FAILED test_real_outside_band_value_is_not_solved
FAILED test_real_extreme_growth_value_is_not_solved
FAILED test_data_quality_warning_is_not_plain_solved
```

Real-ticker proof (MSFT):
- `growth_band_verdict = SOLVED_OUTSIDE_BASE_BAND`
- `implied_revenue_cagr = 0.3772` vs band `[-0.08, 0.35]`
- `_final_status -> SOLVED / "unique root inside the price residual bar"`  ← WRONG

ROOT CAUSE: `benchmark/report.py` compared `rd_growth_band_verdict` against the
short strings `"OUTSIDE_BASE_BAND"` / `"WITHIN_BASE_BAND"`; the enum stores
`"SOLVED_OUTSIDE_BASE_BAND"` / `"SOLVED_WITHIN_BASE_BAND"`. Dead comparison.
`tests/test_report_status.py` fed the short string, so it passed while real runs
leaked.

FIX IMPLEMENTED (`benchmark/report.py`):
- Import `GrowthBandVerdict`; compare against `.value`.
- `SOLVED_OUTSIDE_BASE_BAND` and `SOLVED_EXTREME_GROWTH` → `OUT_OF_BAND`.
- `DATA_QUALITY_WARNING` → new `DATA_QUALITY_WARNING` status (not SOLVED).
- Corrected `tests/test_report_status.py` to use real enum values and added a
  `SOLVED_EXTREME_GROWTH` regression test.

AFTER: `10 passed`. MSFT now reports `SOLVED_OUTSIDE_ECONOMIC_BAND`.

FALSE SOLVED COUNT: 3 classes (outside-band, extreme-growth, data-quality-warning)
were falsely SOLVED before; 0 after.

REGRESSION: full suite `2480 passed, 25 skipped, 0 failed` (was 2479 before; +1
new test, 0 broken).

REMAINING RISKS:
- `build_report` is exercised here; the live Telegram `ValuationReportBuilder`
  path (`reporting/dashboard.py`) labels verdicts correctly and was not changed.
- The `no_root_kind` taxonomy (from T13 review) is still not surfaced in
  `report.py`; a no-solution ticker reports `NO_SOLUTION_MATHEMATICAL` without
  the sub-cause. Tracked separately, not a false-SOLVED.

NEXT ACTION: T10 mutation testing — prove the guards just fixed are actually
load-bearing.
