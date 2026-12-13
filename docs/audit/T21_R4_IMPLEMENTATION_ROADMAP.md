# T21 REVISION 4 — IMPLEMENTATION ROADMAP

Revision: **R4**
Supersedes: R3 roadmap
Role B findings addressed: P1-4, P2-1–P2-3
Authoritative subsystem: implementation phasing
Implementation authorization: **NONE**

No phase is authorized. Each phase needs owner authorization and independent review.

| Phase | Scope | Preconditions | Acceptance | Rollback |
|---|---|---|---|---|
| R4-P0 | Owner decisions D1–D9 | fifth review | register approved | N/A |
| R4-P1 | Lock + schema foundation | P0 | T-LOCK/T-SQL/T-FK/T-MIG | feature flag |
| R4-P2 | D3/D9 policy gate | P1 | T-POL-01/T-RET-01 | raw disabled |
| R4-P3 | Snapshot publish/GC | P2 | T-SNAP/T-GC | read-only snapshots |
| R4-P4 | Backup state machine | P2/P3 | T-BAK-03–06 | prior backup |
| R4-P5 | Repro/audit/checkpoints | P1/P3 | T-REPRO/T-AUD | shadow tables |
| R4-P6 | Provider observations | P3/P5 | T-OBS | dual-read |
| R4-P7 | Qualification-preserving integration | P5/P6 | T-QUAL | old report path |
| R4-P8 | Jobs/outbox | P1/P5 | T-JOB/T-DUP | disable worker |
| R4-P9 | Migration/rollback | P1–P8 | T-MIG | pre-migration backup |
| R4-P10 | Fault injection | P1–P9 | all tests | feature flags |
| R4-P11 | Independent implementation-plan review | P0–P10 | review report | no deploy |
| R4-P12 | Owner authorization | P11 | written authorization | N/A |

## Gate rules

- D3/D9 must be enforced in R4-P2 **before** any raw snapshot/cache/backup/export
  in R4-P3. A later security phase cannot authorize earlier raw storage.
- D1–D6 block implementation; D9 blocks sensitive storage/deployment.
- No phase deletes audit/run/referenced snapshot evidence.
- A failed migration restores pre-migration backup; forward recovery after
  immutable data.
- No self-approval; implementation authorization withheld.

**T21 R4 IMPLEMENTATION ROADMAP COMPLETE.**
