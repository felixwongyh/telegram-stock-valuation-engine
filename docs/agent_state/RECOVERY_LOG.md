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

---

## 2026-12-06 — Session 5: T18-A02 point-in-time contracts

Contract layer only. No fetcher, no reconstruction, no backtest, no change to
any production SOLVED decision.

**Added** `data/pit_contracts.py` (imported by no production module):
- `PitObservation`, `PitValuationSnapshot` (immutable, timezone-aware).
- 16 stable reason codes (`PitReasonCode`) incl. the 15 from the brief plus
  `METRIC_MISSING` / `VALUE_MISSING` structural extensions.
- `IdentityBinding` + `check_identity_binding` for ticker reuse.
- `resolve_observations` (deterministic, conflict-dropping) and `canonical_hash`.

**Invariant.** `public_availability_timestamp <= information_cutoff_timestamp`.
`retrieved_at` is NOT compared to the cutoff (retrieval is always "today"); an
inverse mutation test guards against ever adding that over-strict rule.

**Separation (brief §6).** structure / provenance / temporal / eligibility are
distinct. `validate()` answers structure+temporal only; provenance is presence
-checked; eligibility is out of scope. `data_quality_status` is never promoted.

**Tests.** 42 adversarial (each asserts a specific reason code) + 8 mutation
(8/8 killed). `tests/audit/` 196 passed. Full suite 2862 passed, 25 skipped.

**Pre-existing, unrelated.** `scripts/test_phase1_refactoring.py::test_share_count`
errors at collection because it is a script function with a `ticker` argument,
not a pytest test. Present at commit `5ff419a`; the suite shows the identical
error with this task's new files removed. Not touched.

**Not done (later tasks):** price basis proof (A05), concept/tag continuity
(A03), WACC/FX vintages, survivorship (A07).

---

## 2026-12-06 — Session 6: T18-A02-R1 review remediation

Contract layer only. No fetcher, no reconstruction, no SOLVED change; module
still imported by no production code. Fixed the three independent-review issues.

**R1 — restatement fails closed.** `RestatementStatus.UNKNOWN` was silently
treated as ORIGINAL because the timestamp checks only ran for AMENDED. Now
UNKNOWN is refused with `RESTATEMENT_NOT_AVAILABLE` (cannot rule out a later
revision). ORIGINAL passes under normal rules; AMENDED needs a tz-aware
`restatement_timestamp` <= cutoff. Mutation 9 proves the branch is load-bearing.

**R2 — WACC/FX temporal eligibility.** A version string proves nothing about
availability. Replaced `wacc_assumption_version: str` / `fx_data_version_ids:
tuple[str]` with `PitVintageRef` objects (version_id + public_availability +
source), validated against the cutoff. Missing/naive/future/no-provenance all
fail closed. Approach A from the brief; no fetching; nothing marked VERIFIED.
Mutations 10–11 prove the availability guards are load-bearing.

**R3 — identity binding malformed input.** `check_identity_binding` now validates
every binding before use; malformed input yields a clean refusal and never leaks
TypeError from the naive-vs-aware `covers()` comparison; malformed bindings are
not silently discarded. Mutation 12 proves the pre-validation loop is
load-bearing (bypassing it makes `covers()` raise).

**Docs.** Reconciled the count (enum has 18, doc had said 16) and enriched the
per-code meanings; added a coverage-guard test that pins the documented count to
the enum and requires every code to be documented and test-referenced.

**Tests.** 43 base + 12 mutation (12/12 killed) + 29 remediation + 4 coverage =
88. `tests/audit/` 234 passed. Full suite 2900 passed, 25 skipped.

**Pre-existing, unrelated.** `scripts/test_phase1_refactoring.py::test_share_count`
still errors at collection (script function with a `ticker` arg). Present at
`5ff419a`; identical with this task's files removed. Not touched. The full suite
is therefore NOT completely clean — this is the only error.

---

## 2026-12-06 — Session 7: T18-A02-R1-FIX1 runtime-type fail-closed

Contract layer only. No fetcher, no reconstruction, no SOLVED change; module
still imported by no production code.

