# T20 PHASE 1 — ROLE B INDEPENDENT QUALIFICATION CONTRACT REVIEW

## Executive verdict

# ACCEPT WITH REQUIRED AMENDMENTS

The proposed architecture is sound: it correctly identifies the shared T19 root
causes, defines a single final qualification authority, preserves M1–M5 intent,
distinguishes negative-FCF cases, and includes production-order adversarial
testing. However, the contract is not yet safe to implement without material
amendments. The most serious gaps are:

1. **The Final Qualification Engine is declared authoritative but not made
   enforceable** — no concrete API, mandatory call sites, or result field is
   specified, so direct/model/collector/reporting paths can still expose a
   solver-level `SOLVED`.
2. **M1–M5 production evidence integration is underspecified** — the builder is
   named, but its interface, call sites, anti-forgery properties, status mapping,
   and serialization are not defined.
3. **`QUALIFIED_ENTERPRISE_ONLY` lacks independent enterprise-value/capital-
   structure requirements**, so an unverified per-share basis could contaminate a
   supposedly qualified enterprise-only result.
4. **Gate ordering/aggregation is not a complete state machine** — unknown
   statuses, exceptions, partial results, `REFUSAL` vs `UNCONDITIONAL_BLOCK`, and
   `APPROXIMATE`→`QUALIFIED` transitions are not fully specified.
5. **The 10% market-vs-TTM share threshold and several financial thresholds lack
   documented rationale, boundary cases, and sensitivity analysis.**

The architecture is not fundamentally flawed; it is incomplete at the
enforcement/interface boundary. The verdict is therefore **ACCEPT WITH REQUIRED
AMENDMENTS**, not ACCEPT.

**Implementation-readiness decision: NO — T20 Phase 2 implementation must not
begin until the contract is amended and independently re-reviewed.**

This is a contract review only. No production source, test, qualification gate,
or contract was modified.

## 1. Baseline and integrity verification

| Item | Value |
|---|---|
| Current branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Contract under review | `docs/audit/T20_PHASE1_QUALIFICATION_CONTRACT.md` (696 lines) |
| T20 Phase 0 | `docs/audit/T20_PHASE0_ROOT_CAUSE_CONSOLIDATION.md` present |
| T19 artifacts | `docs/audit/T19_50_STOCK_TRIAL/` (19 files preserved) |
| Source/test modifications | none detected |

The contract under review is the only new T20 Phase 1 artifact; no production
source, tests, or gates were changed. The T19 and T20 Phase 0 artifacts were
preserved.

### M1–M5 interfaces independently inspected

| Interface | Exact location |
|---|---|
| `QualificationStatus` | `analysis/valuation_qualification.py:56` |
| `QualifiedInputs` | `analysis/valuation_qualification.py:129` |
| `qualify_fact` | `analysis/valuation_qualification.py:202` |
| `QualifiedSnapshot` | `analysis/historical_evidence_snapshot.py:485` |
| `require_qualified` | `analysis/historical_evidence_snapshot.py:551` |
| `compose_snapshot` | `analysis/historical_evidence_snapshot.py:917` |
| `PitCutoffReasonCode` | `data/pit_cutoff_resolver.py:63` |
| `CutoffStatus` | `data/pit_cutoff_resolver.py:125` |
| `FilingFactReasonCode` | `data/filing_facts.py:76` |
| `FilingFactObservation` | `data/filing_facts.py:341` |
| `ConceptReasonCode` | `data/sec_concept_resolver.py:96` |
| `MappingStatus` | `data/sec_concept_resolver.py:191` |
| `MappingDecision` | `data/sec_concept_resolver.py:1341` |

The contract asserts preservation of these semantics but does not define a
mapping from their statuses to the new qualification codes/statuses (P0-2, P1-5).

## 2. Contract completeness assessment — RC-1 through RC-6

