# T06 — Extreme and Degenerate Inputs

TEST ID: T06
TEST NAME: Degenerate-input contract (never a confident answer to an impossible question)
TEST DATE: 2026-12-03
GIT COMMIT: 39f098b (+ this suite)
FILE: `tests/stress/test_t06_extreme_inputs.py`

TEST OBJECTIVE:
Feed the reverse DCF inputs it cannot legitimately price and require that it
(a) does not raise, (b) never reports SOLVED, (c) always gives an explicit
status, and (d) names what was missing. A crash is acceptable; a confident
number is not.

RESULT: `14 passed`. All degenerate cases demote correctly.

| Input | Status |
|---|---|
| price nan / +inf / -inf / 0 / negative | INSUFFICIENT_DATA |
| ttm.shares 0 / negative / nan / None | INSUFFICIENT_DATA |
| price x shares overflows to inf | DATA_QUALITY_ERROR |
| ttm = None | INSUFFICIENT_DATA |
| FCF missing (no OCF+CapEx to derive) | INSUFFICIENT_DATA, base_fcf None |
| empty statements | no raise, explicit status |

## NOTE — two of my own test premises were wrong (corrected, not product bugs)

My first draft injected `market.shares_outstanding` and `market.enterprise_value`
and expected demotion. Both stayed SOLVED — because the reverse solve does **not
read** those fields: shares come from `ttm.shares_outstanding` and EV is derived
as `price x ttm.shares` bridged by net debt. The engine was right; my test was
poking dead fields. Rewritten against the real inputs; all guards hold.

This is recorded because the alternative reading ("engine ignores a bad share
count") would have been a false bug report.

## MUTATION VALIDATION
T10 G11 (price/share guard) and G12 (missing-FCF guard) are both killed by this
suite, so these guards are load-bearing, not decorative.

BUGS DISCOVERED: none in product code.

FALSE SOLVED COUNT: 0.

REMAINING RISKS: `fcf = 0` and `net_debt = -1e12` still solve (zero base and a
net-cash position are *economically* representable, and the resulting growth is
graded by the band). They are not asserted here because they are not degenerate
inputs, only unusual ones; the band verdict handles them (see T03).

NEXT ACTION: T07 — evidence quality for the 4 DATA_QUALITY_WARNING names.
