# T23 — Production Qualification Remediation

Task: make production qualification authoritative, fail-closed, and recomputed
rather than trusted from `rd_status`.

Governing rule: 宁可少一只 Solved，也不能多一只错误的 Solved。

## Delivered

### 1. One final qualification engine

New `analysis/final_qualification.py`:

* `FINAL_QUALIFICATION_SCHEMA = "t23-final-qualification-v1"`
* `FinalStatus`
* `FinalQualification` with serialized gate evidence and blockers
* `evaluate_final_qualification(facts)`

The engine recomputes the decision from evidence. It does not accept a
pre-existing `SOLVED` label as proof.

Mandatory gates: eligibility, numerical, economic, financial, evidence,
price_basis.

### 2. Wiring into every surface

* `models/base.run()` attaches `final_qualification` / `final_status` to every
  model result breakdown; solver `status` remains separate.
* `models/router.run_all()` accepts `valuation_cutoff`,
  `qualification_context`, `qualification`.
* `benchmark/collector._finalize_facts()` attaches the decision to every fact,
  including fetch failures and routed-out tickers.
* `benchmark/report._final_status()` delegates to the engine.
* `TickerReport.qualification` carries the serialized contract.
* `reporting/dashboard` renders the final qualification on ReverseDCF rows.

### 3. Fail-closed behavior

* Missing eligibility, numerical metadata, economic validity, M1–M5 evidence or
  a verified price basis cannot yield `SOLVED`.
* Malformed evidence cannot authorize.
* `price_qualification = blocked` is `DATA_ERROR`; `unverifiable` is
  `UNQUALIFIED`.
* Currency mismatch is `DATA_ERROR` before any `APPROXIMATE` label can be read
  as a valuation.
* A stored non-SOLVED final status is never overwritten.
* A cached `SOLVED` status with failed gates remains not-SOLVED.

### 4. Legacy/cached records

Records without the current schema are requalified if complete inputs exist;
otherwise they are `LEGACY_UNQUALIFIED`. The old `rd_status = "Solved"` string is
not evidence.

## Verification

### Full test suite

```
python -m pytest -q
4326 passed, 23 skipped, 10614 warnings in 91.32s
```

Exit code 0. The historical
`scripts/test_phase1_refactoring.py::test_share_count` collection error was
removed by renaming the module-level helper to `_test_share_count`; it is no
longer a pytest-collected test. This is a test-infrastructure rename, not a
weakened assertion.

### T19 50-stock replay

`docs/audit/T19_50_STOCK_TRIAL/raw_facts.json` replayed through the final
qualification:

* 0 rows published as `SOLVED`
* tally: 15 `LEGACY_UNQUALIFIED`, 10 `SOLVED_OUTSIDE_ECONOMIC_BAND`,
  4 `DATA_QUALITY_WARNING`, 3 `DATA_ERROR`, 9 `NO_SOLUTION_MATHEMATICAL`,
  9 `MODEL_NOT_APPLICABLE` = 50
* GE and NKE (previously false-SOLVED) are `DATA_ERROR`
* COST/DUK are not `SOLVED`
* Every row carries a qualification payload

### Current 50-stock snapshot

`benchmark/results/raw_facts.json` replayed through `benchmark.report`:

```
ticker_count: 50
status_tally:
  DATA_ERROR: 12
  MODEL_NOT_APPLICABLE: 9
  NO_SOLUTION_MATHEMATICAL: 9
  LEGACY_UNQUALIFIED: 15
  SOLVED_OUTSIDE_ECONOMIC_BAND: 5
```

The 15 previously `SOLVED` names are mathematically solved but have no
production M1–M5 evidence context in this frozen snapshot. They are
`LEGACY_UNQUALIFIED`, not `SOLVED`. Back-filling evidence that did not exist at
capture time would fabricate the very proof the task forbids.

Full artifact: `docs/audit/T23_QUALIFICATION_REMEDIATION/campaign_replay.json`.

### Mutation coverage

Updated the existing mutation harnesses to target the new production decision
point (`analysis/final_qualification.py`) instead of the removed report-local
branches. Representative high-risk mutants are still killed by public tests:

* out-of-band allowlist bypass
* missing convergence
* multiple roots
* non-finite residual

```
python -m pytest -q tests/audit/test_t16_mutation_audit.py tests/stress/test_t10_mutation.py
31 passed
```

### New T23 tests

`tests/test_t23_final_qualification.py` (22 tests) covers:

* all mandatory gates required for SOLVED
* missing/malformed evidence
* unavailable M1–M5 evidence
* unverifiable and blocked price basis
* legacy record behavior
* T19 cached false-SOLVED replay
* cached SOLVED cannot override failed gates
* stored blocking failure is preserved
* serialization round-trip
* input-order independence
* report row qualification payload
* direct model API is not final-SOLVED without evidence

## Residual risks

1. The 2026-11-23 snapshot has no production M1–M5 evidence context. Its 15
   mathematically solved names stay `UNQUALIFIED` until a new campaign captures
   evidence at the same observation time.
2. `LEGACY_UNQUALIFIED` is a distinct status. Consumers that hard-code only the
   old status list must add it; `benchmark/report` already exports it.
3. `FinalStatus.SOLVED` remains a value in the enum; the decision engine is the
   only place allowed to emit it for a new observation.
4. The old `rd_status` field remains for diagnostics and solver provenance. It
   is not an authorization signal.
