# T180 — Close Missing TTM Target-Date Bypass in Qualification Context

**Verdict: FIXED.**

The T179 guard in `_validate_context` was `if ttm is not None and ttm_period_raw is not None:`, so a present
TTM object with `period_end=None` (or empty) skipped the target-date check entirely. T180 makes a present TTM
with a missing/unresolvable `period_end` reject with `CONTEXT_TTM_PERIOD_UNRESOLVED`, and resolves the TTM
label in the share-period check so valid `TTM(...)` labels compare as dates (and unresolved labels fall through
to the explicit refusal).

Scope: the missing/unresolved TTM target-date bypass only. No filing eligibility, amendment policy,
cross-accession selection, instant ingestion, `balance_sheet:` producer, `_select_debt`/T176, T174 D&A, TTM
composition, duration normalization, or five-day policy changes. Provider-vs-SEC period-basis resolution remains
a separate task.

---

## 1. Baseline
- Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `ff65a65210d924ca54d7804c0905b921a4938c8d` (T179).
- Worktree: only pre-existing untracked audit docs (T161–T179); no tracked modifications.
- Protected hashes unchanged (`valuation_qualification.py` c3ed1aa0, `fcf_evidence_bundle.py` cf50fa75,
  `nwc_derivation.py` 2a36c253, `quarterly_fact_normalizer.py` 375cf515, `ttm_composer.py` 70865b50,
  `test_valuation_qualification.py` 1adc6f94).

## 2. Reproduced bypass
In `analysis/evidence_context_builder.py::_validate_context` (T179 state):
```python
ttm = getattr(data, "ttm", None)
ttm_period_raw = getattr(ttm, "period_end", None) if ttm is not None else None
if ttm is not None and ttm_period_raw is not None:   # <-- skips when period_end is None
    ...
```
When `ttm` exists but `period_end is None` (or `""`), `ttm_period_raw is None` → the whole branch is skipped →
no `CONTEXT_TTM_PERIOD_UNRESOLVED`. The target-date check was bypassed for the exact case it was meant to cover.

## 3. Contract: is TTM mandatory?
Yes — but `ttm is None` (absent) is **already** fail-closed earlier: `_validate_context` calls
`currency_consistency(data, context)`, which returns `TTM_CURRENCY_MISSING` when `ttm is None or ttm_currency is
None` → `REJECTED` (`CURRENCY:TTM_CURRENCY_MISSING`). So "missing TTM object" and "missing period_end" are
**not** interchangeable: the former is caught by currency consistency; the latter (TTM present, no date) was
the gap. T180 fixes the latter without disturbing the former.

## 4. Exact guard (narrowest)
`_validate_context` TTM block:
```python
ttm = getattr(data, "ttm", None)
if ttm is not None:
    ttm_date = resolve_ttm_target_date(getattr(ttm, "period_end", None))
    if ttm_date is None:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_TTM_PERIOD_UNRESOLVED",))
    if context_periods and ttm_date.isoformat() not in context_periods:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_TTM_PERIOD_MISMATCH",))
```
Now any present TTM is resolved; `None`/`""`/malformed → `CONTEXT_TTM_PERIOD_UNRESOLVED`. No fallback.

Additionally, the **share-period check** (which runs before the TTM block) compared the raw `TTM(...)` label to
the ISO share period, so a *valid* label would have mismatched there. T180 resolves the label in that check too
(same `resolve_ttm_target_date` contract):
```python
_ttm_target = resolve_ttm_target_date(getattr(getattr(data, "ttm", None), "period_end", None))
ttm_period = _ttm_target.isoformat() if _ttm_target is not None else None
if share_period and ttm_period and share_period != ttm_period:
    return EvidenceBuildResult(status="REJECTED", reasons=("SHARE_PERIOD_MISMATCH",))
```
This preserves valid TTM-label behavior and routes unresolved labels to the explicit `CONTEXT_TTM_PERIOD_UNRESOLVED`
refusal (instead of a misleading `SHARE_PERIOD_MISMATCH`). No test asserted `SHARE_PERIOD_MISMATCH`, and no test
set a label on this path, so this is behavior-preserving for existing cases.

