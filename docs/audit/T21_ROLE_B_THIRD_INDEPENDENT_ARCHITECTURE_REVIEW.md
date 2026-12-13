# T21 — THIRD INDEPENDENT ROLE B ARCHITECTURE REVIEW

## 1. Executive summary

# ACCEPT WITH REQUIRED AMENDMENTS — IMPLEMENTATION REMAINS BLOCKED

T21 Revision 2 is a substantial improvement. It defines a coherent Option A
architecture, explicit owner decisions, FK-oriented schema, snapshot lifecycle,
job/outbox protocol, audit chain, retention policy, migration plan, and test
matrix. It correctly excludes external CAS/anchor/identity-ledger/KMS/HSM for the
current product.

However, several material P1 gaps remain. The architecture is not yet an
implementation basis.

## 2. Repository integrity

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Worktree | Pre-existing audit changes preserved; R2 docs added |
| Source/tests/CI | No changes |

## 3. Reviewed documents and hashes

Original T21 hashes remain:

- `898ead5afc20d79a582a815d7fae832d0729a7918121c7c98ac9635ae670e651`
- `8eda89f04a9b45b5d5ff0b031e14c49febf7847340953e9a44f590a34d784740`
- `5618d798f13cdca5dd035899f3cd3df06129468ab53cd4cda6ca0ffb48587f68`
- `875c73ea14bed8cbbfb237996fbd951129a533a395cabf6c650108ea287e3712`
- `8e383a855390ac05a627c2af5b3accfa1553c2096b61c00f8cf63db251e22883`
- `cb1817f977fed2d1b447d34b7f1c4273c6bf4defd1de76be66ce777515b743b8`

First Role B: `bed65e3064e297d428ef1c16e8fdc9f4e52ffe98e4e08c483f9dd4e80973fe32`

Second Role B: `235461694a0dc69026b535e63a9b717b03b136e239a5cc9c21ea638923de8f10`

R2 hashes verified:

| Document | SHA256 |
|---|---|
| Current/change | `bf21daa52e84e107ddba2327257172c656bae479ca1016d6b28532cbd8499566` |
| Requirements | `9e7a77fe048c66bdee00e0e2c27fd0b79b868e0114f0305d84ea58fbc9d250d8` |
| Threat | `f0257ab61488c8c6bb269df1d68c5b65a498f04447762b791890eecbabfcae65` |
| Target | `856fd108732acdcc727631ee6f5ef0a0a590fd6bcb448512cfa2ecf4fe4e2ae4` |
| Schema | `9298e299f46079bc1780039d9aebfba54fa0c45b47e09ee183c42511d48533f1` |
| Durability | `458b74681ee7cdddb6049dfae6ee528634c95dc991b98dbc6464e84ea1f04075` |
| Snapshot/GC | `b5e1a62495c2cdb19b43e59a00f347dd9a6b2409288e80b579ded3885a253c8a` |
| Job/outbox | `567b4c85a9d487b97533cdabd7aec5e9954148f7db0a57cb2f0b8052c668bffa` |
| Repro/audit | `991482face9ee510cf59cbc7c2bb626472be9bfd75e74a58ba2f7408b9c05fe0` |
| Security/retention | `b2d59cb32a0c5926dcb6603ee6c37503339cf7b13d0c0ad2f68eb52fdada6521` |
| Migration | `959e80b5face637232a1f890146f41338722f1fc5d5c11146fdbb4135bb0d29a` |
| Test/evidence | `ef93a356e49d0122e06ca447c72b58c462814a55e646e49b5e5b602cd2af2fee` |
| Roadmap | `30e3c6efd8bd5e5f120187c38dfd542fc476cee72756a45074301e3c2fc2ee6d` |
| Owner decisions | `e15b6a232053b477ce35114c97e4774b4d986e0a920e52a19bdfb6be76ae03a7` |
| Traceability | `e1e7d90aa23966ffcb3a678d48ff7f32927815ac16faa5b87e8273250faf9a2a` |
| Changelog | `c328a1afa4e0802399f91cc41d4d45a04765e6b43f67402349751637263f459b` |

## 4. P1-1 through P1-14 assessment

