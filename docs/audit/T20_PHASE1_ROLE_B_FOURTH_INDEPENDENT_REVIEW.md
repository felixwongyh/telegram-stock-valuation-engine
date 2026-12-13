# T20 PHASE 1 REVISION 3 — FOURTH INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# ACCEPT WITH CONDITIONS

Revision 3 is structurally stronger than Revision 2: the 212-row matrix is
complete and deterministic in shape, the trust hierarchy and EV verifier are
specified, and the seven third-review conditions are addressed in prose.
However, the contract is **not implementation-ready** because material
consistency and trust-specification gaps remain. Phase 2 remains blocked until
the conditions in §13 are resolved and independently re-reviewed.

The most serious defects are:

1. **The complete warning registry is missing from Revision 3.** The matrix uses
   75 codes that are not defined anywhere outside the matrix (including
   `AUTHENTICATION_FAILED`, `EVIDENCE_*`, `EV_*`, `NEGATIVE_FCF_*`,
   `HEAVY_CAPEX_*`, `WACC_CLAMP_*`, `LEGACY_*`, `MISSING_REQUIRED_FIELD`, etc.).
   Revision 2 had the registry; Revision 3 says it is preserved but does not
   include it.
2. **Exact canonical byte rules are absent.** The contract names
   `t20-canonical-json-v1` and signs the version, but does not define field
   ordering, omitted/null fields, number/Decimal encoding, Unicode, timestamp
   formatting, enum encoding, or alternate-encoding rejection.
3. **Root threshold/registry lifecycle is incomplete.** The 2-of-3 root design is
   described, but threshold-signature verification, root replacement/recovery,
   conflicting signed snapshots, concurrent registry updates, and registry
   snapshot canonicalization are not normatively defined.
4. **EV evidence/component/result types and FX/tolerance semantics are
   incomplete.** The API and formula are present, but `EnterpriseValueEvidence`,
   `ComponentEvidence`, and `ComponentResult` are not fully defined; FX direction,
   unit/scale convention, calibrated tolerance/materiality, and unknown-component
   behavior are not exact.
5. **Several required adversarial scenarios are absent** (root-key substitution,
   conflicting signed snapshots, root-threshold failure, cross-process replay
   after restart, altered entity/data-source, EV sign/unit errors, concurrent
   issuance/revocation race).

This is not a fundamental architectural failure; it is a material contract/
testability gap. The verdict is **ACCEPT WITH CONDITIONS**, not ACCEPT.

## 1. Audit baseline and artifact hashes

| Item | Value |
|---|---|
| Current branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 3 SHA256 | `b6b9fb670ade87ddeae2f23aa1af28d76303a1dae7a43d10634aabc58495a4e2` |
| Rev3 readiness report SHA256 | `472add0b41d362abcd780c1e2a2bc4becc5ba6dab245bf75aa58479cadad8b67` |
| Revision 2 SHA256 | `67ca8bb13d66cb7b79c843ba79baed963dca328badfbfc7648acdceb015cc59c` |
| Third Role B review SHA256 | `cbe17f454762fdda67a54db9d62faf6b20c3cc5a89fd5413e3bd69ca3a09e126` |
| Original contract SHA256 | `bfedbc4db527f7f9025206d3ed229cfb872431fca56a6f4c0fc20b9590427806` |
| First Role B review SHA256 | `f1dc95b56e84f85bd15072a80b3e184011f8435414ed31eb8208b2ce0de18e74` |
| Revision 1 SHA256 | `b0d095cb2998d2ce398c12ddcbbde9786333b606680538b93dd2297558f307df` |
| Second Role B review SHA256 | `dcce70700e1affbab3cec7d1b7be4276cdf9699acd8838c1d9e853a5f97b82cc` |
| T19 artifacts | 19 files preserved |
| Source/test/prior-contract modifications | none detected |

## 2. Audit method

- Read the complete Revision 3 contract and the 212-row matrix.
- Parsed the matrix independently: 212 rows, 188 original IDs, 24 new IDs, 212
  unique IDs, no duplicate IDs, no empty fields, no `/` in final statuses.
- Compared matrix codes against definitions outside the matrix: **75 codes are
  undefined outside the matrix**.
- Reconstructed trust boundaries, signature bindings, EV formula, gate
  precedence, and legacy paths.
- Constructed adversarial scenarios from the review brief and checked coverage.

## 3. Revision 2 findings closure matrix

