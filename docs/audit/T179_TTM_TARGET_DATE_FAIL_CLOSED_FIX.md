# T179 — Fail-Closed TTM Balance-Sheet Target-Date Contract

**Verdict: FIXED.**

An unresolved valuation balance-sheet target date can no longer silently disable period validation or let
balance-sheet reconciliation proceed. The TTM target date is now resolved by a narrow contract
(`resolve_ttm_target_date`), and both the balance-sheet reconciler and the qualification builder fail closed when
it cannot be resolved.

Scope: target-date parsing + fail-closed guards only. No quarterly instant ingestion, no `balance_sheet:` producer,
no filing-eligibility/amendment policy, no change to `_select_debt`/T176 overlap, no change to T174 D&A, no change
to TTM numerical composition.

---

## 1. Baseline
- Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `336d7de27d6086a5efa2ddf9006747a931609d94`.
- Worktree: only pre-existing untracked audit docs (T161–T178); no tracked modifications.
- Protected hashes unchanged (`valuation_qualification.py` c3ed1aa0, `fcf_evidence_bundle.py` cf50fa75,
  `nwc_derivation.py` 2a36c253, `quarterly_fact_normalizer.py` 375cf515, `ttm_composer.py` 70865b50,
  `test_valuation_qualification.py` 1adc6f94).

## 2. Root cause
- The TTM period is a **label**, not a date: `FinancialStatement.period_end` is typed `str`
  (`data/models.py:17`) and the TTM value is built as `f"TTM({...})"` (`data/normalizer.py:229`, `:355`;
  `data/providers.py:1027` `"TTM"`, `:2728` `"TTM(approx from …)"`).
- `_parse_date` (`analysis/evidence_context_builder.py:786`) does `date.fromisoformat(str(value)[:10])` →
  `'TTM(2026-09-30)'[:10] = 'TTM(2026-09'` → `ValueError` → **None**.
- `reconcile_balance_sheet_for_context` (`:1154`) therefore set `period_end=None`, then called
  `select_mutually_exclusive_debt(sec_obs, period_end=None)` and `select_balance_sheet_observations(...,
  period_end=None)` — **no period filter**.
- `reconcile_metric` (`analysis/metric_reconciliation.py:543-554`) applies its period check only when both period
  ends are present, so `period_end=None` **skipped** period validation.
- In the builder, `CONTEXT_TTM_PERIOD_MISMATCH` compared the raw label string (`'TTM(2026-09-30)'`) against ISO
  context periods → always "mismatched" with a misleading reason (an unresolved label, not a real period mismatch).

## 3. Target-date contract implemented
New `resolve_ttm_target_date(value)` (`analysis/evidence_context_builder.py`, exported in `__all__`):
- Accepts: an exact `TTM(<YYYY-MM-DD>)` label, an exact ISO `YYYY-MM-DD` string, or a `date`/`datetime`.
- Rejects (returns `None`): `None`, empty/whitespace, `TTM()`, incomplete `TTM(2026-09)`, non-zero-padded
  `TTM(2026-9-30)`, impossible calendar dates (`TTM(2026-13-01)`, `TTM(2026-02-30)`), arbitrary text containing a
  date (`"as of 2026-09-30"`, `"TTM(2026-09-30) extra"`, `"TTM(approx from …)"`), non-strings.
- No fallback to "today", a filing date, or a fact date. Does not change `_parse_date` or TTM composition.
- Non-calendar fiscal ends are preserved exactly (`TTM(2026-09-26)` → `2026-09-26`).

## 4. Fail-closed behavior
- `reconcile_balance_sheet_for_context`: resolves `period_end` via the new contract; if `None`, it **returns a
  refusal report before any cash/debt selection** — a single `TOTAL_DEBT` row with
  `status=UNAVAILABLE`, `detail` beginning `TTM_TARGET_DATE_UNRESOLVED: …`. `MaterialMetricReport.ok` is `False`
  (a non-`RECONCILED` row is never verified). Debt selection is **not** called with `period_end=None`.
