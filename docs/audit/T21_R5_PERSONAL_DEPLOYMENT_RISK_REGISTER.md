# T21 R5 — PERSONAL DEPLOYMENT RISK REGISTER

Status: **PROPOSED — OWNER ACCEPTANCE REQUIRED**
Companion to: `T21_R5_PERSONAL_DEPLOYMENT_SCOPE_RESET.md`
Implementation authorization: **NONE**

Likelihood/impact are UNKNOWN where no operational evidence exists. No numerical
risk scores are claimed.

| Risk ID | Description | Likelihood | Impact | Mitigation | Residual | Owner acceptance | Blocks? |
|---|---|---|---|---|---|---|---|
| PR-01 | Process crash during write | UNKNOWN | UNKNOWN | SQLite WAL/FULL, transactions, startup integrity | committed data durable; in-flight lost | Yes | Yes |
| PR-02 | Machine restart during backup | UNKNOWN | UNKNOWN | durable backup state, recovery, no resume writes | incomplete backup invalid | Yes | Yes |
| PR-03 | DB backup without matching snapshots | UNKNOWN | HIGH | membership before copy, hash/manifest verification | missing snapshot fails restore | Yes | Yes |
| PR-04 | Snapshot deletion during backup | UNKNOWN | HIGH | GC denied while write_mode != OPEN; membership | none if enforced | Yes | Yes |
| PR-05 | Partial garbage collection | UNKNOWN | UNKNOWN | DELETE_INTENT/quarantine/unlink matrix | file may remain quarantined | Yes | Yes |
| PR-06 | Duplicate job execution | UNKNOWN | UNKNOWN | idempotency key, job state, single process | duplicate delivery possible | Yes | Yes |
| PR-07 | Missing provider observations | UNKNOWN | HIGH | immutable observations, qualification gate | valuation may abstain | Yes | Yes |
| PR-08 | Historical valuation non-reproducibility | UNKNOWN | HIGH | run inputs/versions/hashes; R-1–R-3 | missing source data may limit replay | Yes | Yes |
| PR-09 | Provider licensing violation | UNKNOWN | HIGH | D3 evidence gate; raw disabled until verified | legal/contract risk | Yes | Yes |
| PR-10 | Loss of local storage | UNKNOWN | HIGH | local backup, restore drill, off-machine copy decision | data loss | Yes | Yes |
| PR-11 | Unauthorized access to personal machine | UNKNOWN | HIGH | OS account, disk encryption if approved, local permissions | host compromise out of scope | Yes | Yes |

## Residual-risk statements

- Local hash chains do not protect against a privileged administrator rewriting
  events, checkpoints, and backups.
- Local file permissions do not protect against a fully privileged host compromise.
- No zero-loss or guaranteed-RPO claim is made.
- No production readiness is claimed.

**T21 R5 PERSONAL DEPLOYMENT RISK REGISTER COMPLETE — PROPOSED.**