| Finding | Rev3 status | Residual issue |
|---|---|---|
| P0-1 FQE enforcement | PARTIALLY RESOLVED | Root threshold/registry lifecycle, exact canonicalization, replay persistence |
| P0-2 Context trust | PARTIALLY RESOLVED | Builder scope/entity/data-source closed enums; context canonicalization; historical policy |
| P0-3 Enterprise-only | PARTIALLY RESOLVED | EV evidence/component/result types, FX direction/unit, calibrated tolerance/materiality |
| P0-4 State machine | PARTIALLY RESOLVED | Matrix structurally complete, but 75 undefined codes and missing adversarial cases |
| P1-1 Financial calibration | PARTIALLY RESOLVED | Calibration constants/approval; warning registry missing |
| P1-2 Warning registry | **NOT RESOLVED** | Registry absent from Rev3; 75 undefined codes |
| P1-3 Cross-gate | PARTIALLY RESOLVED | 12 scenarios present; some codes undefined |
| P1-4 Regression | PARTIALLY RESOLVED | 212 rows, but missing adversarial scenarios and undefined codes |
| P1-5 Migration | PARTIALLY RESOLVED | Legacy codes (`LEGACY_*`, `MISSING_REQUIRED_FIELD`) undefined |
| P1-6 Industry | RESOLVED | 11 sectors present |
| P1-7 Thresholds | PARTIALLY RESOLVED | Calibrated floor/tolerance/share materiality values undefined |
| P1-8 Status/display | PARTIALLY RESOLVED | Matrix has single statuses; some rows use enterprise-only gate/status inconsistently |
| P1-9 Exception/unknown | PARTIALLY RESOLVED | Codes undefined; missing concurrent/race cases |
| Harness | PARTIALLY RESOLVED | N01–N24 added; missing root/registry/EV sign/unit/concurrency cases |
| IC-01..IC-12 | PARTIALLY RESOLVED | Enum/severity fixed; registry/undefined-code/test-coverage gaps remain |

## 4. Seven-condition closure assessment

| Condition | Status | Evidence |
|---|---|---|
| 1. Root trust anchor/registry/canonicalization | PARTIALLY RESOLVED | §2 defines hierarchy/lifecycle; missing threshold-signature format, root replacement/recovery, conflicting snapshots, registry canonicalization |
| 2. Context trust architecture | PARTIALLY RESOLVED | §3 defines builder/key/scope/registry binding; scope/entity/data-source enums and historical policy not exact |
| 3. EV verifier contract | PARTIALLY RESOLVED | §4 defines enums/API/formula/states; evidence/component types, FX direction/unit, calibrated tolerance/materiality incomplete |
| 4. Exact state machine/test outcomes | PARTIALLY RESOLVED | 212 rows, single statuses, no duplicates; 75 undefined codes; missing adversarial cases |
| 5. Financial calibration/warning escalation | PARTIALLY RESOLVED | §6 defines thresholds/escalation; warning registry missing; calibrated constants undefined |
| 6. Legacy/API/batch/renderer migration | PARTIALLY RESOLVED | §7 defines paths; legacy codes undefined; tests present |
| 7. Preserve decisions | RESOLVED | §8 preserves 11 sectors, FQE-only, context, EV, precedence, T19 safeguards |

## 5. Root trust and registry security findings

### P0-R1 — Threshold-signature and root-authorization format are not defined

- **Section:** §2.1–§2.5.
- **Tests:** N16–N24; FQE/CTX registry tests.
- **Issue:** The contract says “2-of-3 Ed25519” and “root-signed
  `RegistryUpdateAuthorization`”, but does not define the authorization object,
  signature aggregation (two independent signatures over the same canonical
  payload vs a threshold signature), signer independence, or verification
  procedure.
- **Reproducible:** Replace one root public key with an attacker key and produce
  one valid signature; whether the registry is accepted depends on an unspecified
  threshold-verification rule.
- **Remediation:** Define `RegistryUpdateAuthorization` schema, canonical payload,
  two-signature/threshold verification, signer independence, and failure codes.

### P0-R2 — Root replacement/recovery and conflicting snapshots are absent

- **Section:** §2.2–§2.4.
- **Tests:** N24 (valid root rotation) only.
- **Issue:** No normative root-key replacement/recovery ceremony, no rule for two
  valid snapshots at the same/different sequence, no concurrent-update
  resolution, no fork/conflict behavior.
- **Remediation:** Define root rotation/recovery, fork detection, conflict
  resolution, and tests.

### P1-R1 — Registry snapshot canonicalization is unspecified

- **Section:** §2.3.
- **Issue:** `RegistrySnapshot` has `snapshot_signature`, but no canonicalization
  version/byte rules for the signed snapshot.
- **Remediation:** Reuse the signed canonicalization contract and add tests.

## 6. Canonicalization, signature, and replay findings

### P0-C1 — Exact canonical byte representation is absent

- **Section:** §2.6.
- **Tests:** N05, N21, N23.
- **Issue:** `t20-canonical-json-v1` is named, but field ordering, omitted/null
  fields, number/Decimal encoding, Unicode normalization, timestamp format, enum
  encoding, and alternate-encoding rejection are not defined.
