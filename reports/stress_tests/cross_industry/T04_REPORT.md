# T04 — Cross-Industry Coverage and Routing

TEST ID: T04
TEST NAME: Applicability and routing across 15 business types
TEST DATE: 2026-12-03
GIT COMMIT: 1a685da (+ this suite)
FILE: `tests/stress/test_t04_cross_industry.py`

TEST OBJECTIVE:
A free-cash-flow reverse DCF is legitimate for a software company and
illegitimate for a bank, where deposits are raw material rather than financing.
The engine must decline where the model does not apply, and solve where it does,
across every business type in the universe — without sweeping a payment network
into the bank bucket.

RESULT: `15 passed`, 0 routing violations across 49 tickers / 15 business types.

BUSINESS-TYPE COVERAGE (49 frozen names):
REIT 4, ConsumerCyclical 5, Semiconductor 2, Industrial 5, Bank 3, Insurance 2,
Utilities 4, Energy 4, ConsumerStaples 4, MatureTech 5, Commodity 3,
Healthcare 5, Media 1, FinTech 1, Telecom 1.

DECLINED AS REQUIRED (no SOLVED / Approximate):
| Group | Tickers | Route |
|---|---|---|
| Banks | JPM, BAC, GS | BANK |
| Insurers | CB, BRK-B | INSURANCE / SOTP_NAV |
| REITs | O, PLD, VICI, AMT | REIT_NAV |

CORRECTLY *NOT* DECLINED: V (Visa) is FinTech and solves — a payment network is
asset-light and cash-generative, and routing it as a bank would be the bug.

## NOTE — a status-vocabulary trap I walked into first

My first check compared `TickerReport.final_status` (upper-case, e.g. `SOLVED`,
`NO_SOLUTION_MATHEMATICAL`) against the registry's `accept_statuses`, which are
model-level strings (`Solved`, `No Solution In Range`). Every one of 50 entries
"failed" — a 100% violation rate, which is the tell that the *test* is wrong, not
the engine. The registry is consumed by `benchmark/audit.py` against
`rd_status`/`rd_direct_status`, not against `final_status`. Re-run on the right
field: 1 apparent violation (AMD), which turned out to be a missing frozen
snapshot, not a routing fault.

BUGS DISCOVERED: none in product code.

DATA GAP (not a bug): the registry lists 50 names but the frozen snapshot holds
49 — AMD has no `AMD_20261123.json`, so `collect("AMD")` correctly returns
`FrozenSnapshotMissError` / `frozen_miss` rather than fetching live data into a
frozen snapshot. T04 excludes AMD from the routing sweep for that reason.

FALSE SOLVED COUNT: 0.

REMAINING RISKS: applicability is asserted against the registry, which is a
hand-maintained expectation table; T04 proves the engine agrees with it, not that
the table itself is complete.

NEXT ACTION: T12 — data/cache isolation.
