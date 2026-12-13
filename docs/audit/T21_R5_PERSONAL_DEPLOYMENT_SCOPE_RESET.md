# T21 R5 — PERSONAL SINGLE-USER DEPLOYMENT SCOPE RESET

Revision: R5 personal-deployment scope reset
Status: **PROPOSED — OWNER CONFIRMATION REQUIRED**
Implementation authorization: **NONE**
Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `0ffbb734cab70e0a1365a4e651bc723244e5fbff`

## 1. Purpose

This document resets T21 scope to the actual deployment model: a personal-use
Reverse DCF system operated by one owner on one personally controlled machine. It
does not claim the fifth-review P0/P1 issues are technically resolved. It classifies
which controls remain essential, which are simplified, which are deferred, and
which are removed from current scope.

## 2. Deployment assumptions — all PROPOSED

| ID | Assumption | Status |
|---|---|---|
| A1 | One individual owner/operator | PROPOSED — owner confirmation required |
| A2 | One personally controlled machine or host environment | PROPOSED |
| A3 | Primary SQLite DB on local storage | PROPOSED |
| A4 | One active application instance at a time | PROPOSED |
| A5 | No multi-host, multi-writer, network FS, multi-region, multi-tenant, public SaaS | PROPOSED |
| A6 | No protection against a hostile administrator who controls the host/OS/files | PROPOSED |
| A7 | Backup frequency, RPO, RTO are personal operational decisions, not invented here | PROPOSED |

If any assumption is not confirmed, the affected simplification is not authorized.

## 3. Scope boundaries

**In scope:** Telegram Bot/CLI; single process; Reverse DCF engine; qualification
gate; one local SQLite DB; immutable historical runs; provider observations; local
snapshots; consistent backup/restore; basic logs; multi-industry validation later.

**Out of current scope:** multi-host/distributed DB, network filesystems,
multi-container shared DB, multi-tenant/public SaaS, hostile-admin cryptographic
protection, HSM/KMS, multi-region DR, external audit anchors, distributed leases.

**Unsupported configurations must be explicitly excluded from the supported
contract.** The application must not silently claim support for them.

## 4. Requirement classification

Categories: MUST RETAIN; SIMPLIFY; DEFER; REMOVE FROM CURRENT SCOPE; OWNER DECISION;
BLOCKING — REQUIRES EVIDENCE.

