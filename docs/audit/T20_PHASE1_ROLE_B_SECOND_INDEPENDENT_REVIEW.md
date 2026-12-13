# T20 PHASE 1 REVISION 1 — SECOND INDEPENDENT ROLE B CONTRACT REVIEW

## Formal verdict

# ACCEPT WITH REQUIRED AMENDMENTS

Revision 1 materially resolves the architecture of the original contract: it adds
the FQE API and final-status schema, a sealed evidence-context design, an
enterprise-only EV bridge, a six-status state machine, financial-calibration
policy, a warning registry, cross-gate/regression requirements, 11-GICS-sector
coverage, migration rules, and a traceability matrix.

It is **not yet free of material contract gaps**. The most important are:

1. `FinalQualification` is a freely constructible frozen dataclass; it is not
   sealed/issued by the FQE. `ValuationResult`/`TickerFacts` can be constructed
   with a fabricated final qualification. The contract lists call sites but does
   not architecturally prevent injection or bypass.
2. `QualificationContext` is a freely constructible dataclass with a generic
   `capability_token: object`; the builder allowlist, key ownership/rotation,
   process boundaries, replay/nonce protection, canonicalization, and
   cross-process reconstruction are not specified.
3. `QUALIFIED_MARKET_EV` has no exact independent source/verification contract;
   the enterprise-value bridge has component requirements but no schema,
   formulas, double-count rules, or independent recomputation API.
4. `GateStatus`/`GateSeverity` and the warning registry are inconsistent:
   `GateSeverity` has no `NOT_APPLICABLE`, yet the registry uses it; several
   registry rows have dual severities; mapping-table codes are missing from the
   registry.
5. The cross-gate matrix uses two-valued expected statuses (`REFUSED`/
   `UNQUALIFIED`), and the traceability matrix references undefined test IDs
   (`R-FQE-01`, `R-EVID-01`, etc.); the regression section is a requirements list,
   not an executable test matrix.

These are material contract/testability gaps, not fundamental architectural
failures. The verdict is therefore **ACCEPT WITH REQUIRED AMENDMENTS**, not ACCEPT.

**Phase 2 implementation remains unauthorized pending explicit project-owner
approval.** This second review is an acceptance decision on the contract only;
it is not production readiness and not authorization to modify production code.

## 1. Baseline and artifact integrity

| Item | Value |
|---|---|
| Current branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Original Phase 1 contract | 696 lines |
| First Role B review | 504 lines |
| Revision 1 | 1,020 lines |
| T19 artifacts | 19 files preserved |
| T20 Phase 0 | present |
| Source/test/gate/original-contract modifications | none detected |

### SHA256 recorded

| Artifact | SHA256 |
|---|---|
| `T20_PHASE1_QUALIFICATION_CONTRACT.md` | `bfedbc4db527f7f9025206d3ed229cfb872431fca56a6f4c0fc20b9590427806` |
| `T20_PHASE1_ROLE_B_INDEPENDENT_REVIEW.md` | `f1dc95b56e84f85bd15072a80b3e184011f8435414ed31eb8208b2ce0de18e74` |
| `T20_PHASE1_QUALIFICATION_CONTRACT_REV1.md` | `b0d095cb2998d2ce398c12ddcbbde9786333b606680538b93dd2297558f307df` |
| `T20_PHASE0_ROOT_CAUSE_CONSOLIDATION.md` | `1e9a45a7d76e28303fb5e75ed3d40a2a84e1bac0b742c5535dfad743323eb573` |

The original contract and first Role B review are untracked documentation
artifacts with no git-tracked baseline. Their current hashes and line counts match
the prior creation records (696 and 504 lines); no working-tree modification was
detected. This is a preservation check, not a cryptographic proof against an
earlier external baseline.

## 2. Review methodology

For every original Role B finding:

1. Located the finding in the first Role B review.
2. Located the original contract provision.
3. Located the claimed Revision 1 amendment and exact line(s).
4. Evaluated completeness, internal consistency, implementability, and testability.
5. Constructed at least one counterexample/bypass.
6. Checked determinism and fail-closed behavior.
7. Separated verified contract defects from implementation risks, empirical
   calibration, source-level verification, and speculative concerns.

A finding is marked RESOLVED only where the contract specifies enough detail to
implement and independently test the behavior. A concept mention alone is not
enough.

## 3. P0 finding-by-finding verdicts

### P0-1 — Final Qualification Engine enforcement

**Verdict: PARTIALLY RESOLVED.**

**Evidence in Revision 1:**

