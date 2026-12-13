# T21 REVISION 1 — TEST AND EVIDENCE STRATEGY

Revision: **R1**
Supersedes: `T21_TEST_AND_EVIDENCE_STRATEGY.md`
Role B findings addressed: P1-1 through P1-8; P2-1 through P2-3
Implementation authorization: **NONE**

No tests are implemented or executed by this revision.

## 1. Critical invariants

| ID | Invariant |
|---|---|
| INV-R1-01 | One process owns the DB; a second process exits without opening it |
| INV-R1-02 | Completed run has raw/normalized evidence, qualification, versions, hashes |
| INV-R1-03 | Duplicate request key never creates a second completed run |
| INV-R1-04 | Provider timeout is UNKNOWN/RETRY, never empty success |
| INV-R1-05 | Changed provider response creates new observation/run, not silent replacement |
| INV-R1-06 | Completed run/audit rows reject update/delete |
| INV-R1-07 | DB row without required snapshot is EVIDENCE_MISSING, not complete |
| INV-R1-08 | Snapshot without DB row is quarantined/orphan-detected |
| INV-R1-09 | Stale worker lease generation cannot commit over newer result |
| INV-R1-10 | Telegram delivery is at-least-once; duplicate is marked |
| INV-R1-11 | Qualification runs before models; refusal persists and blocks delivery |
| INV-R1-12 | Restore verifies DB+snapshot manifest; incomplete set fails |

## 2. Traceability matrix

| Finding | Requirement/control | Test | Evidence | Acceptance |
|---|---|---|---|---|
| P1-1 | OS lock + one-process boundary | start bot then CLI; two bots | lock metadata, exit codes | second exits; no DB write |
| P1-2 | PRAGMAs, transactions, checkpoint | PRAGMA assert; busy/disk-full/power-loss | DB config, integrity check | no partial commits; fail closed |
| P1-3 | Complete run record | replay raw+versions+MC seed | run tables, replay hash | identical deterministic components; MC reproducible |
| P1-4 | DB triggers/permissions + audit chain | update/delete attempt; audit tamper | trigger denial, hash chain | history unchanged; tamper detected |
| P1-5 | Immutable provider observations | same/different response retry | observation rows/hashes | changed hash → new run |
| P1-6 | Snapshot manifest/write order | crash before/after DB commit; orphan/missing | manifest, DB refs | no complete run without evidence |
| P1-7 | Job states/lease/generation | stale worker/duplicate claim | job rows | one winner; stale commit rejected |
| P1-8 | Conditional retention/licensing | retention expiry/licence prohibited | licence register, run status | replay downgraded/blocked; no false claim |
| P2-1 | Migration/rollback per phase | migration+rollback drill | schema version/backup | data preserved |
| P2-2 | Traceability matrix | coverage audit | this matrix | every control has test/evidence |
| P2-3 | Duplicate `/val` marker | duplicate request | outbox/chat | visible duplicate marker |

## 3. Fault-injection cases

1. Process lock conflict: second process exits nonzero; no DB write.
2. SQLite busy timeout: bounded retry then explicit failure; no partial row.
3. Crash during transaction: rollback; no run.
4. Crash after commit: run exists; outbox pending.
5. Disk full: transaction aborts; no complete run; storage error recorded.
6. WAL checkpoint failure: writes stop; restore/space required.
7. Missing snapshot: `EVIDENCE_MISSING`; no COMPLETED run.
8. Orphan snapshot: quarantined; no auto-delete.
9. Hash mismatch: fail closed; new observation/run if refetched.
10. Stale worker: lease generation mismatch; commit rejected.
11. Duplicate job: one atomic claim; loser rereads.
12. Provider response changed: new observation/run; old run unchanged.
13. Telegram ack loss: retry with duplicate marker.
14. Backup during writes: consistent DB+snapshot backup; no mixed state.
15. Restore incomplete snapshot set: restore fails; no silent history loss.
16. Retention expiry: raw unavailable → `REPRO_DOWNGRADED`; no false claim.

## 4. Evidence retention

Each test retains test ID, code/schema version, fixture/seed, DB rows, observation
hashes, snapshot manifest, expected/actual status, logs without secrets, and
acceptance result.

## 5. Limits

Tests cannot prove financial correctness, all provider behaviours, production
filesystem durability, vendor licensing, or numerical determinism. Passing tests
would not authorize implementation.

**T21 R1 TEST AND EVIDENCE STRATEGY COMPLETE.**
