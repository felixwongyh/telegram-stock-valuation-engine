# T20 PHASE 1 REVISION 2 — THIRD INDEPENDENT ROLE B REVIEW

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 BLOCKED UNTIL CONDITIONS RESOLVED

Revision 2 is a substantial improvement and the architecture is fundamentally
sound. It resolves the main structural defects of Revision 1: authenticated final
results, authenticated evidence context, a complete EV component model, a
single-severity warning registry, a complete gate mapping, 11-sector coverage,
and a large test matrix.

It is not yet safe to implement without conditions. The remaining material gaps
are concentrated in:

1. **Trust-anchor/bootstrap for the Ed25519 key and builder registries** — a
   signature is only as trustworthy as the registry that supplies the public key;
   the registry itself is not authenticated or bootstrapped.
2. **Canonicalization version is outside the signed payload** — an attacker can
   alter the envelope’s `canonicalization_version` without invalidating the
   signature.
3. **EV source/verifier types are incomplete** — `TargetEvBasis`/`EVSource` are
   not defined as enums, and `EnterpriseValueBridgeVerifier` has no API,
   algorithm, tolerance, or component-state/value consistency contract.
4. **Test expectations remain non-deterministic in several places** — e.g.
   `CG-012`, `STATE-003/007`, `FIN-020`, `WARN-005/014/015`, `HARNESS-001/002`,
   `FS-001..005`, and several path/industry tests do not specify exactly one final
   status/codes/nullability.
5. **Missing adversarial coverage** — key rotation during an active context,
   revoked-but-historically-valid keys, cross-worker nonce collision, context
   valid but request mismatch, canonicalization-version alteration, EV
   state/value mismatch, FX provenance mismatch, optional+required gate
   combination, warning escalation followed by PASS, partial serialization, and
   unknown future enum values.

These are material contract/testability conditions, not a fundamental
architectural failure. The verdict is therefore **ACCEPT WITH CONDITIONS**, not
ACCEPT.

**Phase 2 implementation remains blocked until the conditions below are resolved
and independently re-reviewed. A passing verdict does not authorize Phase 2;
explicit project-owner approval remains mandatory.**

## 1. Baseline and repository integrity

| Item | Value |
|---|---|
| Current branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 2 | `docs/audit/T20_PHASE1_QUALIFICATION_CONTRACT_REV2.md` (1,102 lines) |
| Revision 2 SHA256 | `67ca8bb13d66cb7b79c843ba79baed963dca328badfbfc7648acdceb015cc59c` |
| Original contract SHA256 | `bfedbc4db527f7f9025206d3ed229cfb872431fca56a6f4c0fc20b9590427806` |
| First Role B review SHA256 | `f1dc95b56e84f85bd15072a80b3e184011f8435414ed31eb8208b2ce0de18e74` |
| Revision 1 SHA256 | `b0d095cb2998d2ce398c12ddcbbde9786333b606680538b93dd2297558f307df` |
| Second Role B review SHA256 | `dcce70700e1affbab3cec7d1b7be4276cdf9699acd8838c1d9e853a5f97b82cc` |
| T20 Phase 0 SHA256 | `1e9a45a7d76e28303fb5e75ed3d40a2a84e1bac0b742c5535dfad743323eb573` |
| T19 artifacts | 19 files preserved |
| Source/test/prior-contract modifications | none detected |

All prior artifacts are preserved. No production source, test, qualification gate,
or previous contract/review was modified.

## 2. Review methodology

- Independently reconstructed the trust boundaries from the normative sections,
  not the self-audit.
- For every second-review finding: located the Rev2 rule, the associated tests,
  and any residual bypass.
- Constructed adversarial counterexamples for signatures, context, EV, gate
  aggregation, and serialization.
- Audited all 188 test IDs by group and by exception; every ID was enumerated.
- Classified each finding as resolved, partially resolved, unresolved, or newly
  introduced; separated verified defects from implementation risks, empirical
  calibration, and source-level verification.

## 3. Second-review finding traceability

