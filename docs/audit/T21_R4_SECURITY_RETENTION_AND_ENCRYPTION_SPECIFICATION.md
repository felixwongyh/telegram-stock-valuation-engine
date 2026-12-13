# T21 REVISION 4 — SECURITY, RETENTION AND ENCRYPTION SPECIFICATION

Revision: **R4**
Supersedes: R3 security/retention/encryption
Role B findings addressed: P1-4, P2-9
Authoritative subsystem: policy gate, retention, encryption boundary
Implementation authorization: **NONE**

## 1. D3/D9 pre-capture gate

Before any raw provider data is persisted, cached, snapshotted, backed up, exported,
or retained:

1. classify data (public/internal/sensitive/secret);
2. look up provider `storage_policy` licence/retention status;
3. check encryption requirement (D9);
4. resolve approved storage mode;
5. check backup/export permission;
6. write an audit event with policy evidence.

Missing/UNDECIDED policy → `POLICY_BLOCKED`; raw capture fails closed. Only data
explicitly classified non-sensitive and approved may proceed without D3/D9. A later
security phase cannot retroactively authorize earlier raw storage.

## 2. Data classes/access

Public: public filings/market prices. Internal: normalized/results. Sensitive: raw
vendor payloads, logs with IDs. Secret: credentials only in environment. OS
permissions restrict DB/snapshots; no secrets in DB/logs/audit/report; Telegram IDs
only in outbox/audit as required; operator access audited.

## 3. Retention

| Class | Retention | Dependency |
|---|---|---|
| Raw provider payload | D2/D3 | D3 + D9 |
| Normalized data | D2 | D2 |
| Snapshot manifest | D2 | D2 |
| Run/audit | D2 | D2 |
| Telegram delivery | D2 | D2 |
| Logs | 30d proposed | D2 |
| Backups | D2/D4 | D2/D4/D9 |

D2/D3/D9 remain UNDECIDED. No raw retention claim without D3; no sensitive storage
without D9.

## 4. Encryption boundary (D9)

D9 UNDECIDED. Safe modes:

- No encryption/local restricted account: allowed only if D9 accepts residual risk.
- OS full-disk encryption + restricted account: allowed after D9 approval.
- Application-level encryption: mechanism/key management not designed.
- Backup encryption: required if D9 requires; mechanism not selected.

Until D9, sensitive raw data/backups may not be stored where the threat model
requires encryption; no encryption-at-rest claim. If approved, boundary includes
DB, WAL/SHM, snapshots, backups, logs, temp files, exports; key rotation/loss/
restore are D9 evidence requirements.

## 5. Incident response

Credential exposure: rotate/revoke/audit. Data exposure: identify class, preserve
logs, notify owner, follow legal policy. Deletion requires audit/legal-hold check.

**T21 R4 SECURITY, RETENTION AND ENCRYPTION SPECIFICATION COMPLETE.**