- `build_qualification_context`: resolves the TTM period; if unresolved → `REJECTED`
  (`CONTEXT_TTM_PERIOD_UNRESOLVED`); if resolved but absent from the context periods → `REJECTED`
  (`CONTEXT_TTM_PERIOD_MISMATCH`, unchanged exact-membership semantics).
- Downstream: a non-ok balance-sheet report propagates to qualification as unqualified/rejected, never qualified.

## 5. Before / after (live AAPL, read-only)
| | Before | After |
|---|---|---|
| `_parse_date('TTM(2026-09-30)')` | `None` | (unchanged) |
| `resolve_ttm_target_date('TTM(2026-09-30)')` | n/a | **`date(2026, 9, 30)`** |
| reconciler `period_end` | `None` (unscoped) | **`2026-09-30`** (scoped) |
| reconciler on resolvable target | proceeds with `period_end=None` | proceeds with `2026-09-30`; `ok=False` only because no SEC facts (`unresolved_refusal=False`) |
| reconciler on `TTM()` | proceeds (unsafe) | **refuses** `TTM_TARGET_DATE_UNRESOLVED` |

## 6. Five-day policy preserved
`select_annual_observation` / `reconcile_metric` / `select_mutually_exclusive_debt` /
`select_balance_sheet_observations` still use `slack_days=5`. Tests confirm `2026-09-26` (SEC fiscal) matches a
`2026-09-30` query within 5 days and `2026-09-20` (6 days) does not. The tolerance was neither removed nor widened,
and no fiscal-calendar mapping was invented.

## 7. Changed files and functions
- `analysis/evidence_context_builder.py`:
  - `import re`; module regexes `_TTM_LABEL_RE`, `_ISO_DATE_RE`; new `resolve_ttm_target_date`; `__all__` export.
  - `reconcile_balance_sheet_for_context`: resolve target date + fail-closed guard (no period-less selection).
  - `build_qualification_context`: TTM period resolution + `CONTEXT_TTM_PERIOD_UNRESOLVED` refusal.
- `tests/test_t179_ttm_target_date_contract.py` (new): 33 tests.

## 8. Regression tests
- T179 focused: **33 passed** (valid/invalid target dates; fail-closed; debt-selection-not-called; resolvable
  target reaches selection; 5-day slack preserved).
- Focused regression (T179, T174, T43/T176, T41, T47, T76, T104, `test_valuation_qualification.py`, T49, T37):
  **234 passed**.
- Full suite: top-level **3929 passed / 21 skipped**; stress **183 passed / 1 skipped**; audit
  **1673 passed / 3 skipped** → **5785 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## 9. T174 / T176 isolation
- T174 combined-vs-component D&A selector (`_select_depreciation_amortization`) is untouched; T174 tests pass.
- T176 debt concept overlap refusal (`select_mutually_exclusive_debt`) is untouched; T43/T176 tests pass.
- `_select_debt`, concept priorities, duration normalization, and TTM composition are unchanged.

## 10. Remaining blockers (out of T179 scope)
- **Filing-eligibility / amendment-supersession / cross-accession** policy not implemented (T178).
- **`balance_sheet:` fact producer** not implemented (no instant ingestion into the context).
- **Quarterly instant-fact ingestion** not implemented.
- **Period basis**: provider calendar ends (`2026-09-30`) vs SEC fiscal ends (`2026-09-26`); the reconciler's 5-day
  slack covers it, but the builder's exact-membership `CONTEXT_TTM_PERIOD_MISMATCH` still rejects the label-resolved
  `2026-09-30` against a `2026-09-26` context. Resolving that is a period-basis/filing-eligibility decision, not a
  target-date parsing defect, and was intentionally left out of scope.
- No production signer / SEC authenticity claim.

## 11. Repository integrity
No commit of pre-existing untracked audit docs. Only the two changed source/test files and the two T179 docs are
committed. No merge/PR/deploy/signing.

**No SOLVED. No QUALIFIED. This does not establish SEC authenticity or production readiness.**
