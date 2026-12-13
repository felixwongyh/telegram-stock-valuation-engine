# T21 — THREAT MODEL AND FAILURE ANALYSIS

## 1. Trust boundaries

| Boundary | Untrusted side | Trusted side | Notes |
|---|---|---|---|
| Telegram user → bot | User text, ticker, message ID | Bot process | User can send duplicate/malformed input |
| Bot → Yahoo/SEC/FMP/Treasury | External responses | Provider/normalizer | GET responses may be stale, delayed, inconsistent, rate-limited |
| Bot → local filesystem | Cache/shadow files | Application | Local disk can corrupt or be restored from backup |
| Bot → Telegram delivery | Telegram API | User chat | Delivery acknowledgement is external and not persisted |
| Operator → database/backup | Operator action | Run history | Manual restore can roll back history |
| Application → model artifacts | Pickle/ML artifacts | Classifier | Local artifact integrity matters |

## 2. Assets

- Financial statements, market quotes, SEC facts and provider responses.
- Normalized statements and per-field provenance.
- Valuation inputs, assumptions, model versions, outputs, warnings.
- Qualification/abstention decisions.
- Run history and audit records.
- Provider/Telegram credentials.
- ML artifacts and configuration.

## 3. Threat actors

- Accidental user (duplicate commands, malformed ticker).
- External provider (outage, stale/inconsistent data, rate limit).
- Local operator (manual restore, cache deletion, credential rotation).
- Application bug (normalization/model/config regression).
- Local attacker with filesystem/process access.
- Future multi-instance operator (not current deployment).

## 4. Failure scenarios

| # | Scenario | Preconditions | Impact | Detection | Recovery | Evidence | Stop? | Manual? |
|---|---|---|---|---|---|---|---|---|
| 1 | Crash before DB write | New run | No run record | Job absent | Retry run | None | No | No |
| 2 | Crash during DB transaction | New run | Partial transaction rolled back | DB integrity | Retry | DB journal | No | No |
| 3 | Crash after commit before response | Run committed | User sees error; run exists | Run status vs chat | Resend from DB | Run row | No | No |
| 4 | Timeout before provider submission | Provider GET | No effect | Request log | Retry | Request row | No | No |
| 5 | Timeout after provider submission | Provider GET | Unknown read outcome; no mutation | Request status unknown | Retry/backoff; read is idempotent | Request row | No | No |
| 6 | Provider accepts but delays processing | GET/response | Timeout; delayed response | Request log | Re-query/retry | Request row | No | No |
| 7 | Duplicate provider response | Retry | Duplicate data | Hash/request key | Deduplicate | Request hash | No | No |
| 8 | Provider inconsistent history | Vendor restatement | Wrong valuation | Provenance/reconciliation | Reject/qualify; record | Raw + normalized hashes | If material | Maybe |
| 9 | Provider unavailable | Outage | No valuation | Error classification | Retry/abstain | Error + retry row | If no evidence | No |
| 10 | Worker executes same job twice | Duplicate request | Duplicate report | Run/idempotency key | Return existing or dedupe | Run row | No | No |
| 11 | Two workers update same valuation | Future multi-instance | Lost update | DB unique/version | Single-writer DB; future CAS | Audit row | If multi-instance | Maybe |
| 12 | Machine loses power | Host failure | DB/cache corruption risk | Startup integrity check | Restore/verify | DB checksum/backup | If corrupt | Yes |
| 13 | Local disk corruption | Disk fault | Missing run/input | Hash check | Restore backup; mark unrecoverable | Hash mismatch | If history lost | Yes |
| 14 | Database corruption | DB fault | History loss | Integrity check | Restore verified backup | Backup manifest | If unrecoverable | Yes |
| 15 | Backup restoration to older state | Operator restore | Later runs disappear | Compare run IDs/high-water mark | Restore newer backup; retain old | Backup catalog | Yes | Yes |
| 16 | Clock drift | Host clock | Wrong cutoff/staleness | Timestamp checks | Use monotonic/UTC source; record | Timestamp/provenance | If cutoff invalid | Maybe |
| 17 | Stale cache | TTL/frozen snapshot | Wrong valuation | Cache age/snapshot ID | Refetch or refuse frozen miss | Cache metadata | If frozen miss | No |
| 18 | Model version changes during job | Deploy mid-run | Mixed-version result | Model/config version stamp | Pin per run; restart | Version fields | If mismatch | No |
| 19 | Data normalization bug | Code defect | Wrong financials | Golden/provenance tests | Fix, rerun, preserve old run | Algorithm version/hash | If material | Yes |
| 20 | Incorrect PIT cutoff | Caller/config bug | Look-ahead | PIT contracts | Refuse/repair | Cutoff evidence | Yes | Yes |
| 21 | Partial result delivery | Telegram chunk failure | Missing report sections | Outbox status | Resend missing chunks | Delivery row | No | No |
| 22 | Telegram succeeds, local ack fails | Delivery ambiguity | Duplicate message | Outbox unknown | Retry/duplicate tolerated | Delivery row | No | No |
| 23 | External API rate limit | Provider limit | Delayed/failed run | HTTP 429 | Backoff/retry | Request row | No | No |
| 24 | Network partition | Network | Provider unavailable | Error classification | Retry/abstain | Error row | If no evidence | No |
| 25 | Multi-instance failover | Future deployment | Duplicate/conflicting runs | DB lock/version | Future coordination | Audit | If enabled | Yes |
| 26 | Key compromise | Secrets theft | Unauthorized provider/Telegram use | Access logs | Rotate credentials | Secret audit | Yes | Yes |

## 5. Unknown outcome semantics

- A provider **GET** timeout is an unknown read outcome, not a failed valuation.
  It is safe to retry the same request; it must not be recorded as a successful
  empty response.
- Telegram delivery ambiguity is an unknown delivery outcome, not a failed
  valuation. Duplicate delivery is acceptable; the run remains valid.
- There is no external financial mutation in the current product, so terminal
  request fencing is not required now.
- If a future feature adds external mutation, it must be treated as a new
  distributed-transaction requirement, not retrofitted silently.

## 6. Stop conditions

Stop and abstain when:

- required raw evidence is missing or fails integrity;
- PIT cutoff is invalid/unverifiable;
- qualification refuses a required input;
- model/version/config mismatch cannot be resolved;
- DB/backup integrity fails;
- a restore would roll back committed history without reconciliation.

Stop and require manual intervention when:

- database corruption loses run history;
- a backup restore would erase later runs;
- credentials are compromised;
- multi-instance deployment is enabled without coordination.

**T21 THREAT MODEL AND FAILURE ANALYSIS COMPLETE.**
