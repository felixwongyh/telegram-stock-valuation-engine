# T20 PHASE 1 REVISION 4 — FIFTH INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 4 is materially stronger than Revision 3. The registry and matrix exact
sets match, all 16 canonicalization vectors recompute correctly, the 235-row ID
set is preserved, and the EV/root/test remediation is substantially present.

It is not yet acceptable without conditions. The remaining issues are:

1. **P0 — Historical-revocation policy contradiction.** The contract states
   `ALLOW_HISTORICAL_AFTER_REVOCATION=false` by default, but test
   `T20-R4-N38` expects `QUALIFIED` with `HISTORICAL_REVOCATION_POLICY`. The test
   setup does not state that the policy is enabled. Under the stated default,
   the expected result should be `REFUSED`, not `QUALIFIED`. This can produce a
   false qualified historical result.
2. **P1 — Root conflict resolution is non-deterministic.** Conflicting signed
   snapshots are rejected “until root/owner resolution,” but no deterministic
   resolution transition/outcome is defined. The contract requires a single
   outcome, not an implementation/owner policy choice.
3. **P1 — Root replacement/recovery/compromise/trust-anchor-loss schemas are
   incomplete.** `RootAuthorization` is defined, but `TrustAnchorManifest`,
   `RootTransition`, recovery/compromise/emergency-revocation payloads and their
   exact acceptance outcomes are prose-only.
4. **P1 — Registry per-code semantics are incomplete.** The registry table
   provides code/category/severity/trigger/evidence/final/FQE/nullability/tests,
   but per-code consumer behavior, combinations, precedence, and normative
   section are inherited from §2.0 rather than stated per code; several control
   codes use generic triggers (“condition defined by normative section/test
   rows”), which is not a deterministic trigger predicate.
5. **P1 — Warning coverage mechanism is under-specified.** `WARN-ALL` is replaced
   by control rows `T20-R4-N35/N40`, but the contract does not define the exact
   enumeration/assertion algorithm that proves every warning registry entry is
   covered and none is dropped.
6. **P1 — Missing registry/context canonicalization vectors.** V5 covers only the
   FQE domain. There are no conformance vectors for `uve:context:v4` or
   `uve:registry:v4`, so independent implementations cannot verify all signature
   domains byte-for-byte.
7. **P1 — Original EV-015 gate scope changed.** `T20-R2-EV-015` is preserved by ID
   but its gate scope changed from the Revision 3 `ENTERPRISE` row to
   `PER_SHARE`. The change is directionally correct but is not explicitly
   documented as an intentional semantic amendment in the matrix/readiness
   report.

**Phase 2 remains blocked until these conditions are resolved and independently
re-reviewed.**

## 1. Verified baseline

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 4 SHA256 | `80ed8f2294072eaceaa54f25f59b611b357bf7f87eacf687d06a42f827d4a857` |
| Rev4 readiness SHA256 | `9edb0ccbe329b24f4f2e04ee263b667a3f3e0db04aa92b8b0a9aeb84461e9309` |
| Revision 3 SHA256 | `b6b9fb670ade87ddeae2f23aa1af28d76303a1dae7a43d10634aabc58495a4e2` |
| Fourth Role B review SHA256 | `89c08149e8bd424ce4be1b1270e90c88b4e18a3dbbea3a99d38c68f226b96a63` |

No source, test, runtime gate, prior contract, or prior review was modified during
this audit.

## 2. Methodology

- Read the actual Revision 4 contract, not the readiness report.
- Compared Revision 4 against the fourth Role B review and Revision 3.
- Parsed all 235 matrix rows and all registry entries independently.
- Reconstructed the exact registry/matrix code sets.
- Recomputed all 16 canonicalization vectors.
- Checked root/revocation timelines, EV arithmetic, matrix preservation, and
  cross-section consistency.
- Distinguished documented rules from implemented/enforced rules.

## 3. Prior finding-by-finding closure audit

| Finding | Rev4 evidence | Status |
|---|---|---|
| P0-01 complete registry | §2, 129 registry codes, 129 matrix codes, N35/N40 | **PARTIALLY RESOLVED** — exact set passes; per-code semantics/coverage mechanism incomplete |
| P0-02 canonical JSON | §3, V1–V16 | **RESOLVED for FQE vectors**; context/registry domain vectors absent |
| P0-03 root/registry lifecycle | §4, N25–N28/N33/N38/N47 | **PARTIALLY RESOLVED** — conflict resolution and root transition schemas incomplete |
| P0-04 EV verifier | §5, EV-015/N45, N31/N32/N41–N43 | **RESOLVED** — schemas, formula, arithmetic, EV-015 single outcome |
| P1-X1 builder schemas | §6.1, N29/N30 | **RESOLVED** |
| P1-X2 historical revocation | §4.3/§6, N38 | **PARTIALLY RESOLVED** — P0 policy contradiction |
| P1-E1..E4 EV details | §5, N31/N32/N41–N43/N45 | **RESOLVED** |
| P1-F1..F3 calibration | §5.4/§6.1, N39/N47 | **RESOLVED** (artifact binding/rollback) |
| P1-L1..L3 legacy/API | §2/§7, N12–N15 | **RESOLVED** |
| Missing adversarial cases | N25–N47 | **RESOLVED** for required minimum scenarios |

