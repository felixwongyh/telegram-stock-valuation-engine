# T20 PHASE 1 REVISION 20 — TWENTY-FIRST INDEPENDENT ROLE B REVIEW

## Formal verdict

# REJECT — PHASE 2 REMAINS BLOCKED

Revision 20 preserves the accepted C-12a/epoch results and the 361/249 sets, but
the three remaining P1 findings are not fully closed:

- Crash matrix rows collapse materially different durable states into
  `local/unknown`.
- R6/R7/R16/R17/R18/R20 have multiple terminal outcomes (`CLEAN or …`), not one
  deterministic per-case result.
- Permanent tx_id non-reuse remains a conditional proof rather than a demonstrated
  invariant across every lifecycle path.

No production false-QUALIFIED path was demonstrated.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 20 SHA256 | `f0539aa87697c2e55cf17f37593001fc2b6d7456bbef2ba2893c37dc540a74d5` |
| Rev20 readiness SHA256 | `02cc5a7d85000ac6a6b357ecce97ad2e2f5c810978f423a6c35676d297a80648` |
| Twentieth review SHA256 | `5a364817a7e3165a788031934ccf2be4f61f138c33e9e145a68800b2aec08494` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. P1-01 — Accepted

Epoch transition identity/auth/CAS and C-12a remain accepted:

- `transition_id = 1395b5225f351f3ef3ee4913482919fc1f64e31da319ec4d664508e3907bfab3`
- `transition_digest = 974bcca7499497d8dd53e0b443cea60bec698721de8ea440e11574c347dbb5e1`
- C-12a: 2597 bytes; digest
  `4091dcd86e5c7166cf838065b8fa0d055e891a937365f53780f689433a971a5b`.

**PASS.**

## 3. P1-02 — Crash matrix not exhaustive

§7.32 has 26 rows, not 104 independently enumerated boundary rows. Several cells
combine materially different durable states:

- A3: `D = local/unknown`
- B1: `D = local/unknown`
- D1: `D = local/unknown`
- H1: `D = local/unknown`
- J1: `D = local/unknown`
- L2: `D = local/unknown`
- N1: `D = local/unknown`

“local/unknown” does not identify whether the external CAS committed, whether the
anchor version advanced, or whether the operation is committed/uncommitted/
indeterminate. A single row cannot support a deterministic recovery decision.
The 104-boundary claim is a multiplication, not an enumeration.

**P1 remains.**

## 4. P1-03 — Restore outcomes not single-valued

§7.33 contains multiple terminal outcomes:

- R6: `CLEAN or INCOMPLETE`
- R7: `CLEAN or INCOMPLETE`
- R16: `CLEAN or SUSPENDED`
- R17: `CLEAN or INCOMPLETE`
- R18: `CLEAN or QUARANTINED`
- R20: `CLEAN or SUSPENDED`
- R15: `winner CLEAN; loser verify`

A deterministic case must have one predicate and one terminal/release outcome.
The table does not specify the decision predicate that selects between the
alternatives, nor the exact durable operation/release proof for each branch.

**P1 remains.**

## 5. P1-04 — Permanent tx_id non-reuse

§7.34 states the invariant and fault model, but the proof remains conditional:

- no formal induction covering compaction interruption, stale backup, fork
  resolution, key rotation, and anchor unavailability;
- no counterexample analysis for all-local-ledger loss plus anchor loss;
- no exact proof that a watermark cannot advance without retained tombstones;
- no demonstrated non-overlap proof for a new namespace.

The impossibility boundary is stated, but the positive invariant is not proven
across every lifecycle path.

**P1 remains.**

## 6. Regression

- C-12a: 2597 bytes/digest `4091dcd8…` — PASS.
- C-12b–C-12f, O-01–O-14, legacy CAS separation — PASS.
- 361 matrix rows / 361 unique IDs; 249 registry codes = 249 matrix codes — PASS.
- V1–V18, ID-1–ID-4, R13-01–R13-11, N157–N173, RFC 8032 TEST 1/2,
  application-envelope vectors, ComponentResult, `INVARIANT_PASS`, N58,
  EV-015/N45, stage-9 codes, and Signature continuation — PASS.

## 7. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-02 | P1 | Crash matrix collapses local/unknown and does not enumerate 104 boundaries | §7.32 | Yes |
| P1-03 | P1 | Restore cases have multiple terminal outcomes without selection predicates | §7.33 | Yes |
| P1-04 | P1 | Permanent tx_id non-reuse remains conditional, not fully proven | §7.34 | Yes |

## 8. Adversarial scenarios

§7.35 lists all 20 scenarios, but scenarios 1–3 inherit the collapsed crash cells,
and scenarios 7–10/15–18 inherit the multi-outcome restore/identity gaps. They are
not independently closed by the table entries alone.

## 9. Contract readiness

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL**.
- Runtime implementation assurance: **NOT CLAIMED**.
- Production storage/KMS/HSM compliance: **NOT CLAIMED**.

## 10. Phase 2 status

**Phase 2 remains blocked.** No Phase 2 work was started; no files were modified;
no commit or push occurred.

**REVISION 20 TWENTY-FIRST INDEPENDENT ROLE B REVIEW COMPLETE — REJECT — PHASE 2 REMAINS BLOCKED.**
