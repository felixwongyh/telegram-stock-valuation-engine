# T16 Phase 2 — Independent KI Defect Verification

AUDIT DATE: 2026-12-03
BASE COMMIT: `ea917d5` (Phase 1 baseline)
TESTS: `tests/audit/test_t16_ki_audit.py` — 10 passed, 4 failed (failures are the
findings, not test bugs)
METHOD: read the production code, drive the real code paths, and derive expected
behaviour independently. The original author's explanations were treated as
claims to be tested, not evidence.

---

## KI-02 — FALSE-SOLVED at the report status layer

**Claim:** fixed in `209d7cf`; out-of-band solves can no longer be reported as
plain `SOLVED`.

### What the code does

`benchmark/report.py::_final_status` ends with:

```python
if verdict in (OUTSIDE_BASE_BAND, EXTREME_GROWTH):
    return OUT_OF_BAND
if verdict == DATA_QUALITY_WARNING:
    return DATA_QUALITY_WARNING
return SOLVED            # <-- default-allow
```

Two verdict values deny `SOLVED`. Everything else — including values the report
has never heard of — falls through to `return SOLVED`.

### Measured behaviour

| `rd_growth_band_verdict` | final_status | correct? |
|---|---|---|
| `SOLVED_WITHIN_BASE_BAND` | SOLVED | yes |
| `SOLVED_OUTSIDE_BASE_BAND` | SOLVED_OUTSIDE_ECONOMIC_BAND | yes |
| `SOLVED_EXTREME_GROWTH` | SOLVED_OUTSIDE_ECONOMIC_BAND | yes |
| `DATA_QUALITY_WARNING` | DATA_QUALITY_WARNING | yes |
| **`NEGATIVE_BASE_FCF_NO_VALID_ROOT`** | **SOLVED** | **NO** |
| **`NO_ROOT_IN_EXPANDED_RANGE`** | **SOLVED** | **NO** |
| **`SOME_FUTURE_VERDICT`** | **SOLVED** | **NO** |
| **`None` (absent)** | **SOLVED** | **NO** |

Reproduction:

```python
from benchmark.report import build_report
f = {"T": {"ticker":"T","rd_status":"Solved",
           "rd_solver_meta":{"relative_residual":1e-9,"converged":True},
           "rd_growth_band_verdict":"NEGATIVE_BASE_FCF_NO_VALID_ROOT"}}
build_report(f)["entries"][0]["final_status"]   # -> 'SOLVED'
```

`NEGATIVE_BASE_FCF_NO_VALID_ROOT` and `NO_ROOT_IN_EXPANDED_RANGE` are real enum
members (`config.py:496,505`) and the solver does produce them.

### Is it reachable today? No — and I verified why

Full-universe cross-tab at the frozen snapshot:

```
SOLVED with non-WITHIN verdict: []        # none
verdict distribution:
  SOLVED_WITHIN_BASE_BAND 17 | SOLVED_OUTSIDE_BASE_BAND 9 | SOLVED_EXTREME_GROWTH 1
  DATA_QUALITY_WARNING 4 | NEGATIVE_BASE_FCF_NO_VALID_ROOT 5
  NO_ROOT_IN_EXPANDED_RANGE 4 | None 10
final_status: SOLVED 17 | OUTSIDE 10 | NO_SOLUTION 9 | NOT_APPLICABLE 9 | DQW 4 | DATA_ERROR 1
```

Every ticker carrying an unhandled verdict also carries a non-`Solved` raw
`rd_status`, so `_STATUS_MAP` returns before the default is reached. The solver's
own `fcf_quality` override (`models/reverse_dcf.py:805-823`) promotes
`NEGATIVE_BASE_FCF_NO_VALID_ROOT` to `DATA_QUALITY_WARNING` whenever a CAGR is
present, and the SOLVED-eligibility gate demotes to `APPROXIMATE` when a root is
missing. Three independent layers currently mask the hole.

### Verdict on KI-02

**FIXED for the defect as reported. NOT fixed as a design.** The fix is a
blacklist; any verdict added later, or any path that reaches the default with a
`Solved` raw status, becomes a silent false SOLVED. This is the exact failure
mode the protocol exists to prevent, so it is recorded as a new finding (T16-01,
HIGH) rather than closed. **Not currently a false SOLVED in production data.**

---

## KI-03 — WACC clamp undisclosed

**Claim:** fixed; raw and clamped WACC both reach the report.

Verified against real output. `TickerReport` now carries `wacc`, `wacc_raw`,
`wacc_clamped`, `wacc_clamp_reason`. Three tickers actually clamp:

| Ticker | raw | used | clamped | reason recorded |
|---|---|---|---|---|
| NEE | 5.95% | 6.00% | True | "原始 WACC 5.95% 低于下限 6.00%（β/ke/kd 输入异常偏低）" |
| DUK | 5.86% | 6.00% | True | "…5.86% 低于下限 6.00%…" |
| SO | 5.84% | 6.00% | True | "…5.84% 低于下限 6.00%…" |

