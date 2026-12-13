# T21 REVISION 3 — SECURITY, RETENTION AND ENCRYPTION SPECIFICATION

Revision: **R3**
Supersedes: R2 security/retention
Role B findings addressed: P1-8, P1-14, P2-9
Authoritative subsystem: security/retention/encryption policy
Implementation authorization: **NONE**

## 1. Data classes/access

| Class | Examples | Access |
|---|---|---|
| Public | public filings/market prices | app/operator |
| Internal | normalized data/results | app/operator |
| Sensitive | raw vendor payloads, logs with IDs | restricted |
| Secret | Telegram/provider credentials | env only; never DB/log |

OS permissions restrict DB/snapshots to service account. Secrets never in DB,
audit, logs, reports. Telegram IDs only in outbox/audit as required. Access audit
for operator actions. No KMS/HSM unless D7/D9 approves.

## 2. Retention hierarchy

| Class | Retention | Dependency | Deletion |
|---|---|---|---|
| Raw provider payload | D2/D3 | D3 | after licence/GC |
| Normalized data | D2 | D2 | after raw deletion if allowed |
| Snapshot manifest | D2 | D2 | with snapshot |
| Run/audit | D2 | D2 | immutable; invalidation not deletion |
| Telegram delivery | D2 | D2 | purge IDs after retention |
| Logs | 30d proposed | D2 | rotate/redact |
| Backups | D2/D4 | D2/D4 | expire after retention |

D2/D3 remain UNDECIDED. No raw retention claim without D3.

## 3. Provider licensing

All providers are `NOT_VERIFIED` until D3 records a verification source/date.
`OWNER_REVIEW_REQUIRED` is the safe default. If raw retention is prohibited,
retain minimal normalized evidence; mark run `REPRO_DOWNGRADED`; do not claim raw
replay.

## 4. Encryption-at-rest (D9)

D9 is UNDECIDED. Safe modes:

| Mode | Status |
|---|---|
| No encryption, local disk, restricted OS account | Allowed only if D9 accepts residual risk |
| OS full-disk encryption + restricted account | Allowed after D9 approval |
| Application-level encryption | Requires selected mechanism/key management; not designed |
| Backup encryption | Required if D9 requires; mechanism not selected |

Until D9: sensitive raw data may not be stored on media whose threat model
requires encryption; backups containing sensitive data must use OS/volume
encryption or be access-controlled and explicitly accepted by owner. No claim that
encryption-at-rest exists.

Encryption boundary if approved: DB, WAL/SHM, snapshots, backups, logs, temp files,
exports. Key rotation/loss/restore are D9 evidence requirements.

## 5. Incident response

Credential exposure: rotate/revoke/audit. Data exposure: identify class, preserve
logs, notify owner, follow legal policy. Deletion requires audit/legal-hold check.

**T21 R3 SECURITY, RETENTION AND ENCRYPTION SPECIFICATION COMPLETE.**