| Contract | Coverage | Material gap | Assessment |
|---|---|---|---|
| RC-1 Solved Eligibility | Strong condition taxonomy and warning semantics (§3, lines 52–128) | Observable criteria for negative-FCF structural/temporary/ambiguous are not defined; heavy capex does not distinguish growth vs maintenance; `GateSeverity`/`GateStatus`/`REFUSAL` mappings are incomplete | Partially complete; P1 amendments |
| RC-2 Price Basis | Strong quote/timestamp/currency/share rules (§4, lines 130–193) | 10% market-vs-TTM share threshold lacks data-basis/boundary/sensitivity; enterprise-only independent EV/capital structure is undefined | Material gap; P0-3 |
| RC-3 Evidence Integration | Correct intent: mandatory builder, missing-context fail-closed, no optional default (§5, lines 195–282) | Exact builder/context interfaces, call sites, anti-forgery, M1–M5 status mapping, cutoff/source timestamp mapping, serialization are absent | Material gap; P0-2 |
| RC-4 Financial Qualification | Comprehensive rule list and threshold rationale (§6, lines 283–394) | Growth vs maintenance capex, sector/maturity/cycle sensitivity, temporary margin compression/restructuring/acquisitions, WACC-clamp calibration, normalization concealment | P1 amendments |
| RC-5 Final Qualification Engine | Correct single-authority principle, gate order, final status taxonomy (§7, lines 395–482) | No concrete FQE API, mandatory call sites, `FinalQualification` result field, exception/unknown/partial-result handling, full aggregation/state machine | Material gap; P0-1/P0-4 |
| RC-6 Test Harness | Correct production-order/correct-field requirements; explicit currency/heavy-capex corrections (§9, lines 508–540) | No explicit negative controls to prove the old harness-order/wrong-field mistakes fail; coverage of all public paths/serialization/round-trip missing | P1 amendments |

## 3. P0 findings

### P0-1 — Final Qualification Engine is not enforceable or authoritative in the contract

- **Contract location:** §7, lines 395–482; especially “The final qualification
  engine (FQE) is the only component…” (line 397), gate order (lines 403–420),
  contradiction prevention (lines 450–459), `FinalQualification` fields (lines
  465–482).
- **Source/interface reference:** `models/reverse_dcf.py:1196`
  (`data_quality_blocking=mixed`), `models/reverse_dcf.py:1235`
  (`UNAVAILABLE_NO_EVIDENCE`), `models/base.py:2284`
  (`apply_price_basis_gate`), `benchmark/collector.py:372`
  (`ModelRouter().run_all`), `telegram_bot/telegram_bot.py:162`
  (`router.run_all`), `models/router.py:54` (`run_all` signature).
- **Reasoning:** The contract says the FQE is the sole authority, but it does not
  specify a concrete FQE function/class, a mandatory call site, or a
  `FinalQualification` field on `ValuationResult`/`TickerFacts`. The existing
  production paths can still return `ValuationResult.status = SOLVED`; a direct
  `ReverseDCFModel.run` call can bypass the FQE; a renderer/collector can read the
  solver status. The contract’s “must reject/flag” contradiction list has no
  enforcement mechanism.
- **Expected:** every public production path (main pipeline, benchmark/collector,
  Telegram, dashboard, batch, direct model API) returns a `FinalQualification`;
  no path can emit `QUALIFIED` without all mandatory gates; no renderer may use
  `SolverStatus` as the final production status.
- **Actual:** the contract defines a data structure and principles, not an
  enforceable interface or call graph.
- **Required correction:** specify `FinalQualificationEngine.evaluate(...)` (or
  equivalent) with inputs/outputs; make it a mandatory call in
  `ValuationModel.run`/`ModelRouter.run_all`/`ValuationPipeline.run`/
  `benchmark.collector.collect`; add `ValuationResult.final_qualification` and
  `TickerFacts.final_qualification`; deprecate solver status as final; direct
  model API without FQE returns `UNQUALIFIED`/`REFUSED`; add enforcement tests.
- **Severity rationale:** P0 — without this, the false-Solved class can survive
  implementation even if the gate logic is correct.