| Finding | Status | Assessment |
|---|---|---|
| P1-1 lock | **PARTIAL** | Target §6 lines 69-99 specifies OS lock, metadata, stale recovery. Lock-file replacement/deletion while held (inode substitution) is not handled; a second process could lock a new inode. Needs `st_nlink`/inode ownership check or directory-level lock. |
| P1-2 SQLite | **PARTIAL** | Durability §1–3 specifies WAL/FULL/FK/busy/checkpoint/integrity. Backup still offers “exclusive with writes; or use SQLite online backup API and a snapshot freeze” (lines 44-45) without one selected protocol. |
| P1-3 reproducibility | **PARTIAL** | Repro §2 requires accounting standard/context, fiscal-year map, numerical settings, rounding; Schema `run_inputs` lacks `accounting_standard`, `fiscal_year_map`, and explicit rounding/numerical-settings columns. Cross-document contradiction. |
| P1-4 audit | **PARTIAL** | Repro §4 defines chain/genesis/checkpoint, but Schema has no `audit_checkpoints` table and no exact trigger policy/table DDL. “Triggers reject” is not a schema specification. |
| P1-5 observations | **RESOLVED IN DESIGN** | Job/outbox §1–3 and Target §6 define immutable per-attempt observations; changed hash → new run. |
| P1-6 snapshot | **PARTIAL** | Snapshot §2–3 covers temp/fsync/rename/manifest/DB and crash windows. `COMPLETE` marker and parent fsync are present; backup/reference integration remains incomplete (P1-10/P1-11). |
| P1-7 job | **RESOLVED IN DESIGN** | Job §1–3 define states, claim, lease/generation, renewal, max runtime, stale commit rejection, result_run_id FK. |
| P1-8 retention | **OWNER DECISION REQUIRED** | Security §3–4 and D3 keep raw retention `NOT_VERIFIED`; correct. Implementation blocked. |
| P1-9 FKs | **PARTIAL** | Schema §1–2 defines many FKs, but `input_manifests` has no `snapshot_id` FK; `snapshot_refs` has no backup-generation FK; some child relationships remain only textual. |
| P1-10 GC | **PARTIAL** | Snapshot §4–5 defines lifecycle/GC guards, but no concrete backup-reference table/constraint; a snapshot needed by a retained backup can be considered unreferenced. |
| P1-11 backup | **PARTIAL** | Durability §3 lines 44-45 still presents an unresolved “or” between quiesce and online backup; no exact active-write consistency protocol. |
| P1-12 long jobs | **RESOLVED IN DESIGN** | Job §2 sets lease 120s/renewal 30s/max 10m; renewal failure stops worker; stale generation rejected. |
| P1-13 timestamps | **RESOLVED IN DESIGN** | Repro §5 defines UTC, precision, distinct publication/effective/observation/processing times, monotonic durations, missing timestamps, clock drift. |
| P1-14 security | **PARTIAL** | Security §1–2 defines classification/access/redaction, but encryption-at-rest remains “if supported” without owner decision/acceptance; D7 covers signing only, not storage encryption. |

## 5. P2-1 through P2-7 assessment

| Finding | Status | Assessment |
|---|---|---|
| P2-1 migration/rollback | **RESOLVED IN DESIGN** | Migration plan §1–5 defines versions, transaction, failure, forward recovery. |
| P2-2 traceability | **PARTIAL** | Matrix covers 21 findings, but P1-8 maps to T-RET-01 and test strategy has no T-RET row; T-DUP exists. Missing test for retention/licence. |
| P2-3 duplicate | **RESOLVED IN DESIGN (OWNER D6)** | Job §5 explicitly supports all policies and marks D6 UNDECIDED; no production policy hard-coded. |
| P2-4 migration versioning | **RESOLVED IN DESIGN** | Schema version/migration identity/ownership defined. |
| P2-5 storage exhaustion | **RESOLVED IN DESIGN** | Durability §5 adds quotas/headroom/outbox/dead-letter/fail-closed. |
| P2-6 qualification persistence | **RESOLVED IN DESIGN** | Target §4 and Job §3 define T5; persistence failure means no durable qualified result. |
| P2-7 traceability new controls | **PARTIAL** | New controls mostly mapped, but T-RET is missing and storage/encryption/access tests are incomplete. |

## 6. Additional findings

### P1-15 — Backup reference integrity not represented

**Evidence:** Snapshot §4–5 says GC must not delete a snapshot required by a
retained backup; Schema `snapshot_refs` has no `backup_generation_id` FK, and
`backup_generations` has no snapshot membership table.

