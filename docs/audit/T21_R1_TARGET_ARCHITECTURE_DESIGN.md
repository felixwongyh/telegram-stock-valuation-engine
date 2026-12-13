# T21 REVISION 1 — TARGET ARCHITECTURE DESIGN

Revision: **R1**
Supersedes: `T21_TARGET_ARCHITECTURE_DESIGN.md`
Role B findings addressed: P1-1 through P1-8; P2-1 through P2-3
Implementation authorization: **NONE**

## 1. Deployment boundary and process lock

**Supported:** one application process per database; multiple DB connections in
that process; multiple concurrent valuation jobs serialized by one worker.
**Not supported:** bot + CLI on same DB; two bot processes; two workers; SQLite on
network-mounted storage.

Lock protocol:

1. Before opening DB, acquire exclusive OS lock on `<db_dir>/valuation.lock`
   (`fcntl.flock` on POSIX; `msvcrt.locking` on Windows).
2. Write lock metadata: PID, hostname, boot ID, process start time, DB path,
   lock version.
3. Hold the lock for the process lifetime; release on clean shutdown.
4. If lock is unavailable, exit nonzero with `SINGLE_INSTANCE_LOCK_HELD`; do not
   open the DB or start a worker.
5. A crashed process leaves a stale lock. Startup must not auto-steal it. The
   operator verifies the PID/boot ID is gone and removes the lock manually; the
   event is recorded in an operator log.
6. A second process is never allowed to run valuations against the same DB.

SQLite WAL is not a substitute for this boundary.

## 2. SQLite operational contract

Required PRAGMAs at connection open:

```sql
PRAGMA journal_mode=WAL;
PRAGMA synchronous=FULL;
PRAGMA foreign_keys=ON;
PRAGMA busy_timeout=5000;
PRAGMA wal_autocheckpoint=1000;
PRAGMA journal_size_limit=67108864;
PRAGMA temp_store=MEMORY;
```

- `synchronous=FULL` is required for run/audit durability; do not claim durability
  with `NORMAL`/`OFF`.
- Run `PRAGMA integrity_check` at startup and before/after backup; failure stops
  writes and requires restore.
- WAL checkpoint: passive at startup/idle; truncate after backup; monitor WAL size.
  A checkpoint failure or disk-full condition stops writes.
- Filesystem must be local, with reliable fsync and atomic rename. Network-mounted
  DB files are unsupported.
- Disk full: abort transaction, mark job `FAILED_STORAGE`, stop writes, retain
  evidence.
- Power loss: `synchronous=FULL` is the durability target; no zero-loss claim for
  filesystem/controller failure.

## 3. Transaction boundaries

Short DB transactions only; never hold a DB transaction during HTTP or model
calculation.

| Atomic group | Operations |
|---|---|
| T1 job create | insert job/request key |
| T2 job claim | select eligible + update claimed_by/lease/generation |
| T3 observation register | insert provider observation + snapshot manifest reference |
| T4 run start | create run row + input binding + audit event |
| T5 run complete | result + qualification + report hash + outbox rows + terminal job state |
| T6 delivery ack | update one outbox row |
| T7 job retry/terminal | update job state/attempt/last_error |

T5 is one transaction because result/qualification/outbox/terminal state must not
split. Network/valuation work happens between T4 and T5.

Concurrency: multiple readers allowed; one writer; `SQLITE_BUSY` retries bounded
then fail. Crash during transaction rolls back; crash after commit leaves committed
run/outbox and is recoverable.

## 4. Run record schema (amended)

