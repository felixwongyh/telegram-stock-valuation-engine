# T20 PHASE 1 — PROTOCOL FEASIBILITY ASSESSMENT

## Executive decision

# ARCHITECTURE CHANGE REQUIRED BEFORE REVISION 23

The three remaining P1 guarantees are not currently implementable on the existing
architecture. The repository is a valuation/data-qualification engine with local
JSON caches, evidence snapshots, and fail-closed valuation gates. It has no
external CAS authority, idempotency store, terminal request fencing, anchor
service, identity ledger, KMS/HSM integration, or replication/fork protocol.

A further documentation-only Revision 23 cannot establish these guarantees. The
minimum missing capabilities must be selected, implemented, and evidenced first.

**Phase 2 remains blocked. No Revision 23 is authorized.**

## 1. Repository integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 22 SHA256 | `4426639cbe22fe3a2016e918bf2f4fee7d148bb7de64775a41530260cc59ece2` |
| Twenty-third review SHA256 | `3479ce77f6b1305750d182e2ecd24824ac477116e1b5bb4ffbbc799e3a917bc7` |

No source, test, runtime gate, CI, main, or prior artifact was modified.

## 2. Existing architecture findings

| Existing component | What it actually provides | What it does not provide |
|---|---|---|
| `analysis/valuation_qualification.py` | Fail-closed M1–M4 evidence gate for valuation inputs; `QUALIFIED`/`REJECTED`/`UNRESOLVED`/`MISSING_EVIDENCE` | No transaction identity, external CAS, idempotency, anchor, or identity ledger |
| `data/pit_contracts.py` / `pit_cutoff_resolver.py` | Temporal cutoff and availability validation | No external authoritative state or durable identity retention |
| `analysis/price_basis_qualification.py` | Price/share basis temporal gate | No transaction or anchor protocol |
| `data/shadow_snapshot.py` | Local raw-evidence snapshots + manifest SHA-256 | Local evidence, not a trusted external anchor; no linearizable publication |
| `data/providers.py` | Local `.cache/...` JSON, atomic `os.replace` at lines 305/1585, 4h TTL/freeze | No fsync/durable transaction log, no CAS, no permanent identity ledger, no multi-replica coordination |
| `requirements.txt` / `requirements-ci.txt` | numpy, scipy, pandas, yfinance, Telegram, httpx/aiohttp, pytest/pyright | No database, external CAS, anchor service, KMS/HSM, or consensus dependency |

The local cache atomic-rename is useful file hygiene, not a durable distributed
transaction guarantee. `os.replace` is not a substitute for `fsync`, an append-only
ledger, or an external linearizable CAS.

## 3. P1-02 feasibility — request fencing

Required capability: an earlier in-flight request must be permanently prevented
from being accepted after `NOT_ACCEPTED` is established.

Current architecture: **no external authority exists**. No idempotency store,
terminal close, fencing generation, or linearizable conditional transition is
present. A delayed-request counterexample therefore remains possible:

1. transmit R with identity X;
2. delay R before processing;
3. timeout and query `NOT_ACCEPTED`;
4. retry X;
5. delayed R later processes.

Required primitive: external authority API with per-identity idempotency key,
linearizable conditional state, terminal rejection/fencing, and authoritative
query. Without it, safe behavior is **SUSPENDED/QUARANTINED**, not retry-as-safe.

**P1-02 is NOT FEASIBLE under the current architecture.**

## 4. P1-03 feasibility — anchor snapshot and fencing

Required capability: a consistent authoritative anchor view that remains valid
through release.

Current architecture: **no anchor service**. Local snapshots cannot establish
freshness, monotonic sequence, or cross-replica authority. The sequence-10/11
counterexample remains:

1. read/verify sequence 10;
2. publish sequence 11;
3. release using sequence 10.

A signature would prove authenticity only; it does not prove freshness or current
authority. Required primitive: linearizable anchor reads, monotonic sequence
barrier, signed parent-linked records, and conditional release against an expected
version. Absent that, the only safe outcome is fail-closed (INCOMPLETE/SUSPENDED/
QUARANTINED).

**P1-03 is NOT FEASIBLE under the current architecture.**

## 5. P1-04 feasibility — identity persistence

Required lifecycle: `UNSEEN → RESERVED → external operation → COMMITTED` or
unresolved recovery, with RESERVED durable before external consumption.

