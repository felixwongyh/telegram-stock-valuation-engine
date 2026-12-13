# T21 REVISION 3 — SNAPSHOT AND GARBAGE COLLECTION SPECIFICATION

Revision: **R3**
Supersedes: R2 snapshot/GC
Role B findings addressed: P1-6, P1-10, P1-15
Authoritative subsystem: snapshot publication/lifecycle/GC
Implementation authorization: **NONE**

## 1. Snapshot identity

`snapshot_id` = immutable hash of run_id + observation set. Layout:

```
snapshots/<snapshot_id>/raw/<artifact>.json
snapshots/<snapshot_id>/manifest.json
snapshots/<snapshot_id>/COMPLETE
```

Manifest lists every file, length, SHA-256, source/observation IDs. Canonical JSON:
sorted keys, UTF-8, no NaN/Infinity.

## 2. Publication

1. Create temp dir; write files; flush+fsync each.
2. Write manifest temp; flush+fsync.
3. Atomic rename into final dir.
4. fsync parent directory.
5. Write `COMPLETE` marker; fsync file+parent.
6. T3: insert observation + snapshot_manifest + snapshot_refs.
7. T4: bind input manifest/run.

Durable only after T4. Crash windows: temp partial → delete; after rename before
T3 → orphan/quarantine; after T3 before T4 → orphan observation; after T4 before
T5 → `EVIDENCE_INCOMPLETE`; missing/hash mismatch → fail closed.

## 3. Lifecycle

`TEMPORARY` → `PUBLISHED` → `REFERENCED` → `RETENTION_ELIGIBLE` →
`DELETION_PENDING` → `DELETED`; any integrity issue → `QUARANTINED`.

`REFERENCED` includes `snapshot_refs` (run/job/legal hold) and
`backup_snapshot_members` (retained backup). GC checks both.

## 4. GC eligibility

GC may delete only if:

- no `snapshot_refs` for a retained run/job;
- no `backup_snapshot_members` for a non-expired backup;
- no legal hold/recovery/quarantine;
- `COMPLETE` and manifest verified.

GC transaction: select candidate, recheck refs/membership under write transaction,
insert `DELETION_PENDING` audit, remove files, mark `DELETED`. Crash leaves pending;
recovery rechecks. No snapshot required by any valid backup generation may be
deleted. Backup membership is created before backup completion; expiration removes
membership only after backup generation marked expired.

## 5. Backup coordination

Backup freezes publication, enumerates refs, writes membership, then completes.
GC and backup share the DB write lock; a snapshot cannot transition to
`RETENTION_ELIGIBLE` while backup membership exists. Membership is FK-enforced.

## 6. Retention/restore

Snapshots follow D2/D3. Legal hold blocks GC. Restore verifies every referenced
snapshot/membership hash; missing membership/file fails the backup generation.

**T21 R3 SNAPSHOT AND GARBAGE COLLECTION SPECIFICATION COMPLETE.**