### P0-2 — Mandatory M1–M5 evidence integration is underspecified

- **Contract location:** §5, lines 195–282; builder at line 199; missing-context
  behavior at 245–254; public API at 255–265; fallback at 266–275; serialization
  at 276–282.
- **Source/interface reference:** `QualificationStatus`
  (`analysis/valuation_qualification.py:56`), `QualifiedSnapshot`
  (`analysis/historical_evidence_snapshot.py:485`), `require_qualified` (line
  551), `compose_snapshot` (line 917), `PitCutoffReasonCode`
  (`data/pit_cutoff_resolver.py:63`), `CutoffStatus` (line 125),
  `FilingFactObservation` (`data/filing_facts.py:341`), `MappingDecision`
  (`data/sec_concept_resolver.py:1341`).
- **Reasoning:** The contract names a `ProductionQualificationContextBuilder` but
  does not define its exact interface, ownership, construction point, or
  anti-forgery properties. It does not specify how `QualificationStatus`
  (`QUALIFIED`/`MISSING_EVIDENCE`/`REJECTED`/`UNRESOLVED`) maps to final status,
  how `PitCutoffReasonCode`/`FilingFactReasonCode`/`MappingStatus` map to
  `QualificationCode`, or how the `QualifiedSnapshot` capability prevents a
  caller from forging/weakening the context. It does not define the context hash,
  version, or exact serialization. A caller-provided context could still be
  incomplete or forged.
- **Expected:** a sealed, versioned `QualificationContext` produced only by the
  builder; every production entry point uses it; missing/rejected/unresolved/
  malformed context fails closed; no optional `None` default; context hash and
  provenance serialized; M1–M5 statuses mapped to final codes.
- **Actual:** design-level intent only; no enforceable interface or status
  mapping.
- **Required correction:** define `QualificationContext`/builder signatures and
  call sites; add a capability/hash/version anti-forgery contract; add a mapping
  table from M1–M5 statuses to `QualificationCode`/final status; require the
  builder in `ValuationPipeline.run`/`benchmark.collector.collect`/direct public
  APIs; add tests for missing/forged/weakened context.
- **Severity rationale:** P0 — evidence qualification is the T19 RC-3 root cause;
  without exact integration, the current `UNAVAILABLE_NO_EVIDENCE` bypass can
  persist.

### P0-3 — `QUALIFIED_ENTERPRISE_ONLY` lacks independent enterprise-value and capital-structure requirements

- **Contract location:** §4.3, lines 167–193; `target_ev_basis` at 185–193;
  market-vs-TTM share threshold at 146–149 and 163.
- **Source/interface reference:** `models/reverse_dcf.py:465–466` (`price ×
  shares` target), `models/base.py:2284` (`apply_price_basis_gate`), the existing
  equity bridge/EV bridge requirements (debt, cash, minority, preferred, leases,
  other claims).
- **Reasoning:** The contract allows `QUALIFIED_ENTERPRISE_ONLY` when
  `target_ev_basis=QUALIFIED_MARKET_EV`, but it does not define how a
  `QUALIFIED_MARKET_EV` is independently established, verified, or protected from
  the unverified per-share price/share basis. It does not specify enterprise
  capital-structure inputs (debt, cash, minority interest, preferred equity,
  leases, other claims), currency consistency, evidence provenance/cutoff, or
  market-data/share-count dependencies. A per-share failure could be relabeled
  enterprise-only without an independent EV.
- **Expected:** enterprise-only qualification has its own fully qualified EV
  bridge and evidence; the target EV source/basis is independently verified; an
  unverified per-share basis cannot contaminate it; capital structure/currency are
  explicit.
- **Actual:** `QUALIFIED_MARKET_EV` is a label without a verification contract;
  the 10% share threshold is asserted without rationale/data-basis/boundary/
  sensitivity.
- **Required correction:** define `EnterpriseValueBasis` and EV bridge
  requirements; specify the independent EV source and verification; require
  debt/cash/minority/preferred/leases/other claims and currency; add
  contamination tests; document the 10% threshold’s data basis, boundary cases,
  and sensitivity, or replace it with a justified policy.