## 4. P0-01 registry exact-set results

Independent parse:

- Matrix rows: **235**; unique IDs: **235**.
- Matrix codes: **129**; registry codes: **129**.
- `matrix not registry`: **[]**.
- `registry not matrix`: **[]**.
- Duplicate registry rows: **0**.
- All 20 WARN rows are present and their codes are registered.
- No wildcard-only code definitions were found; all entries are individual code
  rows.

Exact-set result: **PASS**. Semantic completeness: **PARTIAL** (P1-04/P1-05).

## 5. P0-02 canonicalization vector results

All accepted vector hashes independently recomputed and matched:

| Vector | Result |
|---|---|
| V1 | SHA256 matches `ecf9e98e…` |
| V2 | SHA256 matches `d07ccfe7…` |
| V3 | SHA256 matches `ff73e868…` |
| V4 | SHA256 matches `87ce6748…` |
| V5 | domain-separated SHA256 matches `3ba1927c…` |
| V6 | rejection code correct |
| V7 | NFC canonical hash matches `4b2d55d5…` |
| V8 | key-order hash matches `ecf9e98e…` |
| V9 | null hash matches `d091f9c8…`; missing `{}` distinct |
| V10 | scale-2 hash matches `dee0c927…` |
| V11 | negative-zero hash matches `8a851cd3…` |
| V12 | exponent rejection correct |
| V13 | duplicate-key rejection correct |
| V14 | UTC timestamp hash matches `30ec671d…` |
| V15 | alternate-encoding rejection correct |
| V16 | unsupported-precision rejection correct |

All 16 vectors are internally consistent. **P1-06:** only FQE-domain framing is
vectorized; context/registry domain vectors are absent.

## 6. P0-03 lifecycle and adversarial timeline results

| Timeline/event | Result | Finding |
|---|---|---|
| Valid 2-of-3 root signatures | accepted | PASS |
| One root signature | `ROOT_THRESHOLD_FAILURE` | PASS (N27) |
| Duplicate signer identity | contract says reject; no dedicated test | P1-03 |
| Root-key substitution | `ROOT_KEY_SUBSTITUTION` | PASS (N25) |
| Conflicting valid snapshots | `REGISTRY_CONFLICT`; resolution undefined | P1-01 |
| Stale/expired snapshot | `REGISTRY_ROLLBACK` | PASS (N16) |
| Restart replay | `REPLAY_AFTER_RESTART` | PASS (N28) |
| Revoked after issuance, verified later | `HISTORICAL_VALID`/`KEY_REVOKED`; policy conflict | **P0-01** |
| Compromised key | `KEY_COMPROMISED` | PASS (N17) |
| Concurrent issuance/revocation | `CONCURRENT_ISSUANCE_REVOCATION` | PASS (N33) |
| Unavailable trust anchor | `TRUST_ANCHOR_UNAVAILABLE` | PASS (N18) |
| Corrupt snapshot signature | `REGISTRY_SIGNATURE_INVALID` | PASS (N19) |

## 7. P0-04 EV schema and arithmetic results

- `ComponentEvidence`, `EnterpriseValueEvidence`, `ComponentResult` field tables
  are present; closed enums and nullability rules are specified.
- Formula and signs are consistent.
- FX direction: target currency per component currency; multiply; tested by N41.
- Unit conversion: minor/major; N32.
- Decimal scale/rounding: specified; tolerance/materiality bound to calibration
  artifacts.
- Arithmetic examples independently checked:
  - Base: 1000 + 100 + 200 + 50 − 150 = **1200**.
  - Sign error: **1000**, rejected.
  - FX: 100 × 1.10 = **110**; inverted 0.909 = **90.9**, rejected.
  - Unit mismatch: 1000 minor = **10.00** major; rejected if declared major.
  - Duplicate debt: **1250** vs 1200, rejected.
  - Tolerance: 12/1200 = 0.01 pass; 12.01/1200 = 0.0100083 fail.
- `T20-R2-EV-015` has one final status `QUALIFIED` per-share, gate
  `PASS/INFO/PER_SHARE`, code `EV_VERIFIED_PPS`; enterprise-only branch N45 is
  `REFUSED`. **PASS**, with P1-07 documentation note.

