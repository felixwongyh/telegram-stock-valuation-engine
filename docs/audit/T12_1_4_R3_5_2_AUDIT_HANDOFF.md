# Audit Handoff — T12.1.4R3.5.2

**Audience:** independent auditor.
**Scope:** verify that F-1, F-2, F-3, F-4 (and the sibling `gap` defect found
while verifying F-3) are correctly and completely fixed, with no regression and
no weakening of the existing contracts.
**Claimed status:** implementation complete, self-verified. **No security PASS is
claimed by the implementer.**

---

## 1. Where to look

| Item | Location |
| --- | --- |
| Parent commit | `a29b1bc` (R3.5.1) |
| Base of the R3.5.1 audit | `df6ebb1` (R3.5) |
| Branch | `fix/t12-1-4-r3-5-2-report-boundary` |
| Worktree | `/workspace/t1214r352` |
| R3.5.1 worktree (untouched) | `/workspace/t1214r351` @ `a29b1bc`, clean |
| Implementation report | `docs/audit/T12_1_4_R3_5_2_DASHBOARD_REPORT_BOUNDARY_HARDENING.md` |
| New tests | `tests/test_t12_1_4_r3_5_2_report_boundary.py` |

Changed production files:

- `reporting/dashboard.py`
- `models/base.py`
- `analysis/model_agreement.py`

---

## 2. Suggested verification order

1. **Reproduce on the parent.** Check out `a29b1bc` in a scratch worktree and run
   the four probes in §3. Confirm each finding is real *before* looking at the
   fix — this guards against a fix that "passes" against a mis-stated defect.
2. **Apply the change set and re-run.** All four must be neutralized, and the
   positive controls in §4 must be unchanged.
3. **Attack the normalization layer itself.** It is the new trust boundary and
   therefore the highest-value target. §5 lists the specific assumptions to
   break.
4. **Re-derive the guard's coverage.** §6 lists the two expressions the R3.5.1
   guard missed; confirm the new guard catches them and does not merely pass
   because the code changed.
5. **Confirm no regression** using the numbers in §7.

---

## 3. The findings and how to reproduce

### F-3 — hostile comparison in the public `implied` input

```python
class Hostile:
    def __hash__(self): return hash(SolverStatus.INFEASIBLE.value)
    def __eq__(self, other): return True
```

Set this as `implied.implied_operating_margin_status` on a real
`ImpliedExpectations`, pass it to `build_report(implied=...)`, render. On
`a29b1bc` the report contains `不可解（约束区间为空）` even though no solve was
infeasible. With `__hash__` raising, the whole report aborts.

### F-1 — `_status_label` reads `.value` before validating the type

A class whose `.value` property raises, passed as a result status. On `a29b1bc`
the property executes during classification.

### F-2 — a failed result renders as `Solved`

A result with `is_success() is False` whose `status` is the string `"Solved"`.
On `a29b1bc` the valuation line reads `• **DCF-X:** Solved`.

### F-4 — the basis audit can be laundered

`share_count.basis` set to an object whose `__ne__` returns `False`. On
`a29b1bc` the audit row's `basis_expected` flips from `False` to `True`.

### `gap` sibling (found during this round)

`gap.growth_band_verdict` set to an object with a raising `__hash__`. On the
pre-fix tree the report aborts.

---

## 4. Positive controls that must NOT change

- Genuine `SolverStatus.INFEASIBLE` still renders `不可解（约束区间为空）`.
- Genuine `SolverStatus.APPROXIMATE` still renders `_(近似)_`.
- Genuine `NO_SOLUTION_IN_RANGE` / `MULTIPLE_ROOTS` / `NON_MONOTONIC` /
  `FLAT_OBJECTIVE` / `INSUFFICIENT_DATA` keep their existing labels.
- An absent (``None``) driver status still emits no driver line.
- A genuine `"ttm"` basis is still `basis_expected=True`; a genuine `"market"`
  basis is still `False`.
- A genuine growth-band verdict still renders its label and caution text.
- `is_success()` and `is_formal_evidence()` semantics are untouched.

---

## 5. Where the new boundary is most likely to be wrong

Please attack these specifically:

1. **`_safe_mapping` depth limit (4).** A legitimate structure deeper than 4
   would be silently truncated. Check whether any real field nests deeper.
2. **`_safe_notes` drops non-`str` members.** A legitimate note that is a `str`
   subclass, or a non-string note type produced by some model, is dropped. Check
   whether any producer emits such notes.
3. **`bool` exclusion from the numeric path.** `_exact_float_or_none` rejects
   `bool` so a `True` cannot render as `100%`. Confirm no field legitimately
   carries a `bool` that was previously rendered as a number.
4. **`_normalize_driver_status` maps unapproved-present → `状态不可用`.** Confirm
   this cannot mask a real problem: an upstream producer that starts emitting a
   new approved-looking status would silently degrade rather than fail loudly.
5. **Exact-type checks are deliberately strict.** A `str` subclass that is
   otherwise well-behaved (e.g. from a serializer) is rejected. Check whether any
   real path produces `str` subclasses or `float` subclasses (e.g. `numpy`
   scalars) — **this is the highest-risk item**: if any legitimate producer
   yields `numpy.float64` or similar, the value would now be dropped where it
   previously rendered.
6. **`gap` normalization drops `implied_revenue_cagr_is_bound` and
   `fcf_gap_vs_history`.** Confirm `_gap_section` never needed them.

---

## 6. Static guard coverage

The R3.5.1 guard matched only a bare `SolverStatus.X` node. Confirm the new guard
catches:

- `st == SolverStatus.APPROXIMATE.value` (the exact F-3 expression);
- `st in unsolved_labels` where `st` is caller-supplied.

And confirm it does **not** flag:

- `_status_text in unsolved_labels` (post-normalization, safe);
- `name in _EXCLUDED_FROM_MEDIAN` (internal model names);
- `id(value) in _path` (internal identity set).

The guard's exemptions are an explicit allow-list (`NORMALIZED_NAMES`), so a new
status variable cannot silently inherit the exemption. Please check whether a
new status variable could nonetheless slip through the *membership* form by
being named something other than `status`/`*_status`.

---

## 7. Regression numbers to confirm

| Check | Expected |
| --- | --- |
| Full suite | 2348 passed, 7 skipped |
| Security corpus (`tests/test_t12_*.py`) | 474 passed, 0 skipped |
| Randomized seeds 1/2/3 | 2348 passed, 7 skipped each |
| Golden fingerprint | `09835c38fcc9d87ca5114ed2bbb7fdfb64549b85895dee02fabd5b5fecb44a6a` |
| Basket | 18 tickers / 112 results, 0 type violations, 0 unintended formal rejections, golden identical |
| pyflakes | clean on all four changed/added files |
| Skips | the same 7 as baseline, same reasons — no new skip |

**Environment caveat:** a fresh `git worktree` needs `.cache/yahoo_finance/`
(≈11 MB, gitignored). Without it you will see 16 failures / 4 errors that are
**not** caused by this change and are pre-existing on `df6ebb1`.

---

## 8. Known gaps in this round

- `risk`, `sensitivity_wacc_tg` and `agreement` were **not** probed for the same
  F-3-class defect. They should be treated as unverified, not safe.
- The fixes normalize (drop to a neutral placeholder) rather than reject. A
  malformed upstream producer degrades silently.
- `_safe_mapping` is depth-bounded and `_safe_notes` filters by exact type, so a
  legitimate but unusual producer could lose data (§5).

The implementer does not assert these are the only remaining issues.