## 5. Before / after (verified through the real entry point, pytest harness)
| `ttm.period_end` | Before (T179) | After (T180) |
|---|---|---|
| `None` | TTM check skipped (bypass) | **`REJECTED CONTEXT_TTM_PERIOD_UNRESOLVED`** |
| `""` | skipped | **`REJECTED CONTEXT_TTM_PERIOD_UNRESOLVED`** |
| `"TTM()"` / `"TTM(2026-13-01)"` / `"TTM(2026-09)"` / arbitrary text | `SHARE_PERIOD_MISMATCH` (label vs ISO) | **`REJECTED CONTEXT_TTM_PERIOD_UNRESOLVED`** |
| valid `"TTM(2023-12-31)"` | `SHARE_PERIOD_MISMATCH` (raw label vs ISO) | **`QUALIFIED`** (label resolved to date) |
| valid `"2023-12-31"` | `QUALIFIED` | `QUALIFIED` |
| resolved but different date (`"2020-01-31"`) | `SHARE_PERIOD_MISMATCH` | `REJECTED` (`SHARE_PERIOD_MISMATCH`) — fail closed |
| missing TTM object | `REJECTED CURRENCY:TTM_CURRENCY_MISSING` | `REJECTED CURRENCY:TTM_CURRENCY_MISSING` (unchanged) |

(Verified via `tests/test_t180_ttm_none_target_bypass.py`; the test-support attestation is only accepted inside
pytest, so an out-of-pytest probe correctly fails closed at `CONTEXT_PROVENANCE_UNATTESTED`.)

## 6. Downstream behavior
All unresolved/missing cases are `REJECTED` — none reach `QUALIFIED`. A resolved-but-different date is rejected
(`SHARE_PERIOD_MISMATCH`). The T179 balance-sheet reconciler guard (`reconcile_balance_sheet_for_context` refusing
`TTM_TARGET_DATE_UNRESOLVED` before debt selection) is unchanged and verified.

## 7. Changed files and functions
- `analysis/evidence_context_builder.py`:
  - `_validate_context`: TTM block condition `if ttm is not None:` (was `... and ttm_period_raw is not None`);
    refuse `CONTEXT_TTM_PERIOD_UNRESOLVED` when the present TTM does not resolve.
  - `_validate_context` share-period check: resolve the TTM label via `resolve_ttm_target_date` before comparing.
- `tests/test_t180_ttm_none_target_bypass.py` (new): 15 tests.

## 8. Tests and quality
- T180 focused: **15 passed** (valid ISO/label → `QUALIFIED`; `None`/`""`/malformed → `CONTEXT_TTM_PERIOD_UNRESOLVED`;
  resolved-different → period rejection; missing TTM → `CURRENCY:TTM_CURRENCY_MISSING`; resolver contract; T179
  reconciler guard intact).
- T179 focused: **33 passed** (unchanged).
- Focused regression (T180, T179, T174, T43/T176, T41, T47, T76, T104, `test_valuation_qualification.py`, T49, T37):
  **249 passed**.
- Full suite: top-level **3944 passed / 21 skipped**; stress **183 passed / 1 skipped**; audit
  **1673 passed / 3 skipped** → **5800 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## 9. Isolation (unchanged)
`_select_debt` and T176 LT_TOTAL overlap refusal; T174 combined-vs-component D&A; TTM numerical composition;
quarterly duration normalization; SEC fact extraction; filing eligibility / amendment policy; instant-fact
ingestion; `balance_sheet:` producer; the five-day matching policy — all untouched (their suites pass).

## 10. Remaining blockers / noted limitation
- **Noted limitation:** `CONTEXT_TTM_PERIOD_MISMATCH` (TTM date resolved but absent from context periods) is
  effectively shadowed for the `share_basis="ttm"` path: if the TTM date equals the share period it is by
  construction a context period (no mismatch); if it differs, `SHARE_PERIOD_MISMATCH` fires first. Both are
  fail-closed; the exact `CONTEXT_TTM_PERIOD_MISMATCH` diagnostic is a defensive check reachable only when the
  share period does not bind. This is a pre-existing structural ordering, not a T180 regression.
- Filing-eligibility / amendment-supersession / cross-accession policy; `balance_sheet:` producer; quarterly
  instant ingestion; and the provider-vs-SEC **fiscal-calendar** period basis (e.g. provider `2026-09-30` vs SEC
  `2026-09-26`) remain separate tasks (T178 scope). The share check now resolves the `TTM(...)` label to a date,
  but it does not invent a fiscal-calendar mapping.
- No production signer / SEC authenticity claim.

## 11. Repository integrity
No commit of pre-existing untracked audit docs. Only the changed source/test files and the two T180 docs are
committed. No merge/PR/deploy/signing.

**No SOLVED. No QUALIFIED by T180 itself. This does not establish SEC authenticity or production readiness.**
