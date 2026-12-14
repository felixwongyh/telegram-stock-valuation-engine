# T59 — ROLE A: M3 SEC CONCEPT MAPPING COMPOSER WIRED INTO INDEPENDENT SEC ANNUAL INGESTION

**Starting point:** T58 ACCEPT (T55 composer + T57 negative-debt fix accepted).
**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
**Final status: T59 implementation complete — pending independent Role B review.**
**Production Readiness: BLOCKED · M5: PROHIBITED.**

---

## 1. Architecture before / after

### Before
`ingest_sec_evidence` (T47) fetched SEC companyfacts, ran `extract_facts` (M2),
then grouped annual facts with `_select_annual` — a **direct** `concept_metric`
mapping that **bypassed the M3 composer**. Status reason was
`AWAITING_M3_MAPPING_COMPOSER`.

### After
```
real SecEdgarClient.fetch_companyfacts(cik)   (actual response; sha256/source_id)
  -> data.filing_facts.extract_facts(payload, expected_cik=target_cik)   (M2, CIK-checked)
  -> cutoff/availability gate (drop availability > cutoff)               (T59 NEW)
  -> analysis.sec_concept_mapping_composer.compose_metric_observations(...)  (M3 — T55/T57)
  -> annual (six drivers) -> reconcile_annual_history_for_context(...)   (T37/T39/T41/T49/T51)
  -> SecIngestionResult(EVIDENCE_READY_UNQUALIFIED | refusal)   .qualified == False
```
The direct `_select_annual` path is removed from production ingestion (retained only
as a documented LEGACY helper because T49/T51 import it).

---

## 2. Exact files changed

Only **one production module** changed (composer T55/T57 untouched, md5 `dafca3d2…`):

- `analysis/sec_evidence_ingestion.py` (untracked T47 file; 399 → 465 lines):
  - L40 `from datetime import date` → `date, datetime`.
  - `SecIngestionResult` +`debt_selection_ok: Optional[bool]` (L108) +
    `composition_refusals: Tuple[str, ...]` (L110); `as_dict()` exposes both.
  - `_select_annual` docstring → **LEGACY** (L166); no longer called by ingestion.
  - `ingest_sec_evidence`: cutoff/availability gate (L333–357); M3 composition
    `compose_metric_observations(observations_for_composition)` (L366); debt
    fail-closed `if debt_selection_ok is False: refusal_reasons.append("DEBT_SELECTION_REFUSED")`
    (L423); success reason `M3_MAPPING_COMPOSED` (L453); `base` carries
    `debt_selection_ok` + `composition_refusals`.

New test file: `tests/test_t59_m3_sec_ingestion_integration.py` (31 tests).
Docs: `docs/audit/T59_PROGRESS.md`, this report.

No change to: the composer, `metric_reconciliation`, `evidence_context_builder`,
`filing_facts`, `sec_edgar_client`, any qualification/signing module, any model.

---

## 3. M3 integration call graph

`compose_metric_observations(observations)` → per fact `compose_observation` →
`_CONCEPT_CATALOG` (unknown → `UNKNOWN_CONCEPT`) → cash-unsupported guard →
unit check (`UNIT_MISMATCH`) → dimensional-frame guard → M3 identity
(`concept_identity_from_observation`) → `concept_metric` → `resolve_concept` →
`ComposedObservation`/`ComposedRefusal`. Duration facts must be annual 10-K/20-F
300–400 d (`NON_ANNUAL` refused). Non-debt metrics → `_select_non_debt`
(per-period distinct-value ambiguity → `AMBIGUOUS_SELECTION`; else
highest-priority concept). Debt → `_select_debt` (T43/T45 families + T57
`_debt_component_defect`). `annual` = `metric -> tuple(facts, newest first)`.

The ingestion consumes `composition.annual`, `composition.refusal_codes()` and
`composition.debt_selection_ok`; it never re-derives a metric outside M3.

---

## 4. Real SEC client provenance boundary (F1)

