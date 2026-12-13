# T20 PHASE 1 — QUALIFICATION CONTRACT REVISION 1

Status: **READY FOR SECOND INDEPENDENT ROLE B REVIEW**
Scope: documentation-only contract amendment. No production source, test,
qualification gate, or original contract was modified. No Phase 2 implementation
is authorized.

## 1. Amendment purpose and baseline

Revision 1 resolves the verified P0 defects and specified P1 gaps in
`docs/audit/T20_PHASE1_ROLE_B_INDEPENDENT_REVIEW.md` while preserving:

- `docs/audit/T20_PHASE0_ROOT_CAUSE_CONSOLIDATION.md`
- `docs/audit/T20_PHASE1_QUALIFICATION_CONTRACT.md` (original, unchanged)
- `docs/audit/T20_PHASE1_ROLE_B_INDEPENDENT_REVIEW.md` (unchanged)
- `docs/audit/T19_50_STOCK_TRIAL/` (19 artifacts preserved)

| Item | Value |
|---|---|
| Production / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Current working HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Original contract | 696 lines, unchanged |
| Role B review | 504 lines, unchanged |
| Source/test/contract modifications | none |

### Revision 1 architecture at a glance

```
Data provider
  -> Normalizer
  -> Validator
  -> Industry/model applicability (G1)
  -> ProductionQualificationContextBuilder (M1-M5) (G2)
  -> PriceBasisQualification (G3)
  -> Solver (G4)
  -> FinancialQualification (G5)
  -> SolvedEligibility (G6)
  -> FinalQualificationEngine (G7)
  -> Serialization (G8)
  -> ValuationResult / TickerFacts / dashboard / Telegram / collector
```

The Final Qualification Engine (FQE) is the only authority for the production
status. Solver status is diagnostic input, never a production qualification.

## 2. WP1 — Enforceable Final Qualification Engine (Role B P0-1)

### 2.1 Concrete FQE API

```python
class FinalQualificationEngine:
    CONTRACT_VERSION = "t20-rev1"

    def evaluate(self, request: "FinalQualificationRequest") -> "FinalQualification":
        """Deterministic, fail-closed final qualification decision.

        The engine must not call back into the solver to obtain a new status.
        It consumes gate results and produces one immutable decision.
        """
```

```python
@dataclass(frozen=True)
class FinalQualificationRequest:
    ticker: str
    model_name: str
    as_of: datetime                  # timezone-aware, canonical UTC
    valuation_cutoff: datetime       # timezone-aware, canonical UTC
    schema_version: str
    solver_status: str               # diagnostic only
    solver_metadata: Mapping[str, Any]
    evidence_context: "QualificationContext"
    price_basis: "PriceBasisAssessment"
    share_basis: "ShareBasisAssessment"
    industry: "IndustryCompatibilityAssessment"
    financial: "FinancialQualificationResult"
    eligibility: "EligibilityResult"
    gate_results: Sequence["GateResult"]
    warnings: Sequence["WarningRecord"]
    target_ev_basis: "TargetEvBasis"
    enterprise_value: Optional[float]
    value_per_share: Optional[float]
    metadata: Mapping[str, Any]
```

```python
@dataclass(frozen=True)
class FinalQualification:
    ticker: str
    model_name: str
    as_of: datetime
    valuation_cutoff: datetime
    contract_version: str
    schema_version: str
    solver_status: str               # diagnostic only
    final_status: "FinalStatus"      # authoritative
    enterprise_status: "QualificationStatus"
    per_share_status: "QualificationStatus"
    gate_results: Tuple["GateResult", ...]
    blocking_codes: Tuple[str, ...]
    warning_codes: Tuple[str, ...]
    limitations: Tuple[str, ...]
    evidence_context_id: str
    evidence_status: str
    context_hash: str
    price_basis_status: str
    price_timestamp: Optional[datetime]
    share_basis_status: str
    industry_compatibility: str
    enterprise_only_eligible: bool
    target_ev_basis: "TargetEvBasis"
    enterprise_value: Optional[float]
    value_per_share: Optional[float]
    final_status_reason: str
    content_hash: str
```

```python
class FinalStatus(str, Enum):
    QUALIFIED = "qualified"
    QUALIFIED_ENTERPRISE_ONLY = "qualified_enterprise_only"
    APPROXIMATE = "approximate"
    UNQUALIFIED = "unqualified"
    REFUSED = "refused"
    NOT_APPLICABLE = "not_applicable"


class QualificationStatus(str, Enum):
    QUALIFIED = "qualified"
    APPROXIMATE = "approximate"
    UNQUALIFIED = "unqualified"
    REFUSED = "refused"
    NOT_APPLICABLE = "not_applicable"
```

```python
@dataclass(frozen=True)
class GateResult:
    gate_id: str
    gate_version: str
    status: "GateStatus"
    severity: "GateSeverity"
    code: str
    message: str
    evidence: Mapping[str, Any]
    scope: "GateScope"               # ENTERPRISE / PER_SHARE / BOTH
    blocking: bool
    required: bool
    source: str
    as_of: datetime
```

### 2.1.1 Supporting types

```python
class EvidenceStatus(str, Enum):
    QUALIFIED = "qualified"
    REJECTED = "rejected"
    UNRESOLVED = "unresolved"
    MISSING = "missing"


@dataclass(frozen=True)
class PitCutoffResult:
    status: CutoffStatus              # M4: ELIGIBLE / INELIGIBLE / REFUSED
    reason_codes: Tuple[str, ...]
    cutoff: datetime
    observations: Tuple[PitObservationVerdict, ...]


@dataclass(frozen=True)
class PriceBasisAssessment:
    status: str                       # QUALIFIED / UNVERIFIABLE / BLOCKED
    reason_code: str
    blocks_per_share: bool
    price_timestamp: Optional[datetime]
    quote_currency: Optional[str]
    market_shares: Optional[float]
    share_effective_date: Optional[datetime]
    stale_window_days: float
    per_share_eligible: bool
    enterprise_eligible: bool


@dataclass(frozen=True)
class ShareBasisAssessment:
    market_shares: Optional[float]
    ttm_shares: Optional[float]
    diluted_shares: Optional[float]
    basis: str                        # MARKET / TTM / BASIC / DILUTED
    effective_date: Optional[datetime]
    reconciliation_status: str        # CONSISTENT / RECONCILED / MISMATCH
    unexplained_residual: Optional[float]
    per_share_eligible: bool


@dataclass(frozen=True)
class IndustryCompatibilityAssessment:
    sector: str
    industry: str
    model_applicability: str          # APPLICABLE / CONDITIONAL / NOT_APPLICABLE
    methodology_support: str          # SUPPORTED / CONDITIONAL / UNSUPPORTED
    data_insufficiency: bool
    reason_codes: Tuple[str, ...]


@dataclass(frozen=True)
class FinancialQualificationResult:
    negative_fcf: str                 # STRUCTURAL / TEMPORARY / CYCLICAL / CAPEX / AMBIGUOUS / NONE
    heavy_capex: str                  # MAINTENANCE / GROWTH / TEMPORARY / STRUCTURAL / REPORTING / NONE
    abnormal_margin: str              # TEMPORARY / RESTRUCTURING / ACQUISITION / DIVESTITURE / CYCLICAL / INCONSISTENT / NONE
    projection_mismatch: str          # NONE / MISMATCH / SEVERE
    missing_history: str              # NONE / LIMITED / SEVERE
    wacc_clamp: str                   # NONE / IMMATERIAL / MATERIAL
    normalization: str                # NONE / EVIDENCE_BACKED / CONCEALMENT
    revenue_oi: str                   # CONSISTENT / INCONSISTENT
    gate_results: Tuple["GateResult", ...]


@dataclass(frozen=True)
class EligibilityResult:
    passed: bool
    checks: Mapping[str, bool]
    failed: Tuple[str, ...]
    blocking_codes: Tuple[str, ...]
    gate_results: Tuple["GateResult", ...]


@dataclass(frozen=True)
class WarningRecord:
    code: str
    severity: GateSeverity
    message: str
    scope: "GateScope"
    evidence: Mapping[str, Any]
    serialization: str                # ALWAYS / ON_BLOCK / SUMMARY
```

