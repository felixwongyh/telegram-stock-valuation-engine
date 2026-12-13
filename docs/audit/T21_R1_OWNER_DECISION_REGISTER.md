# T21 REVISION 1 — OWNER DECISION REGISTER

Revision: **R1**
Supersedes: none (new register)
Role B findings addressed: P1-1, P1-8, P2-3, plus open owner policy
Implementation authorization: **NONE**

No decision below is approved. `UNDECIDED` is intentional. A provisional default
is a design fallback, not an owner decision.

| ID | Question | Why it matters | Options | Safe provisional default | If unresolved | Blocks implementation? | Status |
|---|---|---|---|---|---|---|---|
| D1 | Is single-instance deployment permanent? | Selects SQLite lock vs PostgreSQL/multi-instance | single-instance; multi-instance; undecided | enforce one process per DB; multi-instance unsupported | architecture cannot be frozen | Yes | UNDECIDED |
| D2 | Raw-data and run retention period | Backup/retention/deletion design | 1y; 7y; indefinite; other | retain runs; raw only while licence permits; no deletion | retention schema/backup unclear | Yes | UNDECIDED |
| D3 | Vendor licence for raw provider data | Legal permission to store/redistribute | verified allowed; restricted; prohibited; review required | `OWNER_REVIEW_REQUIRED`; no indefinite raw retention | raw snapshot design cannot be approved | Yes | UNDECIDED |
| D4 | RPO | Backup cadence/data-loss tolerance | 1h; 24h; other | propose 24h, not approved | backup acceptance undefined | Yes | UNDECIDED |
| D5 | RTO | Restore time tolerance | 1h; 4h; other | propose 4h, not approved | recovery acceptance undefined | Yes | UNDECIDED |
| D6 | Duplicate `/val` semantics | Whether duplicate returns prior run or fresh run | return existing; create fresh; ask user | return existing with visible duplicate marker | idempotency behavior undefined | Yes | UNDECIDED |
| D7 | External signing/non-repudiation | Whether KMS/HSM or external anchor is needed | none; local hash chain; KMS; external anchor | local DB restrictions + audit hash chain only | future non-repudiation unclear | No for current; yes if required | UNDECIDED |
| D8 | Future external write API | Whether CAS/fencing/identity ledger becomes necessary | no write API; write API planned; undecided | no external writes; T20 protocol not adopted | future integration risk | No now; yes if write API | UNDECIDED |

## Decision consequences

- D1–D6 block implementation authorization.
- D7 is not required for the current read-only product; it becomes blocking if
  non-repudiation is required.
- D8 is a future trigger; if external writes are added, a new architecture review
  is required before implementation.

## Approval record

Owner: **NOT PROVIDED**

No decision may be inferred from T21 documents, the Role B review, or this
register. Implementation remains blocked until explicit owner approval is recorded.

**T21 R1 OWNER DECISION REGISTER COMPLETE.**
