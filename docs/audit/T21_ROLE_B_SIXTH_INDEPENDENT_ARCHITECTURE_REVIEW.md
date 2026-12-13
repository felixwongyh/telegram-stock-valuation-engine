# T21 — SIXTH INDEPENDENT ROLE B ARCHITECTURE REVIEW

## 1. Executive verdict

# REJECT — IMPLEMENTATION REMAINS BLOCKED

R5 is materially stronger than R4: it replaces the namespace-scoped abstract
socket with a provisioned lock-file inode, adds `BEGIN IMMEDIATE` admission, a
backup/GC barrier, a deletion matrix, a policy-gate lifecycle stage, and a D10
Windows gate. The Linux read-only `flock(LOCK_EX)` assumption is valid: it was
independently reproduced.

R5 is nevertheless not accepted. Two P0 design gaps remain:

1. **The lock file is not bound to one canonical lock directory.** Two processes
   can use different `<lock_dir>` values for the same DB and therefore lock
   different files. The single-instance invariant is not established.
2. **GC can delete a snapshot referenced after the recheck but before rename.**
   The recheck commits before the filesystem rename, so a new reference can be
   inserted in the gap. The snapshot-deletion invariant is not established.

Additional P1 gaps: `snapshot_refs` is referenced but not defined; writer
admission is not mechanically enforced; the policy gate is not enforceable against
the existing `.cache` path; and the filesystem allowlist is not specified.

No implementation, R5 test execution, or runtime evidence exists. No owner
decision is approved. The correct verdict is **REJECT**, not “accept with
amendments,” because the lock and deletion invariants are P0.

## 2. Verified repository baseline

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Worktree | Dirty with pre-existing audit documents; no production source changes |
| R5 architecture files | 17 original `T21_R5_*.md` files reviewed |
| Extra R5 files | 5 personal-deployment docs also present; see N-11 |
| Fifth review | `docs/audit/T21_ROLE_B_FIFTH_INDEPENDENT_ARCHITECTURE_REVIEW.md` |
| Fifth-review SHA256 | `5dde105b4e1832a798de2cfc469adc6ea0bbf807c02290f868b21b3e7d7bb5c1` — verified |

Baseline discrepancy: the directory contains 22 `T21_R5_*.md` files, not 17. The
five additional files are the personal-deployment scope-reset package:
`T21_R5_PERSONAL_DEPLOYMENT_SCOPE_RESET.md`,
`T21_R5_PERSONAL_DEPLOYMENT_OWNER_DECISION_REGISTER.md`,
`T21_R5_PERSONAL_DEPLOYMENT_RISK_REGISTER.md`,
`T21_R5_REQUIREMENT_TRACEABILITY_MATRIX.md`, and
`T21_R5_ARCHITECTURE_CHANGELOG.md`. They are not part of the 17-file R5
architecture package and are not used as evidence for this review. They do create
a decision-ID conflict if treated as architecture; see N-11.

## 3. Integrity and SHA256 verification

Independently recalculated hashes of the 17 R5 architecture documents:

