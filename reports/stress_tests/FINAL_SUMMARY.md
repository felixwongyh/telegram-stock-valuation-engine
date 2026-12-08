# Reverse DCF Stress Test — Final Summary

DATE: 2026-12-03
REPO: `felixwongyh/telegram-stock-valuation-engine`
BRANCH: `agent/reverse-dcf-stress-test` (off `main` @ `730702d`)
SNAPSHOT: `20261123`, 49 frozen tickers

## Result

**All 13 protocol suites pass. Full suite: 2662 passed, 25 skipped, 0 failed.**
Stress suites alone: 182 tests. Mutation testing: **17/17 mutants killed.**

| Suite | Scope | Tests |
|---|---|---|
| T01 | Mathematical correctness (independent re-derivation) | 19 |
| T02 | Reverse-valuation correctness (fwd/rev consistency) | 25 |
| T03 | Financial data quality (49-ticker universe) | 5 |
| T04 | Cross-industry routing (15 business types) | 15 |
| T05 | Market regimes / rate sensitivity | 8 |
| T06 | Extreme & degenerate inputs | 14 |
| T07 | Evidence quality | 6 |
| T08 | False-SOLVED adversarial | 10 |
| T09 | SOLVED-eligibility gate (10 clauses) | 25 |
| T10 | Mutation testing of guards | 18 |
| T11 | Whole-universe regression | 6 |
| T12 | Data / cache isolation | 22 |
| RES-01..05 | Resilience | 9 |

## Defects found and fixed

| ID | Severity | Defect | Fixed in |
|---|---|---|---|
| KI-02 | **HIGH** | Band verdict compared against a short string the solver never stores, so out-of-band solves reported as plain `SOLVED` — a false SOLVED at the report layer | T08 |
| KI-03 | MEDIUM | WACC clamp applied but `wacc_raw` / `wacc_clamped` never reached the report; a 6% floor or 25% ceiling was presented as a model output. 5/49 names affected | T05 |
| KI-04 | MEDIUM | `DATA_QUALITY_WARNING` shipped as a bare label; the reason and the inputs that produced it never left the model. 4/49 names affected | T07 |

Still open, both low: **KI-05** (registry lists 50 names, snapshot holds 49 — AMD
has no cache) and **KI-06** (`run_benchmark.py` hardcodes a stale sibling
checkout). Neither affects valuation correctness.

## What the mutation harness proved about the tests

The point of T10 is not "all mutants die" but "the tests are load-bearing".
Two mutants earned their keep by exposing weaknesses in the *tests*:

- **G17 survived** because the first RES-02 schema test used an empty payload
  that the deserializer rejected anyway — the schema guard was never exercised.
  Rewritten to copy a real snapshot and change only its version byte; now killed.
- **T11's distribution gate failed on its first run** because I wrote the
  expected status counts from memory and they were wrong. No baseline had ever
  been recorded, so the table in `test_t11_regression.py` is the first
  authoritative record: 17 SOLVED / 10 outside-band / 9 no-solution /
  9 not-applicable / 4 data-quality.

Also worth stating plainly: during T04 my first applicability check reported
**50/50 violations**. A 100% failure rate is a signal that the test is wrong.
It was — the registry speaks model-level status strings, not
`TickerReport.final_status`. Re-run correctly, the true result was 0 routing
violations plus one data gap (AMD).

## False-SOLVED status

0 on the frozen universe. Every `SOLVED` carries an implied revenue CAGR; no
ticker lands in `DATA_ERROR`; banks, insurers and REITs are declined rather than
solved with a cash-flow model that does not apply to them.

## Reproducibility

Frozen-snapshot reads are guarded three ways: a malformed snapshot id raises
instead of falling back to the clock, a missing cache entry raises instead of
fetching live data, and an archival cache file is never TTL-deleted. A fresh
process with a different hash seed reproduces the same valuation bit for bit.
