# T21 — FOURTH INDEPENDENT ROLE B ARCHITECTURE REVIEW

## 1. Executive verdict

# REJECT — IMPLEMENTATION REMAINS BLOCKED

R3 is substantially more coherent than R2 and resolves many prior gaps. However,
the selected POSIX lock protocol is bypassable by unlinking/recreating the named
semaphore, the backup/GC membership ordering can lose required evidence, and the
D3/D9 owner gates are sequenced after raw snapshot storage. These are material
safety and integrity defects, not editorial issues.

## 2. Baseline and integrity

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Worktree | Pre-existing audit changes preserved; R3 docs added |
| Source/tests/CI | No changes |

## 3. R3 document hash verification

All 17 R3 files exist. Verified hashes:

| Document | SHA256 |
|---|---|
| Current state | `dee5f2f17bc6f0b211c036abf8c939db88883e047747312fe2277b6856a4e4f3` |
| Requirements | `c627a653479e29a240e6d265378d9b4c8e72b04248b228f693221bbf65afce5a` |
| Threat | `20b577848446d8939564fe1101d3ada99520f00dddefcee15ab1d4222852d9eb` |
| Target | `73b956289cd85468322134b99b0fe1e91fef48a9cd2ebd4bd5397d33cf7361be` |
| Schema | `e3cbde3adecc56a5da238fa4c556528c4bd3ad34b009243e755b679a89d86ef7` |
| Durability | `5ca21e4bdce34f384bae5141c03462de26801c2c3f7faad4a68655980871a893` |
| Snapshot/GC | `41c795d62a611352b963c2a6465bb564963deccd72bb1509343bbdc8bafeb261` |
| Job/outbox | `62ba729f0cc39ee2bb5d11c3f110ce7bcc4fd3bed8e05b2706e786a9ac983118` |
| Repro/audit | `7bbbf355a3cafb7d3eaa58e70001c9af199fee60587e6e333087077f42d68cdf` |
| Security | `4b4f43d7d2fe5400fcf4de799f6460da07fd86beac5ffc5f38b398e389bc559a` |
| Migration | `25533d637530a58eff975156d46e6d53b5039397cabd9cd4e288a3de8111c63f` |
| Test/evidence | `8aeb5a3653122401a214686860b03deb081937321df8a28a5ea40725eb1ff5ab` |
| Roadmap | `c722a1f517c2419090300db7a08b9a0b0208247e2a3138ab99c4a809189e548e` |
| Owner decisions | `10c5082d2262dd72d679cc6220eac525f16a3497a6c551e7f4644cb5322719ee` |
| Traceability | `264db91c14c4f0a8cc2ffde27a0ebf896f91edc2d486849cb054c81c00e90617` |
| Consolidated findings | `39c6c39fc5879f70a7251620196b9b5b3201061a074eede6f7eb447f884a1f4c` |
| Changelog | `f8c9a5eca56b0c7e3cc6a60691a181cbbe86780686e8304a5e6e1eb33af7a4d7` |

Prior artifacts remain unchanged, including the third review hash
`689b9a1872e3bd6b2985520d32a14dcc19e4bc58cfce38fca51faf18c6b15b2f`.

## 4. Historical finding re-audit

All prior IDs remain present. The following historical controls remain
owner-dependent or materially incomplete:

- P1-1 lock safety (reopened as P0-1 below).
- P1-8 D3 licensing (still owner decision).
- P2-3 D6 duplicate policy (still owner decision).
- P1-14/P2-9 D9 encryption (owner decision; gate sequencing defect).
- P1-2/P1-11 backup consistency (reopened below).
- P1-10/P1-15 snapshot/backup membership (reopened below).

## 5. Third-review finding-by-finding

| Finding | Verdict | Evidence |
|---|---|---|
| P1-1 lock substitution | **FAIL** | R3 target §2 lines 20, 28-40: named semaphore can be `sem_unlink`ed/recreated by another process. |
| P1-2/P1-11 backup | **PARTIAL** | Durability §2 lines 33-42: backup_mode is an in-memory flag; no durable backup-mode state. |
| P1-3 reproducibility | **PASS** | Schema `run_inputs` now includes accounting/FX/numerical/rounding fields; Repro §2 field table. |
| P1-4/P1-16 audit checkpoints | **PARTIAL** | Checkpoint table exists, but no independent trusted comparison point; R3 admits admin can rewrite chain+checkpoints. |
| P1-9/P1-15 membership | **PASS** | `backup_snapshot_members` FKs defined in Schema §1. |
| P1-10 GC/backup | **FAIL** | Durability step 6 copies snapshots; step 7 writes membership. GC can delete between copy and membership. |
| P1-14/P2-9 encryption | **FAIL** | D9 UNDECIDED; roadmap P2 stores raw snapshots before P9 security/D9 gate. |
| P2-2/P2-7/P2-8 tests | **PARTIAL** | T-RET-01 exists, but no test for `sem_unlink`/recreate; T-LOCK-02 does not cover it. |

## 6. Lock protocol deep audit — P0-1

**Document:** `T21_R3_TARGET_ARCHITECTURE_DESIGN.md` §2 lines 20, 28-40.

**Evidence:** POSIX uses `sem_open("/UVE_<hash>", O_CREAT, 0600, 1)` and
`sem_trywait`. It does not specify `sem_unlink` authorization or prevention. A
same-user process can `sem_unlink` the name and `sem_open` a new semaphore with
the same name, acquiring it while the first process still holds the old object.

