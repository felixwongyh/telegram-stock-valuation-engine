# T21 — TARGET ARCHITECTURE DESIGN

## 1. Recommended architecture

# OPTION A — MINIMAL RELIABLE SINGLE-INSTANCE

Use a single-instance Python service with:

- SQLite in WAL mode as the transactional run/audit store.
- Existing Yahoo/SEC/FMP/Treasury providers, wrapped by a request-tracking layer.
- Local raw-snapshot storage per run.
- DB-backed job state and Telegram delivery outbox.
- Immutable valuation-run records with canonical input/output hashes.
- Existing qualification/model/reporting modules unchanged in behavior.
- No external CAS, anchor service, identity ledger, KMS/HSM, or multi-instance
  coordination in the initial target.

This is proportionate to the current product: one polling Telegram process,
read-only provider calls, and no externally committed financial transactions.

## 2. Architecture diagram

```
Telegram update
   │
   ▼
Request Adapter ──► SQLite: request/job row (idempotency key)
   │
   ▼
Valuation Worker
   ├─ Provider Gateway ──► Yahoo/SEC/FMP/Treasury (GET)
   │      ├─ request row (status, retry, hash)
   │      └─ raw snapshot store (byte-exact + SHA-256)
   ├─ Normalizer ──► normalized data + provenance
   ├─ DataValidator ──► quality/reconciliation
   ├─ Classifier ──► profile + confidence
   ├─ Model Router ──► model results + statuses
   ├─ Qualification ──► qualified/rejected/unresolved
   ├─ Report Builder ──► report + output hash
   └─ DB transaction:
        run row + inputs + results + audit events + delivery outbox
   │
   ▼
Delivery Worker ──► Telegram; update outbox status
```

## 3. Component responsibilities

| Component | Responsibility | Must not |
|---|---|---|
| Request Adapter | Validate ticker, create/derive request idempotency key, enqueue job | Run valuation inline without durable job row |
| Job Store | Persist job states, retries, owner, timestamps | Treat in-memory state as authoritative |
| Provider Gateway | HTTP calls, timeout/backoff, request row, raw response hash | Silently convert timeout to empty data |
| Snapshot Store | Store byte-exact raw responses + manifest | Overwrite a prior run's snapshot |
| Normalizer/Validator | Existing normalization/provenance/reconciliation | Change model behavior in this project |
| Valuation Engine | Existing router/models/qualification | Claim SOLVED without status/qualification evidence |
| Run Recorder | Write immutable run/input/result/audit records | Update a completed run's financial payload |
| Delivery Outbox | At-least-once Telegram chunk delivery | Treat delivery as valuation authority |
| Backup/Restore | DB + snapshot backup, checksum verify | Restore older DB without reconciliation |

## 4. Persistence design (proposed SQLite schema)

```sql
schema_version(version INTEGER NOT NULL)

valuation_runs(
  run_id TEXT PRIMARY KEY,              -- UUID
  request_key TEXT UNIQUE,               -- idempotency for user request
  ticker TEXT NOT NULL,
  requested_at TEXT NOT NULL,
  valuation_cutoff TEXT NOT NULL,
  data_as_of TEXT,
  provider TEXT,
  run_status TEXT NOT NULL,              -- QUEUED/RUNNING/COMPLETED/FAILED/ABSTAINED
  qualification_status TEXT,
  model_version TEXT,
  formula_version TEXT,
  config_hash TEXT,
  input_hash TEXT,
  output_hash TEXT,
  report_hash TEXT,
  supersedes_run_id TEXT,
  created_at TEXT NOT NULL,
  completed_at TEXT
)

run_inputs(
  run_id TEXT PRIMARY KEY REFERENCES valuation_runs,
  raw_snapshot_id TEXT,
  raw_sha256 TEXT,
  normalized_json TEXT,
  normalized_sha256 TEXT,
  provenance_json TEXT,
  currency TEXT,
  units TEXT
)

run_results(
  run_id TEXT, model_name TEXT, status TEXT, value_per_share REAL,
  breakdown_json TEXT, warnings_json TEXT,
  PRIMARY KEY(run_id, model_name)
)

provider_requests(
  request_id TEXT PRIMARY KEY, run_id TEXT, provider TEXT, endpoint TEXT,
  request_key TEXT, request_status TEXT, http_status INTEGER,
  response_sha256 TEXT, retry_count INTEGER, error_class TEXT,
  started_at TEXT, completed_at TEXT
)

delivery_outbox(
  delivery_id TEXT PRIMARY KEY, run_id TEXT, chat_id TEXT, chunk_no INTEGER,
  idempotency_key TEXT UNIQUE, delivery_status TEXT,
  attempt_count INTEGER, last_error TEXT, sent_at TEXT
)

audit_events(
  event_id TEXT PRIMARY KEY, run_id TEXT, event_type TEXT,
  payload_json TEXT, created_at TEXT
)
```

Completed `valuation_runs` financial payloads are immutable. A correction creates
a new run with `supersedes_run_id`; the old run is retained.

## 5. Data flow and reproducibility

Per run retain:

