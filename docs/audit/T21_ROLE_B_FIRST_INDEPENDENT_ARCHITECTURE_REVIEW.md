# T21 — FIRST INDEPENDENT ROLE B ARCHITECTURE REVIEW

## 1. Executive verdict

# ACCEPT WITH REQUIRED AMENDMENTS

The Option A direction — single-instance SQLite transactional run store plus raw
snapshots, DB-backed jobs, and a Telegram outbox — is proportionate and
technically defensible for the current product. The six T21 documents are
evidence-based and correctly reject external CAS/anchor/identity-ledger/KMS/HSM
for the current read-only valuation service.

Implementation is **not authorized** until the P1 amendments below are resolved.
No P0 fundamental defect was found; the missing items are material design and
evidence gaps, not a reason to abandon the SQLite direction.

**Phase implementation remains blocked.**

## 2. Repository baseline and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Working tree | Pre-existing modified/untracked audit docs; six T21 docs added |

No source, tests, CI, main, dependencies, or prior T21/T20 artifacts were modified.

## 3. Verified document hashes

| Document | SHA256 |
|---|---|
| `T21_ARCHITECTURE_CURRENT_STATE_ASSESSMENT.md` | `898ead5afc20d79a582a815d7fae832d0729a7918121c7c98ac9635ae670e651` |
| `T21_REQUIREMENTS_AND_NECESSITY_MATRIX.md` | `8eda89f04a9b45b5d5ff0b031e14c49febf7847340953e9a44f590a34d784740` |
| `T21_THREAT_MODEL_AND_FAILURE_ANALYSIS.md` | `5618d798f13cdca5dd035899f3cd3df06129468ab53cd4cda6ca0ffb48587f68` |
| `T21_TARGET_ARCHITECTURE_DESIGN.md` | `875c73ea14bed8cbbfb237996fbd951129a533a395cabf6c650108ea287e3712` |
| `T21_TEST_AND_EVIDENCE_STRATEGY.md` | `8e383a855390ac05a627c2af5b3accfa1553c2096b61c00f8cf63db251e22883` |
| `T21_IMPLEMENTATION_ROADMAP.md` | `cb1817f977fed2d1b447d34b7f1c4273c6bf4defd1de76be66ce777515b743b8` |

## 4. Actual architecture findings

Verified against source:

- `ValuationPipeline.run` fetches provider data, normalizes, validates, classifies,
  routes models, builds a report, and returns a string; no run DB exists
  (`telegram_bot/telegram_bot.py:105-270`).
- Telegram handlers call the pipeline directly; no durable job state
  (`telegram_bot.py:375-402`).
- Cache is local JSON with temp-file + `os.replace`, 4h TTL/freeze
  (`data/providers.py:1535-1585`).
- Shadow snapshots are local raw evidence + manifest, built by benchmark tooling,
  not the production pipeline (`data/shadow_snapshot.py:27-45`; current-state doc
  lines 113-115).
- No SQL/Redis/S3/KMS dependency in `requirements.txt`/`requirements-ci.txt`.
- `main.py` supports both `bot` and `demo` commands; there is no process lock, so
  a CLI valuation can run while the bot is active.

The current-state document is broadly accurate.

## 5. P0 findings

None. The SQLite direction is feasible; no false claim of distributed guarantees
was used to justify it.

## 6. P1 findings

### P1-1 — Single-instance assumption is not enforced

**Evidence:** `T21_TARGET_ARCHITECTURE_DESIGN.md:9, 145-154, 227-230`;
`main.py:64-150` supports `bot` and `demo`; `telegram_bot.py:375-402` has no lock.

**Problem:** The design assumes one bot process and one worker, but CLI/demo and
bot can coexist. SQLite can serialize writers, but the design does not specify
`busy_timeout`, transaction boundaries, process locking, or what happens when two
processes open the DB simultaneously.

**Failure:** Operator runs `python main.py demo AAPL` while the bot processes
`/val AAPL`; both write/read the same DB and cache, producing lock contention,
duplicate runs, or one process treating a busy/locked DB as a failure.

**Required resolution:** Define a single-writer deployment rule and enforce it
(process lock or DB lease); specify `busy_timeout`, transaction boundaries, and
CLI/bot coexistence. Verification: two-process integration test.

### P1-2 — SQLite durability/concurrency settings are incomplete

**Evidence:** `T21_TARGET_ARCHITECTURE_DESIGN.md:9, 61-124, 227-230`.

**Problem:** “WAL mode” and “busy_timeout” are mentioned, but the design does not
specify `PRAGMA synchronous`, `foreign_keys`, journal/WAL checkpoint policy,
transaction isolation, lock retry limits, disk-full behavior, or integrity-check
cadence. WAL alone is not a durability policy.

**Failure:** Power loss after commit with an unsafe `synchronous` setting can lose
recent runs; foreign keys may be unenforced; a long reader can prevent checkpoint
growth and fill the disk.