| Document | SHA256 |
|---|---|
| ARCHITECTURE_CURRENT_STATE_AND_CHANGE_ASSESSMENT | `a4405f10be9c133b008696a6c285efc7e5e369ec8a8ce3016310cc6686f48dae` |
| CONSOLIDATED_FINDING_REGISTER | `c8b7d410086a5dd8dc74b7abfcb7de2de4a54a79866a390e61f40f80b30e5fef` |
| DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION | `68ae62fa4c614fb928e2636842a49cefd2391f2e1b859c146846f14487b31266` |
| DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION | `14aa10068d4c80a83292eaee53310c77c7b0aaff66f08e248d506f8c69e8feb8` |
| FINDING_TRACEABILITY_MATRIX | `10f87f00643590a516bfb12c08d69189ca7315add570798071dbd6e29495da43` |
| IMPLEMENTATION_ROADMAP | `078e21dc9da7fc3468ca81affd1168349670eeb15929aa9f4a0fcb8121908937` |
| JOB_LIFECYCLE_AND_OUTBOX_SPECIFICATION | `25b576fd0105baacc75dee3e3727e93bbae1a7b17d03a6e0d7e5a8ceff9e3be9` |
| MIGRATION_AND_ROLLBACK_PLAN | `39cc7396259c5cec3273ff4273219e8ac65acc31ad26ed713049cd4eb11d699a` |
| OWNER_DECISION_REGISTER | `83ed678349fa7bf93bc120175733dc9d9f963c08d22ab21c7576c6cd32a1c11a` |
| REMEDIATION_CHANGELOG | `a2ebd94336dfbb901159443efe0b934d3664d6909b6604428f8723a14a9de909` |
| REPRODUCIBILITY_AND_AUDIT_SPECIFICATION | `8fd8da1796e083f98c59c65bd39fac0453391ce3c9faf428942f532d068fea02` |
| REQUIREMENTS_AND_NECESSITY_MATRIX | `15d756427debc031c93aadee1aead791f9a9a702637bf88c9640ac60ffe23b5e` |
| SECURITY_RETENTION_AND_ENCRYPTION_SPECIFICATION | `d05de52186ad368b2a5bcc8401a9e84b55405b76d0eb8278286fe1f62489eee1` |
| SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION | `15812aadbf07ecb9f5b4d294f2de4849f6471dc5ecea1409e1e31db5b753b2f9` |
| TARGET_ARCHITECTURE_DESIGN | `99c6c68457430f3ed98464ffa6912eacdaf1dfd8bf5af40403a0e1351a0c441f` |
| TEST_AND_EVIDENCE_STRATEGY | `2c95f617cd8f70c5ea9eae1ae8a779861409923c4cf26dfe79f8bab2f00093fe` |
| THREAT_MODEL_AND_FAILURE_ANALYSIS | `899c10f4dc6a5f427767e07016996cdfe4008c19e4bde5af1518d3adbbc1f2e3` |

No prohibited production source, test, CI, dependency, configuration, or runtime
changes were found. The worktree is dirty with audit artifacts only.

## 4. Review methodology

- Read all 17 R5 architecture documents end-to-end.
- Read the fifth review and the first through fourth reviews.
- Inspected the current provider/cache source read-only to test the policy-gate
  claims.
- Tested Linux `flock(2)` behavior directly with a 0444 file and `O_RDONLY`.
- Tested cross-process exclusion with two processes and read-only descriptors.
- Compared test IDs in the test registry against every R5 reference.
- Did not execute R5 tests; R5 reports none implemented/executed.

## 5. Linux flock open-mode analysis

R5 specifies: lock file mode `0444`, application opens `O_RDONLY`, then calls
`flock(LOCK_EX | LOCK_NB)`.

Independent test on this Linux host:

| Operation | Result |
|---|---|
| `open(path, O_RDONLY)` on mode 0444 | succeeds |
| `flock(fd, LOCK_EX|LOCK_NB)` on that read-only fd | succeeds |
| `open(path, O_RDWR)` on mode 0444 | fails `EACCES` |
| second process with `O_RDONLY` + `LOCK_EX` while first holds | fails `EAGAIN` |
| first process exits | lock released |

**Conclusion:** the read-only `LOCK_EX` protocol is **not operationally impossible
on Linux**. The premise that `flock(LOCK_EX)` requires a writable descriptor is
false for Linux `flock(2)`; that constraint applies to `fcntl` write locks, not
`flock`. This is an independently reproduced result, not an R5 claim.

The design still lacks a test for this exact behavior. T-LOCK-11–16 cover netns,
mount namespace, symlink, fork, Windows and pre-created lock DoS, but not
“O_RDONLY + LOCK_EX”. That is a test gap, not a current Linux failure.

## 6. Lock identity and concurrency analysis

R5 derives the lock name from the DB directory inode:

`<lock_dir>/<sha256(canonical_db_dir_st_dev:st_ino)>.lock`

It requires the lock file to be pre-provisioned, mode 0444, in a parent directory
not writable by the application.

