# T21 REVISION 5 — OWNER DECISION REGISTER

Revision: **R5**
Supersedes: R4 owner register
Role B findings addressed: P1-9, P2-4
Authoritative subsystem: owner policy decisions
Implementation authorization: **NONE**

All statuses **UNDECIDED**.

| ID | Question | Options | Recommended (not approved) | Blocking |
|---|---|---|---|---|
| D1 | Permanent single-instance? | single; multi | single-instance | P1/P8 |
| D2 | Retention period | 1y/7y/indefinite | 7y runs; raw per D3 | P4/P9 |
| D3 | Vendor licensing/raw retention | allowed/restricted/prohibited/review | `OWNER_REVIEW_REQUIRED`; raw disabled | P2/P3 |
| D4 | RPO | 1h/24h | 24h (not approved) | P4 |
| D5 | RTO | 1h/4h | 4h (not approved) | P4 |
| D6 | Duplicate `/val` | reuse/reject/new/identical/attach | no production policy | P8 |
| D7 | Signing/non-repudiation | none/local chain/KMS/external anchor | Mode A only; no external claim | conditional |
| D8 | Future external write API | none/planned | no external writes; no CAS | conditional |
| D9 | Encryption-at-rest | none/OS volume/app-level/backup | no claim until selected | P2/P4/P9 |
| D10 | Windows service identity/SDDL | service SID/SDDL config; no Windows | no Windows mode until exact SID/SDDL approved | Windows mode |

Rules: D1–D6 block implementation; D3/D9 block raw/sensitive storage; D10 blocks Windows mode; provisional defaults are not approvals.

**T21 R5 OWNER DECISION REGISTER COMPLETE.**