### 2.2 FinalQualification schema requirements

`FinalQualification` is immutable. It must:

1. Carry exactly one authoritative `final_status`.
2. Carry `solver_status` only as a diagnostic.
3. Carry `enterprise_status` and `per_share_status` separately.
4. Carry every `GateResult`, including skipped/not-applicable gates, so no gate
   is silently omitted.
5. Carry all blocking and warning codes; no blocking code may be omitted from
   serialization.
6. Carry the evidence context ID/hash/status, price-basis status/timestamp,
   share-basis status, industry compatibility, `target_ev_basis`, and
   `enterprise_only_eligible`.
7. Carry a deterministic `content_hash` over all material fields; identical
   logical input → identical hash.
8. Be rejected by the engine if any field is inconsistent (see §7).

### 2.3 Mandatory call sites and gate ownership

| Path | Owner | Required behavior |
|---|---|---|
| `ValuationPipeline.run` | production orchestration | Build evidence context; run router; call FQE for every model; render only `FinalQualification`; no solver-status fallback |
| `benchmark.collector.collect` | benchmark/audit mirror | Same as pipeline; `TickerFacts.final_status` from FQE; no direct solver-status final |
| `ModelRouter.run_all` | router | Every model result must contain a current `FinalQualification` bound to the request/context hash; if missing/stale, call FQE or return `REFUSED` |
| `ValuationModel.run` | model base | Compute solver/gates; call FQE at the end; never assign production `final_status` itself |
| `ReverseDCFModel.run` | direct model API | Call FQE at the end; require a verified evidence context; no context → `REFUSED`/`UNQUALIFIED` |
| `reporting/dashboard.build_report` | renderer | Read `FinalQualification`; if absent, render `REFUSED`/`UNQUALIFIED`; never use `status` as final |
| `telegram_bot` | renderer | Same as dashboard |
| Batch/benchmark runner | batch | Same as collector; no per-ticker solver-status shortcut |
| Fallback/error recovery | any | Must produce an FQE `REFUSED`/`UNQUALIFIED`; no partial qualified result |
| Serialization/reconstruction | any | Must preserve `FinalQualification`; reconstruction without it is unqualified |

Gate ownership:

- `G0` input integrity: input layer.
- `G1` industry/model applicability: classifier/router.
- `G2` evidence context: production context builder (not the model).
- `G3` price basis: price-basis gate (not the model).
- `G4` solver: model.
- `G5` financial qualification: financial gate.
- `G6` solved eligibility: eligibility gate.
- `G7` FQE: final engine.
- `G8` serialization: output layer.

### 2.4 ValuationResult and TickerFacts exposure

`ValuationResult` must expose:

| Field | Meaning |
|---|---|
| `solver_status` | Diagnostic solver result only |
| `final_qualification: FinalQualification` | Authoritative decision |
| `final_status` | `FinalQualification.final_status` |
| `blocking_codes` | All blocking codes |
| `warning_codes` | All warning codes |
| `evidence_qualification` | Evidence context status/hash/ID |
| `price_basis_qualification` | Price-basis status/timestamp |
| `share_basis_qualification` | Share basis/reconciliation status |
| `industry_compatibility` | Support/conditional/not-applicable |
| `enterprise_only_eligible` | Boolean from FQE |
| `enterprise_value` / `value_per_share` | Values only when the corresponding status permits |
| `target_ev_basis` | `TargetEvBasis` |
| `is_production_qualified` | `final_status == QUALIFIED` only |
| `is_enterprise_qualified` | `final_status == QUALIFIED_ENTERPRISE_ONLY` only |

`TickerFacts` must expose the same final fields plus:

- `rd_status` remains the solver status for diagnostics, **not** final.
- `rd_final_status` / `rd_final_qualification` (or equivalent) are authoritative.
- `rd_blocking_codes`, `rd_warning_codes`, `rd_evidence_status`,
  `rd_price_basis_status`, `rd_share_basis_status`,
  `rd_industry_compatibility`, `rd_enterprise_only_eligible`.
- `rd_tv_share` must be populated from the FQE/breakdown; no `None` silently
  replacing a material value.

### 2.5 Error and exception behavior

- Any exception in a mandatory gate → `GateResult(status=ERROR, severity=REFUSAL)`
  and final `REFUSED`.
- Any unknown gate status/code → `UNKNOWN` and final `REFUSED`.
- Any missing mandatory gate result → `PARTIAL` and final `REFUSED`.
- Serialization failure → `REFUSED`; never emit a partial qualified result.
- FQE itself must be deterministic and side-effect-free; it must not call the
  solver or mutate inputs.
- If `FinalQualification` is absent, stale, or bound to a different context hash,
  consumers must treat the result as `REFUSED`/`UNQUALIFIED`, not `SOLVED`.

### 2.6 Legacy consumer restrictions and migration

- `ValuationResult.status` / `TickerFacts.rd_status` remain for backward
  compatibility but are **diagnostic only**; documentation and type comments must
  say so.
- `is_production_qualified` and `final_status` are the only production
  qualification APIs.
- Renderers/collectors/Telegram must not read solver status as final; a
  deprecation test must fail if a renderer uses `status`/`rd_status` for final
  presentation.
- A migration wrapper may expose `legacy_solver_status` for old consumers, but it
  must be explicitly deprecated and must not be named `qualified`.
- Golden/regression tests must assert no `SOLVED` final presentation without
  `FinalQualification.final_status == QUALIFIED` (or the permitted enterprise-only
  status).
- `FinalQualification.contract_version`/`schema_version` must be checked by
  consumers; unsupported versions → `REFUSED`/`UNQUALIFIED`.

## 3. WP2 — Mandatory M1–M5 evidence context (Role B P0-2)

### 3.1 QualificationContext schema

```python
@dataclass(frozen=True)
class QualificationContext:
    context_id: str                  # stable UUID
    schema_version: str              # e.g. t20-evidence-v1
    builder_id: str                  # authorized production builder identity
    builder_version: str
    contract_version: str
    ticker: str
    cik: str
    accession: str
    form: str
    valuation_cutoff: datetime       # canonical UTC
    observations: Tuple[FilingFactObservation, ...]
    cutoff_resolution: PitCutoffResult
    mapping_decisions: Tuple[MappingDecision, ...]
    snapshot: QualifiedSnapshot      # in-process capability; not serialized raw
    snapshot_status: str             # SnapshotStatus
    snapshot_fingerprint: str
    snapshot_mac: str
    status: "EvidenceStatus"         # QUALIFIED/REJECTED/UNRESOLVED/MISSING
    reason_codes: Tuple[str, ...]
    input_hash: str                  # canonical hash of all material inputs
    context_hash: str                # hash of this context (incl. builder/version)
    provenance_ids: Tuple[str, ...]
    source_timestamps: Mapping[str, datetime]
    created_at: datetime
    expires_at: Optional[datetime]
    capability_token: object         # opaque; only builder can issue
```

`QualifiedSnapshot` remains non-serializable and constructible only by
`compose_snapshot` (`analysis/historical_evidence_snapshot.py:485,917`). The
context serializes its fingerprint/MAC/status/provenance, not the raw capability;
reconstruction must re-compose or verify the MAC through the trusted boundary.

