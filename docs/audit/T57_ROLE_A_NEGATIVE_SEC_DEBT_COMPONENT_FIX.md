# T57 — ROLE A NEGATIVE SEC DEBT COMPONENT FIX (T56 F2)

**Target:** T55 composer (`analysis/sec_concept_mapping_composer.py`).
**Independent finding:** T56 F2 — composer debt path accepts a negative SEC debt
component and returns `debt_ok: True`.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

**Final status: T57 implementation complete — pending independent Role B review.**
**Production Readiness: BLOCKED · M5: PROHIBITED.**

---

## 1. Baseline

- Repo `telegram-stock-valuation-engine`; branch `agent/t18-a03-m5-phase1a-fix2`;
  HEAD `4f617bc` (shallow; unchanged by T57).
- Pre-T57 full-suite baseline: **4,832 passed / 0 failed / 26 skipped** (T54 4,790 + T55 42).
- Composer is a T55-created **untracked** file (`analysis/sec_concept_mapping_composer.py`).

---

## 2. Root cause

`compose_metric_observations` → `_select_debt` → `select_mutually_exclusive_debt` validated
only concept-family overlap / mutual exclusivity. `select_mutually_exclusive_debt` never
checks a component's **value**. The T45 `IMPLAUSIBLE_VALUE` guard lives in
`reconcile_material_metrics`, which this path does not call.

Reproduced (real composer path, `_fact` helper from the T55 suite):

| Input (instant debt facts) | Before fix `debt_selection_ok` | Refusals |
|---|---|---|
| `DebtCurrent=-50` + `LongTermDebtNoncurrent=150` | **True** | none |
| `ShortTermBorrowings=-20` + `LongTermDebtCurrent=30` + `LongTermDebtNoncurrent=150` | **True** | none |
| `DebtCurrent=-50` + `LongTermDebtNoncurrent=500` (negative offset by positive) | **True** | none |
| `LongTermDebtNoncurrent=-150` + `DebtCurrent=50` | **True** | none |

Missing / malformed / `NaN` / `±inf` were already refused **upstream** at the per-fact
mapping (`missing_metadata`), then the incomplete representation refused by the selector —
so the live hole was finite **negative** components (both families and the offset case).

---

## 3. Exact production files changed

Only one production file changed (minimum fix):

- `analysis/sec_concept_mapping_composer.py`
  - Added `import math`.
  - Imported `MetricReconciliationStatus` (existing T45 taxonomy — no new status).
  - **Added** `_debt_component_defect(obs) -> Optional[str]` (line ~532): returns a refusal
    reason when a debt component value is missing / non-numeric / non-finite / negative,
    else `None`. Zero is valid.
  - **Modified** `_select_debt(...)` (line ~555): validates **every** component of a period
    individually **before** selection; if any is invalid the period is refused
    (`debt_selection_ok=False`, a `ComposedRefusal` appended) and is **not** passed to
    `select_mutually_exclusive_debt` — so a negative component cannot be offset by a
    positive sibling into an apparently valid total.

No other production source, model, qualification contract, metric mapping, or unrelated test
was modified. No new status enum, signer, qualification authority, or production wiring.

---

## 4. Validation behavior

Per debt component (individually, before aggregation):

| Condition | Result |
|---|---|
| present, numeric, finite, `>= 0` (incl. `0`) | valid → proceeds to existing family selection |
| `None` (missing) | refuse (`missing debt component value`) |
| non-numeric (`bool`, `str`, …) | refuse (`non-numeric …`) |
| `NaN` / `+inf` / `-inf` | refuse (`non-finite …`) |
| negative | refuse (`negative debt component value …`) |

Refusal shape reuses the existing taxonomy — **no competing status**:

- `CompositionStatus.DEBT_FAMILY_VIOLATION` (existing composer debt-refusal status),
- `reason_codes=("IMPLAUSIBLE_VALUE",)` (the existing `MetricReconciliationStatus.IMPLAUSIBLE_VALUE`),
- `detail` names the metric, period and defect (e.g. `current_debt_total @ 2023-09-30: negative debt component value -50.0`).

`refusal_codes()` therefore yields `debt_family_violation:IMPLAUSIBLE_VALUE`.

A missing required component is never converted to zero: it simply never forms a valid
representation, and the selector refuses (unchanged behavior).

---

## 5. Preserved debt controls

Unchanged and re-verified: T42 family-overlap rejection; T43 mutually-exclusive selection;
T45 signed comparison (not magnitude-only; no `abs()` introduced); provider total-debt
validation; 1% tolerance; valid zero-debt; missing-component refusal; current/short-term
overlap; long-term total vs current-portion overlap; finance-lease concept support. The
non-negative rule is applied **only** to debt components — not to operating income, tax,
NWC, or other signed metrics.