| Second-review finding | Rev2 resolution | Residual issue | Status |
|---|---|---|---|
| P0-1 FQE enforcement | Ed25519 envelope, issuer/key registry, verification, replay, legacy rejection (§3) | Registry trust-anchor/bootstrap; canonicalization version outside signed payload; cross-worker replay | **PARTIALLY RESOLVED** |
| P0-2 Context trust | Signed builder context, builder/key registry, hashes, snapshot MAC, replay (§4) | Registry trust-anchor/bootstrap; context canonicalization version; builder authorization scope; cross-process evidence binding | **PARTIALLY RESOLVED** |
| P0-3 Enterprise-only | EV component model/states/formula, independent recomputation intent (§5) | `TargetEvBasis`/`EVSource` enum undefined; `EnterpriseValueBridgeVerifier` API/algorithm/tolerance undefined; materiality policy | **PARTIALLY RESOLVED** |
| P0-4 State machine | Complete enums/mapping/precedence/exception rules (§6) | Several tests still two-valued/non-status; optional+required combination missing | **PARTIALLY RESOLVED** |
| P1-1 Financial calibration | Observable classes/thresholds/calibration governance (§7) | Some “credible path”/materiality criteria remain discretionary; exact calibration pending | **PARTIALLY RESOLVED** |
| P1-2 Warning registry | Single-severity registry, escalation policies, layer codes (§8) | `calibrated materiality` for share mismatch and TV escalation not numerically defined | **PARTIALLY RESOLVED** |
| P1-3 Cross-gate | 12 scenarios (§9.2) | `CG-012` remains `REFUSED/UNQUALIFIED` | **PARTIALLY RESOLVED** |
| P1-4 Regression | 188 test IDs; concrete P1 tables (§9) | 46 IDs are two-valued/behavioral/non-status; missing adversarial cases | **PARTIALLY RESOLVED** |
| P1-5 Migration | Schema/legacy/deprecation/renderer (§10) | Legacy/renderer tests not all exact final status/codes | **PARTIALLY RESOLVED** |
| P1-6 Industry | 11 GICS sectors (§11) | IND tests are policy descriptions, not final-status assertions | **PARTIALLY RESOLVED** |
| P1-7 Thresholds | Calibration protocol/bands (§7.6) | Exact capex/share/TV materiality calibration still pending | **PARTIALLY RESOLVED** |
| P1-8 Status/display | Enterprise/per-share statuses, nullability (§5.4/§10) | Some path/renderer tests only say “no solver final,” not exact final status | **PARTIALLY RESOLVED** |
| P1-9 Exception/unknown | Gate mapping/error/partial/serialization (§6) | Optional+required combination and unknown future enum tests missing | **PARTIALLY RESOLVED** |
| Harness T19 | Negative controls named (§9.3) | Expected outcomes two-valued; no exact harness-failure assertion | **PARTIALLY RESOLVED** |
| IC-01 GateSeverity/registry | `NOT_APPLICABLE` added; one severity per row (§6/§8) | None in normative registry | **RESOLVED** |
| IC-02 Dual severities | Single severity + escalation rules (§8) | Escalation inputs partly discretionary | **PARTIALLY RESOLVED** |
| IC-03 Unregistered codes | Layer-level M1–M5 codes + `detail_code` (§4.4/§8) | None material | **RESOLVED** |
| IC-04 Undefined test IDs | All 188 IDs enumerated (§3–§9) | Some expected outcomes ambiguous | **PARTIALLY RESOLVED** |
| IC-05 Value nullability | `enterprise_only`/status/value rules (§5.4) | Some tests do not assert exact nullability | **PARTIALLY RESOLVED** |
| IC-06 Enterprise-only approximate | `APPROXIMATE` with `enterprise_only=true` (§5.4/§6.4) | No explicit renderer test for enterprise-only approximate | **PARTIALLY RESOLVED** |
| IC-07 Hash canonicalization | `t20-canonical-json-v1` (§3.3) | Canonicalization version not signed; context version not exact | **PARTIALLY RESOLVED** |
| IC-08 Context trust | Builder/key registry/signature (§4) | Registry trust anchor/bootstrap missing | **PARTIALLY RESOLVED** |
| IC-09 FQE trust | Issuer/key registry/signature (§3) | Registry trust anchor/bootstrap missing | **PARTIALLY RESOLVED** |
| IC-10 String status fields | `enterprise_status`/`per_share_status` still strings in payload | Enums not used consistently | **PARTIALLY RESOLVED** |
| IC-11 Optional/missing gates | Required/optional rules (§6.2) | Optional+required combined case missing | **PARTIALLY RESOLVED** |
| IC-12 Cross-gate determinism | Single-value matrix mostly (§9.2) | `CG-012` two-valued | **PARTIALLY RESOLVED** |
| False-Solved | Auth/EV/state rules (§3–§6) | Trust-anchor/canonicalization/EV verifier gaps | **PARTIALLY RESOLVED** |
| False-Rejected | Calibration/FR tests (§7.6/§9) | Calibration exactness pending | **PARTIALLY RESOLVED** |

