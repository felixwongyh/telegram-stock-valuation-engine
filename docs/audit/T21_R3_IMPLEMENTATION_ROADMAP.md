# T21 REVISION 3 — IMPLEMENTATION ROADMAP

Revision: **R3**
Supersedes: R2 roadmap
Role B findings addressed: P2-1, P2-4, P2-5, P2-9
Authoritative subsystem: implementation phasing
Implementation authorization: **NONE**

No phase is authorized. Each phase requires owner authorization and independent review.

| Phase | Scope | Preconditions | Acceptance | Rollback |
|---|---|---|---|---|
| R3-P0 | Owner decisions D1–D9 | fourth review | register approved | N/A |
| R3-P1 | Lock + schema foundation | P0 | T-LOCK/T-SQL/T-FK/T-MIG | feature flag |
| R3-P2 | Snapshot publication/GC | P1 | T-SNAP/T-GC | read-only snapshots |
| R3-P3 | Repro/audit/checkpoints | P1/P2 | T-REPRO/T-AUD | shadow tables |
| R3-P4 | Provider observations | P2/P3 | T-OBS | dual-read |
| R3-P5 | Qualification-preserving integration | P3/P4 | T-QUAL | old report path |
| R3-P6 | Jobs/outbox | P1/P3 | T-JOB/T-DUP | disable worker |
| R3-P7 | Quiesced backup/restore | P2/P3 | T-BAK | prior backup |
| R3-P8 | Migration/rollback | P1–P7 | T-MIG | pre-migration backup |
| R3-P9 | Security/retention/encryption | P0/P7 | T-SEC/T-RET/T-STORE | restricted mode |
| R3-P10 | Fault injection | P1–P9 | all tests | feature flags |
| R3-P11 | Independent implementation-plan review | P0–P10 | review report | no deploy |
| R3-P12 | Owner authorization | P11 | written authorization | N/A |

Phase rules:

- D1–D6 and D9 block relevant modes.
- R3-P9 cannot enable sensitive storage without D9; raw retention without D3.
- No phase deletes audit/run/referenced snapshot evidence.
- A failed migration restores pre-migration backup; forward recovery if immutable
  records exist.
- No self-approval; implementation authorization withheld.

**T21 R3 IMPLEMENTATION ROADMAP COMPLETE.**