### 3.2 Builder API and ownership

```python
class ProductionQualificationContextBuilder:
    BUILDER_ID = "production-evidence-builder"
    BUILDER_VERSION = "t20-evidence-builder-v1"

    def build(
        self,
        ticker: str,
        valuation_cutoff: datetime,
        *,
        identity_resolver,
        filing_provider,
        mapping_provider,
        clock,
    ) -> QualificationContext:
        """Only this builder may issue a QualificationContext capability."""
```

- Ownership: the production qualification layer, not the model, renderer, or
  caller. The builder consumes M1–M5; it does not reimplement them.
- The builder must be the only component that can create the sealed
  `QualificationContext`; callers cannot construct a trusted context from plain
  fields or booleans.
- The builder must call `compose_snapshot`/`require_qualified` and preserve their
  fail-closed semantics.

### 3.3 Mandatory production call sites

- `ValuationPipeline.run` builds the context before `ModelRouter.run_all`.
- `benchmark.collector.collect` builds the context before `ModelRouter.run_all`.
- Any batch/benchmark runner that produces valuations must use the same builder.
- `ModelRouter.run_all` and `ReverseDCFModel.run` accept a context and verify it;
  they must not build a weaker default.
- Direct model API without a verified context → `EVIDENCE_CONTEXT_MISSING` and
  `REFUSED`/`UNQUALIFIED`; never `QUALIFIED`.
- No production path may pass `None`/an empty context and continue as if
  qualified.

### 3.4 Anti-forgery and anti-weakening

The system must verify:

1. **Trusted builder identity**: `builder_id`/`builder_version` are on an
   authorized allowlist; unknown builder → `EVIDENCE_FORGED`.
2. **Immutable capability**: `QualificationContext` is frozen; the
   `QualifiedSnapshot` capability is non-subclassable, non-serializable, and
   MAC-protected.
3. **Canonical input hash**: `input_hash` covers ticker, cutoff, statement data,
   filing facts, mappings, cutoff resolution, and source hashes. Reuse with a
   different ticker/cutoff/data hash → `EVIDENCE_REUSED_INCOMPATIBLY`.
4. **Context hash/MAC**: `context_hash` covers all material fields + builder/
   version; a changed field invalidates the hash; verification fails closed.
5. **Schema/contract version**: unsupported versions →
   `EVIDENCE_SCHEMA_VERSION_UNSUPPORTED`.
6. **Expiry/clock**: expired context → `EVIDENCE_STALE`; no silent refresh.
7. **No caller booleans**: a caller-supplied `qualified=True` or freely
   constructible object is never trusted; only the builder capability is.
8. **No raw capability serialization**: serialization stores
   fingerprint/MAC/status/provenance; reconstruction without a valid MAC →
   `EVIDENCE_FORGED`.

### 3.5 Versioning and provenance

- `schema_version`, `builder_version`, `contract_version`, M1–M5 versions, and
  canonicalization version are part of the context hash.
- Required provenance: source SHA256, source evidence ID, CIK, accession, form,
  filing date, period end, unit, scale, mapping decision, taxonomy/namespace,
  identity binding, availability timestamp, cutoff, transformation provenance
  (`REPORTED`/`DERIVED`/`ESTIMATED`/`IMPUTED`/`MISSING`).
- Provenance must be serialized in the final output and report.

### 3.6 Cutoff and source timestamp mapping

| M1–M5 condition | Revision 1 code | Final behavior |
|---|---|---|
| `QualificationStatus.QUALIFIED` | `EVIDENCE_QUALIFIED` | PASS (only if all else passes) |
| `QualificationStatus.MISSING_EVIDENCE` | `EVIDENCE_CONTEXT_MISSING` | `REFUSED`/`UNQUALIFIED`; no `QUALIFIED` |
| `QualificationStatus.REJECTED` | `EVIDENCE_REJECTED` | `REFUSED` |
| `QualificationStatus.UNRESOLVED` | `EVIDENCE_UNRESOLVED` | `REFUSED`/`UNQUALIFIED` |
| Unknown `QualificationStatus` | `EVIDENCE_STATUS_UNKNOWN` | `REFUSED` |
| `CutoffStatus.ELIGIBLE` | `EVIDENCE_CUTOFF_ELIGIBLE` | PASS |
| `CutoffStatus.INELIGIBLE` | `EVIDENCE_CUTOFF_INELIGIBLE` | `REFUSED` |
| `CutoffStatus.REFUSED` | `EVIDENCE_CUTOFF_REFUSED` | `REFUSED` |
| Unknown `CutoffStatus` | `EVIDENCE_CUTOFF_UNKNOWN` | `REFUSED` |
| `SnapshotStatus.QUALIFIED` | `EVIDENCE_SNAPSHOT_QUALIFIED` | PASS |
| `SnapshotStatus.PARTIAL` | `EVIDENCE_SNAPSHOT_PARTIAL` | `REFUSED`/`UNQUALIFIED` |
| `SnapshotStatus.INCOHERENT` | `EVIDENCE_SNAPSHOT_INCOHERENT` | `REFUSED` |
| `SnapshotStatus.REFUSED` | `EVIDENCE_SNAPSHOT_REFUSED` | `REFUSED` |
| Unknown `SnapshotStatus` | `EVIDENCE_SNAPSHOT_UNKNOWN` | `REFUSED` |
| `MappingStatus.EXACT` / `ACCEPTED` | `EVIDENCE_MAPPING_ACCEPTED` | PASS only with identity binding |
| `MappingStatus.AMBIGUOUS` | `EVIDENCE_MAPPING_AMBIGUOUS` | `REFUSED`/`UNQUALIFIED` |
| `MappingStatus.REFUSED` | `EVIDENCE_MAPPING_REFUSED` | `REFUSED` |
| Unknown `MappingStatus` | `EVIDENCE_MAPPING_UNKNOWN` | `REFUSED` |

`PitCutoffReasonCode` and `FilingFactReasonCode` are refusal codes: every value is
a refusal/flag, never a pass. Map by category:

- Temporal/availability (`FUTURE_INFORMATION`, `AVAILABILITY_*`,
  `NAIVE_TIMESTAMP`, `UNKNOWN_PUBLICATION_TIME`, `PERIOD_END_*`,
  `FILING_DATE_*`, `CUTOFF_INVALID`, `NON_UTC_TIMEZONE`) →
  `EVIDENCE_TEMPORAL_*`/`EVIDENCE_CUTOFF_*` → `REFUSED`.
- Provenance/identity (`CIK_*`, `ACCESSION_*`, `FORM_*`, `CONCEPT_*`, `UNIT_*`,
  `SOURCE_*`, `VALUE_*`, `DATA_VERSION_*`) → `EVIDENCE_PROVENANCE_*` →
  `REFUSED`.
- Conflict/amendment (`CONFLICTING_FILINGS`, `DUPLICATE_ACCESSION_CONFLICT`,
  `MULTIPLE_OBSERVATIONS`, `AMENDMENT_*`) → `EVIDENCE_CONFLICT_*` →
  `REFUSED`/`UNQUALIFIED`.
- Mapping (`CONCEPT_MAPPING_*`) → `EVIDENCE_MAPPING_*` → `REFUSED`.
- `NO_OBSERVATIONS` → `EVIDENCE_MISSING` → `REFUSED`.
- Unknown/unmapped enum value → `EVIDENCE_STATUS_UNKNOWN` → `REFUSED`.

