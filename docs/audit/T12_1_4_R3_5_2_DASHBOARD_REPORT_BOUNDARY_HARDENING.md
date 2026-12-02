# T12.1.4R3.5.2 — Dashboard & Report Input Boundary Hardening

- **Parent commit:** `a29b1bc` (T12.1.4R3.5.1) — verified to be exactly the audited implementation
- **Parent of parent:** `df6ebb1` (R3.5)
- **Final HEAD:** *uncommitted working tree* on `fix/t12-1-4-r3-5-2-report-boundary`
- **Isolated worktree:** `/workspace/t1214r352`
- **R3.5.1 worktree `/workspace/t1214r351`:** untouched, still clean at `a29b1bc`

No commit, push, PR, or merge was performed.

---

## 1. Worktree isolation

```
git worktree add /workspace/t1214r352 -b fix/t12-1-4-r3-5-2-report-boundary a29b1bc
```

`/workspace/t1214r351` remained at `a29b1bc` with a clean tree throughout. All
mutation checks were run against a throwaway copy at `/tmp/mut352`; the
production worktree never held an unsafe expression.

---

## 2. Baseline (Phase 0)

| Measurement | Value |
| --- | --- |
| Full suite | **2319 passed, 7 skipped** |
| Security corpus (`tests/test_t12_*.py`) | **445 passed, 0 skipped** |
| Golden fingerprint | `09835c38fcc9d87ca5114ed2bbb7fdfb64549b85895dee02fabd5b5fecb44a6a` |
| 18-ticker basket | 18 tickers / 112 results, 0 type violations, 0 unintended formal rejections, golden identical |

### 2.1 The `UVE_FREEZE_CACHE` environment note

A fresh `git worktree` checkout initially showed **16 failed, 4 errors**. This
is **not** a code difference: `.cache/yahoo_finance/` (≈11 MB, 176 files) is
gitignored and therefore not carried into a new worktree. Copying it in restored
the baseline exactly (2319/7). The auditor's 17 pristine-checkout failures are
the same root cause and are **pre-existing on `df6ebb1`**. No test was skipped
and no Golden fixture was touched to work around it.

### 2.2 Reproduction of F-1 … F-4 on `a29b1bc`

All four were reproduced through the **real public interface**, not by calling
private helpers.

**F-3** — `build_report(implied=...)`, 15 hostile status flavours:

| Case | Baseline result |
| --- | --- |
| `__hash__` colliding + `__eq__`→True | report renders, **forged `不可解（约束区间为空）`**, `eq`/`hash` called |
| reentrant `__eq__` | same forged label, 4 `__eq__` calls |
| `__hash__` raising | **report aborts** — `RuntimeError: hash blocked` |
| `__eq__` raising | **report aborts** — `RuntimeError: eq blocked` |
| value-present + hostile `__eq__` | 1 attacker `__eq__` call on the `APPROXIMATE` test |

**F-1** — `_status_label` on a class whose `.value` property raises:
`value` property called once, `name` property called once, side effect executed.
A reentrant `.value` returned `"Solved"` and was accepted as the label.

**F-2** — a result with `is_success() is False` rendered `• **DCF-X:** Solved`
because the non-success branch fell back to the raw status text.

**F-4** — `share_count.basis` with a hostile `__ne__`→False turned the audit row
`basis_expected` from `false` (honest `"market"` vs expected `"ttm"`) to **`true`**,
with 1 attacker `__ne__` call. A raising `__ne__` aborted `analyze()` entirely.

**Provenance:** F-3 and F-4 exist on **both** `df6ebb1` and `a29b1bc`
(pre-existing). F-1 and F-2 were introduced/left by R3.5.1's own display
hardening.

---

## 3. Root causes

| Finding | Root cause |
| --- | --- |
| **F-3** | `_implied_section` read fields straight off the caller object. `st == SolverStatus.APPROXIMATE.value` ran the caller's `__eq__`; `st in unsolved_labels` hashed the caller's object. A hostile `__hash__`/`__eq__` therefore either aborted the report or made any label match. |
| **F-1** | `_status_label` did `getattr(status, "value", None)` *before* checking the type, so a hostile property executed during classification. |
| **F-2** | The `else` (non-success) branch used `_MODEL_STATUS_LABELS.get(text, text)`; a status text of `"Solved"` was not in the map, so the raw text `"Solved"` was printed. |
| **F-4** | `_basis == _exp` compared caller-supplied `basis` with a plain `==`, invoking its `__ne__`/`__eq__`; the raw object was also stored in the audit row and later formatted. |

