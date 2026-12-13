# T21 REVISION 4 — REQUIREMENTS AND NECESSITY MATRIX

Revision: **R4**
Supersedes: R3 requirements matrix
Role B findings addressed: P0-1, P1-1–P1-4, P2-1–P2-3
Authoritative subsystem: requirement classification
Implementation authorization: **NONE**

| Capability | Classification | Requirement |
|---|---|---|
| Linux abstract socket lock | REQUIRED NOW | kernel namespace; no unlink/path lock |
| Windows named mutex | REQUIRED NOW | explicit ACL; Global namespace |
| Durable backup state | REQUIRED NOW | `backup_generations` before quiesce |
| Membership-before-copy | REQUIRED NOW | protect snapshots before copy |
| Recoverable GC | REQUIRED NOW | intent/quarantine/unlink states |
| D3/D9 pre-capture gate | REQUIRED NOW | before raw persist/cache/snapshot |
| Audit Mode A | REQUIRED NOW | local tamper evidence only |
| Audit Mode B | NOT REQUIRED NOW | external anchor not approved |
| Repro schema | REQUIRED NOW | field-level replay record |
| Provider observations | REQUIRED NOW | immutable per attempt |
| Jobs/outbox | REQUIRED NOW | lease/generation/at-least-once |
| External CAS/anchor/ledger/KMS | NOT REQUIRED NOW | no external mutation/non-repudiation |

## Findings

| Finding | Requirement | Status | Test |
|---|---|---|---|
| P0-1 lock bypass | R4-LOCK-01 | RESOLVED IN DESIGN | T-LOCK-06–10 |
| P1-1 durable backup | R4-BACKUP-01 | RESOLVED IN DESIGN | T-BAK-03–06 |
| P1-2 GC deletion recovery | R4-GC-01 | RESOLVED IN DESIGN | T-GC-02/03 |
| P1-3 audit trust | R4-AUDIT-01 | RESOLVED IN DESIGN | T-AUD-03 |
| P1-4 D3/D9 gate | R4-POLICY-01 | OWNER DECISION REQUIRED | T-POL-01 |
| P2-1 adversarial tests | R4-TEST-01 | RESOLVED IN DESIGN | T-LOCK-06–10/T-BAK-03–06 |
| P2-2 Windows lock | R4-LOCK-02 | RESOLVED IN DESIGN | T-LOCK-09 |
| P2-3 completion marker | R4-BACKUP-02 | RESOLVED IN DESIGN | T-BAK-05 |

D1–D6 and D9 block implementation; D3 blocks raw capture.

**T21 R4 REQUIREMENTS AND NECESSITY MATRIX COMPLETE.**