- **Severity rationale:** P0 — enterprise-only can become a new false-qualified
  path if the EV is not independently verified.

### P0-4 — Gate ordering/aggregation/precedence is not a complete state machine

- **Contract location:** §7.2–7.5, lines 403–459; gate order at 403–420; status
  taxonomy at 421–435; precedence at 437–448; contradiction list at 450–459.
- **Source/interface reference:** `models/solved_eligibility.py:62–67`
  (`_SOLVING_VERDICTS`), `:115` (`no_blocking_data_quality`),
  `models/reverse_dcf.py:1196`, `models/base.py:2305` (non-blocking
  `UNVERIFIABLE`).
- **Reasoning:** The contract lists a gate order and a precedence narrative, but
  it does not provide a complete mapping of `GateStatus` (`PASS`, `WARN`,
  `CONDITIONAL`, `BLOCK`, `INSUFFICIENT`, `NOT_APPLICABLE`) and `GateSeverity`
  (`INFO`, `WARNING`, `CONDITIONAL_BLOCK`, `UNCONDITIONAL_BLOCK`, `REFUSAL`) to
  final status. It does not define unknown status/warning handling, exception
  handling, partial-result handling, or a transition that prevents
  `APPROXIMATE` from becoming `QUALIFIED` after a later gate. `REFUSAL` and
  `UNCONDITIONAL_BLOCK` are both present but not reconciled. The current
  `solved_eligibility` inside the solver before the price gate is acknowledged
  (line 417) but no concrete refactor interface is specified.
- **Expected:** a deterministic state-transition table and aggregation algorithm;
  every blocking gate executes before final status; one gate cannot erase
  another; unknown/exceptions fail closed; `APPROXIMATE` cannot silently become
  `QUALIFIED`.
- **Actual:** high-level order/precedence, not a complete state machine.
- **Required correction:** add the full `GateStatus`/`GateSeverity` mapping,
  unknown/exception/partial-result rules, `REFUSAL` vs `UNCONDITIONAL_BLOCK`
  semantics, `APPROXIMATE`→`QUALIFIED` prevention, and an explicit transition
  table; add tests.
- **Severity rationale:** P0 — aggregation/ordering defects can produce a
  qualified result despite a blocking gate.

## 4. P1 findings

### P1-1 — Financial qualification lacks observable classification and sector/cycle sensitivity

- **Contract:** §3.4 (lines 119–128), §6.1–6.8 (lines 285–394).
- **Finding:** Negative FCF structural/temporary/ambiguous is defined
  conceptually, not with observable inputs/thresholds/evidence. Heavy capex does
  not distinguish growth capex, maintenance capex, temporary investment cycles,
  structurally capital-intensive businesses, or inconsistent/incomplete capex
  reporting. The 50% projection mismatch is not sector/maturity/cycle sensitive.
  Abnormal margin/missing history rules do not address temporary compression,
  restructuring, acquisitions, cyclicality, or incomplete historical periods.
  WACC clamp materiality (50 bps/1 pp) and normalization concealment are not
  calibrated.
- **Expected:** observable rules with industry/cycle segmentation and explicit
  false-rejected tests.
- **Required correction:** add observable criteria, sector/maturity/cycle
  policies, and false-rejected regression cases; justify thresholds.

### P1-2 — Warning taxonomy is under-specified

- **Contract:** §3.3, lines 107–117; condition table lines 72–105.
- **Finding:** “Informational” and “non-blocking” are not operationally distinct;
  the known-warning registry is incomplete; aggregation/serialization determinism
  is asserted but not defined. Unknown warnings fail closed (good), but known
  warnings may be under-classified.
- **Required correction:** complete warning registry, severity mapping,
  aggregation/serialization algorithm, and tests.

### P1-3 — Cross-gate matrix omits required scenarios