## 4. Independent P0 security assessment

### A. Final Qualification Envelope

**Verified:**

- Ed25519 over `SHA256(canonical_payload)` is specified (§3.3).
- `FinalQualificationPayload` binds ticker, model, as-of, cutoff, schema/contract
  versions, request ID, nonce, input/context hashes, statuses, values, and issuer/
  key identity (lines 65–110).
- `AuthenticatedFinalQualification` carries signature + canonicalization version
  (lines 111–112).
- `KeyRecord` has key ID/version, issuer, public key, status, validity,
  revocation (lines 138–146).
- Verification checks issuer allowlist, key status/validity, versions, expiry,
  input/context hashes, request/nonce (lines 161–166).
- Replay and legacy rejection are specified.

**Findings:**

1. **P0-1a — Registry trust anchor/bootstrap is missing.** A signature is only as
   trustworthy as the public-key registry. Rev2 says “public keys from a versioned
   key registry” but does not define how the registry is authenticated, how the
   first trust anchor is bootstrapped, who signs registry updates, or how a
   verifier distinguishes an authorized registry from an attacker-supplied one.
   A forged `KeyRecord` with an attacker public key and `ACTIVE` status can
   authorize a forged issuer envelope.
   **Expected:** registry root trust anchor, signed registry snapshot, bootstrap
   procedure, registry rollback protection. **Actual:** registry contents are
   trusted without an authentication chain. **Condition:** add trust-anchor/
   registry-authentication contract and tests.
2. **P0-1b — Canonicalization version is outside the signed payload.**
   `canonicalization_version` is on the envelope (line 112), not inside
   `FinalQualificationPayload` (lines 65–110). The signature is over
   `canonical_payload`, but the canonicalization version used to produce those
   bytes is not itself signed. An attacker could alter the envelope’s
   canonicalization version without invalidating the signature; verification may
   use a different canonicalization rule.
   **Expected:** canonicalization version inside the signed payload or included
   in the signed digest. **Actual:** outside the signed payload.
3. **P0-1c — Historical key revocation/rotation semantics are ambiguous.** The
   contract says revoked keys fail after `revoked_at` and old envelopes verify
   with the key valid at issue until `not_after`/expiry (line 161), but does not
   define verification of a signature issued before revocation when verified
   after revocation, key rotation during an active context, or historical
   verification with a rotated key.
4. **P1-1a — Cross-worker replay store is missing.** “Consumed by verifier”
   (line 166) does not define a shared nonce/request-ID store; two workers could
   accept the same envelope.
5. **P1-1b — Expiry/clock skew/request ID generation are unspecified.** No clock
   skew leeway, maximum lifetime, or request-ID/nonce generation rules.

### B. Authenticated Qualification Context

**Verified:**

- `QualificationContextPayload` binds builder ID/key/version, ticker, CIK,
  accession, form, cutoff, request ID, nonce, observation/cutoff/mapping digests,
  snapshot fingerprint/MAC/status/payload digest, status, reasons, input/context
  hashes, provenance, timestamps, expiry (lines 222–245).
