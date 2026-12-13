# T21 REVISION 2 — REPRODUCIBILITY AND AUDIT SPECIFICATION

Revision: **R2**
Supersedes: R1 reproducibility/immutability sections
Role B findings addressed: P1-3, P1-4, P1-5, P1-13
Authoritative subsystem: reproducibility and audit integrity
Implementation authorization: **NONE**

## 1. Reproducibility levels

| Level | Meaning | Required evidence |
|---|---|---|
| R-1 Artifact retrieval | Retrieve historical output | run/report/result rows + hashes |
| R-2 Input-complete recalculation | Recalculate from raw/normalized inputs | observations, snapshot, input manifest, versions |
| R-3 Numerically equivalent | Same math under recorded numerical settings | R-2 + precision/rounding/library versions |
| R-4 Bit-for-bit | Exact bytes | R-3 + all nondeterminism controlled and tested |

R2 claims only R-1/R-2/R-3 support; R-4 is not claimed unless tests prove it.

## 2. Mandatory run evidence

- run/request/ticker/exchange/valuation time/data-as-of/cutoff;
- provider/source/endpoint/observation IDs/retrieval/publication/effective times;
- raw snapshot/hash, normalized data/hash, provenance, currency, units;
- FX source/rate/timestamp/conversion semantics;
- fiscal periods, publication dates, accounting standard/context, fiscal-year map;
- normalizer/validation/classification/routing versions and evidence;
- model/formula/config/assumption payload;
- scenario/sensitivity params, MC config/seed/n_paths;
- numerical library versions, precision/rounding/decimal scale;
- qualification contract/status/evidence/warnings/blocking/abstention;
- outputs/report template/application/dependency versions;
- input/output/report hashes.

Missing required evidence → `REPRO_EVIDENCE_MISSING`; no silent fresh run.

## 3. Audit immutability levels

| Level | Control |
|---|---|
| A application append-only | code discipline only |
| B DB mutation prevention | triggers/permissions (required) |
| C tamper evidence | hash chain + checkpoints |
| D external non-repudiation | not provided; would need external anchor/KMS |

R2 requires B + C. D is not claimed.

## 4. Audit chain

`audit_events(event_id, run_id, event_type, payload_json, prev_hash, event_hash,
sequence_no, created_at)`.

- Genesis: `prev_hash = 64 zeros`, sequence 1, fixed schema.
- Canonical payload: sorted JSON, UTF-8, no NaN/Infinity.
- `event_hash = SHA-256("UVE:audit:1\0" || sequence || prev_hash || canonical_payload)`.
- Each event links previous hash; sequence unique.
- Periodic checkpoint row stores sequence/hash; truncation/reorder/deletion detected
  by missing sequence or checkpoint mismatch.
- Triggers reject UPDATE/DELETE on completed runs, observations, results,
  qualification, report, audit. Inserts only via application transaction.
- Migration cannot rewrite protected rows; corrections create a new run and
  invalidation audit event.
- A privileged admin can rewrite DB+backups; local hash chain is not independent
  non-repudiation.

## 5. Timestamps

All stored UTC ISO-8601 `Z`, microsecond precision. Separate fields for provider
publication/effective, observation, request start/end, job create/claim/lease,
valuation calculate/publish, delivery attempt. Wall clock used only for lease/
ordering; monotonic clock used for durations where available. Missing provider
timestamps are `NULL`/UNKNOWN, never replaced by processing time. Clock drift
detected by comparing source timestamps and monotonic elapsed; PIT cutoff fails
closed if unverifiable.

**T21 R2 REPRODUCIBILITY AND AUDIT SPECIFICATION COMPLETE.**
