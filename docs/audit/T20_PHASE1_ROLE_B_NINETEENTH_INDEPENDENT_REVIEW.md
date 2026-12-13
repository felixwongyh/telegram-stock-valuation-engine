# T20 PHASE 1 REVISION 18 — NINETEENTH INDEPENDENT ROLE B REVIEW

## Formal verdict

# REJECT — PHASE 2 REMAINS BLOCKED

Revision 18 resolves the C-12a canonical digest and preserves the 361/249
registry/matrix sets. The anchor protocol remains a blocking P1: epoch-transition
identity/authentication, exhaustive crash boundaries, exact restore procedures,
and permanent tx_id non-reuse are still not fully proven.

No production false-QUALIFIED path was demonstrated.

## 1. Baseline and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 18 SHA256 | `1b6fb45661e302414ca7a1e7dd7adf63d971e3f5b47d638c498496285ed36f07` |
| Rev18 readiness SHA256 | `fd5c15abe05143b3aed112a8d9d93dead00367e2e28ff7210a6c26617981987d` |
| Eighteenth review SHA256 | `f277a76fbb8678ac39dc7c27fb307edc261af0f038207c26e44fdb6f48f6f90d` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. C-12a reconstruction

C-12a canonical object: keys `k0` through `k255`, values `0` through `255`,
serialized with UTF-8-byte-sorted keys under Canonical JSON V1.

- Byte length: **2597**.
- Independently computed digest:
  `4091dcd86e5c7166cf838065b8fa0d055e891a937365f53780f689433a971a5b`.
- The prior `b88c05ad…` insertion-order digest is absent.
- §7.17 is an exact cross-reference; §7.20.1 is the sole normative vector;
  §7.20.3 contains the occurrence audit. No C-12a ellipsis remains.

C-12e/f empty containers and C-12c/d array boundaries remain reproducible;
C-12b is rejected at the member limit. **P1-01 PASS.**

## 3. O-01–O-14

§7.20.2 publishes exact hex, byte lengths, values, and accept/reject outcomes.
All six valid values and missing/null/empty/unknown/case/whitespace/non-string/
future cases are covered. Rejections use `COMMITTED_RESULT_INVALID`, no FQE, no
CAS mutation. **PASS.**

## 4. P2-01 — Legacy CAS codes

§7.24 inventories the historical occurrences; §7.8.3/§7.10.1 cells now read
`HISTORICAL_* / NOT_EMITTED`; §7.12.1/§7.21 prohibit emission and provide exact
replacements. No current path found that emits a legacy code. **PASS** for P2.

## 5. P1-02 — Anchor protocol

§7.23 defines fields, CAS tuple, epoch transition fields, fork evidence, timeout
operation identity, crash table, and restore table. Blocking gaps remain:

### 5.1 Epoch transition identity/authentication

`EpochTransition` lists fields but does not define:

- exact canonical serialization/digest coverage;
- exact `transition_id` derivation or uniqueness;
- signature/HMAC construction and verification;
- exact successful/failed CAS output schema;
- how the loser discovers the winner beyond “reread”;
- proof that sequence continuity holds across the transition.

Without these, two implementations can construct different transition identities
or accept different successors. **P1.**

### 5.2 Crash-boundary completeness

§7.23.5 has 17 rows, but it does not enumerate crash-before/during/after for every
operation in normal commit, epoch transition, restore, and compaction. Missing
examples include checkpoint creation/durability, local fsync failure, anchor
readback mismatch, concurrent epoch transition, and compaction interruption
ordering. **P1.**

### 5.3 Restore outcomes

§7.23.6 lists 18 cases, but several outcomes remain “suspend,” “reconstruct,” or
“quarantine” without an exact operation sequence, authoritative evidence, retry
identity, or release condition. The prompt requires one exact terminal or
continuation outcome per case. **P1.**

### 5.4 Permanent tx_id non-reuse

§7.23.6 states no new reservation without proven continuity, but does not prove
that every compaction/restore/fork/key-rotation path preserves the only evidence
of a used tx_id. The permanence invariant remains an assumption tied to external
anchor behavior, not a demonstrated contract invariant. **P1.**

## 6. Registry/matrix and regression

- Matrix rows: **361**; unique IDs: **361**.
- Registry codes: **249**; matrix codes: **249**.
- Missing/extra/duplicate: **0**.
- V1–V18, ID-1–ID-4, R13-01–R13-11, N157–N173 preserved.
- RFC 8032 TEST 1/TEST 2, application-envelope vectors, N35/N40, N38/N79, N48,
  N80, N93–N98, N114–N173, ComponentResult, `INVARIANT_PASS`, N58, EV-015/N45,
  stage-9 exact codes, and Signature continuation outcomes preserved. **PASS.**

## 7. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | Epoch transition identity/authentication/CAS output/sequence proof incomplete | §7.23.2 | Yes |
| P1-02 | P1 | Crash-boundary matrix not exhaustive for commit/epoch/restore/compaction | §7.23.5 | Yes |
| P1-03 | P1 | Restore/reconciliation outcomes use suspend/reconstruct/quarantine without exact procedure/release condition | §7.23.6 | Yes |
| P1-04 | P1 | Permanent tx_id non-reuse not proven across all recovery/compaction/fork paths | §7.23.6 | Yes |

## 8. Contract readiness

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL** (anchor protocol).
- Runtime implementation assurance: **NOT CLAIMED**.
- Production storage/KMS/HSM compliance: **NOT CLAIMED**.

## 9. Phase 2 status

**Phase 2 remains blocked.** No Phase 2 work was started; no files were modified;
no commit or push occurred.

**REVISION 18 NINETEENTH INDEPENDENT REVIEW — REJECT — PHASE 2 REMAINS BLOCKED.**
