# T20 PHASE 1 REVISION 19 — TWENTIETH INDEPENDENT ROLE B REVIEW

## Formal verdict

# REJECT — PHASE 2 REMAINS BLOCKED

Revision 19 closes the epoch-transition identity/authentication/CAS finding and
preserves C-12a, O-vectors, and 361/249 equality. Three blocking P1 findings remain:

- Crash-boundary coverage is still normal-commit-only; epoch transition,
  checkpoint/watermark, compaction, and recovery boundaries are not exhaustive.
- Restore/reconciliation outcomes remain high-level (`suspend`, `reconstruct`,
  `quarantine`) without exact per-case operation sequences, retry identities, and
  release conditions.
- Permanent tx_id non-reuse remains conditional on external prerequisites rather
  than proven across every lifecycle/recovery path.

No production false-QUALIFIED path was demonstrated.

## 1. Baseline and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 19 SHA256 | `0aacaef105206baecc3deefdf23eb8caa2d71ce8b707c2aee0b4f10320a59b40` |
| Rev19 readiness SHA256 | `aebae39ee12b79f244e3f984a08796c8eb26e545b108b8bfa41b63f8ec4f9e9f` |
| Nineteenth review SHA256 | `7239f428d84555419d9d686874691ba01e16ecbe1f5c3e4cb28413f08e2e9415` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. P1-01 — Epoch transition identity/auth/CAS

Independently recomputed the §7.26 vector:

- transition_id: `1395b5225f351f3ef3ee4913482919fc1f64e31da319ec4d664508e3907bfab3`
- transition_digest: `974bcca7499497d8dd53e0b443cea60bec698721de8ea440e11574c347dbb5e1`
- canonical fields and HMAC construction are explicit; CAS tuple, failure mapping,
  winner discovery, and `new_epoch=old_epoch+1` / `new_sequence=old_sequence+1`
  continuity are specified.

**P1-01 PASS.**

## 3. P1-02 — Crash boundaries

§7.27 defines O1–O10 for normal commit with 20 rows. It does not provide an
equivalent ordered crash-boundary inventory for:

- epoch transition (§7.26 has no crash table);
- checkpoint creation/durability (only two O9 rows);
- watermark advancement/publication (two O10 rows, not before/during/after);
- recovery operation itself;
- compaction and tombstone persistence;
- anchor readback/auth failure and concurrent epoch transitions.

The old §7.22.3 table is partial and overlaps §7.27 with different state names.
The required “every durable operation boundary” inventory is not complete.

**P1-02 remains.**

## 4. P1-03 — Restore/reconciliation

§7.28 lists 21 cases, but several outcomes are still high-level:

- “suspend; replay anchor”
- “reconstruct from anchor”
- “suspend; restore segment”
- “quarantine; one authoritative after reconciliation”
- “restore checkpoint; else INCOMPLETE”

The table does not give per-case exact read/write sequence, recovery_id, CAS,
durable boundaries, retry identity, failure-of-recovery behavior, or exact release
condition. The prose says these exist, but the matrix itself is not the required
deterministic operation specification.

**P1-03 remains.**

## 5. P1-04 — Permanent tx_id non-reuse

§7.29 states the intended invariant and prerequisites, but the proof remains
conditional:

- no formal invariant across compaction interruption, stale backup, fork
  resolution, key rotation, and anchor unavailability;
- no counterexample analysis for two restored copies with different accepted
  successors;
- no proof that a tombstone cannot be lost while the watermark advances;
- no exact failure outcome when the external anchor prerequisite is unavailable
  beyond “no new reservation”.

This is a conditional proof, not a demonstrated permanent non-reuse invariant.

**P1-04 remains.**

## 6. Regression

- C-12a: 2597 bytes; digest
  `4091dcd86e5c7166cf838065b8fa0d055e891a937365f53780f689433a971a5b` — PASS.
- C-12b–C-12f, O-01–O-14, legacy CAS separation — PASS.
- 361 matrix rows / 361 unique IDs; 249 registry codes = 249 matrix codes — PASS.
- V1–V18, ID-1–ID-4, R13-01–R13-11, N157–N173, RFC 8032 TEST 1/2,
  application-envelope vectors, ComponentResult, `INVARIANT_PASS`, N58,
  EV-015/N45, stage-9 codes, and Signature continuation — PASS.

## 7. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-02 | P1 | Crash-boundary inventory incomplete for epoch/checkpoint/compaction/recovery | §7.26–§7.29 | Yes |
| P1-03 | P1 | Restore matrix outcomes lack exact per-case operations/retry/release conditions | §7.28 | Yes |
| P1-04 | P1 | Permanent tx_id non-reuse remains conditional, not proven across all paths | §7.29 | Yes |

## 8. Adversarial scenarios

Scenarios 1–15 are listed in §7.30, but scenarios 7–9 and 15 inherit the incomplete
crash/restore/non-reuse specifications above. They are not independently closed by
the table entries alone.

## 9. Contract readiness

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL** (restore/crash/non-reuse).
- Runtime implementation assurance: **NOT CLAIMED**.
- Production storage/KMS/HSM compliance: **NOT CLAIMED**.

## 10. Phase 2 status

**Phase 2 remains blocked.** No Phase 2 work was started; no files were modified;
no commit or push occurred.

**REVISION 19 TWENTIETH INDEPENDENT ROLE B REVIEW COMPLETE — REJECT — PHASE 2 REMAINS BLOCKED.**
