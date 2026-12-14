# T58 — Role B Independent Acceptance Review of T57 (Negative SEC Debt Component Fix)

**Role:** Independent Reviewer (Role B). No production/test changes made by this audit.
**Governing rule:** No false SOLVED. Prefer refusal over unsupported certainty.

---

## 1. Formal verdict

**ACCEPT.**

T57 genuinely closes **T56 F2**. The composer's debt path now validates every debt-family
component individually (present / numeric / finite / non-negative; zero valid) **before**
selection, refuses the whole period if any component is invalid, and cannot be offset by a
positive sibling. T43/T45 controls and T55 behaviour are preserved. No qualification
authority was introduced. The composer remains unwired and `SecIngestionResult.qualified`
remains structurally `False`.

- **Production Readiness: BLOCKED.**
- **M5: PROHIBITED.**

## 2. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `4f617bc`** (unchanged by T57).
- T57 footprint: `analysis/sec_concept_mapping_composer.py` (modified; untracked since T55),
  `tests/test_t57_sec_debt_component_validation.py` (new), `docs/audit/T57_PROGRESS.md`,
  `docs/audit/T57_ROLE_A_NEGATIVE_SEC_DEBT_COMPONENT_FIX.md` (new). **No other production or
  test file changed by T57.**
- Pre-existing production hashes unchanged: `evidence_context_builder.py` `6b49d8b8…`,
  `metric_reconciliation.py` `c1cd3ed4…`. T55 test md5 unchanged (`181657d6…`). T43/T45 test
  files tracked + unmodified. `M CHANGELOG.md` is a pre-existing **T51** change (no T57 entry).
- No reset/checkout/clean/stash/commit/push/merge/PR/deploy. Role A's report not overwritten.

## 3. Files reviewed

`analysis/sec_concept_mapping_composer.py` (`_debt_component_defect`, `_select_debt`,
`compose_metric_observations`, imports), `analysis/metric_reconciliation.py`
(`select_mutually_exclusive_debt`, `IMPLAUSIBLE_VALUE`), `analysis/evidence_context_builder.py`
(the other `select_mutually_exclusive_debt` caller, `_finite_non_negative`),
`analysis/sec_evidence_ingestion.py` (`qualified`), T57/T55 test files.

## 4. Independent source findings

- `_debt_component_defect(obs)` returns a reason for `None` / non-`int|float` (incl. `bool`) /
  non-finite / `v < 0.0`; returns `None` for `0` and positive. Uses `if value is None` (not
  truthiness) → **zero is valid**. No try/except coercion.
- `_select_debt` validates **every** component of a period first; if any is invalid it sets
  `ok_all = False`, appends a `ComposedRefusal` (`DEBT_FAMILY_VIOLATION` +
  `MetricReconciliationStatus.IMPLAUSIBLE_VALUE`), and `continue`s — the invalid period is
  **never** passed to `select_mutually_exclusive_debt`, so a negative cannot be offset.
- `_select_debt` has a **single caller** (`compose_metric_observations`). The only other
  `select_mutually_exclusive_debt` caller is `evidence_context_builder.py:1137`, which guards
  with its own `_finite_non_negative` (non-finite/negative → `None`). **Both callers are
  value-guarded.**
- `_debt_component_defect`'s non-finite/non-numeric branches are **defense-in-depth**: via the
  composer path, NaN/±inf/bool/non-numeric are already refused upstream at
  `compose_observation` (`_value_issue` → `VALUE_NON_FINITE`/`missing_metadata`). The **live**
  F2 hole was finite **negative** values, which are now refused.

## 5. Negative / non-finite / zero / positive matrix (real composer path)

