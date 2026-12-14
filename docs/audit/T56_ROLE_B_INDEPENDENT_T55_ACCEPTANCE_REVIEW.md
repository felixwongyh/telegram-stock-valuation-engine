# T56 — Role B Independent Acceptance Review of T55 (M3 SEC Concept-to-Metric Mapping Composer)

**Role:** Independent Reviewer (Role B). No production/test changes made by this audit.
**Governing rule:** No false SOLVED. Prefer refusal over unsupported certainty.

---

## 1. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

The T55 composer is accepted as a *mapping* component: it fails closed on malformed /
invalid / ambiguous facts, reuses the existing authorities without weakening them, exposes
no qualification authority, and is not wired into production. Two latent defects require
repair before production wiring (F2 is a Role A repair; F1 is a wiring prerequisite).

- **Production Readiness: BLOCKED.**
- **M5: PROHIBITED.**

---

## 2. Repository integrity and HEAD

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `4f617bc`** — matches the T55 baseline.
- T55 added exactly 4 new files: `analysis/sec_concept_mapping_composer.py`,
  `tests/test_t55_sec_concept_mapping_composer.py`, `docs/audit/T55_PROGRESS.md`,
  `docs/audit/T55_ROLE_A_M3_SEC_CONCEPT_MAPPING_COMPOSER.md`.
- Pre-existing working-tree changes (NOT T55): `analysis/evidence_context_builder.py`
  (`6b49d8b8…`), `analysis/metric_reconciliation.py` (`c1cd3ed4…`) — md5 identical to the
  T52/T53 state; 9 `tests/*` `M` files are the T53 RA-5 renames (none reference T55).
- No commit/push/merge/PR/deploy; no reset/clean/stash.

## 3. Scope and files reviewed

`analysis/sec_concept_mapping_composer.py` (in sections), `data/sec_concept_resolver.py`
(`resolve_concept`, `concept_identity_from_observation`), `analysis/metric_reconciliation.py`
(`concept_metric`, `ALLOWED_SEC_CONCEPTS`, debt families, `select_mutually_exclusive_debt`,
`CASH_CONCEPTS_UNSUPPORTED`), `data/filing_facts.py` (`FilingFactObservation.issues/validate`),
`analysis/sec_evidence_ingestion.py` (`SecIngestionResult.qualified`, `_reconciliation_context`),
`analysis/evidence_context_builder.py` (`reconcile_annual_history_for_context`).

## 4. Architecture and provenance findings

- **`resolve_concept` is the sole concept-resolution authority.** `compose_observation`
  always builds the `ConceptIdentity` via `concept_identity_from_observation` (which runs the
  full M2 gate `issues()` — `validate()` is an alias of `issues()`) and always calls
  `resolve_concept`; there is no alternate path. A corrupted catalog definition is refused
  by `resolve_concept` (`IDENTITY_DEFINITION_NAMESPACE_MISMATCH`), proving the metric mapping
  is not accepted merely because `concept_metric` maps the name.
- **`concept_metric` / `ALLOWED_SEC_CONCEPTS` consistent.** Every `ALLOWED_SEC_CONCEPTS`
  name and every debt-family concept is catalogued (`catalog_missing: []`); the import-time
  priority assertion (`RuntimeError` if a priority list drifts outside `ALLOWED_SEC_CONCEPTS`)
  is real and prevents unsupported mappings.
- **Provenance (F1):** the composer cannot distinguish an independently fetched SEC fact
  from a caller-constructed `FilingFactObservation` whose fields pass the M2 gate. This is the
  **existing M2 trust model**, not a T55-introduced bypass — the composer applies the *full*
  M2 gate. Independence is established only by `SecIngestionResult.independent` (real-client
  requirement) at the ingestion layer. See F1.
- **No hidden qualification authority.** The composer exposes no `qualified`/`final_status`/
  `solved` field; the only textual mentions are in the module docstring. It is **unwired**
  (only the test imports it).

## 5. Concept-mapping adversarial results