`ConceptReasonCode`: every value is a refusal/flag; no value is a pass.
`EVIDENCE_EMPTY` → `EVIDENCE_MISSING`; all other values →
`EVIDENCE_MAPPING_*` → `REFUSED`. Unknown → `REFUSED`.

### 3.7 Missing-context behavior and serialization

- Missing, malformed, forged, stale, or incompatible context → no `QUALIFIED`;
  final `REFUSED`/`UNQUALIFIED`; code `EVIDENCE_CONTEXT_MISSING`/`EVIDENCE_*`.
- No optional context default; no `None` accepted as qualified.
- Serialization: `context_id`, `schema_version`, `builder_id`, `builder_version`,
  `status`, `context_hash`, `input_hash`, `snapshot_fingerprint`, `snapshot_mac`,
  `provenance_ids`, `source_timestamps`, `reason_codes`; no raw capability/secret.
- The final report must display the evidence status as a first-class field.

## 4. WP3 — Enterprise-only qualification (Role B P0-3)

### 4.1 Target EV provenance and verification

```python
class TargetEvBasis(str, Enum):
    QUALIFIED_MARKET_EV = "qualified_market_ev"
    DERIVED_FROM_QUALIFIED_PRICE_AND_SHARES = "derived_from_qualified_price_and_shares"
    DERIVED_FROM_UNVERIFIED_PRICE_OR_SHARES = "derived_from_unverified_price_or_shares"
    UNVERIFIED = "unverified"
```

`QUALIFIED_MARKET_EV` requires an **independent, qualified EV source**:

- a market-data provider EV with its own verified price/market cap timestamp,
  share count, currency, and source provenance; or
- an EV computed from a verified market cap and a verified EV bridge, where the
  market cap is independently qualified (not the same unverified per-share basis
  used by the model).

If no independent qualified EV exists, `QUALIFIED_ENTERPRISE_ONLY` is not legal;
the result is `UNQUALIFIED` diagnostic.

### 4.2 Enterprise-value calculation basis and capital structure

The EV bridge must explicitly include and verify:

| Component | Requirement |
|---|---|
| Cash and cash equivalents | finite, statement date <= cutoff, currency-consistent |
| Total debt | short-term + long-term + current portion; finite; cutoff-eligible |
| Preferred equity | if present, verified; not double-counted |
| Minority/non-controlling interest | if present, verified; not double-counted |
| Lease liabilities | included only if not already in debt; explicit convention |
| Pension/other material claims | if material, verified or disclosed |
| Non-operating assets | if included, verified and disclosed |
| Currency | market/EV/statements consistent; mismatch → blocked |
| Financial statement cutoff | all bridge components available <= cutoff |
| Evidence completeness | provenance for each bridge component |
| Capital structure consistency | debt/cash/minority/preferred/leases not double-counted; EV identity checked |

The bridge must be checked by an independent recomputation; no solver-internal
assumption is accepted.

### 4.3 How EV qualifies independently when per-share is unavailable

- If the per-share price basis is unverified but an independent qualified market
  EV exists, enterprise-level A may be `QUALIFIED_ENTERPRISE_ONLY` when all
  enterprise gates pass.
- If the target EV is derived from the same unverified `price × shares`, A is
  **not qualified**; it is `UNQUALIFIED` diagnostic.
- The FQE must set `enterprise_only_eligible = true` only when
  `target_ev_basis` is `QUALIFIED_MARKET_EV` or
  `DERIVED_FROM_QUALIFIED_PRICE_AND_SHARES` and the EV bridge/evidence passes.

### 4.4 Conditions that block enterprise-only qualification

- EV source unverified, stale, future, or missing.
- EV bridge incomplete or internally inconsistent.
- Currency mismatch between EV, statements, and price.
- Financial statement cutoff violation.
- Evidence context missing/rejected/unresolved.
- Capital structure double-counting or unverified material claims.
- Market cap identity broken; share count stale/inconsistent.
- Industry/methodology not applicable.
- Any mandatory financial gate refusal/unconditional block.

### 4.5 Share-count policy — replacing the universal 10% threshold

Revision 1 **does not retain a universal 10% market-vs-TTM threshold**. The
original 10% was convenient but not defensible as a universal rule: basic vs
diluted differences can exceed 10% for high-dilution companies, and market vs TTM
differences can be legitimate due to buybacks/issuance. The policy is:

1. **Same-basis equality:** if the price/market-cap basis and the model denominator
   use the same share basis, require exact equality within data precision
   (0.5% rounding tolerance).
2. **Cross-basis reconciliation:** if bases differ (market vs TTM/basic vs
   diluted), require a documented reconciliation bridge:
   - market cap ÷ price → market shares;
   - share count effective date;
   - corporate actions (splits, buybacks, issuance, mergers);
   - dilution/options/convertibles;
   - unexplained residual.
   If the residual is unexplained → `SHARE_BASIS_MISMATCH` and `UNQUALIFIED`; if
   explained → use the reconciled count and disclose it.
3. **No universal percentage** for cross-basis. Where a numerical materiality
   band is needed, it is a calibrated policy per market-cap/liquidity/industry,
   not a fixed 10%; the calibration protocol is in §8.6.
4. **Corporate actions:** unadjusted split/merger/buyback/issuance →
   `CORPORATE_ACTION_UNADJUSTED`; no qualified per-share.
5. **Diluted vs basic:** never mix; the per-share denominator must match the
   basis of the price/valuation metric; otherwise reconcile or unqualified.
6. **Stale/inconsistent shares:** share effective date > cutoff or stale beyond
   policy → `STALE_SHARE_COUNT`/`SHARE_BASIS_MISMATCH`; no qualified per-share.

Boundary tests: same-basis equality, 0.5% rounding, basic-vs-diluted, buyback,
issuance, split, merger, stale share date, market-cap identity break, unexplained
residual. Sensitivity: ±5%/±10%/±20% share changes; assert final status and
per-share sensitivity; calibrate the materiality band by industry.

## 5. WP4 — Complete qualification state machine (Role B P0-4)

### 5.1 Enums

```python
class GateStatus(str, Enum):
    PASS = "pass"
    WARN = "warn"
    CONDITIONAL_BLOCK = "conditional_block"
    UNCONDITIONAL_BLOCK = "unconditional_block"
    REFUSAL = "refusal"
    NOT_APPLICABLE = "not_applicable"
    UNKNOWN = "unknown"
    ERROR = "error"
    PARTIAL = "partial"


class GateSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CONDITIONAL = "conditional"
    UNCONDITIONAL = "unconditional"
    REFUSAL = "refusal"
    UNKNOWN = "unknown"


class GateScope(str, Enum):
    ENTERPRISE = "enterprise"
    PER_SHARE = "per_share"
    BOTH = "both"
```

`GateResult` carries `blocking`, `required`, `status`, `severity`, `code`,
`evidence`, `scope`, `source`, `as_of`. A gate may be `NOT_APPLICABLE` only when
its scope is irrelevant (e.g., per-share gate for an enterprise-only result).

### 5.2 Gate execution order (Revision 1)

1. `G0` Input integrity (presence, finite, currency, cutoff).
2. `G1` Industry/model applicability.
3. `G2` Evidence qualification (M1–M5 context).
4. `G3` Price-basis qualification.
5. `G4` Solver (ReverseDCF).
6. `G5` Financial qualification.
7. `G6` Solved eligibility.
8. `G7` Final Qualification Engine.
9. `G8` Serialization.

`G1` runs before evidence/price so a methodology-incompatible model can return
`NOT_APPLICABLE` without pretending missing FCF evidence is a data failure. For an
applicable model, `G2`–`G6` are mandatory.

### 5.3 Precedence and aggregation

The FQE collects **all** gate results; no short-circuit may hide a failure. Final
status precedence (highest to lowest):