- `FinalQualificationEngine.evaluate()` at §2.1, lines 52–61.
- `FinalQualificationRequest` at lines 65–84.
- `FinalQualification` at lines 89–117.
- `FinalStatus` at lines 120–127.
- Mandatory call sites at §2.3, lines 258–271.
- `ValuationResult`/`TickerFacts` fields at §2.4, lines 285–314.
- Error behavior at §2.5, lines 316–326.
- Legacy migration at §2.6, lines 328–344.

**What is resolved:**

- A concrete FQE API and request/result schema exist.
- The final status is explicitly authoritative and solver status is diagnostic.
- Call sites are enumerated for pipeline, collector, router, base model, direct
  model, dashboard, Telegram, batch, fallback, and serialization.
- `ValuationResult`/`TickerFacts` expose final status, blocking/warning codes,
  evidence, price basis, industry, enterprise-only eligibility, and target-EV
  basis.
- Legacy migration says solver status is diagnostic and renderers must use the
  FQE.

**What remains unresolved:**

- `FinalQualification` is a `@dataclass(frozen=True)` (line 89) with a public
  constructor. Nothing prevents a caller from constructing a fabricated
  `FinalQualification(final_status=QUALIFIED, ...)` and injecting it into a
  `ValuationResult` or `TickerFacts`.
- `ValuationResult`/`TickerFacts` are not specified as sealed or FQE-issued; no
  private constructor, capability token, issuer signature, or type-level
  enforcement prevents construction without the FQE.
- The call-site table is a policy list, not an architectural guarantee. A new
  public path, a subclass override, a direct `ValuationResult` constructor, or a
  serialization reconstruction can bypass the listed calls.
- `FinalQualification` has no FQE issuer/MAC/signature; a downstream component
  cannot distinguish an FQE-issued result from a fabricated one.
- `FinalQualificationRequest` has no request ID/nonce; stale/reused qualification
  detection depends on context hash fields that are not fully specified for
  all paths.

**Counterexample:** A caller constructs
`FinalQualification(final_status=FinalStatus.QUALIFIED, ...)` with plausible
fields and passes it to `TickerFacts`/`ValuationResult`. The contract has no
constructor rejection, issuer check, or signature verification, so a renderer
reading `final_qualification` would display a qualified result that the FQE never
produced.

**Required amendment:** Seal the final result: FQE-only issuance with a private
capability/token or signature; make `ValuationResult`/`TickerFacts` require the
sealed object; reject fabricated/legacy final objects; add tests for direct
construction, injection, subclassing, and serialization reconstruction.

### P0-2 — QualificationContext trust and integrity

**Verdict: PARTIALLY RESOLVED.**

**Evidence in Revision 1:**

- `QualificationContext` at §3.1, lines 352–385.
- `ProductionQualificationContextBuilder` at §3.2, lines 389–411.
- Mandatory call sites at §3.3, lines 414–425.
- Anti-forgery/anti-weakening at §3.4, lines 426–448.
- Versioning/provenance at §3.5, lines 449–458.
- Cutoff/source mapping at §3.6, lines 459–502.
- Missing-context/serialization at §3.7, lines 503–512.

**What is resolved:**

- The contract names a production builder and states that only it may issue a
  trusted context.
- It adds a sealed `QualifiedSnapshot` reference, context hash, input hash,
  builder ID/version, schema/contract versions, provenance IDs, source
  timestamps, and anti-forgery requirements.
- It maps `QualificationStatus`, `CutoffStatus`, `SnapshotStatus`,
  `MappingStatus`, and the M1–M5 refusal codes to final codes/statuses.
- Missing/malformed/forged/stale context fails closed; serialization stores
  fingerprint/MAC/status/provenance, not the raw capability.

**What remains unresolved:**

- `QualificationContext` is a freely constructible `@dataclass(frozen=True)` with
  `capability_token: object` (line 352ff). The builder's “only this builder may
  issue” is not enforced by a private constructor, sealed capability, issuer
  signature, or allowlist check. A caller can construct a context with
  `builder_id="production-evidence-builder"`, `status=QUALIFIED`, and a fabricated
  `capability_token`/hash.
- Key ownership, key rotation, process boundaries, replay/nonce protection, and
  canonicalization are not specified. The contract mentions MAC/hash but not who
  holds the key, how it rotates, how a separate process verifies it, or how
  replay across requests is prevented.
- `input_hash`/`context_hash` have no canonicalization algorithm/version or
  exact field set; two logically identical contexts could hash differently, and a
  changed field may not be covered.
