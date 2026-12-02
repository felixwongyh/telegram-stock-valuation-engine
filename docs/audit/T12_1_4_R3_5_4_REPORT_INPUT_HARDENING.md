# T12.1.4R3.5.4 — Remaining Report-Input DoS & Validation-Contract Hardening

- **Parent commit:** `31b07d2` (T12.1.4R3.5.3) — independently audited **PASS**
- **Branch:** `fix/t12-1-4-r3-5-4-report-inputs`
- **Isolated worktree:** `/tmp/t1214r354`
- **Final HEAD:** *uncommitted working tree* (this report describes it)
- **R3.5.3 worktree `/tmp/t1214r353`:** untouched, still at `31b07d2`

No push, PR, or merge was performed.

---

## 0. Scope

R3.5.3 hardened the *rendering* of already-trusted fields. Its independent audit
then confirmed a class of defect that was still open: several **report inputs**
were read through caller-controlled protocols, so a single malformed object
could abort the whole report — or, worse, forge a figure the reader would take
as a valuation.

The audit named four such inputs (C, D, E, F). Investigating them surfaced two
more with the identical defect class, which this round also closes.

---

## 1. Findings

| ID | Input | Defect | Severity |
| --- | --- | --- | --- |
| **C** | `breakdown` | truthiness gate ran caller `__bool__` **3×**; `r.breakdown.get(...)` reached **unguarded** | whole-report DoS |
| **D** | `value_per_share` | `(pps - price) / price` ran caller `__sub__`; a lying `__float__` **fabricated a target price** | forged valuation |
| **E** | `operating_scenarios`, `coe_sensitivity`, `op_sensitivity`, `combined_scenario` | `if <kwarg>:` — a raising `__bool__` silently deleted the section | silent suppression |
| **F** | `_as_iso_date` | called `getattr(v, "isoformat")` then `iso()` on an unvalidated input | caller-code execution |
| **S** | `scenarios` *(found this round)* | `__bool__` gate on the mapping; `__sub__` on each entry's `value_per_share` | whole-report DoS |
| **M** | `monte_carlo` *(found this round)* | `n_simulations > 0` ran caller `__gt__`; `percentiles.items()` ran caller `.items()` | whole-report DoS |

`S` and `M` were **not** in the audit brief. They were found by asking the same
question of the remaining inputs rather than stopping at the named list.

---

## 2. Reproduction on `31b07d2` (pre-fix)

Every hostile case was driven through the **public** `build_report(...)`
interface. A method-invocation counter records every dunder the renderer
reaches.

```
-- scenarios[*].value_per_share hostile --
  float_bomb ABORT dunder={'sub': 1} -> RuntimeError: VPS.__sub__
  sub_bomb   ABORT dunder={'sub': 1} -> RuntimeError: VPS.__sub__

-- scenarios as hostile mapping --
  map_bomb   ABORT dunder={'bool': 1} -> RuntimeError: MAP.__bool__

-- monte_carlo hostile attributes --
  n_simulations      ABORT dunder={'gt': 1}   -> RuntimeError: BOMB.__gt__
  percentiles        ABORT dunder={}          -> AttributeError: no attribute 'items'
```

`D` reproduced the worst outcome — a **fabricated target price**:

| Case | Baseline result |
| --- | --- |
| `__float__` raising | report aborts |
| **lying `__float__` → 999999** | **renders `$999,999.00` as the model's value** |
| reentrant `__float__` | report aborts |
| mutating `__float__` | mutation leaks into the rendered report |

---

## 3. Fixes

### 3.1 One read boundary per input

Each input is copied **once**, at the top of `build_report`, into a plain
structure. Nothing downstream ever touches the caller object again.

| Helper | Applies to | Policy |
| --- | --- | --- |
| `_safe_result_view` / `_ResultView` | each model result | `value_per_share` → `_exact_float_or_none`; `breakdown` → `_safe_breakdown`; `notes` → `_safe_notes` |
| `_safe_breakdown` | `breakdown` | whitelist of 13 render-relevant keys; unsupported value → `None` |
| `_sanitize_member` | cloned audit dataclass fields | exact scalar/container, **type-preserving** |
| `_clone_audit` | `WaccBreakdown`, `TerminalGrowthRange`, `ScenarioValuation`, `MonteCarloResult` | `type(obj) is cls` required; `__dict__` moved without executing a method |
| `_safe_scenario_map` | `scenarios` + the four optional kwargs | exact `dict` of trusted dataclasses, else section omitted |
| `_safe_monte_carlo` | `monte_carlo` | `_clone_audit` with a shape-aware per-field sanitizer |
| `_exact_float_or_none` | every numeric sink | exact `int`/`float`, finite, `bool` excluded; never calls `__float__` |

`_exact_float_or_none` already existed in the module; the numeric gate reuses it
rather than adding a second, identical helper.

### 3.2 Type preservation is load-bearing

The first implementation coerced whitelisted breakdown scalars to `float`. Byte
comparison against the R3.5.3 snapshot caught the regression immediately:
`peer_sample_size` is an `int` and rendered `n=5.0` instead of `n=5`.
`_sanitize_member` therefore preserves the exact type and only rejects
non-finite floats.

This is why the byte-identity check (§5.3) exists: no test would have caught a
cosmetic `5` → `5.0` drift.

### 3.3 `MonteCarloResult.percentiles` is `Dict[int, float]`

A generic str-key-only mapping copy would have silently dropped **every**
percentile. `_sanitize_mc_member` preserves `int` keys for that field only.
`_clone_audit` takes an optional per-field sanitizer so the clone loop is not
duplicated.

### 3.4 Date contract (`_as_iso_date`)

