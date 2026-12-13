# T21 REVISION 5 — REPRODUCIBILITY AND AUDIT SPECIFICATION

Revision: **R5**
Supersedes: R4 repro/audit
Role B findings addressed: P1-3, P1-4
Authoritative subsystem: replay inputs and audit trust modes
Implementation authorization: **NONE**

## Reproducibility

R-1 artifact retrieval; R-2 input-complete recalculation; R-3 numerically equivalent; R-4 bit-for-bit. R5 supports R-1–R-3; R-4 not claimed.

`run_inputs` persists accounting standard/context, fiscal-year map, currency/units, FX source/effective/observed timestamps, publication/fiscal dates, normalizer/validation/mapping versions, timezone/market calendar, numerical precision/floating-point config, decimal scale/rounding mode/rules, numerical library versions. `run_versions` persists application/dependency/report template/qualification contract/routing evidence. `run_assumptions`, `run_scenarios`, `run_sensitivity`, `run_monte_carlo` persist assumptions/scenarios/sensitivity/MC config/seed. `run_report` persists report hash/version. Replay verifies input_manifest_hash and all hashes.

## Audit trust modes

**Mode A (selected):** local hash chain + local `audit_checkpoints`; detects accidental corruption and inconsistency against retained local checkpoints. It does **not** protect against a privileged administrator rewriting events, checkpoints, and backups. No independent non-repudiation is claimed.

**Mode B (not selected):** external anchor/signing/remote checkpoint is not approved or specified. No Mode B guarantee is claimed.

## Checkpoint verification

Genesis sequence 1, prev hash 64 zeros. `event_hash = SHA-256("UVE:audit:1\0" || sequence || prev_hash || canonical_payload)`. `audit_checkpoints` stores head sequence/hash/checkpoint hash. Verification: contiguous sequence, prev-hash linkage, latest checkpoint head equals chain head, checkpoint hash matches. A privileged admin can rewrite chain+checkpoints; Mode A detects only accidental/inconsistent state, not a fully rewritten history.

## Triggers/timestamps

Future DDL defines `BEFORE UPDATE/DELETE` triggers on completed runs, run_*, results, report, observations, audit_events, audit_checkpoints, backup_generations. All timestamps UTC ISO-8601 Z; provider publication/effective/observation distinct from processing; missing provider time is NULL/UNKNOWN, never processing time.

**T21 R5 REPRODUCIBILITY AND AUDIT SPECIFICATION COMPLETE.**
