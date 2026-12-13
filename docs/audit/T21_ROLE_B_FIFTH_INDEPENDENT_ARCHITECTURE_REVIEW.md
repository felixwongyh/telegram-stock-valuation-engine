# T21 — FIFTH INDEPENDENT ROLE B ARCHITECTURE REVIEW

## 1. Executive verdict

# REJECT — IMPLEMENTATION REMAINS BLOCKED

R4 improves the lock design and backup state machine, but the Linux abstract-socket
lock is scoped to the network namespace. Two processes/containers in different
network namespaces can bind the same abstract name while accessing the same DB
volume. R4 declares multi-container deployment unsupported but does not detect or
reject it. This is a P0 lock bypass.

Backup/GC ordering and the missing policy-gate stage in the lifecycle also remain
material.

## 2. Verified repository baseline

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Worktree | Pre-existing audit changes preserved; fifth review report added |
| Source/tests/CI | No changes |

## 3. Integrity and SHA256 verification

All 17 R4 documents exist. Verified hashes:

- Current: `1b5ebe6226047ed02b216c780da75b0cec18e1ae12a16a14a1fc287a2289c325`
- Requirements: `6c862887b2007db7531de7fd46871f6f625cd13279da4deb01d159ca0eb33a21`
- Threat: `a563b960d25c663b7f22eb469ea554f4f42829027748f66f46736ae668411967`
- Target: `75af3b405c2270ef85f6b53390aebc659ba688ed0478f8c14191d872b2bbb210`
- Schema: `beb1317974522dae95b5b7d8a9190bb1fd392dfd86750d9125b22162eb981257`
- Durability: `72f2cc4e7dd7e4ab06aaf2a4297db13e4462afb78866498d65a57213cabfa459`
- Snapshot/GC: `ed0378850a114d3ee06caf54fa725cb81207ff4343ed471e72c238551f08034e`
- Job/outbox: `95730a0b6406d42a7e0307ea2f51ea8b63564661bc3ef1498977971c059a2f7c`
- Repro/audit: `508d10d0cc7f94e0ceafea060ef0b43e2d88d8d4644cd43cada82763fad89b74`
- Security: `d882d905adf0c8332e44362898f0a0926b21935fc4afb811e735d7e69fcc4be0`
- Migration: `77f0d887c53268280f3fa1ed30fcbd63d7487fc2bf989a09a73ccc1def532404`
- Test: `e57a18b1001b0ac4541c693d09ec4d2fff1ac34ff027cc7060b989938bb35db2`
- Roadmap: `f04c7b2165849703d8bf1b5b6301107d936ffa35df7388e9047969511ee88196`
- Owner: `57440662a2d7791f68bcec9e02711507622e5911af8a4e36d525d8c5610861c9`
- Traceability: `deac6372409c1de14f447d6c3ad730d68eb75e68cc9729e8a305108f3a648b9f`
- Consolidated: `37e24ed4c82fd89b44f84841fde1294f1627b5c7abdd592819946ca7bd023833`
- Changelog: `b139200c0c170bca195be468c41de9b14e3d55a93fa4a0b8523d1bbf43accbbd`

Prior T21/R1/R2/R3 and all four Role B reports remain unchanged. Fourth-review
hash verified: `b1f94b7e910546ee3882ea8b56a0776733688297d055b7efad31a4e11fdaf5a0`.

## 4. Scope and methodology

Read-only inspection of R4, schema, backup/GC, security, roadmap, test registry,
traceability, and prior reviews; static adversarial reasoning about Linux network
namespaces, SQLite transactions, filesystem crash windows, and policy gates. No
tests were executed.

## 5. Fourth-review P0-1 re-audit

**NOT RESOLVED.** R4 target §2 lines 19-36 selects a Linux abstract Unix socket.
Abstract socket names are scoped to the **network namespace**, not the host or
filesystem. A process in a different network namespace (container, `unshare -n`,
separate pod) with access to the same DB directory can bind the same abstract name
and open the same DB. R4 lines 57-59 declare multi-container shared volumes
unsupported, but there is no runtime detection/rejection of a different network
namespace or shared DB mount. An unsupported configuration that is not reliably
rejected does not close the lock bypass.

## 6. Historical finding reconciliation