- **Reproducible:** Two semantically identical payloads with different field
  order/escaping produce different bytes; the contract cannot state which is
  canonical.
- **Remediation:** Define byte-level canonicalization and alternate-encoding
  tests.

### P1-C1 — Replay persistence/restart/concurrency is incomplete

- **Section:** §2.7.
- **Tests:** N03.
- **Issue:** Shared nonce/request-ID store is mentioned, but persistence across
  restarts, TTL, collision handling, and concurrent workers are not exact.
- **Remediation:** Define persistent replay store, TTL, atomic consume, and tests.

### P1-C2 — Gate-result binding is digest-only

- **Section:** §3/§5.
- **Issue:** `FinalQualificationPayload` carries `gate_results_digest`, not signed
  gate results; consumers cannot inspect the gate decisions.
- **Remediation:** Add signed gate-results bundle or explicitly define
  digest-only trust semantics.

## 7. Context authorization findings

### P1-X1 — Builder scopes/entities/data sources are not closed enums

- **Section:** §3.1–§3.3.
- **Tests:** N04, N20.
- **Issue:** `authorized_scopes`, `authorized_entities`, `authorized_data_sources`,
  and `permitted_m1_m5_composition` are string tuples; no closed enum, exact
  matching, or entity/data-source substitution test.
- **Remediation:** Define closed enums and exact scope/entity/data-source checks.

### P1-X2 — Historical-after-revocation policy is undefined

- **Section:** §3.4.
- **Issue:** The table says historical validity “only if policy explicitly
  allows”, but the policy flag/value is not defined.
- **Remediation:** Define the policy, default, and tests.

## 8. Enterprise Value verifier findings and independent calculations

### P1-E1 — EV evidence/component/result types are incomplete

- **Section:** §4.2–§4.3.
- **Issue:** `EnterpriseValueBridgeVerifier` API is defined, but
  `EnterpriseValueEvidence`, `ComponentEvidence`, `ComponentResult`, and
  `EnterpriseValueRequest` field-level schemas are not fully specified in Rev3.
- **Remediation:** Define complete dataclasses and component result fields.

### P1-E2 — FX direction/unit/rate convention is not exact

- **Section:** §4.5.
- **Tests:** EV-011, N07.
- **Issue:** The contract says convert to target EV currency and requires
  `fx_rate > 0`, but does not define multiply-vs-divide direction, rate unit,
  source scale, or unit conversion.
- **Remediation:** Define direction/unit/rounding and tests.

### P1-E3 — Tolerance/materiality calibration is incomplete

- **Section:** §4.6.
- **Issue:** Default 1% tolerance and `max(1% of EV, calibrated_floor)` are named,
  but calibrated values, approval, and boundary tests are not defined.
- **Remediation:** Define calibrated tolerance/materiality and tests.

### P1-E4 — `EV-015` gate/status semantics are inconsistent

- **Section:** §5 matrix row `T20-R2-EV-015`.
- **Issue:** The row is “Invalid EV, valid per-share” under an enterprise-only
  gate but final status `QUALIFIED`; the gate scope/status and final per-share
  qualification are not clearly separated.
- **Remediation:** Split into per-share-qualified and enterprise-only-refused
  cases with exact gate scopes.

## 9. Full 212-test ID inventory and consistency findings

Independent parse results:

- 212 rows; 188 original IDs; 24 new IDs (`T20-R3-N01..N24`).
- 212 unique IDs; no duplicates; no empty fields; no `/` in final statuses.
- Final-status distribution: REFUSED 113, QUALIFIED 42, APPROXIMATE 40,
  UNQUALIFIED 8, NOT_APPLICABLE 5, QUALIFIED_ENTERPRISE_ONLY 4.
- **75 codes used in the matrix are undefined outside the matrix.** Examples:
  `AUTHENTICATION_FAILED`, `EVIDENCE_AUTHENTICATION_FAILED`,
  `EVIDENCE_CONTEXT_MISSING`, `EV_COMPONENT_MISSING`, `NEGATIVE_FCF_STRUCTURAL`,
  `HEAVY_CAPEX_WARNING`, `WACC_CLAMP_MATERIAL`, `LEGACY_UNAUTHENTICATED`,
  `MISSING_REQUIRED_FIELD`, `STATE_BLOCK` is defined in §5.1 but most others are
  not.
- **`WARN-ALL` is absent**; the complete warning registry is absent; the 20 WARN
  rows do not cover all registry entries.
- Missing adversarial cases: root-key substitution, conflicting signed snapshots,
  root-threshold failure, cross-process replay after restart, altered
  entity/data-source, EV sign/unit errors, concurrent issuance/revocation race.
- `T20-R2-EV-015` has ambiguous gate scope/status (see P1-E4).
- Some rows are behavior/policy tests rather than final-status tests; they are
  deterministic only if their behavior codes are defined.

