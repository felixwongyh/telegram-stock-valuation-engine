# T21 — IMPLEMENTATION ROADMAP

## 1. Scope

This roadmap proposes implementation of the Option A target architecture. It does
not authorize implementation, T20 Revision 23, Phase 2, or the 50-stock test.
Every phase requires separate project-owner authorization and independent review.

## 2. Phase overview

| Phase | Deliverable | Priority | Depends on | Risk |
|---|---|---|---|---|
| P0 | Approve target architecture and retention/RPO decisions | P0 | T21 review | Wrong scope |
| P1 | SQLite run/audit schema + migrations | P0 | P0 | Schema churn |
| P2 | Provider gateway request tracking + raw snapshot capture | P0 | P1 | Vendor licensing/rate limits |
| P3 | Immutable run recorder + input/output hashes + qualification audit | P0 | P1/P2 | Incomplete evidence |
| P4 | DB-backed job state + idempotency + crash recovery | P0 | P1/P3 | Duplicate work |
| P5 | Telegram delivery outbox + retry | P1 | P1/P4 | Duplicate messages |
| P6 | Backup/restore verification + retention | P0 | P1/P3 | History rollback |
| P7 | Optional PostgreSQL/multi-instance readiness | P2 | P6 | Premature complexity |
| P8 | Optional signing/KMS | P3 | P6 | Over-engineering |

## 3. Phase details

### P0 — Architecture approval and decisions

- Confirm single-instance deployment or multi-instance target.
- Confirm raw-response retention/licensing.
- Confirm RPO/RTO and audit retention.
- Confirm duplicate `/val` behavior.

Acceptance: signed decision record; unresolved questions closed.

### P1 — Transactional run store

- Add SQLite WAL schema and migrations.
- Tables: `valuation_runs`, `run_inputs`, `run_results`, `provider_requests`,
  `delivery_outbox`, `audit_events`, `schema_version`.
- Add integrity checks and immutable completed-run rules.

Acceptance: migration test, DB integrity test, rollback test.

### P2 — Provider gateway and snapshots

- Wrap provider GETs with request rows and retry/backoff.
- Store byte-exact raw responses + SHA-256 per run.
- Do not convert timeout to empty data.
- Reuse existing `data/shadow_snapshot.py` primitives where possible.

Acceptance: timeout/duplicate/rate-limit tests; snapshot manifest verification.

### P3 — Run recorder and reproducibility

- Bind ticker, cutoff, data-as-of, provider, versions, qualification, warnings,
  outputs, sensitivity, hashes.
- Record qualification refusal/abstention explicitly.
- Add replay test from raw snapshot + versions.

Acceptance: historical replay hash match; refusal evidence test.

### P4 — Job state and idempotency

- Add DB-backed job states and request keys.
- Recover orphaned RUNNING jobs.
- Duplicate request returns existing run or explicit duplicate result.

Acceptance: crash/retry/duplicate tests.

### P5 — Delivery outbox

- Persist each report chunk and delivery status.
- Retry failed chunks; tolerate duplicates.
- Never mark valuation failed because delivery failed.

Acceptance: partial delivery and ack-loss tests.

### P6 — Backup/restore

- Online backup + manifest checksums.
- Restore into new instance; high-water-mark verification.
- Retention policy enforcement; no silent deletion of run evidence.

Acceptance: restore drill with later-run detection.

### P7 — Optional multi-instance

Only if P0 confirms multi-instance:

- PostgreSQL or equivalent shared transactional store.
- Single-writer/lease/unique constraints.
- Fork/conflict handling.
- Do not reuse local SQLite as a multi-writer store.

Acceptance: concurrency/partition/failover tests.

### P8 — Optional signing/KMS

Only if non-repudiation is required:

- Managed KMS/HSM, rotation/revocation, historical verification.
- Do not claim production compliance without provider evidence.

## 4. Rollback considerations

- P1–P6 must be additive; keep existing report path intact until parity tests pass.
- Database migration must be reversible or run in shadow mode first.
- Raw snapshot capture must not overwrite existing cache/shadow artifacts.
- If delivery outbox is disabled, fall back to existing send path without losing
  run records.
- Never roll back by deleting run history.

## 5. Independent reviews and gates

| Gate | Review | Evidence |
|---|---|---|
| G0 | Architecture approval | T21 docs + owner decisions |
| G1 | Schema review | migration/rollback tests |
| G2 | Evidence/reproducibility review | replay + hash tests |
| G3 | Crash/idempotency review | fault injection |
| G4 | Backup/restore review | restore drill |
| G5 | Security review | secrets/access review |
| G6 | Optional multi-instance review | concurrency tests |

No phase may self-approve. Each gate needs an independent reviewer.

## 6. Explicit non-goals

- Do not implement T20 external CAS/anchor/identity ledger.
- Do not start T20 Revision 23.
- Do not start Phase 2.
- Do not run the 50-stock test.
- Do not change valuation formulas or SOLVED thresholds as part of orchestration.

## 7. Success definition

The architecture is successful when a completed valuation can be replayed from
retained raw inputs and versions, duplicate requests do not create duplicate
completed runs, provider timeouts are recorded as unknown/retry, delivery is
durable/retriable, and backup/restore cannot silently erase later history.

These are orchestration guarantees, not proof of financial correctness.

**T21 IMPLEMENTATION ROADMAP COMPLETE.**
