# T202 Progress — Fail-Closed SEC Submissions Accession Binder (Tier 1)

## Verdict: PARTIAL — binder implemented + tested; production wiring deferred (documented blocker)

## Baseline
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD before `d4d8327f4e2773ae789a169cef686323b6ca3a49` (unchanged as start).

## Delivered
- `analysis/submissions_accession_binder.py` (new): `SubmissionsAccessionBinder` / `bind_observations` / `BindingResult` / `ObservationBinding` / `BindingStatus`. Tier-1 exact metadata match `(accession, form, filingDate, reportDate)` + CIK; recent + historical `filings.files` shards; every failure fail-closed; one failure refuses the bundle; no provenance minted.
- `analysis/sec_evidence_ingestion.py`: additive `SecIngestionStatus.SUBMISSIONS_BINDING_FAILED` + `SecIngestionResult.submissions_binding` field (default None). **Wiring reverted** (see blocker).
- `tests/test_t202_submissions_accession_binder.py` (new): 18 tests.

## Blocker (why wiring deferred)
Gating the binder on `independent=True` inside `ingest_sec_evidence` refuses the existing genuine-provenance tests (`tests/test_t64_sec_evidence_bridge.py`) which build an `independent=True` result from a fake client that serves **no** Submissions payload → `ACCESSION_NOT_IN_SUBMISSIONS` → `RECONCILIATION_REFUSED`, breaking 34 tests. Wiring must be paired with a Submissions-aware production client/fixture. The binder is delivered as an additive, fully-tested module (no behaviour change to existing paths) rather than shipping a half-wired default that regresses the provenance boundary tests.

## Tests
- `pytest tests/test_t202_submissions_accession_binder.py` → **18 passed**.
- `pytest test_t47 + t59 + t64 + t195 + t196 + t197` → **125 passed** (confirms the revert preserved existing behaviour).
- Ruff `E4,E7,E9,F` on changed files → **All checks passed!**

## Remaining
- Wire binder into `ingest_sec_evidence` with a Submissions-aware client (T202 follow-up).
- Tier 2 fact-level authenticity.
- Production signer (`UNAVAILABLE_NO_KEY`).
