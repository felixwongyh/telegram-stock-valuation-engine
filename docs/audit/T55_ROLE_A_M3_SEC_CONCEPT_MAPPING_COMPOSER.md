# T55 — Role A: M3 SEC Concept-to-Metric Mapping Composer

**Role:** Role A (implementation). For independent Role B review.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

**Status:** T55 implementation complete — pending independent Role B review.
**Production Readiness:** BLOCKED (unchanged). **M5:** PROHIBITED.

---

## 1. Existing architecture findings

- **M3 resolver** — `data/sec_concept_resolver.py`:
  `resolve_concept(MappingEvidence) -> MappingDecision`; types
  `ConceptIdentity`, `ConceptDefinition`, `MappingRule`, `MappingEvidence`,
  `MappingDecision`, `MappingStatus` (EXACT/ACCEPTED/AMBIGUOUS/REFUSED);
  bridge `concept_identity_from_observation(FilingFactObservation, ...) -> (ConceptIdentity, codes)`
  (M2 provenance gate stays authoritative; builds `qname = concept if ":" in concept else f"{taxonomy}:{concept}"`).
  us-gaap namespace = `http://fasb.org/us-gaap/2023`, taxonomy `us-gaap`, version `2023`.
- **Canonical table** — `analysis/metric_reconciliation.py`:
  `CanonicalMetric`, `ALLOWED_SEC_CONCEPTS` (metric → frozenset of us-gaap local
  names), `concept_metric(concept)`, the T43/T45 debt families
  (`DEBT_CONCEPT_FAMILY`, `DEBT_FAMILY_METRIC`, `DEBT_REPRESENTATIONS`,
  `select_mutually_exclusive_debt`), `CASH_CONCEPTS_UNSUPPORTED` (T41 RA-1),
  `observation_from_fact`, `MetricObservation`.
- **Ingestion** — `analysis/sec_evidence_ingestion.py`:
  `client.fetch_companyfacts → extract_facts → _select_annual` (**uses
  `concept_metric` directly**) `→ _reconciliation_context →
  reconcile_annual_history_for_context → SecIngestionResult`. `qualified` is
  structurally `False`; success returns `EVIDENCE_READY_UNQUALIFIED` with reasons
  `AWAITING_M3_MAPPING_COMPOSER` / `AWAITING_PRODUCTION_SIGNER`.
- **Gap (T55 scope):** the ingestion maps concept→metric via `concept_metric`
  only; it does **not** compose a per-fact `MappingDecision` via `resolve_concept`.

---

## 2. New module design

New dedicated module **`analysis/sec_concept_mapping_composer.py`** (662 lines). It
is a *mapping* component: it produces canonical metric observations + full
`MappingDecision` provenance, and never qualifies a valuation.

Pipeline implemented (mirrors the required conceptual flow):

```
FilingFactObservation(s)
  → compose_observation(fact)                    # per fact
      • catalog lookup (us-gaap concept)
      • unit/currency + dimensional-frame checks
      • ConceptIdentity (M2→M3 bridge)
      • canonical metric via concept_metric
      • identity MappingRule + resolve_concept → MappingDecision
      • accepted → ComposedObservation | refused → ComposedRefusal
  → compose_metric_observations(facts)           # selection + T43/T45 debt
      • duration facts must be annual (10-K/20-F, 300-400d)
      • per metric/period: reject conflicting values, pick priority
      • debt families: select_mutually_exclusive_debt (verbatim)
  → CompositionResult{ annual, accepted, refusals, decisions, debt_selection_ok }
```

- **No competing authority:** the metric comes from the existing
  `concept_metric`; the priority lists are asserted (at import) to be subsets of
  `ALLOWED_SEC_CONCEPTS`; debt uses `select_mutually_exclusive_debt`; cash
  rejects `CASH_CONCEPTS_UNSUPPORTED`. The composer only *adds* the
  `resolve_concept` structural gate and the selection/refusal layer.
- **No circular import:** the composer imports `data.sec_concept_resolver`,
  `data.filing_facts`, `analysis.metric_reconciliation`. None import it back.
  The annual filter is *replicated* (not imported from `sec_evidence_ingestion`)
  so a future production wiring cannot create a cycle.
- **No production wiring (out of scope, §10):** the ingestion path is unchanged;
  `SecIngestionResult.qualified` remains structurally `False`.

---

## 3. Mapping rules and supported concepts

