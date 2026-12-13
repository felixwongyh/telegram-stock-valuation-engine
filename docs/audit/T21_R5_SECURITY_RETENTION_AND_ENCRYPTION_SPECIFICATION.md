# T21 REVISION 5 — SECURITY, RETENTION AND ENCRYPTION SPECIFICATION

Revision: **R5**
Supersedes: R4 security/retention/encryption
Role B findings addressed: P1-9, P2-4
Authoritative subsystem: policy gate, retention, encryption, Windows ACL
Implementation authorization: **NONE**

## 1. Policy gate as lifecycle stage

`REQUEST → PROVIDER_POLICY_RESOLUTION → POLICY_DECISION → PROVIDER_FETCH → TRANSIENT_PROCESSING → APPROVED_PERSISTENCE → QUALIFICATION → VALUATION`.

`PROVIDER_POLICY_RESOLUTION` reads `storage_policy` for provider/data class and checks licence, raw retention, cache, snapshot, backup, export, encryption requirement, storage location, retention period, deletion. Missing/UNDECIDED → `POLICY_BLOCKED`; no raw persistence/cache/snapshot/backup/export.

## 2. Raw-data path audit

| Path | Raw present | Persisted? | Required policy | Failure |
|---|---|---|---|---|
| provider response | yes | transient | D3/D9 | POLICY_BLOCKED |
| `.cache` write | yes | yes | D3/D9/cache | no write |
| cache refresh/fallback | yes | yes | D3/D9 | no write |
| shadow snapshot | yes | yes | D3/D9/snapshot | no write |
| benchmark capture | yes | yes | D3/D9/export | no write |
| debug/exception logs | possibly | yes | redaction/D3 | redact/block |
| temp files | yes | transient | secure temp | delete/no raw |
| SQLite staging | yes | yes | D3/D9 | no insert |
| backup | yes | yes | D3/D9/backup | no backup |
| export/Telegram attachment | yes | yes | D3/D9/export | block |
| retry queue | yes | yes | D3/D9 | no raw |
| crash recovery | possibly | yes | D3/D9 | quarantine/block |
| orphan cleanup | possibly | yes | D3/D9 | preserve/report |
| existing raw files | yes | yes | D3/D9 | quarantine/report |
| migration | yes | yes | D3/D9 | block raw |

Transient in-memory processing is allowed only when policy permits; no durable raw write before approval.

## 3. Existing raw data

Before D3/D9 approval, existing `.cache`/shadow raw files are identified, classified, quarantined, and reported; they are not automatically retained. Deletion only after authorization and safe legal/retention review. Unknown status → `RECOVERY_REQUIRED`/manual investigation.

## 4. Retention/encryption

Raw provider payload: D2/D3 + D9. Normalized: D2. Snapshot manifest/run/audit: D2. Telegram delivery: D2. Logs: 30d proposed. Backups: D2/D4/D9. D2/D3/D9 UNDECIDED; raw/sensitive modes blocked.

D9 UNDECIDED: no encryption claim. Safe modes: no encryption only if D9 accepts residual risk; OS full-disk after approval; app-level/backup encryption not designed. Sensitive data/backups must not be stored where threat model requires encryption without D9 approval. Boundary if approved: DB, WAL/SHM, snapshots, backups, logs, temp, exports.

## 5. Windows ACL (D10)

Windows mode requires D10 approval of service SID/SDDL. Config parameters: `UVE_WINDOWS_SERVICE_SID`, `UVE_LOCK_SDDL`; validated at startup. DACL grants service SID + Administrators; `Global\` mutex; interactive users only if explicitly granted. Unauthorized pre-creation/ACL failure → exit. No fallback. Until D10, Windows mode blocked.

**T21 R5 SECURITY, RETENTION AND ENCRYPTION SPECIFICATION COMPLETE.**