Accepted inputs are exactly the three types measured in production:
`None`, exact `str`, exact `date`/`datetime`. Anything else — including a
date-like duck type with its own `isoformat` — yields `None` **without touching
an attribute on it**. `None` renders as "unavailable" and is skipped by the
date-gap check, so a rejected date is never treated as current.

`str` subclasses are rejected rather than sliced (`v[:10]` would dispatch a
caller `__getitem__`).

---

## 4. Regression tests — `tests/test_t12_1_4_r3_5_4_report_inputs.py`

**63 tests.** Every hostile case asserts a **zero** caller-method count, so a
future refactor cannot silently resume calling caller code.

| Class | Covers |
| --- | --- |
| `TestBreakdownInputBoundary` | C |
| `TestValuePerShareInputBoundary` | D |
| `TestOptionalScenarioKwargBoundary` | E |
| `TestScenariosAndMonteCarloInputBoundary` | S, M |
| `TestIsoDateValidationContract` | F |
| `TestNumericFormatterContract` | numeric sinks |
| `TestSectionIsolation` | one bad member must not suppress unrelated sections |

Each finding also has **positive controls** (valid float / int / date / string /
`MonteCarloResult` still renders), so the boundary cannot be "fixed" by
dropping legitimate data.

---

## 5. Verification

### 5.1 Load-bearing proof (baseline run)

The same test file was run against a pristine `31b07d2` extraction:

| Result | Count |
| --- | --- |
| **FAILED** (attack tests) | **44** |
| passed (controls only) | 19 |

Every one of the 44 failures is an attack test; every passing test is a
positive control (valid-input rendering, approved date types, non-finite → N/A,
determinism). No attack test passes on the unfixed tree.

### 5.2 Per-fix mutation harness — 10/10 killed

Each fix was reverted **individually** in a throwaway copy, and the
corresponding tests were re-run. A fix whose removal is invisible to the tests
is not load-bearing.

| Mutant | Result |
| --- | --- |
| M1 numeric gate calls `__float__` | KILLED (5 failed) |
| M2 numeric gate accepts `bool` | KILLED (5 failed) |
| M3 breakdown boundary disabled | KILLED (8 failed) |
| M4 breakdown snapshot truth-tests caller | KILLED (7 failed) |
| M5 `value_per_share` boundary disabled | KILLED (1 failed) |
| M6 optional kwarg gate reverts to truthiness | KILLED (1 failed) |
| M7 scenarios mapping boundary disabled | KILLED (2 failed) |
| M8 `monte_carlo` boundary disabled | KILLED (1 failed) |
| M9 `_as_iso_date` calls `isoformat` | KILLED (3 failed) |
| M10 `_as_iso_date` accepts `str` subclass | KILLED (1 failed) |

M5 and M8 initially **survived**, because defence-in-depth masked them: a
hostile `value_per_share` also makes `is_formal_evidence()` fail closed, and the
downstream numeric gate also rejects a hostile `n_simulations`. Two direct
boundary-contract tests were added so each layer is proven on its own rather
than relying on a second layer.

### 5.3 Output identity

| Check | Result |
| --- | --- |
| Full suite | **2459 passed, 7 skipped** |
| Golden fingerprint | `5607ca17…38def8` — **unchanged** from R3.5.3 |
| 18-ticker basket, byte comparison vs R3.5.3 snapshot | **18/18 identical** except wall-clock `抓取时间` |
| pyflakes (`dashboard.py`, `model_agreement.py`, new test) | clean |

The byte comparison was re-run after every edit, including the final
deduplication refactor.

---

## 6. What this round does *not* change

- No valuation math, no thresholds, no section ordering.
- `is_success` / `is_formal_evidence` are delegated unchanged — they are the
  T12.1.4R authorization boundary, not a formatting concern.
- `_exact_float_or_none` was **not** modified; the new code reuses it.
- The rendered report is byte-identical, so no downstream consumer sees a
  change.

---

## 7. Residual observations (not defects)

1. **`monte_carlo` is only reachable as a clone.** `_safe_monte_carlo` returns
   `None` for anything that is not the exact `MonteCarloResult`, and the data
   section then renders exactly as `monte_carlo=None`. This is fail-closed and
   matches the existing "no Monte Carlo block" state.
2. **`_safe_scenario_map` returns `None` for an empty result.** The caller
   treats that as "section omitted", identical to the previous `if <kwarg>:`
   behaviour on a legitimately empty mapping.
3. **Defence in depth is intentional.** Several hostile inputs are now caught by
   two independent layers (view + formatter). §5.2 proves each layer
   independently so neither can rot unnoticed.

---

## 8. Files changed

| File | Change |
| --- | --- |
| `reporting/dashboard.py` | new read-boundary helpers; `build_report` wiring; `monte_carlo` render site made `None`-safe; unguarded `.get()` removed |
| `analysis/model_agreement.py` | `_as_iso_date` strict type contract |
| `tests/test_t12_1_4_r3_5_4_report_inputs.py` | **new** — 63 regression tests |

---

## 9. Handoff for independent audit

Suggested checks:

1. Run `tests/test_t12_1_4_r3_5_4_report_inputs.py` on `31b07d2` — expect
   **44 failures, all attack tests, 19 controls passing**.
2. Re-run the mutation harness (`/tmp/t1214r354audit/mutation_harness.py`) —
   expect **10/10 killed**.
3. Verify byte identity of the 18-ticker basket against the R3.5.3 snapshot;
   only `抓取时间` may differ.
4. Confirm `peer_sample_size` renders `n=5` (the type-preservation regression).
5. Attempt to reach any caller protocol through `scenarios`, `monte_carlo`,
   `breakdown`, `value_per_share`, the four optional kwargs, or
   `data.market.as_of`.