| ID | Status | Note |
|---|---|---|
| P1-1 | **REGRESSED / NOT RESOLVED** | Network-namespace lock bypass |
| P1-2 | PARTIALLY RESOLVED | Durable backup state added; active-writer drain not exact |
| P1-3 | RESOLVED | Replay schema fields present |
| P1-4 | PARTIALLY RESOLVED | Mode A limitation stated; local rewrite cannot be detected |
| P1-5 | RESOLVED | Immutable observations |
| P1-6 | PARTIALLY RESOLVED | Publication protocol; GC/backup race remains |
| P1-7/P1-12 | RESOLVED | Job lifecycle/lease |
| P1-8 | OWNER-DEPENDENT | D3 raw retention |
| P1-9/P1-15 | RESOLVED | FK/membership tables |
| P1-10 | PARTIALLY RESOLVED | GC race/backup membership ordering |
| P1-11 | PARTIALLY RESOLVED | Durable state; drain semantics incomplete |
| P1-13 | RESOLVED | UTC/clock fields |
| P1-14/P2-9 | OWNER-DEPENDENT | D9 |
| P1-16 | PARTIALLY RESOLVED | Checkpoints; local trust limit |
| P2-1–P2-8 | PARTIAL/RESOLVED | See matrix |
| P2-3 | OWNER-DEPENDENT | D6 |
| P0-1 | **NOT RESOLVED** | Network-namespace bypass |
| R4-P1-1 | PARTIAL | Durable backup; active writers/drain |
| R4-P1-2 | PARTIAL | GC deletion recovery prose |
| R4-P1-3 | RESOLVED | Mode A limitation |
| R4-P1-4 | PARTIAL | Policy gate not in lifecycle |
| R4-P2-1–P2-3 | PARTIAL | Tests specified, not executed |

## 7. Lock safety analysis

**P0-1 — Linux abstract socket is namespace-scoped.**

- `bind()` success only proves no process in the same network namespace bound that
  name.
- Containers/pods with separate net namespaces but a shared bind-mounted DB
  directory can both bind `\0UVE_<hash>`.
- R4 declares this unsupported but does not check `/proc/self/ns/net`, container
  markers, mount identity, or reject shared DB volumes.
- A second process can also pre-bind the name (DoS), though that is fail-closed for
  the legitimate process.

**Additional:** `realpath()` then `stat()` is TOCTOU-prone; a directory rename/
replacement between calls can change identity. `SOCK_CLOEXEC` does not cover a
fork-without-exec child inheriting the fd. Windows ACL semantics lack an exact
security descriptor/SID and service/interactive access proof.

## 8. Backup state-machine analysis

R4 makes `REQUESTED` + `write_mode=QUIESCING` durable in T-B0. Good. But:

- "Wait for active writers" is prose; no `active_writers` table/lease or exact
  SQLite lock acquisition is defined. A writer that read `OPEN` before T-B0 and has
  not yet acquired the write lock can commit after QUIESCING.
- `QUIESCED` has no exact predicate/transaction proving zero writers.
- Crash after REQUESTED before QUIESCING is recoverable, but crash after a writer
  slips through is not prevented.
- Recovery is not defined as an idempotent state transition table.

## 9. Backup/GC race analysis

Membership is committed before copying, but **not before GC can select the
snapshot**. R4 durability §2 line 55 enumerates then inserts membership; R4
snapshot §3 line 34 checks membership only. GC can run between enumeration and
membership commit, select the snapshot as unreferenced, and delete it. R4
durability §5 says backup holds DB write lock for T-B0/T-B3/T-B7, but the GC
predicate does not check backup generation state (`MEMBERSHIP_FROZEN` or
`QUIESCING`). This is a P1 race.

## 10. Filesystem deletion/recovery analysis

R4 defines `LIVE → DELETE_INTENT → QUARANTINED → UNLINKED → DELETED`, but no exact
reconciliation table/algorithm for:

- DB says DELETED but file exists;
- DB says QUARANTINED but file missing;
- rename succeeded but DB update failed;
- unlink succeeded but DB completion failed;
- unknown/quarantine file.

The design says startup reconciles but does not define the decision predicates or
idempotent recovery transaction. P1.

## 11. Backup marker analysis

Marker fields and ordering are specified (temp → fsync → rename → parent fsync →
DB completion). However:

- no exact temporary-file collision rule;
- no exact behavior if marker exists for a different generation;
- no exact recovery matrix for marker/DB disagreement;
- `completion_marker_sha256` must bind generation_id/db_hash/membership_hash;
  the design states but does not define canonical serialization for the marker.

P2.

## 12. D3/D9 raw-data gate analysis