## 10. Financial calibration findings

- Share/TV materiality, projection/WACC bands, negative-FCF classes,
  maintenance/growth capex, abnormal margins, warning escalation, calibration
  governance, and false-Rejected controls are present in §6.
- **P1-F1:** `calibrated_share_materiality`, `calibrated_floor`, and
  `calibrated_tolerance` are not defined/versioned; the policy inputs are
  incomplete.
- **P1-F2:** Warning escalation depends on a registry that is absent; share/TV
  escalation codes are undefined outside the matrix.
- **P1-F3:** Calibration approval/versioning is described but not tied to a
  concrete artifact/hash or owner sign-off.

## 11. Legacy and consumer enforcement findings

- §7 defines V3 schema, legacy payload, unknown version, API/batch/renderer/
  reporting behavior.
- **P1-L1:** Legacy/migration codes (`LEGACY_UNAUTHENTICATED`,
  `MISSING_REQUIRED_FIELD`, etc.) are not defined in a registry.
- **P1-L2:** Tests N12–N15 cover legacy SOLVED paths, but no test proves a cached
  or exported legacy payload cannot be re-presented as qualified after
  serialization/deserialization.
- **P1-L3:** Renderer/API/batch verification is specified but not tied to a
  concrete shared verifier API.

## 12. Adversarial scenario results

| Scenario | Coverage | Result |
|---|---|---|
| Root-key substitution | **Absent** | No test; P0-R1/R2 |
| Registry rollback | N16 | Covered |
| Conflicting signed snapshots | **Absent** | P0-R2 |
| Root threshold-signature failure | **Absent** | P0-R1 |
| Signing-key rotation during active context | N01 | Covered |
| Historically valid but revoked key | N02 | Covered |
| Compromised key with prior FQE | N17 | Covered |
| Cross-worker nonce collision | N03 | Covered |
| Cross-process replay after restart | **Absent** | P1-C1 |
| Valid context altered request | N04 | Covered |
| Valid context altered entity/data source | **Absent** | P1-X1 |
| Canonicalization-version substitution | N05/N21 | Covered |
| Alternate serialization | N05/SER-002 | Partial |
| EV state/value mismatch | N06 | Covered |
| FX provenance mismatch | N07 | Covered |
| EV sign/unit errors | **Absent** | P1-E2 |
| EV double counting | EV-008 | Covered |
| Required+optional gate | N08 | Covered |
| Warning escalation then PASS | N09 | Covered |
| Partial serialization | N10 | Covered |
| Unknown future enum | N11 | Covered |
| Legacy SOLVED all paths | N12–N15 | Covered |
| Missing/unavailable trust registry | N18/N22 | Covered |
| Concurrent issuance/revocation race | **Absent** | P1-R2/P1-C1 |

## 13. Required remediation conditions

1. **Restore the complete warning registry** from Rev2 (or an equivalent
   normative registry) and map every matrix code; add `WARN-ALL` and all-registry
   tests. This is the highest-priority condition.
2. Define byte-level canonicalization, alternate-encoding rejection, and
   gate-result binding.
3. Define root threshold-signature/authorization schema, root replacement/
   recovery, conflicting snapshot resolution, concurrent updates, and registry
   snapshot canonicalization.
4. Define builder scope/entity/data-source closed enums and historical-after-
   revocation policy.
5. Define EV evidence/component/result types, FX direction/unit/rate convention,
   calibrated tolerance/materiality, and unknown-component behavior; split
   `EV-015`.
6. Add the missing adversarial tests (root-key substitution, conflicting
   snapshots, threshold failure, restart replay, altered entity/data-source,
   EV sign/unit, concurrent issuance/revocation).
7. Define calibration constants, approval/versioning, and false-Rejected
   acceptance.
8. Define legacy/migration codes and cached/exported legacy enforcement tests.
9. Independent re-review of the amended contract before Phase 2.

## 14. Phase 2 authorization recommendation

**Phase 2 implementation is NOT authorized.** The contract must be amended for
the conditions in §13 and independently re-reviewed. Even after a passing review,
explicit project-owner approval remains mandatory. This review is not production
readiness and not authorization to modify production code.

## 15. Final status

**T20 PHASE 1 REVISION 3 — FOURTH INDEPENDENT ROLE B REVIEW COMPLETE**

**Formal verdict: ACCEPT WITH CONDITIONS.** Phase 2 remains blocked until the
missing warning registry/undefined codes, canonicalization/trust specifics, EV
type/FX/tolerance gaps, and missing adversarial tests are resolved and
independently re-reviewed.

No production source, test, qualification gate, Revision 3, readiness report, or
prior artifact was modified; no commits or pushes were made; `main` was untouched;
T19 and T20 artifacts were preserved.