| Case | Result |
|---|---|
| Unknown concept | `unknown_concept` |
| Recognized→unrelated concept | `unknown_concept` |
| Corrupted catalog def (namespace mismatch) | `refused_concept` (`IDENTITY_DEFINITION_NAMESPACE_MISMATCH`) — `resolve_concept` enforced |
| Caller supplying a pre-resolved decision | impossible — `compose_observation` takes a fact, not a decision |
| Conflicting concepts (same metric+period, diff value) | `ambiguous_selection` (excluded) |
| Duplicate distinct values | `ambiguous_selection` (excluded) |
| Unsupported cash (combined/restricted) | `refused_concept` (`CASH_CONCEPT_UNSUPPORTED`) |

## 6. Unit / currency / period / filing findings

`EUR`, `shares`, `USD millions`, segment frame → `unit_incompatible` / `dimensional_context_unsupported`. Bad CIK, bad accession, `filed == period_end`, missing availability → `missing_metadata`. Non-annual duration fact → `non_annual` (excluded + recorded, not silently skipped). NaN/inf value → refused by the M2 value guard. No silent zero, no favourable-first selection (selection is deterministic by explicit priority index within a metric).

## 7. Debt / cash regression results

- Family A (current total + noncurrent) → `debt_ok: True`; Family B (short-term + current LTD + noncurrent) → `True`.
- Overlap (current total + short-term), LT-total + current portion, duplicate-in-family → `debt_family_violation` (refused). T43/T45 reused verbatim.
- Valid zero debt → `True`. Unsupported cash → refused. Missing cash → omitted (not zero).
- **F2:** a **negative** SEC debt component (e.g. `DebtCurrent = -50`) → `debt_ok: True` (accepted). See F2.

## 8. End-to-end qualification-boundary findings

- `extract_facts → compose_metric_observations → _reconciliation_context → reconcile_annual_history_for_context` with an aligned provider → reconciliation `ok: True`; **`SecIngestionResult.qualified` is `False`**.
- Mismatched provider (operating income = pretax 50B vs SEC 30B) → reconciliation refused.
- `SecIngestionStatus` contains no `SOLVED`/`QUALIFIED`; success is `EVIDENCE_READY_UNQUALIFIED`.
- The composer is not consumed by any report/dashboard/benchmark/telegram path (unwired).
- **Serialization (F3):** `CompositionResult`/`ComposedObservation` are **not picklable** (embedded `MappingDecision` holds a `mappingproxy`), so there is no serialization-based authority upgrade; `as_dict()` is the JSON-safe path.
- **Missing metric (F4):** a missing material metric is **omitted** (not zero) by the composer; the `MATERIAL_INPUTS` refusal lives in the ingestion (`INCOMPLETE_ANNUAL_FACTS`).
- **Limitation:** production ingestion is not wired, so "forged fact cannot become independently verified" is enforced only at the ingestion's `independent`/real-client gate — not by the composer (F1).

## 9. Test execution and exact counts (independently run)

| Group | Result |
|---|---|
| `tests/test_t55_sec_concept_mapping_composer.py` | **42 passed** |
| Accepted controls (T51/T49/T33/T35/T37×5/T39/T41/T43/T47×3/T18) + T55 | **426 passed** |
| Top-level + stress + t10 (`--ignore=tests/audit`) | **3159 passed / 23 skipped** |
| `tests/audit/` | **1673 passed / 3 skipped** |
| **Total** | **4832 passed / 26 skipped / 0 failed** |

Baseline 4790 + 42 new T55 = 4832 — **no baseline change**. No T55 test is skipped/xfailed (the single "skip" token is a comment). No existing test/production file was modified by T55 (md5 + grep verified). ruff `E4,E7,E9,F` on both new files: **All checks passed**.

## 10. Findings

### F1 — MEDIUM (latent): composer maps caller-constructed facts (independence not verified)
- **Location:** `analysis/sec_concept_mapping_composer.py::compose_observation` (trusts `concept_identity_from_observation` → `FilingFactObservation.issues()`); `data/filing_facts.py` (`validate()` == `issues()`).
- **Reproduction:** construct a `FilingFactObservation` directly with valid-looking fields → `compose_observation` returns `ComposedObservation` (`exact`).
- **Impact:** the composer cannot distinguish fetched vs constructed facts. Not a false-SOLVED (the composer never qualifies); independence is the ingestion's `independent` flag.
- **Containment:** `qualified=False`; unwired.
- **Required correction (wiring, M1/M2):** compose only facts from an `independent=True` SEC fetch; do not treat a mapping/reconciliation as independence.