| Case | `debt_selection_ok` | Refusal |
|---|---|---|
| neg `DebtCurrent` (family A) | **False** | `IMPLAUSIBLE_VALUE` |
| neg `ShortTermBorrowings` (family B) | **False** | `IMPLAUSIBLE_VALUE` |
| neg `LongTermDebtCurrent` (family B) | **False** | `IMPLAUSIBLE_VALUE` |
| neg `LongTermDebtNoncurrent` (family A) | **False** | `IMPLAUSIBLE_VALUE` |
| neg offset by large positive | **False** | `IMPLAUSIBLE_VALUE` |
| neg `LongTermDebt` (LT-total) | **False** | `IMPLAUSIBLE_VALUE` |
| NaN / +inf / −inf | **None** (refused at compose) | `VALUE_NON_FINITE` |
| zero (family A, both 0) | **True** | — |
| positive family A | **True** | — |
| positive family B | **True** | — |

Zero and positive remain valid (no over-rejection); every negative family/offset/total is
refused; non-finite never reaches selection.

## 6. Bypass test results

- **Direct `_select_debt`** with a negative `ComposedObservation` → `ok: False`,
  `IMPLAUSIBLE_VALUE`. Guarded.
- **Direct `select_mutually_exclusive_debt`** (T43/T45 helper) with a negative
  `MetricObservation` → `ok: True` — the helper is value-agnostic **by design**; both real
  callers guard (composer `_debt_component_defect` + `evidence_context_builder`
  `_finite_non_negative`). Documented boundary, not a production path (see LOW-1).
- **Valid `MappingDecision` + negative value** → refused (the value check is independent of the
  mapping decision).
- **Mixed valid + negative periods** → `debt_selection_ok = False` (one invalid period fails the
  whole selection; valid period is not emitted as success).
- **Observation order** does not change the outcome (validation checks all items).
- **`as_dict()`** of an invalid result → `debt_selection_ok: False`, refusal present, **no
  `qualified` key** (no serialization upgrade).

## 7. T43/T45 preservation

Overlap (`DebtCurrent`+`ShortTermBorrowings`) → `CONCEPT_OVERLAP`; LT-total + current portion →
`AMBIGUOUS_SELECTION`; duplicate in family → `AMBIGUOUS_SELECTION`/`UNAVAILABLE`; valid zero
debt → accepted; unsupported cash (`CashCashEquivalentsAndShortTermInvestments`) → refused;
missing cash → omitted (not zero). No prior control weakened; no `abs()` introduced; the
non-negative rule applies only to debt-family components.

## 8. End-to-end refusal and qualification boundary

- Negative component → refusal; negative + positive offset → refusal; positive/zero → valid
  selection; invalid one of several periods → no successful invalid-period debt result.
- Serialized invalid result → `debt_selection_ok: False`, no `qualified`.
- `SecIngestionResult.qualified` is structurally `False`; the composer is **unwired** (only
  tests import it); `SecIngestionStatus` has no `SOLVED`/`QUALIFIED`.
- **Limitation:** the production ingestion path is not wired, so downstream report/dashboard/
  model consumption of the composer output cannot be exercised; the qualification boundary is
  enforced by `qualified=False` + unwired status, not by a wired gate.

## 9. Exact test counts (independently run)

| Group | Result |
|---|---|
| `tests/test_t57_sec_debt_component_validation.py` | **30 passed** (14 test fns, parametrized; 0 skips/xfail) |
| `tests/test_t55_sec_concept_mapping_composer.py` | **42 passed** |
| T55+T57 + debt/sign/qualification controls (T41/T43/T39/T33/T49/T51/T37×2/T47/T18-A04/T35) | **422 passed** |
| Top-level + stress + t10 (`--ignore=tests/audit`) | **3189 passed / 23 skipped** |
| `tests/audit/` | **1673 passed / 3 skipped** |
| **Total** | **4862 passed / 0 failed / 26 skipped** |

Matches T57's claimed baseline (4832 + 30 = 4862). Skips unchanged (26), not reclassified.
ruff `E4,E7,E9,F` on composer + T57 test: **All checks passed**.

## 10. Mutation test (temporary, restored)

- Original composer sha256 `b7a82d9d8053c86a881a15f21c631569894c34b39f062a70d38d8f02d85e6f9f`.
- Mutated `if v < 0.0:` → `if False:` → T57 suite **8 failed / 22 passed** (guard is effective).
- Restored from backup → sha256 **exactly** `b7a82d9d…` (match); no mutation token remains; T57
  suite **30 passed** again. Working tree clean of the mutation.

