# T21 REVISION 3 — JOB LIFECYCLE AND OUTBOX SPECIFICATION

Revision: **R3**
Supersedes: R2 job/outbox
Role B findings addressed: P1-7, P1-12, P2-3, P2-5, P2-6
Authoritative subsystem: jobs/leases/outbox
Implementation authorization: **NONE**

## 1. States

`PENDING`, `CLAIMED`, `RUNNING`, `RETRY_WAIT`, `SUCCEEDED`, `FAILED`,
`CANCELLED`, `UNKNOWN_OUTCOME`, `FAILED_STORAGE`, `FAILED_PERSISTENCE`.

Transitions: PENDING→CLAIMED atomic; CLAIMED→RUNNING; RUNNING→SUCCEEDED/
RETRY_WAIT/FAILED/UNKNOWN_OUTCOME/FAILED_STORAGE/FAILED_PERSISTENCE; RETRY_WAIT→
PENDING; non-terminal→CANCELLED.

## 2. Claim/lease

Fields: `job_id`, `idempotency_key`, `status`, `claimed_by`, `lease_expires_at`,
`lease_generation`, `attempt_count`, `max_attempts`, timestamps, `last_error`,
`result_run_id`.

Claim: `UPDATE jobs ... WHERE status='PENDING' AND attempt_count<max_attempts`;
one winner; generation increments. Lease 120s; renew every 30s; max runtime 10m;
max attempts 3; backoff 5/30/120s. Renewal failure stops worker. T5 includes
`lease_generation`; stale commit rejected.

## 3. Result publication

T5 atomically writes qualification, results, report, audit, outbox, job SUCCEEDED
with `result_run_id` only if generation matches. T5 failure → no durable result,
`FAILED_PERSISTENCE`; no false QUALIFIED.

## 4. Outbox

`PENDING`, `SENDING`, `DELIVERED`, `RETRY_WAIT`, `UNKNOWN`, `FAILED`, `CANCELLED`.
One row per chunk; at-least-once; ack loss → UNKNOWN + retry; duplicate marker.
Backlog >10,000: stop enqueue, alert, retain rows; permanent failure dead-letter.
Delivery failure never changes valuation status.

## 5. D6 duplicate policy

Mechanism supports reuse/reject/new/identical-input/attach-to-active. No production
policy is selected. D6 remains UNDECIDED; implementation blocked. A visible marker
is required for any reuse.

**T21 R3 JOB LIFECYCLE AND OUTBOX SPECIFICATION COMPLETE.**
