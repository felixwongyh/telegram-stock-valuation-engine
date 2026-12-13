# T20 PHASE 1 — TWENTY-SECOND INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# REJECT — PHASE 2 REMAINS BLOCKED

Revision 21 preserves C-12a, the epoch transition, O-vectors, and 361/249
equality. Three blocking P1 findings remain:

- The a/b/c crash rows are split by labels, but the predicate distinguishing
  “external not submitted” from “external outcome unknown” is not observable from
  the specified local evidence.
- The paired restore cases have single terminal labels, but the predicate source,
  exact durable operations, and release proof remain underspecified.
- The identity proof matrix asserts preservation but does not specify durable write
  ordering/retry for every transition, so the induction is not independently
  reproducible.

No production false-QUALIFIED path was demonstrated.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 21 SHA256 | `6af7bdfe827a349cc82bb665b65170282cce5b670d533fed1c884aa25ed1363a` |
| Rev21 readiness SHA256 | `f7aea1a3538d92b8c2a9dee3069c585a15b3c5be31ca5b4a0e9027ab8fa70a2e` |
| Twenty-first review SHA256 | `d1a905bf367e54c2d52e5237daee46a4fa07b5080ff5146c6e55d78540746a4f` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. P1-02 — Crash-boundary split

§7.36 and §7.32 split A3/B1/D1/H1/J1/L2/N1 into a/b/c rows. The split removes
`local/unknown`, but the predicates are not observable:

- `a` says “external not submitted” while local state is only `local`.
- `b` says “external outcome unknown” with the same local state.
- `c` says “external CAS accepted” with the same local state.

Nothing in the local durable record distinguishes whether a request was never
submitted, submitted but not processed, or accepted with a lost acknowledgement.
A crash after request transmission but before external processing is not
distinguishable from `a`; therefore `a` can silently treat an indeterminate
external write as “not submitted.” The table also does not define an acknowledgement
state or an authoritative negative-proof mechanism.

**P1 remains.**

## 3. P1-03 — Restore determinism

§7.37 splits R6/R7/R16/R17/R18/R20 into single-terminal rows. However:

- “anchor has authenticated record” / “anchor lacks record” is not tied to exact
  read, authentication, continuity, or freshness operations.
- R6a/R7a say “reconstruct” without durable result after each step, retry
  behavior, or exact release proof.
- R16a/R16b and R17a/R17b use “anchor commitment”/“evidence covers gap” without a
  machine-decidable source or version rule.
- R18a/R18b distinguish “anchor auth valid” vs “invalid/conflicting” without an
  exact verification procedure.
- R20a/R20b distinguish “trusted key available” without a key-verification
  sequence or durable state.

Single labels do not make a case deterministic when the predicate source and
operations are undefined.

**P1 remains.**

## 4. P1-04 — Permanent identity non-reuse

§7.38 enumerates states and a 24-operation matrix, but it does not specify for each
operation the exact durable write ordering, external coordination, crash boundary,
retry identity, or recovery transition. The invariant is asserted through examples
rather than proven over every state transition.

Critical cases such as “watermark advanced but tombstone missing” and “all local
identity evidence lost” are stated as impossible/blocked, but the proof does not
show that no permitted transition can create the state or erase the only evidence.

**P1 remains.**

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
| P1-02 | P1 | a/b/c crash predicates are not observable from local evidence; “not submitted” lacks negative proof | §7.32/§7.36 | Yes |
| P1-03 | P1 | Paired restore cases lack exact predicate sources, durable operations, and release proofs | §7.37 | Yes |
| P1-04 | P1 | Identity transition proof lacks durable-write/retry ordering for every operation | §7.38 | Yes |

## 7. Cross-section and scenarios

§7.39/§7.40 are internally consistent at the label level, but the unresolved
predicates above propagate into scenarios 1–3 and 7–12. Listing a scenario does
not close the missing evidence.

## 8. Mathematical versus implementation evidence

- Mathematical invariant under fault model: **conditional, not fully proven**.
- Normative contract requirements: **partial**.
- Implementation/runtime/production evidence: **not established**.

## 9. Phase 2 status

**Phase 2 remains blocked.** No Phase 2 work was started; no files were modified;
no commit or push occurred.

**REVISION 21 — TWENTY-SECOND INDEPENDENT ROLE B REVIEW REJECTED — PHASE 2 REMAINS BLOCKED.**