- Cross-process serialization/reconstruction is underspecified: the
  `QualifiedSnapshot` is non-serializable, the context stores a MAC/fingerprint,
  but no trusted reconstruction/verification API is defined.
- `QualificationContext` has no explicit model/request binding; reuse across
  models may be acceptable for evidence, but replay/expiry semantics are not
  fully defined.

**Counterexample:** A caller constructs a `QualificationContext` directly with
`builder_id="production-evidence-builder"`, `status=EvidenceStatus.QUALIFIED`,
`snapshot_status="qualified"`, a self-computed `context_hash`, and
`capability_token=object()`. Unless the FQE independently verifies a secret
issuer/MAC and builder allowlist, the fabricated context can satisfy the trust
checks. The contract does not define that verification strongly enough.

**Required amendment:** Seal `QualificationContext`; specify builder allowlist,
private issuance, key ownership/rotation, process-boundary verification,
canonicalization/hash version, nonce/replay protection, and cross-process
reconstruction; add forged/modified/replayed/stale/old-schema tests.

### P0-3 — `QUALIFIED_ENTERPRISE_ONLY`

**Verdict: PARTIALLY RESOLVED.**

**Evidence in Revision 1:**

- `TargetEvBasis` at §4.1, lines 518–535.
- EV bridge/capital structure at §4.2, lines 536–556.
- Independent EV when per-share unavailable at §4.3, lines 557–567.
- Blocking conditions at §4.4, lines 568–579.
- Share-count policy at §4.5, lines 580–613.

**What is resolved:**

- The contract adds `QUALIFIED_MARKET_EV`, independent-EV conditions, EV bridge
  components (cash, debt, preferred, minority, leases, pension/other claims,
  non-operating assets), currency/cutoff/evidence/capital-structure requirements.
- It states that if A is derived from the same unverified `price × shares`, A is
  not qualified.
- It replaces the universal 10% threshold with same-basis equality plus
  cross-basis reconciliation, corporate-action/diluted-basic/stale-share rules,
  boundary tests, and sensitivity design.

**What remains unresolved:**

- `QUALIFIED_MARKET_EV` has no exact source/verification API: “a market-data
  provider EV with its own verified price/market cap timestamp, share count,
  currency, and source provenance” is a description, not a verifiable contract.
  There is no schema for the EV source, no identity/hash, no independent
  recomputation, and no rule for which provider fields are authoritative.
- The enterprise-value bridge lists components but has no `EnterpriseValueBridge`
  dataclass, formulas, sign conventions, double-count guards, or independent
  recomputation contract. Missing debt/cash/lease/minority can still be treated
  as zero if the implementation does not define absence semantics.
- `QUALIFIED_ENTERPRISE_ONLY` with conditional enterprise limitations is
  ambiguous: `FinalStatus.APPROXIMATE` plus `enterprise_only_eligible=True` is not
  explicitly defined; `FinalQualification` has no `enterprise_only` flag.
- The share policy is improved but the cross-basis reconciliation algorithm,
  materiality calibration, corporate-action evidence, and diluted/basic selection
  rules are still high-level; the “0.5% rounding” and calibrated materiality band
  lack an exact data basis.

**Counterexamples:**

1. `target_ev_basis=QUALIFIED_MARKET_EV` with a fabricated EV, missing debt/cash,
   and no EV bridge verification → the contract can incorrectly qualify an
   incomplete enterprise value.
2. Valid per-share price but invalid EV (missing lease/minority) → no explicit
   independent EV gate prevents `QUALIFIED_ENTERPRISE_ONLY`.
3. Incomplete capital structure presented as zero → absence semantics are not
   defined; a missing debt field could be interpreted as zero.

**Required amendment:** Define `EnterpriseValueBridge` schema/formulas/signs,
absence semantics, double-count guards, independent recomputation, and exact
`QUALIFIED_MARKET_EV` source/verification; define enterprise-only approximate
status; define share reconciliation algorithm/calibration/tests.

### P0-4 — Deterministic qualification state machine

**Verdict: PARTIALLY RESOLVED.**

**Evidence in Revision 1:**

- `GateStatus`/`GateSeverity`/`GateScope` at §5.1, lines 619–649.
- Gate order at §5.2, lines 650–665.
- Precedence/aggregation at §5.3, lines 666–697.
- Final-status conditions at §5.4, lines 698–719.

**What is resolved:**

- A six-status final taxonomy and gate enums exist.
- Precedence covers refusal, unconditional block, not-applicable, unqualified,
  approximate, enterprise-only, qualified.