**P0 — lock directory is not bound to the database.** `lock_dir` is a variable
placeholder. The design never says how it is selected, how it is opened, or how it
is guaranteed to be the same for every process that uses the same DB. Two
processes can use different `lock_dir` values (different containers, different
configuration, different installation roots) and therefore open different lock
files for the same DB. Both can acquire `LOCK_EX`; both can write. The claimed
single-instance invariant does not hold.

The lock name’s DB-directory inode does not save this: the lock file path is
`lock_dir/name`, and different directories produce different files. The design
needs one canonical lock directory per database/installation, or a lock file whose
path is derived from the DB path in a way that cannot diverge. This is a P0 because
it recreates the fifth-review lock-bypass class.

Secondary lock issues:

- `lock_dir_fd` is used in `openat` but its acquisition is not specified. It must
  be opened `O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC`, and its identity must be verified.
- `nlink == 1` and `O_NOFOLLOW` are good, but the design does not say what happens
  if the lock file is absent or has the wrong owner/mode; it says fail closed, but
  no exact provisioning check is specified.
- The lock file’s inode can change if the DB directory is renamed/replaced. That
  is fail-closed only if the app refuses to start without a matching pre-provisioned
  file; this must be explicit.
- Cross-netns/mount-namespace support is plausible for the same inode, but only if
  the same lock file is actually used. T-LOCK-11/12 test the inode, not the
  canonical-lock-directory binding.

## 7. Fork and descriptor analysis

R5 uses `O_CLOEXEC`, `os.register_at_fork(after_in_child=close_lock_fds)`, and
`close_fds=True`. This is directionally correct.

Residual gaps:

- `os.register_at_fork` covers Python `fork`, not arbitrary C-extension forks or
  `posix_spawn` paths. `O_CLOEXEC` covers exec, but not a fork without exec that
  bypasses the callback.
- The child must not open SQLite before acquiring its own lock; the design says
  every entry point calls `acquire_lock()` before `sqlite3.connect`, but there is
  no enforcement mechanism.
- An inherited descriptor can keep the lock alive if the child does not close it;
  the callback is the only guard. This needs a test (T-LOCK-14 is specified but not
  executed).

Severity: P2 (design-level residual; no runtime evidence).

## 8. Writer admission and QUIESCING analysis

The core protocol is sound in principle:

```sql
BEGIN IMMEDIATE;
SELECT write_mode FROM system_state WHERE id=1;
-- proceed only if OPEN
-- protected mutations
COMMIT;
```

Because `BEGIN IMMEDIATE` takes SQLite’s write lock before the read, a writer that
was admitted before `QUIESCING` must commit before the backup can commit
`QUIESCING`. A later writer sees `QUIESCING` and fails. `QUIESCED` is set in a
subsequent write transaction; no writer can hold the write lock then.

But the invariant is not mechanically established:

- There is no single `protected_write()` helper or static check that prevents a
  future code path from using a deferred transaction.
- The spec says “every protected write (T1/T2/T5/T6)” but does not enumerate the
  actual code paths or prove they all use the helper.
- `snapshot_refs` is referenced by GC admission but is **not defined in the schema**
  (see N-03). A missing reference table makes the admission predicate
  unimplementable as written.
- A writer that starts before QUIESCING and holds a long transaction blocks the
  backup; that is intended, but the busy-timeout/retry behavior for the backup is
  not specified beyond “3 jittered retries then STORAGE_BUSY”.

Severity: P1. The design is close, but the “no protected write can commit after
QUIESCING” invariant is not proven for every path.

## 9. Backup/GC serialization analysis

The intended order is:

1. T-B0 `BEGIN IMMEDIATE`: insert generation, set `QUIESCING`, commit.
2. T-B1 `BEGIN IMMEDIATE`: set generation `QUIESCED`, set `write_mode=QUIESCED`.
3. T-B2 SQLite backup.
4. T-B3 enumerate snapshots, insert membership, commit.
5. T-B4 copy snapshots.
6. T-B5 manifest.
7. T-B6 marker + `COMPLETED` + `OPEN`.

This correctly prevents GC during QUIESCING/QUIESCED and commits membership before
copying. However, GC has a **P0 race**:

- GC inserts `DELETE_INTENT` and commits.
- GC rechecks references under a new `BEGIN IMMEDIATE` and commits.
- GC renames the directory to quarantine.
- A new reference can be inserted **after the recheck commit and before the
  rename**. The snapshot is then referenced but is still deleted.

The design does not say that reference insertion checks `snapshot_deletions.state`
or that GC holds the write lock across the rename. A global `write_mode` barrier
does not help after `MEMBERSHIP_FROZEN`; `write_mode` returns to `OPEN` before GC
runs. This is a P0 data-loss path.

Additional GC issues:

- `snapshot_refs` is referenced in GC admission but absent from the schema.
- The GC admission transaction inserts `DELETE_INTENT`; the subsequent recheck is
  a second transaction. The design needs either one transaction covering
  recheck+state transition, or a reference-insertion guard that rejects references
  to `DELETE_INTENT` snapshots.
- Multiple GC workers: two workers can both see `LIVE`; the first inserts
  `DELETE_INTENT`; the second must re-read state and fail/cancel. The spec does not
  explicitly state the `WHERE state='LIVE'` compare-and-swap.

## 10. Filesystem deletion and recovery analysis

The matrix covers many states, but it is not complete:

- `DELETE_INTENT` / original absent / quarantine absent / refs present is not
  listed.
- `UNLINKED` / original absent / quarantine present / refs present is not listed.
- `DELETED` / original present / quarantine absent / refs present is not listed.
- The matrix says “preserve” for `RECOVERY_REQUIRED`, but does not define who
  resolves it or how a resolved state returns to `LIVE`.
- `fsync` of the file itself is not specified; only parent directory fsync.
- Disk-full and permission-failure behavior at each rename/unlink step is not
  specified beyond “recoverable”.

Severity: P2. The direction is right; the matrix must be exhaustive before
implementation.

## 11. D3/D9 policy-gate analysis

R5 adds a lifecycle stage and a raw-data path table. The table is useful, but the
gate is not enforceable against the current application:

- The current `YahooFinanceProvider` writes `.cache` directly with `os.replace`;
  no policy check exists in the current source.
- R5 says existing `.cache`/shadow raw files are “identified, classified,
  quarantined, and reported”, but does not specify the startup scan, quarantine
  directory, or migration transaction.
- `POLICY_BLOCKED` prevents raw persistence/cache/snapshot/backup/export, but
  normalized/derived data persistence is not explicitly gated.
- D3 and D9 remain UNDECIDED. Personal use is not permission.
- Backup and export are listed, but permission is not independently checked in
  the lifecycle.

Severity: P1. The design is a roadmap, not an enforceable gate. D3/D9 are
owner-dependent and block affected storage.

## 12. Windows D10 analysis

D10 is consistently represented in the owner register, target design, security
spec, requirements matrix, and test registry. Windows mode is blocked until D10 is
approved. No implementation silently assumes a service SID. `WAIT_ABANDONED` is
described as integrity-check-then-proceed; ACL failure is fail-closed; no fallback.

Residual: D10 remains UNDECIDED, so Windows mode is not implementable. This is an
owner-dependent blocker, not a new design defect.

## 13. Backup marker and restore analysis

The marker design is mostly sound: canonical JSON, sorted keys, SHA-256, temp file
with `O_EXCL`, fsync, rename, parent fsync, and DB/marker agreement. But:

- Generation ID uniqueness is not specified beyond `generation_id PK`; a replay
  with the same generation ID and different content needs an explicit rejection.
- `created_at` is part of the hash; timestamp representation is ISO-8601 Z, but
  the exact serialization (fractional seconds?) is not specified.
- Marker replay protection is only “generation mismatch → RECOVERY_REQUIRED”; no
  monotonic high-water or nonce is defined.
- Restore validation compares high-water, but lower high-water reconciliation is
  only mentioned, not specified.

Severity: P2. Completion is not ambiguous (marker+DB), but replay and
generation uniqueness need exact rules.

## 14. Audit and reproducibility analysis

- Mode A is accurately limited to local tamper evidence; no independent
  non-repudiation is claimed. This is correct.
- Mode B is not selected. No external anchor claim is made.
- R-1–R-3 are supported; R-4 bit-for-bit is not claimed. Correct.
- `run_inputs` is extensive. It includes accounting/FX/numerical/rounding fields.
- No implementation or runtime replay evidence exists.