The 6% floor is **not** misrepresented as a model output: the raw value survives,
the clamp is flagged, and the reason names the floor. **KI-03 VERIFIED FIXED.**

Note: my first version of this test asserted only that the string `wacc_raw`
appeared in the serialized blob — which would pass even with a `None` value. Same
weakness class as the original G17. Rewritten to assert typed, non-null values.

---

## KI-04 — DATA_QUALITY_WARNING evidence never reached the report

**Claim:** fixed; reason and inputs now serialized.

Verified with content assertions, not key presence:

```
DUK  : status=DATA_QUALITY_WARNING  reason=negative_base_fcf
       base_fcf=-5.162e9  operating_cash_flow=1.1547e10  capex=-1.6709e10
GOOGL: reason=negative_base_fcf   META: reason=heavy_capex
ORCL : reason=negative_base_fcf
```

`fcf_base_quality` survives a JSON round-trip with `reason`, `base_fcf`,
`operating_cash_flow`, `capex` intact. **KI-04 VERIFIED FIXED.**

(Correction to my own audit: an earlier probe printed `fcf_base_quality=null`
because I read the wrong field name from the raw facts dict. The report field is
populated. My error, not a defect.)

---

## KI-05 — Registry/snapshot mismatch on AMD

**Status: OPEN, deliberate, and it is a real coverage gap.**

- Registry: 50 names. `AMD` present, `expect_applicable=True`,
  `expected_route="FCF_DCF"`.
- Cache: 50 `*_20261123.json` files = 49 tickers + `^TNX` (the risk-free series).
- `in registry, not in cache: ['AMD']`; `in cache, not in registry: ['^TNX']`.

The absence is **intentional and guarded**: `test_amd_snapshot_is_absent_...`
asserts the file does not exist so a future restore is recorded, and a companion
test asserts loading AMD raises `FrozenSnapshotMissError` rather than silently
fetching live data. That is correct behaviour.

But the snapshot is **recoverable**: `.agent_tmp/cache_backup/AMD_20261123.json`
exists, is schema v5, and carries a full payload (`ticker=AMD`, income/balance/
cashflow statements). So this is not a lost input — it is an input that was moved
aside during KI-01 cleanup and never restored, while the registry still expects
it.

Consequence: the audited report covers 49/50 names. Running `check_e_coverage`
over all 50 returns exactly one FAIL:

```
FAIL ('AMD', "reverse DCF expected but produced no status (silent skip); expected route='FCF_DCF'")
```

Classification: **data-coverage defect (MEDIUM)**. It cannot create a false
SOLVED (AMD is absent, not mis-solved), but it means a benchmark claiming "50
tickers" reports 49, and the guard test that would surface it is one of the five
skipped tests (A-01/A-02).

---

## KI-06 — Runner hardcodes a stale sibling checkout

**Status: OPEN, confirmed by clean-clone experiment.**

`benchmark/run_benchmark.py`:

```python
sys.path.insert(0, "/workspace/telegram-stock-valuation-engine")
RESULTS_DIR = "/workspace/telegram-stock-valuation-engine/benchmark/results"
```

Clean clone at `/tmp/t16_clone` (HEAD `ea917d5`):

1. `import benchmark` with that path inserted resolves to
   `/workspace/telegram-stock-valuation-engine/benchmark/__init__.py` — the
   **stale checkout at `1c1890e`**, not the clone.
2. Running `python benchmark/run_benchmark.py` from the clone **succeeded** and
   wrote `raw_facts.json` into the stale checkout's `benchmark/results/`
   (verified by fresh mtime), while `benchmark/results/` in the clone stayed
   absent.

So on any machine without that exact path the runner raises `ModuleNotFoundError`;
on this machine it silently executes a different, older revision of the code and
writes results outside the working tree. That is why no `raw_facts.json` exists
in the audited tree, which is why five whole-run tests skip (A-01), which is why
the AMD silent-skip is invisible (A-02). **KI-06 is the root cause of A-01/A-02.**

Cleanup: I removed the `raw_facts.json` I created during this experiment and
confirmed the stale checkout was returned to its prior state (only
`baseline_prefix.json`, `master_validation_report.json`, `shadow_nwc` remain).

---

## New finding raised during Phase 2

### T16-02 — MEDIUM — freeze is opt-in, so an unfrozen run silently uses live data

`UVE_SNAPSHOT_ID` / `UVE_FREEZE_CACHE` default to unset. Without them, `collect`
fetches live data (verified: GOOGL with no freeze returns `rd_status="Share Basis
Unverified"`, `beta_as_of=2026-12-04`; with freeze it returns
`DATA_QUALITY_WARNING`). An unfrozen run therefore produces different verdicts
from today's market data while looking identical in structure. It does not create
a false SOLVED (the unfrozen GOOGL path *blocks*), but it breaks reproducibility
and means "2662 passed" is only meaningful under the freeze environment. The
suites set the env vars themselves; ad-hoc `run_benchmark.py` invocations do not.