Current architecture: local JSON cache files can be overwritten, expired, deleted,
or restored without an append-only identity ledger or external anchor. There is no
durable RESERVED record, no fsync/acknowledgement contract, no compaction-safe
tombstone store, no multi-replica reservation, and no KMS/HSM custody. Therefore
an external acceptance can survive while local evidence is missing.

The 24-operation invariant cannot be proven on local cache semantics alone.
Required primitives: append-only identity ledger with fsync, external anchor,
permanent tombstones, crash-safe compaction, backup/restore reconciliation,
fork/replication protocol, and key custody.

**P1-04 is NOT FEASIBLE under the current architecture.**

## 6. Dependency capability matrix

| Dependency | Required guarantee | Existing evidence | Gap | Feasibility |
|---|---|---|---|---|
| External CAS | Linearizable compare-and-set | None | No client, service, or contract | REQUIRED BUT NOT IMPLEMENTED / DEPENDS ON EXTERNAL PROVIDER |
| Idempotency store | Same key+digest = one operation | None | No store | REQUIRED BUT NOT IMPLEMENTED |
| External query | Authoritative status read | None | No query API | REQUIRED BUT NOT IMPLEMENTED |
| Request fencing/cancellation | Terminal rejection after NOT_ACCEPTED | None | No fence/close | REQUIRED BUT NOT IMPLEMENTED |
| Anchor service | Signed monotonic authority | None | Local snapshots only | REQUIRED BUT NOT IMPLEMENTED |
| Local durable storage | fsync/append-only/recoverable | JSON + atomic replace | No fsync/ledger | PRESENT BUT INSUFFICIENT |
| Identity ledger | Permanent RESERVED/COMMITTED/TOMBSTONE | None | No ledger | REQUIRED BUT NOT IMPLEMENTED |
| Compaction/checkpoint | Crash-safe identity retention | Cache/snapshot helpers | Not identity-safe | PRESENT BUT INSUFFICIENT |
| Backup/restore | Anchor reconciliation | Local files | No external authority | PRESENT BUT INSUFFICIENT |
| Replication/fork handling | Single-winner, no history loss | None | No protocol | REQUIRED BUT NOT IMPLEMENTED |
| KMS/HSM | Key custody/rotation/revocation | None | No dependency | REQUIRED BUT NOT IMPLEMENTED / DEPENDS ON EXTERNAL PROVIDER |

## 7. Mathematical feasibility

| Finding | Safety property | Required assumption | Status |
|---|---|---|---|
| P1-02 | No delayed request accepted after NOT_ACCEPTED | Linearizable terminal fencing/idempotency | Conditional only; prerequisite absent |
| P1-03 | No stale anchor release | Linearizable snapshot + version barrier | Conditional only; prerequisite absent |
| P1-04 | No consumed identity reuse | Durable append-only ledger + external anchor + KMS | Conditional only; prerequisite absent |

These are **conditional proofs**, not current guarantees. If all trusted local and
external evidence is lost, the system cannot determine whether an identity was
previously consumed; the only safe state is permanently blocked unless an
authorized non-overlapping namespace with authenticated historical binding exists.

## 8. Required architecture changes

Minimum set before Revision 23:

1. Select and specify a real external authority providing idempotency, terminal
   fencing/cancellation, authoritative query, and linearizable CAS.
2. Select and specify an anchor service with signed, parent-linked, monotonic
   records and conditional release against an expected version.
3. Implement an append-only identity ledger with fsync, RESERVED/COMMITTED/
   TOMBSTONE states, crash-safe compaction, backup/restore reconciliation, and
   permanent retention.
4. Add replication/fork handling with single-winner CAS and retained branch
   evidence.
5. Add KMS/HSM key custody, rotation, revocation, and historical verification.
6. Provide runtime fault-injection evidence for delayed requests, stale anchor
   reads, crash boundaries, restore, compaction, fork, and key rotation.

No Revision 23 should be written until these capabilities exist or are formally
declared unavailable, in which case qualification remains blocked.

## 9. Recommended next action

# ARCHITECTURE CHANGE REQUIRED BEFORE REVISION 23

Do not write another documentation-only revision. Implement/select the missing
primitives and produce runtime evidence first. Phase 2 remains blocked.

**T20 PROTOCOL FEASIBILITY ASSESSMENT COMPLETE — PHASE 2 REMAINS BLOCKED — NO REVISION 23 AUTHORIZED.**
