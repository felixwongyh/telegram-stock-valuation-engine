# T21 REVISION 1 — IMPLEMENTATION ROADMAP

Revision: **R1**
Supersedes: `T21_IMPLEMENTATION_ROADMAP.md`
Role B findings addressed: P1-1 through P1-8; P2-1 through P2-3
Implementation authorization: **NONE**

Every phase requires separate owner authorization and independent review. No phase
is authorized by this document.

## 1. Phase sequence

| Phase | Scope | Preconditions | Acceptance | Rollback/migration |
|---|---|---|---|---|
| R1-P0 | Owner decisions | Role B review | decision register approved | N/A |
| R1-P1 | Storage contract + lock | P0 | lock test, PRAGMA test | no data yet; remove feature flag |
| R1-P2 | Snapshot protocol | P1 | crash/orphan/hash tests | keep old cache path; no delete |
| R1-P3 | Run-record schema | P1/P2 | migration + replay schema test | reversible migration; shadow DB |
| R1-P4 | Provider observation model | P2/P3 | changed-response test | dual-read old cache; no overwrite |
| R1-P5 | Qualification-preserving integration | P3/P4 | refusal/abstain tests | feature flag; old report path |
| R1-P6 | Job lifecycle | P1/P3 | claim/lease/stale tests | disable jobs; keep CLI |
| R1-P7 | Telegram outbox | P6 | partial/ack-loss tests | fallback send path |
| R1-P8 | Backup/restore | P2/P3 | restore drill | keep old backups; no deletion |
| R1-P9 | Fault injection | P1–P8 | full matrix | revert feature flags |
| R1-P10 | Independent implementation-plan review | P0–P9 | review report | no deployment |
| R1-P11 | Owner implementation authorization | P10 | explicit authorization | N/A |

## 2. Phase details

### R1-P0 — Owner decisions

Preconditions: first Role B review accepted with amendments.
Deliverables: approved `T21_R1_OWNER_DECISION_REGISTER.md`.
Acceptance: decisions D1–D8 resolved or explicitly accepted as blocking.
Failure: implementation remains blocked.
Rollback: N/A.

### R1-P1 — Storage contract and process lock

Deliverables: PRAGMA contract, lock protocol, schema migration plan.
Acceptance: second-process test; `PRAGMA` assertions; integrity check.
Failure: second process exits; no DB write.
Rollback: remove lock/DB feature flag; old cache path remains.

### R1-P2 — Snapshot consistency

Deliverables: temp→fsync→rename→manifest→DB registration protocol.
Acceptance: crash before/after commit, orphan, missing, hash mismatch tests.
Failure: run `EVIDENCE_MISSING`; no COMPLETED state.
Rollback: keep snapshots read-only; no deletion.

### R1-P3 — Run-record schema

Deliverables: expanded schema (versions, assumptions, scenarios, sensitivity, MC,
qualification, report, observations, manifest).
Acceptance: migration/rollback and replay schema tests.
Failure: migration aborts; old DB retained.
Rollback: reversible migration or restore pre-migration backup.

### R1-P4 — Provider observation model

Deliverables: immutable observation per attempt; changed hash → new run.
Acceptance: same/different response, schema change, timeout tests.
Failure: unknown/retry; no silent replacement.
Rollback: dual-read cache; observations append-only.

### R1-P5 — Qualification-preserving integration

Deliverables: mandatory execution sequence; persisted qualification/refusal.
Acceptance: refusal blocks model and delivery; missing evidence abstains.
Failure: run `ABSTAINED`/`FAILED_QUALIFICATION`.
Rollback: feature flag to old report path; no qualification change.

### R1-P6 — Job lifecycle

Deliverables: states, atomic claim, lease/generation, retry/terminal transitions.
Acceptance: duplicate/stale worker/crash tests.
Failure: `FAILED`/`UNKNOWN_OUTCOME`; no overwrite.
Rollback: disable DB job worker; keep manual CLI with lock.

### R1-P7 — Telegram outbox

Deliverables: per-chunk outbox, retry/backoff, duplicate marker.
Acceptance: partial delivery/ack-loss/duplicate tests.
Failure: delivery retry; valuation unchanged.
Rollback: fallback send path; outbox remains audit record.

### R1-P8 — Backup/restore

Deliverables: SQLite backup/`VACUUM INTO`, snapshot/manifest backup, restore check.
Acceptance: backup during writes; incomplete restore fails; high-water check.
Failure: stop restore; require evidence.
Rollback: keep prior backup; no deletion.

### R1-P9 — Fault injection

Deliverables: full fault matrix, evidence bundle.
Acceptance: all critical invariants have evidence.
Failure: any invariant failure blocks next phase.

### R1-P10 — Independent implementation-plan review

Preconditions: P0–P9 evidence.
Acceptance: independent reviewer approves implementation plan.
Failure: remediation; no implementation.

### R1-P11 — Owner authorization

Explicit written authorization required. No automatic start.

## 3. P2-1 resolution

Each phase now includes rollback/migration implications and acceptance criteria.
Schema migrations must be reversible or restore from a pre-migration backup.

## 4. Gate rule

No phase may self-approve. Any unresolved P1/P2 or owner decision blocks the next
phase. Implementation authorization remains withheld.

**T21 R1 IMPLEMENTATION ROADMAP COMPLETE.**