- **Catalog** `_CONCEPT_SPECS`: 52 us-gaap local concepts → `(period_type,
  balance)`; built into `ConceptDefinition(qname=us-gaap:<local>, namespace=
  http://fasb.org/us-gaap/2023, taxonomy=us-gaap, version=2023,
  data_type=monetaryItemType, unit=USD, dimensions=())`.
  Covers the required metrics: revenue, operating income, pretax, net income,
  income tax, D&A, capex, change-in-NWC (direct facts only), gross debt
  components, cash, short-term investments, finance lease.
- **Priority** `_METRIC_CONCEPT_PRIORITY` (explicit, ordered) for the non-debt
  metrics; **debt** uses the T43/T45 family tables. Every priority list is
  asserted ⊆ `ALLOWED_SEC_CONCEPTS[metric]`.
- **Derived metrics not fabricated:** change-in-NWC only from a *direct* tagged
  fact (`IncreaseDecreaseInOperatingCapital` / `IncreaseDecreaseInWorkingCapital`);
  FCF is never mapped from an unrelated concept; `CASH_CONCEPTS_UNSUPPORTED` and
  the debt-total concepts are refused (T41/T43/T45 preserved).
- **Test** `test_every_allowed_concept_is_catalogued` proves catalog coverage.

---

## 4. MappingDecision behaviour

For a recognized concept the composer builds `MappingEvidence(source_identity=
<from fact>, source_definition=<catalog>, target_candidates=(<catalog>,),
rules=(<identity rule>,))` and calls `resolve_concept`. For an identity mapping
(source qname == target qname, same definition) the decision is **EXACT**, with
the rule id `t55:<metric>:<local>`, the checked structural attributes, reason
codes (none), and a stable `fingerprint()`. `ComposedObservation.as_dict()`
records metric, concept, namespace, unit, period_end, accession, cik, form, rule
id/rationale, priority, mapping status and mapping fingerprint.

---

## 5. Ambiguity and refusal handling (fail-closed)

| Situation | Status |
|---|---|
| Concept not in catalog | `UNKNOWN_CONCEPT` |
| `concept_metric` returns None | `METRIC_UNRECOGNISED` |
| `resolve_concept` REFUSED / AMBIGUOUS | `REFUSED_CONCEPT` / `AMBIGUOUS_CONCEPT` (+ decision) |
| Combined/restricted cash | `REFUSED_CONCEPT` (`CASH_CONCEPT_UNSUPPORTED`) |
| Unit / currency ≠ USD | `UNIT_INCOMPATIBLE` |
| Dimensional frame | `DIMENSIONAL_CONTEXT_UNSUPPORTED` |
| M2 identity unbuildable (CIK/accession/period/availability) | `MISSING_METADATA` |
| Duration fact not annual (10-K/20-F, 300-400d) | `NON_ANNUAL` |
| Two distinct values for one metric+period | `AMBIGUOUS_SELECTION` (excluded) |
| Overlapping/ambiguous debt families | `DEBT_FAMILY_VIOLATION` |

No silent skip, no zero substitution, no provider value as SEC evidence. A
refusal is recorded explicitly and the period is excluded (never guessed).

---

## 6. Provenance preservation

Each `ComposedObservation` keeps the original `FilingFactObservation` (CIK,
accession, form, period_start/end, unit, frame) plus the `MappingDecision`
(fingerprint + full audit dict). Amended/restated filing identity, currency,
period and units are carried by the fact's `SecProvenance`; the composer never
re-tags a fact. The `annual` output preserves the existing
`metric → facts(newest first)` shape so the existing reconciliation consumes it
unchanged.

---

## 7. Tests — positive & negative

`tests/test_t55_sec_concept_mapping_composer.py` — **42 tests, all pass**
(real composer + real reconciliation; no mocks of the production path):

- **Positive:** each supported concept maps (parametrized, 10); alternative
  revenue concepts (5); provenance preserved; `MappingDecision` complete
  provenance (rule id, target qname, checked attributes, fingerprint,
  binding evidence); every `ALLOWED_SEC_CONCEPTS` name catalogued.
- **Negative:** unknown concept; unsupported cash; wrong unit; wrong currency;
  wrong CIK; wrong accession; period-end substitution; missing availability;
  dimensional context; non-annual form excluded+recorded; conflicting concepts;
  duplicate distinct values; overlapping debt family; valid debt representation
  accepted; ambiguous total long-term debt.
- **Mutation/adversarial:** recognized→unrelated; remove identity field; alter
  period; alter unit; introduce conflicting concepts; provider-only observation
  (dict/object/None) is not SEC evidence.

---

## 8. End-to-end results

