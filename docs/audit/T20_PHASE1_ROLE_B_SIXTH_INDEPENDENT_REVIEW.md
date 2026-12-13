# T20 PHASE 1 REVISION 5 — SIXTH INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 5 materially resolves the fifth-review findings: N38 defaults to
`REFUSED`, N48 explicitly enables historical qualification, the conflict state
machine and V17/V18 vectors are present, duplicate-signer tests exist, and the
matrix is 266 unique rows with 160 registry codes and exact set equality.

A residual P0 cross-section contradiction remains: **N38’s code set includes
`HISTORICAL_REVOCATION_POLICY`, whose registry entry says `QUALIFIED`**, while
N38’s final status is `REFUSED`. A code whose registry semantics authorize
qualification must not appear in a refused row. This leaves the historical
revocation P0 partially unresolved and can confuse consumers.

Phase 2 remains blocked until this and the P1 conditions below are resolved and
independently re-reviewed.

## 1. Verified baseline

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 5 SHA256 | `690fa5d6e23f679ceb861e2e336fbd6790c85bba8cd88d4626c3f9d9b7cac5c1` |
| Rev5 readiness SHA256 | `c48aa01104b3fc32fe41f7ec49cd1c2a97e019b3ee48d56a4a12809a340b6c22` |
| Revision 4 SHA256 | `80ed8f2294072eaceaa54f25f59b611b357bf7f87eacf687d06a42f827d4a857` |
| Fifth Role B review SHA256 | `f4a5063952b5ed7bf2acde063d2d1bac55ba3b35add5cdfd7258182618f694e8` |

No source, test, runtime gate, Revision 5, or prior artifact was modified during
this review.

## 2. Methodology

- Read the actual Revision 5 contract and matrix.
- Reconstructed fourth/fifth-review requirements independently.
- Compared exact registry and matrix code sets.
- Recalculated V1–V18, including V17/V18.
- Checked historical revocation, root/snapshot lifecycle, warning aggregation,
  EV-015, and matrix preservation.
- Distinguished contract text from production enforcement.

## 3. Fourth/fifth finding closure

| Finding | Rev5 evidence | Status |
|---|---|---|
| P0-01 historical revocation | N38 REFUSED; N48 enabled; N72–N77 | **PARTIALLY RESOLVED** — N38 includes a QUALIFIED code |
| P1-01 conflicting snapshots | §7.3.2; N49–N54 | RESOLVED in contract |
| P1-02 root schemas | §7.3.3; N65–N71 | **PARTIALLY RESOLVED** — field-level types/nullability/canonical incomplete |
| P1-03 duplicate signer | N55/N78 | RESOLVED |
| P1-04 per-code semantics | §7.3.4; registry | **PARTIALLY RESOLVED** — `HISTORICAL_REVOCATION_POLICY` contradicts N38 |
| P1-05 warning algorithm | §7.3.5; N56–N61 | RESOLVED |
| P1-06 V17/V18 | §7.3.6; N62–N64 | RESOLVED; hashes match |
| P1-07 EV-015 amendment | §7.3.7; N45 | RESOLVED |

## 4. Historical revocation audit

- Default `ALLOW_HISTORICAL_AFTER_REVOCATION=false`: N38 final `REFUSED` —
  correct.
- Explicit enabled: N48 `QUALIFIED` with `HISTORICAL_POLICY_ENABLED` — correct.
- Missing policy N72, conflicting signals N73, revocation before issuance N74,
  compromise before verification/issuance N75/N76, revocation after issuance
  default N77 — all `REFUSED`.
- **P0 residual:** N38 code set is
  `HISTORICAL_POLICY_DISABLED/HISTORICAL_REVOCATION_POLICY`. The registry says
  `HISTORICAL_REVOCATION_POLICY` is CONTROL/INFO/`QUALIFIED`; N38 is
  `REFUSED`. This is a direct cross-section contradiction and a potential
  consumer-level false qualification signal.
- Fix: remove `HISTORICAL_REVOCATION_POLICY` from N38 or change its registry
  effect to `REFUSED` under default policy; add a test asserting every code in a
  row has the same final-effect class as the row.

## 5. Registry exact-set audit

- Matrix rows: **266**; unique IDs: **266**.
- Registry codes: **160**; matrix codes: **160**.
- Missing/extra/duplicate: **none**.
- All 20 original WARN rows remain; no wildcard-only rows.
- **P1:** `HISTORICAL_REVOCATION_POLICY` is a CONTROL/INFO/QUALIFIED code used
  in a REFUSED row; control-code semantics are not fully consistent with the
  matrix.