**Required resolution:** Specify exact PRAGMAs, checkpoint/backup policy, disk-full
and lock-error behavior. Verification: power-loss/fault-injection and DB integrity
tests.

### P1-3 — Run schema is insufficient for historical reproducibility

**Evidence:** `T21_TARGET_ARCHITECTURE_DESIGN.md:61-124`; data-flow claims at
lines 130-139 mention assumptions/sensitivity, but the schema omits:
Monte Carlo seed/config, scenario/sensitivity parameters, report template version,
application/dependency versions, exchange-rate inputs, publication dates,
model-routing decision, and explicit assumption payload.

**Problem:** The central product requirement is historical reconstruction. The
schema binds raw/normalized data and model/formula/config hashes, but not every
stochastic/scenario/report input. A run cannot be faithfully replayed if MC seed,
scenario parameters, report template, or dependency versions are missing.

**Failure:** A historical report cannot be reproduced or compared with a
recalculation; a Monte Carlo result is not reproducible; a report template change
cannot be distinguished from a valuation change.

**Required resolution:** Add explicit run fields/tables for assumptions, scenario
and MC configuration/seed, sensitivity inputs, report template/application and
dependency versions, exchange-rate inputs, publication dates, and routing decision.
Verification: replay test that reconstructs the report from the run record without
the original provider.

### P1-4 — Immutability is asserted, not enforced

**Evidence:** `T21_TARGET_ARCHITECTURE_DESIGN.md:123-124` says completed runs are
immutable; no trigger, permission, or tamper-evidence design is given.

**Problem:** “Immutable” currently means application convention. Application code,
migrations, or an operator with DB access can update/delete rows. There is no
database-level append-only protection or tamper detection.

**Failure:** A completed run is silently edited during a correction/migration;
historical evidence no longer matches the report; no detection exists.

**Required resolution:** Define DB-level protections (triggers/permissions),
migration rules, and at least tamper-evident audit chaining if required. State
that cryptographic/external non-repudiation is not provided. Verification:
attempted-update/delete tests and audit tamper test.

### P1-5 — Provider retries can silently change run inputs

**Evidence:** `T21_TARGET_ARCHITECTURE_DESIGN.md:145-170`; provider request rows
store a response hash but do not bind each attempt to an immutable observation or
require a new run when the response changes.

**Problem:** A retry of the same logical request can return different historical
provider data. The design says “reuse existing raw snapshot if input hash matches;
otherwise re-fetch”, but does not require the re-fetched response to create a new
run/input version or mark the old run superseded.

**Failure:** A retry after a provider correction silently changes the input while
the run/report is treated as the same valuation.

**Required resolution:** Every provider attempt is an immutable observation; if
the response hash changes, create a new run/input version and record
`supersedes_run_id`; never overwrite the original observation. Verification:
changed-provider-response test.

### P1-6 — Backup/restore lacks a DB↔snapshot consistency protocol

**Evidence:** `T21_TARGET_ARCHITECTURE_DESIGN.md:192-199`; test strategy lines
79-84.

**Problem:** The design says back up DB and snapshots, but does not define the
transactional relationship between a DB run row and its external raw snapshot
files, the crash window between snapshot write and DB commit, or a manifest that
binds both.

**Failure:** Restore yields a DB row whose raw snapshot is missing, or a snapshot
with no run row; a restore appears successful but is not replayable.

**Required resolution:** Define a snapshot manifest with run_id and hashes, write
order, orphan detection, backup/restore verification, and a consistency check
that fails closed. Verification: crash-between-snapshot-and-commit test and
restore drill.

### P1-7 — Job claim/lease semantics are underspecified

**Evidence:** `T21_TARGET_ARCHITECTURE_DESIGN.md:172` mentions recovering
“RUNNING jobs older than a lease”, but the schema has no `claimed_by`,
`lease_expires_at`, `attempt`, or terminal transition table.

**Problem:** The design cannot distinguish a live worker from a stale worker or
prevent two workers from claiming the same job if CLI/bot overlap occurs.

**Failure:** Two workers process the same job; one overwrites the other's result;
a stale worker resumes after lease expiry.

**Required resolution:** Specify claim/lease/attempt fields and transitions, or
explicitly restrict to a single worker with a process lock. Verification:
duplicate-claim/stale-worker tests.

### P1-8 — Raw-data retention is conditional on unverified licensing

**Evidence:** `T21_REQUIREMENTS_AND_NECESSITY_MATRIX.md:25` marks raw snapshot
retention REQUIRED NOW; unresolved question line 90 asks about vendor licences.

**Problem:** The design assumes raw provider payloads can be retained and backed
up indefinitely. No vendor licence review is recorded. This is a legal/operational
blocker, not an implementation detail.

**Failure:** Retaining/redistributing raw vendor data violates terms; backup
retention must be deleted or redesigned.

**Required resolution:** Obtain licence review and record permitted retention/
redistribution. Until then, raw retention is conditional; do not claim it is
cleared.

## 7. P2 findings

