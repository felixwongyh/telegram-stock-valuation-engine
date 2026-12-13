# T21 REVISION 3 — OWNER DECISION REGISTER

Revision: **R3**
Supersedes: R2 owner decision register
Role B findings addressed: P1-8, P1-14, P2-3, P2-9
Authoritative subsystem: owner policy decisions
Implementation authorization: **NONE**

No decision is approved. All statuses are **UNDECIDED**.

| ID | Question | Options | Recommended (not approved) | Impact | Blocking | Status |
|---|---|---|---|---|---|---|
| D1 | Permanent single-instance? | single; multi-instance | single-instance | SQLite vs PostgreSQL | P1/P6 | UNDECIDED |
| D2 | Retention period | 1y/7y/indefinite | 7y runs; raw per D3 | backup/retention | P7/P9 | UNDECIDED |
| D3 | Vendor licensing/raw retention | allowed/restricted/prohibited/review | `OWNER_REVIEW_REQUIRED`; raw disabled until verified | raw evidence/replay | P2/P9 | UNDECIDED |
| D4 | RPO | 1h/24h | 24h (not approved) | backup cadence | P7 | UNDECIDED |
| D5 | RTO | 1h/4h | 4h (not approved) | restore acceptance | P7 | UNDECIDED |
| D6 | Duplicate `/val` | reuse/reject/new/identical/attach | no production policy; mechanism supports all | idempotency/UX | P6 | UNDECIDED |
| D7 | Signing/non-repudiation | none/local chain/KMS/external anchor | local chain only; no external claim | audit trust | No now; yes if required | UNDECIDED |
| D8 | Future external write API | none/planned | no external writes; no CAS | future integration | No now; yes if write API | UNDECIDED |
| D9 | Encryption-at-rest | none/OS volume/app-level/backup encryption | no claim until selected; OS volume if available | sensitive data/backup | P9/deployment | UNDECIDED |

## Rules

- D1–D6 block implementation.
- D9 blocks any mode storing sensitive raw data or backups whose threat model
  requires encryption without an approved control.
- D7/D8 are future triggers; new architecture review required if requirements
  change.
- A provisional default is not approval. Approval needs date, approver, evidence,
  scope.

**T21 R3 OWNER DECISION REGISTER COMPLETE.**
