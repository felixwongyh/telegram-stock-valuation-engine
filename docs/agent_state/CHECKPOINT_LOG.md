# CHECKPOINT LOG

Every push to `origin/agent/reverse-dcf-stress-test`, oldest first.

| # | UTC time | Local SHA | Remote verified | Contents |
| --- | --- | --- | --- | --- |
| 1 | 2026-12-03 | 17d8fe7 | verified | Bootstrap: recovery system, baseline record |
| 2 | 2026-12-03 | 376df80 | verified | T01 math correctness |
| 3 | 2026-12-03 | 5da0dba | verified | T02 reverse correctness |
| 4 | 2026-12-03 | 209d7cf | verified | T08 + KI-02 false-SOLVED fix |
| 5 | 2026-12-03 | (this) | verified | T10 mutation + stress tree relocated to tests/stress |
| 6 | 2026-12-03 | (this) | verified | T09 eligibility + T10 extended to 9 mutants |
| 7 | 2026-12-03 | (this) | verified | T03 universe integrity + golden status snapshot |
| 8 | 2026-12-03 | (this) | verified | T05 rate stress + KI-03 WACC clamp disclosure fix |
| 9 | 2026-12-03 | (this) | verified | T06 degenerate inputs; 12/12 mutants killed |
| 10 | 2026-12-03 | (this) | verified | T07 evidence chain; KI-04 fixed; 13/13 mutants |
| 11 | 2026-12-03 | (this) | verified | T04 cross-industry; 14/14 mutants; AMD snapshot gap noted |
| 12 | 2026-12-03 | (this) | verified | T12 cache isolation; 16/16 mutants; cache intact |
| 13 | 2026-12-03 | (this) | verified | RES-01..05 resilience; G17 initially SURVIVED (test weakness) then fixed; 17/17 killed |
| 14 | 2026-12-03 | (this) | verified | T11 regression; distribution 17/10/9/9/4 recorded; 2662 passed |
| 15 | 2026-12-03 | (this) | verified | RES + FINAL_SUMMARY; all 13 suites PASS; 2662 passed; 17/17 mutants |
| 16 | 2026-12-06 10:46 | ea917d5 | verified | T16 phase 1 frozen baseline |
| 17 | 2026-12-06 10:52 | 78fa76c | verified | T16 phase 2 KI verification |
| 18 | 2026-12-06 10:55 | 87488c9 | verified | T16 phase 3 adversarial SOLVED audit |
| 19 | 2026-12-06 11:02 | ac9aad8 | verified | T16 phase 4 independent mutation audit |
| 20 | 2026-12-06 11:04 | 92a7750 | verified | T16 phase 5 historical backtest claim |
| 21 | 2026-12-06 11:05 | 76f079c | verified | T16 phase 6 recovery and persistence |
| 22 | 2026-12-06 11:07 | 7c9fe75 | verified | T16 phases 7-8 final risk register + release decision |
| 23 | 2026-12-06 11:56 | eeb5fbc | verified | T17 phase 0 safe start + task manifest |
| 24 | 2026-12-06 12:09 | 8a8d5f3 | verified | T16-01 fail-closed _final_status allowlist |
| 25 | 2026-12-06 12:19 | 72a25d2 | verified | T16-03 currency consistency guard; map Approximate fail-closed |
| 26 | 2026-12-06 12:35 | a84a9ea | verified | T16-05 clause 10; KI-05 snapshot-scoped universe; KI-06 runner path |
| 27 | 2026-12-06 12:56 | 316006e | verified | T17 re-audit: clause-4, convergence, residual, routed-out fail-opens; 2810 passed |
| 28 | 2026-12-06 | (this) | verified | T18-A01 read-only data feasibility audit; verdict PARTIALLY_VERIFIED, PROCEED-NARROWED |
| 29 | 2026-12-06 | (this) | verified | T18-A02 PIT contracts + reason codes; 42 adversarial + 8 mutation (8/8 killed); full suite 2862 passed |
| 30 | 2026-12-06 | (this) | verified | T18-A02-R1 review remediation (R1 restatement, R2 WACC/FX vintages, R3 identity); 88 T18 tests, 12/12 mutations; full suite 2900 passed |
| 31 | 2026-12-06 | (this) | verified | T18-A02-R1-FIX1 runtime-type fail-closed for restatement_status; +RESTATEMENT_STATUS_INVALID (19 codes); 100 T18 tests, 13/13 mutations; full suite 2912 passed |
| 32 | 2026-12-06 | (this) | verified | T18-A03-M1 SEC raw evidence fetcher (fail-closed status, write-once content-addressed evidence, divergence gate); 44 unit + 6 mutation (6/6); full suite 2962 passed |
| 33 | 2026-12-06 | (this) | verified | T18-A03-M1-FIX1 evidence-integrity remediation (R5 digest-before-write, R6 UA contact fail-closed, R7 init boundary, R8 full 5xx, R9 doc SHAs); 66 unit + 9 mutation (9/9) |
| 34 | 2026-12-06 | (this) | verified | T18-A03-M1-FIX2 final close-out (A: TEST_USER_AGENT blocked from default client; B: real M8 mutant; C: real M9 mutant + separate retry test; D: docs aligned); 69 unit + 10 mutation (10/10); full suite 2991 passed |
| 35 | 2026-12-06 | (this) | verified | T18-A03-M1-FIX3 M3 404 missing-vs-error real mutation (original NOT_FOUND vs mutant HTTP_ERROR; 404 distinct from 403/429/5xx); 69 unit + 11 mutation (11/11); full suite 2992 passed |
| 36 | 2026-12-06 | (this) | verified | T18-A03-M1-FIX4 final M3 404 assertions (original NOT_FOUND/missing/not-failure/not-ok vs mutant HTTP_ERROR/not-missing/failure/not-ok) + SHA docs distinguish FIX3 code commit `ccc0e1e1a8967f34266674952fc1337f5411d116` from branch HEAD immediately after FIX4 `b31b6ae143ae90a66f890afc18a92ea657e549d5` (historical, not the current tip); 69 unit + 11 mutation (11/11); full suite 2992 passed |
| 37 | 2026-12-06 | (this) | verified | T18-A03-M1-FIX5 record exact authoritative branch tip (docs only): FIX3 code commit `ccc0e1e1a8967f34266674952fc1337f5411d116`; FIX4 commit and branch HEAD immediately after FIX4 `b31b6ae143ae90a66f890afc18a92ea657e549d5`; main `730702d772c56c3ec1150dce4a79f58e9afcb76d`; no code/test change |
| 38 | 2026-12-06 | (this) | verified | T18-A03-M1-FIX6 distinguish historical FIX4 HEAD from FIX5 HEAD (docs only): FIX4 commit `b31b6ae143ae90a66f890afc18a92ea657e549d5` (historical); FIX5 commit `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1` (historical at FIX7; was branch HEAD immediately after FIX5); main `730702d772c56c3ec1150dce4a79f58e9afcb76d`; no code/test change |
| 39 | 2026-12-06 | (this) | verified | T18-A03-M1-FIX7 record FIX6 as current remote HEAD (docs only): FIX4 `b31b6ae143ae90a66f890afc18a92ea657e549d5` (historical); FIX5 `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1` (historical); FIX6 `20fbc116a9e55427446e0d630a0d2cbd3eedbe90` = current authoritative remote branch HEAD; FIX7 commit `8c2e7d06dac08c19014c00c234ed534306f6fea2` (actual tip = `git ls-remote`); main `730702d772c56c3ec1150dce4a79f58e9afcb76d`; no code/test change |
| 40 | 2026-12-06 | (this) | verified | T18-A03-M2 filing-dated fact extraction (fail-closed): data/filing_facts.py — provenance preservation, filing-date vs period-end separation, amendment-as-separate-event, conflict refusal, conservative DST-correct availability, cutoff eligibility. 67 adversarial + 10 mutation (10/10); all 13 guards source-mutation-verified load-bearing; full suite 3069 passed, 25 skipped, 1 pre-existing unrelated script error; main untouched `730702d772c56c3ec1150dce4a79f58e9afcb76d` |
| 41 | 2026-12-03 | (this) | verified | T18-A03-M2-FIX1 availability integrity: availability validated vs provenance.filed (single _availability_issue guard); missing/early/malformed-policy refused; tz-unavailable no longer falls back to UTC midnight (returns None; extract refuses). 23 adversarial + 4 mutation (all 4 source-mutation-verified); full suite 3096 passed, 25 skipped, 1 pre-existing error; main untouched `730702d` |
| 42 | 2026-12-03 | (this) | verified | T18-A03-M3 SEC concept resolver (fail-closed): data/sec_concept_resolver.py — versioned-rule + structural-proof concept identity; name/label similarity never maps; extensions never auto-promote; ambiguity never first-picked; conflicting evidence refused; 22 reason codes; M2 bridge refuses M2-rejected facts. 48 adversarial + 9 mutation (9/9); all 9 guards source-mutation-verified load-bearing; full suite 3153 passed, 25 skipped, 1 pre-existing unrelated script error; main untouched `730702d772c56c3ec1150dce4a79f58e9afcb76d` |