**Defect.** `PitObservation.check_temporal` tested `restatement_status` with
identity (`is UNKNOWN` / `is AMENDED`). Dataclass annotations do not enforce
runtime types, so `None`, `"unknown"`, `"original"`, ints, or arbitrary objects
skipped both branches and were admitted as if ORIGINAL — a fail-open bug
confirmed by reproduction (all five malformed values passed `validate()`).

**Fix.** Added `RESTATEMENT_STATUS_INVALID` (19th reason code). `check_structure`
now refuses any value that is not a genuine `RestatementStatus` member, so the
refusal flows through the real `validate()` path and therefore blocks
`resolve_observations()` (which drops observations failing `validate`).
`check_temporal` also guards its identity comparisons with the same type check so
a malformed value is never compared. No string coercion; no defaulting to
ORIGINAL.

**Valid behaviour preserved.** ORIGINAL admissible under normal rules; AMENDED
admissible only with a tz-aware `restatement_timestamp` <= cutoff; UNKNOWN still
refused with `RESTATEMENT_NOT_AVAILABLE`.

**Tests.** Added positive (ORIGINAL, AMENDED-before-cutoff) and negative (UNKNOWN,
None, "unknown", "original", arbitrary object, int, list) cases asserting
`validate()` refuses, the specific code is present, and `resolve_observations()`
admits nothing. Mutation 13 is load-bearing: with the guard disabled, `"original"`
passes every remaining check and is admitted by `resolve_observations`; the test
fails if the guard is removed from the production path (verified by temporarily
deleting the guard and observing the failure, then restoring).

Totals: 43 base + 13 mutation (13/13 killed) + 40 remediation + 4 coverage = 100;
`tests/audit/` 246 passed; full suite 2912 passed, 25 skipped.

**Pre-existing, unrelated.** `scripts/test_phase1_refactoring.py::test_share_count`
still errors at collection (a script function using `return` instead of `assert`).
Present at `5ff419a`; reproduces with this task's files removed. Not touched. The
full suite is therefore NOT completely clean — this is the only error.

---

## 2026-12-06 — Session 8: T18-A03-M1 SEC raw evidence fetcher

Micro-task 1 of 5 for T18-A03. No extraction, no concept resolution, no PIT
construction, no SOLVED/valuation change; module imported by no production code.

**New module `data/sec_edgar_client.py`.**
- Read-only EDGAR acquisition for `companyfacts`, `companyconcept`, `submissions`.
- Every acquisition returns `SecOutcome`; only `SecFetchStatus.OK` is success.
  A 200 with an empty body -> `EMPTY_BODY`; non-JSON -> `MALFORMED_JSON`; 403 ->
  `FORBIDDEN`; 404 -> `NOT_FOUND`; 429 -> `RATE_LIMITED`; 5xx -> `SERVER_ERROR`;
  other non-200 -> `HTTP_ERROR`; timeouts/network -> `TIMEOUT`/`NETWORK_ERROR`.
  No path turns an error into an empty successful dataset.
- `NOT_FOUND` (missing) is separated from acquisition failure (`is_missing` vs
  `is_acquisition_failure`).
- Configurable UA (blank rejected), 0.11 s min interval, retry+backoff on
  429/5xx, terminal 403/404. Invalid CIK/taxonomy/tag -> `INVALID_REQUEST`
  without any network call.
- `SecRawEvidenceStore`: content-addressed write-once bytes (`raw/<sha256>.bin`),
  append-only `manifest.jsonl`, digest verification on read, and `divergences()`
  as the reproducibility gate (same URL, different successful payload -> gate
  failure, never a silent substitution).

**Tests.** 44 unit tests (all failure modes, retries, input validation, storage,
determinism) + 6 mutation tests. Each mutation was verified load-bearing by
temporarily deleting the production guard and observing the test fail, then
restoring. Offline only: fake HTTP client injected, clock/sleep stubbed.

Totals: M1 50 passed; `tests/audit/` 296 passed; full suite 2962 passed, 25
skipped, plus the pre-existing unrelated `scripts/test_phase1_refactoring.py`
collection error (present at `5ff419a`; not caused by this work).

**Stop condition.** Per authorization, M2–M5 are NOT started in this batch. Await
independent review of M1.