Severity: no new P0/P1; P2 for the absence of runtime evidence.

## 15. Historical finding reconciliation

Statuses: RESOLVED means design plus implementation evidence proves the previous
failure cannot recur. R5 has no implementation or runtime evidence, so
“RESOLVED IN DESIGN” is recorded here as **PARTIALLY RESOLVED**. Historical IDs
are preserved.

| Finding | Status | Evidence / reason |
|---|---|---|
| P1-1 | PARTIALLY RESOLVED | Lock-file design; canonical lock_dir binding missing (N-01). |
| P1-2 | PARTIALLY RESOLVED | PRAGMA contract specified; no implementation/test. |
| P1-3 | PARTIALLY RESOLVED | Replay schema fields; no implementation/test. |
| P1-4 | PARTIALLY RESOLVED | Mode A limitation; no implementation. |
| P1-5 | PARTIALLY RESOLVED | Observation table; no implementation. |
| P1-6 | PARTIALLY RESOLVED | Publication protocol; GC race remains (N-02). |
| P1-7 | PARTIALLY RESOLVED | Job states/lease; no implementation. |
| P1-8 | OWNER-DEPENDENT | D3 raw retention. |
| P1-9 | PARTIALLY RESOLVED | FKs specified; `snapshot_refs` missing (N-03). |
| P1-10 | PARTIALLY RESOLVED | GC barrier; reference race remains. |
| P1-11 | PARTIALLY RESOLVED | Durable backup state; no implementation. |
| P1-12 | PARTIALLY RESOLVED | Lease renewal; no implementation. |
| P1-13 | PARTIALLY RESOLVED | UTC fields; no implementation. |
| P1-14 | OWNER-DEPENDENT | D9 encryption. |
| P1-15 | PARTIALLY RESOLVED | Membership table; no implementation. |
| P1-16 | PARTIALLY RESOLVED | Checkpoints; no implementation. |
| P2-1 | PARTIALLY RESOLVED | Migration plan; no implementation. |
| P2-2 | PARTIALLY RESOLVED | Traceability matrix; no runtime. |
| P2-3 | OWNER-DEPENDENT | D6 duplicate `/val`. |
| P2-4 | PARTIALLY RESOLVED | Schema version; no implementation. |
| P2-5 | PARTIALLY RESOLVED | Quota/backlog; no implementation. |
| P2-6 | PARTIALLY RESOLVED | T5; no implementation. |
| P2-7 | PARTIALLY RESOLVED | Traceability; no runtime. |
| P2-8 | PARTIALLY RESOLVED | T-RET-01 exists; not executed. |
| P2-9 | OWNER-DEPENDENT | D9. |
| P0-1 | NOT RESOLVED | Netns bypass is addressed only if all processes use the same lock file; lock_dir binding is missing (N-01). |
| R4-P1-1 | PARTIALLY RESOLVED | Durable state; no implementation. |
| R4-P1-2 | PARTIALLY RESOLVED | Deletion matrix incomplete. |
| R4-P1-3 | PARTIALLY RESOLVED | Mode A; no implementation. |
| R4-P1-4 | OWNER-DEPENDENT | D3/D9. |
| R4-P2-1 | PARTIALLY RESOLVED | Tests specified, not executed. |
| R4-P2-2 | OWNER-DEPENDENT | D10. |
| R4-P2-3 | PARTIALLY RESOLVED | Marker; replay gaps. |
| P1-5 (R5) | PARTIALLY RESOLVED | TOCTOU/fork; no runtime. |
| P1-6 (R5) | PARTIALLY RESOLVED | Writer admission; no enforcement mechanism. |
| P1-7 (R5) | PARTIALLY RESOLVED | GC barrier; race. |
| P1-8 (R5) | PARTIALLY RESOLVED | Deletion matrix incomplete. |
| P1-9 (R5) | OWNER-DEPENDENT | D3/D9 policy gate. |
| P2-4 (R5) | OWNER-DEPENDENT | D10. |
| P2-5 (R5) | PARTIALLY RESOLVED | Marker; replay gaps. |
| P2-6 (R5) | PARTIALLY RESOLVED | Tests specified, not executed. |