---

## 6. Tests and results

New file `tests/test_t57_sec_debt_component_validation.py` (30 tests), exercising the real
composer path (`compose_metric_observations`) plus a direct helper matrix:

- **Negative (end-to-end)** — `current_total`, `short_term`, `current_ltd`, `lt_noncurrent`
  each refused (`debt_selection_ok is False`, `IMPLAUSIBLE_VALUE`); negative offset by
  positive refused; negative `lt_total` refused.
- **Invalid (end-to-end)** — `NaN`, `+inf`, `-inf`, malformed, missing → refused; missing
  required component not zeroed.
- **Helper matrix** — `None`, `bool`, `str`, `NaN`, `±inf`, negative detected; `0`, `0.0`,
  positive accepted.
- **Valid controls** — zero component, positive components, family A, family B all
  `debt_selection_ok is True` (no over-rejection).
- **Finance lease** — documented as not a debt-family component on this path (cannot change
  `debt_selection_ok`); F2 does not apply.
- **Fail-closed** — serialized `as_dict()["debt_selection_ok"] is False` with the refusal
  present; no `qualified` key; no valid debt result after a negative component.

Result: **30 passed**.

**Mutation verification:** disabling the negative check (`if v < 0.0`) makes **8 T57 tests
fail** (4 family negatives + offset + total + 2 fail-closed); restored and sha256-verified.
The tests are effective, not vacuous.

---

## 7. Regression

| Suite | Result |
|---|---|
| T57 new tests | 30 passed |
| T55 composer | 42 passed |
| T41 / T43 / T39 / T33 / T49 / T51 (debt/cash, sign, qualification boundary) + T35 / T18-A04 / T16 adversarial | 408 passed |
| T53/T54 refusal taxonomy controls (T37, non-finite, false-solved, mutation guards, reporting integrity, share-class, stress t02/t05/t06/t11) | 285 passed |
| Top-level (`tests/` excl stress+audit) | 3006 passed / 22 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| `tests/stress/` excl t10 | 165 passed / 1 skipped |
| `tests/stress/test_t10_mutation.py` | 18 passed |

**Full-suite total: 4862 passed / 0 failed / 26 skipped** (3006 + 1673 + 165 + 18).
Baseline 4,832 → **+30** (the new T57 tests) = 4,862; no pre-existing test broke. Skips are
not counted as passed.

---

## 8. Ruff

- Project convention `ruff check --select E4,E7,E9,F` on the changed files →
  **All checks passed!**
- New test file is also fully clean under `--select UP`. The composer's remaining `UP`
  suggestions (51) are pre-existing file style (`Optional`/`List` used throughout the T55
  file); the 3 in the added region follow that same style and are outside the enforced
  `E4,E7,E9,F` gate.

---

## 9. F2 closed

A finite negative SEC debt component — in any supported debt family, and even when a
positive sibling could numerically offset it — now forces `debt_selection_ok=False` with an
explicit `IMPLAUSIBLE_VALUE` refusal and no valid debt result. **F2 is closed.**

---

## 10. F1 — future ingestion wiring prerequisite (mandatory, not done here)

T57 does **not** expand into production ingestion wiring. Any future wiring of the composer
MUST satisfy:

- Only **independently fetched SEC facts from the real ingestion path** may be accepted as
  production evidence.
- Caller-created `FilingFactObservation` objects are **not** independently verified merely
  because their fields look valid.
- Verify the actual ingestion independence flag **and** real-client / source provenance.
- Never infer independence from a caller-controlled boolean alone unless its authority is
  independently enforced by the ingestion boundary.
- Provider snapshots remain **reconciliation inputs, not SEC evidence**.
- Composer output remains **non-qualified**.

No new signer, qualification authority, or production wiring was introduced in T57.

---

## 11. Remaining production blockers (unchanged by T57)

1. M3 annual-concept mapping composer — present but not wired to production ingestion.
2. TTM SEC extraction and balance-sheet SEC extraction — not built.
3. Production evidence-ingestion wiring — `build_qualification_context` returns
   `UNAVAILABLE_NO_EVIDENCE` without a verified evidence context.
4. Production signer provisioning — `ProductionSignerStatus.UNAVAILABLE_NO_KEY`;
   `SecIngestionResult.qualified` is structurally `False`.

---

## 12. Final status

**T57 implementation complete — pending independent Role B review.**
**Production Readiness: BLOCKED. M5: PROHIBITED.**
No commit / push / merge / PR / deploy was performed.

---

**Report SHA256:** recorded below (of the body above).

**Report SHA256 (of the body above):** `b270f5242cd37144600598e8f99c6ba9491a08b0842ab14d4ded72ac97e8629f`
