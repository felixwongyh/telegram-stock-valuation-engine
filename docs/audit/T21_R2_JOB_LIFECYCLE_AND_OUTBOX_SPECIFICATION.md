# T21 REVISION 2 — JOB LIFECYCLE AND OUTBOX SPECIFICATION

Revision: **R2**
Supersedes: R1 job/outbox sections
Role B findings addressed: P1-7, P1-12, P2-3, P2-5, P2-6
Authoritative subsystem: jobs, leases, delivery outbox
Implementation authorization: **NONE**

## 1. Job state machine

States: `PENDING`, `CLAIMED`, `RUNNING`, `RETRY_WAIT`, `SUCCEEDED`, `FAILED`,
`CANCELLED`, `UNKNOWN_OUTCOME`, `FAILED_STORAGE`, `FAILED_PERSISTENCE`.

| From | To | Guard |
|---|---|---|
| PENDING | CLAIMED | atomic update, attempt<max |
| CLAIMED | RUNNING | worker identity + lease |
| RUNNING | SUCCEEDED | T5 commit + result_run_id |
| RUNNING | RETRY_WAIT | retryable failure, attempts<max |
| RUNNING | FAILED | permanent failure/max attempts |
| RUNNING | UNKNOWN_OUTCOME | external outcome unknown |
| RETRY_WAIT | PENDING | backoff elapsed |
| any non-terminal | CANCELLED | explicit cancel |
| RUNNING | FAILED_STORAGE | ENOSPC/I/O |
| RUNNING | FAILED_PERSISTENCE | T5 persistence failure |

## 2. Claim/lease

Fields: `job_id`, `idempotency_key`, `status`, `claimed_by`, `lease_expires_at`,
`lease_generation`, `attempt_count`, `max_attempts`, `created_at`, `updated_at`,
`started_at`, `completed_at`, `last_error`, `result_run_id`.

Atomic claim:

```sql
UPDATE jobs SET status='CLAIMED', claimed_by=:worker,
  lease_expires_at=:now_plus_lease, lease_generation=lease_generation+1,
  attempt_count=attempt_count+1
WHERE job_id=:id AND status='PENDING' AND attempt_count < max_attempts;
```

Only one row update wins. `lease_generation` is the fencing token for T5.
Lease renewal: `UPDATE ... WHERE job_id=:id AND claimed_by=:worker AND
lease_generation=:gen AND status='RUNNING'`; renewal failure stops the worker.

- Lease duration: 120s; renewal every 30s.
- Max runtime: 10 minutes; then `FAILED`/`UNKNOWN_OUTCOME` per state.
- Max attempts: 3; backoff exponential 5/30/120s.
- Stale worker T5 includes `lease_generation`; mismatch rejects publication.
- Long run: renew; if renewal fails, stop and do not publish.

## 3. Result publication

T5 transaction atomically writes qualification, results, report, audit, outbox,
and sets job `SUCCEEDED` with `result_run_id` only if `lease_generation` matches.
If T5 fails, no durable result; job `FAILED_PERSISTENCE`; user sees no qualified
result. Calculation success ≠ qualification success ≠ persistence success ≠
delivery success.

## 4. Outbox

States: `PENDING`, `SENDING`, `DELIVERED`, `RETRY_WAIT`, `UNKNOWN`, `FAILED`,
`CANCELLED`.

- One row per chunk with `delivery_id`, `run_id`, `chunk_no`, `idempotency_key`.
- At-least-once; no exactly-once claim.
- Ack loss → `UNKNOWN`; retry with duplicate marker.
- Backlog limit: 10,000 pending rows; alert/fail new enqueue, never delete audit.
- Delivery failure never changes valuation status.

## 5. Duplicate request policy (D6)

R2 does not hard-code production behavior. Mechanisms supported:

- return existing run;
- reject duplicate;
- create new run;
- reuse only if input manifest identical;
- attach to active job.

D6 must select the production policy. A visible marker is required for any reuse.
D6 remains `UNDECIDED`; implementation blocked.

**T21 R2 JOB LIFECYCLE AND OUTBOX SPECIFICATION COMPLETE.**