Security §1 states the gate, and roadmap R4-P2 precedes R4-P3. But the target
lifecycle §3 (lines 69-70) goes from provider attempt (6) to observation (7) to
snapshot publish (9) with no explicit policy-gate stage. Existing `.cache` writes,
shadow snapshots, benchmark capture, debug dumps, and migration of pre-existing raw
files are not traced. A provider observation can be persisted before the gate.
P1.

## 13. Audit trust-boundary analysis

R4 correctly states Mode A detects accidental corruption/inconsistency, not a
privileged rewrite, and does not claim Mode B. The remaining issue is testability:
T-AUD-03 only documents the limitation; no independent comparison point exists.
This is an accurate limitation, not a false guarantee, but local rewrite protection
is NOT PROVIDED.

## 14. Test strategy/evidence

T-LOCK-06–10, T-BAK-03–06, T-GC-02/03, T-AUD-03, T-POL-01 exist. Missing tests:

- network-namespace/container lock bypass;
- realpath/stat TOCTOU;
- writer-read-OPEN race during QUIESCING;
- GC selection before membership commit;
- GC DB/filesystem disagreement matrix;
- marker/generation collision.

No test executed. Test IDs are specifications only.

## 15. Cross-document consistency

- Lock protocol claims single-instance safety but ignores network namespaces.
- Backup says membership before copy, but GC can select before membership.
- Policy gate exists in security/roadmap but not in target lifecycle/cache paths.
- GC states exist but reconciliation predicates are incomplete.
- Windows ACL lacks exact SDDL/SID semantics.
- D1–D9 remain UNDECIDED; no hidden approval found.

## 16. D1–D9 status

All **UNDECIDED**: D1 single-instance permanence; D2 retention; D3 vendor
licensing; D4 RPO; D5 RTO; D6 duplicate `/val`; D7 signing/non-repudiation; D8
external write API; D9 encryption-at-rest. D1–D6 block implementation; D3/D9 block
raw/sensitive storage.

## 17. New findings

| ID | Severity | Finding |
|---|---|---|
| P0-1 | **P0** | Linux abstract socket namespace bypass (container/netns) |
| P1-5 | P1 | realpath/stat TOCTOU; fork-inherited lock fd |
| P1-6 | P1 | active-writer drain not exact; writer can slip after QUIESCING |
| P1-7 | P1 | GC can select before backup membership commit |
| P1-8 | P1 | GC DB/filesystem reconciliation predicates incomplete |
| P1-9 | P1 | policy gate absent from target lifecycle/cache paths |
| P2-4 | P2 | Windows ACL lacks exact SDDL/SID/service proof |
| P2-5 | P2 | marker collision/generation recovery incomplete |
| P2-6 | P2 | missing netns/TOCTOU/writer-race/GC-reconciliation tests |

## 18. Residual risks/limitations

- Two writers possible across Linux network namespaces.
- Backup/GC can lose required snapshot evidence.
- Raw data can be persisted before D3/D9 gate.
- Mode A cannot detect privileged local rewrite.
- No implementation/runtime evidence.
- D1–D9 owner decisions outstanding.

## 19. Implementation readiness

| Dimension | Status |
|---|---|
| Architecture completeness | **INCOMPLETE** |
| Technical feasibility | **PARTIAL** |
| Owner-policy completeness | **INCOMPLETE** |
| Implementation authorization | **NONE** |
| Implementation verification | **NONE** |
| Runtime evidence | **NONE** |
| Production readiness | **NOT ESTABLISHED** |

## 20. Evidence needed to close unresolved findings

- P0-1: detect and reject different network namespaces/container mounts, or use a
  host-wide lock primitive; test netns/container bypass.
- P1-5: open directory fd first, `fstat` it, derive identity from fd; verify path
  inode; close-on-fork/exec policy.
- P1-6: `active_writers` table/lease and exact QUIESCED predicate; writer-race
  test.
- P1-7: GC checks backup generation state or blocks during backup; membership
  commit before enumeration/GC; race test.
- P1-8: exact reconciliation decision table and idempotent transactions.
- P1-9: policy gate stage before provider observation/cache/snapshot; test
  POLICY_BLOCKED.
- P2-4/5/6: exact Windows SDDL, marker collision rules, adversarial tests.

## 21. Formal verdict

# REJECT — IMPLEMENTATION REMAINS BLOCKED

A P0 lock bypass remains. The R4 package cannot be accepted. No implementation,
T20 Revision 23, Phase 2, or 50-stock test is authorized.
