# T16 Phase 1 — Frozen Audit Baseline

AUDIT DATE: 2026-12-03
AUDITOR: independent re-verification (no reliance on author's reported results)

## 1. Repository state (recorded before any modification)

| Item | Value |
|---|---|
| Branch | `agent/reverse-dcf-stress-test` |
| Local HEAD | `6fbe82d21143dc23e15f9c3cc1425e18ba6f43da` |
| Remote branch SHA | `6fbe82d21143dc23e15f9c3cc1425e18ba6f43da` |
| `origin/main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` |
| Local vs remote | **identical** |
| Unpushed commits | **0** |

`git fetch origin --prune` completed before recording.

## 2. Working tree cleanliness

```
$ git status --porcelain
?? .agent_tmp/
?? docs/design/
```

**NOT clean.** Two untracked directories:

- `.agent_tmp/` (1012K) — operational scratch: baseline logs, T13 design
  backups, and `cache_backup/` holding 9 yahoo cache files that were removed
  during the original cache-pollution cleanup (KI-01).
- `docs/design/` — 9 T13 design documents, never committed.

Neither is tracked, so the commit history is intact, but the reported claim
"working tree clean" is **false as stated**.

## 3. Suite existence

13 stress suites confirmed present under `tests/stress/`:

test_t01_math_correctness.py, test_t02_reverse_correctness.py,
test_t03_data_integrity.py, test_t04_cross_industry.py, test_t05_market_regime.py,
test_t06_extreme_inputs.py, test_t07_evidence_quality.py, test_t08_false_solved.py,
test_t09_solved_eligibility.py, test_t10_mutation.py, test_t11_regression.py,
test_t12_cache_isolation.py, test_res_resilience.py

13 `*_REPORT.md` / `RES_REPORT.md` present under `reports/stress_tests/`.

## 4. Independent test count (JUnit XML, not the summary line)

```
$ python -m pytest tests -q --junitxml=/tmp/t16_full.xml
2662 passed, 25 skipped, 8984 warnings in 55.65s
```

Recounted from the XML event stream:

| Bucket | Count |
|---|---|
| total testcases | 2687 |
| passed | **2662** |
| skipped | **25** |
| failed / error | **0** |
| stress-suite subset | **182 passed, 0 skipped** |

Reported claims 2662 / 25 / 0 / 182 — **all independently confirmed.**

## 5. Mutation set

17 `Mutation(...)` entries (G1..G17) confirmed by static count.

## 6. Findings raised in Phase 1

### A-01 — MEDIUM — five whole-run tests are permanently skipped

`benchmark/results/raw_facts.json` does not exist in this checkout, so these
skip unconditionally:

| Test | File |
|---|---|
| test_every_registry_ticker_has_facts | tests/test_benchmark_coverage.py |
| test_no_silent_skips_in_captured_facts | tests/test_benchmark_coverage.py |
| test_every_no_solution_names_a_mechanism | tests/test_benchmark_coverage.py |
| test_isolated_ticker_matches_full_run_value | tests/test_determinism_contract.py |
| test_non_bank_snapshot_keeps_ebitda | tests/test_bank_ebitda_suppression.py |

Root cause is KI-06: `run_benchmark.py` writes to a hardcoded stale sibling
checkout, so no facts file is ever produced inside this tree. The skip guard
turns a broken pipeline into a green suite.

### A-02 — MEDIUM — a skipped test would have caught the AMD gap

Running `check_e_coverage` directly over all 50 registry tickers:

```
coverage FAIL count: 1
  FAIL ('AMD', "reverse DCF expected but produced no status (silent skip); expected route='FCF_DCF'")
```

`test_no_silent_skips_in_captured_facts` is exactly the test that fails, and it
is skipped. The AMD gap (KI-05) is therefore invisible to the green suite.

### A-03 — INFORMATIONAL — 18 tests skip on missing lightgbm

Optional ML dependency; documented behaviour, not a defect.

### A-04 — INFORMATIONAL — the 25 skips are not uniform in meaning

18 = optional dependency, 5 = missing artifacts (see A-01), 2 = fixture/criterion
guards in math tests. "25 skipped" should not be read as "25 benign".

## 7. Verdict for Phase 1

Baseline established. The headline numbers (2662/25/0, 182 stress, 17 mutants,
0 unpushed) are **accurate**. Two material gaps found: the tree is not clean, and
five whole-run tests are silently inactive — one of which would fail on AMD.
