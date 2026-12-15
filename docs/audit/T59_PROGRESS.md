# T59 — PROGRESS (M3 composer wired into SEC annual ingestion)

**Task:** Role A — wire the accepted T55/T57 M3 composer into the real SEC annual
ingestion path. **Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

## Current call graph — BEFORE T59

```
ingest_sec_evidence(data, cutoff, client, ...)
  ├─ require_real_client: isinstance(client, SecEdgarClient)   (F1 provenance)
  ├─ resolve/validate CIK (data.cik / cik / resolver; conflict → CIK_MISMATCH)
  ├─ client.fetch_companyfacts(cik) -> outcome(json, sha256, source_id)
  ├─ data.filing_facts.extract_facts(payload, expected_cik=...)  (M2; CIK-checked)
  ├─ _select_annual(observations)          <-- DIRECT concept→metric (bypasses M3)
  ├─ MATERIAL_INPUTS completeness check
  ├─ _reconciliation_context(annual, data)
  ├─ reconcile_annual_history_for_context(data, ctx)   (T37/T39/T41/T49/T51)
  └─ SecIngestionResult(EVIDENCE_READY_UNQUALIFIED | refusals)   .qualified == False
```

`_select_annual` used `concept_metric(concept)` directly; the M3 composer
(`compose_metric_observations`) was NOT on the production path (status reason was
`AWAITING_M3_MAPPING_COMPOSER`).

## Call graph — AFTER T59

```
ingest_sec_evidence(data, cutoff, client, ...)
  ├─ require_real_client: isinstance(client, SecEdgarClient)   (F1 provenance — unchanged)
  ├─ resolve/validate CIK                                       (unchanged)
  ├─ client.fetch_companyfacts(cik) -> outcome                  (unchanged)
  ├─ data.filing_facts.extract_facts(payload, expected_cik=...) (M2 — unchanged)
  ├─ CUTOFF/AVAILABILITY gate: drop facts with availability > cutoff   (NEW, fail-closed)
  ├─ analysis.sec_concept_mapping_composer.compose_metric_observations(obs)  (M3 — NEW)
  │     -> annual (6 drivers, newest first), refusals, debt_selection_ok
  ├─ MATERIAL_INPUTS completeness check (on composer.annual)
  ├─ _reconciliation_context(annual, data)                      (unchanged)
  ├─ reconcile_annual_history_for_context(data, ctx)            (unchanged)
  ├─ debt_selection_ok is False -> refusal reason DEBT_SELECTION_REFUSED   (NEW)
  └─ SecIngestionResult(..., debt_selection_ok, composition_refusals)      .qualified == False
```

`_select_annual` is retained (T49/T51 import it) but is now documented LEGACY and
is NOT called by production ingestion.

## Steps completed

1. Inspected `sec_evidence_ingestion.py` (399→465 lines), `sec_concept_mapping_composer.py`
   (712), `metric_reconciliation.py`, `data/filing_facts.py` (`FilingFactObservation`,
   `extract_facts`), `build_qualification_context`, and T47/T49/T51/T55/T57 tests.
2. Confirmed the composer's `annual` has the same shape as `_select_annual`
   (`metric -> tuple, newest first`) and yields all 6 drivers for the T47 fixtures
   (probe: `full_annual` → 5 drivers + debt_ok=True; `aligned` → 6 drivers + debt_ok=None).
3. Integrated M3 (only production file changed: `analysis/sec_evidence_ingestion.py`):
   - added `import datetime`; `SecIngestionResult.debt_selection_ok` +
     `composition_refusals` (+ `as_dict`).
   - cutoff/availability gate (drops facts with `availability > cutoff`).
   - `compose_metric_observations(observations_for_composition)` replaces `_select_annual`.
   - debt-selection fail-closed (`DEBT_SELECTION_REFUSED`).
   - success reason `AWAITING_M3_MAPPING_COMPOSER` → `M3_MAPPING_COMPOSED`.
4. New tests `tests/test_t59_m3_sec_ingestion_integration.py` (31).
5. Mutation-verified: disabling the debt gate → 3 fail; bypassing M3 (`_select_annual`)
   → 9 fail; restored + sha256 verified.
6. Regression: targeted 400; top 3037/22; audit 1673/3; stress-excl-t10 165/1; t10 18
   → **4893 passed / 0 failed / 26 skipped** (baseline 4862 + 31).
7. Ruff `--select E4,E7,E9,F` on changed files → All checks passed.
8. Report: `docs/audit/T59_ROLE_A_M3_SEC_INGESTION_INTEGRATION.md`.

## Status

**T59 implementation complete — pending independent Role B review.**
Production Readiness: **BLOCKED** · M5: **PROHIBITED**. No commit/push/PR/deploy.

## Files touched

- `analysis/sec_evidence_ingestion.py` (production — only one changed; untracked T47 file)
- `tests/test_t59_m3_sec_ingestion_integration.py` (new)
- `docs/audit/T59_PROGRESS.md` (this file) + `docs/audit/T59_ROLE_A_M3_SEC_INGESTION_INTEGRATION.md`
- Composer (`analysis/sec_concept_mapping_composer.py`) NOT modified (md5 `dafca3d2…`).
