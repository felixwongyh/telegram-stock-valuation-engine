# T21 — SECOND INDEPENDENT ROLE B ARCHITECTURE REVIEW

## 1. Executive verdict

# ACCEPT WITH REQUIRED AMENDMENTS — IMPLEMENTATION REMAINS BLOCKED

Revision 1 materially improves T21 and preserves the correct Option A direction:
single-instance SQLite, immutable run/audit records, raw observations, DB-backed
jobs, and a Telegram outbox. External CAS/anchor/identity-ledger/KMS/HSM remain
correctly excluded for the current product.

However, the R1 design still has material P1 gaps. It is not yet a complete
implementation basis.

## 2. Repository integrity

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Working tree | Pre-existing audit changes preserved; T21 R1 documents added |
| Source/tests/CI | No changes |

## 3. Verified hashes

Original T21:

- `T21_ARCHITECTURE_CURRENT_STATE_ASSESSMENT.md`: `898ead5afc20d79a582a815d7fae832d0729a7918121c7c98ac9635ae670e651`
- `T21_REQUIREMENTS_AND_NECESSITY_MATRIX.md`: `8eda89f04a9b45b5d5ff0b031e14c49febf7847340953e9a44f590a34d784740`
- `T21_THREAT_MODEL_AND_FAILURE_ANALYSIS.md`: `5618d798f13cdca5dd035899f3cd3df06129468ab53cd4cda6ca0ffb48587f68`
- `T21_TARGET_ARCHITECTURE_DESIGN.md`: `875c73ea14bed8cbbfb237996fbd951129a533a395cabf6c650108ea287e3712`
- `T21_TEST_AND_EVIDENCE_STRATEGY.md`: `8e383a855390ac05a627c2af5b3accfa1553c2096b61c00f8cf63db251e22883`
- `T21_IMPLEMENTATION_ROADMAP.md`: `cb1817f977fed2d1b447d34b7f1c4273c6bf4defd1de76be66ce777515b743b8`
- `T21_ROLE_B_FIRST_INDEPENDENT_ARCHITECTURE_REVIEW.md`: `bed65e3064e297d428ef1c16e8fdc9f4e52ffe98e4e08c483f9dd4e80973fe32`

R1 documents:

- Current state: `1dedc6acb4c01b9830c80514b97e853b119d0c77aef574413c936b407cf770b4`
- Requirements: `40d884170ea9dc124a4dd4a145110203e11a1903231258f9f4d01f2994b03532`
- Threat: `e611f231db20cccc706ec6d24d3ac5f424768c4bbd8f9afbb03ef42774902c6f`
- Target: `d8c2502c632033fa70865edc65ed0c412e23f2e11cd30baa536b252a02da6790`
- Test: `e6ef9172af9751b01535535d177176a46b2a6ead932e617b3c3ecf36f6f242a5`
- Roadmap: `443f45c70bbc56885e48968cd061be388dea72ef5ec1d8988a27c810ea144b8d`
- Changelog: `656acfd6408e6a14144163073a35a2a4f22b949bbd9534093a5b88bb4dbd33e6`
- Owner register: `9605ecf4490ee347e4dc5ea3f5a1946291aed31803d07328cbcb65697eb9abce`

## 4. P1 remediation results

| Finding | Result | Evidence / gap |
|---|---|---|
| P1-1 lock | **PARTIAL** | R1 target §1 (lines 8-30) specifies `fcntl.flock`/`msvcrt.locking`, metadata, manual stale-lock recovery. It does not define atomic lock-file creation, PID-reuse/boot-ID verification, lock-file fsync, Windows byte-range details, or behavior on network mounts. A lock file that exists is not proof of a live owner. |
| P1-2 SQLite | **PARTIAL** | R1 target §2 (lines 33-55) adds WAL/FULL/FK/busy/checkpoint/integrity. It does not define exact backup API behavior under writes, directory fsync, `wal_checkpoint(TRUNCATE)` transaction, lock retry limits, or disk-full recovery beyond “stop writes.” |
| P1-3 reproducibility | **PARTIAL** | R1 target §4 (lines 80-150) adds versions, assumptions, scenarios, sensitivity, MC seed/config, report/app/dependency versions. Missing explicit rounding/numerical settings, accounting-standard context, exchange-rate timestamp/source semantics, and model-routing evidence details. |
| P1-4 immutability | **PARTIAL** | R1 target §7 (lines 198-213) adds triggers/permissions/hash chain and states admin limitation. No actual trigger definitions, audit genesis/checkpoint, truncation detection, migration restriction details, or backup-replacement detection. |
| P1-5 provider observations | **RESOLVED IN DESIGN** | R1 target §6 (lines 180-195) binds one immutable observation per attempt; changed hash → new run; cache is not archive. |
| P1-6 snapshot consistency | **PARTIAL** | R1 target §8 (lines 217-234) defines temp/fsync/rename/manifest/DB order and orphan/missing/hash recovery. It does not fsync the containing directory after rename, define the manifest’s complete file list/order, or solve DB+snapshot backup consistency during active writes. |
| P1-7 job lifecycle | **PARTIAL** | R1 target §9 (lines 237-252) adds states/claim/lease/generation. No lease renewal for long valuations, no exact stale-claim query, no attempt/max-attempt transition table, and no result/run FK binding. |
| P1-8 retention/licensing | **CONDITIONAL / OPEN** | R1 target §11 (lines 272-284) adds hierarchy and statuses; D3 remains UNDECIDED. No provider terms verified. Raw retention cannot be approved yet. |

