# T195 — Genuine SEC Balance-Sheet Producer: Narrow Production Integration

**Role:** Role A (implementation). Authorized source change: `analysis/sec_evidence_ingestion.py`; new test file; docs.
**Principle:** No new SOLVED. No new QUALIFIED. No relaxation of trust boundaries.

## Verdict: FIXED — GENUINE BALANCE-SHEET PRODUCER INTEGRATED

## 1. Baseline
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD before `aa7654bcd60a0875e225fbf73562b6d9822082f5` (parent of this change).
- Pre-existing untracked T161–T194 audit docs preserved.

## 2. Existing data path (inspected)
- `data/sec_edgar_client.py::SecEdgarClient.fetch_companyfacts` → `SecOutcome.json()` (real payload).
- `analysis/sec_evidence_ingestion.py::ingest_sec_evidence` → `extract_facts(payload, source_evidence_id, source_sha256, expected_cik)` → `extraction.observations` (FilingFactObservation with `SecProvenance`).
- `analysis.sec_concept_mapping_composer.compose_metric_observations` → `CompositionResult` (`.annual` duration facts + `.accepted` ComposedObservations incl. instant balance-sheet metrics; debt families validated).
- `analysis/evidence_context_builder.py` builds `ValuationEvidenceContext(facts=dict(observations))`; `_balance_sheet_sec_observations` reads `balance_sheet:<metric>:<period>` keys → `observation_from_fact` → `reconcile_balance_sheet_for_context` → `select_balance_sheet_snapshot` (T183/T185/T188/T191/T193).
- **Gap found:** production built only `annual:` context keys; no producer emitted `balance_sheet:` keys, so `reconcile_balance_sheet_for_context` always saw no balance-sheet SEC facts. That is the T195 target.

## 3. Producer implemented (`analysis/sec_evidence_ingestion.py`)
- `BALANCE_SHEET_CONTEXT_METRICS` = {CASH_AND_EQUIVALENTS, SHORT_TERM_INVESTMENTS, FINANCE_LEASE_LIABILITY} ∪ `DEBT_FAMILY_METRIC.values()` — exactly the metrics `reconcile_balance_sheet_for_context` consumes. No new concepts/semantics.
- `_balance_sheet_context_facts(composition)` — pure function of the M3 `CompositionResult`:
  - iterates `composition.accepted`; emits `balance_sheet:<metric.value>:<period_end>` → the original `FilingFactObservation`;
  - **only** supported balance-sheet metrics;
  - **only** `classify_form(prov.form) is AmendmentRole.ORIGINAL` (never amendment/unknown; T188 re-checks downstream);
  - provenance (`cik/accession/form/period_end/availability/unit/source hash`) carried **unmodified** — never reconstructed from caller values, zero-filled, summed across accessions, or period-substituted.
- Merged into `SecIngestionResult.observations` on the NO_ANNUAL_FACTS, INCOMPLETE_ANNUAL_FACTS, and EVIDENCE_READY/RECONCILIATION paths. The `independent` flag and the production provenance capability are unchanged (a caller-supplied client stays `independent=False`).

## 4. Provenance propagation (probe)
Payload (annual + balance-sheet facts, one 10-K accession) → `ingest_sec_evidence(..., client=_client(payload))`:
- `balance_sheet:` keys: `cash_and_equivalents`, `short_term_borrowings`, `current_portion_long_term_debt`, `long_term_debt` (each `2023-09-30`).
- Each fact: `form=10-K`, `accession_number=0000320193-23-000001`, `cik=0000320193`, `period_end=2023-09-30`, `unit=USD`, `amendment_role=original`.
- `result.independent == False` (injected client). No QUALIFIED status.

## 5. Snapshot enforcement (unchanged, downstream)
T183 (single accession/issuer/cutoff), T185 (exact period), T188 (ORIGINAL-only), T191 (financial-statement forms), T193 (same-accession single form) run in `select_balance_sheet_snapshot` on the produced facts. The producer grants no authority; it only makes the real SEC balance-sheet facts reachable to those gates.

## 6. Changed files
- `analysis/sec_evidence_ingestion.py` (producer + import + three merge points).
- `tests/test_t195_balance_sheet_producer.py` (new, 9 tests).
- `docs/audit/T195_GENUINE_BALANCE_SHEET_PRODUCER.md` (this), `docs/audit/T195_PROGRESS.md`.

## 7. Tests
- `pytest tests/test_t195_balance_sheet_producer.py` + T193/T191/T188/T183/T185 + T59/T64/T47/T169 ingestion/bridge → **218 passed**.
- Ruff `E4,E7,E9,F` on changed files → **All checks passed!**
- Full suite: run in background; see T195_PROGRESS for the final count.

## 8. Qualification / attestation behavior
- The producer emits balance-sheet facts but the ingestion result is never `EVIDENCE_READY_QUALIFIED`; production attestation is unchanged (still absent). Missing genuine evidence → `UNAVAILABLE_NO_EVIDENCE`/UNQUALIFIED.
- Emitting balance-sheet observations does not bypass any attestation/qualification gate.

## 9. False-SOLVED analysis
- No new SOLVED/QUALIFIED path: the producer only forwards provenance-validated facts to the existing selector + qualification gates.
- Amendments/unknown roles are not emitted (producer ORIGINAL filter + T188); mixed forms refused by T193; cross-accession/cross-period refused by T183/T185.
- No fabricated/mixed evidence: provenance is the extraction's, not caller-supplied.

## 10. Remaining blockers
- Production attestation/signer remains absent (out of scope). SEC cryptographic authenticity not claimed. A live SEC connection is not exercised by the offline fixtures.