### F2 — MEDIUM (latent; future HIGH): negative SEC debt component accepted
- **Location:** `analysis/sec_concept_mapping_composer.py::_select_debt` → reused `analysis/metric_reconciliation.py::select_mutually_exclusive_debt` (no value/sign guard; the T45 `IMPLAUSIBLE_VALUE` guard lives in `reconcile_material_metrics`, not called here).
- **Reproduction:** compose `DebtCurrent = -50` + `LongTermDebtNoncurrent = 150` → `debt_selection_ok is True`.
- **Impact:** when wired to the EV→equity bridge, a negative debt would distort net debt. Currently latent (debt not in the annual six-driver reconciliation; composer unwired; `qualified=False`).
- **Required correction (Role A repair):** add a non-negative/finite guard to the composer's debt path (or to `select_mutually_exclusive_debt`).

### F3 — LOW: composer result not picklable
- **Location:** `CompositionResult` embeds `MappingDecision` (holds a `mappingproxy`).
- **Impact:** no serialization attack surface (pickling fails); result not persistable via pickle. `as_dict()` is JSON-safe.
- **Correction:** document `as_dict()` as the serialization path (no action required for correctness).

### F4 — LOW: missing material metric omitted by composer
- **Location:** `compose_metric_observations` (omits absent metrics; `MATERIAL_INPUTS` enforced only in `sec_evidence_ingestion`).
- **Impact:** none while unwired; the ingestion's `INCOMPLETE_ANNUAL_FACTS` refuses a missing material metric.
- **Correction:** ensure the ingestion `MATERIAL_INPUTS` gate runs on the composer's `annual` when wired.

## 11. Claims verification table

| Role A claim | Status |
|---|---|
| New composer is the only new production module | **Verified** (other 3 new files are test/progress/report) |
| `evidence_context_builder.py` / `metric_reconciliation.py` not modified by T55 | **Verified** (md5 unchanged) |
| `resolve_concept` is the sole concept-resolution authority | **Verified** (corrupted-catalog refusal enforced) |
| T43/T45 debt-family rules reused without semantic change | **Verified** (A/B ok; overlap/LT-total/duplicate refused) — inherits F2 gap |
| Unsupported cash concepts remain refused | **Verified** |
| All supported concepts have complete mapping decisions + provenance | **Verified** (catalog complete; identity → `exact` + fingerprint) |
| 42 new tests cover positive/negative/mutation/end-to-end | **Verified** |
| Composer exposes no qualification authority | **Verified** |
| `SecIngestionResult.qualified` remains structurally false | **Verified** |
| No ingestion wiring / signer / M5 introduced | **Verified** (unwired; no signer; no M5) |

## 12. Production blockers (unchanged)

1. **M1/M2 wiring** — composer not wired into `ingest_sec_evidence`; independence gating (F1) required at wiring.
2. **F2 sign guard** — required before wiring the debt/balance-sheet path.
3. **M3 (TTM + balance-sheet extraction)** — not built; the composer's debt/cash mapping is validated but not consumed.
4. **M4 (production signer)** — `UNAVAILABLE_NO_KEY`; no key provisioned.
5. `SecIngestionResult.qualified` structurally `False`; no path to `QUALIFIED`/`SOLVED`.

## 13. Decision

T55 is **accepted as a mapping component** (correct fail-closed refusals, authorities reused, no qualification authority, unwired, baseline intact). **Required amendments before production wiring:**
- **F2 (Role A repair):** add a non-negative/finite guard to the composer's debt path.
- **F1 (wiring):** compose only `independent=True` facts; do not conflate mapping/reconciliation with independence.
- **F3/F4:** documentation / ensure `MATERIAL_INPUTS` runs on the composer output when wired.

No false-SOLVED reproducer exists (the composer never qualifies). Production Readiness remains **BLOCKED**; M5 remains **PROHIBITED**.

---

*Detailed command logs are retained in the audit session; verbose outputs are not reproduced here.*

**Report SHA256:** `ddd1ed17822d0ba5df8f37b9ec9b8e3725ce293007d2521f97b93fe92575e829`
