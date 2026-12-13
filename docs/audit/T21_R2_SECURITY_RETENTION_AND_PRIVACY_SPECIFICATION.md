# T21 REVISION 2 — SECURITY, RETENTION AND PRIVACY SPECIFICATION

Revision: **R2**
Supersedes: R1 retention/security sections
Role B findings addressed: P1-8, P1-14, P2-5, P2-6
Authoritative subsystem: security/retention/licensing
Implementation authorization: **NONE**

## 1. Data classification

| Class | Examples | Access | Retention |
|---|---|---|---|
| Public | public filings/market prices | app/operator | retention policy |
| Internal | normalized data, run outputs | app/operator | D2 |
| Sensitive | raw vendor payloads, logs with identifiers | restricted | licence + D2 |
| Secret | Telegram/provider credentials | env only | never stored in DB/log |

## 2. Access controls

- DB file and snapshots: OS permissions restricted to service account.
- No secrets in DB, audit events, logs, or reports.
- Telegram chat/user IDs stored only in outbox/audit as required; access restricted.
- Backups encrypted if supported by chosen storage; otherwise access-controlled and
  documented as a residual risk.
- No KMS/HSM required for current design; D7 covers future signing.

## 3. Retention hierarchy

| Data class | Proposed retention | Dependency | Deletion |
|---|---|---|---|
| Raw provider payload | D2 / licence | D3 | only after legal review/GC |
| Normalized data | D2 | D2 | after raw deletion if allowed |
| Snapshot manifest | D2 | D2 | with snapshot |
| Valuation run | D2 | D2 | immutable; invalidation not deletion |
| Audit events | D2 | D2 | append-only |
| Telegram delivery | D2 | D2 | purge chat IDs after retention |
| Logs | 30 days proposed | D2 | rotate/redact |
| Backups | D2/D4 | D2/D4 | expire only after retention |

D2/D3 are OWNER DECISION REQUIRED. No permission is inferred.

## 4. Provider licensing register

| Provider | Data | Storage status | Retention | Redistribution | Verification |
|---|---|---|---|---|---|
| Yahoo Finance | market/financial | NOT_VERIFIED | NOT_VERIFIED | NOT_VERIFIED | D3 |
| SEC EDGAR | filings | NOT_VERIFIED | OWNER_REVIEW_REQUIRED | NOT_VERIFIED | D3 |
| FMP | segments | NOT_VERIFIED | NOT_VERIFIED | NOT_VERIFIED | D3 |
| Treasury.gov | yield | NOT_VERIFIED | OWNER_REVIEW_REQUIRED | NOT_VERIFIED | D3 |

All provider statuses are NOT_VERIFIED until D3 records a verification source and date. No legal conclusion is implied.

## 5. Deletion and legal hold

- Legal hold blocks GC/deletion.
- Deletion requires audit event and reference check.
- Deleting raw payload while normalized evidence remains is allowed only if licence
  permits and run is marked `REPRO_DOWNGRADED`.
- No deletion of audit/run records to free space.

## 6. Incident response

Credential exposure: rotate, revoke, audit access; no secrets in report. Data
exposure: identify class, preserve logs, notify owner, follow legal policy.

**T21 R2 SECURITY, RETENTION AND PRIVACY SPECIFICATION COMPLETE.**
