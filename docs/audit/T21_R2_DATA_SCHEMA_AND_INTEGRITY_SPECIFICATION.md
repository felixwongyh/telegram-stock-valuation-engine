# T21 REVISION 2 — DATA SCHEMA AND INTEGRITY SPECIFICATION

Revision: **R2**
Supersedes: R1 schema
Role B findings addressed: P1-9, P1-3, P1-6, P1-10
Authoritative subsystem: schema and foreign-key integrity
Implementation authorization: **NONE**

## 1. Core tables

All timestamps are UTC ISO-8601 with explicit `Z`; all money is stored with
currency/unit; all hashes are lowercase SHA-256 hex.

- `schema_version(version INTEGER PRIMARY KEY, applied_at, migration_id)`
- `valuation_runs(run_id PK, request_key UNIQUE, ticker, exchange, requested_at,
  valuation_cutoff, data_as_of, run_status, qualification_status, model_version,
  formula_version, config_hash, input_hash, output_hash, report_hash,
  supersedes_run_id FK→valuation_runs, invalidation_status, created_at,
  completed_at)`
- `run_versions(run_id PK FK→valuation_runs, application_version,
  dependency_manifest_json, report_template_version,
  qualification_contract_version, routing_decision_json)`
- `run_inputs(run_id PK FK→valuation_runs, input_manifest_id FK→input_manifests,
  raw_snapshot_id FK→snapshot_manifest, raw_sha256, normalized_json,
  normalized_sha256, provenance_json, currency, units, exchange_rate_json,
  exchange_rate_timestamp, publication_dates_json, fiscal_periods_json,
  normalizer_version, accounting_mapping_version, missing_data_policy,
  adjustment_rules_json)`
- `run_assumptions(run_id PK FK→valuation_runs, assumptions_json)`
- `run_scenarios(run_id PK FK→valuation_runs, scenario_params_json)`
- `run_sensitivity(run_id PK FK→valuation_runs, sensitivity_params_json)`
- `run_monte_carlo(run_id PK FK→valuation_runs, config_json, seed, n_paths,
  output_json)`
- `run_qualification(run_id PK FK→valuation_runs, contract_version, status,
  evidence_json, warning_codes_json, blocking_reasons_json, abstention_reason)`
- `run_results(run_id FK→valuation_runs, model_name, status, value_per_share,
  breakdown_json, warnings_json, PK(run_id,model_name))`
- `run_report(run_id PK FK→valuation_runs, report_hash, report_template_version,
  output_json)`
- `provider_requests(request_id PK, run_id FK→valuation_runs, provider, endpoint,
  request_key, request_status, retry_count, started_at, completed_at)`
- `provider_observations(observation_id PK, request_id FK→provider_requests,
  run_id FK→valuation_runs, provider, endpoint, source_id, attempt_no,
  request_key, request_hash, response_sha256, raw_path, http_status,
  observation_status, retrieved_at, response_timestamp, schema_version,
  error_class, UNIQUE(request_key,attempt_no))`
- `snapshot_manifest(snapshot_id PK, run_id FK→valuation_runs, manifest_sha256,
  file_list_json, created_at, verified_at, status)`
- `input_manifests(input_manifest_id PK, run_id FK→valuation_runs,
  observation_set_hash, manifest_json, created_at)`
- `jobs(job_id PK, idempotency_key UNIQUE, status, claimed_by, lease_expires_at,
  lease_generation, attempt_count, max_attempts, created_at, updated_at,
  started_at, completed_at, last_error, result_run_id FK→valuation_runs)`
- `delivery_outbox(delivery_id PK, run_id FK→valuation_runs, chat_id, chunk_no,
  idempotency_key UNIQUE, delivery_status, attempt_count, last_error, sent_at)`
- `delivery_attempts(attempt_id PK, delivery_id FK→delivery_outbox, attempted_at,
  outcome, error_class)`
- `audit_events(event_id PK, run_id FK→valuation_runs, event_type, payload_json,
  prev_hash, event_hash, sequence_no UNIQUE, created_at)`
- `backup_generations(generation_id PK, started_at, completed_at, db_hash,
  snapshot_manifest_hash, status)`
- `snapshot_refs(snapshot_id FK→snapshot_manifest, run_id FK→valuation_runs,
  ref_type, created_at, PRIMARY KEY(snapshot_id,run_id,ref_type))`

## 2. Foreign-key rules

| Parent | Child | ON DELETE | ON UPDATE |
|---|---|---|---|
| valuation_runs | run_versions/inputs/assumptions/scenarios/sensitivity/MC/qualification/results/report | RESTRICT | CASCADE |
| provider_requests | provider_observations | RESTRICT | CASCADE |
| snapshot_manifest | run_inputs/input_manifests/snapshot_refs | RESTRICT | CASCADE |
| jobs | (result_run_id) | SET NULL | CASCADE |
| delivery_outbox | delivery_attempts | RESTRICT | CASCADE |
| valuation_runs | audit_events | RESTRICT | CASCADE |
| backup_generations | (no child deletion) | RESTRICT | CASCADE |

`PRAGMA foreign_keys=ON` on every connection. Startup runs:
`PRAGMA foreign_key_check`, `PRAGMA integrity_check`, orphan reference checks.
Any failure blocks writes and requires restore/reconciliation.

## 3. Indexes

Required indexes: `jobs(status,lease_expires_at)`, `provider_observations(request_key)`,
`provider_observations(run_id)`, `snapshot_refs(snapshot_id)`,
`delivery_outbox(delivery_status)`, `audit_events(run_id,sequence_no)`,
`valuation_runs(ticker,requested_at)`, `backup_generations(status)`.

## 4. Schema invariants

- No child row without a parent (FK enforced).
- No COMPLETED run without `input_manifest_id`, snapshot manifest, qualification
  row, report hash.
- No result row after job completion transaction except T5.
- No snapshot GC if any `snapshot_refs` row exists.
- No backup generation valid unless DB references and snapshot manifest reconcile.

**T21 R2 DATA SCHEMA AND INTEGRITY SPECIFICATION COMPLETE.**
