# T66 Progress — provenance boundary (A1) + real FinancialData currency test (A3)

## Completed
- Baseline: `agent/t18-a03-m5-phase1a-fix2`, HEAD `b85f8dd`, shallow; T64 hashes confirmed
  (ingestion `07cfe350…`, bridge `2561d834…`, test `3b74c756…`); T65 report present.
- A1: added private capability seal in `analysis/sec_evidence_ingestion.py`
  (`_PROVENANCE_SALT`, `_EvidenceProvenance`, `_composition_digest` covering values +
  decision, `verify_production_provenance`, `SecIngestionResult.provenance`); bridge
  gates on it (`BridgeStatus.PROVENANCE_INVALID`) after independent/reconciled checks.
- A3: `TestRealFinancialDataCurrencyRefusal` builds a genuine `FinancialData` and asserts
  the real refusal `CURRENCY:EVIDENCE_CURRENCY_MISSING` (no IdentityError).
- Tests: crafted-composition tests route through a test-only `_mutate` mint to keep
  exercising post-provenance gates; +10 T66 tests.

## Tests
- T64/T66 suite: 38 passed. SEC batch: 267. Qual/debt/report batch (+T64/T66): 487.
- Full: top-level 3104/22, audit 1673/3, stress 165/1, t10 18 →
  **4960 passed / 0 failed / 26 skipped** (T64 4950 + 10). Ruff E4,E7,E9,F clean.
- Mutation: M1 gate off → 5 fail; M2 digest ignores values → 1 fail; M3 verifier always
  True → 6 fail. Restored, sha verified.

## Final shas
- ingestion `bdd8f375895d6e8c8a34dc276ea81daa7fe5769748a4c209a7790c2f4b5606d9`
- bridge `2ebb5a6995136e998fc04484efce33f0353fc5ad6f3396833bea16f5afb6706d`
- test `cc52c6db94f0f5ca66f4f440b88ed3716620a20b1acee39be419e6853517440e`

## Final
- No live wiring, no signer, no TTM/BS, no M5. Production Readiness BLOCKED; live wiring
  NOT AUTHORIZED; M5 PROHIBITED. No commit/push/merge/PR/deploy.
- **T66 Role A complete — pending independent Role B review.**