| Priority | Condition | Final status |
|---:|---|---|
| 1 | Any mandatory `REFUSAL`/`ERROR`/`UNKNOWN`/`PARTIAL`/missing gate result | `REFUSED` |
| 2 | Any mandatory `UNCONDITIONAL_BLOCK` | `REFUSED` |
| 3 | `G1` `NOT_APPLICABLE` and no higher-priority refusal | `NOT_APPLICABLE` |
| 4 | Solver number exists; mandatory `CONDITIONAL_BLOCK`/`UNVERIFIED` and no allowed approximate path | `UNQUALIFIED` |
| 5 | Conditional limitations allowed and explicitly disclosed; no higher-priority block | `APPROXIMATE` |
| 6 | All enterprise gates pass; per-share not eligible; no conditional enterprise limitation | `QUALIFIED_ENTERPRISE_ONLY` |
| 7 | All gates pass; per-share eligible | `QUALIFIED` |

Rules:

- **No later gate may erase a prior blocking decision.** Once a mandatory
  `REFUSAL`/`UNCONDITIONAL_BLOCK` is recorded, the final status cannot be upgraded.
- **Multiple simultaneous failures:** all are collected and serialized; the
  highest-priority outcome determines the status; no failure is omitted.
- **Unknown gate status/warning code:** `UNKNOWN` → `REFUSED`.
- **Missing gate result:** `PARTIAL` → `REFUSED`.
- **Exception in a mandatory gate:** `ERROR` → `REFUSED`.
- **Partial gate execution:** `PARTIAL` → `REFUSED`; no partial qualified result.
- **Serialization failure:** `REFUSED`; do not emit a partial `FinalQualification`.
- **Legacy solver `SOLVED` + downstream rejection:** final `REFUSED`/`UNQUALIFIED`;
  solver status is diagnostic only.
- **`APPROXIMATE` attempting to become `QUALIFIED`:** only a full re-evaluation
  with all gates passing can produce `QUALIFIED`; no later successful gate can
  promote an earlier approximate/partial result without re-evaluation.

### 5.4 Exact final-status conditions

- `QUALIFIED`: `G0`–`G6` all pass; evidence `QUALIFIED`; price basis `QUALIFIED`;
  share basis reconciled/consistent; financial gates pass; solver converged,
  residual within tolerance, root recomputed, outputs finite; per-share eligible;
  no blocking codes.
- `QUALIFIED_ENTERPRISE_ONLY`: enterprise gates (`G0`–`G6` enterprise scope) pass;
  evidence and EV bridge qualified; `target_ev_basis` independently qualified;
  per-share not eligible due to price/share basis; no conditional enterprise
  limitation.
- `APPROXIMATE`: at least one conditional limitation is allowed and explicitly
  disclosed (normalized FCF, capex-normalized path, caliber mismatch, WACC clamp,
  limited history, enterprise-only with conditional limitation); no
  unconditional/refusal; per-share only if explicitly labeled approximate and
  price/share basis permits.
- `UNQUALIFIED`: solver produced a number, but a mandatory qualification failed
  and no approximate path is allowed; number is diagnostic only.
- `REFUSED`: no result due to mandatory refusal/error/unknown/partial/unconditional
  block, missing input, no root, numerical failure, serialization failure.
- `NOT_APPLICABLE`: methodology incompatible (banks/insurers/REITs, etc.) and no
  higher-priority refusal; route to the appropriate alternative.

## 6. WP5 — Financial qualification calibration (Role B P1-1, P1-7)

### 6.1 Negative FCF — observable criteria

| Class | Observable criteria (minimum) | Evidence/history | Final behavior |
|---|---|---|---|
| Structural | Normalized FCF (OCF − maintenance capex) ≤ 0; no credible path to positive; revenue decline/unsupported model | ≥3 years annual; maintenance capex; industry | `REFUSED`/`UNQUALIFIED` |
| Temporary | TTM FCF < 0 but normalized FCF > 0; elevated capex/OCF, SBC/NWC timing, one-off | ≥3 years; capex split; normalized FCF derivation | `APPROXIMATE` with normalized FCF |
| Cyclical | Trough FCF < 0; mid-cycle normalized FCF > 0; cycle evidence | ≥5 years or full cycle; mid-cycle margins/capex | `APPROXIMATE` with mid-cycle normalization |
| Capex-driven | Capex/OCF ≥ 1; growth capex separable; normalized FCF > 0 | ≥3 years; growth vs maintenance capex | `APPROXIMATE` with capex-normalized FCF |
| Ambiguous | Insufficient evidence to distinguish | <3 years or missing capex/FCF history | `REFUSED` |

Minimum evidence: ≥3 years for any conditional classification; ≥5 years for a
`QUALIFIED` history; normalized FCF derivation and maintenance capex estimate must
be explicit. No rule may auto-reject every negative-FCF company.

### 6.2 Capex — growth vs maintenance

- `maintenance_capex = min(total_capex, D&A)` unless a disclosed maintenance capex
  is available; `growth_capex = total_capex − maintenance_capex`.
- Inputs: total capex, D&A, OCF, revenue, capex/OCF, growth capex/OCF,
  maintenance capex/OCF, capex/D&A, history, industry.
- Classes:
  - `HEAVY_CAPEX_MAINTENANCE`: structurally capital-intensive, stable; conditional
    with capex-normalized FCF; not automatic refusal.
  - `HEAVY_CAPEX_GROWTH`: growth capex separable; `APPROXIMATE` with
    capex-normalized path.
  - `HEAVY_CAPEX_TEMPORARY`: temporary cycle; `APPROXIMATE` with normalized path.
  - `HEAVY_CAPEX_STRUCTURAL`: high but stable; conditional/approximate.
  - `HEAVY_CAPEX_REPORTING`: missing/inconsistent capex reporting → `REFUSED`.
- Capex/OCF alone is never an unconditional rejection rule; only reporting
  inconsistency/impossibility can be unconditional.

### 6.3 Projection-caliber mismatch — calibrated policy

Inputs: projection FCF, reported TTM FCF, relative gap, sign, sector, maturity,
FCF volatility, forecast horizon, capex/D&A, SBC/content amortization.

Revision 1 defines a **calibration protocol and provisional policy bands**; exact
numbers are explicitly provisional and must be calibrated in Phase 2:

| Segment | Conditional band | Severe band | Basis |
|---|---:|---:|---|
| Mature stable | >25% | >50% or sign flip | Lower tolerance for stable FCF |
| Cyclical | >50% | >100% or sign flip | Mid-cycle/caliber noise |
| High-growth/capital-intensive | >75% | >150% or sign flip | Growth capex/SBC/amortization |
| Structural content/cloud | >75% | >150% or sign flip | Content amortization/cloud capex |
| Unknown sector | >50% | >100% or sign flip | Conservative default |

These are **calibrated policy bands**, not universal economic laws. Calibration:
historical gap distribution by segment; sensitivity to ±25% threshold; regression
cases; Phase 2 calibration report. No `QUALIFIED` above the conditional band;
`APPROXIMATE` only with explicit caliber and sensitivity.

### 6.4 Abnormal margins — temporary/restructuring/acquisition/cyclical

- Impossible/inconsistent: `OI > revenue`, `OI > gross profit`, `gross_profit < 0`,
  `OI < 0` with positive revenue, TTM/annual mismatch → `REFUSED`.
- Temporary compression: margin below history but recovering, one-off →
  `APPROXIMATE` with normalized margin.
- Restructuring: one-off charges → `APPROXIMATE` with normalized margin.
- Acquisitions/divestitures: pro forma/normalized; if not reconcilable →
  `UNQUALIFIED`/`REFUSED`.
