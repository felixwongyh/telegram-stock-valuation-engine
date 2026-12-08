# RES-01..05 — Resilience

TEST ID: RES-01..05
TEST NAME: Interrupt, corrupt/wipe, write failure, context loss, repeat
TEST DATE: 2026-12-03
GIT COMMIT: edfb19c (+ this suite)
FILE: `tests/stress/test_res_resilience.py`

TEST OBJECTIVE:
The engine must survive what actually happens to it — an interrupted write, a
corrupted cache entry, a failed write, a lost process, a repeat run — without
corrupting a result or changing a valuation.

RESULT: `9 passed`.

| ID | Scenario | Assertion |
|---|---|---|
| RES-01 | Interrupt | a truncated `.tmp` is never visible as the cache file |
| RES-02 | Corrupt / wipe | invalid JSON and stale schema both read as a miss |
| RES-03 | Write failure | serialization raising leaves the previous good file intact and does not raise into the caller |
| RES-04 | Context loss | a fresh process with `PYTHONHASHSEED=12345` reproduces KO's valuation exactly |
| RES-05 | Repeat | 4 tickers, two runs each, identical valuation keys |

## DEFECT FOUND IN MY OWN TEST — G17 survived, and that was the point

The first RES-02 schema test wrote `{"__cache_schema_version__": 1, "payload": {}}`.
It passed — but for the wrong reason. The empty payload is rejected by
`_data_from_jsonable` regardless, so the schema guard was never exercised and
mutation G17 (disable the schema check) **survived**.

This is exactly the failure mode the protocol warns about: a test that passes
without touching the code it claims to cover. Fixed by copying a real KO snapshot
and rewriting only its version byte, with a sanity assertion that the payload
alone loads — so a miss can only come from the schema guard. G17 is now killed.

BUGS DISCOVERED: none in product code. Atomic write (tmp + `os.replace`),
corrupt-entry rejection, and schema gating are all correct.

FALSE SOLVED COUNT: 0.

REMAINING RISKS: RES-03 simulates a serialization failure, not a mid-`os.replace`
crash; true power-loss durability is outside what a unit test can assert here.

NEXT ACTION: T11 — full regression + final summary.
