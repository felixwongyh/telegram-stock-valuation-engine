# T157 — Exact 371-Day Fiscal-Year Qualification Positive Control

Role A. Test-only, narrowly scoped coverage amendment. **Not production integration. Not self-approved**
(requires independent Role B review).

## Repository state
- Branch: `agent/t18-a03-m5-phase1a-fix2`.
- HEAD: `fd99f4f` (unchanged before/after).
- Initial worktree: `analysis/valuation_qualification.py` (M, from T153/T155), `tests/test_valuation_qualification.py`
  (new, T151/T153/T155), T156 audit docs untracked. No unrelated user changes.
- Final worktree: same, plus the T157 edit to `tests/test_valuation_qualification.py` only.

## Protected hashes (before == after)
| File | SHA-256 prefix |
|---|---|
| `analysis/valuation_qualification.py` | `c3ed1aa0` (unchanged) |
| `analysis/fcf_evidence_bundle.py` | `cf50fa75` (unchanged) |
| `analysis/nwc_derivation.py` | `2a36c253` (unchanged) |
| `analysis/quarterly_fact_normalizer.py` | `375cf515` (unchanged) |
| `analysis/ttm_composer.py` | `70865b50` (unchanged) |

## File changed
- `tests/test_valuation_qualification.py`: before `0ac1aadb`, after `1adc6f94`.
- No production source modified.

## Exact 371-day dates and duration
- FY start `2023-01-01`, FY end `2024-01-07`.
- `(2024-01-07 − 2023-01-01).days == 371` (asserted in the test).
- Constituent quarters (consecutive, exact prior boundaries):
  - Q1 `2023-01-01 → 2023-04-09` (98 d, `reported_standalone`)
  - Q2 `2023-04-10 → 2023-07-16` (97 d, `ytd_difference`; prior = 2023-04-09)
  - Q3 `2023-07-17 → 2023-10-22` (97 d, `ytd_difference`; prior = 2023-07-16)
  - Q4 `2023-10-23 → 2024-01-07` (76 d, `annual_minus_ytd`; prior = 2023-10-22; annual raw
    `2023-01-01 → 2024-01-07` = 371 d ≥ 350-day rule).
- Raw period-end set = the four quarter ends (no unrelated sources); FY-start consistency holds (all YTD
  raws share `period_start = 2023-01-01`); q.value = per-quarter recomputation; NWC aligned
  (`current_end = 2024-01-07`, `previous_end = 2022-12-31 = fcf.period_start − 1`).

## Real builder + public API exercised
The test calls `_qualify_calendar(q_specs, {2023: fy_start})`, which:
1. builds five components via `_mk_component` (genuine `FilingFactObservation`/`NormalizedQuarter`/`TTMAggregate`),
2. calls the real `build_fcf_evidence_bundle(...)` (asserts `r.ok is True`),
3. calls the actual public `qualify_ttm_fcf_evidence(...)`,
4. asserts `QualificationStatus.QUALIFIED`.

No builder bypass, no mock, no validation weakened.

## Test commands and results
- `pytest tests/test_valuation_qualification.py -k 371` → **1 passed**.
- `pytest tests/test_valuation_qualification.py` → **36 passed** (35 prior + 1).
- Focused regression (`test_valuation_qualification.py` + t18_a04 + t25 + t23 + t33 + T149) → **200 passed**.
- Full suite (partitioned): top-level **3816 / 21**, stress **183 / 1**, audit **1673 / 3** →
  **5672 passed / 25 skipped**.
- Ruff `E4,E7,E9,F` on the test file → **All checks passed**.

## T153/T155 protections intact
T153 NWC role-substitution/omission/unsupported/duplicate/overlap and lineage-bypass tests, and T155
cross-FY / non-calendar / 52-week / 53-week positive controls, all remain and pass (36 tests in the file;
200 in the focused suite). No security assertion was modified or weakened.

## Limitations / unexpected behavior
- The **first** partitioned audit run reported `1 failed, 1672 passed`; two subsequent full audit runs
  reported `1673 passed / 3 skipped` (green). The failure was **transient/flaky** and not reproducible; it
  is not attributable to this change (the edit is additive to a top-level test file that `tests/audit/`
  does not collect and that uses only in-memory fixtures). Reported honestly for the reviewer.
- Exact 371-day is exercised with a 371-day annual period; the 350-day rule is unchanged.

## Boundary statement
No production integration, no SEC-authenticity/signing/SOLVED claim, no Telegram/dashboard wiring.
No commit, push, merge, PR, deploy, or branch change. `MappingDecision` provenance remains an upstream
trust assumption. This change is test-only and awaits independent Role B review.
