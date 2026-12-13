# T21 REVISION 4 — DATA SCHEMA AND INTEGRITY SPECIFICATION

Revision: **R4**
Supersedes: R3 schema
Role B findings addressed: P0-1, P1-1–P1-4, P2-1–P2-3
Authoritative subsystem: schema, FKs, backup state, audit checkpoints, policy gate
Implementation authorization: **NONE**

## 1. Core tables

All timestamps UTC ISO-8601 `Z`; hashes lowercase SHA-256.

- `schema_version(version PK, migration_id UNIQUE, applied_at, app_version, status)`
- `system_state(id PK CHECK(id=1), write_mode TEXT NOT NULL, backup_generation_id,
  updated_at)` — `write_mode` is `OPEN`/`QUIESCING`/`QUIESCED`/`RECOVERY_REQUIRED`.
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
- `snapshot_deletions(snapshot_id PK FK→snapshot_manifest, state TEXT NOT NULL,
  intent_at, quarantined_at, unlinked_at, deleted_at, recovery_note)`
- `backup_generations(generation_id PK, state TEXT NOT NULL, requested_at,
  quiescing_at, quiesced_at, db_backup_at, membership_at, copied_at,
  manifest_at, completed_at, failed_at, db_hash, snapshot_manifest_hash,
  high_water_sequence, failure_reason, completion_marker_sha256)`
- `backup_snapshot_members(generation_id FK→backup_generations,
  snapshot_id FK→snapshot_manifest, PRIMARY KEY(generation_id,snapshot_id))`
- `storage_policy(provider PK, data_class, licence_status, retention_status,
  encryption_required, storage_mode, approved_by, approved_at, evidence_ref)`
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

## 2. FKs/deletion

| Parent | Child | ON DELETE | ON UPDATE |
|---|---|---|---|
| valuation_runs | run_*/results/report/audit/outbox | RESTRICT | CASCADE |
| provider_requests | provider_observations | RESTRICT | CASCADE |
| snapshot_manifest | run_inputs/input_manifests/snapshot_deletions/backup_members | RESTRICT | CASCADE |
| backup_generations | backup_snapshot_members | RESTRICT | CASCADE |
| delivery_outbox | delivery_attempts | RESTRICT | CASCADE |

`foreign_keys=ON`; startup/periodic `foreign_key_check`, `integrity_check`, orphan
checks; failure blocks writes.

## 3. Backup state machine

`backup_generations.state`:

`REQUESTED → QUIESCING → QUIESCED → DB_BACKUP_CREATED → MEMBERSHIP_FROZEN →
SNAPSHOTS_COPIED → MANIFEST_VERIFIED → COMPLETED`; failure paths `FAILED`,
`RECOVERY_REQUIRED`, `EXPIRED`.

- `system_state.write_mode` is set to `QUIESCING` in the same transaction that
  inserts `REQUESTED`; all writers check it before T1/T2/T5/T6.
- `QUIESCED` only after all write transactions finish.
- `MEMBERSHIP_FROZEN` only after membership rows committed.
- `COMPLETED` only after marker + DB completion transaction.

## 4. Policy gate

`storage_policy` must have an approved row for provider/data class before any raw
persistence/cache/snapshot/backup/export. Missing/UNDECIDED → `POLICY_BLOCKED`;
only non-sensitive normalized data may proceed if policy explicitly permits.

## 5. Invariants

No child without parent; no completed run without input manifest/snapshot/
qualification/report; no backup-required snapshot without membership; no GC while
run/job/backup/legal-hold ref exists; no raw storage without policy approval.

**T21 R4 DATA SCHEMA AND INTEGRITY SPECIFICATION COMPLETE.**