- `BuilderRecord` has builder/key/public key/status/scope (lines 264–272).
- `AuthenticatedQualificationContext` has builder signature + canonicalization
  version (lines 244–245).
- Verification checks builder registry/key, signature, versions, hashes,
  ticker/cutoff/request/nonce, snapshot binding, timestamps, expiry (lines
  295–298).
- M1–M5 mapping and unknown fail-closed are specified.

**Findings:**

1. **P0-2a — Builder/key registry trust anchor is missing.** `BuilderRecord` and
   `KeyRecord` are trusted without a registry authentication/bootstrap chain. A
   forged builder with an attacker key and `ACTIVE` status can issue a
   “qualified” context.
2. **P0-2b — Context canonicalization version is outside the signed payload.**
   Same defect as P0-1b: `canonicalization_version` is on the envelope, not in
   the signed payload.
3. **P0-2c — Builder authorization scope is not enforced exactly.**
   `authorized_scope` is a tuple of strings; the contract does not define how
   ticker/cutoff/evidence scope is checked against the request, or what happens
   when the builder is authorized for a different entity/cutoff.
4. **P1-2a — Cross-process evidence binding is incomplete.** The payload carries
   `snapshot_payload_digest`, not the canonical snapshot payload; a cross-process
   FQE can verify the builder signature but cannot independently inspect the
   evidence. That may be acceptable under a trusted-builder model, but the
   contract must state it explicitly and define the builder trust boundary.
5. **P1-2b — Context hash/input hash canonicalization is not fully specified.**
   The final envelope has `t20-canonical-json-v1`; the context hashes do not name
   the algorithm/version/field set.
6. **P1-2c — Replay/expiry across workers and builder key rotation are not
   specified.**

### C. End-to-end trust chain

```
SEC evidence → M1–M5 qualification → AuthenticatedQualificationContext
→ valuation request → solver/gates → FQE → AuthenticatedFinalQualification
→ consumer verification → renderer/API/batch
```

Transitions where identity/provenance/cutoff/authorization can be lost:

1. M1–M5 → builder: builder signature; builder registry trust anchor missing.
2. Builder → context: canonicalization version unsigned; scope not enforced.
3. Context → valuation request: input/context/request/nonce binding exists, but
   request-ID/nonce generation and cross-worker replay are unspecified.
4. Valuation request → FQE: FQE input/context hashes; `gate_results_digest` only,
   so consumers cannot independently inspect gates; they trust the FQE signature.
5. FQE → consumer: final signature; key registry trust anchor missing;
   canonicalization version unsigned; cross-worker replay.
6. Consumer → renderer: renderer enforcement is specified but not tested with
   exact final-status assertions in all path tests.

No path from an untrusted boolean/status/legacy `SOLVED` to authenticated
`QUALIFIED` is intended, but the trust-anchor/canonicalization gaps mean the
authentication chain is not yet complete.

## 5. Enterprise-value formula and component-state audit

**Formula check:**

```
EV = MarketCap
   + ShortTermDebt + LongTermDebt + CurrentDebtMaturities
   + PreferredEquity + MinorityInterest
   + LeaseLiabilities(if not in debt)
   + PensionObligations(if material) + OtherMaterialClaims
   - CashAndCashEquivalents - RestrictedCash(if non-operating)
   - NonOperatingAssets
```

- `VERIFIED_ZERO` requires evidence; `NOT_APPLICABLE_WITH_EVIDENCE` requires
  explicit evidence; missing/stale/conflicting/unverified are not zero. This is
  correct.
- Double-count flags for debt/current maturities/leases are specified.
- FX/cutoff/component source are specified.
- Independent recomputation is required, but **`EnterpriseValueBridgeVerifier`
  is named without a defined API, algorithm, tolerance, or output**.
- `TargetEvBasis`/`EVSource` are not defined as enums; the payload uses
  `target_ev_basis: str`, and `EnterpriseValueEvidence` uses
  `target_ev_source: str`. This makes source selection ambiguous.