- New Revision 5 codes are present and mostly deterministic; root/conflict/
  warning codes are registered.

## 6. Warning aggregation audit

- §7.3.5 defines event schema, dedup identity, ordering, mapping, expected/
  observed sets, and N35/N40 inputs.
- N56–N60 negative tests and N61 positive test are present.
- **P1:** N35/N40 are still control rows; the contract does not provide an
  explicit test assertion listing expected/observed codes for those rows, only
  the algorithm. Add exact N35/N40 expected sets.

## 7. Root and snapshot lifecycle audit

- `NO_CONFLICT → QUARANTINED → RESOLVED` state machine, resolution payload,
  sequence, signatures, restart, stale/replay behavior are present.
- Duplicate signer N55/N78; root transition outcomes N65–N71.
- **P1:** `TrustAnchorManifest`/`RootTransition` fields are listed but lack
  complete field-level type/required/nullability/canonical validation; recovery/
  compromise/emergency schemas are prose rather than closed schemas.
- **P1:** no dedicated test for a third conflicting snapshot arriving during
  resolution; §7.3.2 states it remains quarantined but no matrix row proves it.

## 8. Canonicalization audit

- V1–V16 preserved; V17/V18 recomputed:
  - V17 `uve:context:v4`: `e3ae17b0…` matches.
  - V18 `uve:registry:v4`: `bef72efe…` matches.
- Cross-domain rejection N64 present.
- **PASS**.

## 9. EV and EV-015 audit

- EV schemas, formula, signs, FX, units, Decimal, tolerance/materiality, and
  EV-015/N45 are present.
- EV-015 amendment is explicit in §7.3.7.
- **PASS**, with P2 note that `ComponentResult.status` remains an open string.

## 10. Matrix preservation

- Original 188 IDs: preserved.
- Revision 3 24 IDs: preserved.
- Revision 4 23 IDs: preserved.
- Revision 5 31 IDs: present.
- Total **266**, unique **266**, no duplicates, no two-valued final statuses,
  every row has purpose/codes/nullability/FQE/consumer/section.
- **P1:** N38 semantic code-set contradiction (see §4).
- **P2:** N38 outcome changed from Rev4 `QUALIFIED` to `REFUSED`; this is the
  required P0 remediation but should be explicitly recorded as an amendment
  (currently only implied by the new row/section).

## 11. Cross-section consistency

- Registry/matrix exact sets: PASS.
- V1–V18: PASS.
- EV/EV-015: PASS.
- Historical revocation: **FAIL** (N38 includes QUALIFIED code).
- Root schemas/conflict: **PARTIAL** (P1).
- Warning N35/N40: **PARTIAL** (P1).

## 12. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P0-01 | P0 | N38 REFUSED row includes `HISTORICAL_REVOCATION_POLICY` whose registry effect is QUALIFIED | N38; registry row 132 | Yes |
| P1-01 | P1 | Root manifest/transition/recovery/compromise schemas lack complete field-level types/nullability/canonical validation | §7.3.3 | Yes until exact |
| P1-02 | P1 | No dedicated third-conflict-during-resolution test | §7.3.2; N49–N54 | Conditional |
| P1-03 | P1 | N35/N40 lack exact expected/observed warning-set assertions | §7.3.5; N35/N40 | Conditional |
| P2-01 | P2 | `ComponentResult.status` is an open string | §5.4.3 | No |
| P2-02 | P2 | N38 outcome change from Rev4 should be explicitly recorded as an amendment | N38 | No |

## 13. Limitations

- Documentation-only review; no runtime enforcement executed.
- KMS/HSM/registry/replay-store implementation and calibration artifacts are not
  executed.
- This review does not authorize Phase 2.

## 14. Required conditions before Phase 2 can be reconsidered

1. Remove `HISTORICAL_REVOCATION_POLICY` from N38 or change its registry effect
   to `REFUSED`; add a consistency test that every code in a row matches the
   row’s final-effect class.
2. Complete root schema field-level types/nullability/canonical validation for
   manifest, transition, recovery, compromise, and emergency revocation.
3. Add a test for a third conflicting snapshot during resolution.
4. Add exact N35/N40 expected/observed warning-set assertions.
5. Explicitly record the N38 amendment in the readiness/contract amendment log.
6. Independent re-review of the amended contract.

## 15. Formal verdict

**ACCEPT WITH CONDITIONS.** Phase 2 remains blocked until P0-01 and the material
P1 conditions are resolved and independently re-reviewed.

**T20 PHASE 1 REVISION 5 — SIXTH INDEPENDENT ROLE B REVIEW COMPLETE**