---

## 2026-12-06 — Session 9: T18-A03-M1-FIX1 evidence-integrity remediation

Independent-review findings on M1, all fixed without touching M2+:

- **R5 (HIGH)** — `put()` now recomputes SHA-256 from `outcome.body` and rejects
  a missing or mismatched digest with `EvidenceIntegrityError` *before* any raw
  file is created or manifest entry appended. Write-once preserved for valid input.
- **R6 (HIGH)** — removed placeholder `contact@example.com`. A real contact is
  required (`user_agent`/`contact_email`/`SEC_CONTACT_EMAIL`); missing, no-email,
  or placeholder-domain UA fails closed at construction. Offline tests use the
  marked `TEST_USER_AGENT` with `allow_test_user_agent=True`.
- **R7 (MEDIUM)** — HTTP client construction moved inside the protected boundary;
  failure returns `CLIENT_INIT_ERROR` (non-OK), never raises. TIMEOUT/NETWORK_ERROR
  distinctions preserved.
- **R8 (MEDIUM)** — all 500–599 classify `SERVER_ERROR`; explicit
  `RETRYABLE_STATUSES={429,500,502,503,504}`; 501/505 terminal; final body kept.
- **R9 (MEDIUM)** — recovery docs corrected and made consistent. Exact SHAs:
  M1 feature `91f09ee`, M1 docs `8f923b4`, FIX1 feature+docs `b8e704d`, FIX1
  docs-only tip record `1a6995d`. `CURRENT_STATE.md`/`NEXT_ACTION.md` no longer
  claim a stale SHA; all checkpoint docs reference the same set.

Tests: M1 now 66 unit + 9 mutation (9/9). Each new mutation (M7 digest, M8 init
boundary, M9 5xx) verified load-bearing by deleting the guard and watching the
test fail, then restoring. Stop condition honoured: M2–M5 not started.

---

## 2026-12-06 — Session 10: T18-A03-M1-FIX2 final review close-out

Remaining independent-review findings on M1, fixed without touching M2+:

- **FIX2-A (R6)** — `TEST_USER_AGENT` can no longer reach the default (real) HTTP
  client path: `SecEdgarClient(user_agent=TEST_USER_AGENT, client=None)` raises
  `ValueError` at construction, before any network request. Fake-client offline
  use is preserved. This only guarantees the default network path is blocked; it
  does not claim to detect whether an injected client is a real network client.
- **FIX2-B (M8)** — replaced the M8 mutation that merely re-ran the original. It
  now runs a real mutant (`_NoInitBoundaryClient`, construction hoisted outside
  try/except). Original returns `CLIENT_INIT_ERROR`; the mutant lets the same
  `RuntimeError` escape; the test asserts both sides.
- **FIX2-C (M9)** — replaced the M9 mutation that only emptied
  `RETRYABLE_STATUSES`. It now runs a real mutant (`_No5xxBranchClient`, 500–599
  branch removed): original maps 501/505/599 → `SERVER_ERROR`, mutant → `HTTP_ERROR`.
  Retry policy verified separately (501 attempts==1/no sleep; 500 retried), so
  classification and retry are not conflated.
- **FIX2-D (R9)** — all checkpoint docs aligned to the actual remote branch HEAD.

Recorded mutation results (original vs mutant):
- M8: original `CLIENT_INIT_ERROR` (no raise); mutant raises `RuntimeError`.
- M9 (501/505/599): original `SERVER_ERROR`; mutant `HTTP_ERROR`.

Tests: M1 now **69 unit + 10 mutation (10/10)**. `tests/audit/` 325 passed. Full
suite **2991 passed, 25 skipped, 1 error** — the error is the pre-existing
unrelated `scripts/test_phase1_refactoring.py::test_share_count` collection
artifact (file untouched), reported separately and not counted as 0 errors.
Stop condition honoured: M2–M5 not started.

---

## 2026-12-06 — Session 11: T18-A03-M1-FIX3 404 missing-vs-error mutation

Remaining independent-review finding on M1, fixed without touching M2+:

- **FIX3-A (M3)** — `test_m3_404_not_treated_as_success` only exercised the
  original implementation; the dedicated 404 branch was never removed, so it was
  not load-bearing. Replaced with a real mutant `_No404BranchClient` (404 branch
  removed; 404 falls through to `HTTP_ERROR`). The test compares original vs
  mutant. Added `test_m3_404_distinct_from_403_429_5xx` so 404 stays distinct
  from 403/429/5xx.
- **FIX3-B (docs)** — staged the totals by fix: FIX1 historical 66 unit + 9
  mutation (§10), FIX2 69 unit + 10 mutation (§11), FIX3 recorded after fresh
  execution (§12). Full-suite collection error kept as a separate error.

Recorded 404 behaviour:
- Original 404 → `NOT_FOUND`, is_missing=True, is_acquisition_failure=False, ok=False.
- Mutant 404 (branch removed) → `HTTP_ERROR`, is_missing=False,
  is_acquisition_failure=True, ok=False.

Removing the production 404 branch makes both M3 tests fail; restoring it passes.

Tests: M1 **69 unit + 11 mutation (11/11)**. `tests/audit/` 326 passed. Full suite
**2992 passed, 25 skipped, 1 error** — the error is the pre-existing unrelated
`scripts/test_phase1_refactoring.py::test_share_count` setup error
(`fixture 'ticker' not found`), reported separately and not counted as 0 errors.
Stop condition honoured: M2–M5 not started.

---

## 2026-12-06 — Session 12: T18-A03-M1-FIX4 final 404 assertions + SHA docs

Two items only; no M2–M5, no production valuation/SOLVED/PIT changes.

- **FIX4-A (M3 completeness)** — `test_m3_404_not_treated_as_success` now asserts
  the complete missing-vs-acquisition-failure distinction on **both** sides.
  Original 404: status `NOT_FOUND`, is_missing True, is_acquisition_failure False,
  ok False. Mutant 404 (branch removed): status `HTTP_ERROR`, is_missing False,
  is_acquisition_failure **True**, ok False. The added
  `is_acquisition_failure is True` mutant assertion was previously missing.
- **FIX4-B (SHA docs)** — the six state docs now distinguish the **FIX3 code
  commit** `ccc0e1e1a8967f34266674952fc1337f5411d116` from the branch tip
  immediately after FIX4 (`b31b6ae143ae90a66f890afc18a92ea657e549d5`; historical —
  **not** the final tip). The code commit is no longer called the branch tip.

Exact SHA record (FIX5, recorded verbatim — do not rely on a command):

- FIX3 code commit = `ccc0e1e1a8967f34266674952fc1337f5411d116` (not the branch tip)
- FIX4 commit = `b31b6ae143ae90a66f890afc18a92ea657e549d5` (historical; remote HEAD immediately after FIX4 = same SHA, **not** the current tip)
- FIX5 commit = `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1` (historical; remote HEAD immediately after FIX5 = same SHA, **not** the current tip)
- FIX6 commit = `20fbc116a9e55427446e0d630a0d2cbd3eedbe90` (current authoritative remote branch HEAD = same SHA)
- FIX7 commit = `8c2e7d06dac08c19014c00c234ed534306f6fea2` (this documentation commit; actual branch tip = `git ls-remote origin refs/heads/agent/reverse-dcf-stress-test`, verified after push)
- Main remains = `730702d772c56c3ec1150dce4a79f58e9afcb76d`

Recorded 404 behaviour (original vs mutant, complete):

| Case | status | is_missing | is_acquisition_failure | ok |
|---|---|---|---|---|
| Original 404 | `NOT_FOUND` | True | False | False |
| Mutant 404 (branch removed) | `HTTP_ERROR` | False | True | False |

Tests (fresh this session): M1 **69 unit + 11 mutation (11/11)**. `tests/audit/`
326 passed. Full suite **2992 passed, 25 skipped, 1 error** — the error is the
pre-existing unrelated `scripts/test_phase1_refactoring.py::test_share_count`
setup error (`fixture 'ticker' not found`), reported separately and not counted
as 0 errors. Stop condition honoured: M2–M5 not started.

---

## 2026-12-06 — Session 14: T18-A03-M1-FIX6 historical FIX4 vs FIX5 HEAD (superseded)

