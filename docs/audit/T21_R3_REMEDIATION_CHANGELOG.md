# T21 REVISION 3 — REMEDIATION CHANGELOG

Revision: **R3**
Supersedes: R2 remediation changelog
Role B findings addressed: all third-review findings and earlier findings
Authoritative subsystem: remediation status
Implementation authorization: **NONE**

## 1. Third-review remediation

| Finding | Status | Resolution |
|---|---|---|
| P1-1 lock substitution | RESOLVED IN DESIGN | OS-native named semaphore/mutex; metadata not ownership |
| P1-2/P1-11 backup ambiguity | RESOLVED IN DESIGN | one quiesced backup generation protocol |
| P1-3 schema/prose mismatch | RESOLVED IN DESIGN | field-level `run_inputs` reconciliation |
| P1-4/P1-16 audit checkpoints | RESOLVED IN DESIGN | `audit_checkpoints` + verification |
| P1-9/P1-15 backup membership | RESOLVED IN DESIGN | `backup_snapshot_members` FKs |
| P1-10 GC/backup | RESOLVED IN DESIGN | GC checks refs + membership |
| P1-14/P2-9 encryption | OWNER DECISION REQUIRED | D9 safe modes |
| P2-2/P2-7/P2-8 test registry | RESOLVED IN DESIGN | canonical T-RET-01 and registry |

## 2. Historical findings

All first/second-review findings remain accounted for in
`T21_R3_CONSOLIDATED_FINDING_REGISTER.md`. P1-8 and P2-3 remain owner-dependent.

## 3. Cross-document consistency audit

| Check | Result |
|---|---|
| Lock protocol identical | Yes: named OS lock only |
| One backup protocol | Yes: quiesced generation; online alternative unsupported |
| Backup/snapshot identifiers consistent | Yes: generation_id/snapshot_id |
| Backup membership enforceable | Yes: `backup_snapshot_members` |
| GC predicates cover refs/backup/legal hold | Yes |
| `run_inputs` matches replay prose | Yes: field table |
| Audit checkpoint schema matches verification | Yes |
| Triggers match protected tables | Yes: DDL requirement |
| Encryption policy matches D9 | Yes: undecided/safe modes |
| Test IDs exist | Yes: canonical registry; T-RET-01 present |
| Traceability resolves | Yes: 25 findings mapped |
| FKs point to defined keys | Yes: schema table |
| Deletion respects retention/backup | Yes |
| Migration preserves history | Yes |
| D1–D9 represented | Yes; all UNDECIDED |
| D6 not hard-coded | Yes |
| Qualification no false durable result | Yes: T5 |
| No premature user success | Yes: separate states |
| Failure paths handled | Yes: matrix/tests |
| No guarantee exceeds SQLite/OS/FS | Yes: limits stated |

## 4. Unresolved / limitations

- D1–D9 UNDECIDED; D1–D6 block implementation; D9 gates sensitive modes.
- D3 vendor licensing unverified.
- No implementation/runtime evidence.
- Bit-for-bit determinism not claimed.
- Privileged admin can rewrite local chain/checkpoints; no external non-repudiation.
- Multi-instance/network-mounted DB unsupported.

## 5. Forbidden actions

No source, tests, CI, dependencies, configuration, runtime infrastructure, DB
migrations, README, original T21/R1/R2 files, or Role B reports were modified. No
commit/push/merge/reset/rebase/cherry-pick/force-update. T20 Revision 23 not
started; Phase 2 blocked; 50-stock test not started; implementation not authorized.

**T21 R3 REMEDIATION CHANGELOG COMPLETE.**