## 11. F1 status

T57 **does not** claim to solve F1. Its report (§10) explicitly lists F1 as a future ingestion
wiring prerequisite (independence must come from the real SEC ingestion path, not a
caller-controlled boolean; provider snapshots are reconciliation inputs, not SEC evidence;
composer output is not qualification authority). **F1 remains OPEN**, unchanged.

## 12. Production blockers (unchanged)

1. M3 composer not wired to production ingestion.
2. TTM / balance-sheet SEC extraction not built.
3. Production evidence-ingestion wiring not built (`build_qualification_context` →
   `UNAVAILABLE_NO_EVIDENCE` without a verified context).
4. Production signer not provisioned (`UNAVAILABLE_NO_KEY`); `qualified` structurally `False`.

## 13. Claims verification table

| T57 claim | Status |
|---|---|
| Only the composer production file changed | **Verified** (pre-existing prod md5 unchanged; CHANGELOG `M` is T51) |
| Added `_debt_component_defect` (missing/non-numeric/non-finite/negative; zero valid) | **Verified** |
| `_select_debt` validates every component before selection; invalid period refused | **Verified** |
| Negative cannot be offset by positive | **Verified** (offset case refused) |
| Reuses existing taxonomy (`IMPLAUSIBLE_VALUE`), no new status | **Verified** |
| 30 new tests, no skips | **Verified** (30 passed; 0 skips/xfail) |
| Mutation (disable `v<0`) fails 8 tests; restored + hash | **Verified** (8 failed; sha256 restored) |
| Full suite 4862 / 0 failed / 26 skipped | **Verified** |
| T43/T45 controls preserved | **Verified** |
| F1 not claimed solved | **Verified** |
| No qualification authority / wiring / signer | **Verified** (unwired; `qualified=False`) |

## 14. Is F2 fully closed?

**Yes.** A finite negative SEC debt-family component — in any supported family, and even when a
positive sibling could offset it — now forces `debt_selection_ok = False` with an explicit
`IMPLAUSIBLE_VALUE` refusal and no valid debt result. Zero/positive remain valid; NaN/±inf/
malformed are refused upstream; T43/T45 preserved. Both callers of
`select_mutually_exclusive_debt` are value-guarded.

## 15. Findings and Role A repair decision

- **CRITICAL / HIGH / MEDIUM:** none.
- **LOW-1 (documented boundary):** `select_mutually_exclusive_debt` (T43/T45) is value-agnostic;
  a **direct** call bypasses the negative guard. Both real callers guard; no production path is
  unprotected. No action required for correctness (optional: a defensive value guard inside the
  helper).
- **LOW-2 (documentation):** no T57 `CHANGELOG.md` entry (the `M CHANGELOG.md` is a pre-existing
  T51 change). Cosmetic.
- **LOW-3 (latent, outside F2 scope):** the finance lease (`FinanceLeaseLiability`) — and cash —
  are **not** debt-family components, so `_debt_component_defect` does not apply; a negative
  finance lease/cash is mapped (in `accepted`) but is **not** in the annual reconciliation and
  is **not** consumed by `debt_selection_ok` (latent; unwired). When the EV→equity bridge is
  wired to consume finance lease/cash, add a non-negative guard there. This is **not** a F2
  regression (F2 = debt-family components; Role A documented "F2 does not apply").
- **INFO:** `_debt_component_defect`'s non-finite/non-numeric branches are defense-in-depth
  (unreachable via the composer path; refused earlier by `_value_issue`).

**Role A repair required:** **No** for F2 (fully closed). Optional hardening only (LOW-1
defensive guard, LOW-3 finance-lease/cash sign guard at bridge wiring). F1 remains the separate
ingestion-wiring prerequisite.

---

*Verbose command logs retained in the audit session; not reproduced here.*

**Report SHA256:** `4f59440ed3a39b08f211591f0e21b6551e7be59db946a404736b32191542fb67`
