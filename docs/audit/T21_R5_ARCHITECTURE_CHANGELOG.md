# T21 R5 — ARCHITECTURE CHANGELOG

Status: **PROPOSED**
Scope: personal single-user deployment scope reset
Implementation authorization: **NONE**

## Retained

- SQLite transactional integrity, WAL/synchronous/FK/recovery requirements (R-01).
- Host-local single-instance enforcement, with crash/reboot behavior (R-02).
- Backup/restore consistency and matching snapshot evidence (R-03).
- Backup/GC ordering and snapshot membership protection (R-04).
- Reproducibility record (inputs, observations, assumptions, versions, outputs,
  warnings, qualification) at R-1/R-2/R-3 (R-05).
- Mandatory qualification gate with machine-readable blocking reasons (R-06).
- Immutable provider observation history (R-07).
- Job idempotency/retry/recovery, simplified for single process (R-08).
- Local traceability/audit record (R-09).
- Basic recovery and operational logs (R-10).
- Writer admission/quiesce and deletion recovery correctness (R-11/R-12).

## Simplified

- Cross-network-namespace locking: replaced by a host-local lock contract; netns/
  multi-container shared DB is unsupported and must be excluded.
- Windows security: simple host-local lock; elaborate SDDL/cross-session mode only
  if owner approves a Windows deployment decision.
- Distributed leases: single-process job state with crash recovery.
- Retention/GC: simpler personal policy, but backup membership, reference
  integrity, crash-safe deletion, and DB/filesystem reconciliation remain.

## Deferred

- External audit anchors/non-repudiation.
- HSM/KMS and advanced key lifecycle.
- Adversarial test implementation (specifications retained, not executed).

## Removed from current scope

- Multi-region disaster recovery.
- Hostile-administrator protection.
- Public multi-tenant/SaaS.
- Cross-netns/multi-container shared DB support.
- Distributed locking/consensus.

## Why

The deployment is personal, single-owner, single-machine, single-instance, local
SQLite. Enterprise controls that exist only for hostile multi-user/distributed
deployments are disproportionate. Essential correctness controls are not removed.

## Filename conflict

The requested `docs/audit/T21_R5_OWNER_DECISION_REGISTER.md` already exists as the
prior R5 register (`83ed678349fa7bf93bc120175733dc9d9f963c08d22ab21c7576c6cd32a1c11a`).
It was preserved unchanged. The personal-deployment decisions are in
`T21_R5_PERSONAL_DEPLOYMENT_OWNER_DECISION_REGISTER.md`.

## Integrity

No source, schema, migration, test, CI, dependency, runtime configuration, original
T21/R1/R2/R3/R4, or prior Role B report was modified. No commit/push/merge occurred.
No implementation or Phase 2 was started.

**T21 R5 ARCHITECTURE CHANGELOG COMPLETE — PROPOSED.**