---

## 4. Safe normalization design (F-3)

`reporting/dashboard.py` gains a normalization layer applied **before** any
classification:

- `_exact_str_or_none` / `_exact_float_or_none` / `_exact_bool_or_none` —
  `type(x) is str` etc., never `isinstance`. A `str` subclass that overrides
  `__eq__`/`__hash__` is unapproved input. `bool` is excluded from the numeric
  path (it is an `int` subclass and would render as a bogus 100%).
- `_safe_notes` — copies only exact-`str` members out of an untrusted sequence;
  a note object with a hostile `__str__` is dropped, never formatted.
- `_safe_mapping` — copies a nested mapping into plain `dict`/`list`/scalars,
  requiring exact-`str` keys (so no caller object is hashed) and depth-bounded.
- `_normalize_driver_status` — accepts only an exact `SolverStatus` member
  (identity-checked against the enum) or an exact built-in `str` already in
  `_APPROVED_STATUS_TEXTS`. Absent (`None`) stays `None`; anything present but
  unapproved maps to the neutral `状态不可用`.
- `_normalize_implied` — reads every field once through a guarded `getattr`,
  applies the filters above, and returns a **plain dict**. `_implied_section`
  and `_fcf_cagr_line` now consume only that dict, so the caller's object is
  never read again.

`_APPROVED_STATUS_TEXTS` is built once from `SolverStatus`, so every later
membership test is a plain `str`-vs-`str` dict hit against an internal constant.

### 4.1 Report integrity

- A hostile status can no longer produce `不可解（约束区间为空）`: only a real
  `SolverStatus.INFEASIBLE` value maps to that label.
- An unreadable status yields `状态不可用` (or omits the driver line when the
  status is genuinely absent), and every other section still renders.
- Verified on 15 hostile cases: **0 report aborts, 0 forged labels, 0 attacker
  dunder calls**, and all unrelated sections intact.
- A wider probe set *every* implied field to a hostile object (25 fields), plus a
  whole-object hostile `__getattribute__`, hostile `solver_meta`, hostile nested
  bound mapping, and hostile notes: **no abort, zero `__eq__`/`__ne__`/
  `__hash__`/`__str__`/`__repr__`/`__float__`/`__iter__` calls.**

### 4.2 Before / after (public API)

| Input | Before | After |
| --- | --- | --- |
| `__hash__` raising | `RuntimeError` — whole report lost | renders; driver shows `状态不可用` |
| `__eq__`→True, colliding hash | forged `不可解（约束区间为空）` | `状态不可用` |
| genuine `INFEASIBLE` | `不可解（约束区间为空）` | unchanged |
| genuine `APPROXIMATE` | `_(近似)_` | unchanged |
| absent status | no line | unchanged |

---

## 5. F-1 — `_status_label`

`models/base.py`:

- `_STATUS_LABELS_BY_IDENTITY = {id(m): m.value for m in SolverStatus}` — an
  approved member is mapped through an `int` key, so even its own `.value` is
  never fetched.
- Exact type is established first: `type(status) is SolverStatus`, then
  `type(status) is str`; anything else falls back to `type(status).__name__`,
  which reads no instance attribute and never formats the object.
- The old `getattr(status, "value")` / `getattr(status, "name")` reads are gone.

Verified: raising `.value`, raising `.name`, custom `__getattribute__`, custom
`__getattr__`, custom `__str__`/`__repr__`, and reentrant property access all
result in **0 invocations**, and approved labels are unchanged.

---

## 6. F-2 — display classification

In `_valuation_section`'s non-success branch, a status text that equals
`SolverStatus.SOLVED.value` or `SolverStatus.APPROXIMATE.value` is replaced with
`状态不可用` before rendering. That branch is only reached when `is_success()`
is `False`, so nothing there may present as a solve.

Verified across genuine `SOLVED` / `APPROXIMATE` / `NO_SOLUTION_IN_RANGE` /
`INFEASIBLE` / `INSUFFICIENT_DATA`, a lying object with `value="Solved"`, a
`str` subclass claiming equality, a plain `"Solved"` string, `None`, and a bare
`object()`. No failure status renders as Solved; genuine labels are unchanged.
Display classification still does not touch formal eligibility — `is_success()`
and `is_formal_evidence()` are untouched.

---

## 7. F-4 — basis audit comparison