- **Contract:** §10, lines 541–576.
- **Missing explicit scenarios:** negative FCF + unverified price basis; heavy
  capex + abnormal margins; qualified evidence + invalid share count; valid price
  + missing evidence; WACC clamp + extreme projection; mixed currencies +
  normalization; enterprise-only + invalid capital structure; historical cutoff
  violation + valid financial data; unknown warning + otherwise qualified solver;
  exception during a mandatory gate; fallback API + missing context; solver
  `Solved` while a downstream gate blocks.
- **Required correction:** add each scenario with expected final status, gate
  codes, and a no-single-gate-bypass assertion.

### P1-4 — Regression matrix is incomplete

- **Contract:** §11, lines 581–615.
- **Finding:** The matrix has 30 cases but lacks all public API paths,
  serialization round-trip, historical cutoff integrity, explicit false-rejected
  cases, production-order coverage for every mutation, cross-test contamination
  assertions, and exact negative controls proving the old harness-order/wrong-field
  mistakes fail. R-08/R-09 correct the two T19 claims but do not require a
  negative control.
- **Required correction:** expand the matrix; add round-trip, cutoff, false-
  rejected, contamination, reproducibility, and harness negative controls.

### P1-5 — M1–M5 compatibility/migration is underspecified

- **Contract:** §2 (lines 36–50), §5 (lines 195–282), §12 (lines 616–632).
- **Finding:** No mapping table from `QualificationStatus`, `QualifiedSnapshot`,
  `PitCutoffReasonCode`, `FilingFactReasonCode`, `MappingStatus`, or
  `ConceptReasonCode` to `QualificationCode`/final status. No anti-forgery,
  versioning, backward-compatibility, or legacy-consumer migration. The contract
  says “preserve” but does not define how.
- **Required correction:** add mapping/migration/versioning contract; prevent
  legacy consumers from treating solver `SOLVED` as production-qualified.

### P1-6 — Industry compatibility is incomplete/ambiguous

- **Contract:** §8, lines 483–507.
- **Finding:** Covers banks/insurers/REITs/payments/SaaS/biotech/utilities/energy/
  capital-intensive/consumer/industrial, but not Health Care, Communication
  Services, or Materials from the T19 universe. It does not consistently
  distinguish data insufficiency from methodology incompatibility per industry.
- **Required correction:** complete the matrix or state the scope explicitly;
  add per-industry data-vs-methodology semantics.

### P1-7 — Thresholds lack full justification and sensitivity analysis

- **Contract:** 10% share (lines 146–149, 163); heavy capex 0.70/1.00 (306, 311);
  projection 50%/100% (335, 340); missing history 3/5 years (350); WACC 50 bps/
  1 pp (364); quote freshness 1 trading day/3 calendar days (142).
- **Finding:** Some thresholds are labeled policy/calibration, but the contract
  does not provide data-basis analysis, boundary cases, or sensitivity. The 10%
  share threshold is explicitly challenged by the review brief and is not
  justified.
- **Required correction:** document data basis, boundary cases, and sensitivity;
  calibrate or replace the 10% threshold; add threshold regression cases.

### P1-8 — `APPROXIMATE`/`UNQUALIFIED`/`NOT_APPLICABLE`/`REFUSED` display semantics are partially ambiguous

- **Contract:** §7.3–7.5, lines 421–459.
- **Finding:** `APPROXIMATE` allows a per-share label, `UNQUALIFIED` is
  diagnostic, `REFUSED` has no number, `NOT_APPLICABLE` is methodology; but the
  display contract and `enterprise_status`/`per_share_status` enums are not
  defined. `QUALIFIED_ENTERPRISE_ONLY` with conditional limitations is not
  addressed.
- **Required correction:** define status enums, display rules, and enterprise/
  per-share status combinations.

### P1-9 — Exception and unknown-status handling is not specified

- **Contract:** §7, lines 403–459; §9, lines 508–540.
- **Finding:** No explicit rule for a gate raising an exception, an unknown
  `GateStatus`/`GateSeverity`, or a malformed `FinalQualification`; the
  contradiction list is not an exception path.
