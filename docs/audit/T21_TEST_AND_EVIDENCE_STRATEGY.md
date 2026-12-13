# T21 — TEST AND EVIDENCE STRATEGY

## 1. Purpose and limits

This strategy defines how the proposed Option A architecture would be proven. No
implementation is authorized by T21. Passing these tests would not prove valuation
correctness or universal market safety; it would only prove the specified
invariants under the tested fault injections.

## 2. Critical invariants

| ID | Invariant | Evidence |
|---|---|---|
| INV-01 | Every completed valuation has one immutable `run_id` with input/output hashes | `valuation_runs`, `run_inputs`, `run_results` |
| INV-02 | A run cannot be marked COMPLETED without a persisted raw/normalized input and qualification verdict | DB transaction + snapshot manifest |
| INV-03 | A duplicate request key returns the existing run or an explicit duplicate result; it never creates a second completed run silently | unique constraint + request test |
| INV-04 | A provider timeout is recorded as unknown/retry, never as successful empty data | provider request row |
| INV-05 | A crash after DB commit but before Telegram send leaves a deliverable outbox row | outbox test |
| INV-06 | A Telegram send failure is retried without changing the valuation run | outbox test |
| INV-07 | A restored backup cannot lower the run high-water mark without explicit reconciliation | backup/restore test |
| INV-08 | A missing/corrupt raw snapshot blocks reproducibility, not silently produces a fresh valuation | snapshot integrity test |
| INV-09 | Qualification refusal is persisted and visible; no report is generated as if qualified | audit event + report status |
| INV-10 | Model/config version is stamped per run; mid-run changes cannot be attributed to the run | version fields |

## 3. Test layers

### Unit

- Canonical JSON/hash functions: stable ordering, no NaN/Infinity, exact round-trip.
- Provider timeout/error classification: unknown vs permanent vs rate-limited.
- Qualification status transitions: QUALIFIED/REJECTED/UNRESOLVED/MISSING.
- Run status transitions: QUEUED/RUNNING/COMPLETED/FAILED/ABSTAINED.
- Outbox chunk splitting/idempotency keys.

### Integration

- Telegram request → job row → provider → normalize → validate → model → report →
  DB transaction → outbox.
- Duplicate Telegram message ID → one run.
- Provider 429/500/timeout → retry/backoff; no success row.
- Snapshot replay: same raw snapshot + versions → same normalized hash and report
  hash (modulo explicitly excluded timestamps).
- Qualification context supplied/absent → expected status and audit record.

### Database transaction tests

- Crash before commit: no run row.
- Crash after commit before response: run row exists, outbox pending.
- Concurrent duplicate request: one unique run, other returns existing.
- SQLite busy/locked: bounded retry, no partial writes.
- Immutable completed run: update attempt rejected.

### Fault injection

| Scenario | Expected |
|---|---|
| Kill process before DB write | no completed run |
| Kill process during DB transaction | rollback; no partial run |
| Kill process after commit before Telegram | outbox pending; retry sends |
| Provider timeout before/after submission | unknown/retry; no empty success |
| Duplicate provider response | dedupe/hash; one logical input |
| Telegram send fails mid-chunks | outbox retries remaining chunks |
| Telegram succeeds, local ack fails | duplicate tolerated; run unchanged |
| Disk corruption | integrity check fails; restore required |
| Backup older than current | high-water mark check; manual reconciliation |
| Clock skew | cutoff validation; refuse invalid cutoff |
| Stale cache/frozen miss | refuse or refetch per policy; no silent substitution |
| Mid-run model version change | version stamp mismatch detected; rerun |

### Historical replay

- Replay a completed run from raw snapshot + normalized data + model/config
  versions.
- Compare input hash, normalized hash, model statuses, output hash, warning codes.
- Expected: identical for deterministic components; timestamp fields excluded by
  explicit canonicalization.
- Evidence: replay log + hash comparison.

### Backup/restore

- Create DB + snapshots, back up, add later runs, restore old backup into new
  instance.
- Expected: old backup cannot silently erase later runs; high-water mark mismatch
  detected; operator must reconcile.
- Verify row counts, hash manifests, and snapshot checksums.

### Concurrency

- Single-instance: two async requests for same ticker; DB serializes writes.
- Future multi-instance: two workers; DB unique key/lease required. Until then,
  multi-instance is not an accepted deployment mode.

## 4. Evidence retention

Each test run should retain:

- Test ID and code version.
- Seed/fixture identifiers.
- Input snapshot hash and raw artifact.
- Expected vs actual status/output.
- DB row IDs and audit event IDs.
- Failure logs without secrets.
- Backup manifest and restore verification result.

## 5. Acceptance criteria

| Criterion | Required evidence |
|---|---|
| INV-01/02 | DB schema + integration test; no completed run without inputs |
| INV-03 | duplicate request test |
| INV-04 | provider timeout test |
| INV-05/06 | crash/outbox test |
| INV-07 | backup/restore drill |
| INV-08 | snapshot corruption test |
| INV-09 | qualification refusal test |
| INV-10 | version-stamp test |

## 6. Existing test assets to reuse

- `tests/audit/test_t18_a04_valuation_qualification.py` — evidence qualification.
- `tests/audit/test_t18_a05_price_basis.py` — price basis.
- `tests/audit/test_t18_a08_cutoff_consistency.py` — single cutoff.
- `tests/audit/test_t18_a03_m5_snapshot_composer.py` — snapshot/fingerprint.
- `tests/test_snapshot_contract.py`, `tests/test_snapshot_freeze.py` — snapshot
  retention/freeze.
- `tests/test_data_provenance.py`, `tests/test_provenance_breakage.py` —
  provenance/algorithm version.
- `tests/test_determinism_contract.py`, `tests/test_golden_report.py` — determinism
  and regression.
- `tests/test_history_concurrency_stability.py` — existing concurrency behavior.
- `.github/workflows/ci.yml` — pristine CI + fixture integrity.

## 7. Known proof limitations

- Tests cannot prove financial data truth or future market behavior.
- Tests cannot prove all provider failure modes.
- SQLite tests do not prove PostgreSQL/multi-instance behavior.
- A hash proves content identity, not correctness.
- Passing tests do not prove production backup infrastructure or credential
  security.
- Exactly-once Telegram delivery is not claimed; at-least-once with duplicate
  tolerance is the target.

**T21 TEST AND EVIDENCE STRATEGY COMPLETE.**
