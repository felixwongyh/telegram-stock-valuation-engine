# T03 — Financial-Data Integrity & Status Correctness (universe-wide)

TEST ID: T03
TEST NAME: 49-ticker false-SOLVED + status-snapshot check
TEST DATE: 2026-12-03
GIT COMMIT: 18858d8 (+ this suite)
FILES: `tests/stress/test_t03_data_integrity.py`, `tests/stress/t03_status_golden.json`

TEST OBJECTIVE:
Run every frozen-snapshot ticker through the full pipeline and prove, at scale,
that no ticker is reported SOLVED with an out-of-band growth verdict, every
ticker has an explicit status, none raises, and statuses match a reviewed golden
snapshot.

METHOD: provider -> normalizer -> validator -> classifier -> ReverseDCFModel ->
`report._final_status`, for all 49 company tickers in the frozen cache (^TNX
excluded; it is the risk-free rate).

## RESULT: 5 passed. Universe = 49 tickers, 0 raised.

Final-status distribution (after KI-02 fix):

| Final status | Count |
|---|---|
| SOLVED | 20 |
| SOLVED_OUTSIDE_ECONOMIC_BAND | 13 |
| NO_SOLUTION_MATHEMATICAL | 12 |
| DATA_QUALITY_WARNING | 4 |

## KI-02 BLAST RADIUS (measured)

Replaying the OLD logic (any solver "Solved" -> SOLVED):
- OLD would report **37** SOLVED
- NEW reports **20** SOLVED
- **17 false-SOLVED eliminated**: BRK-B, CAT, COST, DUK, GOOGL, ISRG, KO, LIN,
  META, MSFT, NFLX, NUE, O, ORCL, PG, VICI, WMT

This is the concrete answer to "how many stocks were wrongly marked Solved".

## NEGATIVE CONTROL (test has teeth)

Reintroducing the KI-02 short-string compare makes `test_no_false_solved` fail
with exactly those 17 tickers and `test_status_matches_golden` fail on drift.
Restored afterwards; `report.py` unchanged.

BUGS DISCOVERED: KI-02 (already fixed & documented). No new product defects.

FALSE SOLVED COUNT: 0 after fix (17 before).

REMAINING RISKS:
- The golden file pins current behaviour; if a model change legitimately moves a
  status the golden must be updated in the same commit with justification.
- `DATA_QUALITY_WARNING` (4 names: DUK, GOOGL, META, ORCL) means solved but on a
  suspect cash-flow base. These are *not* valuation conclusions — see T07.

NEXT ACTION: T05 — market-regime / rate-sensitivity stress.
