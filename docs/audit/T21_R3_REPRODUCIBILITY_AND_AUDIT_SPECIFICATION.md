# T21 REVISION 3 — REPRODUCIBILITY AND AUDIT SPECIFICATION

Revision: **R3**
Supersedes: R2 repro/audit
Role B findings addressed: P1-3, P1-4, P1-5, P1-13, P1-16
Authoritative subsystem: replay inputs and audit chain/checkpoints
Implementation authorization: **NONE**

## 1. Reproducibility levels

R-1 artifact retrieval; R-2 input-complete recalculation; R-3 numerically
equivalent; R-4 bit-for-bit. R3 supports R-1–R-3; R-4 is not claimed unless
nondeterminism is controlled and tested.

## 2. Field-by-field replay schema

| Field | Table | Type/null | Replay | Serialization |
|---|---|---|---|---|
| accounting_standard | run_inputs | TEXT NOT NULL | yes | canonical string |
| accounting_context_json | run_inputs | JSON NOT NULL | yes | sorted JSON |
| fiscal_year_map_json | run_inputs | JSON NOT NULL | yes | sorted JSON |
| currency/units | run_inputs | TEXT NOT NULL | yes | ISO code/label |
| exchange_rate_source | run_inputs | TEXT NOT NULL | yes | canonical string |
| exchange_rate_effective_at | run_inputs | UTC TEXT NOT NULL | yes | ISO Z |
| exchange_rate_observed_at | run_inputs | UTC TEXT NOT NULL | yes | ISO Z |
| exchange_rate_json | run_inputs | JSON NOT NULL | yes | sorted JSON |
| publication_dates_json/fiscal_periods_json | run_inputs | JSON NOT NULL | yes | sorted JSON |
| normalizer_version/validation_version/accounting_mapping_version | run_inputs | TEXT NOT NULL | yes | semantic version |
| numerical_precision/floating_point_config | run_inputs | TEXT/JSON | yes | canonical |
| decimal_scale/rounding_mode/rounding_rules_json | run_inputs | INT/TEXT/JSON | yes | canonical |
| numerical_library_versions_json | run_inputs | JSON NOT NULL | yes | sorted JSON |
| timezone/market_calendar | run_inputs | TEXT NOT NULL | yes | IANA/calendar id |
| routing_decision_json | run_versions | JSON NOT NULL | yes | sorted JSON |
| assumptions_json | run_assumptions | JSON NOT NULL | yes | sorted JSON |
| scenario/sensitivity params | run_scenarios/run_sensitivity | JSON | conditional | sorted JSON |
| MC config/seed/n_paths | run_monte_carlo | JSON/INT/INT | conditional | canonical |
| report_template/application/dependency versions | run_versions/run_report | TEXT/JSON | yes | canonical |

If a field is stored in a canonical payload, the payload schema/version is part of
`run_versions`; replay verifies `input_manifest_hash` and all hashes.

## 3. Audit chain and checkpoints

- Genesis: sequence 1, prev hash 64 zeros.
- `event_hash = SHA-256("UVE:audit:1\0" || sequence || prev_hash || canonical_payload)`.
- `audit_checkpoints` stores head sequence/hash and `checkpoint_hash`.
- Verification: contiguous sequences; prev hash linkage; latest checkpoint head
  equals chain head; no missing/extra event. Truncation/reorder/deletion fails.
- Checkpoints immutable; retention follows audit retention; restore verifies
  checkpoint against events.
- A privileged admin can rewrite chain+checkpoints; local tamper evidence only, not
  independent non-repudiation. External anchor/KMS not adopted.

## 4. Triggers

Future DDL must define `BEFORE UPDATE/DELETE` triggers on completed runs,
run_* tables, results, report, observations, audit_events, audit_checkpoints,
backup_generations. Inserts only via T5/backup transactions. Migration cannot
rewrite protected rows.

## 5. Timestamps

UTC ISO-8601 Z, microsecond precision. Separate publication/effective/observation/
request/processing/job/lease/valuation/delivery fields. Missing provider timestamps
are NULL/UNKNOWN, never processing time. Wall clock for lease/ordering; monotonic
for durations; clock drift fails PIT closed.

**T21 R3 REPRODUCIBILITY AND AUDIT SPECIFICATION COMPLETE.**