> Note: at FIX6 time this entry labelled FIX5 `d9f25ec` as "current"; FIX6 then
> advanced the branch to `20fbc11`, so FIX5 is now historical and FIX6 is current.
> See Session 15 for the corrected chronology.

Documentation-only correction to the branch-tip chronology. No code/test change.

- **FIX6** — earlier FIX5-era docs described `b31b6ae` as the "authoritative final
  branch tip". That was correct only at the moment FIX4 landed; FIX5 then advanced
  the branch to `d9f25ec`. All current-state records now separate the two:
  - **Historical — FIX4 completion:** FIX4 commit
    `b31b6ae143ae90a66f890afc18a92ea657e549d5`; remote HEAD immediately after FIX4 =
    same SHA (**not** the current tip).
  - **Current — after FIX5:** FIX5 commit
    `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1`; **current authoritative remote
    branch HEAD = same SHA**.
  - Main remains `730702d772c56c3ec1150dce4a79f58e9afcb76d`.
- FIX3 remains labelled a code/test commit only, not the branch tip. Historical
  test results were not rewritten (FIX4 totals 69 unit + 11 mutation; full suite
  2992 passed, 25 skipped, 1 separate pre-existing setup error).

---

## 2026-12-06 — Session 15: T18-A03-M1-FIX7 record FIX6 as current remote HEAD

Documentation-only chronology correction found in independent review of FIX6.
No production code, test logic, or valuation logic changed; historical test
results not rewritten.

- **FIX7** — FIX6 advanced the remote branch from FIX5 `d9f25ec` to FIX6
  `20fbc11`, but the docs still called FIX5 the current remote HEAD. Corrected:
  - **Historical — FIX4 completion:** FIX4 commit
    `b31b6ae143ae90a66f890afc18a92ea657e549d5`; remote HEAD immediately after FIX4 =
    same SHA (**not** the current tip).
  - **Historical — FIX5 completion:** FIX5 commit
    `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1`; remote HEAD immediately after FIX5 =
    same SHA (**not** the current tip).
  - **Historical — FIX6 completion (as recorded at FIX7 time):** FIX6 commit
    `20fbc116a9e55427446e0d630a0d2cbd3eedbe90` — at FIX7 this was the **current
    authoritative remote branch HEAD** (the state FIX7 corrects the docs to).
  - **FIX7 record:** FIX7 commit
    `8c2e7d06dac08c19014c00c234ed534306f6fea2`; this documentation commit cannot
    embed its own SHA, so the actual branch tip =
    `git ls-remote origin refs/heads/agent/reverse-dcf-stress-test` (verified
    after push).
  - FIX3 remains a code/test commit only (`ccc0e1e…`), not a branch tip. Main
    remains `730702d772c56c3ec1150dce4a79f58e9afcb76d` (untouched).
- This is a documentation/chronology fix only — **not** a code or test fix.
  Historical test counts unchanged (69 unit + 11 mutation; full suite 2992
  passed, 25 skipped, 1 separate pre-existing setup error).

## Session 16 — T18-A03-M2 filing-dated fact extraction (2026-12-06)

- **Task:** T18-A03-M2 — build a fail-closed filing-dated fact extraction layer
  from SEC `companyfacts` evidence, keeping period end / filing date /
  availability strictly apart; amendments as separate events; conflicts refused.
- **Files added:**
  - `data/filing_facts.py` (stdlib only) — `SecProvenance`,
    `FilingFactObservation`, `FilingFactReasonCode`, `FilingAvailabilityPolicy`,
    `extract_facts`, `resolve_observations`, `check_eligibility`,
    `eligible_observations`, `_value_issue` (single authoritative value guard).
  - `tests/audit/test_t18_a03_m2_filing_facts.py` (67 adversarial tests).
  - `tests/audit/test_t18_a03_m2_filing_facts_mutations.py` (10 mutation tests).
  - `docs/audit/T18_A03_M2_FILING_FACTS.md` (audit report).
- **Tests:** M2 77 passed (67 + 10). Full suite 3069 passed, 25 skipped, 1 error
  (pre-existing `scripts/test_phase1_refactoring.py::test_share_count`, present
  without M2 files — unrelated).
