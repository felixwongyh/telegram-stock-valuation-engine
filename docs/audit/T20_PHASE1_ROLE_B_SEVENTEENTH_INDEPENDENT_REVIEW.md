# T20 PHASE 1 REVISION 16 — SEVENTEENTH INDEPENDENT ROLE B REVIEW

## Formal verdict

# REJECT — PHASE 2 REMAINS BLOCKED

Revision 16 adds exact vectors, an enum, and an anchor section, but blocking P1
defects remain:

- C-12 boundary vectors use ellipses/“same with” rather than exact bytes.
- Deprecated aggregate CAS codes still appear as terminal outcomes in the
  historical CAS tables.
- The external anchor protocol does not define exact concurrent-writer, epoch,
  compare-and-swap, timeout, fork, or restore-reconciliation semantics.

No production false-QUALIFIED path was demonstrated, but the anchor/recovery
contract is not independently implementable and the vector suite is not complete.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 16 SHA256 | `b7ae34ef3e35112b8125eff0c9f10da1630f2c6a0efaa7604c26f9d8c70d48f8` |
| Rev16 readiness SHA256 | `83ac9f86f9027f3b653e20f5732a113495a80daaa8c0fad2c0445f8a113b0151` |
| Sixteenth review SHA256 | `702d21c7c2f54c67eb706995b4f3ea6e3a378958127bcea4af2add7033938548` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. Matrix/registry verification

| Check | Result |
|---|---|
| Matrix rows | **361** |
| Unique IDs | **361** |
| Registry codes | **249** |
| Matrix codes | **249** |
| Missing/extra/duplicate | **0** |
| N173 | present |
| V1–V18 | **18** |
| Historical 360 rows preserved | PASS |

## 3. P1-01 — Canonical vectors

C-01–C-11 are largely reproducible, including C-09’s 1,048,576-byte boundary.
C-12 is not:

- C-12a says `{` + 256 members `"k0":0,...` + `}` — the ellipsis omits exact
  member names/values/order.
- C-12b says “same with 257 members” — no exact bytes.
- C-12c says `[` + 1024 zeros + `]` — reproducible.
- C-12d says “same with 1025 zeros” — reproducible by formula but not published
  as exact bytes.

The published digest `b88c05ad…` for C-12a cannot be independently derived without
the omitted member set. This is a blocking P1 under the exact-vector requirement.

## 4. P1-02 — Deprecated CAS codes remain terminal in old tables

§7.12.1 states `CAS_STALE_CONCURRENT`, `CAS_REPLAY`, and `CAS_STORE_PARTIAL` are
deprecated/non-emittable. However, §7.8.3/§7.10.1 still display them with
`REFUSED` terminal statuses and mappings such as
`CAS_STALE_CONCURRENT/REFUSED`. A reader can emit a deprecated code from a
normative-looking table. This is a blocking cross-section contradiction.

## 5. P1-03 — External anchor protocol

§7.19 defines a schema, HMAC example, trust boundary, ordering, and a partial crash
matrix. It still does not define:

- exact anchor append compare-and-swap/sequence-collision semantics;
- concurrent anchor writers and stale-writer behavior;
- epoch transition rules;
- timeout/unknown-remote-outcome authoritative read/retry algorithm;
- fork detection and conflicting-region reconciliation;
- exact restore/recovery outcome for every scenario listed;
- how the anchor is proven outside the rollback domain beyond a prose requirement.

The crash table has only eight rows and does not cover every boundary in §7.19.3
(e.g., ledger fsync failure, anchor authentication failure, anchor readback
mismatch, concurrent append, epoch rollover). The protocol is not independently
implementable and is a blocking P1.

## 6. P1-02/P2 — Enum vectors

§7.18 enumerates six values and rejection classes. It does not publish exact O-01–
O-10 serialized inputs/bytes; the vectors are names/prose. This is a P2
completeness issue, not a P1 by itself.

## 7. Regression and preservation

V1–V18, ID-1–ID-4, R13-01–R13-11, N157–N173, RFC 8032 TEST 1/TEST 2,
application-envelope vectors, N35/N40, N38/N79, N48, N80, N93–N98, N114–N173,
ComponentResult, `INVARIANT_PASS`, N58, EV-015/N45, stage-9 codes, and Signature
continuation outcomes remain preserved. **PASS**.

## 8. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | C-12a/b use ellipses/“same with”; exact bytes/digest not reproducible | §7.17 | Yes |
| P1-02 | P1 | Deprecated CAS codes remain terminal in historical tables | §7.8.3/§7.10.1 | Yes |
| P1-03 | P1 | Anchor concurrent-writer/epoch/CAS/timeout/fork/restore semantics incomplete | §7.19 | Yes |
| P2-01 | P2 | O-01–O-10 enum vectors are prose-only | §7.18 | No |

## 9. Contract readiness

- Contract completeness: **FAIL** for the blocking items above.
- Independent implementation reproducibility: **FAIL** for C-12 and anchor recovery.
- Runtime implementation assurance: **NOT CLAIMED**.
- Production storage/KMS/HSM compliance: **NOT CLAIMED**.

## 10. Phase 2 status

**Phase 2 remains blocked.** No Phase 2 work was started; no files were modified;
no commit or push occurred.

**REVISION 16 SEVENTEENTH INDEPENDENT REVIEW — REJECT — PHASE 2 REMAINS BLOCKED.**
