# NEXT ACTION

**CURRENT TASK:** T18-A03-M2 complete (filing-dated fact extraction) — awaiting
independent review before T18-A03-M3.

**LAST VERIFIED STATE:** full suite `3069 passed, 25 skipped, 1 error`
(the 1 error is pre-existing `scripts/test_phase1_refactoring.py::test_share_count`,
present without M2 files — reported separately, not caused by M2). M2 = 77 tests
(67 adversarial + 10 mutation 10/10). M1 = 69 unit + 11 mutation (11/11).

**TESTS COMPLETED:** Baseline, T01–T12, RES-01..05, T16 audit, T17 re-audit,
T18-A02, T18-A03-M1, T18-A03-M2. All PASS.

**KNOWN FAILURES:** none. (Pre-existing unrelated `test_share_count` script error
reported separately.)

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test`. M2 feature commit
`1587f9102d957d4fd9d6d94d303d221b72d8dc5b` (code+tests+docs); the M2 tip-record
documentation commit cannot embed its own SHA, so the actual branch tip =
`git ls-remote origin refs/heads/agent/reverse-dcf-stress-test` (verified after push). Historical:
FIX7 tip-record `551ecaec60d12850ddc184ff1fc7dd49aab0ca94`; FIX6
`20fbc116a9e55427446e0d630a0d2cbd3eedbe90`; FIX5 `d9f25ec…`; FIX4 `b31b6ae…`;
FIX3 code `ccc0e1e…`. No PR opened, `main` untouched at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

**NEXT ACTION:** independent review of the T18-A03-M2 filing-dated fact extractor
(`docs/audit/T18_A03_M2_FILING_FACTS.md`, `data/filing_facts.py`,
`tests/audit/test_t18_a03_m2_filing_facts*.py`). On approval, begin T18-A03-M3
(concept resolver) only. Do NOT start M3–M5 in the same batch; stop after M2
until reviewed.

**ACCEPTANCE CRITERIA MET:** every suite has a report under
`reports/stress_tests/` (or `docs/audit/`); every mutated guard is caught by a
test (verified by source mutation for all 13 guards); false-SOLVED count is 0
(M2 touches no SOLVED logic).