`analysis/model_agreement.py`: `_basis_text = _basis if type(_basis) is str else
None`, and the comparison uses `_basis_text` only. An unapproved value is
reported as `unknown` and `basis_expected=False` — never silently equivalent.
The audit row stores the sanitized text, so no caller object reaches the
renderer.

Verified: genuine `"ttm"` → expected `true`; genuine `"market"` → `false`;
hostile `__eq__`/`__ne__` → `false` with **0** dunder calls; raising comparison →
`false` with no abort. Consensus, median, and weights are untouched (the hostile
object was already rejected by the type policy).

---

### 7.1 Sibling defect found and fixed: the `gap` public input

While verifying the F-3 fix I probed the *other* public `build_report` object
argument, `gap`, and found the same defect class live in `_gap_section`:

- `_GROWTH_BAND_VERDICT_LABELS.get(gap.growth_band_verdict, ...)` hashed and
  compared the caller's object;
- `{_bval:.0%}` interpolated a caller-supplied `.value` into a format spec.

Reproduced on the pre-fix tree: a `growth_band_verdict` with a **raising
`__hash__` aborted the entire report** (`RuntimeError: hash blocked`), and a
benign-looking hostile object triggered 1 `__hash__` call.

This is the same finding class as F-3, in the same function family, reached
through the same public entry point, so it was fixed in this round rather than
deferred. `_normalize_gap` now applies the same exact-type filters, and
`_gap_section` consumes only the resulting dict. Verified after the fix: hostile
verdict → 0 `hash`/`eq`/`ne` calls, no abort; raising verdict → no abort; a
non-numeric bound `value` no longer reaches `:.0%`; genuine verdicts render
unchanged.

## 8. Static guard (Phase 5)

`tests/test_t12_1_4_r3_5_2_report_boundary.py::TestStaticGuardStatusComparisons`
is an AST guard over `dashboard.py`, `model_agreement.py`, `base.py`. It differs
from the R3.5.1 guard in two ways the audit asked for:

1. it matches `<Enum>.<MEMBER>.value`, not just a bare `<Enum>.<MEMBER>` — the
   exact F-3 expression the old guard missed;
2. membership is flagged when a **status-named** value is tested against a
   non-literal container, so `st in unsolved_labels` is caught while internal
   lookups (`name in _EXCLUDED_FROM_MEDIAN`, `id(value) in _path`) are not.

`NORMALIZED_NAMES` (`_st_text`, `_status_text`, `_basis_text`, `_exp`) is an
explicit allow-list so the post-normalization comparisons are recognised as the
fix, and a new status variable cannot silently inherit the exemption.

### 8.1 Mutation-check evidence

Each fix was reverted in the isolated copy `/tmp/mut352`:

| Reverted | Tests that fail |
| --- | --- |
| F-3 expressions restored (`st == …value`, `st in unsolved_labels`) | static guard (`dashboard.py` hits **1483, 1493**), `test_hostile_hash_and_eq_cannot_abort_or_forge`, `test_raising_hash_cannot_abort_report` |
| F-1 pre-validation `.value` read restored | `test_no_property_or_dunder_executes` |
| F-2 fallback restored | `test_raw_solved_text_on_failed_result_is_neutralized[Solved]`, `[Approximate]` |
| F-4 raw comparison restored | `test_hostile_eq_ne_cannot_launder_the_row`, `test_raising_comparison_does_not_abort_analysis` |

The unsafe mutation was never left in the production worktree.

---

## 9. New test coverage

`tests/test_t12_1_4_r3_5_2_report_boundary.py` — **29 tests**:

- `TestStaticGuardStatusComparisons` (6) — real modules plus non-vacuity and
  no-false-positive fixtures.
- `TestImpliedReportBoundary` (9) — hostile hash/eq, raising, unsupported
  values, absent status, and two positive controls.
- `TestGapReportBoundary` (4) — the sibling `gap` input: hostile verdict,
  raising verdict, non-numeric bound value, genuine verdict.
- `TestStatusLabelIsInert` (3) — approved labels, no dunder execution,
  `str`-subclass.
- `TestDisplayClassification` (4) — parametrized raw-solved text, lying object,
  genuine failure.
- `TestBasisAuditComparison` (4) — genuine match, genuine mismatch, hostile
  laundering, raising comparison.

All exercise the real `build_report` / `_valuation_section` /
`ModelAgreementAnalyzer` paths, not helper-only units.

---

## 10. Historical regression