## 8. Additional findings

| Finding | Result |
|---|---|
| Builder scope/entity/data-source closure | PASS (§6.1) |
| Historical revocation | **P0-01 contradiction** |
| Root substitution/threshold failure | PASS (N25/N27), duplicate signer test missing (P1-03) |
| Restart replay | PASS (N28) |
| Altered entity/data source | PASS (N29/N30) |
| Concurrent issuance/revocation | PASS (N33) |
| Calibration artifact binding/approval/rollback | PASS (N39/N47) |
| Legacy/migration codes | PASS (registry; N12–N15) |
| Shared verifier API | PASS (§7) |
| Gate-results binding | PASS (§3.1/N46) |

## 9. Exact matrix preservation

- Original 188 IDs: **all present**.
- Revision 3 24 IDs: **all present**.
- Revision 4 additions: **23 unique** (`T20-R4-N25..N47`).
- Total: **235 rows**; **235 unique IDs**; no duplicates.
- Every row has one final status, exact codes, nullability, FQE permission,
  consumer result, section, and purpose.
- **P1-07:** `T20-R2-EV-015` was semantically amended (gate scope changed from
  ENTERPRISE to PER_SHARE) without an explicit amendment note.
- **P1-06:** N38/N40 setups are too terse to prove their claimed policy/coverage
  behavior independently.

## 10. Cross-section consistency

- Registry/matrix exact sets: PASS.
- Canonical hashes and vector text: PASS.
- Root/revocation policy: **CONTRADICTION** (P0-01).
- Root conflict resolution: **NON-DETERMINISTIC** (P1-01).
- EV-015 registry/matrix/FQE: PASS.
- Calibration artifact/matrix: PASS.
- Warning coverage mechanism: **UNDER-SPECIFIED** (P1-05).

## 11. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P0-01 | P0 | Historical-revocation policy contradiction | §6 default false vs N38 QUALIFIED | Yes |
| P1-01 | P1 | Conflicting snapshots resolved by undefined root/owner policy | §4.2; N26 | Yes until deterministic |
| P1-02 | P1 | Root replacement/recovery/compromise/trust-anchor-loss schemas prose-only | §4.1; N24/N27 | Yes until exact schemas |
| P1-03 | P1 | Duplicate signer identity has no dedicated test | §4.1.1; N27 | Conditional |
| P1-04 | P1 | Registry per-code consumer/combinations/section incomplete; generic control triggers | §2 registry; §2.0 | Conditional |
| P1-05 | P1 | Warning coverage N35/N40 mechanism not defined | §2.1; N35/N40 | Conditional |
| P1-06 | P1 | No context/registry canonicalization vectors | §3.2; V1–V16 | Conditional |
| P1-07 | P1 | EV-015 original ID gate scope changed without explicit amendment note | matrix EV-015; Rev3 | Conditional |
| P2-01 | P2 | `ComponentResult.status` is an open string | §5.4.3 | No |
| P2-02 | P2 | Some control-code registry triggers are test-outcome controls | §2 registry | No |

## 12. Limitations

- This is a documentation-only review; no runtime enforcement was executed.
- The contract describes controls; implementation assurance is not claimed.
- Calibration values/approval artifacts are not populated; only the mechanism is
  reviewed.
- KMS/HSM/registry/replay-store operational behavior is not executed.

## 13. Required conditions before Phase 2 can be reconsidered

1. Resolve P0-01: either set N38 to `REFUSED` under the default policy or state
   `ALLOW_HISTORICAL_AFTER_REVOCATION=true` in N38 setup and reconcile the
   contract default. Historical validity and current authorization must be
   unambiguous.
2. Define deterministic conflicting-snapshot resolution (no “root/owner
   resolution” policy choice) and tests.
3. Define exact `TrustAnchorManifest`, `RootTransition`, recovery/compromise/
   emergency-revocation schemas and outcomes; add duplicate-signer test.
4. Complete per-code registry semantics or explicitly bind every code to §2.0
   category semantics and a normative section; remove generic trigger text for
   non-control codes.
5. Define the exact warning coverage enumeration/assertion mechanism and N40
   inputs.
6. Add context/registry domain canonicalization vectors (V17/V18).
7. Document the intentional `T20-R2-EV-015` gate-scope amendment.

## 14. Formal verdict

**ACCEPT WITH CONDITIONS.** Phase 2 remains blocked until P0-01 and the material
P1 conditions above are resolved and independently re-reviewed.

**T20 PHASE 1 REVISION 4 — FIFTH INDEPENDENT ROLE B REVIEW COMPLETE**