## 5. P2 remediation results

| Finding | Result | Evidence |
|---|---|---|
| P2-1 migration/rollback | **PARTIAL** | R1 roadmap lines 13-26 and 103-114 add rollback/migration columns, but no per-schema migration script order, failure injection, or data-preservation proof. |
| P2-2 traceability | **PARTIAL** | R1 test strategy lines 29-41 maps findings to tests, but not every architecture control/component (e.g., snapshot GC, migrations, clock, retention deletion) has a row. |
| P2-3 duplicate `/val` | **CONTRADICTORY** | R1 target lines 286-293 fixes “return existing run with marker”, while owner D6 (owner register line 18) is UNDECIDED and offers “create fresh”. The design assumes an unapproved policy. |

## 6. Additional P1 findings

### P1-9 — Schema lacks foreign-key enforcement across child tables

**Evidence:** R1 target lines 97-150. `run_inputs` has a FK; `run_results`,
`run_monte_carlo`, `run_qualification`, `run_report`, `provider_observations`,
`snapshot_manifest`, `jobs.result_run_id`, and `delivery_outbox` do not declare
`REFERENCES valuation_runs(run_id)`.

**Impact:** `PRAGMA foreign_keys=ON` cannot prevent orphan results/observations/
outbox rows; restore/replay can bind a run to missing evidence.

**Required:** Add explicit FKs and deletion rules. Verification: orphan insert
tests fail.

### P1-10 — Snapshot lifecycle/GC undefined

**Evidence:** R1 target §8 lines 217-234; no reference-count/GC rule.

**Impact:** A snapshot can be deleted while a completed run references it; cleanup
can race with a new run; retention deletion can destroy replay evidence.

**Required:** Define snapshot reference retention, safe deletion, and GC
transaction with run/audit records. Verification: delete-while-referenced test.

### P1-11 — Backup consistency during active writes unresolved

**Evidence:** R1 target §13 lines 295-301 says “Stop writes or use SQLite backup
while active” but does not define a single snapshot boundary for DB + snapshot
tree + manifest.

**Impact:** Backup can capture DB at T1 and snapshots at T2; restore yields an
incomplete evidence set.

**Required:** Define quiesce/snapshot manifest protocol or a backup generation ID
that binds DB and files. Verification: concurrent-write backup/restore test.

### P1-12 — Job lease renewal / long-run behavior missing

**Evidence:** R1 target §9 lines 237-252; `lease_expires_at` exists but no renewal.

**Impact:** A valuation longer than the lease is treated as stale; a second worker
claims it; duplicate work occurs; the old worker’s commit is rejected (safe but
operationally undefined).

**Required:** Define lease duration, renewal, and max-run policy, or explicitly
accept duplicate work. Verification: long-run/stale-worker test.

### P1-13 — Timestamp/clock semantics incomplete

**Evidence:** R1 target schema uses TEXT timestamps; job lease uses wall-clock;
no UTC/timezone policy or clock-drift rule.

**Impact:** Lease expiry and PIT cutoff can be affected by clock drift; source
retrieval vs publication timestamps can be confused.

**Required:** Mandate UTC storage, source-vs-local timestamp labels, and
clock-drift handling. Verification: clock-skew test.

### P1-14 — Sensitive data/access controls under-specified

**Evidence:** R1 target §11/§13; raw snapshots and Telegram chat IDs are stored;
no data classification/access policy.

**Impact:** Raw provider data/Telegram identifiers may be exposed via backups or
logs.

**Required:** Define data classification, access control, redaction, and retention
for snapshots/logs/outbox.

## 7. P2 additional findings

