# T21 R6 — FINAL PREPARATION REPORT

## Final verdict

# A. PREPARATION COMPLETE — AWAITING OWNER DECISIONS

R6 closes the sixth-review P0/P1 design gaps and classifies every P2 finding.
No production code, test implementation, CI, configuration, or historical report
was modified. No owner decision was approved. No test was executed or marked PASS.

## Phase 0 — Repository integrity

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Declared HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` — matches |
| Sixth review | `docs/audit/T21_ROLE_B_SIXTH_INDEPENDENT_ARCHITECTURE_REVIEW.md` |
| Sixth-review SHA256 | `5fbdde7d9ed511ff94b717f8589b17cf497d0290c78f2c47412ed95f9fb8f57f` — matches |
| R5 total `T21_R5_*.md` | 22 |
| R5 architecture package | 17 |
| Personal-deployment scope-reset docs | 5 |
| Worktree | Dirty with pre-existing audit artifacts; no source/test/CI changes |

The 5 personal-deployment docs are:
`T21_R5_PERSONAL_DEPLOYMENT_SCOPE_RESET.md`,
`T21_R5_PERSONAL_DEPLOYMENT_OWNER_DECISION_REGISTER.md`,
`T21_R5_PERSONAL_DEPLOYMENT_RISK_REGISTER.md`,
`T21_R5_REQUIREMENT_TRACEABILITY_MATRIX.md`, and
`T21_R5_ARCHITECTURE_CHANGELOG.md`. They are outside the 17-file architecture
package and are not used as architecture evidence.

## Phase 1 — Owner decision closure

Created `T21_R6_OWNER_DECISION_REGISTER.md`.

- D1–D10 remain **UNDECIDED**.
- D2, D3, D4, D5, D6, D9, D10 require owner input.
- D1 permanence is owner policy; the lock mechanism is a technical decision.
- D7 is Mode A only unless the owner demands non-repudiation.
- D8 external write API is removed from scope.
- D1–D6 block implementation; D3/D9 block affected raw/sensitive storage; D10
  blocks Windows mode.

No approval is fabricated.

## Phase 2 — P0 closure

Created `T21_R6_P0_REMEDIATION_SPEC.md`.

### N-01 — Canonical lock directory: CLOSED IN DESIGN

- Fixed `state_root`/`lock_dir` per OS user; no config/env/CLI override.
- Canonical DB identity from resolved parent directory inode + basename.
- Lock dir 0700, owner/mode checks, `O_DIRECTORY|O_NOFOLLOW`.
- Lock file `O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW`, 0600, `nlink==1`.
- `flock(LOCK_EX|LOCK_NB)`; second process exits `SINGLE_INSTANCE_LOCK_HELD`.
- Same DB path always yields the same lock file.
- Unsupported: two users, containers/netns, network FS, hard-link aliases,
  directory replacement.

### N-02 — Snapshot GC race: CLOSED IN DESIGN

Selected protocol B:

- Reference insertion uses `BEGIN IMMEDIATE`, requires `snapshot_deletions.state =
  LIVE`, and rejects `DELETE_INTENT`/`QUARANTINED`.
- GC uses `BEGIN IMMEDIATE`, checks references, and CAS `LIVE → DELETE_INTENT`.
- After intent, no new reference can be inserted.
- Concurrent GC uses `UPDATE ... WHERE state='LIVE'`; one winner.
- Interrupted quarantine moves ambiguous states to `RECOVERY_REQUIRED`; no unsafe
  deletion.

Required tests: T-GC-07–T-GC-18.

## Phase 3 — P1 closure

Created `T21_R6_P1_REMEDIATION_SPEC.md`.

| Finding | Resolution | Status |
|---|---|---|
| N-03 `snapshot_refs` | Table DDL with FKs, ref kinds, unique key, index; reference insertion checks LIVE | DESIGN CLOSED |
| N-04 writer admission | Single `protected_write()` module; AST/grep check; no raw transactions outside helper | DESIGN CLOSED |
| N-05 cache policy | `StoragePolicyGate` before cache read/write; existing cache quarantined; D3/D9 block | DESIGN CLOSED |
| N-06 filesystem allowlist | ext4/XFS/Btrfs/APFS/NTFS-D10; reject NFS/SMB/FUSE/overlay/tmpfs; fail closed | DESIGN CLOSED |

No implementation or test execution is claimed.

## Phase 4 — P2 classification

Created `T21_R6_P2_SCOPE_CLASSIFICATION.md`.

| ID | Classification |
|---|---|
| N-07 O_RDONLY + LOCK_EX test | REQUIRED |
| N-08 lock_dir_fd provisioning | REQUIRED |
| N-09 backup marker replay | OWNER DECISION REQUIRED (D4/D5) |
| N-10 deletion matrix | REQUIRED |
| N-11 D1–D9 identifier conflict | REQUIRED (document precedence; PD1–PD9 for personal) |
| N-12 runtime evidence | REQUIRED BEFORE IMPLEMENTATION |

Out of scope: public SaaS/multi-tenant, external write API (D8), Windows until
D10, containers/netns, network filesystems, HSM/KMS/external anchors, multi-region.

## Phase 5 — Test specification

Created `T21_R6_EXECUTABLE_TEST_MATRIX.md`.

- 36 unique tests.
- Each test has preconditions, steps, expected result, failure condition, and
  evidence path.
- Status: SPECIFIED 36; IMPLEMENTED 0; EXECUTED 0; PASSED 0; FAILED 0.
- No test is marked PASS.

## Phase 6 — Change control

- Production source: **UNCHANGED**
- Existing tests: **UNCHANGED**
- CI/configuration/dependencies: **UNCHANGED**
- Historical Role B reports: **UNCHANGED**
- R5 architecture docs: **UNCHANGED**
- T20 Revision 23: **NOT AUTHORIZED**
- T20 Phase 2: **NOT AUTHORIZED**
- RDCF-50 production remediation/live retest: **NOT AUTHORIZED**
- Commit/push/merge/reset/rebase/cherry-pick: **NONE**

## Residual risks

1. The R6 lock design is simpler than R5: same-user accidental concurrency is
   protected; a malicious same-user process is outside the threat model.
2. Backup marker replay remains owner-dependent because D4/D5 are undecided.
3. The five extra personal-deployment docs still exist; R6 defines precedence
   (owner register authoritative; PD1–PD9 for personal), but they should be
   separated from the 17-file package.
4. No runtime evidence exists. The 36 tests must be executed before implementation
   authorization.
5. N-09 backup marker is not on the critical path unless the owner enables backup.

## Authorization status

**NO IMPLEMENTATION AUTHORIZATION.**

M4/M5, T20 Revision 23, T20 Phase 2, RDCF-50 remediation, live 50-stock retest,
production rollout, and production-readiness are not authorized.

## Next required owner actions

1. Approve or reject D1 single-instance permanence.
2. Decide D2 retention.
3. Decide D3 raw licensing/retention.
4. Decide D4/D5 backup RPO/RTO (or explicitly decline backup).
5. Decide D6 duplicate `/val`.
6. Decide D9 encryption-at-rest.
7. Decide D10 Windows mode (or explicitly remain Linux-only).

After owner decisions, implement R6 P0/P1 behind flags and execute the 36-test
matrix. No PASS claim may be made before execution.