- **Required correction:** fail-closed exception handling, unknown enum handling,
  and serialization validation.

## 5. False Rejected analysis

| Rule | False-Rejected risk | Assessment |
|---|---|---|
| Negative FCF | Structural/temporary/ambiguous is conceptual; a viable capex-heavy or cyclical company could be refused if normalization evidence is unavailable. AMZN/TSLA are capex-driven; BA/MRNA are structural; the contract must distinguish them with observable inputs. | P1; no blanket auto-reject is stated, but classification is not operationalized. |
| Heavy capex | 0.70/1.00 thresholds do not distinguish growth vs maintenance capex, temporary cycles, structurally capital-intensive businesses, or inconsistent capex reporting. Utilities/energy/capital-intensive tech could be falsely refused. | P1; requires growth/maintenance split and sector/cycle policy. |
| Projection mismatch | 50% threshold may reject viable NFLX/GOOGL/META because of structural content amortization/AI capex; not sector/maturity/cycle sensitive. | P1; needs caliber-specific/sector policies and `APPROXIMATE` path. |
| Abnormal margins | Temporary compression, restructuring, acquisitions, cyclicality, and incomplete periods are not addressed; a temporary OI/revenue anomaly could be refused. | P1; needs temporary/restructuring exceptions. |
| Missing history | 3/5-year thresholds do not address acquisitions, restatements, or short-history high-growth companies; could refuse viable names. | P1; needs acquisition/restatement policy. |
| WACC clamp | Mechanically clamped WACC may still be `QUALIFIED` if “immaterial”; materiality is policy without calibration. A clamp can conceal model instability. | P1; needs materiality calibration and impact test. |
| Normalization | SBC/capex/NWC normalization can conceal rather than resolve a data-quality problem; provenance is required but not fully specified. | P1; needs provenance/evidence and no-concealment rule. |

No verified false-rejected production case is established by the contract alone;
these are implementation risks that require regression cases and calibration.
They are not P0.

## 6. M1–M5 compatibility assessment

- The contract correctly states that M1–M5 are preserved and that
  `QualifiedSnapshot` remains composer-only (lines 195–282).
- However, it does not define a mapping from the existing statuses:
  - `QualificationStatus` (`QUALIFIED`, `MISSING_EVIDENCE`, `REJECTED`,
    `UNRESOLVED`) → `QualificationCode`/final status;
  - `PitCutoffReasonCode`/`CutoffStatus` → cutoff/evidence codes;
  - `FilingFactReasonCode`/`FilingFactObservation` → provenance/fact codes;
  - `MappingStatus`/`ConceptReasonCode`/`MappingDecision` → mapping
    authorization codes.
- It does not define how a caller-provided `QualificationContext` is prevented
  from being forged or weakened, nor how `QualifiedSnapshot` capability is
  preserved across serialization/round-trip.
- It does not define versioning or backward compatibility for existing consumers.
- **Assessment:** M1–M5 intent is preserved, but the integration/migration
  contract is incomplete (P0-2, P1-5). No verified M1–M5 semantic weakening is
  present in the design, but the design does not prove non-weakening.

## 7. Gate ordering and precedence analysis

The contract’s gate order (§7.2, lines 403–420) is:

`G0 input integrity → G1 evidence → G2 price basis → G3 industry → G4 solver →
G5 financial → G6 solved eligibility → G7 FQE → G8 serialization`.

The order is directionally correct, but the contract does not define a complete
state-transition table. Independent expected transitions:

