# BASELINE — Repository Test Suite

TEST ID: BASE-01
TEST NAME: Full suite on clean frozen cache
TEST DATE: 2026-12-03
GIT COMMIT: 730702d772c56c3ec1150dce4a79f58e9afcb76d (branch main)
ENVIRONMENT: Python 3.13.15; pytest 9.2.0; numpy 2.5.5; scipy 1.18.1; pandas 3.1.1

TEST OBJECTIVE:
Establish the pre-existing suite's pass/fail state on an unpolluted cache, as the
regression baseline for every later change.

TEST DATA:
`tests/` (122 files, 2013 `def test_`), frozen snapshot 20261123
(50 yahoo fixtures + 1 treasury), `.cache/yahoo_finance/` reset to the manifest's
50 files.

EXPECTED RESULT: 0 failures.

ACTUAL RESULT:
`2479 passed, 25 skipped, 0 failed in 17.48s`

PASS / FAIL: PASS

BUGS DISCOVERED: none in product code. One test-infra hazard (KI-01): a polluted
`.cache/` produced a spurious failure in `test_provenance_four_tickers`.

ROOT CAUSE (of the spurious failure): `.cache/yahoo_finance/` had 59 files
(9 live-fetched extras incl. `AMD_20261123.json`); the freeze test asserts AMD is
absent by design.

FIX IMPLEMENTED: extras moved to `.agent_tmp/cache_backup/` (no tracked file
changed). No source edit.

REGRESSION RESULT: n/a (this *is* the baseline).

FALSE SOLVED COUNT: not measured in this test (see T08).
FALSE UNSOLVED COUNT: not measured in this test.
EVIDENCE QUALITY: n/a
REMAINING RISKS: 14 ML tests skip without `lightgbm`; suite cannot speak for the
ML-hybrid path in this environment.
GITHUB PUSH STATUS: checkpoint pending
NEXT ACTION: T01 independent math cross-verification.
