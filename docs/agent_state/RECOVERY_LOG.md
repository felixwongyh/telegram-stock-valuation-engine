# RECOVERY LOG

Chronological record of environment state, interruptions, and recoveries.

## 2026-12-03 — Session 1 bootstrap

**State found at start**

- Branch `main`, HEAD `730702d` (merge PR #5, t12-final-durable-reconstruction).
- Working tree: clean except untracked `.agent_tmp/` and `docs/design/`
  (the latter holds the 9 T13 design docs from a prior read-only session).
- No divergence with `origin/main` (0/0).
- Remotes reachable.
- **No** `docs/agent_state/` and **no** `reports/stress_tests/` — recovery system
  did not exist.

**Environment**

- Python 3.13.15.
- No `pytest`, `numpy`, `scipy`, `pandas` initially → nothing could be verified.
- Installed `requirements-ci.txt` pins. Versions:
  pytest 9.2.0 · numpy 2.5.5 · scipy 1.18.1 · pandas 3.1.1.

**Cache pollution found**

`.cache/yahoo_finance/` contained **59** files. The frozen manifest
(`tests/fixtures/frozen_20261123/MANIFEST.json`) lists **50** yahoo files +
1 treasury file. The 9 extras were live-fetched by an earlier session and
included `AMD_20261123.json`, which made
`tests/test_provenance_four_tickers.py::test_amd_snapshot_is_absent_and_that_is_the_expected_state`
fail — a *test-infrastructure* failure, not a product defect.

Resolution: extras **moved** (not deleted) to `.agent_tmp/cache_backup/`.
`.cache/` is gitignored, so this changes no tracked file.

**Baseline after cleanup**

```
2479 passed, 25 skipped, 0 failed in 17.48s
```

Skip reasons (all legitimate):

| Count | Reason |
| --- | --- |
| 14 | optional `lightgbm` not installed (`requirements-ml.txt`) |
| 2 | no captured facts |
| 1 | no recorded full-run facts to compare against |
| 1 | no frozen AMD snapshot (correct: AMD fixture is absent by design) |
| 1 | no captured facts; run `benchmark/run_benchmark.py` first |
| 1 | fixture does not bracket a root in both bands |
| 1 | criterion declined this point |

**Lesson**

A green suite is only meaningful on a clean `.cache/`. Any prior session that
fetched live data leaves snapshots that change provenance/freeze tests. Always
verify `.cache/yahoo_finance/` count against the manifest before trusting a run.

---

## 2026-12-06 — Sessions 2–3: T16 audit + T17 remediation

**Scope.** Independent audit of the SOLVED gate (T16), then fail-closed
remediation and a second independent re-audit (T17).

**T16 verdict.** PARTIALLY VERIFIED — DO NOT MERGE. Found the report's
`_final_status` default-allowing SOLVED (T16-01), currency mismatch checked on
the income statement only (T16-03), and eligibility clause 10 accepting any
non-None verdict (T16-05).

**T17 re-audit found four more fail-open paths to SOLVED:**

1. Eligibility clause 4 (`model_applicable`) was a hardcoded `True` at the only
   production call site. A REIT or insurer reaching `calculate()` by any route
   other than the router reported SOLVED. Clause 4 now calls
   `applicability_check()`; a failure returns `MODEL_INELIGIBLE`.
2. Convergence was tested `is not False`, so `0` and the string `"false"`
   passed. Report and eligibility clause 6 now require a recorded `True`.
3. An unrecorded residual skipped the finiteness test and reported SOLVED. A
   missing/`None`/string residual now fails closed.
4. A record both routed out and carrying a solver status reported the solve.
   Routing now wins.

**Golden correction.** Six registry-forbidden names (AMT, CB, PLD, BRK-B, O,
VICI) were enshrined as solved in `tests/stress/t03_status_golden.json`; they
are now `MODEL_NOT_APPLICABLE` with per-entry justification. The t05 WACC-clamp
test moved from O (a REIT) to DUK (an applicable utility that really clamps).

**Mutation coverage.** The A5-routing-bypass mutant survived after the clause-4
fix because clause 4 masked it. A routing-level invariant in
`tests/audit/test_t16_adversarial_solved.py` now catches the bypass by
mechanism, not symptom. Mutation audit: 157 passed, all mutants killed.

**Verification at the pushed tip.**

```
2810 passed, 25 skipped, 0 failed in 87.30s
```

**Pushed tip (remote verified by `git ls-remote`).**

```
branch : agent/reverse-dcf-stress-test
local  : 316006eb3d911d7b6169d6173b44efd3d6391423
remote : 316006eb3d911d7b6169d6173b44efd3d6391423
main   : 730702d772c56c3ec1150dce4a79f58e9afcb76d (untouched)
```

Push was a fast-forward (`a84a9ea..316006e`). No force, no reset, no PR.

---

## 2026-12-06 — Session 4: T18-A01 historical data feasibility audit

Read-only. No production code changed; `.cache/` unchanged (no snapshot written).

**Why.** T18 asks whether the Reverse DCF can be evaluated on genuinely
point-in-time history. Phase A must establish data feasibility before any
implementation.

**What the probes showed.**

- The production path is **not** PIT: Yahoo fundamentals timeseries returns
  `asOfDate` (period end) + `reportedValue` (latest revision) with no `filed`
  field. `FinancialStatement` carries `period_end` and a retrieval clock only.
- A genuine PIT channel **already exists**: SEC EDGAR `companyconcept` carries
  `filed`, `accn`, `form`, `end`; `data/share_count_engine.py` already consumes
  them. Revenue/operating-income/OCF/capex all resolve with filing dates.
- Filing lag versus period end: MSFT 29d, NVDA 25d, KO 51d, JNJ 42d, WMT 41d —
  the window in which the data did not yet exist.
- Delisted XBRL-era statements exist (Twitter, filed 2022-02-16); pre-XBRL do
  not (Lehman CIK 0000806856 → HTTP 404). XBRL era starts ~2009.
- Tag continuity is not guaranteed (Twitter `Revenues` present,
  `RevenueFromContractWithCustomerExcludingAssessedTax` absent).
- No FX conversion, no index-membership history, no delisted-price handling;
  beta is a single Damodaran 2026-01 snapshot; ERP/RF/TG are hardcoded defaults.

**Verdict: PARTIALLY_VERIFIED — PROCEED, NARROWED** to US SEC XBRL-era filers.
Report: `docs/audit/T18_A01_DATA_FEASIBILITY_AUDIT.md`.

**Highest-risk unresolved:** price basis (raw vs split/dividend-adjusted) — an
adjusted close encodes future corporate actions. This must be resolved (A05)
before any historical SOLVED claim.