| Gate outcome | Expected final status |
|---|---|
| Methodology incompatible | `NOT_APPLICABLE` |
| Any unconditional block / insufficient mandatory input | `REFUSED` |
| Solver number exists; mandatory qualification failed; no approximate path | `UNQUALIFIED` |
| Conditional limitations allowed and disclosed | `APPROXIMATE` |
| Enterprise gates pass, per-share fails | `QUALIFIED_ENTERPRISE_ONLY` only if no conditional financial limitation; otherwise an enterprise-approximate status is needed (currently undefined) |
| All gates pass, per-share qualified | `QUALIFIED` |
| Unknown warning/status | `UNQUALIFIED`/`REFUSED` (fail closed) |
| Exception in a mandatory gate | `REFUSED` (fail closed) |
| `APPROXIMATE` then later gate passes | Must not become `QUALIFIED` without a full re-evaluation |

The contract does not define the last two rows, the `REFUSAL` vs
`UNCONDITIONAL_BLOCK` mapping, or the enterprise-only-with-conditional-limitations
case. These are P0/P1 gaps.

## 8. Cross-gate scenario results

| Scenario | Expected final status | Contract coverage | Gap |
|---|---|---|---|
| Negative FCF + unverified price basis | `REFUSED`/`UNQUALIFIED`; no per-share | RC-1 lines 76–78, 100; RC-2 157; matrix 546–557 | Combined case not explicit |
| Heavy capex + abnormal margins | `REFUSED` | RC-1 79–80, 87; matrix 554–555 | Combined case not explicit |
| Qualified evidence + invalid share count | `REFUSED`/`BLOCKED`; no per-share | RC-1 102; RC-2 145–146, 162; matrix 549 | Combined case not explicit |
| Valid price basis + missing evidence | `UNQUALIFIED`/`REFUSED` | RC-1 102; RC-2 134–151; matrix 546–548 | Combined case not explicit |
| WACC clamp + extreme projection mismatch | `REFUSED`/`UNQUALIFIED` | RC-1 83–86; matrix 557, 561–562 | “Extreme” threshold/combined case not explicit |
| Mixed currencies + normalization | `REFUSED`/`APPROXIMATE`? | RC-1 91; RC-4 382–394 | Interaction not explicit |
| Enterprise-only candidate + invalid capital structure | `UNQUALIFIED`/`REFUSED` | RC-2 167–193 | Capital structure undefined (P0-3) |
| Historical cutoff violation + valid financial data | `REFUSED` | RC-3 195–282; RC-1 | Cross-gate not explicit |
| Unknown warning + otherwise qualified solver | `UNQUALIFIED`/`REFUSED` | RC-1 82; matrix 566 | Covered |
| Exception during mandatory gate | `REFUSED` | RC-5 403–459 | Not explicit (P1-9) |
| Fallback API + missing qualification context | `UNQUALIFIED`/`REFUSED` | RC-3 255–274; matrix 571 | Partially covered |
| Solver `Solved` + downstream blocking gate | `UNQUALIFIED`/`REFUSED` | RC-5 437–459; matrix 573 | Partially covered |

## 9. Missing regression tests

The matrix (§11, lines 581–615) is a good start but missing:

1. All public API paths: `ValuationPipeline.run`, `benchmark.collector.collect`,
   `ModelRouter.run_all`, `ReverseDCFModel.run`, `reporting/dashboard`,
   `telegram_bot`, batch.
2. Serialization round-trip: `FinalQualification` → `ValuationResult`/
   `TickerFacts` → report/Telegram → reconstruction; no field loss.
3. Historical cutoff integrity: valid financial data but post-cutoff evidence;
   naive/malformed cutoff; source timestamp future/missing.
4. False-rejected cases: AMZN/TSLA capex-driven, utilities/energy/materials
   cyclical, NFLX/GOOGL/META structural caliber, temporary margin compression,
   acquisitions/short history.
5. Cross-gate scenarios in §8 above.
6. Production-order mutations for every case; baseline/restore; no cross-test
   contamination; deterministic reproducibility.
7. Negative controls proving the T19 `currency_mismatch` harness-order and
   `heavy_capex` wrong-field mistakes cannot recur.
8. `APPROXIMATE`→`QUALIFIED` transition prevention and unknown status/warning
   fail-closed tests.
9. `QUALIFIED_ENTERPRISE_ONLY` contamination tests (unverified per-share basis
   must not leak into EV).