**Impact:** GC can delete a snapshot referenced by a backup generation; restore
then fails or loses evidence.

**Required:** Add `backup_snapshot_refs(generation_id, snapshot_id)` with FKs and
GC guard; test backup-held snapshot cannot be deleted.

### P1-16 — Audit checkpoint storage unspecified

**Evidence:** Repro §4 requires periodic checkpoint; Schema lacks
`audit_checkpoints` table.

**Impact:** Truncation detection has no durable checkpoint to compare against.

**Required:** Define `audit_checkpoints(sequence_no, event_hash, created_at,
signature/checkpoint_id)` and verification query. Test truncation detection.

### P2-8 — Retention test missing

**Evidence:** Traceability maps P1-8 to `T-RET-01`; R2 test strategy has no
`T-RET-01` row.

**Required:** Add T-RET-01 (raw disabled/retention expiry/deletion/legal hold)
and evidence.

### P2-9 — Encryption-at-rest owner decision missing

**Evidence:** Security §2 says “encrypted if supported”; no owner decision.

**Required:** Add D9 encryption-at-rest decision, or state no encryption is an
accepted residual risk.

## 7. Cross-document consistency

- Repro §2 vs Schema: accounting standard/fiscal-year map/numerical settings are
  required in prose but absent from `run_inputs`.
- Snapshot GC vs Backup: backup references are not represented in `snapshot_refs`.
- Audit §4 vs Schema: checkpoint table absent.
- Traceability vs Test: T-RET-01 missing.
- P1-8/P2-3 correctly remain owner decisions.

## 8. Data schema and referential integrity

The schema is much improved but not complete: missing backup reference table,
audit checkpoint table, and some required reproducibility columns. FK behavior is
defined for many tables; orphan paths remain through unrepresented references.

## 9. Snapshot/GC/backup/restore

Snapshot publication is well specified. GC lacks a concrete backup-reference
constraint. Backup protocol still contains an unresolved choice between quiesce
and online backup; active-write consistency is not yet one protocol.

## 10. Job lifecycle and outbox

Job lifecycle, lease renewal, generation fencing, and outbox at-least-once
semantics are coherent. D6 remains undecided; no hidden policy found. Outbox
storage/backlog is addressed.

## 11. Reproducibility and audit

Reproducibility levels and fields are substantially specified, but schema/prose
mismatch prevents a complete record. Audit hash chain is directionally correct;
checkpoint persistence is missing.

## 12. Security/retention/privacy

Classification/access/redaction are specified. Licensing remains unverified;
encryption-at-rest decision is missing.

## 13. Owner decisions

D1–D8 remain UNDECIDED. D1–D6 block implementation. D3 licensing and D6 duplicate
policy are correctly not hard-coded. D7/D8 are future triggers. D9 encryption-at-
rest should be added or explicitly accepted as residual risk.

## 14. Test/evidence coverage

Tests cover most controls, but T-RET-01 is missing; encryption/access testing is
partial; backup-held snapshot GC test is missing; audit checkpoint test is missing.
No tests executed.

## 15. Architecture proportionality

Option A remains proportionate. External CAS/anchor/identity ledger/KMS/HSM are
not justified for the current product. The remaining gaps are implementation
specification issues, not a reason to adopt distributed infrastructure.

## 16. Implementation readiness

| State | Result |
|---|---|
| Architecture completeness | PARTIAL |
| Owner-policy completeness | NOT COMPLETE |
| Implementation authorization | NONE |
| Implementation verification | NONE |
| Runtime evidence | NONE |

## 17. Unresolved risks

- Backup consistency/GC reference gap.
- Audit checkpoint persistence.
- Reproducibility schema/prose mismatch.
- Lock-file inode substitution.
- Missing retention test.
- Encryption-at-rest decision.
- D1–D8 owner decisions.

## 18. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS — IMPLEMENTATION REMAINS BLOCKED**

The R2 direction is defensible and much improved. It is not yet ready for
implementation authorization. Required amendments: P1-1 inode guard, P1-2/P1-11
single backup protocol, P1-3 schema/prose alignment, P1-4 audit checkpoint table,
P1-9/P1-10/P1-15 backup-reference FKs, P2-2/P2-8 retention test, P2-9 encryption
decision. No P0 fundamental defect was found.
