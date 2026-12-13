# T21 REVISION 3 — DATA SCHEMA AND INTEGRITY SPECIFICATION

Revision: **R3**
Supersedes: R2 schema
Role B findings addressed: P1-3, P1-4, P1-9, P1-15, P1-16
Authoritative subsystem: schema, FKs, audit checkpoints, backup membership
Implementation authorization: **NONE**

## 1. Core tables

All timestamps UTC ISO-8601 `Z`; hashes lowercase SHA-256; money carries currency/unit.

- `schema_version(version PK, migration_id UNIQUE, applied_at, app_version, status)`
- `valuation_runs(run_id PK, request_key UNIQUE, ticker, exchange, requested_at,
  valuation_cutoff, data_as_of, run_status, qualification_status, model_version,
  formula_version, config_hash, input_hash, output_hash, report_hash,
  supersedes_run_id FK→valuation_runs, invalidation_status, created_at, completed_at)`
- `run_versions(run_id PK FK→valuation_runs, application_version,
  dependency_manifest_json, report_template_version,
  qualification_contract_version, routing_decision_json)`
- `run_inputs(run_id PK FK→valuation_runs, input_manifest_id FK→input_manifests,
  raw_snapshot_id FK→snapshot_manifest, raw_sha256, normalized_json,
  normalized_sha256, provenance_json, currency, units,
  accounting_standard, accounting_context_json, fiscal_year_map_json,
  exchange_rate_source, exchange_rate_effective_at, exchange_rate_observed_at,
  exchange_rate_json, publication_dates_json, fiscal_periods_json,
  normalizer_version, validation_version, accounting_mapping_version,
  missing_data_policy, adjustment_rules_json, timezone, market_calendar,
  numerical_precision, floating_point_config, decimal_scale, rounding_mode,
  rounding_rules_json, numerical_library_versions_json)`
- `run_assumptions(run_id PK FK→valuation_runs, assumptions_json)`
- `run_scenarios(run_id PK FK→valuation_runs, scenario_params_json)`
- `run_sensitivity(run_id PK FK→valuation_runs, sensitivity_params_json)`
- `run_monte_carlo(run_id PK FK→valuation_runs, config_json, seed, n_paths, output_json)`
- `run_qualification(run_id PK FK→valuation_runs, contract_version, status,
  evidence_json, warning_codes_json, blocking_reasons_json, abstention_reason)`
- `run_results(run_id FK→valuation_runs, model_name, status, value_per_share,
  breakdown_json, warnings_json, PK(run_id,model_name))`
- `run_report(run_id PK FK→valuation_runs, report_hash, report_template_version, output_json)`
- `provider_requests(request_id PK, run_id FK→valuation_runs, provider, endpoint,
  request_key, request_status, retry_count, started_at, completed_at)`
- `provider_observations(observation_id PK, request_id FK→provider_requests,
  run_id FK→valuation_runs, provider, endpoint, source_id, attempt_no, request_key,
  request_hash, response_sha256, raw_path, http_status, observation_status,
  retrieved_at, response_timestamp, schema_version, error_class,
  UNIQUE(request_key,attempt_no))`
- `snapshot_manifest(snapshot_id PK, run_id FK→valuation_runs, manifest_sha256,
  file_list_json, created_at, verified_at, status)`
- `input_manifests(input_manifest_id PK, run_id FK→valuation_runs,
  snapshot_id FK→snapshot_manifest, observation_set_hash, manifest_json, created_at)`
- `jobs(job_id PK, idempotency_key UNIQUE, status, claimed_by, lease_expires_at,
  lease_generation, attempt_count, max_attempts, created_at, updated_at,
  started_at, completed_at, last_error, result_run_id FK→valuation_runs)`
- `delivery_outbox(delivery_id PK, run_id FK→valuation_runs, chat_id, chunk_no,
  idempotency_key UNIQUE, delivery_status, attempt_count, last_error, sent_at)`
- `delivery_attempts(attempt_id PK, delivery_id FK→delivery_outbox, attempted_at,
  outcome, error_class)`
- `audit_events(event_id PK, run_id FK→valuation_runs, event_type, payload_json,
  prev_hash, event_hash, sequence_no UNIQUE, created_at)`
- `audit_checkpoints(checkpoint_id PK, chain_head_sequence UNIQUE,
  chain_head_hash, created_at, checkpoint_hash, checkpoint_alg, checkpoint_version)`
- `backup_generations(generation_id PK, started_at, completed_at, db_hash,
  snapshot_manifest_hash, high_water_sequence, status)`
- `backup_snapshot_members(generation_id FK→backup_generations,
  snapshot_id FK→snapshot_manifest, PRIMARY KEY(generation_id,snapshot_id))`
- `snapshot_refs(snapshot_id FK→snapshot_manifest, run_id FK→valuation_runs,
  ref_type, created_at, PRIMARY KEY(snapshot_id,run_id,ref_type))`

## 2. FKs/deletion

| Parent | Child | ON DELETE | ON UPDATE |
|---|---|---|---|
| valuation_runs | run_* / results / report / audit_events / outbox | RESTRICT | CASCADE |
| provider_requests | provider_observations | RESTRICT | CASCADE |
| snapshot_manifest | run_inputs/input_manifests/snapshot_refs/backup_snapshot_members | RESTRICT | CASCADE |
| jobs | result_run_id | SET NULL | CASCADE |
| delivery_outbox | delivery_attempts | RESTRICT | CASCADE |
| backup_generations | backup_snapshot_members | RESTRICT | CASCADE |

`foreign_keys=ON` every connection; startup/periodic `foreign_key_check`,
`integrity_check`, orphan checks. Failure blocks writes.

## 3. Audit checkpoint contract

- Genesis checkpoint: sequence 1, prev hash 64 zeros.
- `event_hash = SHA-256("UVE:audit:1\0" || sequence || prev_hash || canonical_payload)`.
- Checkpoint covers [previous_checkpoint_sequence+1, chain_head_sequence], stores
  head hash; `checkpoint_hash = SHA-256("UVE:checkpoint:1\0" || checkpoint_id ||
  head_sequence || head_hash || created_at)`.
- Verification: every event sequence contiguous; every prev hash matches; head
  hash matches latest checkpoint; no missing/extra sequence.
- Truncation/reorder/deletion detected by checkpoint mismatch. A privileged admin
  can rewrite chain+checkpoints; local tamper evidence only, not independent
  non-repudiation.
- Checkpoints immutable via triggers; retention follows audit retention.

## 4. Triggers

Future DDL must define `BEFORE UPDATE/DELETE` triggers rejecting mutation on
completed `valuation_runs`, `run_*`, `run_results`, `run_report`,
`provider_observations`, `audit_events`, `audit_checkpoints`, and
`backup_generations`. Inserts only through T5/backup transactions.

## 5. Invariants

No child without parent; no completed run without input manifest/snapshot/
qualification/report; no backup-required snapshot without membership; no GC if
any run/job/backup/legal-hold ref exists.

**T21 R3 DATA SCHEMA AND INTEGRITY SPECIFICATION COMPLETE.**
