# T195 Progress — Genuine SEC Balance-Sheet Producer

## Status: implementation complete; focused + relevant regressions pass; full suite running.

## Verdict: FIXED — GENUINE BALANCE-SHEET PRODUCER INTEGRATED

## What changed
- `analysis/sec_evidence_ingestion.py`: `BALANCE_SHEET_CONTEXT_METRICS` + `_balance_sheet_context_facts(composition)` (ORIGINAL-only, supported balance-sheet metrics, provenance unmodified); merged into `SecIngestionResult.observations` on NO_ANNUAL/INCOMPLETE/success paths.
- `tests/test_t195_balance_sheet_producer.py` (new, 9 tests).
- `docs/audit/T195_GENUINE_BALANCE_SHEET_PRODUCER.md`, `docs/audit/T195_PROGRESS.md`.

## Evidence
- Probe: injected-client ingestion of annual+balance-sheet payload → `balance_sheet:` keys (cash/STB/current-LTD/LT-noncurrent) with `form=10-K`, `accession=0000320193-23-000001`, `cik=0000320193`, `period_end=2023-09-30`, `unit=USD`, `amendment_role=original`; `independent=False`.
- Tests: `pytest test_t195 + test_t193 + test_t191 + test_t188 + test_t183 + test_t185 + test_t59 + test_t64 + test_t47 + test_t169` → **218 passed**.
- Ruff `E4,E7,E9,F` on changed files → **All checks passed!**
- Full suite: background job; count recorded after completion.

## Constraints honored
- No protected file touched (valuation_qualification / fcf_evidence_bundle / nwc_derivation / quarterly_fact_normalizer / ttm_composer / test_valuation_qualification).
- No new SOLVED/QUALIFIED; producer grants no authority; attestation unchanged; missing evidence still UNQUALIFIED.
- Amendments not emitted (producer ORIGINAL filter + T188); mixed forms refused (T193); cross-accession/period refused (T183/T185).
- Caller-injected client remains `independent=False`.