- Multiple failures, unknown status/warning, missing gate, exception, partial
  execution, serialization failure, legacy `SOLVED`, and approximate-to-qualified
  prevention are addressed.
- No later gate may erase a prior blocking decision is stated.

**What remains unresolved:**

- `GateSeverity` has no `NOT_APPLICABLE` value, but the warning registry uses
  `NOT_APPLICABLE` severity for `INDUSTRY_NOT_APPLICABLE` (line 879) and
  `REFUSAL/NOT_APPLICABLE` for `UNSUPPORTED_MODEL` (line 870). This is an enum
  contradiction.
- Several registry rows have dual severities (`CONDITIONAL/UNCONDITIONAL`,
  `REFUSAL/NOT_APPLICABLE`), so the blocking policy is not deterministic.
- `GateStatus`/`GateSeverity` mapping is not a complete table; e.g., `WARN` vs
  `WARNING`, `CONDITIONAL_BLOCK` vs `CONDITIONAL`, `UNCONDITIONAL_BLOCK` vs
  `UNCONDITIONAL`, `REFUSAL` vs `REFUSAL`.
- `GateResult.required` exists but optional/missing-gate behavior is not defined.
- `APPROXIMATE` enterprise-only and `per_share_status=UNQUALIFIED` combinations
  are not explicitly mapped to a final status.
- Cross-gate expected statuses are two-valued ranges (`REFUSED`/`UNQUALIFIED`),
  not one deterministic status.

**Counterexample:** A bank/insurer gate returns `GateStatus.NOT_APPLICABLE` with
`GateSeverity.INFO` because `NOT_APPLICABLE` is not a valid severity; another
gate returns `GateStatus.UNKNOWN` with `GateSeverity.WARNING`. The precedence
table does not define the severity/status mapping, so the final status could be
`NOT_APPLICABLE` or `REFUSED` depending on implementation.

**Required amendment:** Add `NOT_APPLICABLE` to `GateSeverity` or remove it from
the registry; provide a complete status/severity mapping; resolve dual severities;
define optional/missing gates; define enterprise-only approximate; make every
cross-gate expectation a single deterministic status.

## 4. P1 finding-by-finding verdicts

### P1-1 — Financial qualification observability and calibration

**Verdict: PARTIALLY RESOLVED.**

Revision 1 adds observable negative-FCF classes, minimum evidence/history,
maintenance-vs-growth capex, projection bands, abnormal-margin categories,
WACC-clamp/normalization, and a calibration policy (§6, lines 720–807).

Remaining gaps:

- Capex thresholds/classes are not numerically specified in Revision 1; the
  original 0.70/1.00 thresholds are not restated, and the registry has codes
  without exact thresholds.
- Projection bands are explicitly provisional; calibration data/acceptance
  criteria are not complete.
- Abnormal-margin criteria for temporary compression/restructuring/acquisition/
  divestiture/cyclicality are descriptive, not fully observable/testable.
- Negative-FCF “credible path” and normalized FCF derivation lack exact
  evidence/tests.
- WACC-clamp materiality is provisional and not calibrated.
- False-Rejected cases are named in the regression requirements but not given
  executable expected outcomes.

**Required amendment:** Add exact threshold/class tables (with calibration
status), observable criteria, and concrete false-Rejected regression cases.

### P1-2 — Warning taxonomy/registry

**Verdict: PARTIALLY RESOLVED.**

The registry (§7, lines 808–903) is comprehensive for many codes, but:

- `GateSeverity` lacks `NOT_APPLICABLE`; registry rows use it.
- `UNSUPPORTED_MODEL` and `INDUSTRY_NOT_APPLICABLE` have inconsistent/dual
  severities.
- `TERMINAL_VALUE_INFLATED` and `SHARE_BASIS_MISMATCH` have dual
  conditional/unconditional severities.
- Mapping-table codes `EVIDENCE_MAPPING_AMBIGUOUS`, `EVIDENCE_MAPPING_REFUSED`,
  and `EVIDENCE_MAPPING_UNKNOWN` (lines 478–480) are not in the registry; generic
  `EVIDENCE_TEMPORAL_*`, `EVIDENCE_PROVENANCE_*`, `EVIDENCE_CONFLICT_*` codes are
  also not registered.
- `TV_SHARE_HIGH` says “block if policy threshold” without a defined threshold.

**Required amendment:** Make the registry the single source of stable codes;
align severity with the enum; define every code used in mappings; resolve dual
severities; define the TV-share policy threshold.

### P1-3 — Cross-gate scenarios