**Failure:** Two valuation processes run against the same DB; duplicate runs,
lock bypass, potential DB contention.

**Required:** Use a lock resource that cannot be unlinked/recreated by the second
process (e.g., protected directory + immutable inode with ACL, OS service mutex,
or a lock protocol with an unlink guard and external ownership check). Explicitly
define who may unlink, ACLs, and recovery. If no platform-safe primitive exists,
declare unsupported.

**Acceptance:** T-LOCK-06 must attempt `sem_unlink`/recreate and prove the second
process cannot acquire.

## 7. Backup consistency deep audit — P1-1

**Document:** `T21_R3_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md` §2 lines
33-42; `T21_R3_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md` §4-5.

**Evidence:** `backup_mode` is described as a flag; no durable backup-generation
state is created before writes stop. Snapshots are copied at step 6; membership is
written at step 7. GC checks membership, so between 6 and 7 a referenced snapshot
can be selected as unreferenced and deleted.

**Failure:** Backup DB references a snapshot deleted by GC; restore fails or loses
evidence. Crash after backup_mode begins leaves no durable state explaining the
interruption.

**Required:** Create a durable `backup_generations` row with state
`PREPARING` before quiescing; insert membership before/during snapshot freeze; GC
must check generation state and membership; define crash recovery for every step.

**Acceptance:** T-BAK-03 (GC/backup race) and T-BAK-04 (crash during backup).

## 8. Snapshot membership/GC — P1-2

`backup_snapshot_members` exists, but membership creation occurs after snapshot
copying. The design must make membership durable before GC can observe the
snapshot as unreferenced, and must handle SQLite transaction vs filesystem delete
non-atomicity with a recoverable `DELETION_PENDING` state. R3 states
`DELETION_PENDING` but does not define recovery if file deletion succeeds and DB
rolls back (or vice versa).

## 9. Reproducibility — PASS WITH LIMITS

Schema/prose alignment is materially improved. R3 does not claim bit-for-bit
reproduction; R-1–R-3 are specified. Remaining limitation: exact replay is not
proven and no runtime evidence exists.

## 10. Audit checkpoints — P1-3

`audit_checkpoints` exists, but the only comparison point is in the same mutable
database. A privileged admin can truncate/recompute both chain and checkpoints.
R3 acknowledges this, but still states truncation/reorder/deletion “fails”; that is
true only against a trusted checkpoint not controlled by the same admin. No
independent anchor is claimed, which is honest; the detection claim must be
qualified.

## 11. Encryption/D9 — P1-4

D9 is correctly UNDECIDED. However, the roadmap stores raw snapshots at R3-P2 and
places D9/security at R3-P9. Raw sensitive data can be stored before D3/D9
approval. The gate must move before snapshot/raw storage, or raw capture must be
disabled until D3/D9.

## 12. Owner decisions

D1–D9 remain UNDECIDED. D1–D6 block implementation; D9 blocks sensitive storage/
deployment. No owner approval is inferred.

## 13. Test registry/traceability

T-RET-01 exists. T-LOCK-01–05 do not cover `sem_unlink`/recreate; T-BAK-01/02 do
not cover GC race or crash during backup. T-AUD-02 does not define an independent
trusted checkpoint. These are P2 gaps.

## 14. Cross-document consistency

- Lock protocol says named semaphore, but no unlink guard; test registry lacks the
  corresponding adversarial test.
- Backup says membership after copy; GC says membership protects; order is unsafe.
- Roadmap places D3/D9 gate after raw snapshot storage.
- Audit claims truncation detection without an independent checkpoint.
- All 17 documents exist; prior artifacts unchanged.

## 15. New findings

| ID | Severity | Finding |
|---|---|---|
| P0-1 | P0 | POSIX named semaphore unlink/recreate bypass |
| P1-1 | P1 | backup_mode not durable; backup/GC ordering race |
| P1-2 | P1 | GC vs filesystem/DB deletion non-atomic recovery incomplete |
| P1-3 | P1 | audit checkpoint trust/detection claim overstated |
| P1-4 | P1 | D3/D9 gate sequenced after raw snapshot storage |
| P2-1 | P2 | missing lock-unlink and backup/GC-race tests |
| P2-2 | P2 | Windows mutex ACL/session semantics unspecified |
| P2-3 | P2 | backup completion marker atomicity not defined |

## 16. Risk/limitation register

- Two processes can bypass the POSIX lock.
- Backup/GC can lose required snapshot evidence.
- Raw data can be stored before D3/D9.
- Audit tamper detection is local-only and can be rewritten by a privileged admin.
- No runtime/implementation evidence exists.
- D1–D9 owner decisions remain open.

## 17. Implementation readiness

| Dimension | Status |
|---|---|
| Architecture completeness | **INCOMPLETE** |
| Technical feasibility | **PARTIAL** |
| Owner-policy completeness | **INCOMPLETE** |
| Implementation authorization | **NONE** |
| Implementation verification | **NONE** |
| Runtime evidence | **NONE** |
| Production readiness | **NOT ESTABLISHED** |

## 18. Implementation authorization status

**NOT AUTHORIZED.** This review does not authorize implementation, T20 Revision 23,
T20 Phase 2, or the 50-stock test.

## 19. Formal verdict

# REJECT — IMPLEMENTATION REMAINS BLOCKED

The R3 direction remains proportionate, but the lock bypass is a critical safety
defect, and backup/GC and D3/D9 ordering are material integrity gaps. A further
architecture revision is required.