1. Ticker, request time, valuation cutoff, data-as-of.
2. Provider/source identifiers.
3. Raw response bytes and SHA-256.
4. Normalized data and normalized SHA-256.
5. Field provenance and algorithm versions.
6. Currency/unit/fiscal-period context.
7. Model/formula/config versions and assumption set.
8. Qualification verdict, warning codes, blocking reasons.
9. Model outputs, sensitivity results, report hash.
10. Error/retry history and delivery status.

A run is **reproducible** only if raw + normalized + model/config versions are
present. A hash proves content identity, not financial truth.

## 6. Job and identity lifecycle

| Identity | Scope | Persistence | Duplicate behavior |
|---|---|---|---|
| Telegram request key | chat_id + message_id + command | `valuation_runs.request_key` unique | Return existing run or explicit duplicate result |
| run_id | One valuation attempt | UUID primary key | Never reused |
| provider_request_id | One provider HTTP request | `provider_requests` | Same request key may retry; response hash records result |
| delivery_id | One report chunk delivery | `delivery_outbox` | At-least-once; duplicate tolerated |
| audit_event_id | One audit event | `audit_events` | Append-only |

No global transaction identity or permanent identity ledger is needed. A run_id is
not an external transaction identity and must not be treated as one.

## 7. Retry behavior

| Situation | Action |
|---|---|
| Provider GET timeout before response | Retry with backoff; record `UNKNOWN`/`RETRY` |
| Provider GET timeout after submission | Retry same GET; GET is idempotent; record attempt |
| Provider 429/5xx | Backoff; do not mark run successful |
| Provider 4xx permanent | Fail run; retain request evidence |
| Telegram send failure | Retry outbox chunk; duplicate tolerated |
| DB busy/locked | Retry transaction with bounded backoff |
| Crash during run | Job row remains RUNNING; recovery marks orphaned and retries |
| Unknown model result | Persist status/notes; never infer SOLVED |

## 8. Recovery behavior

- On startup, recover `RUNNING` jobs older than a lease into `QUEUED` or
  `FAILED_UNKNOWN` with evidence; never silently discard.
- Reuse existing raw snapshot if input hash matches; otherwise re-fetch.
- If a completed run exists for the same request key, return it unless the user
  explicitly requests a fresh run.
- If DB or snapshot integrity fails, stop and require restore verification.

## 9. Security model

- Keep Telegram/provider credentials in environment secrets; never persist them
  in run records.
- Hash/record provider responses, not credentials.
- Use filesystem permissions and encrypted backups where available.
- No KMS/HSM is required for the initial single-instance design because records
  are not signed for external non-repudiation.
- If signing becomes required, add a managed KMS with rotation/revocation and
  historical verification; that is a separate authorization gate.

## 10. Backup and retention

- SQLite online backup or `VACUUM INTO` to a separate path; verify integrity and
  row counts.
- Back up `data/shadow_snapshots`/raw run snapshots and report artifacts.
- Retain run history and raw snapshots for a documented period (proposed 7 years
  for valuation/audit; business decision required).
- Never delete raw evidence for a completed run without a retention decision.
- Restore into a new instance, compare `run_id` high-water mark and snapshot
  manifest; a restore that lowers history requires manual reconciliation.
- Proposed RPO/RTO must be confirmed: e.g., RPO 24h/RTO 4h is a target, not a
  measured guarantee.

## 11. Option comparison

| Criterion | A: SQLite single instance | B: PostgreSQL | C: multi-instance | D: external authority |
|---|---|---|---|---|
| Correctness | Good for one writer | Strong ACID | Strong if designed | Strong but complex |
| Reliability | Good with backup | Better HA | Requires coordination | Highest complexity |
| Failure recovery | Simple | Mature | Complex | Complex |
| Operational complexity | Low | Medium | High | Very high |
| Development effort | Low–medium | Medium | High | Very high |
| Maintenance | Low | Medium | High | Very high |
| Infrastructure cost | Minimal | Medium | High | High |
| Vendor lock-in | None | Low–medium | Medium | High |
| Security | Local secrets | DB auth | Distributed auth | KMS/HSM |
| Testability | High | High | Medium | Low |
| Deployment suitability | Current single bot | Future shared service | Only if required | Not justified now |

**Option B** becomes appropriate if multiple bot instances share one database or
if remote durable storage is required. **Options C/D** are only justified by
multi-writer external mutations or regulated non-repudiation, neither of which is
present today.

## 12. Operational model

- One bot process + one worker loop (or in-process worker) initially.
- SQLite WAL, `busy_timeout`, single-writer discipline.
- Health check: DB integrity, pending job age, outbox backlog, provider error rate.
- Daily backup + weekly restore drill.
- Logs structured with `run_id`/`request_id`; never log secrets.

## 13. What this design does not claim

- It does not prove valuation correctness.
- It does not implement T20 external CAS/anchor/identity ledger.
- It does not guarantee exactly-once Telegram delivery.
- It does not provide multi-instance safety.
- It does not provide production evidence until implemented and tested.

**T21 TARGET ARCHITECTURE DESIGN COMPLETE.**