| ID | Finding | Required |
|---|---|---|
| P2-4 | Migration transaction/versioning not exact | Add `schema_version` migration transaction and rollback proof |
| P2-5 | Storage exhaustion/outbox backlog cleanup undefined | Define bounded backlog, retention cleanup, fail-closed |
| P2-6 | Qualification persistence failure behavior undefined | Define transaction/status when qualification succeeds but result persistence fails |
| P2-7 | Test traceability incomplete for added controls | Extend matrix to P1-9–P1-14/P2-4–P2-6 |

## 8. SQLite suitability

**SUITABLE WITH AMENDMENTS** for one local process. It is not suitable for
multi-instance/network-mounted storage. The design now states this correctly, but
durability/backup details remain insufficient.

## 9. Process-lock suitability

**DIRECTION CORRECT, DETAILS INSUFFICIENT.** OS-level exclusion is the right
mechanism; stale-lock recovery must be based on verified process identity, not
file existence. PID reuse and Windows byte-range behavior must be specified.

## 10. Reproducibility

**PARTIAL.** The R1 schema is much stronger, but missing rounding/numerical
settings, accounting context, exchange-rate semantics, and some routing evidence
prevent a complete replay claim.

## 11. Immutability

**APPLICATION + LIMITED DB-LEVEL.** Triggers/permissions are a good direction;
without an independent checkpoint, a privileged admin can rewrite the chain. The
document correctly disclaims external non-repudiation.

## 12. Snapshot consistency

**PARTIAL.** Write order is sensible, but directory fsync, complete manifest
contents, orphan scan procedure, GC, and backup snapshot boundary remain
underspecified.

## 13. Job lifecycle

**PARTIAL.** State model and generation check are correct; lease renewal, max
attempts, long-run policy, and FK binding are missing.

## 14. Provider observations

**RESOLVED IN DESIGN.** Immutable per-attempt observations and changed-hash →
new run are correctly specified.

## 15. Telegram outbox

**DIRECTION SOUND, POLICY CONTRADICTION.** At-least-once and duplicate marker are
correct, but D6 is UNDECIDED while the target hard-codes existing-run reuse.

## 16. Retention/licensing

**CONDITIONAL/OPEN.** No vendor licence is verified. Raw retention cannot be
approved; normalized/minimal evidence fallback is correctly described.

## 17. Backup/restore

**INSUFFICIENT.** DB+snapshot consistency and active-write backup boundary are
not yet defined.

## 18. Qualification preservation

**DIRECTION CORRECT.** Mandatory sequence is specified; persistence-failure
behavior and test evidence remain incomplete.

## 19. Owner decisions

D1–D8 remain UNDECIDED. D1–D6 block implementation; D7/D8 are conditional future
triggers. Architecture complete, owner policy complete, implementation authorized,
and runtime verified remain four separate states: only architecture documentation
is complete; the other three are not.

## 20. Testability

**PARTIAL.** The traceability matrix covers the original findings but not the new
controls (FKs, GC, backup boundary, clock, sensitive data). No tests executed.

## 21. Cross-document consistency

- R1 target assumes duplicate existing-run behavior; D6 says UNDECIDED.
- R1 target says backup can “stop writes or use SQLite backup” without one
  consistency protocol.
- R1 target claims “tamper-evident” but no checkpoint/truncation test.
- R1 roadmap has rollback columns but not migration transactions.

## 22. Required amendments before implementation

1. Complete lock identity/stale-lock/PID-reuse semantics.
2. Specify SQLite backup/checkpoint/directory-fsync and disk-full protocol.
3. Add missing reproducibility fields and FK constraints.
4. Define trigger/audit genesis/truncation detection.
5. Add snapshot GC/reference retention.
6. Define one DB+snapshot backup generation protocol.
7. Add lease renewal/max-run/attempt transitions.
8. Resolve D6 or remove hard-coded duplicate policy.
9. Add clock/UTC and sensitive-data controls.
10. Extend traceability/tests to all new controls.

## 23. Regression/scope confirmation

- Original T21 and Role B artifacts unchanged.
- No source, tests, CI, dependencies, or main changed.
- No commit, push, merge, reset, rebase, or force-update.
- T20 Revision 23 not started.
- Phase 2 remains blocked.
- 50-stock test not started.
- Implementation authorization remains withheld.

## 24. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS — IMPLEMENTATION REMAINS BLOCKED**

The Option A direction remains defensible and proportionate. The R1 amendments are
not yet sufficient to authorize implementation; the P1/P2 items above must be
resolved and independently reviewed.
