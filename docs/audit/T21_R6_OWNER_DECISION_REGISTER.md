# T21 R6 — OWNER DECISION REGISTER

Status: **PROPOSED — NO OWNER APPROVAL RECORDED**
Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `0ffbb734cab70e0a1365a4e651bc723244e5fbff`
Implementation authorization: **NONE**

This register closes the decision-definition gap without approving any decision.
D1–D10 remain UNDECIDED. Recommendations are not approvals.

## Classification

- **OWNER INPUT REQUIRED:** D2, D3, D4, D5, D6, D9, D10.
- **TECHNICAL DECISION — ROLE A:** lock mechanism, GC protocol, snapshot_refs,
  writer admission, filesystem allowlist, cache gate, test matrix.
- **REMOVED FROM CURRENT SCOPE:** D8 external write API; public SaaS/multi-tenant;
  Windows mode until D10; containers/network filesystems.
- **CONDITIONAL:** D7 (Mode A only unless owner demands non-repudiation).
- **D1:** owner confirms single-instance permanence; mechanism is technical.

## Decision table

| ID | Original question | Technical implications | Personal-use implications | Recommended default (not approved) | Owner approval mandatory? | Implementation dependency |
|---|---|---|---|---|---|---|
| D1 | Permanent single-instance? | One process per DB; host-local lock; no multi-writer. | Prevents accidental double-run; no distributed use. | **Single-instance, one host, one DB.** | Yes — permanence is owner policy. | Lock; all entry points. |
| D2 | Retention period | DB rows/snapshots/backups retention; GC eligibility. | Disk usage vs historical evidence. | **7 years for runs; raw per D3.** | Yes. | GC; backup; deletion. |
| D3 | Vendor licensing/raw retention | Whether raw provider payload/cache/snapshot/backup/export may persist. | Legal/contract risk; raw cache may be prohibited. | **OWNER_REVIEW_REQUIRED; raw disabled until verified.** | Yes — legal/contract. | Policy gate; cache; backup; export. |
| D4 | RPO | Backup frequency and acceptable loss window. | How much history may be lost. | **24h local backup (not approved).** | Yes. | Backup schedule; marker; restore. |
| D5 | RTO | Restore time and recovery target. | How long the owner tolerates downtime. | **4h (not approved).** | Yes. | Restore drill; backup. |
| D6 | Duplicate `/val` | Reuse/reject/new/identical/attach; visible marker. | Duplicate reports vs extra runs. | **Reject duplicate with visible existing run ID.** | Yes. | Jobs/outbox; dedupe. |
| D7 | Signing/non-repudiation | Local hash chain vs KMS/external anchor. | Mode A cannot prove non-repudiation against privileged rewrite. | **Mode A only; no external claim.** | Conditional — only if non-repudiation required. | Audit chain; checkpoints. |
| D8 | Future external write API | External mutation/non-repudiation. | Not needed for personal use. | **No external write API; out of scope.** | No — feature unsupported. | None; remove from roadmap. |
| D9 | Encryption-at-rest | DB/WAL/snapshots/backups/logs/temp/export encryption. | Local theft exposure; key recovery. | **No claim until selected; OS full-disk recommended.** | Yes. | Policy gate; backup; export. |
| D10 | Windows service identity/SDDL | Named mutex ACL, service SID, session behavior. | Windows mode unsupported until exact identity approved. | **No Windows mode until D10 approved.** | Yes. | Windows lock; service install. |

## Blocking summary

- **D1–D6 block implementation.**
- **D3/D9 block affected raw/sensitive storage.**
- **D10 blocks Windows mode.**
- D7 does not block local Mode A; it blocks any non-repudiation claim.
- D8 is out of scope and does not block personal Linux use.

## Removed from scope

- Public SaaS, multi-tenant RBAC, public API, external write API.
- Multi-host/network filesystem/distributed consensus.
- Containers/network namespaces sharing a DB.
- Windows mode until D10.
- HSM/KMS/external audit anchors.

No decision above is approved by this document.