| ID | Original requirement | Previous rationale | R5 classification | Reason | Residual risk | Acceptance | Owner approval | Blocks? |
|---|---|---|---|---|---|---|---|---|
| R-01 | SQLite transactional integrity | durable local records | MUST RETAIN | core correctness | local disk failure | WAL/FULL/FK/recovery verified | No | Yes |
| R-02 | Single-instance enforcement | prevent two writers | MUST RETAIN | protects DB/snapshots | crash/stale process | second instance exits; crash releases; reboot safe | No | Yes |
| R-03 | Backup/restore consistency | recover runs/snapshots | MUST RETAIN | evidence integrity | disk loss | backup+snapshot hashes reconcile | No | Yes |
| R-04 | Backup/GC ordering | prevent deleting backup inputs | MUST RETAIN | evidence integrity | GC race | membership before copy; GC barrier | No | Yes |
| R-05 | Reproducibility | explain historical valuation | MUST RETAIN | audit/trust | missing inputs | R-1/R-2/R-3 record complete | No | Yes |
| R-06 | Qualification gate | no invalid qualified valuation | MUST RETAIN | safety | bad data | blocking reasons machine-readable | No | Yes |
| R-07 | Provider observation history | explain available data | MUST RETAIN | reproducibility | provider refresh | observations immutable | No | Yes |
| R-08 | Job reliability | retries/recovery | MUST RETAIN (simplified leases) | no duplicate/lost work | duplicate | idempotency+recovery tested | No | Yes |
| R-09 | Traceable valuation records | audit inputs/outputs | MUST RETAIN | local traceability | local rewrite | run/version/hash record | No | Yes |
| R-10 | Recovery/logs | diagnose failures | MUST RETAIN | operability | log loss | failure/incomplete job logs | No | Yes |
| R-11 | Writer admission/quiesce | backup consistency | MUST RETAIN | prevents post-quiesce writes | writer race | BEGIN IMMEDIATE + write_mode | No | Yes |
| R-12 | Deletion recovery | no unsafe snapshot loss | MUST RETAIN | crash safety | orphan | DB/file/quarantine matrix | No | Yes |
| E-01 | Cross-network-namespace locking | hostile/distributed | SIMPLIFY | personal single-host; host-local lock | unsupported netns/containers | supported contract excludes them | Yes (A4/A5) | Yes |
| E-02 | Complex Windows mutex security | cross-session enterprise | SIMPLIFY | personal single host | Windows local user | simple host-local lock; D10 if Windows | Yes | Yes |
| E-07 | Distributed leases | multi-worker | SIMPLIFY | single process | crash | single-process job state + recovery | No | Yes |
| E-08 | Complex retention/GC | enterprise retention | SIMPLIFY | personal volume | evidence loss | preserve membership/refs/crash safety | Yes (D2/D6) | Yes |
| P0-1 | Netns-independent lock | fifth-review P0 | SIMPLIFY | unsupported deployment | two containers | host-local lock; contract excludes containers | Yes (A4/A5) | Yes |
| E-03 | External audit anchors | non-repudiation | DEFER | local traceability sufficient | local rewrite | Mode A limitation stated | Yes (D8) | No |
| E-04 | HSM/KMS | enterprise key lifecycle | DEFER | no personal requirement | key loss | no claim | Yes (D7) | No |
| E-05 | Multi-region DR | enterprise availability | REMOVE | out of scope | host loss | local backup only | Yes (A5) | No |
| E-06 | Hostile-admin protection | privileged attacker | REMOVE | A6 out of scope | admin can rewrite | explicitly not claimed | Yes (A6) | No |
| R-13 | Cross-netns/multi-container DB support | distributed | REMOVE | unsupported | user misconfiguration | startup/documentation excludes | Yes (A4/A5) | No |
| R-14 | Public multi-tenant/SaaS | enterprise | REMOVE | personal use | unauthorized access | not supported | Yes (A5) | No |
| D1 | Deployment topology | topology | OWNER DECISION | owner choice | wrong topology | approved topology | Yes | Yes |
| D2 | Single-instance mechanism | lock choice | OWNER DECISION | owner choice | bypass | approved mechanism | Yes | Yes |
| D3 | Provider data storage/licensing | legal | OWNER DECISION | owner/legal | licence violation | verified licence evidence | Yes | Yes |
| D4 | Backup frequency/retention | operations | OWNER DECISION | owner choice | data loss | approved schedule | Yes | Yes |
| D5 | Recovery objectives | operations | OWNER DECISION | owner choice | downtime | approved RPO/RTO | Yes | Yes |
| D6 | Snapshot/historical retention | operations | OWNER DECISION | owner choice | evidence loss | approved retention | Yes | Yes |
| D7 | Local encryption | security | OWNER DECISION | owner choice | local theft | approved mode | Yes | Yes |
| D8 | Local audit integrity | audit | OWNER DECISION | owner choice | local rewrite | approved mode | Yes | Yes |
| D9 | Raw/sensitive storage | legal/security | OWNER DECISION | owner/legal | sensitive exposure | approved policy | Yes | Yes |
| B-01 | Provider licensing evidence | D3 evidence | BLOCKING — REQUIRES EVIDENCE | no verified licence | legal risk | provider/date/terms evidence | Yes | Yes |
| B-02 | Encryption evidence | D9 evidence | BLOCKING — REQUIRES EVIDENCE | no selected mode | data exposure | mode/key/restore evidence | Yes | Yes |
| B-03 | RPO/RTO evidence | D4/D5 evidence | BLOCKING — REQUIRES EVIDENCE | no operational test | recovery failure | restore drill evidence | Yes | Yes |

Counts: MUST RETAIN **12**; SIMPLIFY **5**; DEFER **2**; REMOVE **4**; OWNER
DECISION **9**; BLOCKING — REQUIRES EVIDENCE **3**.

## 5. Target architecture

Components: Telegram/CLI; single app process; Reverse DCF engine; qualification
gate; local SQLite; immutable runs; provider observations; local snapshots; backup/
restore; operational logs.

Data flow: request → policy/qualification → provider observation (transient) →
approved persistence → normalization/validation → qualification → Reverse DCF →
T5 persist run/results/audit → historical reproduction. No distributed
infrastructure.

## 6. Acceptance criteria

- Personal-use assumptions explicitly confirmed.
- Host-local single-instance lock blocks second process; crash/reboot behavior tested.
- Backup/restore and GC preserve matching snapshots.
- Reproducibility record complete enough for R-1/R-2/R-3.
- Qualification gate mandatory; blocking reasons machine-readable.
- D3/D9 remain evidence-based; no false resolution.
- Unsupported multi-host/netns/container deployments explicitly excluded.
- D1–D9 owner decisions recorded; no fabricated approval.
- No implementation performed.

**T21 R5 PERSONAL DEPLOYMENT SCOPE RESET COMPLETE — PROPOSED.**