- `ComponentEvidence.materiality` is a string; the materiality policy
  (`max(1% of EV, calibrated floor)`) is not a versioned, calibrated contract.
- `MarketCap` in the formula is not tied to a verified price/share basis for
  enterprise-only; `QUALIFIED_MARKET_EV` must use an independent source, but the
  source verification is not exact.
- Enterprise-only approximate semantics are stated (`APPROXIMATE` with
  `enterprise_only=true`, PPS null), but renderer tests for that combination are
  not exact.

**Adversarial component combinations:**

| Combination | Expected | Contract sufficiency |
|---|---|---|
| Missing debt | Block enterprise-only | `EV_COMPONENT_MISSING`; good |
| Missing cash | Block | good |
| Verified zero debt/cash | Allow if all else | good, but test says “eligible if all else” |
| Stale debt/cash | Block | good |
| Missing material leases | Block | good |
| Double-counted leases | Block | good |
| Missing minority/preferred | Block | good |
| Mixed currency | Block | good |
| Inconsistent cutoff | Block | good |
| Incomplete evidence | Block | good |
| Valid EV, invalid PPS | `QUALIFIED_ENTERPRISE_ONLY` | test exists |
| Invalid EV, valid PPS | Block enterprise-only | test is `REFUSED/UNQUALIFIED` (ambiguous) |
| Independent recompute mismatch | Block | verifier undefined |
| Component state/value mismatch | Block | not tested explicitly |
| FX provenance mismatch | Block | not tested explicitly |

## 6. Gate-state machine audit

- `GateStatus`/`GateSeverity`/`GateScope` are complete; `NOT_APPLICABLE` severity
  exists; the mapping table is complete; required/optional, unknown, exception,
  partial, serialization failure, no-erasure, and enterprise-only approximate are
  specified.
- The 12 cross-gate scenarios are present.
- **Residual:** `CG-012` still says `REFUSED/UNQUALIFIED`; `STATE-003` and
  `STATE-007` say `REFUSED/UNQUALIFIED`; `STATE-009` says
  `NOT_APPLICABLE/INFO`; these are not one exact final status.
- **Residual:** optional+required combined failure is not tested.
- **Residual:** warning escalation followed by later PASS is not tested.
- **Residual:** unknown future enum value is tested for context but not for every
  gate/warning registry.
- **Residual:** `gate_results_digest` only; a consumer cannot independently
  inspect gate outcomes from the signed payload.

## 7. Financial calibration audit

- Negative-FCF classes, maintenance/growth capex, projection bands, abnormal
  margins, WACC, normalization, calibration governance, and false-Rejected
  controls are present.
- Rules are largely machine-checkable, but:
  - “credible path” and “materiality” remain discretionary;
  - projection bands are provisional;
  - WACC materiality is provisional;
  - share/TV materiality escalation inputs are not numerically defined;
  - calibration dataset/approval are defined but not populated.
- These are conditions for calibration, not a fundamental architecture failure.

## 8. All 188 test-ID coverage verdicts

All 188 unique IDs exist in Rev2. The table below covers every group; exception
IDs are listed individually. IDs not listed as exceptions have a concrete case
and one expected final status/codes in the cited Rev2 table.