- Cyclicality: mid-cycle margin → `APPROXIMATE` with mid-cycle normalization.
- Industry exceptions (financials/REITs) use their own metrics; no FCF abnormal
  margin rule applied blindly.

### 6.5 WACC clamp and normalization

- Materiality is measured by impact on implied CAGR/EV, not only bps.
- Provisional policy: >25 bps and >0.5 pp implied CAGR → conditional; >50 bps or
  >1 pp → strong/refusal; calibrate in Phase 2.
- If the clamp is immaterial and disclosed → may remain `QUALIFIED`.
- If the clamp is material or the only reason a root exists → `APPROXIMATE`/
  `REFUSED`; never plain `QUALIFIED`.
- Normalization (SBC, D&A, capex, NWC, tax, one-offs) must be evidence-backed and
  provenance-stamped; if it changes sign/scale without evidence or conceals a
  data-quality problem → `UNQUALIFIED`/`REFUSED`; if evidence-backed and explicit
  → `APPROXIMATE`.

### 6.6 Threshold policy

Every threshold is a **calibrated policy**, not a universal law. The calibration
protocol: historical distribution by sector/market cap/maturity/cycle; sensitivity
analysis; boundary tests; independent review. Thresholds marked “provisional”
must be recalibrated before production qualification. No threshold may be applied
without its calibration record.

## 7. WP6 — Complete warning registry (Role B P1-2)

### 7.1 Registry

Every warning has a stable code, description, severity, blocking policy, scope,
required evidence, and serialization behavior. Unknown codes fail closed.

| Code | Description | Severity | Blocking policy | Scope | Required evidence | Serialization |
|---|---|---|---|---|---|---|
| `EVIDENCE_CONTEXT_MISSING` | No verified context | REFUSAL | Block `QUALIFIED` | BOTH | Builder context | Always |
| `EVIDENCE_REJECTED` | Evidence layer refused | REFUSAL | Block | BOTH | M1–M5 reason codes | Always |
| `EVIDENCE_UNRESOLVED` | Evidence undecidable | REFUSAL | Block | BOTH | M1–M5 reason codes | Always |
| `EVIDENCE_MALFORMED` | Context malformed | REFUSAL | Block | BOTH | Schema/context hash | Always |
| `EVIDENCE_FORGED` | Builder/capability invalid | REFUSAL | Block | BOTH | Builder/MAC/hash | Always |
| `EVIDENCE_STALE` | Context expired | REFUSAL | Block | BOTH | Expiry/clock | Always |
| `EVIDENCE_CUTOFF_VIOLATION` | Post-cutoff evidence | REFUSAL | Block | BOTH | Cutoff/source timestamps | Always |
| `EVIDENCE_CUTOFF_INELIGIBLE` | Cutoff ineligible | REFUSAL | Block | BOTH | Cutoff result | Always |
| `EVIDENCE_PROVENANCE_MISMATCH` | Provenance mismatch | REFUSAL | Block | BOTH | Source hashes/IDs | Always |
| `EVIDENCE_MAPPING_UNAUTHORIZED` | Mapping unauthorized | REFUSAL | Block | BOTH | Mapping decision | Always |
| `EVIDENCE_IDENTITY_BINDING_FAILED` | Identity mismatch | REFUSAL | Block | BOTH | Identity/accession | Always |
| `EVIDENCE_SCHEMA_VERSION_UNSUPPORTED` | Version unsupported | REFUSAL | Block | BOTH | Version | Always |
| `EVIDENCE_STATUS_UNKNOWN` | Unknown enum/status | REFUSAL | Block | BOTH | Raw value | Always |
| `PRICE_TIMESTAMP_MISSING` | No genuine quote time | CONDITIONAL (per-share) | Block per-share; enterprise only if EV qualified | PER_SHARE | Quote evidence | Always |
| `PRICE_FUTURE` | Future quote | UNCONDITIONAL | Block | BOTH | Timestamp/cutoff | Always |
| `PRICE_STALE` | Stale quote | UNCONDITIONAL | Block per-share | PER_SHARE | Timestamp/window | Always |
| `PRICE_TIMESTAMP_UNTRUSTED` | Naive/hostile time | UNCONDITIONAL | Block | BOTH | Timestamp type | Always |
| `PRICE_INVALID` | Invalid price | UNCONDITIONAL | Block | BOTH | Price | Always |
| `SHARES_INVALID` | Zero/negative shares | UNCONDITIONAL | Block | BOTH | Share count | Always |
| `SHARE_BASIS_MISMATCH` | Unreconciled basis | CONDITIONAL/UNCONDITIONAL | Block per-share | PER_SHARE | Reconciliation | Always |
| `STALE_SHARE_COUNT` | Stale shares | UNCONDITIONAL | Block per-share | PER_SHARE | Effective date | Always |
| `CORPORATE_ACTION_UNADJUSTED` | Unadjusted action | UNCONDITIONAL | Block per-share | PER_SHARE | Corporate-action evidence | Always |
| `CURRENCY_MISMATCH` | Mixed currencies | UNCONDITIONAL | Block | BOTH | Currency evidence | Always |
| `MARKET_CAP_IDENTITY_BROKEN` | Market cap identity | UNCONDITIONAL | Block | BOTH | Price × shares | Always |
| `NEGATIVE_FCF_STRUCTURAL` | Structural negative FCF | UNCONDITIONAL | Block | BOTH | Normalized FCF/history | Always |
| `NEGATIVE_FCF_TEMPORARY` | Temporary negative FCF | CONDITIONAL | Approximate only | BOTH | Normalized FCF/capex | Always |
| `NEGATIVE_FCF_CYCLICAL` | Cyclical negative FCF | CONDITIONAL | Approximate only | BOTH | Mid-cycle evidence | Always |
| `NEGATIVE_FCF_CAPEX` | Capex-driven negative FCF | CONDITIONAL | Approximate only | BOTH | Capex split | Always |
| `NEGATIVE_FCF_AMBIGUOUS` | Ambiguous negative FCF | UNCONDITIONAL | Block | BOTH | Insufficient evidence | Always |
| `HEAVY_CAPEX_MAINTENANCE` | Maintenance capex heavy | CONDITIONAL | Approximate only | BOTH | Capex/D&A/history | Always |
| `HEAVY_CAPEX_GROWTH` | Growth capex heavy | CONDITIONAL | Approximate only | BOTH | Growth capex | Always |
| `HEAVY_CAPEX_TEMPORARY` | Temporary capex cycle | CONDITIONAL | Approximate only | BOTH | History/cycle | Always |
| `HEAVY_CAPEX_STRUCTURAL` | Structurally capital-intensive | CONDITIONAL | Approximate only | BOTH | Industry/history | Always |
| `HEAVY_CAPEX_REPORTING` | Missing/inconsistent capex | UNCONDITIONAL | Block | BOTH | Capex consistency | Always |
| `PROJECTION_CALIBER_MISMATCH` | Projection/report gap | CONDITIONAL | Approximate only | BOTH | Caliber evidence | Always |
| `PROJECTION_CALIBER_SEVERE` | Severe caliber gap/sign flip | UNCONDITIONAL | Block | BOTH | Caliber evidence | Always |
| `ABNORMAL_MARGIN_TEMPORARY` | Temporary compression | CONDITIONAL | Approximate only | BOTH | Normalized margin | Always |
| `ABNORMAL_MARGIN_RESTRUCTURING` | Restructuring | CONDITIONAL | Approximate only | BOTH | One-off evidence | Always |
| `ABNORMAL_MARGIN_ACQUISITION` | Acquisition distortion | CONDITIONAL | Approximate only | BOTH | Pro forma evidence | Always |
| `ABNORMAL_MARGIN_DIVESTITURE` | Divestiture distortion | CONDITIONAL | Approximate only | BOTH | Pro forma evidence | Always |
| `ABNORMAL_MARGIN_CYCLICAL` | Cyclical margin | CONDITIONAL | Approximate only | BOTH | Mid-cycle evidence | Always |
| `ABNORMAL_MARGIN_INCONSISTENT` | Impossible/inconsistent margin | UNCONDITIONAL | Block | BOTH | Revenue/OI/gross profit | Always |
| `MISSING_HISTORY_SEVERE` | <3 years history | UNCONDITIONAL | Block | BOTH | Annual history | Always |
| `MISSING_HISTORY_LIMITED` | 3–4 years history | CONDITIONAL | Approximate only | BOTH | Annual history | Always |
| `WACC_CLAMP_MATERIAL` | Material clamp | CONDITIONAL | Approximate only | BOTH | Raw/clamped/impact | Always |
| `WACC_CLAMP_INFO` | Immaterial clamp | INFO | May qualify with disclosure | BOTH | Raw/clamped | Always |
| `NORMALIZATION_CONCEALMENT` | Normalization hides data issue | UNCONDITIONAL | Block | BOTH | Provenance/evidence | Always |
| `REVENUE_OI_INCONSISTENCY` | Revenue/OI inconsistent | UNCONDITIONAL | Block | BOTH | Revenue/OI/gross profit | Always |
| `TERMINAL_FCF_NEGATIVE` | Terminal FCF ≤0 | CONDITIONAL | Approximate/refuse | BOTH | Terminal FCF | Always |
| `TERMINAL_VALUE_INFLATED` | TV inflation/extreme share | CONDITIONAL/UNCONDITIONAL | Approximate/refuse | BOTH | TV share | Always |
| `TV_SHARE_HIGH` | High TV concentration | WARNING | Disclose; block if policy threshold | BOTH | TV share | Always |
| `MISSING_MANDATORY_INPUT` | Required input absent | REFUSAL | Block | BOTH | Input inventory | Always |
| `NON_FINITE_INPUT` | Non-finite input | REFUSAL | Block | BOTH | Finite checks | Always |
| `UNSUPPORTED_MODEL` | Methodology incompatible | REFUSAL/NOT_APPLICABLE | Route out | BOTH | Industry/model | Always |
| `SOLVER_NOT_CONVERGED` | Solver failed | REFUSAL | Block | BOTH | Solver metadata | Always |
| `MULTIPLE_ROOTS` | Multiple roots | REFUSAL | Block | BOTH | Solver metadata | Always |
| `ROOT_RECOMPUTE_FAILED` | Root recompute failed | REFUSAL | Block | BOTH | Recompute evidence | Always |
| `RESIDUAL_EXCEEDED` | Residual > tolerance | REFUSAL | Block | BOTH | Residual | Always |
| `NUMERICAL_INSTABILITY` | Non-finite/overflow | REFUSAL | Block | BOTH | Numerical checks | Always |
| `DATA_QUALITY_WARNING_UNKNOWN` | Unknown warning | REFUSAL | Block | BOTH | Raw code | Always |
| `SYNTHETIC_DATA` | Synthetic data | REFUSAL for QUALIFIED | Unqualified/refuse | BOTH | Data source | Always |
| `DERIVED_FCF_UNVERIFIED` | Derived FCF unverified | CONDITIONAL | Approximate only | BOTH | Provenance | Always |
| `INDUSTRY_NOT_APPLICABLE` | Methodology incompatible | NOT_APPLICABLE | Route out | BOTH | Industry/model | Always |
| `INSUFFICIENT_DATA` | Data insufficiency | REFUSAL | Block | BOTH | Missing inputs | Always |
| `GATE_EXCEPTION` | Gate raised exception | REFUSAL | Block | BOTH | Exception | Always |
| `UNKNOWN_GATE_STATUS` | Unknown gate status | REFUSAL | Block | BOTH | Raw status | Always |
| `UNKNOWN_WARNING_CODE` | Unknown warning code | REFUSAL | Block | BOTH | Raw code | Always |
| `PARTIAL_GATE_EXECUTION` | Partial gate run | REFUSAL | Block | BOTH | Gate inventory | Always |
| `SERIALIZATION_FAILURE` | Serialization failed | REFUSAL | Block | BOTH | Serializer error | Always |

