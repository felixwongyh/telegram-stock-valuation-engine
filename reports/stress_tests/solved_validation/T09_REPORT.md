# T09 — SOLVED-Eligibility Gate Clause Coverage

TEST ID: T09
TEST NAME: Ten-clause eligibility gate
TEST DATE: 2026-12-03
GIT COMMIT: e972a57 (+ this suite)
FILE: `tests/stress/test_t09_solved_eligibility.py`

TEST OBJECTIVE:
`models/solved_eligibility.check_solved_eligibility` is the last guard before a
SOLVED status stands. Every one of its ten clauses must independently be able to
demote; a clause that cannot be broken in isolation is not doing anything.

METHOD:
A fully-passing baseline (all ten clauses true) is broken one clause at a time;
the gate must fail and name that clause. Plus: additive-only (never upgrades),
all ten checks reported, multiple failures all listed, and the wiring inside
`ReverseDCFModel.calculate` really demotes SOLVED -> APPROXIMATE.

RESULT: `25 passed`, 0 skipped.

CLAUSES COVERED (each has >=1 breaking case):
1 finite price/shares (0, nan, negative, inf)
2 finite target/wacc/tg (nan, inf)
3 projection inputs ok
4 model applicable
5 no blocking data quality
6 solver converged
7 root independently recomputed (None, mismatch, raising, non-finite growth)
8 residual within tolerance (too big, nan)
9 outputs finite (cagr nan, value inf)
10 band/root recorded (None verdict, missing search_bounds)

MUTATION VALIDATION: T10 G8 (residual clause) and G9 (recompute clause) are both
killed by this suite. G9 initially *survived*: with `recompute_ev=None` the
`except` branch yields the same result, so only a non-finite growth distinguishes
the clause. Added `test_non_finite_growth_fails_recompute_clause_specifically`
to assert the clause value directly.

BUGS DISCOVERED: none in product code.

FALSE SOLVED COUNT: 0 (gate correctly demotes in every broken-clause case).

REMAINING RISKS: clause 3/4/5 are passed in as booleans by the caller; this suite
verifies the gate honours them, not that `calculate` computes them correctly.
That caller-side computation is exercised indirectly by T08 (data-quality path).

NEXT ACTION: T03 — financial-data integrity across the frozen 50-ticker set.