## 10. Required contract corrections

1. **P0-1:** Add a concrete FQE API and mandatory call sites; add
   `FinalQualification` to `ValuationResult`/`TickerFacts`; deprecate solver status
   as final; make direct model API without FQE unqualified/refused; add
   enforcement tests.
2. **P0-2:** Define `QualificationContext`/`ProductionQualificationContextBuilder`
   signatures, ownership, call sites, capability/hash/version anti-forgery,
   M1–M5 status mapping, cutoff/source timestamp mapping, and serialization; no
   optional context.
3. **P0-3:** Define enterprise-only independent EV/capital-structure
   requirements; target EV source/verification; debt/cash/minority/preferred/
   leases/other claims; currency; evidence/cutoff; 10% share threshold
   rationale/data-basis/boundary/sensitivity or replacement; contamination tests.
4. **P0-4:** Add complete `GateStatus`/`GateSeverity` mapping, `REFUSAL` vs
   `UNCONDITIONAL_BLOCK`, unknown/exception/partial-result rules,
   `APPROXIMATE`→`QUALIFIED` prevention, and an explicit state-transition table.
5. **P1-1:** Operationalize negative FCF structural/temporary/ambiguous; growth
   vs maintenance capex; sector/maturity/cycle projection; abnormal margin/
   missing history; WACC clamp calibration; normalization.
6. **P1-2:** Complete warning registry/severity/aggregation/serialization.
7. **P1-3:** Add all missing cross-gate scenarios.
8. **P1-4:** Expand regression matrix (public paths, round-trip, cutoff,
   false-rejected, production-order, contamination, reproducibility, negative
   controls).
9. **P1-5:** Add M1–M5 mapping/migration/versioning and legacy-consumer
   protection.
10. **P1-6:** Complete industry matrix or state scope; per-industry data vs
    methodology semantics.
11. **P1-7:** Justify/calibrate thresholds; especially the 10% share threshold.
12. **P1-8/P2:** Define status enums/display rules and resolve naming
    (`APPROXIMATE` vs `QUALIFIED_WITH_LIMITATIONS`, `REFUSAL` vs
    `UNCONDITIONAL_BLOCK`).

## 11. Implementation-readiness decision

**May T20 Phase 2 implementation begin? NO.**

The architecture is sound, but the P0 amendments (FQE enforcement, M1–M5
integration, enterprise-only independence, gate aggregation/state machine) and
the P1 financial/threshold/test/migration amendments are material. Phase 2 must
not begin until the contract is amended and independently re-reviewed.

After the amendments and a successful Role B re-review, Phase 2 may begin under a
separate, explicit authorization. This review does not authorize implementation.

## 12. Verified defects vs hypothetical risks

- **Verified contract defects:** missing FQE enforcement/interface; missing exact
  M1–M5 context/status mapping/anti-forgery; missing enterprise-only capital
  structure/independent EV; incomplete gate aggregation/state machine; missing
  cross-gate/regression cases; threshold rationale absent. These are established
  by direct inspection of the contract.
- **Hypothetical risks requiring calibration:** actual false-rejected rates under
  the proposed thresholds; live/frozen quote timestamp availability; evidence
  context data availability; sector/cycle threshold calibration; WACC-clamp
  materiality. These are Phase 2 data/calibration questions, not verified
  production defects.
- **Harness-only issues:** the T19 `currency_mismatch` harness-order artifact and
  `heavy_capex` wrong-field artifact are not production P0 findings. The contract
  correctly addresses them in RC-6; they must not be re-inflated into production
  P0 claims.

## 13. Final verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

The architecture is sound and addresses RC-1 through RC-6, but the material P0
enforcement/integration gaps and P1 financial/threshold/test/migration gaps must
be corrected and independently re-reviewed before implementation. No production
source, test, qualification gate, or contract was modified; all T19 and T20
Phase 0 artifacts were preserved.

**Phase 2 implementation may not begin until the contract is amended and
independently re-reviewed.**