```sql
valuation_runs(
  run_id TEXT PRIMARY KEY, request_key TEXT UNIQUE, ticker TEXT NOT NULL,
  exchange TEXT, requested_at TEXT NOT NULL, valuation_cutoff TEXT NOT NULL,
  data_as_of TEXT, run_status TEXT NOT NULL, qualification_status TEXT,
  model_version TEXT, formula_version TEXT, config_hash TEXT,
  input_hash TEXT, output_hash TEXT, report_hash TEXT,
  supersedes_run_id TEXT, invalidation_status TEXT,
  created_at TEXT NOT NULL, completed_at TEXT
)

run_versions(run_id TEXT PRIMARY KEY, application_version TEXT,
  dependency_manifest_json TEXT, report_template_version TEXT,
  qualification_contract_version TEXT, routing_decision_json TEXT)

run_inputs(run_id TEXT PRIMARY KEY, raw_snapshot_id TEXT, raw_sha256 TEXT,
  normalized_json TEXT, normalized_sha256 TEXT, provenance_json TEXT,
  currency TEXT, units TEXT, exchange_rate_json TEXT,
  publication_dates_json TEXT, fiscal_periods_json TEXT,
  normalizer_version TEXT, accounting_mapping_version TEXT,
  missing_data_policy TEXT, adjustment_rules_json TEXT)

run_assumptions(run_id TEXT PRIMARY KEY, assumptions_json TEXT)

run_scenarios(run_id TEXT PRIMARY KEY, scenario_params_json TEXT)

run_sensitivity(run_id TEXT PRIMARY KEY, sensitivity_params_json TEXT)

run_monte_carlo(run_id TEXT PRIMARY KEY, config_json TEXT, seed INTEGER,
  n_paths INTEGER, output_json TEXT)

run_qualification(run_id TEXT PRIMARY KEY, contract_version TEXT,
  status TEXT, evidence_json TEXT, warning_codes_json TEXT,
  blocking_reasons_json TEXT, abstention_reason TEXT)

run_results(run_id TEXT, model_name TEXT, status TEXT, value_per_share REAL,
  breakdown_json TEXT, warnings_json TEXT,
  PRIMARY KEY(run_id, model_name))

run_report(run_id TEXT PRIMARY KEY, report_hash TEXT, report_template_version TEXT,
  output_json TEXT)

provider_observations(observation_id TEXT PRIMARY KEY, request_id TEXT,
  run_id TEXT, provider TEXT, endpoint TEXT, source_id TEXT,
  attempt_no INTEGER, request_key TEXT, request_hash TEXT,
  response_sha256 TEXT, raw_path TEXT, http_status INTEGER,
  observation_status TEXT, retrieved_at TEXT, response_timestamp TEXT,
  schema_version TEXT, error_class TEXT, UNIQUE(request_key, attempt_no))

provider_requests(request_id TEXT PRIMARY KEY, run_id TEXT, provider TEXT,
  endpoint TEXT, request_key TEXT, request_status TEXT, retry_count INTEGER,
  started_at TEXT, completed_at TEXT)

snapshot_manifest(snapshot_id TEXT PRIMARY KEY, run_id TEXT,
  manifest_sha256 TEXT, file_list_json TEXT, created_at TEXT,
  verified_at TEXT, status TEXT)

jobs(job_id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE, status TEXT,
  claimed_by TEXT, lease_expires_at TEXT, lease_generation INTEGER,
  attempt_count INTEGER, max_attempts INTEGER, created_at TEXT,
  updated_at TEXT, started_at TEXT, completed_at TEXT, last_error TEXT,
  result_run_id TEXT)

delivery_outbox(delivery_id TEXT PRIMARY KEY, run_id TEXT, chat_id TEXT,
  chunk_no INTEGER, idempotency_key TEXT UNIQUE, delivery_status TEXT,
  attempt_count INTEGER, last_error TEXT, sent_at TEXT)

audit_events(event_id TEXT PRIMARY KEY, run_id TEXT, event_type TEXT,
  payload_json TEXT, prev_hash TEXT, event_hash TEXT, created_at TEXT)
```

## 5. Reproducibility classification

| Field group | Classification |
|---|---|
| run_id, request key, ticker, exchange, timestamps, cutoff | Mandatory |
| provider/source, endpoint, observation ID, raw hash, retrieval/publication times | Mandatory |
| raw snapshot, normalized values/hash, provenance, currency, units, FX input/time | Mandatory if raw permitted; otherwise conditional |
| normalizer/mapping/unit/currency/missing-data/adjustment rules | Mandatory |
| model/formula/config/routing/assumptions | Mandatory |
| scenario/sensitivity/MC config/seed/numerical settings | Mandatory if used |
| qualification contract/status/evidence/warnings/blocking/abstention | Mandatory |
| model/scenario/sensitivity/MC outputs, report template/application/dependency versions | Mandatory |
| input/output/report hashes | Mandatory |
| raw response when licence prohibits retention | Conditional/absent; replay downgraded |

Replay classes:

1. Exact historical output retrieval: requires complete run record + hashes.
2. Recalculation with original model version: requires raw/normalized inputs,
   versions, assumptions, MC seed/config.
3. Recalculation with current model: allowed for comparison; must be labeled as a
   new calculation, not a historical reproduction.
4. Historical/current comparison: allowed only if both records and version
   identities are present.

No bit-for-bit claim unless numerical determinism is demonstrated. Missing replay
inputs produce `REPRO_EVIDENCE_MISSING`, not a silent fresh run.

## 6. Provider observations and retries

Each attempt is an immutable `provider_observations` row. Rules:

- Same request key + same response hash: dedupe/reuse observation.
- Same request key + different response hash: create a new observation; create a
  new run or versioned recalculation; set `supersedes_run_id`; never replace the
  old run's input.
- Timeout/unknown: `observation_status=UNKNOWN`; retry same request key.
- Rate limit: `RETRY_WAIT`/backoff; no success row.
- Schema change: new observation with `schema_version`; qualification/replay may
  fail closed.
- Original response unavailable: run remains `REPRO_EVIDENCE_MISSING`; no claim.

Cache is a performance layer, not the archive. A cache expiry must not delete a
snapshot referenced by a completed run.

## 7. Immutability and auditability