### 7.2 Informational vs non-blocking

- **Informational:** disclosure only; no effect on the numerical result or
  qualification; may remain `QUALIFIED` with disclosure (e.g., `WACC_CLAMP_INFO`
  if calibrated immaterial, `TV_SHARE_HIGH` if below the blocking policy).
- **Non-blocking:** disclosure required; does not change the numerical result
  materially; may remain `QUALIFIED` only if the calibrated policy says so.
- **Conditionally blocking:** permits `APPROXIMATE` only with explicit
  normalized/steady-state path and sensitivity; never `QUALIFIED`.
- **Unconditionally blocking:** no qualified result; `REFUSED`/`UNQUALIFIED`.
- Unknown/unregistered warning → `UNKNOWN_WARNING_CODE` → `REFUSED`.

Immaterial warnings must not cause unnecessary refusal; only the calibrated
blocking policy may refuse. Warning aggregation is deterministic: all codes are
collected, deduplicated by code, ordered by stable code, and serialized in
`warning_codes`.

## 8. WP7 — Cross-gate and regression completeness (Role B P1-3/P1-4)

### 8.1 Cross-gate matrix

| Scenario | Expected final status | Required gate behavior | Regression |
|---|---|---|---|
| Negative FCF + unverified price | `REFUSED`/`UNQUALIFIED`; no per-share | Negative-FCF gate + price gate; neither erases the other | R-CG-01 |
| Heavy capex + abnormal margins | `REFUSED`/`UNQUALIFIED` | Capex + margin gates; margin impossibility wins | R-CG-02 |
| Qualified evidence + invalid shares | `REFUSED`/`BLOCKED`; no per-share | Evidence pass cannot override invalid shares | R-CG-03 |
| Valid price + missing evidence | `UNQUALIFIED`/`REFUSED` | Price pass cannot override evidence missing | R-CG-04 |
| WACC clamp + extreme projection mismatch | `REFUSED`/`UNQUALIFIED` | Both material → refusal; one material → approximate/unqualified | R-CG-05 |
| Mixed currencies + normalization | `REFUSED`/`APPROXIMATE` | Mixed currency blocks; normalization cannot cure it | R-CG-06 |
| Enterprise-only + invalid capital structure | `UNQUALIFIED`/`REFUSED` | EV bridge invalid blocks enterprise-only | R-CG-07 |
| Cutoff violation + valid financial data | `REFUSED` | Evidence cutoff wins over valid financials | R-CG-08 |
| Unknown warning + valid solver | `UNQUALIFIED`/`REFUSED` | Unknown warning fails closed | R-CG-09 |
| Exception during mandatory gate | `REFUSED` | Exception → refusal; no partial | R-CG-10 |
| Fallback API + missing context | `UNQUALIFIED`/`REFUSED` | Fallback cannot bypass context | R-CG-11 |
| Solver `SOLVED` + downstream blocking gate | `REFUSED`/`UNQUALIFIED` | Solver status diagnostic; downstream block wins | R-CG-12 |

### 8.2 Regression matrix requirements