Counts: **0 RESOLVED**, **32 PARTIALLY RESOLVED**, **1 NOT RESOLVED**, **8
OWNER-DEPENDENT**, **0 REGRESSED**, **0 NOT APPLICABLE**.

## 16. New findings

### N-01 — P0 — Lock file is not bound to one canonical lock directory

- **Document/section:** `T21_R5_TARGET_ARCHITECTURE_DESIGN.md` §3.
- **Scenario:** Process A uses `<lock_dir_A>/<dbhash>.lock`; process B uses
  `<lock_dir_B>/<dbhash>.lock` for the same DB. Both acquire `LOCK_EX`.
- **Why not prevented:** `lock_dir` is a placeholder; no canonical derivation or
  single installation root is specified.
- **Consequence:** Two writers; fifth-review P0-1 lock bypass recurs.
- **Remediation:** One canonical lock directory per database/installation; open it
  `O_DIRECTORY|O_NOFOLLOW`; require the same path for every entry point.
- **Acceptance:** T-LOCK-17 same DB/different lock_dir must contend.
- **Blocking:** Yes.

### N-02 — P0 — GC can delete a snapshot referenced after recheck

- **Document/section:** `T21_R5_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md`
  §4 steps 2–3.
- **Scenario:** GC rechecks and commits; a new run inserts a reference; GC renames
  and deletes the snapshot.
- **Why not prevented:** recheck and rename are separate; reference insertion does
  not check `DELETE_INTENT`.
- **Consequence:** Referenced valid snapshot deleted; evidence loss.
- **Remediation:** Hold write lock across recheck+rename, or reject references to
  `DELETE_INTENT`/`QUARANTINED` in the same write transaction; CAS `WHERE state='LIVE'`.
- **Acceptance:** T-GC-07 race test; no referenced snapshot enters quarantine.
- **Blocking:** Yes.

### N-03 — P1 — `snapshot_refs` is referenced but not defined

- **Document/section:** `T21_R5_DATA_SCHEMA_AND_INTEGRITY_SPECIFICATION.md`.
- **Evidence:** GC admission checks `snapshot_refs`; schema has no such table/FK.
- **Consequence:** GC admission predicate is unimplementable.
- **Remediation:** Define `snapshot_refs(snapshot_id, run_id, kind, ...)` with FKs
  and exact GC query.
- **Acceptance:** DDL + T-GC-04/05.
- **Blocking:** Yes.

### N-04 — P1 — Writer admission is not mechanically enforced

- **Document/section:** `T21_R5_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md`
  writer admission.
- **Evidence:** “Every protected write uses BEGIN IMMEDIATE”; no single helper,
  static check, or deferred-transaction test.
- **Consequence:** Future code path can bypass `write_mode`.
- **Remediation:** `protected_write()` helper; static check; T-SQL-03.
- **Acceptance:** Static check + test; T1/T2/T5/T6 enumerated.
- **Blocking:** Yes.

### N-05 — P1 — Policy gate is not enforceable against the current cache path

- **Document/section:** `T21_R5_SECURITY_RETENTION_AND_ENCRYPTION_SPECIFICATION.md`
  §1–3; `data/providers.py`.
- **Evidence:** Current provider writes `.cache` via temp+`os.replace`; R5 says
  existing cache is quarantined but no startup scan/quarantine/migration.
- **Consequence:** Raw provider data can persist before D3/D9 approval.
- **Remediation:** Policy check in provider/cache write; startup scan/quarantine;
  T-POL-04.
- **Acceptance:** No `.cache` write when D3/D9 undecided.
- **Blocking:** Yes.

### N-06 — P1 — Filesystem allowlist/unsupported-FS detection unspecified

- **Document/section:** `T21_R5_TARGET_ARCHITECTURE_DESIGN.md` §2.
- **Evidence:** “statfs allowlist” with no exact list or NFS/SMB/FUSE rejection test.
- **Consequence:** Unsupported network FS may pass; flock semantics not guaranteed.
- **Remediation:** Exact allow/deny list + tests.
- **Acceptance:** T-LOCK-18 unsupported FS rejected before SQLite open.
- **Blocking:** Yes.