`ingest_sec_evidence(..., require_real_client=True)`:
1. `isinstance(client, data.sec_edgar_client.SecEdgarClient)` — a duck-typed/fake
   client is refused `SOURCE_NOT_INDEPENDENT` (no caller boolean).
2. `client.fetch_companyfacts(target_cik)` — the **actual** response supplies
   `json`, `sha256`, `source_id`.
3. `extract_facts(payload, source_evidence_id, source_sha256, expected_cik=target_cik)`
   — CIK is checked against the payload; only admissible observations return.
4. The composer consumes **only** `extraction.observations` (derived from the real
   payload). `SecIngestionResult.independent` is set `True` **only** by this
   boundary, after a real fetch.

---

## 5. F1 closure evidence / limitation

**Closure (within `ingest_sec_evidence`):**
- Fake/duck client → `SOURCE_NOT_INDEPENDENT` (`test_fake_client_is_source_not_independent`).
- Directly constructed `FilingFactObservation` composes at the pure mapping layer
  but the composer exposes **no** `independent`/`qualified` concept
  (`test_forged_observation_composes_but_grants_no_independence`).
- A caller-forged `object.__setattr__(obs, "independent", True)` is ignored by the
  composer and does not change the ingestion boundary
  (`test_forced_independent_attr_is_ignored_by_composer`).
- Another-issuer observation composes at the mapping layer but yields no production
  result; a mismatched payload CIK is refused at ingestion
  (`test_other_issuer_observation_grants_no_production_result`).
- Provider values never become SEC evidence
  (`test_provider_value_cannot_replace_missing_sec_evidence`).

**Honest limitation (unchanged):** `ingest_sec_evidence` is **not yet invoked by the
live valuation execution** (Telegram/pipeline wiring is out of T59 scope per §9),
and no production signer is provisioned (`UNAVAILABLE_NO_KEY`). So the ingestion
path is M3-integrated and independently sourced, but **production qualification is
not operational**.

---

## 6. Annual metric reconciliation results

- Aligned provider (6 drivers, 2 fiscal years) + aligned SEC payload →
  `EVIDENCE_READY_UNQUALIFIED`, `reconciliation["annual"]["ok"] == True`,
  all six drivers present (`revenue`, `operating_income`,
  `depreciation_amortization`, `income_tax`, `capex`, `change_in_nwc`), 2 periods each.
- Provider operating-income divergence (pretax 50B vs SEC 30B) → the T49/T37
  reconciler refuses → `RECONCILIATION_REFUSED` (unchanged).
- Missing material driver / unknown / ambiguous / non-annual / unit-mismatch →
  `INCOMPLETE_ANNUAL_FACTS` (the material metric is absent from `composition.annual`).
- No silent M3 skip: composer refusal codes are surfaced in
  `SecIngestionResult.composition_refusals` and (for material/availability cases)
  in `reasons`.

---

## 7. Debt / cash validation preservation

- Valid family-B debt (`ShortTermBorrowings`, `LongTermDebtCurrent`,
  `LongTermDebtNoncurrent`) → `debt_selection_ok=True` (T43/T45/T57 preserved).
- Negative component → `debt_selection_ok=False`, `IMPLAUSIBLE_VALUE` →
  `DEBT_SELECTION_REFUSED` → `RECONCILIATION_REFUSED`.
- Debt-family overlap (`DebtCurrent` + family B) → `CONCEPT_OVERLAP` → refused.
- Duplicate debt fact → `AMBIGUOUS_SELECTION` → refused.
- Cash: `CashAndCashEquivalentsAtCarryingValue` supported; combined/restricted cash
  refused by the composer (`CASH_CONCEPTS_UNSUPPORTED`, T41).
- **Not connected**: finance lease and cash are **not** wired into any EV→equity
  bridge in T59; both still require their own non-negative/finite validation before
  future bridge consumption (documented requirement, unchanged).

---

## 8. Adversarial provenance results

