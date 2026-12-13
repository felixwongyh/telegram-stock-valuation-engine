# T21 REVISION 2 — SNAPSHOT AND GARBAGE COLLECTION SPECIFICATION

Revision: **R2**
Supersedes: R1 snapshot section
Role B findings addressed: P1-6, P1-10, P1-11
Authoritative subsystem: snapshot publication/lifecycle/GC
Implementation authorization: **NONE**

## 1. Snapshot identity and layout

`snapshot_id` is immutable and derived from run_id + observation set hash. Layout:

```
snapshots/<snapshot_id>/raw/<artifact>.json
snapshots/<snapshot_id>/manifest.json
snapshots/<snapshot_id>/COMPLETE
```

`manifest.json` lists every file, byte length, SHA-256, source identifier, and
observation IDs. Manifest canonicalization: JSON sorted keys, UTF-8, no NaN.

## 2. Publication protocol

1. Create temp directory `<snapshot_id>.tmp-<pid>`.
2. Write each file; `flush` + `fsync` file.
3. Write manifest temp; `flush` + `fsync`.
4. Atomic rename temp dir to final snapshot directory (or per-file atomic rename
   into a pre-created final dir).
5. `fsync` parent directory.
6. Write `COMPLETE` marker with manifest hash; `fsync` file + parent dir.
7. DB transaction T3: insert observation + snapshot_manifest + snapshot_refs.
8. DB transaction T4: bind run input manifest.

A snapshot is PUBLISHED only after steps 4–6; a run is durable only after T4.

## 3. Crash windows

| Crash point | State | Recovery |
|---|---|---|
| before temp | no snapshot | retry |
| during temp write | temp partial | delete temp; retry |
| after file write before rename | temp complete | rename or retry |
| after rename before dir fsync | file may be lost on power failure | verify on restart; republish |
| after COMPLETE before T3 | orphan published | quarantine; reconcile |
| after T3 before T4 | observation/manifest without run binding | orphan observation; quarantine |
| after T4 before T5 | run not complete | `EVIDENCE_INCOMPLETE`; retry T5 |
| missing file/hash mismatch | corrupt | fail closed; no COMPLETED |

Startup scans `snapshots/*/manifest.json`, `COMPLETE`, `snapshot_refs`; reports
orphans and missing references. No automatic deletion.

## 4. Snapshot lifecycle

States: `TEMPORARY`, `PUBLISHED`, `REFERENCED`, `RETENTION_ELIGIBLE`,
`DELETION_PENDING`, `DELETED`, `QUARANTINED`.

- TEMPORARY → PUBLISHED after COMPLETE + DB T3.
- PUBLISHED → REFERENCED when `snapshot_refs` row exists.
- REFERENCED → RETENTION_ELIGIBLE only after all referencing runs/jobs/backups
  and legal holds are cleared.
- RETENTION_ELIGIBLE → DELETION_PENDING via GC audit event.
- DELETION_PENDING → DELETED after file+manifest removal and audit.
- Any integrity/orphan issue → QUARANTINED.

## 5. GC rules

GC must not delete a snapshot if:

- referenced by a valuation run;
- referenced by an active job/input manifest;
- required by a retained backup generation;
- under legal hold;
- QUARANTINED or unresolved recovery.

GC transaction checks refs, creates `DELETION_PENDING` audit, removes files, then
marks DELETED. Crash leaves DELETION_PENDING; recovery rechecks refs. Dry-run
reports candidates. No audit/reference evidence may be deleted to free space.

**T21 R2 SNAPSHOT AND GARBAGE COLLECTION SPECIFICATION COMPLETE.**
