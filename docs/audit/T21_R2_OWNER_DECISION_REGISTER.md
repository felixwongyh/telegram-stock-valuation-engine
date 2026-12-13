# T21 REVISION 2 — OWNER DECISION REGISTER

Revision: **R2**
Supersedes: R1 owner decision register
Role B findings addressed: P1-1, P1-8, P2-3
Authoritative subsystem: owner policy decisions
Implementation authorization: **NONE**

No decision is approved. `UNDECIDED` is intentional.

| ID | Question | Options/trade-offs | Recommended (not approved) | Consequence if undecided | Blocks | Status |
|---|---|---|---|---|---|---|
| D1 | Permanent single-instance? | single: simple SQLite; multi: PostgreSQL/leases | single-instance | architecture cannot freeze | P1/P7 | UNDECIDED |
| D2 | Retention period | 1y/7y/indefinite; cost vs audit | 7y for runs, raw per D3 | backup/retention unknown | P8 | UNDECIDED |
| D3 | Vendor licence | allowed/restricted/prohibited/review | `OWNER_REVIEW_REQUIRED`; raw disabled until verified | raw retention blocked | P2/P7 | UNDECIDED |
| D4 | RPO | 1h/24h; cost | 24h (not approved) | backup acceptance unknown | P7 | UNDECIDED |
| D5 | RTO | 1h/4h; cost | 4h (not approved) | restore acceptance unknown | P7 | UNDECIDED |
| D6 | Duplicate `/val` | reuse/reject/new/identical/attach | no production policy; mechanism supports all | duplicate behavior undefined | P6 | UNDECIDED |
| D7 | Signing/non-repudiation | none/local chain/KMS/external anchor | local chain only; no external claim | future non-repudiation unclear | No now; yes if required | UNDECIDED |
| D8 | Future external write API | none/planned | no external writes; CAS not adopted | future integration risk | No now; yes if write API | UNDECIDED |

## Rules

- D1–D6 block implementation.
- D7/D8 are future triggers; if requirements change, a new architecture review is
  required.
- A provisional default is not approval.
- Owner approval must include date, approver, evidence, and scope.

**T21 R2 OWNER DECISION REGISTER COMPLETE.**