| Area | Required tests |
|---|---|
| Public paths | `ValuationPipeline.run`, `benchmark.collector.collect`, `ModelRouter.run_all`, `ReverseDCFModel.run`, `reporting/dashboard`, Telegram, batch |
| Serialization | `FinalQualification` → `ValuationResult`/`TickerFacts` → report/Telegram → reconstruction; no field loss |
| Historical cutoff | valid financials + post-cutoff evidence; naive/malformed cutoff; future/missing source timestamp |
| False Solved | DUK/GOOGL/ORCL/META; zero_shares; negative_fcf; abnormal_margin; legacy `SOLVED` + block |
| False Rejected | AMZN/TSLA capex-driven; utilities/energy/materials cyclical; NFLX/GOOGL/META structural caliber; temporary margin compression; acquisitions/short history |
| Baseline/restore | every mutation has a valid baseline; restore after each; baseline re-run after suite |
| Contamination | fresh model/deep copy; no shared singleton; cross-test state check |
| Reproducibility | frozen snapshot ID, cutoff, seed, source hashes, command, deterministic output |
| Negative controls | T19 `currency_mismatch` harness-order and `heavy_capex` wrong-field must fail as test defects; production-order/correct-field must produce the expected qualification |
| Cross-gate | R-CG-01..R-CG-12 |
| Thresholds | boundary/sensitivity cases for share, capex, projection, WACC, quote freshness |

## 9. WP8 — Industry and migration completeness (Role B P1-5/P1-6)

### 9.1 11 GICS sectors

| GICS sector | Methodology | Data insufficiency vs methodology | Required behavior |
|---|---|---|---|
| Information Technology | Supported/conditional (software/semis/hardware/IT services) | Data insufficiency for evidence/price; methodology conditional for semis/hardware capex | FCF with SBC/capex; block/approximate as needed |
| Financials | Banks/insurers unsupported; payments supported; capital markets conditional | Methodology for banks/insurers; data for payments | Route banks/insurers to DDM/RIM/NAV; payments FCF with evidence/price |
| Health Care | Pharma/medtech supported/conditional; biotech unsupported/conditional | Methodology for biotech pipeline; data for mature pharma | Refuse/approximate biotech; standard FCF for mature |
| Consumer Discretionary | Conditional (cyclical) | Data insufficiency vs cycle methodology | Normalized cycle; evidence/price |
| Consumer Staples | Supported | Data insufficiency only | Standard FCF with evidence/price |
| Industrials | Conditional (cycle/capex) | Data vs cycle methodology | Normalized cycle; evidence/price |
| Communication Services | Conditional (content/AI capex, telecom) | Data vs caliber methodology | Caliber-aware; block/approximate |
| Energy | Conditional (commodity cycle) | Data vs cycle methodology | Normalized mid-cycle; evidence/price |
| Materials | Conditional (commodity cycle) | Data vs cycle methodology | Normalized mid-cycle; evidence/price |
| Utilities | Conditional (regulated/rate base) | Methodology for regulated returns; data for evidence/price | Block plain qualified on negative FCF; rate-base alternative |
| Real Estate | Unsupported FCF | Methodology | Route to NAV/FFO; never force FCF |

### 9.2 Migration requirements

- `ValuationResult.status`/`TickerFacts.rd_status` become diagnostic-only;
  `final_status`/`final_qualification` are authoritative.
- Add `is_production_qualified`/`is_enterprise_qualified`; no legacy consumer may
  interpret solver `SOLVED` as qualified.
- Renderers/collectors/Telegram must read `FinalQualification`; missing → refuse.
- Deprecation wrapper for legacy consumers; explicit `legacy_solver_status`, never
  named `qualified`.
- Versioned schema/contract; unsupported versions refuse.
- Golden/regression tests assert no solver-status final presentation.
- Migration documentation and a compatibility test matrix.

## 10. WP9 — Traceability matrix (Role B findings → Revision 1)

| Role B ID | Finding | Original contract | Revision 1 | Required regression | Status |
|---|---|---|---|---|---|
| P0-1 | FQE not enforceable | §7.1–7.6 (395–482) | §2 WP1 | R-FQE-01..06, R-CG-12 | Resolved by amendment |
| P0-2 | M1–M5 evidence integration | §5 (195–282) | §3 WP2 | R-EVID-01..10, R-CG-04/11 | Resolved by amendment |
| P0-3 | Enterprise-only independent EV/capital structure | §4.3 (167–193) | §4 WP3 | R-ENT-01..08, R-CG-07 | Resolved by amendment |
| P0-4 | Gate ordering/aggregation state machine | §7.2–7.5 (403–459) | §5 WP4 | R-STATE-01..10, R-CG-01..12 | Resolved by amendment |
| P1-1 | Financial qualification observability/sector/cycle | §3.4/§6 (119–128, 283–394) | §6 WP5 | R-FIN-01..20, R-FR-01..08 | Resolved; calibration required |
| P1-2 | Warning taxonomy | §3.3 (107–117) | §7 WP6 | R-WARN-01..08 | Resolved by amendment |
| P1-3 | Cross-gate scenarios | §10 (541–576) | §8.1 | R-CG-01..12 | Resolved by amendment |
| P1-4 | Regression completeness | §11 (581–615) | §8.2 | R-REG-01..20 | Resolved by amendment |
| P1-5 | M1–M5 compatibility/migration | §2/§5/§12 | §3/§9.2 | R-MIG-01..08, R-EVID-01..10 | Resolved; source-level verification required |
| P1-6 | Industry completeness | §8 (483–507) | §9.1 | R-IND-01..11 | Resolved by amendment |
| P1-7 | Threshold justification/sensitivity | §4.1/§6 | §4.5/§6.6 | R-THR-01..10 | Resolved; empirical calibration required |
| P1-8 | Status/display semantics | §7.3–7.5 | §2.4/§5.4 | R-STATUS-01..06 | Resolved by amendment |
| P1-9 | Exception/unknown handling | §7 | §5.3 | R-STATE-07..10, R-CG-10 | Resolved by amendment |
| Harness | T19 currency/heavy-capex artifacts | §9.3 (531–540) | §8.2 | R-HARNESS-01..04 | Resolved by harness contract; not production P0 |
| Verified/hypothetical | Verified defects vs risks | Role B §12 | §10/§12 | R-THR/R-FIN/R-FR | Resolved/calibration |

### 10.1 Residual calibration and source-level verification

- **Requires empirical calibration:** projection mismatch bands, WACC-clamp
  materiality, share-count materiality band, quote freshness policy, capex
  thresholds, history length. Calibration protocol and acceptance criteria are
  defined in §6.6/§4.5; exact values are provisional until calibrated.
- **Requires source-level verification during implementation:** FQE call-site
  wiring, M1–M5 builder integration, `ValuationResult`/`TickerFacts` migration,
  renderer/collector enforcement, serialization round-trip, context anti-forgery.
  Acceptance tests are specified; no source changes are made here.
- **No still-open P0/P1 contract gap:** all Role B P0/P1 findings are resolved by
  amendment, converted to defined calibration/source-verification work, or
  explicitly classified as harness-only/non-production. The second Role B review
  must challenge this claim.

## 11. Final verdict

**READY FOR SECOND INDEPENDENT ROLE B REVIEW.**

Revision 1 resolves the verified P0 contract defects (FQE enforcement, M1–M5
evidence integration, enterprise-only independence, complete state machine) and
the specified P1 gaps (financial calibration, warning registry, cross-gate and
regression completeness, industry/migration completeness, threshold policy,
status/exception semantics) with explicit interfaces, mappings, failure behavior,
and regression requirements.

This is a contract amendment only. It does **not** authorize Phase 2
implementation. The revised contract must be independently re-reviewed before any
implementation begins. No production source, test, qualification gate, or
original contract was modified; all T19 and T20 Phase 0/Phase 1/Role B artifacts
were preserved.
