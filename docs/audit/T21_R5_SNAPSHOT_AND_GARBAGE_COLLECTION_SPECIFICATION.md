# T21 REVISION 5 — SNAPSHOT AND GARBAGE COLLECTION SPECIFICATION

Revision: **R5**
Supersedes: R4 snapshot/GC
Role B findings addressed: P1-7, P1-8
Authoritative subsystem: snapshot publication, GC barrier, deletion recovery
Implementation authorization: **NONE**

## 1. Publication

`snapshot_id` = hash(run_id + observation set). Temp dir → write files → fsync → manifest temp/fsync → atomic rename → parent fsync → COMPLETE marker → fsync file+parent → T3 observation/snapshot_manifest/snapshot_refs → T4 run/input binding. Durable only after T4. Missing/corrupt → EVIDENCE_MISSING.

## 2. Lifecycle

`LIVE → DELETE_INTENT → QUARANTINED → UNLINKED → DELETED`; `RECOVERY_REQUIRED` for ambiguity. `QUARANTINED` may return to `LIVE` after reconciliation.

## 3. GC admission

GC uses `BEGIN IMMEDIATE`; deny if `system_state.write_mode != OPEN`; recheck `snapshot_refs`, `backup_snapshot_members`, non-expired `backup_generations`, legal hold/recovery/quarantine. Only then insert `DELETE_INTENT`. A backup generation in `QUIESCING`/`QUIESCED`/`MEMBERSHIP_FROZEN`/`SNAPSHOTS_COPIED` blocks deletion of all snapshots it could reference.

## 4. Deletion protocol

1. DB transaction: insert `DELETE_INTENT`; commit.
2. Recheck refs/membership under `BEGIN IMMEDIATE`; if any, cancel to LIVE.
3. Rename original dir to `quarantine/<snapshot_id>`; fsync parent.
4. DB: state `QUARANTINED`; commit.
5. Unlink quarantine files; fsync parent.
6. DB: state `UNLINKED`; commit.
7. DB: state `DELETED`; commit.

Filesystem and DB are not atomic; state transitions are recoverable.

## 5. Reconciliation matrix

| DB state | Original | Quarantine | References | Action |
|---|---|---|---|---|
| LIVE | present | absent | any | normal |
| DELETE_INTENT | present | absent | any | recheck; if refs cancel; else rename |
| DELETE_INTENT | absent | present | none | mark QUARANTINED |
| DELETE_INTENT | absent | absent | none | mark RECOVERY_REQUIRED |
| QUARANTINED | absent | present | none | verify hash; unlink |
| QUARANTINED | absent | present | refs | restore to LIVE |
| QUARANTINED | present | absent | any | RECOVERY_REQUIRED |
| UNLINKED | absent | absent | none | mark DELETED |
| UNLINKED | absent | present | none | retry unlink |
| UNLINKED | present | any | any | RECOVERY_REQUIRED |
| DELETED | absent | absent | none | done |
| DELETED | present/absent | present | any | RECOVERY_REQUIRED; do not delete |
| RECOVERY_REQUIRED | any | any | any | preserve; manual investigation |

Unknown quarantine files are preserved and reported. Hash mismatch → RECOVERY_REQUIRED; never auto-delete. Same-filesystem rename required; `O_NOFOLLOW`; descriptor-relative operations; parent fsync.

## 6. Backup protection

Membership is committed before copying; GC denied while `write_mode != OPEN`; after membership, GC checks membership. A backup-required snapshot cannot enter DELETE_INTENT. Membership release only after EXPIRED.

**T21 R5 SNAPSHOT AND GARBAGE COLLECTION SPECIFICATION COMPLETE.**