**Verdict: PARTIALLY RESOLVED.**

All 12 original scenarios appear in §8.1 (lines 906–921), but expected outcomes
are two-valued ranges (`REFUSED`/`UNQUALIFIED`, `UNQUALIFIED`/`REFUSED`) rather
than one deterministic status. This is not executable as a test expectation.

**Required amendment:** For each scenario, specify the exact final status,
`enterprise_status`/`per_share_status`, blocking/warning codes, and gate
precedence.

### P1-4 — Regression completeness

**Verdict: PARTIALLY RESOLVED.**

§8.2 (lines 923–937) is a requirements list, not a concrete test matrix. The
traceability matrix references R-FQE-01..06, R-EVID-01..10, R-ENT-01..08,
R-STATE-01..10, R-FIN-01..20, R-WARN-01..08, R-CG-01..12, R-REG-01..20,
R-MIG-01..08, R-THR-01..10, R-HARNESS-01..04, R-STATUS-01..06, but none of these
test IDs are defined with inputs/expected/actual.

**Required amendment:** Provide a concrete regression test matrix with IDs,
mutation/stage, expected final status/codes, baseline/restore, contamination,
reproducibility, and public path.

### P1-5 — M1–M5 compatibility and migration

**Verdict: PARTIALLY RESOLVED.**

Revision 1 maps the main M1–M5 enums and adds migration requirements, but:

- No exact backward-compatible schema/defaults for `ValuationResult`/`TickerFacts`.
- No exact deprecation/removal path or renderer enforcement test.
- No proof that legacy consumers cannot treat solver `SOLVED` as qualified beyond
  documentation and a migration statement.
- Context trust/capability and cross-process reconstruction remain underspecified
  (P0-2).

**Required amendment:** Define schema/defaults/deprecation/renderer enforcement
tests and the exact legacy migration contract.

### P1-6 — Industry completeness

**Verdict: RESOLVED.**

§9.1 (lines 941–956) covers all 11 GICS sectors, including Health Care,
Communication Services, and Materials, and distinguishes methodology from data
insufficiency.

### P1-7 — Threshold justification/sensitivity

**Verdict: PARTIALLY RESOLVED.**

The universal 10% share threshold is replaced by a better policy (§4.5), and
projection/WACC thresholds are labeled provisional with a calibration protocol.
However, exact capex thresholds, share materiality bands, quote freshness, and
projection/WACC calibration acceptance criteria remain incomplete or empirical.

**Required amendment:** Add the exact threshold table, calibration data basis,
boundary tests, and sensitivity acceptance criteria; keep provisional labels
explicit until calibrated.

### P1-8 — Status/display semantics

**Verdict: PARTIALLY RESOLVED.**

The six final statuses and `enterprise_status`/`per_share_status` are defined, but:

- `APPROXIMATE` enterprise-only has no explicit `enterprise_only` flag.
- `FinalQualification` allows `value_per_share`/`enterprise_value` fields even
  when the corresponding status is unqualified; the contradiction list does not
  cover every combination.
- Renderer display rules for `UNQUALIFIED`/`APPROXIMATE` per-share are not fully
  specified.

**Required amendment:** Add explicit enterprise-only/per-share display flags,
value-nullability rules, and renderer tests.

### P1-9 — Exception/unknown handling

**Verdict: PARTIALLY RESOLVED.**

Exception/unknown/partial/serialization failure are covered in §5.3, but the
`GateSeverity`/`GateStatus` inconsistency and optional/missing gate behavior
remain (P0-4).

**Required amendment:** Complete the enum mapping and optional/missing gate rules.

### Harness — T19 disproven claims

**Verdict: PARTIALLY RESOLVED.**

§8.2 requires negative controls for `currency_mismatch` (production order) and
`heavy_capex` (`capex` field), which is correct. However, no concrete test
definitions/IDs/expected outcomes are provided; the harness contract is a
requirement, not an executable regression matrix.

**Required amendment:** Add exact negative-control test cases and expected
results, and assert the old harness-order/wrong-field variants fail.

## 5. Adversarial counterexamples and results