### N-07 — P2 — No test for O_RDONLY + LOCK_EX

- **Document/section:** `T21_R5_TEST_AND_EVIDENCE_STRATEGY.md`.
- **Evidence:** T-LOCK-11–16 do not cover read-only descriptor acquisition.
- **Consequence:** Portability regression could break the lock.
- **Remediation:** T-LOCK-19: 0444, O_RDONLY, LOCK_EX, second process fails.
- **Acceptance:** Test specified/executed.
- **Blocking:** No, but required before implementation.

### N-08 — P2 — `lock_dir_fd` acquisition/provisioning unspecified

- **Document/section:** `T21_R5_TARGET_ARCHITECTURE_DESIGN.md` §3 step 3.
- **Evidence:** `openat(lock_dir_fd, ...)` used; no `open(lock_dir, O_DIRECTORY|
  O_NOFOLLOW)` or owner/mode check.
- **Consequence:** Lock directory identity unverified.
- **Remediation:** Specify open flags/owner/mode and provisioning check.
- **Acceptance:** Startup check + test.
- **Blocking:** No, but required before implementation.

### N-09 — P2 — Marker generation uniqueness/replay incomplete

- **Document/section:** `T21_R5_DURABILITY_BACKUP_AND_RESTORE_SPECIFICATION.md`.
- **Evidence:** `generation_id PK` only; no replay nonce/monotonic high-water rule.
- **Consequence:** Replayed marker with same generation could be accepted.
- **Remediation:** Generation uniqueness + replay rejection + high-water monotonicity.
- **Acceptance:** T-BAK-09 replay evidence.
- **Blocking:** No.

### N-10 — P2 — Deletion matrix incomplete

- **Document/section:** `T21_R5_SNAPSHOT_AND_GARBAGE_COLLECTION_SPECIFICATION.md`
  §5.
- **Evidence:** Missing combinations listed in §10.
- **Consequence:** Ambiguous state may be resolved inconsistently.
- **Remediation:** Exhaustive matrix; `RECOVERY_REQUIRED` for every ambiguity.
- **Acceptance:** Matrix completeness test.
- **Blocking:** No, but required before implementation.

### N-11 — P2 — Five extra R5 personal-deployment docs conflict with D1–D9

- **Document/section:** `T21_R5_REQUIREMENT_TRACEABILITY_MATRIX.md`,
  `T21_R5_ARCHITECTURE_CHANGELOG.md`, personal-deployment docs.
- **Evidence:** Extra table reuses D6 snapshot retention and D8 local audit, while
  owner register defines D6 duplicate `/val`, D8 external write API.
- **Consequence:** Decision-ID ambiguity if treated as architecture.
- **Remediation:** Keep out of 17-file package or use PD1–PD9 only.
- **Acceptance:** 17-file manifest; no legacy ID redefinition.
- **Blocking:** No for 17-file design; yes if extra docs are in scope.

### N-12 — P2 — No implementation or runtime evidence

- **Document/section:** all R5 docs.
- **Evidence:** “No implementation exists”; tests SPECIFIED/NOT EXECUTED.
- **Consequence:** Design invariants not proven at runtime.
- **Remediation:** Implement behind flags; execute T-LOCK/T-BAK/T-GC/T-POL/T-SQL.
- **Acceptance:** Executed test artifacts.
- **Blocking:** Yes for implementation, not for design review.

## 17. Owner decision status

All D1–D10 remain **UNDECIDED**. No document silently approves one.

| Decision | Status | Effect |
|---|---|---|
| D1 single-instance permanence | UNDECIDED | Blocks implementation |
| D2 retention period | UNDECIDED | Blocks implementation |
| D3 provider licensing/raw retention | UNDECIDED | Blocks raw storage |
| D4 RPO | UNDECIDED | Blocks backup implementation |
| D5 RTO | UNDECIDED | Blocks restore implementation |
| D6 duplicate `/val` | UNDECIDED | Blocks job/outbox policy |
| D7 signing/non-repudiation | UNDECIDED | Conditional; Mode A only |
| D8 future external write API | UNDECIDED | Out of current scope |
| D9 encryption-at-rest | UNDECIDED | Blocks sensitive storage |
| D10 Windows service identity/SDDL | UNDECIDED | Blocks Windows mode |