| ID | Finding | Evidence | Required amendment |
|---|---|---|---|
| P2-1 | Roadmap lacks explicit data-migration/rollback detail for schema changes | `T21_IMPLEMENTATION_ROADMAP.md:34-41, 103-110` | Add per-phase migration/rollback steps |
| P2-2 | Test strategy does not map every architecture component to a test/evidence row | `T21_TEST_AND_EVIDENCE_STRATEGY.md:14-23, 105-116` | Add traceability matrix requirement→component→test→evidence |
| P2-3 | Telegram duplicate handling lacks user-facing semantics | `T21_TARGET_ARCHITECTURE_DESIGN.md:111-116, 165` | Define duplicate marker or dedupe behavior visible to user |

## 8. SQLite suitability verdict

**SUITABLE WITH AMENDMENTS for single-instance.** SQLite WAL is appropriate for
one local bot/worker if the design adds the missing PRAGMAs, process lock,
transaction boundaries, and backup/snapshot consistency. It is not suitable for
multi-instance/network-filesystem deployment; the document correctly defers that
to PostgreSQL/multi-instance.

## 9. Valuation reproducibility verdict

**PARTIAL.** Raw/normalized inputs and model/config hashes are a good foundation,
but the schema omits MC/scenario/report-template/application/dependency versions
and assumption payloads. Historical reconstruction is not yet adequately
specified.

## 10. Immutability/auditability verdict

**APPLICATION-LEVEL ONLY.** The design claims immutable runs but does not enforce
or detect tampering. This is acceptable only if the limitation is explicit and
DB-level protections are added.

## 11. Provider retry/idempotency verdict

**PARTIAL.** GET retries are appropriately treated as idempotent reads, but the
design must bind each attempt to an immutable observation and create a new run
when the response hash changes. Local request keys are sufficient; external CAS
is not required for current GETs.

## 12. Telegram outbox verdict

**DIRECTION SOUND, DETAILS INCOMPLETE.** At-least-once with duplicate tolerance is
the correct target. Add explicit outbox state transitions, retry limits, chunk
correlation, and duplicate user semantics. Do not claim exactly-once.

## 13. Raw-data retention verdict

**CONDITIONAL / UNVERIFIED.** Retention is architecturally sensible but blocked on
vendor licence review. No vendor terms were invented.

## 14. Backup/restore verdict

**INSUFFICIENT.** DB and snapshot consistency is not yet specified. Add a
run/snapshot manifest, write-order rules, orphan detection, and restore fail-closed
checks.

## 15. Cross-document consistency

The six documents are broadly consistent on the Option A direction and on not
adopting T20 external CAS. However:

- Current-state says “single-instance” while `main.py` exposes concurrent CLI/demo.
- Target says immutable runs without DB enforcement.
- Test strategy tests hashes/outbox but not provider-response change or
  DB↔snapshot consistency.
- Roadmap adds schema before defining reproducibility fields, so P1 may require
  schema revision during implementation.

## 16. Owner decisions required

| Decision | Why it matters | Blocks? |
|---|---|---|
| Permanent single-instance vs future multi-instance | Determines SQLite vs PostgreSQL and lock/lease design | Yes for P1/P7 |
| Raw-data/run retention period | Backup/retention design | Yes |
| Vendor licence for raw retention | Legal/operational feasibility | Yes |
| Signing/non-repudiation | KMS/HSM or DB-only audit | No for current, yes if required |
| Future external write APIs | CAS/fencing requirement | No now; trigger future |
| RPO/RTO | Backup cadence and restore acceptance | Yes |
| Duplicate `/val` behavior | Idempotency/run reuse semantics | Yes for P4 |

## 17. Required amendments before implementation

1. Enforce and document single-writer/CLI-bot coexistence (P1-1).
2. Specify SQLite PRAGMAs, transactions, checkpoint, disk-full, lock behavior
   (P1-2).
3. Extend run schema for assumptions, scenario/MC seed/config, report/application/
   dependency versions, exchange-rate inputs, publication dates, routing decision
   (P1-3).
4. Define DB-level immutability/tamper evidence and migration rules (P1-4).
5. Bind provider attempts to immutable observations; new hash → new run (P1-5).
6. Define DB↔snapshot manifest and restore consistency (P1-6).
7. Define job claim/lease/attempt transitions or enforce single worker (P1-7).
8. Complete vendor licence review for raw retention (P1-8).

## 18. Regression/scope confirmation

- T21 document hashes verified.
- No T21 document, source, tests, CI, dependencies, or main was modified.
- No commit, push, merge, reset, rebase, or force-update occurred.
- T20 Revision 23 was not started.
- Phase 2 remains blocked.
- 50-stock test was not started.

## 19. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS — IMPLEMENTATION REMAINS BLOCKED**

The Option A SQLite direction is proportionate and preferable to external CAS/
anchor/identity-ledger/KMS infrastructure for the current product. The amendments
above are required before any implementation authorization.