`TestEndToEnd` builds a realistic companyfacts payload (2 annual periods × 6
drivers), runs `extract_facts → compose_metric_observations → _reconciliation_context
→ reconcile_annual_history_for_context`:

- **aligned provider** → the six annual drivers present (newest first), the real
  reconciler returns `ok is True`.
- **provider operating income = pretax (50B vs SEC 30B)** → reconciler returns
  `ok is False` (the composer feeds the real reconciler; no pass-through).
- **mapping never qualifies:** the composer result carries no `qualified` /
  `final_status`; `SecIngestionResult.qualified` is structurally `False`.

---

## 9. Historical regression results

New module + new test only; **no production source changed** (verified md5:
`evidence_context_builder.py` `6b49d8b8…`, `metric_reconciliation.py` `c1cd3ed4…`,
unchanged). Full suite (chunked):

| Chunk | Result |
|---|---|
| Top-level `tests/` (excl. stress/audit) | **2976 passed** (2934 + 42 T55) / 22 skipped |
| `tests/audit/` (T33/T35/T37/T39/T41/T43/T47/T54 controls) | **1673 passed** / 3 skipped |
| `tests/stress/` (excl. t10) | **165 passed** / 1 skipped |
| `tests/stress/test_t10_mutation.py` | **18 passed** |
| **Total** | **4832 passed / 0 failed / 26 skipped** |

Baseline was **4790 passed / 0 failed / 26 skipped**; +42 = 4832. **No baseline
change**; every discrepancy is the new T55 test file. Accepted controls
(T51+T49+T33/T35/T37×5/T39/T41/T43/T47×3/T18) + T55 = **426 passed**.

---

## 10. Changed-file list / diff summary

- **New:** `analysis/sec_concept_mapping_composer.py` (662 lines),
  `tests/test_t55_sec_concept_mapping_composer.py` (447 lines, 42 tests),
  `docs/audit/T55_PROGRESS.md`, this report.
- **Modified production/test:** none. (The working tree still shows the
  pre-existing uncommitted T47/T49/T51/T53 changes; their md5 is unchanged.)
- ruff `E4,E7,E9,F` on both new files: **All checks passed**.

---

## 11. Remaining M1–M4 blockers (unchanged)

Production Readiness remains **BLOCKED**:

1. **M1/M2 (ingestion wiring):** the composer is not yet wired into
   `ingest_sec_evidence` (out of T55 scope). The ingestion still maps via
   `concept_metric` and returns `AWAITING_M3_MAPPING_COMPOSER`.
2. **M3 (TTM + balance-sheet extraction):** TTM SEC extraction and SEC
   balance-sheet extraction are not built; the composer's debt/cash mapping is
   validated but not yet consumed by a TTM/BS reconciler.
3. **M4 (production signer):** `production_signer_status` is `UNAVAILABLE_NO_KEY`;
   no production signing key provisioned (out of scope).
4. Qualification boundary: `SecIngestionResult.qualified` is structurally
   `False`; no path to `QUALIFIED`/`SOLVED` exists.

---

## 12. Confirmation — no production qualification authority introduced

- The composer is a **mapping** component; it exposes **no** `qualified`,
  `final_status`, `SOLVED` or `QUALIFIED` field and writes none.
- `SecIngestionResult.qualified` is **unchanged** (structurally `False`).
- No production source, qualification gate, threshold, or economic standard was
  modified. No ingestion wiring, no signer, no KMS/HSM, no M5.
- It reuses (does not duplicate) `concept_metric`, `ALLOWED_SEC_CONCEPTS`, the
  T43/T45 debt families, `select_mutually_exclusive_debt` and
  `CASH_CONCEPTS_UNSUPPORTED`; the `resolve_concept` resolver is the sole
  concept-resolution authority.

---

### Test commands and results

```
pytest tests/test_t55_sec_concept_mapping_composer.py                      -> 42 passed
pytest <T51+T49+T33/T35/T37x5/T39/T41/T43/T47x3/T18> + T55                 -> 426 passed
pytest tests/ --ignore=tests/stress --ignore=tests/audit                   -> 2976 passed / 22 skipped
pytest tests/audit/                                                        -> 1673 passed / 3 skipped
pytest tests/stress/ --ignore=t10                                          -> 165 passed / 1 skipped
pytest tests/stress/test_t10_mutation.py                                   -> 18 passed
ruff check --select E4,E7,E9,F <new files>                                 -> All checks passed
```

**Report SHA256:** recorded below (of the body above).

**Report SHA256 (of the body above):** `4b7bbcace46b02f1827c839a26776fc8aa989974f2960ebe7431d01194533d1c`
