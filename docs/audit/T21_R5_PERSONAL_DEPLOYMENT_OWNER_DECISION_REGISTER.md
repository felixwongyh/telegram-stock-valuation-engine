# T21 R5 — PERSONAL DEPLOYMENT OWNER DECISION REGISTER

Status: **PROPOSED — NO APPROVAL RECORDED**
Companion to: `T21_R5_PERSONAL_DEPLOYMENT_SCOPE_RESET.md`
Implementation authorization: **NONE**

> Filename note: the exact requested path `docs/audit/T21_R5_OWNER_DECISION_REGISTER.md`
> is already occupied by the prior R5 owner register
> (`83ed678349fa7bf93bc120175733dc9d9f963c08d22ab21c7576c6cd32a1c11a`).
> That file is a previous revision and was **not modified**. This companion
> register uses the personal-deployment prefix to avoid overwriting it.

## Decision table

Legacy D1–D9 meanings remain preserved in the prior register. The table below uses
`PD` personal-deployment decisions and maps them to legacy IDs. D3 and D9 preserve
the original legal/security meaning.

| ID | Required decision | Proposed default (not approved) | Alternatives | Consequences/risks | Blocks? | Approval required |
|---|---|---|---|---|---|---|
| PD1 | Supported deployment topology | single owner, single machine, single local DB, one app instance | multi-instance; multi-host | multi-host needs distributed locking/consensus | Yes | Owner confirms A1–A5 |
| PD2 | Single-instance mechanism | host-local advisory lock on a stable local lock file; second process exits; crash releases; reboot safe | no lock; DB-only lock | stale file harmless; unsupported netns/containers excluded | Yes | Owner approves mechanism |
| PD3 | Provider data storage/licensing (legacy D3) | `OWNER_REVIEW_REQUIRED`; raw disabled until verified | allowed/restricted/prohibited | legal/contractual risk | Yes | Owner records provider, date, terms, evidence |
| PD4 | Backup frequency/retention (legacy D2/D4) | daily local backup; retention 7 years for runs; raw per PD3 | other cadence/retention | data loss/disk cost | Yes | Owner approves cadence/retention |
| PD5 | Recovery objectives (legacy D4/D5) | no invented RPO/RTO; require owner decision | 1h/24h RPO; 1h/4h RTO | recovery may be slower than expected | Yes | Owner records RPO/RTO and restore drill |
| PD6 | Snapshot/historical retention (legacy D2) | retain run evidence for 7 years; snapshots while referenced | shorter/longer | evidence loss | Yes | Owner approves |
| PD7 | Local encryption (legacy D9 subset) | no encryption claim; OS full-disk recommended, not assumed | OS volume/app-level/backup encryption | local theft exposure | Yes | Owner approves mode |
| PD8 | Local audit integrity (legacy D7 subset) | local hash chain; no external non-repudiation | external anchor/KMS | privileged local rewrite undetectable | No for local traceability; yes if stronger claim | Owner accepts limitation |
| PD9 | Raw/sensitive storage (legacy D3/D9) | raw disabled until PD3/PD7 approved; existing raw quarantined/reported | allow restricted raw; no raw | legal/security exposure | Yes | Owner approves policy |

## Legacy mapping

| Legacy | Meaning | Personal decision |
|---|---|---|
| D1 | Permanent single-instance | PD1/PD2 |
| D2 | Retention period | PD4/PD6 |
| D3 | Vendor licensing/raw retention | PD3/PD9 |
| D4 | RPO | PD5 |
| D5 | RTO | PD5 |
| D6 | Duplicate `/val` | **UNDECIDED; not redefined here** |
| D7 | Signing/non-repudiation | PD8 (local only) |
| D8 | Future external write API | **OUT OF SCOPE** |
| D9 | Encryption-at-rest | PD7/PD9 |

D6 remains an owner decision in the prior register; this scope reset does not
change it. D8 external write API is out of current scope.

## Rules

- No proposed default is an approval.
- PD1–PD6 and PD9 block implementation until approved.
- PD7 blocks any sensitive/raw storage mode requiring encryption.
- PD8 blocks only stronger non-repudiation claims.
- PD3/PD9 cannot be resolved without provider-specific evidence.

**T21 R5 PERSONAL DEPLOYMENT OWNER DECISION REGISTER COMPLETE — PROPOSED.**
