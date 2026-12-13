# T21 REVISION 4 — SNAPSHOT AND GARBAGE COLLECTION SPECIFICATION

Revision: **R4**
Supersedes: R3 snapshot/GC
Role B findings addressed: P1-1, P1-2
Authoritative subsystem: snapshot publication, membership, GC deletion recovery
Implementation authorization: **NONE**

## 1. Snapshot identity/publication

`snapshot_id` = hash(run_id + observation set). Layout:

```
snapshots/<snapshot_id>/raw/<artifact>.json
snapshots/<snapshot_id>/manifest.json
snapshots/<snapshot_id>/COMPLETE
```

Publication: temp dir → write files → fsync files → manifest temp → fsync →
atomic rename → fsync parent → COMPLETE marker → fsync file+parent → T3 observation
+ snapshot_manifest + snapshot_refs → T4 run/input binding. Durable only after T4.
Missing/corrupt/hash mismatch → `EVIDENCE_MISSING`; no COMPLETED run.

## 2. Snapshot lifecycle

`LIVE → DELETE_INTENT → QUARANTINED → UNLINKED → DELETED`; `QUARANTINED` may return
to `LIVE` after reconciliation. Integrity/orphan issue → `QUARANTINED`.

## 3. GC eligibility

GC may delete only if:

- no `snapshot_refs` for retained run/job;
- no `backup_snapshot_members` for a non-expired backup;
- no legal hold/recovery/quarantine;
- manifest/COMPLETE verified;
- no active restore.

GC transaction checks refs and backup membership under DB write lock, inserts
`DELETE_INTENT` audit, renames snapshot directory to quarantine, fsyncs parent,
then marks `QUARANTINED`. A second transaction unlinks files and marks `UNLINKED`,
then `DELETED`. Crash recovery:

- `DELETE_INTENT` without rename → retry or cancel;
- rename succeeded but DB not updated → startup finds quarantine, reconciles;
- `QUARANTINED` with refs restored → return LIVE;
- `UNLINKED` but DB not marked → retry finalize;
- DB marked DELETED but files remain → remove/quarantine.

Filesystem deletion is not assumed atomic with DB. A DB commit alone does not mean
files are deleted; file rename alone does not mean deletion is complete.

## 4. Backup protection

Backup creates `backup_snapshot_members` before copying; GC checks membership and
backup state. A snapshot required by a non-expired backup cannot become
`DELETE_INTENT`. Membership release only after `EXPIRED`.

## 5. Restore

Restore verifies every referenced snapshot/membership hash; missing file fails the
backup generation. Legal hold blocks GC.

**T21 R4 SNAPSHOT AND GARBAGE COLLECTION SPECIFICATION COMPLETE.**