| Counterexample | Expected by contract | Actual contract sufficiency | Verdict |
|---|---|---|---|
| Fabricated `FinalQualification` injected into `ValuationResult` | Rejected; FQE-only issuance | No sealed constructor/issuer/signature; dataclass is freely constructible | P0-1 gap |
| Fabricated `QualificationContext` with builder ID/capability token | Rejected; builder-only | No private constructor/allowlist/key; caller can construct | P0-2 gap |
| Context reused with different valuation inputs | Rejected via input hash | Hash field set/canonicalization not exact; no nonce/request binding | P0-2/P1 gap |
| Old-schema context | Rejected | Version check described; exact compatibility matrix absent | P1 gap |
| Unauthorized builder | Rejected | Builder allowlist not defined | P0-2 gap |
| Stale/inconsistent cutoff | Rejected | Cutoff mapping exists; expiry/clock semantics partial | P1 gap |
| Missing/unknown M1–M5 status | Rejected | Mapping covers main enums; generic/missing codes not fully registered | P1 gap |
| Serialization loses provenance | Rejected | Serialization fields listed; round-trip/reconstruction not defined | P1 gap |
| MAC verification failure | Rejected | MAC described; key ownership/rotation/process boundary absent | P0-2 gap |
| Capability replay/cross-request reuse | Rejected | No nonce/request ID; context hash not fully canonicalized | P1 gap |
| Missing debt/cash/lease/minority in EV | Block enterprise-only | EV bridge component list; absence semantics/double-count not defined | P0-3 gap |
| Mixed-currency capital structure | Block | Currency requirement stated; bridge formula/verification not exact | P0-3 gap |
| Invalid EV but valid per-share | Block enterprise-only | No independent EV verification API | P0-3 gap |
| Invalid per-share but valid EV | Allow enterprise-only | `QUALIFIED_MARKET_EV` source/verification not exact | P0-3 gap |
| Later passing gate after blocking gate | Prior block persists | Precedence says no erasure | Resolved |
| Unknown warning + valid solver | Refuse/unqualified | Registry says unknown fails closed | Resolved (policy) |
| Mandatory gate exception | Refuse | `GATE_EXCEPTION`/ERROR → REFUSED | Resolved |
| Partial gate execution | Refuse | PARTIAL → REFUSED | Resolved |
| Serialization failure | Refuse | SERIALIZATION_FAILURE → REFUSED | Resolved |
| Legacy `SOLVED` + downstream block | Refuse/unqualified | Solver diagnostic; block wins | Resolved (policy) |
| `APPROXIMATE`→`QUALIFIED` | No promotion | Re-evaluation required | Resolved (policy) |
| `GateStatus.NOT_APPLICABLE` + `GateSeverity` | Deterministic | `NOT_APPLICABLE` not a severity; registry uses it | P0-4/P1 gap |
| Enterprise-only + conditional limitation | Deterministic status | No explicit enterprise-only approximate flag | P1 gap |
| Cross-gate two-valued expected status | Deterministic | Slash-separated alternatives | P1 gap |

## 6. Internal consistency findings

1. **`GateSeverity` vs registry:** `GateSeverity` (lines 631–638) lacks
   `NOT_APPLICABLE`, but registry rows at lines 870/879 use `NOT_APPLICABLE`.
2. **Dual severities:** `SHARE_BASIS_MISMATCH` (line 836), `TERMINAL_VALUE_INFLATED`
   (line 866), and `UNSUPPORTED_MODEL` (line 870) have two severities; the
   blocking policy is not deterministic.
3. **Unregistered codes:** `EVIDENCE_MAPPING_AMBIGUOUS`, `EVIDENCE_MAPPING_REFUSED`,
   `EVIDENCE_MAPPING_UNKNOWN` (lines 478–480) and generic `EVIDENCE_TEMPORAL_*`,
   `EVIDENCE_PROVENANCE_*`, `EVIDENCE_CONFLICT_*` codes are not in the registry.
4. **Undefined test IDs:** Traceability (lines 974–988) references R-* IDs that
   are not defined in §8.2.
5. **`FinalQualification` value nullability:** The schema (lines 89–117) allows
   `enterprise_value`/`value_per_share` without an explicit rule tying them to
   `enterprise_status`/`per_share_status`; the contradiction list covers only
   some combinations.
6. **Enterprise-only approximate:** `FinalStatus.APPROXIMATE` with
   `enterprise_only_eligible=True` is not explicitly defined; no
   `enterprise_only` display flag.
7. **Hash canonicalization:** `content_hash`/`context_hash`/`input_hash` lack an
   exact canonicalization algorithm/version/field set.
8. **Context trust:** `capability_token: object` and builder ID are not backed by
   a private constructor, allowlist, key ownership, rotation, or process-boundary
   verification.
9. **FQE trust:** `FinalQualification` is a freely constructible dataclass; no
   issuer seal/signature; `ValuationResult`/`TickerFacts` can be fabricated.
