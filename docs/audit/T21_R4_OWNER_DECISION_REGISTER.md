# T21 REVISION 4 — OWNER DECISION REGISTER

Revision: **R4**
Supersedes: R3 owner decision register
Role B findings addressed: P1-4, P2-9
Authoritative subsystem: owner policy decisions
Implementation authorization: **NONE**

No decision is approved. All statuses are **UNDECIDED**.

| ID | Question | Options | Recommended (not approved) | Impact | Blocking | Status |
|---|---|---|---|---|---|---|
| D1 | Permanent single-instance? | single; multi-instance | single-instance | SQLite vs PostgreSQL | P1/P8 | UNDECIDED |
| D2 | Retention period | 1y/7y/indefinite | 7y runs; raw per D3 | backup/retention | P4/P9 | UNDECIDED |
| D3 | Vendor licensing/raw retention | allowed/restricted/prohibited/review | `OWNER_REVIEW_REQUIRED`; raw disabled until verified | raw evidence/replay | P2/P3 | UNDECIDED |
| D4 | RPO | 1h/24h | 24h (not approved) | backup cadence | P4 | UNDECIDED |
| D5 | RTO | 1h/4h | 4h (not approved) | restore acceptance | P4 | UNDECIDED |
| D6 | Duplicate `/val` | reuse/reject/new/identical/attach | no production policy; mechanism supports all | idempotency/UX | P8 | UNDECIDED |
| D7 | Signing/non-repudiation | none/local chain/KMS/external anchor | local Mode A only; no external claim | audit trust | No now; yes if required | UNDECIDED |
| D8 | Future external write API | none/planned | no external writes; no CAS | future integration | No now; yes if write API | UNDECIDED |
| D9 | Encryption-at-rest | none/OS volume/app-level/backup encryption | no claim until selected; OS volume if available | sensitive data/backup | P2/P4/P9 | UNDECIDED |

## Rules

- D1–D6 block implementation.
- D3 blocks any raw provider persistence; D9 blocks sensitive storage/backup modes.
- D7/D8 are future triggers; new architecture review if scope changes.
- Provisional defaults are not approvals; approval needs date, approver, evidence,
  scope.

**T21 R4 OWNER DECISION REGISTER COMPLETE.**