| Group | IDs | Count | Coverage | Exceptions / verdict |
|---|---|---:|---|---|
| FQE | 001–015 | 15 | 14 concrete; 1 behavioral | FQE-014 rotation/expired/revoked has multiple outcomes |
| CTX | 001–020 | 20 | 16 concrete; 4 behavioral | CTX-014 cross-process, CTX-015 round-trip, CTX-017 “eligible,” CTX-018 code-only |
| EV | 001–018 | 18 | 14 concrete; 4 conditional | EV-003/004 “eligible if all else,” EV-015 two-valued, EV-018 valid |
| STATE | 001–015 | 15 | 12 concrete; 3 ambiguous | STATE-003/007 two-valued, STATE-009 `NOT_APPLICABLE/INFO` |
| FIN | 001–020 | 20 | 19 concrete; 1 two-valued | FIN-020 `APPROXIMATE/REFUSED` |
| FR | 001–010 | 10 | 10 concrete approximate | — |
| WARN | 001–020 | 20 | 16 concrete; 4 conditional | WARN-003 “may qualify,” WARN-005/014/015 two-valued |
| CG | 001–012 | 12 | 11 concrete; 1 two-valued | CG-012 `REFUSED/UNQUALIFIED` |
| PATH | 001–007 | 7 | 7 behavioral | No exact final status; only “no solver final” |
| SER | 001–005 | 5 | 5 concrete | — |
| CUT | 001–004 | 4 | 3 concrete; 1 conditional | CUT-001 “pass if all else” |
| FS | 001–005 | 5 | 5 partial | “Not QUALIFIED” but not exact final status |
| HARNESS | 001–004 | 4 | 2 two-valued; 2 behavioral | HARNESS-001/002 two-valued; 003/004 negative-control behavior |
| BASE | 001–003 | 3 | 3 behavioral | Baseline/restore/contamination; no final status |
| REPRO | 001–003 | 3 | 3 behavioral | Determinism; no final status |
| MIG | 001–006 | 6 | 6 behavioral | Migration behavior; not all exact final status |
| RENDER | 001–006 | 6 | 6 behavioral | Renderer behavior; not all exact final status |
| IND | 001–011 | 11 | 11 policy | Sector policy descriptions; no exact final status |
| CAL | 001–004 | 4 | 4 governance | Calibration process; no final status |

**Coverage verdict:** 188 IDs exist; approximately 142 have one concrete final
status/codes; approximately 46 are two-valued, behavioral, or policy-only. The
contract must convert the 46 to exact expected outcomes before Phase 2.

Missing adversarial cases identified:

- key rotation during an active context;
- revoked key with historically valid signatures;
- nonce collision/replay across workers;
- context valid but request mismatched;
- signed payload with altered canonicalization version;
- EV component state/value mismatch;
- FX rate provenance mismatch;
- optional gate failure combined with required gate refusal;
- warning escalation followed by later PASS;
- partial serialization/deserialization;
- unknown future enum values in every registry;
- legacy `SOLVED` through API, batch, renderer, and reporting outputs.

## 9. Newly discovered findings and reproducible counterexamples

| ID | Severity | Finding | Counterexample | Required correction |
|---|---|---|---|---|
| N-01 | P0 | Key/builder registry trust anchor/bootstrap missing | Replace a `KeyRecord`/`BuilderRecord` public key with attacker key and `ACTIVE`; forge envelope/context; verifier trusts registry | Signed registry snapshot + root trust anchor + bootstrap + rollback protection |
| N-02 | P0 | Canonicalization version outside signed payload | Alter `AuthenticatedFinalQualification.canonicalization_version` after signing; signature over payload remains; verifier may use different canonicalization | Include canonicalization version in signed payload/digest |
| N-03 | P0 | Context canonicalization version outside signed payload | Same as N-02 for context | Include version in signed context payload/digest |
| N-04 | P0/P1 | `TargetEvBasis`/`EVSource` not enums; `EnterpriseValueBridgeVerifier` undefined | Set `target_ev_source` to an arbitrary string; no enum/verifier contract; enterprise-only source selection ambiguous | Define enums, verifier API, algorithm, tolerance, state/value consistency |
| N-05 | P1 | Cross-worker replay store missing | Two workers accept same request/nonce | Shared nonce/request-ID store or single verifier boundary |
| N-06 | P1 | Historical revoked/rotated key semantics ambiguous | Verify a signature issued before revocation after `revoked_at`; contract unclear | Define historical verification/rotation policy |
| N-07 | P1 | `gate_results_digest` only; no signed gate results | Consumer cannot inspect gates; trusts FQE | Include signed gate-results bundle or signed decision evidence |
| N-08 | P1 | `enterprise_status`/`per_share_status` are strings | A caller can set arbitrary string in payload; verifier may not validate | Use `QualificationStatus` enum and validate |
| N-09 | P1 | `ComponentEvidence.materiality` string; 1% floor uncalibrated | Set materiality to “immaterial” without evidence; missing component treated as not applicable | Define materiality enum/policy/calibration |
| N-10 | P1 | Test expectations two-valued/non-status | `CG-012`, `STATE-003/007`, `FIN-020`, `WARN-005/014/015`, `HARNESS-001/002`, `FS`, `CUT-001` | One exact final status/codes/nullability per test |
| N-11 | P1 | Missing adversarial cases | See §8 list | Add tests and expected outcomes |
| N-12 | P2 | No clock-skew/leeway/request-ID generation spec | Expiry boundary ambiguous | Define clock skew, max lifetime, request-ID generation |

