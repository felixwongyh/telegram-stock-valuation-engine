# T21 R5 — REQUIREMENT TRACEABILITY MATRIX

Status: **PROPOSED**
Scope: T21 R1–R4 requirements and fifth-review findings
Implementation authorization: **NONE**

Dispositions: MUST RETAIN / SIMPLIFY / DEFER / REMOVE FROM CURRENT SCOPE /
OWNER DECISION / BLOCKING — REQUIRES EVIDENCE. Technical P0/P1 findings are not
declared fixed; they are re-scoped only where the personal deployment contract makes
the configuration unsupported.

| Finding/Requirement | Source | Original issue | R5 disposition | Evidence/control | Acceptance |
|---|---|---|---|---|---|
| P1-1 | R1–R5 | single-instance lock | SIMPLIFY to host-local lock | scope reset R-02/PD2 | second process exits; crash/reboot tested |
| P1-2 | R1–R5 | SQLite durability | MUST RETAIN | R-01 | WAL/FULL/FK/recovery verified |
| P1-3 | R1–R5 | reproducibility | MUST RETAIN | R-05 | run inputs/versions/hashes complete |
| P1-4 | R1–R5 | audit integrity | MUST RETAIN (local) | R-09/PD8 | local hash chain; limitation stated |
| P1-5 | R1–R5 | provider observations | MUST RETAIN | R-07 | immutable observations |
| P1-6 | R1–R5 | snapshot consistency | MUST RETAIN | R-03/R-04 | no false complete |
| P1-7 | R1–R5 | job lifecycle | MUST RETAIN (simplified) | R-08 | idempotency/retry/recovery |
| P1-8 | R1–R5 | retention/licensing | OWNER DECISION | PD3/PD9/B-01 | provider evidence |
| P1-9 | R1–R5 | FK integrity | MUST RETAIN | R-01 | FKs/integrity checks |
| P1-10 | R1–R5 | snapshot GC | MUST RETAIN | R-04/R-12 | GC barrier/refs |
| P1-11 | R1–R5 | backup consistency | MUST RETAIN | R-03/R-04 | backup+snapshot hashes |
| P1-12 | R1–R5 | long-running jobs | MUST RETAIN (simplified) | R-08 | lease/recovery |
| P1-13 | R1–R5 | clock/UTC | MUST RETAIN | R-05 | UTC/source timestamps |
| P1-14 | R1–R5 | security/privacy | OWNER DECISION | PD7/PD9 | approved mode |
| P1-15 | R1–R5 | backup membership | MUST RETAIN | R-03/R-04 | membership before copy |
| P1-16 | R1–R5 | audit checkpoints | MUST RETAIN (local) | R-09 | local checkpoint limit |
| P2-1 | R1–R5 | migration/rollback | MUST RETAIN | R-01 | migration plan |
| P2-2 | R1–R5 | traceability | MUST RETAIN | this matrix | all findings mapped |
| P2-3 | R1–R5 | duplicate `/val` | OWNER DECISION | legacy D6 | policy approved |
| P2-4 | R1–R5 | migration versioning | MUST RETAIN | R-01 | schema version |
| P2-5 | R1–R5 | storage/outbox | MUST RETAIN | R-08/R-10 | quota/backlog |
| P2-6 | R1–R5 | qualification persistence | MUST RETAIN | R-06 | T5/no false qualified |
| P2-7 | R1–R5 | new controls traceability | MUST RETAIN | this matrix | no dangling |
| P2-8 | R1–R5 | T-RET-01 | MUST RETAIN | R-05/R-07 | test specified |
| P2-9 | R1–R5 | encryption decision | OWNER DECISION | PD7/PD9/B-02 | approved mode |
| P0-1 | R4/R5 | netns lock bypass | REMOVE FROM CURRENT SCOPE (netns/container support) | A4/A5/PD1 | unsupported config excluded |
| R4-P1-1 | R4 | backup state | MUST RETAIN | R-04/R-11 | durable state |
| R4-P1-2 | R4 | deletion recovery | MUST RETAIN | R-12 | matrix |
| R4-P1-3 | R4 | audit trust | MUST RETAIN (local) | R-09/PD8 | limitation |
| R4-P1-4 | R4 | D3/D9 gate | OWNER DECISION | PD3/PD7/PD9 | policy evidence |
| R4-P2-1 | R4 | adversarial tests | DEFER implementation, retain specs | R-04/R-12 | test specs |
| R4-P2-2 | R4 | Windows lock | SIMPLIFY/D10 | PD2 | Windows mode approved or excluded |
| R4-P2-3 | R4 | marker | MUST RETAIN | R-03 | marker+DB match |
| P1-5 (R5) | R5 | TOCTOU/fork | MUST RETAIN | R-02 | host-local lock tests |
| P1-6 (R5) | R5 | writer drain | MUST RETAIN | R-11 | BEGIN IMMEDIATE admission |
| P1-7 (R5) | R5 | GC race | MUST RETAIN | R-04 | GC barrier |
| P1-8 (R5) | R5 | deletion recovery | MUST RETAIN | R-12 | matrix |
| P1-9 (R5) | R5 | policy gate | OWNER DECISION | PD3/PD9 | policy evidence |
| P2-4 (R5) | R5 | Windows ACL | SIMPLIFY/D10 | PD2 | approved or excluded |
| P2-5 (R5) | R5 | marker | MUST RETAIN | R-03 | marker+DB |
| P2-6 (R5) | R5 | tests | DEFER implementation | R-04/R-12 | specs retained |

## Unsupported configurations

Multi-host, multi-writer, network filesystem, multi-container shared DB, multi-
region, multi-tenant, public SaaS, and hostile-admin protection are explicitly
outside the supported contract. The application must not claim support for them.

**T21 R5 REQUIREMENT TRACEABILITY MATRIX COMPLETE — PROPOSED.**