| Corpus | Result |
| --- | --- |
| R3.5 identity-only (`test_t12_1_4_r3_5_identity_only_types.py`) | pass |
| R3.5.1 R-1 / R-2 (`test_t12_1_4_r3_5_1_identity_api.py`) | pass |
| `_IdentityTypes` operations / serializer registry | pass |
| N-1 forged float, N-2 forged ShareCount, N-3 DCF TV weight, N-4 registry mutation | pass |
| F-A/B/C, copy + owner-binding, payload mutation, consumer boundary | pass |
| Named identity/authorization suites (5 files) | **242 passed** |
| Status consumers (reverse_dcf, model_agreement, report_status, false_solved) | **114 passed** |

---

## 11. Full suite

| Run | Result |
| --- | --- |
| Full suite | **2348 passed, 7 skipped** (baseline 2319 + 29 new) |
| Security corpus | **474 passed, 0 skipped** (445 historical + 29 new) |
| Randomized seeds 1, 2, 3 | **2348 passed, 7 skipped** each |

The 7 skips are **identical to baseline**, with the same reasons:

```
test_bank_ebitda_suppression.py:134            no frozen AMD snapshot
test_benchmark_coverage.py:65/77/93            no captured facts
test_determinism_contract.py:79                no recorded full-run facts
test_growth_direction.py:64                    criterion declined this point
test_reverse_dcf_two_layer_band.py:139         fixture does not bracket a root
```

No skip was added, and no assertion was weakened.

---

## 12. Basket and golden

| Target | Value |
| --- | --- |
| Golden fingerprint | `09835c38fcc9d87ca5114ed2bbb7fdfb64549b85895dee02fabd5b5fecb44a6a` — **unchanged** |
| Golden bytes | unchanged |
| Basket | 18 tickers / 112 results |
| Type-policy violations | 0 |
| Unintended formal-evidence rejections | 0 |
| Over-rejections | 0 |
| Report crashes from malformed implied values | 0 |
| Forged report labels | 0 |
| pyflakes | clean on all four changed/added files |

---

### 12.1 Byte-level output equivalence (all 18 tickers)

The golden fingerprint is a coarse check. To prove the normalization layer did
not change any *rendered* output, all 18 basket reports were rendered on the
parent commit (`a29b1bc`, copied to `/tmp/base352`) and on the patched tree, then
compared.

**Result: 18/18 byte-identical after normalizing only the generation timestamp
line.** The raw hashes differ solely because the report header embeds the
generation time.

This also settles the one real-data concern: the basket contains a `complex`
value (`NU`, `gap.base_forecast_fcf_cagr`). The strict `float` check drops it, but
the pre-existing `_fmt_pct` already rendered `complex` as `N/A`, so the output is
unchanged. No data is hidden that was previously shown.

## 13. Changed files

| File | Change |
| --- | --- |
| `reporting/dashboard.py` | normalization layer; `_implied_section` and `_fcf_cagr_line` consume a trusted dict; F-2 display gate |
| `models/base.py` | `_status_label` identity map and exact-type-first classification |
| `analysis/model_agreement.py` | exact-type basis classification; sanitized audit row |
| `tests/test_t12_1_4_r3_5_2_report_boundary.py` | new — 25 tests |

---

## 14. Remaining limitations

1. **`risk`, `sensitivity_wacc_tg` and `agreement` are still raw.** `gap` was
   found exploitable and fixed (see §7.1). The remaining public `build_report`
   arguments were **not** probed for this class of defect in this round, so they
   must be treated as unverified, not as safe. `_sensitivity_section` and the
   risk section read their argument's attributes directly. This is the most
   likely place for a residual F-3-class defect and should be probed first in the
   next iteration.
2. **Normalization is copy-based, not validating.** An unapproved value is
   dropped to a neutral placeholder rather than rejected with an error. That is
   deliberate (a report must still render), but it means a malformed upstream
   producer degrades silently to `状态不可用` instead of failing loudly.
3. **`_safe_mapping` is depth-bounded at 4.** Deeper legitimate structures would
   be truncated; no current field nests that deep.
4. **Static guard is name-based for membership.** It recognises status-typed
   variables by name. A future status variable with an unrelated name would not
   be flagged for the membership form (the enum-`==` form is still caught by
   AST shape).
5. **F-3's forged label is fixed, but the deeper question — whether *any* report
   section should trust caller-supplied objects at all — is answered only for
   `implied`.**

This report does **not** declare a security PASS.