Required level: **Level 2 (database-level update/delete restrictions) plus
tamper-evident audit hash chain**. No external non-repudiation is claimed.

- Triggers reject UPDATE/DELETE on completed `valuation_runs`, `run_inputs`,
  `run_versions`, `run_qualification`, `run_results`, `run_report`,
  `provider_observations`, and `audit_events`.
- Application DB user has no administrative rights; migrations run under a
  restricted migration role.
- Corrections create a new run with `supersedes_run_id`; original remains.
- Invalidation appends an audit event and sets `invalidation_status`; it does not
  delete the original.
- Audit events chain `prev_hash`/`event_hash`; tampering is detectable locally.
- A privileged administrator controlling DB and backups can bypass protections;
  external non-repudiation would require a separately justified anchor/KMS.

## 8. Snapshot/DB consistency protocol

Write order:

1. Write raw snapshot to temp file; flush/fsync; atomic rename to final path.
2. Compute SHA-256; write manifest temp; fsync; atomic rename.
3. DB transaction T3 inserts observation + snapshot manifest reference.
4. DB transaction T4 creates run/input binding.

Crash recovery:

- Snapshot without DB row: orphan; quarantine, never auto-delete; operator may
  reconcile.
- DB row without snapshot/manifest: `EVIDENCE_MISSING`; run cannot be COMPLETED.
- Hash mismatch/partial snapshot: fail closed; restore/refetch creates new
  observation/run.
- Disk full: abort; no DB registration of incomplete snapshot.
- Startup scans manifests/DB references; reports orphans/missing.
- Backup includes DB + snapshot tree + manifest; restore verifies every referenced
  snapshot hash; a missing snapshot blocks restore of that run.

## 9. Job lifecycle

States: `PENDING`, `CLAIMED`, `RUNNING`, `RETRY_WAIT`, `SUCCEEDED`, `FAILED`,
`CANCELLED`, `UNKNOWN_OUTCOME`.

Transitions:

- PENDING → CLAIMED by atomic `UPDATE ... WHERE status='PENDING'` with
  `lease_generation`.
- CLAIMED → RUNNING; lease set.
- RUNNING → SUCCEEDED/FAILED/RETRY_WAIT/UNKNOWN_OUTCOME.
- RETRY_WAIT → PENDING when retry time reached and attempts < max.
- Any non-terminal → CANCELLED by explicit request.
- Lease expiry: stale worker cannot commit; new claim increments generation.
- A stale worker's T5 commit must include `lease_generation`; mismatch rejects.

Single-instance does not need distributed fencing; lease generation prevents a
stale worker from overwriting a newer result.

## 10. Qualification-preserving execution sequence

Mandatory order:

1. Assemble input evidence.
2. Complete PIT checks.
3. Execute existing qualification gate.
4. Persist qualification outcome/evidence.
5. If not QUALIFIED: abstain/fail; do not run valuation models.
6. Only eligible runs execute models.
7. Persist results without changing qualification status.
8. Outbox/report creation cannot bypass qualification.
9. Missing qualification evidence → abstention/failure.

The persistence layer must not reinterpret qualification rules or turn missing
inputs into defaults.

## 11. Retention hierarchy and licensing

1. Raw response where licence permits.
2. Minimal normalized evidence if raw prohibited.
3. Source identifier + retrieval metadata.
4. Hash/provenance metadata.
5. Valuation result/model configuration.

Provider licensing register statuses: `VERIFIED_ALLOWED`,
`VERIFIED_RESTRICTED`, `OWNER_REVIEW_REQUIRED`, `NOT_VERIFIED`. Until verified,
raw retention is `OWNER_REVIEW_REQUIRED`; no indefinite-retention claim. If raw
cannot be retained, historical replay is downgraded to normalized/minimal evidence;
state the lost guarantee explicitly.

## 12. Telegram delivery and duplicate semantics

- At-least-once; never claim exactly-once.
- Outbox row per chunk with `idempotency_key`, status, attempts, last_error.
- Duplicate request key returns existing run and sends a visible marker:
  `Duplicate request: returning run <run_id>` (owner decision D6).
- Delivery failure does not change valuation status; retry remaining chunks.
- Ack loss may duplicate a message; user sees duplicate marker if known.

## 13. Backup/restore

- Use SQLite backup API/`VACUUM INTO`; do not copy a live WAL DB blindly.
- Stop writes or use SQLite backup while active; verify integrity and row counts.
- Back up snapshot tree + manifests atomically with DB catalog.
- Restore into new instance; verify every referenced snapshot hash; compare
  high-water mark; incomplete set fails restore.
- RPO/RTO are owner decisions; no zero-loss claim.

## 14. Limits

This design does not implement code, migrations, or tests. It does not prove
production durability, licensing, or numerical determinism. Implementation is
blocked pending owner decisions and independent review.

**T21 R1 TARGET ARCHITECTURE DESIGN COMPLETE.**
