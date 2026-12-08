# T11 — Formal Regression

TEST ID: T11
TEST NAME: Whole-universe regression and status-distribution gate
TEST DATE: 2026-12-03
GIT COMMIT: f2286dd (+ this suite)
FILE: `tests/stress/test_t11_regression.py`

TEST OBJECTIVE:
Every other suite samples. T11 runs all 49 frozen tickers end to end
(`collect` -> `build_report`) and pins the aggregate outcome, so any future
model change that moves a valuation shows up as a deliberate diff rather than
silent drift.

RESULT: `6 passed`. Full repo suite: **2662 passed, 25 skipped, 0 failed.**

RECORDED DISTRIBUTION (snapshot 20261123, 49 tickers):

| final_status | count |
|---|---|
| SOLVED | 17 |
| SOLVED_OUTSIDE_ECONOMIC_BAND | 10 |
| NO_SOLUTION_MATHEMATICAL | 9 |
| MODEL_NOT_APPLICABLE | 9 |
| DATA_QUALITY_WARNING | 4 |

INVARIANTS:
- no ticker lands in `DATA_ERROR`;
- every ticker has an explicit `final_status`;
- the distribution equals the recorded table exactly;
- report covers 49 of 50 registry names (AMD has no snapshot — T04);
- every `SOLVED` carries an implied revenue CAGR;
- a second pass over NVDA/KO/DUK/JPM is bit-identical.

## NOTE — the gate caught the person writing it

I first wrote EXPECTED from memory (SOLVED 26, outside-band 8, no-solution 6,
not-applicable 9) and the suite failed immediately: actual was 17/10/9/9 plus
4 DATA_QUALITY_WARNING. No baseline distribution had ever been recorded in
`docs/agent_state`, so there was nothing to copy — the numbers I "remembered"
were wrong. Recorded the observed values, which are internally consistent with
T07's four flagged names (DUK, GOOGL, META, ORCL).

That is the gate doing its job on its first run, against its own author.

BUGS DISCOVERED: none in product code.

FALSE SOLVED COUNT: 0 (no DATA_ERROR, every SOLVED has a growth figure).

REMAINING RISKS: the expected table is a snapshot, not a law — a legitimate
model improvement must update it in the same commit. The distribution gate will
not tell you whether 17 SOLVED is *correct*, only that it has not changed.

NEXT ACTION: RES report + final summary.
