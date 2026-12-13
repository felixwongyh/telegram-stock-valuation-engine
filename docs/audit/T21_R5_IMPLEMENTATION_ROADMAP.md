# T21 REVISION 5 — IMPLEMENTATION ROADMAP

Revision: **R5**
Supersedes: R4 roadmap
Role B findings addressed: P1-9, P2-4–P2-6
Authoritative subsystem: implementation phasing
Implementation authorization: **NONE**

No phase is authorized.

| Phase | Scope | Preconditions | Acceptance | Rollback |
|---|---|---|---|---|
| R5-P0 | Owner D1–D10 | sixth review | register approved | N/A |
| R5-P1 | Lock/schema foundation | P0 | T-LOCK-11–16/T-SQL/T-FK/T-MIG | feature flag |
| R5-P2 | Policy gate | P1 | T-POL-02–04/T-RET-01 | raw disabled |
| R5-P3 | Snapshot/GC | P2 | T-SNAP/T-GC-04–06 | read-only snapshots |
| R5-P4 | Backup state machine | P2/P3 | T-BAK-07–09 | prior backup |
| R5-P5 | Repro/audit | P1/P3 | T-REPRO/T-AUD | shadow tables |
| R5-P6 | Provider observations | P2/P5 | T-OBS | dual-read |
| R5-P7 | Qualification integration | P5/P6 | T-QUAL | old report path |
| R5-P8 | Jobs/outbox | P1/P5 | T-JOB/T-DUP | disable worker |
| R5-P9 | Migration/rollback | P1–P8 | T-MIG | pre-migration backup |
| R5-P10 | Fault injection | P1–P9 | all tests | feature flags |
| R5-P11 | Independent implementation-plan review | P0–P10 | review report | no deploy |
| R5-P12 | Owner authorization | P11 | written authorization | N/A |

Gate rules: D3/D9/D10 enforced before raw/sensitive storage; D1–D6 block; no phase deletes audit/run/referenced snapshots; failed migration restores pre-migration backup; no self-approval.

**T21 R5 IMPLEMENTATION ROADMAP COMPLETE.**