- **Guard verification:** all 13 critical guards were disabled at the source and
  the adversarial suite re-run; every removal failed a test (none dead). The
  non-finite value check was consolidated into `_value_issue` to remove an
  equivalent-mutant pair (extractor + observation duplicate).
- **Safety:** `data/filing_facts.py` is imported by no production valuation
  module; M2 touches no SOLVED logic; false-SOLVED risk unchanged (0).
- **Branch/HEAD:** work branch `agent/reverse-dcf-stress-test`; M2 feature commit
  `1587f9102d957d4fd9d6d94d303d221b72d8dc5b`; main untouched at `730702d772c56c3ec1150dce4a79f58e9afcb76d`.
- **Status:** awaiting independent review before T18-A03-M3 (concept resolver).

## Session 17 — T18-A03-M2-FIX1 availability integrity (2026-12-03)

- **Task:** T18-A03-M2-FIX1 — remediate two blocking findings from the M2 review.
- **Finding A (forged/inconsistent availability):** `FilingFactObservation.issues()`
  now validates availability against `provenance.filed` via a single guard
  `_availability_issue` (shared by `.ok`, `.validate()`, `check_eligibility`,
  extraction). New codes: `AVAILABILITY_MISSING`, `AVAILABILITY_BEFORE_FILING`,
  `AVAILABILITY_POLICY_INVALID`, `AVAILABILITY_UNRESOLVABLE`. Missing availability
  is refused; an availability earlier than the conservative filing-derived floor is
  refused; a later one is accepted; malformed `availability_policy` runtime types
  are refused without raising.
- **Finding B (unsafe tz fallback):** `availability_for()` no longer returns
  next-day 00:00 UTC when `America/New_York` is unavailable; it returns `None` and
  `extract_facts()` refuses with `AVAILABILITY_UNRESOLVABLE`. DST behaviour
  unchanged.
- **Tests:** 23 new adversarial (90 total) + 4 new mutation (14 total); all 4 FIX1
  guards source-mutation-verified (editing `data/filing_facts.py` makes tests fail;
  file restored byte-identically).
- **Full suite:** 3096 passed, 25 skipped, 1 error (pre-existing
  `scripts/test_phase1_refactoring.py::test_share_count`, `fixture 'ticker' not
  found` — unrelated).
- **Safety:** only `data/filing_facts.py` + M2 tests/docs changed; no production
  import; no SOLVED change; `main` untouched at `730702d`.
- **Commits:** `723833c` (production fix), `7ed23ea` (tests), docs commit; tip via
  `git ls-remote`.
- **Status:** awaiting independent review before T18-A03-M3.

## Session 18 — T18-A03-M3 SEC concept resolver (2026-12-03)

- **Task:** T18-A03-M3 — decide concept identity from evidence, fail-closed.
- **Module:** `data/sec_concept_resolver.py` (new; stdlib only; no production
  import). `resolve_concept` accepts a mapping only with a versioned rule
  licensing exactly one target and full structural agreement; refuses otherwise
  with one of 22 reason codes. Extension concepts never auto-promote; ambiguity
  is `AMBIGUOUS`; conflicting evidence refused. `canonical_hash` is deterministic
  and order-independent (verified across `PYTHONHASHSEED`).
- **M2 bridge:** `concept_identity_from_observation()` refuses any fact M2
  rejects (e.g. `AVAILABILITY_MISSING`), keeping M2's gate authoritative.
- **Tests:** 48 adversarial/positive/determinism + 9 mutation (9/9); all 9 guards
  source-mutation-verified load-bearing (editing the module makes tests fail; file
  restored byte-identically, `diff -q` clean).
- **Full suite:** 3153 passed, 25 skipped, 1 error (pre-existing
  `scripts/test_phase1_refactoring.py::test_share_count` — unrelated).
- **Safety:** only resolver + M3 tests + docs changed; no production import; no
  SOLVED change; `main` untouched at `730702d`.
- **Commits:** `c5c07af` (module), `254d8e8` (tests), docs commit; tip via
  `git ls-remote`.
- **Status:** awaiting independent review before T18-A03-M4.
