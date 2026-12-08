# T16 Phase 7 — Final Risk Register

AUDIT DATE: 2026-12-03
BASE COMMIT: `76f079c`

Every item below is reproducible from the cited test or command. Severity reflects
the governing principle: a wrong SOLVED is the worst outcome, so any fail-open
path that can produce one is rated HIGH even when it is currently latent.

| ID | Severity | Title | Reachable today? | Evidence |
|---|---|---|---|---|
| **T16-01** | **HIGH** | Report status layer default-allows SOLVED | Latent | `tests/audit/test_t16_adversarial_solved.py` (5 strict xfail) |
| **T16-03** | **HIGH** | No currency guard; mismatch yields SOLVED | Latent | pipeline case `currency mismatch` (strict xfail) |
| T16-02 | MEDIUM | Freeze is opt-in; unfrozen run uses live data | **Yes** | `test_t16_recovery` observation; GOOGL live vs frozen |
| T16-04 | MEDIUM | No staleness guard on fundamentals | **Yes** | pipeline case `stale financial data` (identical result) |
| T16-05 | MEDIUM | Eligibility clause 10 accepts non-solving verdicts | **Yes** | direct probe of `check_solved_eligibility` |
| T16-06 | MEDIUM | Audit reproducibility needs an uncommitted cache | **Yes** | fresh clone live-fetched 52 files |
| KI-05 | MEDIUM | AMD in registry, absent from cache (49/50) | **Yes** | `check_e_coverage` FAIL; backup exists |
| KI-06 | MEDIUM | `run_benchmark.py` hardcodes a sibling checkout | **Yes** | clean-clone experiment |
| T09-doc | LOW | Backtest skipped, justified with a false reason | n/a | prices present for all 49 |
| A3/A4 | INFO | My own audit tests were vacuous; fixed | n/a | Phase 4 mutation survivors |

## Detail

### T16-01 — HIGH — report status layer default-allows SOLVED
`benchmark/report.py::_final_status` ends with `return SOLVED`. Only two verdicts
are denied. `NO_ROOT_IN_EXPANDED_RANGE`, a missing verdict, an unknown verdict, and
a NaN/Inf implied CAGR all become SOLVED.
- Impact: any future verdict, or any path reaching the default with a `Solved` raw
  status, is a silent false SOLVED.
- Reachable now: no (every such ticker currently carries a non-`Solved` raw status).
- Fix: invert to an allowlist — `return SOLVED` only when
  `verdict == WITHIN_BASE_BAND and converged is True and finite(residual) and
  finite(cagr)`; otherwise fail closed.
- Reproduction: `build_report` with `rd_growth_band_verdict="NO_ROOT_IN_EXPANDED_RANGE"`
  and `rd_status="Solved"` → `SOLVED`.

### T16-03 — HIGH — no currency guard
No FX conversion and no currency-consistency check exists. Changing only
`market.currency` USD→EUR moved implied growth 16.36%→14.70% and flipped
OUTSIDE→SOLVED on KO. Latent because all 49 tickers are USD, but any ADR or any
vendor record with mixed currency produces a confident wrong SOLVED.
- Fix: reject or convert when `ttm.currency != market.currency`.

### T16-02 / T16-04 — MEDIUM — freshness and freeze are not enforced
`UVE_SNAPSHOT_ID`/`UVE_FREEZE_CACHE` default unset; without them data is fetched
live. `data_as_of` is never compared to a freshness limit, so a 2019 period end is
indistinguishable from current.

### T16-05 — MEDIUM — eligibility gate is not the backstop it claims
Clause 10 (`band_and_root_recorded`) requires only `growth_band_verdict is not
None`. All six non-None verdicts pass, including `NO_ROOT_IN_EXPANDED_RANGE`. The
T09 docstring calls this "the last line of defence against a false SOLVED"; it is
not, for the T16-01 class.

### T16-06 / KI-05 / KI-06 — MEDIUM — environment and coverage
- Snapshot cache is gitignored; manifest (51 files, all sha256 verified) proves
  integrity but not availability.
- AMD absent from cache (49/50) though present in the registry; snapshot exists in
  `.agent_tmp/cache_backup` and as a committed shadow snapshot.
- `run_benchmark.py` imports and writes to a hardcoded `/workspace/...` path,
  so it silently runs a stale checkout and is the root cause of the five skipped
  whole-run tests.

## What is NOT a finding

- The 17/17 mutation claim: **confirmed** (independently re-ran; 18 passed).
- 182 stress tests, 2662 pass / 25 skip / 0 fail: **confirmed** (JUnit count).
- 0 false-SOLVED on the frozen universe: **confirmed** (0/49, oracle agreement 49/49).
- 0 unpushed commits: **confirmed**.
- The AMD absence itself is deliberate and guarded; the defect is that coverage is
  silently 49/50, not that AMD was mishandled.