All adversarial cases (manual construction, forged `independent=True`, fake
accession/CIK, reused observation for another ticker/period, provider values as SEC
facts, direct composer calls) **do not** yield production-independent SEC ingestion:
the composer has no independence concept, and the ingestion boundary refuses any
non-`SecEdgarClient` and any CIK-mismatched payload. Proven by
`TestProvenanceAdversarial` (4 tests).

---

## 9. Qualification-boundary verification

- `SecIngestionResult.qualified` is a property that **always returns `False`**.
- M3 success + annual reconciliation success → still `EVIDENCE_READY_UNQUALIFIED`,
  `qualified False` (`test_real_ingestion_success_still_unqualified`).
- Mapping success + reconciliation refusal → `RECONCILIATION_REFUSED`, `qualified False`.
- `build_qualification_context(data)` without a verified context →
  `UNAVAILABLE_NO_EVIDENCE` (`test_build_qualification_context_without_evidence_fail_closed`).
- Serialization (`as_dict()["qualified"] is False`) and status set exclude
  `QUALIFIED`/`QUALIFIED_ENTERPRISE_ONLY`/`SOLVED`
  (`test_serialization_no_qualification_upgrade`).
- Missing signer → `signer_status == "UNAVAILABLE_NO_KEY"`, `qualified False`.
- No qualification contract modified; no test-only signer / production key added.

---

## 10. Tests executed and exact counts

New: `tests/test_t59_m3_sec_ingestion_integration.py` — **31 passed**
(A positive 6, B negative integration 13 incl. 2 parametrised unit cases, B composer
2, C provenance 4, D qualification 5; one parametrised case adds an extra).

Mutation verification:
- Disable debt gate (`if False and debt_selection_ok is False`) → **3 fail**
  (duplicate/negative/overlap), restored + sha256 verified.
- Bypass M3 (revert to `_select_annual`) → **9 fail** (unit, non-annual, conflicting,
  duplicate/negative/overlap debt, unknown-concept, M3-reason, determinism),
  restored + sha256 verified.

Regression (bounded batches):
- Targeted T33/T37×5/T39/T41/T43/T47×3/T49/T51/T55/T57/T59 → **400 passed**.
- Top-level (`tests/` excl stress+audit) → **3037 passed / 22 skipped**.
- `tests/audit/` (T48 controls) → **1673 passed / 3 skipped**.
- `tests/stress/` excl t10 → **165 passed / 1 skipped**; `test_t10_mutation.py` → **18 passed**.

**Full suite: 4893 passed / 0 failed / 26 skipped** (3037+1673+165+18).
Baseline 4862 → **+31** (new T59 tests) = 4893; no pre-existing test changed. Skips
not counted as passed.

---

## 11. Ruff

`ruff check --select E4,E7,E9,F analysis/sec_evidence_ingestion.py
tests/test_t59_m3_sec_ingestion_integration.py` → **All checks passed** (project
convention). (`UP017` on `timezone.utc` is outside the enforced set and matches the
existing codebase style.)

---

## 12. Remaining production blockers (unchanged by T59)

1. `ingest_sec_evidence` is not yet called by the live valuation execution
   (Telegram/pipeline wiring out of T59 scope).
2. TTM and balance-sheet SEC extraction not built.
3. Production signer not provisioned (`UNAVAILABLE_NO_KEY`);
   `SecIngestionResult.qualified` structurally `False`.
4. `build_qualification_context` returns `UNAVAILABLE_NO_EVIDENCE` without a
   verified, signed context.
5. Finance lease / cash not connected to any EV→equity bridge (deliberate).

---

## 13. Production readiness verdict

**Production M1–M4 ingestion genuinely operational?** Partially: the ingestion path
inside `ingest_sec_evidence` is now M3-integrated, independently sourced (real client
+ CIK-checked `extract_facts`) and fail-closed; but it is **not** invoked by the live
valuation execution and cannot qualify (no signer). **No production qualification.**

**Production Readiness: BLOCKED. M5: PROHIBITED.**
No commit / push / merge / PR / deploy was performed.

---

**Report SHA256 (of the body above):** `900ca1727c0ed162533c451b584f3f1b0ac929b2895d8f07ce311ccaef4ee315`
