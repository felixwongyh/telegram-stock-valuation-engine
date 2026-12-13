# T21 REVISION 5 — REMEDIATION CHANGELOG

Revision: **R5**
Supersedes: R4 remediation changelog
Role B findings addressed: all fifth-review P0/P1/P2 findings
Authoritative subsystem: remediation status
Implementation authorization: **NONE**

## Fifth-review remediation

| Finding | Status | Resolution |
|---|---|---|
| P0-1 netns lock bypass | RESOLVED IN DESIGN | stable local lock-file inode + flock; same inode across net/mount namespaces |
| P1-5 TOCTOU/fork | RESOLVED IN DESIGN | openat/O_NOFOLLOW/fstat; atfork close/CLOEXEC |
| P1-6 writer drain | RESOLVED IN DESIGN | BEGIN IMMEDIATE + write_mode read inside write transaction |
| P1-7 GC race | RESOLVED IN DESIGN | GC denied while write_mode != OPEN; membership before copy |
| P1-8 deletion recovery | RESOLVED IN DESIGN | exact DB/file/quarantine matrix |
| P1-9 policy gate | OWNER-DEPENDENT | policy stage before provider fetch/persistence; D3/D9 |
| P2-4 Windows ACL | OWNER-DEPENDENT (D10) | configurable SID/SDDL; Windows mode blocked |
| P2-5 marker | RESOLVED IN DESIGN | canonical marker + collision/replay recovery |
| P2-6 tests | RESOLVED IN DESIGN | T-LOCK-11–16/T-BAK-07–09/T-GC-04–06/T-POL-02–04 |

## Cross-document consistency

| Check | Result |
|---|---|
| Lock protocol identical | Yes: stable lock-file inode + flock |
| Netns/mount namespace | Yes: same inode; no abstract socket |
| Path/TOCTOU | Yes: openat/O_NOFOLLOW/fstat |
| Fork/inheritance | Yes: atfork close/CLOEXEC |
| Writer admission | Yes: BEGIN IMMEDIATE + write_mode |
| QUIESCED predicate | Yes: write_mode=QUIESCED, no writer lock |
| GC/backup barrier | Yes: GC denied while write_mode != OPEN |
| Membership before copy | Yes |
| Deletion recovery | Yes: matrix |
| Marker completion | Yes: marker+DB hash |
| Policy gate | Yes: lifecycle stage; D3/D9 |
| Existing raw files | Yes: quarantine/report |
| Windows ACL | Owner D10; blocked until approved |
| Audit Mode A | Yes: no independent non-repudiation |
| Test registry | Yes: all referenced IDs exist |
| Traceability | Yes: all findings mapped |
| D1–D10 | All UNDECIDED |
| D6 | Not hard-coded |
| Qualification | T5; no false durable qualified |
| Unsupported guarantees | None claimed |

## Unresolved/limitations

- D1–D10 UNDECIDED; D1–D6 block implementation; D3/D9/D10 block affected modes.
- D3 licensing unverified; D9 encryption not selected; D10 Windows identity not approved.
- No implementation/runtime evidence.
- Mode A cannot protect against privileged local rewrite.
- Network/multi-host/multi-writer DB unsupported.

## Forbidden actions

No source, tests, CI, dependencies, configuration, runtime, executable migrations,
README, original T21/R1/R2/R3/R4, or Role B reports modified. No commit/push/merge/
reset/rebase/cherry-pick/force-update. T20 Revision 23 not started; Phase 2 blocked;
50-stock test not started; implementation not authorized.

**T21 R5 REMEDIATION CHANGELOG COMPLETE.**