D1–D6 block implementation. D3/D9 block affected raw/sensitive storage. D10 blocks
Windows mode. Architecture acceptance would not authorize implementation.

## 18. Test and evidence status

- 33 unique test IDs exist in `T21_R5_TEST_AND_EVIDENCE_STRATEGY.md`.
- Every test ID referenced by R5 documents exists; no missing/duplicate IDs.
- R5 reports **no tests executed**; all statuses are SPECIFIED / NOT IMPLEMENTED /
  NOT EXECUTED / NO PASS CLAIM.
- Missing critical test: O_RDONLY + LOCK_EX (N-07).
- Missing critical test: canonical lock_dir binding (N-01).
- Missing critical test: GC reference insertion between recheck and rename (N-02).
- Missing test: unsupported filesystem rejection (N-06).
- T-LOCK-11–16, T-BAK-07–09, T-GC-04–06, T-POL-02–04, T-SQL-01/02 exist as
  specifications only.

No test is upgraded to PASSED. Independent runtime evidence exists only for the
Linux `flock` open-mode check in §5; that is not an R5 test execution.

## 19. Implementation readiness

**NOT READY.** Implementation is blocked by:

- N-01 (P0 lock identity)
- N-02 (P0 GC deletion race)
- N-03 (P1 undefined `snapshot_refs`)
- N-04 (P1 writer admission enforcement)
- N-05 (P1 policy gate enforcement)
- N-06 (P1 FS allowlist)
- D1–D6, D3/D9, D10 owner decisions
- No implementation/runtime evidence

## 20. Exact evidence required to close unresolved findings

| Finding | Required evidence |
|---|---|
| N-01 | Canonical lock-directory specification + T-LOCK-17 same-DB/different-lock-dir test |
| N-02 | GC reference-insertion guard or lock-held rename + T-GC-07 race test |
| N-03 | `snapshot_refs` DDL, FKs, unique constraints, exact GC query |
| N-04 | Single `protected_write()` helper + static check + T-SQL-03 deferred bypass test |
| N-05 | Provider/cache policy check + startup cache quarantine + T-POL-04 |
| N-06 | Exact `statfs` allow/deny list + T-LOCK-18 NFS/SMB/FUSE rejection |
| N-07 | T-LOCK-19 O_RDONLY + LOCK_EX cross-process test |
| N-08 | `lock_dir` open/provisioning flags, owner/mode checks + startup test |
| N-09 | Generation uniqueness/replay rule + T-BAK-09 replay evidence |
| N-10 | Exhaustive deletion matrix + completeness test |
| N-11 | Exactly 17-file package manifest; no legacy D1–D9 redefinition |
| N-12 | Implemented code + executed T-LOCK/T-BAK/T-GC/T-POL/T-SQL artifacts |

## 21. Summary table

| Metric | Count |
|---|---:|
| P0 | **2** |
| P1 | **4** |
| P2 | **6** |
| P3 | **0** |
| Historical findings resolved | **0** |
| Historical findings partially resolved | **32** |
| Historical findings unresolved | **1** (P0-1) |
| Historical findings owner-dependent | **8** |
| New findings | **12** |
| Implementation authorization | **NONE** |
| Runtime evidence | **NONE** (except independent Linux flock check, not an R5 test) |

## 22. Formal verdict

# REJECT

R5 does not establish the single-instance invariant because the lock file is not
bound to one canonical lock directory. It does not establish the snapshot-deletion
invariant because GC can delete a snapshot referenced after the recheck. These are
P0 data-integrity defects. The read-only Linux `flock(LOCK_EX)` design itself is
valid and independently reproduced, so it is not a basis for rejection.

No implementation is authorized. No T20 Revision 23, Phase 2, 50-stock validation,
production rollout, or production-readiness claim is authorized. All owner
decisions D1–D10 remain undecided.
