# T21 R6 — P2 SCOPE CLASSIFICATION

Status: **CLASSIFIED — NOT IMPLEMENTED**
Scope: N-07 through N-12
Implementation authorization: **NONE**

| ID | Finding | Classification | Rationale | Required action |
|---|---|---|---|---|
| N-07 | O_RDONLY + LOCK_EX runtime test | **REQUIRED** | The lock protocol depends on Linux `flock` semantics. Independent ad hoc testing passed, but no R5/R6 test exists. A regression could silently break single-instance. | Add T-LOCK-19; execute on target Linux. |
| N-08 | `lock_dir_fd` acquisition/provisioning | **REQUIRED** | `openat` needs a verified directory fd; without it, lock-directory identity is unproven. | Implement R6 P0 §N-01 provisioning and tests. |
| N-09 | Backup marker uniqueness/replay | **OWNER DECISION REQUIRED** | Backup is only required if D4/D5 choose backup/RPO/RTO. If backup is enabled, marker replay protection is required. If the owner does not use backup, it is optional. | Decide D4/D5; if backup enabled, implement generation ID + replay rule and T-BAK-09. |
| N-10 | Deletion matrix | **REQUIRED** | GC/deletion safety is part of data integrity. Ambiguous states must preserve files. | Adopt exhaustive matrix in R6 P0/P2; add T-GC-12/13. |
| N-11 | D1–D9 identifier conflicts | **REQUIRED** | Five extra personal-deployment docs reuse D1–D9 with different meanings. This is a documentation/decision-integrity defect. | Keep the 17-file R5 package separate; use PD1–PD9 in personal docs; never redefine legacy D1–D9. |
| N-12 | Runtime evidence | **REQUIRED BEFORE IMPLEMENTATION** | Design-only evidence cannot prove locks, GC, cache policy or backup behavior. | Execute R6 test matrix; no PASS claim until executed. |

## Detailed classification

### N-07 — REQUIRED

Linux `flock(LOCK_EX)` on an `O_RDONLY` descriptor is valid and was independently
reproduced. But the R5/R6 test registry must include it so a future change cannot
regress to a writable-only assumption or an OS-specific path. This is a test
requirement, not a design change.

### N-08 — REQUIRED

`openat(lock_dir_fd, ...)` is safe only if `lock_dir_fd` is opened with
`O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC` and its owner/mode are verified. This is part
of the canonical lock directory implementation and cannot be optional.

### N-09 — OWNER DECISION REQUIRED

If D4/D5 select no backup or a one-off manual backup, a generation marker replay
protocol is not on the critical path. If backup is enabled, marker uniqueness and
replay are required. This is owner-dependent because D4/D5 are undecided.

### N-10 — REQUIRED

The deletion matrix is the recovery contract. Missing states can cause silent
deletion or stuck quarantine. It is required for any snapshot GC.

### N-11 — REQUIRED

The extra personal-deployment documents are not part of the 17-file R5 package.
If left in the same namespace, D6 and D8 mean different things in different
documents. Use `PD1–PD9` for personal decisions and keep legacy `D1–D9` in the
owner register only.

### N-12 — REQUIRED BEFORE IMPLEMENTATION

No test may be marked PASS without execution. R6 is preparation only. Runtime
evidence is required before any implementation authorization.

## Out of scope

- Public SaaS, multi-tenant RBAC, external write API (D8).
- Windows mode until D10.
- Containers/network namespaces/network filesystems.
- HSM/KMS/external audit anchors.
- Multi-region DR.

These are explicitly unsupported for the personal single-user deployment and do
not require design expansion.

## P2 closure statement

N-07, N-08, N-10, N-11, and N-12 are classified as required; N-09 is owner-
dependent because backup policy is undecided. No P2 item is silently dropped.