10. **String-typed status fields:** `PriceBasisAssessment.status`,
    `FinancialQualificationResult.*`, and `WarningRecord.serialization` are free
    strings, not enums; implementations can diverge.
11. **Optional/missing gates:** `GateResult.required` exists but the behavior for
    a missing optional gate is undefined.
12. **Cross-gate determinism:** Expected statuses are ranges, not single values.

## 7. False-Solved and False-Rejected risk assessment

### False-Solved

- **Confirmed contract risk:** fabricated `FinalQualification` / `ValuationResult`
  (P0-1); fabricated `QualificationContext` (P0-2); incomplete enterprise EV
  bridge (P0-3); `GateSeverity`/registry inconsistency (P0-4/P1); enterprise-only
  approximate ambiguity (P1).
- **Mitigated:** solver status is diagnostic; precedence/no-erasure; unknown
  warning/exception/partial/serialization fail closed; `DATA_QUALITY_WARNING`
  cannot pass as qualified; `QUALIFIED_ENTERPRISE_ONLY` requires independent EV
  intent.
- **Residual:** trust-boundary/enforcement gaps mean a false-Solved path remains
  possible until the required amendments are implemented and tested.

### False-Rejected

- **Risk:** negative FCF/capex/projection/abnormal-margin thresholds and
  calibration can reject viable capex-heavy/cyclical/restructuring companies.
- **Mitigation:** Revision 1 explicitly avoids blanket negative-FCF rejection;
  adds temporary/cyclical/capex/approximate paths; defines provisional
  calibration bands; names false-Rejected regression requirements.
- **Residual:** exact thresholds, observable criteria, and executable
  false-Rejected tests are incomplete; this is a P1 amendment, not a confirmed
  production false-Rejected defect.

## 8. Remaining empirical calibration questions

- Projection-caliber bands by sector/maturity/cycle (provisional 25/50, 50/100,
  75/150).
- WACC-clamp materiality (25 bps/0.5 pp vs 50 bps/1 pp).
- Share-count materiality/reconciliation calibration (the universal 10% is
  removed; exact band remains).
- Quote freshness for `QUALIFIED` per-share (1 trading day/3 calendar days).
- Capex thresholds/classes (maintenance/growth/structural/temporary).
- Missing-history minimum (3/5 years) by industry.
- Negative-FCF normalized-FCF evidence and “credible path” criteria.

## 9. Remaining source-level verification requirements

- FQE call-site wiring in `ValuationPipeline.run`, `benchmark.collector.collect`,
  `ModelRouter.run_all`, `ValuationModel.run`, `ReverseDCFModel.run`,
  `reporting/dashboard`, Telegram, batch, fallbacks.
- Sealed `FinalQualification`/`ValuationResult`/`TickerFacts` issuance and
  constructor/type enforcement.
- Sealed `QualificationContext` builder, allowlist, key ownership/rotation,
  process-boundary verification, replay/nonce, canonicalization.
- Enterprise-value bridge implementation and independent `QUALIFIED_MARKET_EV`
  verification.
- Serialization round-trip and legacy migration.
- Concrete regression test IDs/expected results.

## 10. Complete traceability matrix

