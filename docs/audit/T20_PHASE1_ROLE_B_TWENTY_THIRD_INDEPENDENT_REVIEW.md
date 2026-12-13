# T20 PHASE 1 — TWENTY-THIRD INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# REJECT — PHASE 2 REMAINS BLOCKED

Revision 22 preserves C-12a, the epoch transition, O-vectors, and 361/249
equality. Three blocking P1 findings remain unresolved:

- P1-02: `CONFIRMED_NOT_ACCEPTED` is not a terminal/fenced rejection; a delayed
  request can still be accepted later.
- P1-03: anchor read/verify has no consistent snapshot or fencing; a stale signed
  record can select CLEAN after a newer record is published.
- P1-04: I1–I5 are stated, but the 24-operation matrix does not provide per-operation
  durable-write, crash-boundary, retry, and recovery proofs.

No production false-QUALIFIED path was demonstrated.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 22 SHA256 | `4426639cbe22fe3a2016e918bf2f4fee7d148bb7de64775a41530260cc59ece2` |
| Rev22 readiness SHA256 | `134c99bc8c0a70e08964bbe51a298d62319afa01a8eedcf445d3003f62debb84` |
| Revision 21 SHA256 | `6af7bdfe827a349cc82bb665b65170282cce5b670d533fed1c884aa25ed1363a` |
| Twenty-second review SHA256 | `f191e4e7ab8d23fec45c8bb5eed145ae187a91e2e32ab78b2b04c67f53747ca1` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. P1-02 — External request protocol: UNRESOLVED

§7.41 defines `CONFIRMED_NOT_ACCEPTED -> retry same idempotency key/request digest`,
but does not define a terminal rejection, request fencing, cancellation barrier, or
ordering guarantee proving that an earlier in-flight request cannot later be
accepted.

Reproducible counterexample:

1. Client transmits request R with identity X.
2. R is delayed before external processing.
3. Client times out.
4. Recovery queries and receives `CONFIRMED_NOT_ACCEPTED`.
5. Recovery retries X with the same key/digest.
6. Delayed R is subsequently processed by the external authority.

The contract does not prove that step 4 is terminal for R or that step 6 cannot
create a second logical operation. “Retry same key” is safe only if the external
authority enforces idempotency for the entire in-flight window; that is a
prerequisite, not a demonstrated property. `NOT_ACCEPTED` is not shown to mean
“cannot later be accepted.”

**P1-02 remains.**

## 3. P1-03 — Anchor/restore determinism: UNRESOLVED

§7.42 defines fields and a verification order (`Q1 read -> V1 verify -> W1 apply ->
R1 release`), but does not require a consistent snapshot, monotonic version check,
or fencing token across read/verify/apply. A newer anchor record can be published
between Q1 and R1.

Reproducible counterexample:

1. Q1 reads signed anchor record at sequence 10.
2. V1 verifies signature and continuity at sequence 10.
3. A newer record at sequence 11 is published.
4. R1 releases based on the sequence-10 record.
5. The release is now stale; a later transaction may conflict with sequence 11.

A valid signature alone is not freshness, and the contract does not define the
TOCTOU barrier that prevents stale CLEAN. Q1/V1/W1/R1 are also named without exact
inputs, durable results, retry identities, or acknowledgement-loss behavior.

**P1-03 remains.**

## 4. P1-04 — Identity transition proof: UNRESOLVED

§7.43 specifies normal commit I1–I5 and a 24-operation table, but the table gives
only one-line durable order/linearization entries. It does not provide, for every
operation, the required crash boundary, retry identity, recovery query, recovery
result, evidence-retention proof, and invariant-preservation argument. The induction
is asserted, not demonstrated over every failure/restore/compaction/fork/key
transition.

**P1-04 remains.**

## 5. Regression

- C-12a: 2597 bytes/digest `4091dcd8…` — PASS.
- Epoch transition `1395b522…` / `974bcca7…` — PASS.
- C-12b–C-12f, O-01–O-14, legacy CAS separation — PASS.
- 361 matrix rows / 361 unique IDs; 249 registry codes = 249 matrix codes — PASS.
- V1–V18, ID-1–ID-4, R13-01–R13-11, N157–N173, RFC 8032, application vectors,
  ComponentResult, `INVARIANT_PASS`, N58, EV-015/N45, stage-9, and Signature
  continuation — PASS.

## 6. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-02 | P1 | NOT_ACCEPTED is not terminal/fenced; delayed request can later be accepted | §7.41 | Yes |
| P1-03 | P1 | No read/verify/apply snapshot or fencing; stale signed anchor can select CLEAN | §7.42 | Yes |
| P1-04 | P1 | 24-operation matrix lacks per-operation crash/retry/recovery/retention proofs | §7.43 | Yes |

## 7. Cross-section consistency

§7.44 is consistent at the label level, but the unresolved NOT_ACCEPTED and anchor
TOCTOU predicates propagate into request, restore, and identity transitions. A
label-level mapping does not close those gaps.

## 8. Mathematical versus implementation evidence

- Mathematical invariant under fault model: **conditional, not fully proven**.
- Normative contract requirements: **partial**.
- Implementation/runtime/production evidence: **not established**.

## 9. Phase 2 status

**Phase 2 remains blocked.** No Phase 2 work was started; no files were modified;
no commit or push occurred.

**REVISION 22 — TWENTY-THIRD INDEPENDENT ROLE B REVIEW REJECTED — PHASE 2 REMAINS BLOCKED.**