## 10. Industry and migration audit

- 11 GICS sectors remain covered; methodology vs data-insufficiency distinction
  is preserved.
- Migration defines schema, legacy payload, deprecation, renderer enforcement,
  API/batch output.
- Residual: IND tests are policy descriptions, not exact final-status assertions;
  migration/renderer tests are behavioral, not all exact final status/codes;
  legacy `SOLVED` through every path needs explicit exact tests.
- No legacy route is intended to display unauthenticated `SOLVED` as qualified,
  but the tests do not yet prove it for every path with exact expected outputs.

## 11. Phase 2 implementation dependencies

- Contract conditions below must be resolved and independently re-reviewed.
- KMS/HSM key management, registry signing/bootstrap, key rotation/revocation,
  cross-worker nonce store.
- Builder registry/KMS, builder authorization scope, context canonicalization.
- EV source/verifier implementation, component state/value validation, FX
  provenance, materiality calibration.
- Exact test matrix/expected outcomes for all 188 IDs; missing adversarial cases.
- Financial calibration dataset/approval; projection/WACC/share/TV thresholds.
- Renderer/API/batch migration enforcement.
- Explicit project-owner approval after a passing re-review.

## 12. Conditions required before Phase 2

1. **Authenticate the key/builder registries** with a root trust anchor, signed
   registry snapshots, bootstrap, rotation/revocation, rollback protection, and
   historical verification rules; tests.
2. **Sign the canonicalization version** (final and context) inside the signed
   payload/digest; tests for altered version.
3. **Define EV source/verifier contracts**: `TargetEvBasis`/`EVSource` enums,
   `EnterpriseValueBridgeVerifier` API/algorithm/tolerance, component state/value
   consistency, materiality, FX provenance; tests.
4. **Make every test deterministic**: one exact final status/codes/nullability per
   ID; remove two-valued/behavioral-only expectations; add missing adversarial
   cases.
5. **Complete financial calibration/warning escalation**: exact share/TV
   materiality inputs, projection/WACC calibration, false-Rejected controls.
6. **Complete migration/renderer enforcement**: exact legacy/API/batch/renderer
   tests; no unauthenticated `SOLVED` display.
7. **Independent re-review** of the amended contract and explicit project-owner
   approval.

## 13. Explicit implementation authorization decision

**Phase 2 implementation is blocked until the conditions above are resolved and
independently re-reviewed.**

This third review is a contract review only. It does not authorize Phase 2, does
not authorize production changes, and does not declare production readiness.
Explicit project-owner approval remains mandatory even after a passing re-review.

## 14. Final verdict

**ACCEPT WITH CONDITIONS — PHASE 2 BLOCKED UNTIL CONDITIONS RESOLVED.**

The architecture is fundamentally sound and Revision 2 resolves most structural
P0/P1 gaps, but the trust-anchor/bootstrap, signed canonicalization version, EV
source/verifier definitions, and deterministic test expectations are material
conditions. Phase 2 must not begin until they are resolved and independently
re-reviewed.

No production source, test, qualification gate, Revision 2, or prior artifact was
modified; no commits or pushes were made; `main` was untouched; T19 and T20 Phase
0/Phase 1 artifacts were preserved.