| Role B finding | Revision 1 section | Verdict | Required amendment/test |
|---|---|---|---|
| P0-1 FQE enforcement | §2 WP1, lines 47–344 | PARTIALLY RESOLVED | Seal FQE result; constructor/type enforcement; R-FQE-01..06 definitions |
| P0-2 Evidence context | §3 WP2, lines 346–512 | PARTIALLY RESOLVED | Seal context; builder allowlist/key/rotation/process/replay/canonicalization; R-EVID-01..10 |
| P0-3 Enterprise-only | §4 WP3, lines 513–613 | PARTIALLY RESOLVED | EV bridge schema/formulas/absence/double-count/independent EV; R-ENT-01..08 |
| P0-4 State machine | §5 WP4, lines 614–719 | PARTIALLY RESOLVED | Complete GateStatus/GateSeverity mapping; optional/missing; enterprise-only approximate; R-STATE-01..10 |
| P1-1 Financial calibration | §6 WP5, lines 720–807 | PARTIALLY RESOLVED | Exact thresholds/observable criteria/false-Rejected tests; R-FIN-01..20, R-FR-01..08 |
| P1-2 Warning registry | §7 WP6, lines 808–903 | PARTIALLY RESOLVED | Align severity; register missing codes; resolve dual severities/TV threshold; R-WARN-01..08 |
| P1-3 Cross-gate | §8.1, lines 906–921 | PARTIALLY RESOLVED | Single deterministic expected status/codes per scenario; R-CG-01..12 |
| P1-4 Regression | §8.2, lines 923–937 | PARTIALLY RESOLVED | Concrete test matrix with IDs/inputs/expected/actual; R-REG-01..20 |
| P1-5 M1–M5 migration | §3/§9.2, lines 346–512/957–968 | PARTIALLY RESOLVED | Exact schema/defaults/deprecation/renderer enforcement; R-MIG-01..08 |
| P1-6 Industry | §9.1, lines 941–956 | RESOLVED | None |
| P1-7 Thresholds | §4.5/§6.6, lines 580–613/800–807 | PARTIALLY RESOLVED | Calibration table/boundary/sensitivity; R-THR-01..10 |
| P1-8 Status/display | §2.4/§5.4, lines 285–314/698–719 | PARTIALLY RESOLVED | Enterprise-only display flag; value nullability; renderer tests; R-STATUS-01..06 |
| P1-9 Exception/unknown | §5.3, lines 666–697 | PARTIALLY RESOLVED | Complete enum/optional-gate mapping; R-STATE-07..10 |
| Harness | §8.2, lines 923–937 | PARTIALLY RESOLVED | Exact negative-control tests; R-HARNESS-01..04 |
| Internal consistency | Whole document | PARTIALLY RESOLVED | Fix enum/registry/hash/nullability/undefined-test-ID gaps |
| False-Solved | §2–§5 | PARTIALLY RESOLVED | Sealing/enforcement/EV bridge; tests |
| False-Rejected | §6/§8.2 | PARTIALLY RESOLVED | Observable thresholds/calibration/false-Rejected tests |

## 11. Required amendments (precise)

1. **Seal the final result:** FQE-only `FinalQualification` issuance with a private
   capability/token or signature; make `ValuationResult`/`TickerFacts` require the
   sealed object; reject fabricated/legacy final objects; test direct
   construction, injection, subclassing, and serialization reconstruction.
2. **Seal the evidence context:** private `QualificationContext` issuance;
   builder allowlist; key ownership/rotation; process-boundary verification;
   nonce/replay protection; canonicalization/hash version; cross-process
   reconstruction; forged/modified/replayed/stale/old-schema tests.
3. **Define the enterprise EV bridge:** `EnterpriseValueBridge` schema, formulas,
   sign conventions, absence semantics, double-count guards, independent
   recomputation, and exact `QUALIFIED_MARKET_EV` source/verification; define
   enterprise-only approximate status; exact share reconciliation algorithm.
4. **Complete the state machine/registry:** add `NOT_APPLICABLE` to
   `GateSeverity` or remove it; resolve dual severities; register every code used
   in mappings; define optional/missing gates; define enterprise-only approximate;
   make cross-gate expected statuses single-valued.
5. **Calibrate financial rules:** exact capex thresholds/classes, projection
   bands, abnormal-margin criteria, WACC materiality, negative-FCF observable
   criteria, and false-Rejected tests.
6. **Define the concrete regression matrix:** IDs, stage/mutation, inputs,
   expected/actual, baseline/restore, contamination, reproducibility, all public
   paths, serialization round-trip, cutoff integrity, false-Solved/false-Rejected,
   and the two harness negative controls.
7. **Define migration/backward compatibility:** exact `ValuationResult`/
   `TickerFacts` schema/defaults, deprecation, renderer enforcement, and tests
   preventing legacy `SOLVED` from being shown as qualified.
8. **Define canonicalization/versioning:** content/context/input hash algorithms,
   field sets, versions, and key/trust-boundary operations.

## 12. Implementation authorization decision

**Phase 2 implementation remains unauthorized pending explicit project-owner
approval.**

This second independent review is an acceptance decision on the contract only.
It is not production readiness and not authorization to modify production code.
The contract must first be amended for the required P0/P1 gaps above and
independently re-reviewed. Even after a successful re-review, Phase 2 may begin
only with explicit project-owner approval.

## 13. Final statement

Revision 1 is a substantial improvement and is directionally safe, but it is not
yet implementation-ready. The remaining gaps are concentrated in enforceable
trust boundaries (FQE/context sealing), enterprise EV verification, enum/registry
consistency, and executable regression/test definitions. The architecture is
fundamentally sound; the verdict is **ACCEPT WITH REQUIRED AMENDMENTS**.

No production source, test, qualification gate, original contract, or prior
review artifact was modified. No commits or pushes were made; `main` was
untouched; T19 and T20 Phase 0 artifacts were preserved.
