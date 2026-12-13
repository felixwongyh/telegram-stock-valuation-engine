# T20 PHASE 1 — QUALIFICATION CONTRACT REVISION 2

Status: **READY FOR THIRD INDEPENDENT ROLE B REVIEW**
Scope: documentation-only complete amended contract. No production source, test,
qualification gate, original contract, Revision 1, or prior review was modified.
No Phase 2 implementation is authorized.

## 1. Baseline and integrity

| Item | Value |
|---|---|
| Current branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Original Phase 1 contract | 696 lines |
| First Role B review | 504 lines |
| Revision 1 | 1,020 lines |
| Second Role B review | 652 lines |
| T19 artifacts | 19 files preserved |
| Source/test/gate/prior-contract modifications | none detected |

### SHA256 recorded

| Artifact | SHA256 |
|---|---|
| `T20_PHASE1_QUALIFICATION_CONTRACT.md` | `bfedbc4db527f7f9025206d3ed229cfb872431fca56a6f4c0fc20b9590427806` |
| `T20_PHASE1_ROLE_B_INDEPENDENT_REVIEW.md` | `f1dc95b56e84f85bd15072a80b3e184011f8435414ed31eb8208b2ce0de18e74` |
| `T20_PHASE1_QUALIFICATION_CONTRACT_REV1.md` | `b0d095cb2998d2ce398c12ddcbbde9786333b606680538b93dd2297558f307df` |
| `T20_PHASE1_ROLE_B_SECOND_INDEPENDENT_REVIEW.md` | `dcce70700e1affbab3cec7d1b7be4276cdf9699acd8838c1d9e853a5f97b82cc` |
| `T20_PHASE0_ROOT_CAUSE_CONSOLIDATION.md` | `1e9a45a7d76e28303fb5e75ed3d40a2a84e1bac0b742c5535dfad743323eb573` |

All prior artifacts are preserved unchanged.

## 2. Design principles

1. Fail closed; no unauthenticated result can be qualified.
2. One authoritative final decision, issued only by the FQE.
3. Evidence and final qualification are authenticated objects, not freely
   constructible data.
4. Solver status is diagnostic only.
5. Missing, stale, conflicting, unknown, or unverified evidence is never zero.
6. Deterministic gate aggregation; no later gate erases an earlier block.
7. Financial rules are versioned calibrated policy, not universal economic laws.
8. Unsupported methodology and missing evidence are distinct.
9. Every requirement has a stable acceptance-test ID.
10. No Phase 2 implementation without a third independent review and explicit
    project-owner approval.

## 3. P0-1 — Authentic final qualification issuance

### 3.1 Trust model

The FQE is the only authorized issuer. It uses an **Ed25519 signing boundary**:
the private key is held in an FQE-controlled KMS/HSM/key-store; verifiers hold
only public keys from a versioned key registry. A frozen dataclass, public builder
ID, caller-supplied issuer name, boolean, or unverified hash is not sufficient.

### 3.2 Types

```python
class FinalStatus(str, Enum):
    QUALIFIED = "qualified"
    QUALIFIED_ENTERPRISE_ONLY = "qualified_enterprise_only"
    APPROXIMATE = "approximate"
    UNQUALIFIED = "unqualified"
    REFUSED = "refused"
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True)
class FinalQualificationPayload:
    ticker: str
    model_name: str
    as_of: datetime
    valuation_cutoff: datetime
    schema_version: str
    contract_version: str
    request_id: str
    nonce: str
    input_hash: str
    context_hash: str
    solver_status: str                 # diagnostic
    final_status: FinalStatus
    enterprise_status: str             # QUALIFIED/APPROXIMATE/UNQUALIFIED/REFUSED/NOT_APPLICABLE
    per_share_status: str              # QUALIFIED/APPROXIMATE/UNQUALIFIED/REFUSED/NOT_APPLICABLE
    enterprise_only: bool
    gate_results_digest: str
    blocking_codes: Tuple[str, ...]
    warning_codes: Tuple[str, ...]
    limitations: Tuple[str, ...]
    evidence_context_id: str
    price_basis_status: str
    price_timestamp: Optional[datetime]
    share_basis_status: str
    industry_compatibility: str
    target_ev_basis: str
    enterprise_value: Optional[float]
    value_per_share: Optional[float]
    diagnostic_only: bool
    issued_at: datetime
    expires_at: datetime
    issuer_id: str
    key_id: str
    key_version: str


@dataclass(frozen=True)
class AuthenticatedFinalQualification:
    payload: FinalQualificationPayload
    signature: bytes                   # Ed25519 over canonical payload
    canonicalization_version: str

    def verify(
        self,
        *,
        verifier: "QualificationVerifier",
        expected_input_hash: str,
        expected_context_hash: str,
        expected_request_id: str,
        now: datetime,
    ) -> "VerificationResult": ...
```

`FinalQualificationPayload` is a payload, not a trusted qualification. Only
`FinalQualificationIssuer.issue()` may create `AuthenticatedFinalQualification`.

### 3.3 Issuer and key registry

```python
class KeyStatus(str, Enum):
    ACTIVE = "active"
    ROTATED = "rotated"
    REVOKED = "revoked"


@dataclass(frozen=True)
class KeyRecord:
    key_id: str
    key_version: str
    issuer_id: str
    public_key: bytes
    status: KeyStatus
    not_before: datetime
    not_after: datetime
    revoked_at: Optional[datetime]


class FinalQualificationIssuer:
    def __init__(self, issuer_id: str, key_id: str, key_version: str, signer): ...
    def issue(self, payload: FinalQualificationPayload) -> AuthenticatedFinalQualification: ...
```

- **Algorithm:** Ed25519 over `SHA256(canonical_payload)`.
- **Canonicalization:** `t20-canonical-json-v1`: sorted keys, UTF-8, finite
  numbers only, canonical UTC ISO-8601 datetimes, no NaN/Infinity, explicit nulls.
- **Key ownership:** private key only in the issuer boundary (KMS/HSM); renderers,
  collectors, Telegram, and batch processes hold public keys only.
- **Key rotation:** `key_id`/`key_version`; `ACTIVE`/`ROTATED`/`REVOKED`; old
  envelopes verify with the key valid at issue until `not_after`/expiry; revoked
  keys fail after `revoked_at`.
- **Verification:** signature, issuer allowlist, key status/validity, schema/
  contract version, expiry, `input_hash`, `context_hash`, `request_id`/`nonce`,
  canonical digest. Any failure → `AUTHENTICATION_FAILED`/`REPLAY_DETECTED`/
  `KEY_REVOKED`/`KEY_UNKNOWN` and final `REFUSED`.
- **Replay:** `request_id` + `nonce` consumed by verifier; cross-request reuse →
  `REPLAY_DETECTED`; expiry invalidates.
- **Process boundary:** issuer signs in its process/KMS; verifiers use public key
  registry; no shared secret in renderers.
- **Serialization:** authenticated envelope carries payload + signature + key ID/
  version + canonicalization version; deserialization verifies before constructing
  a trusted result; missing auth → `AUTHENTICATION_FAILED`.
- **Legacy consumers:** `ValuationResult.status`/`TickerFacts.rd_status` are
  diagnostic; only `AuthenticatedFinalQualification.verify()` can authorize
  qualified display; no auth/legacy payload → `REFUSED`/`UNQUALIFIED`.

### 3.4 Mandatory tests (P0-1)

| ID | Case | Expected |
|---|---|---|
| T20-R2-FQE-001 | Caller-created `FinalQualificationPayload` without issuer envelope | Not qualified; `AUTHENTICATION_FAILED` |
| T20-R2-FQE-002 | Modified payload field after signing | `AUTHENTICATION_FAILED`; `REFUSED` |
| T20-R2-FQE-003 | Forged issuer ID | `AUTHENTICATION_FAILED`; `REFUSED` |
| T20-R2-FQE-004 | Forged signature | `AUTHENTICATION_FAILED`; `REFUSED` |
| T20-R2-FQE-005 | Unknown key ID | `KEY_UNKNOWN`; `REFUSED` |
| T20-R2-FQE-006 | Revoked key | `KEY_REVOKED`; `REFUSED` |
| T20-R2-FQE-007 | Stale input hash | `INPUT_HASH_MISMATCH`; `REFUSED` |
| T20-R2-FQE-008 | Context hash mismatch | `CONTEXT_HASH_MISMATCH`; `REFUSED` |
| T20-R2-FQE-009 | Cross-request token reuse | `REPLAY_DETECTED`; `REFUSED` |
| T20-R2-FQE-010 | Serialization tampering | `AUTHENTICATION_FAILED`; `REFUSED` |
| T20-R2-FQE-011 | Deserialization missing auth | `AUTHENTICATION_FAILED`; `REFUSED` |
| T20-R2-FQE-012 | Legacy solver `SOLVED` without auth | `REFUSED`/`UNQUALIFIED`; no qualified display |
| T20-R2-FQE-013 | Valid signed envelope | Verified; final status as payload |
| T20-R2-FQE-014 | Key rotation overlap | Verify with valid key; expired/revoked fail |
| T20-R2-FQE-015 | Cross-process public-key verification | Verified without private key |

## 4. P0-2 — Authentic qualification context

### 4.1 Types

```python
class EvidenceStatus(str, Enum):
    QUALIFIED = "qualified"
    REJECTED = "rejected"
    UNRESOLVED = "unresolved"
    MISSING = "missing"


@dataclass(frozen=True)
class QualificationContextPayload:
    context_id: str
    schema_version: str
    contract_version: str
    builder_id: str
    builder_key_id: str
    builder_key_version: str
    ticker: str
    cik: str
    accession: str
    form: str
    valuation_cutoff: datetime
    request_id: str
    nonce: str
    observations_digest: str
    cutoff_result_digest: str
    mapping_decisions_digest: str
    snapshot_fingerprint: str
    snapshot_mac: str
    snapshot_status: str
    snapshot_payload_digest: str
    status: EvidenceStatus
    reason_codes: Tuple[str, ...]
    input_hash: str
    context_hash: str
    provenance_ids: Tuple[str, ...]
    source_timestamps: Mapping[str, datetime]
    created_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class AuthenticatedQualificationContext:
    payload: QualificationContextPayload
    signature: bytes
    canonicalization_version: str

    def verify(
        self,
        *,
        builder_registry: "BuilderRegistry",
        key_registry: "KeyRegistry",
        expected_ticker: str,
        expected_cutoff: datetime,
        expected_input_hash: str,
        expected_request_id: str,
        now: datetime,
    ) -> "ContextVerification": ...
```

### 4.2 Builder registration and trust boundary

```python
@dataclass(frozen=True)
class BuilderRecord:
    builder_id: str
    key_id: str
    key_version: str
    public_key: bytes
    status: KeyStatus
    authorized_scope: Tuple[str, ...]  # M1-M5 evidence, ticker/cutoff


class ProductionQualificationContextBuilder:
    BUILDER_ID = "production-evidence-builder"
    def build(self, ticker: str, cutoff: datetime, *, request_id: str,
              identity_resolver, filing_provider, mapping_provider,
              clock) -> AuthenticatedQualificationContext: ...
```

- Only registered builders with an active key may issue.
- Private builder key is held in the builder boundary (KMS/HSM), not in the
  model/renderer/collector.
- Builder constructs M1–M5 evidence, composes `QualifiedSnapshot`, canonicalizes
  the payload, signs with Ed25519, and returns the authenticated context.
- `QualifiedSnapshot` remains non-serializable; the payload carries its
  fingerprint/MAC/status/digest and canonical snapshot payload digest. Cross-process
  verification uses the builder signature + snapshot MAC/fingerprint; no raw
  capability is serialized.

### 4.3 Verification and binding

`AuthenticatedQualificationContext.verify()` checks:

1. Builder allowlist and builder key status/validity.
2. Ed25519 signature over canonical payload.
3. Schema/contract version support.
4. `context_hash` and `input_hash` canonical recomputation.
5. Ticker, cutoff, request ID, nonce.
6. Snapshot fingerprint/MAC/status and snapshot payload digest.
7. Source timestamps and cutoff eligibility.
8. Expiry/replay cache.

Any failure → `EVIDENCE_AUTHENTICATION_FAILED`/`EVIDENCE_REPLAY_DETECTED`/
`EVIDENCE_KEY_REVOKED`/`EVIDENCE_SCHEMA_VERSION_UNSUPPORTED`/`EVIDENCE_*`; final
`REFUSED`/`UNQUALIFIED`; never `QUALIFIED`.

### 4.4 M1–M5 mapping

| Source | Mapping |
|---|---|
| `QualificationStatus.QUALIFIED` | `EVIDENCE_QUALIFIED`; pass only if all else |
| `QualificationStatus.MISSING_EVIDENCE` | `EVIDENCE_CONTEXT_MISSING`; no qualified |
| `QualificationStatus.REJECTED` | `EVIDENCE_REJECTED`; refuse |
| `QualificationStatus.UNRESOLVED` | `EVIDENCE_UNRESOLVED`; refuse/unqualified |
| Unknown status | `EVIDENCE_STATUS_UNKNOWN`; refuse |
| `CutoffStatus.ELIGIBLE` | `EVIDENCE_CUTOFF_ELIGIBLE`; pass |
| `CutoffStatus.INELIGIBLE` | `EVIDENCE_CUTOFF_INELIGIBLE`; refuse |
| `CutoffStatus.REFUSED` | `EVIDENCE_CUTOFF_REFUSED`; refuse |
| `SnapshotStatus.QUALIFIED` | `EVIDENCE_SNAPSHOT_QUALIFIED`; pass |
| `SnapshotStatus.PARTIAL/INCOHERENT/REFUSED` | `EVIDENCE_SNAPSHOT_*`; refuse/unqualified |
| `MappingStatus.EXACT/ACCEPTED` | `EVIDENCE_MAPPING_ACCEPTED`; pass with identity binding |
| `MappingStatus.AMBIGUOUS/REFUSED` | `EVIDENCE_MAPPING_AMBIGUOUS/REFUSED`; refuse/unqualified |
| `PitCutoffReasonCode` values | `EVIDENCE_M4_REFUSAL` with `detail_code`; refuse |
| `FilingFactReasonCode` values | `EVIDENCE_M1_REFUSAL` with `detail_code`; refuse |
| `ConceptReasonCode` values | `EVIDENCE_M3_REFUSAL` with `detail_code`; refuse |
| Unknown/unmapped | `EVIDENCE_UNKNOWN_REFUSAL`; refuse |

All M1–M5 refusal codes are non-pass; layer-level codes carry the exact source enum
value in `detail_code`. No unknown enum is silently accepted.

### 4.5 Tests (P0-2)

| ID | Case | Expected |
|---|---|---|
| T20-R2-CTX-001 | Direct caller construction | `EVIDENCE_AUTHENTICATION_FAILED`; refuse |
| T20-R2-CTX-002 | Forged builder ID | `EVIDENCE_BUILDER_UNKNOWN`; refuse |
| T20-R2-CTX-003 | Forged capability/signature | `EVIDENCE_AUTHENTICATION_FAILED`; refuse |
| T20-R2-CTX-004 | Modified context field | `EVIDENCE_AUTHENTICATION_FAILED`; refuse |
| T20-R2-CTX-005 | Reuse with different valuation inputs | `EVIDENCE_INPUT_HASH_MISMATCH`; refuse |
| T20-R2-CTX-006 | Reuse across requests | `EVIDENCE_REPLAY_DETECTED`; refuse |
| T20-R2-CTX-007 | Stale schema version | `EVIDENCE_SCHEMA_VERSION_UNSUPPORTED`; refuse |
| T20-R2-CTX-008 | Unknown M1–M5 enum | `EVIDENCE_UNKNOWN_REFUSAL`; refuse |
| T20-R2-CTX-009 | Missing provenance | `EVIDENCE_PROVENANCE_MISSING`; refuse |
| T20-R2-CTX-010 | Invalid cutoff | `EVIDENCE_CUTOFF_INVALID`; refuse |
| T20-R2-CTX-011 | Source timestamp mismatch | `EVIDENCE_TEMPORAL_MISMATCH`; refuse |
| T20-R2-CTX-012 | MAC/signature failure | `EVIDENCE_AUTHENTICATION_FAILED`; refuse |
| T20-R2-CTX-013 | Revoked builder key | `EVIDENCE_KEY_REVOKED`; refuse |
| T20-R2-CTX-014 | Cross-process verification | Verify with public key; no private key |
| T20-R2-CTX-015 | Serialization round-trip | Verified; no provenance loss |
| T20-R2-CTX-016 | Replay of valid context | `EVIDENCE_REPLAY_DETECTED`; refuse |
| T20-R2-CTX-017 | Valid context | `EVIDENCE_QUALIFIED`; eligible |
| T20-R2-CTX-018 | M1–M5 refusal mapping | Correct layer code/detail; refuse |
| T20-R2-CTX-019 | Missing context | `EVIDENCE_CONTEXT_MISSING`; refuse |
| T20-R2-CTX-020 | Expired context | `EVIDENCE_STALE`; refuse |

## 5. P0-3 — Complete independent enterprise-value bridge

### 5.1 Component states

```python
class ComponentState(str, Enum):
    VERIFIED_VALUE = "verified_value"
    VERIFIED_ZERO = "verified_zero"
    NOT_APPLICABLE_WITH_EVIDENCE = "not_applicable_with_evidence"
    MISSING = "missing"
    STALE = "stale"
    CONFLICTING = "conflicting"
    UNVERIFIED = "unverified"
```

Only `VERIFIED_VALUE`, `VERIFIED_ZERO`, and
`NOT_APPLICABLE_WITH_EVIDENCE` are usable. `MISSING`, `STALE`, `CONFLICTING`, and
`UNVERIFIED` are never treated as zero.

### 5.2 Evidence schema

```python
@dataclass(frozen=True)
class ComponentEvidence:
    name: str
    state: ComponentState
    value: Optional[float]
    currency: str
    source: str
    source_timestamp: datetime
    statement_cutoff: datetime
    evidence_id: str
    materiality: str
    fx_rate: Optional[float]
    fx_source: Optional[str]
    fx_timestamp: Optional[datetime]
    double_count_flag: bool


@dataclass(frozen=True)
class EnterpriseValueEvidence:
    target_ev: Optional[float]
    target_ev_currency: str
    target_ev_source: str
    target_ev_timestamp: datetime
    statement_cutoff: datetime
    market_cap_or_source_ev: Optional[float]
    cash: ComponentEvidence
    restricted_cash: ComponentEvidence
    short_term_debt: ComponentEvidence
    long_term_debt: ComponentEvidence
    current_debt_maturities: ComponentEvidence
    preferred_equity: ComponentEvidence
    minority_interest: ComponentEvidence
    lease_liabilities: ComponentEvidence
    pension_obligations: ComponentEvidence
    other_material_claims: ComponentEvidence
    non_operating_assets: ComponentEvidence
    fx_provenance: Tuple[str, ...]
    double_count_flags: Tuple[str, ...]
    bridge_version: str
```

### 5.3 Formula and signs

For `QUALIFIED_MARKET_EV` (independent source EV), the source EV is used only if
the bridge independently recomputes it. For a derived EV:

```
EV = MarketCap
   + ShortTermDebt
   + LongTermDebt
   + CurrentDebtMaturities
   + PreferredEquity
   + MinorityInterest
   + LeaseLiabilities(if not already in debt)
   + PensionObligations(if material)
   + OtherMaterialClaims
   - CashAndCashEquivalents
   - RestrictedCash(if non-operating)
   - NonOperatingAssets
```

Rules:

- Debt includes current maturities; if `CurrentDebtMaturities` is separately listed
  and already included, set the double-count flag and do not add twice.
- Leases are added only if not already included in debt; `debt_includes_leases`
  prevents double counting.
- Preferred/minority are separate claims; no double counting with debt.
- Cash excludes restricted cash; restricted cash is excluded only with evidence
  that it is non-operating.
- Pension/other claims are added only if material and verified; otherwise
  `NOT_APPLICABLE_WITH_EVIDENCE` or block.
- Missing debt/cash/lease/preferred/minority is not zero; it blocks
  `QUALIFIED_ENTERPRISE_ONLY`.
- FX: every component has a currency; convert to target EV currency with a
  source/rate/timestamp; missing/conflicting FX → block.
- Cutoff: every component statement date ≤ valuation cutoff; stale beyond policy
  → `STALE`; inconsistent dates → `CONFLICTING`.
- Materiality: component materiality is `max(1% of EV, calibrated floor)`; the
  floor/percentage is versioned policy, not universal. Missing debt/cash always
  blocks regardless of materiality; missing pension/other claims may be
  `NOT_APPLICABLE_WITH_EVIDENCE` only when immaterial and evidence supports it.
- Independent recomputation: `EnterpriseValueBridgeVerifier.verify()` recomputes
  EV from components and compares to the source EV within a calibrated tolerance
  (default 1%, versioned); mismatch → `EV_BRIDGE_MISMATCH`.

### 5.4 Enterprise-only semantics

- `QUALIFIED_ENTERPRISE_ONLY`: EV bridge fully verified, all enterprise gates
  pass, no conditional enterprise limitation; `per_share_status=UNQUALIFIED`;
  `value_per_share=None`.
- `APPROXIMATE` with `enterprise_only=True`: enterprise result has conditional
  limitations; `enterprise_status=APPROXIMATE`; `per_share_status=UNQUALIFIED`;
  `value_per_share=None`.
- `QUALIFIED` requires per-share eligibility; enterprise-only cannot carry a
  per-share value.
- `UNQUALIFIED`/`REFUSED` values are `None` unless `diagnostic_only=True`; a
  diagnostic value must never be displayed as qualified.
- `FinalQualificationPayload` carries `enterprise_only`, `enterprise_status`,
  `per_share_status`, and value nullability is enforced by the FQE.

### 5.5 Tests (P0-3)

| ID | Case | Expected |
|---|---|---|
| T20-R2-EV-001 | Missing debt | `EV_COMPONENT_MISSING`; no enterprise-only |
| T20-R2-EV-002 | Missing cash | `EV_COMPONENT_MISSING`; no enterprise-only |
| T20-R2-EV-003 | Verified zero debt | `VERIFIED_ZERO`; eligible if all else |
| T20-R2-EV-004 | Verified zero cash | `VERIFIED_ZERO`; eligible if all else |
| T20-R2-EV-005 | Stale debt | `EV_COMPONENT_STALE`; no enterprise-only |
| T20-R2-EV-006 | Stale cash | `EV_COMPONENT_STALE`; no enterprise-only |
| T20-R2-EV-007 | Missing material leases | `EV_COMPONENT_MISSING`; no enterprise-only |
| T20-R2-EV-008 | Double-counted leases | `EV_DOUBLE_COUNT`; no enterprise-only |
| T20-R2-EV-009 | Missing minority interest | `EV_COMPONENT_MISSING`; no enterprise-only |
| T20-R2-EV-010 | Missing preferred equity | `EV_COMPONENT_MISSING`; no enterprise-only |
| T20-R2-EV-011 | Mixed currencies | `EV_CURRENCY_MISMATCH`; no enterprise-only |
| T20-R2-EV-012 | Inconsistent cutoff | `EV_CUTOFF_MISMATCH`; no enterprise-only |
| T20-R2-EV-013 | Incomplete EV evidence | `EV_EVIDENCE_INCOMPLETE`; no enterprise-only |
| T20-R2-EV-014 | Valid EV, invalid per-share | `QUALIFIED_ENTERPRISE_ONLY`; no PPS |
| T20-R2-EV-015 | Invalid EV, valid per-share | `REFUSED`/`UNQUALIFIED`; no enterprise-only |
| T20-R2-EV-016 | Independent recomputation mismatch | `EV_BRIDGE_MISMATCH`; no enterprise-only |
| T20-R2-EV-017 | Missing pension/other claim material | `EV_COMPONENT_MISSING`; no enterprise-only |
| T20-R2-EV-018 | Valid enterprise-only | `QUALIFIED_ENTERPRISE_ONLY`; PPS null |

## 6. P0-4 — Complete deterministic state machine

### 6.1 Enums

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
    NOT_APPLICABLE = "not_applicable"
    UNKNOWN = "unknown"


class GateScope(str, Enum):
    ENTERPRISE = "enterprise"
    PER_SHARE = "per_share"
    BOTH = "both"
```

### 6.2 Complete gate mapping

| GateStatus | Valid GateSeverity | Outcome | Final effect |
|---|---|---|---|
| PASS | INFO, WARNING | PASS | no block |
| WARN | INFO, WARNING | WARN | no block; disclose |
| CONDITIONAL_BLOCK | CONDITIONAL | CONDITIONAL | approximate only |
| UNCONDITIONAL_BLOCK | UNCONDITIONAL | BLOCK | refuse |
| REFUSAL | REFUSAL | REFUSAL | refuse |
| NOT_APPLICABLE | NOT_APPLICABLE | NOT_APPLICABLE | route out for scope |
| UNKNOWN | UNKNOWN | UNKNOWN | refuse |
| ERROR | REFUSAL, UNKNOWN | ERROR | refuse |
| PARTIAL | REFUSAL, UNKNOWN | PARTIAL | refuse |
| Any other combination | any | ERROR | refuse |

`required=True` gates are mandatory; missing → `PARTIAL`/`REFUSED`.
`required=False` gates are informational only; missing → `NOT_APPLICABLE`/`INFO`
with no block. A gate affecting qualification must be `required=True`.

### 6.3 Precedence

1. Any required `REFUSAL`/`ERROR`/`UNKNOWN`/`PARTIAL`/missing → `REFUSED`.
2. Any `UNCONDITIONAL_BLOCK` → `REFUSED`.
3. `NOT_APPLICABLE` (G1, no higher refusal) → `NOT_APPLICABLE`.
4. Solver number exists; mandatory conditional/unverified and no approximate
   path → `UNQUALIFIED`.
5. Conditional limitations allowed and disclosed → `APPROXIMATE`.
6. Enterprise gates pass, per-share not eligible, no conditional enterprise
   limitation → `QUALIFIED_ENTERPRISE_ONLY`.
7. All gates pass, per-share eligible → `QUALIFIED`.

No later gate erases a prior block. All gate results and codes are collected and
serialized; no short-circuit hides a failure.

### 6.4 Special cases

- Multiple simultaneous failures: collect all; highest priority wins; all codes
  serialized.
- Unknown gate status/warning: `REFUSED`.
- Mandatory gate exception: `ERROR`/`REFUSED`.
- Partial execution: `PARTIAL`/`REFUSED`.
- Serialization failure: `SERIALIZATION_FAILURE`/`REFUSED`.
- Legacy solver `SOLVED` + downstream block: final `REFUSED`/`UNQUALIFIED`;
  solver status diagnostic.
- `APPROXIMATE`→`QUALIFIED`: only a full re-evaluation with all gates passing;
  no promotion from a prior approximate/partial result.
- `NOT_APPLICABLE`: methodology incompatibility; not a data-insufficiency label.
- Enterprise-only approximate: `APPROXIMATE` with `enterprise_only=True`,
  `per_share_status=UNQUALIFIED`, `value_per_share=None`.

### 6.5 Tests (P0-4)

| ID | Case | Expected |
|---|---|---|
| T20-R2-STATE-001 | Later pass after block | Prior block persists; `REFUSED` |
| T20-R2-STATE-002 | Multiple blocks/different scopes | Highest priority; all codes |
| T20-R2-STATE-003 | Unknown warning + valid solver | `REFUSED`/`UNQUALIFIED` |
| T20-R2-STATE-004 | Mandatory gate exception | `REFUSED` |
| T20-R2-STATE-005 | Partial execution | `REFUSED` |
| T20-R2-STATE-006 | Serialization failure | `REFUSED` |
| T20-R2-STATE-007 | Legacy `SOLVED` + block | `REFUSED`/`UNQUALIFIED` |
| T20-R2-STATE-008 | Approximate→qualified attempt | No promotion; re-evaluation required |
| T20-R2-STATE-009 | Missing optional gate | No block; `NOT_APPLICABLE`/INFO |
| T20-R2-STATE-010 | Missing required gate | `REFUSED`/`PARTIAL` |
| T20-R2-STATE-011 | NOT_APPLICABLE bank | `NOT_APPLICABLE` |
| T20-R2-STATE-012 | Enterprise-only approximate | `APPROXIMATE`; PPS null |
| T20-R2-STATE-013 | Multiple scopes | Per-scope status; no erasure |
| T20-R2-STATE-014 | Unknown gate status | `REFUSED` |
| T20-R2-STATE-015 | All gates pass | `QUALIFIED` |

## 7. P1 — Financial calibration and false-rejected control

### 7.1 Negative FCF

`normalized_fcf = OCF - maintenance_capex`; `maintenance_capex = min(total_capex,
D&A)` unless a disclosed maintenance capex is available.

| Class | Observable criteria | Minimum evidence | Final behavior |
|---|---|---|---|
| Structural | normalized FCF ≤0 for 2 of last 3 years, or revenue decline, or no path | 3 years | `REFUSED`/`UNQUALIFIED` |
| Temporary | TTM FCF<0, normalized FCF>0, one-off capex/SBC/NWC | 3 years | `APPROXIMATE` |
| Cyclical | trough FCF<0, mid-cycle normalized FCF>0 | 5 years/cycle | `APPROXIMATE` |
| Capex-driven | capex/OCF≥1, growth capex separable, normalized FCF>0 | 3 years | `APPROXIMATE` |
| Ambiguous | <3 years or missing maintenance capex | — | `REFUSED` |

No rule auto-rejects every negative-FCF company. Five years is required for a
fully qualified history; three years for conditional.

### 7.2 Capex

- Maintenance capex: `min(total_capex, D&A)` or disclosed.
- Growth capex: `total_capex - maintenance_capex`.
- Inputs: total/maintenance/growth capex, OCF, revenue, D&A, history, industry.
- Classes: `HEAVY_CAPEX_MAINTENANCE` (maintenance/OCF≥0.70), `HEAVY_CAPEX_GROWTH`
  (growth/OCF≥0.30 and total/OCF≥0.70), `HEAVY_CAPEX_TEMPORARY` (current/OCF≥1.0
  but historical average<0.70), `HEAVY_CAPEX_STRUCTURAL` (≥0.70 for ≥3 years),
  `HEAVY_CAPEX_REPORTING` (missing/inconsistent).
- Maintenance/growth/temporary/structural → `APPROXIMATE` with capex-normalized
  FCF; reporting → `REFUSED`; capex/OCF alone never an unconditional rejection.

### 7.3 Projection-caliber mismatch

Provisional calibrated bands:

| Segment | Conditional | Severe |
|---|---:|---:|
| Mature stable | >25% | >50% or sign flip |
| Cyclical | >50% | >100% or sign flip |
| High-growth/capital-intensive | >75% | >150% or sign flip |
| Structural content/cloud | >75% | >150% or sign flip |
| Unknown | >50% | >100% or sign flip |

These are versioned policy bands. Calibration requires historical gap distributions
by segment, boundary tests, sensitivity, and false-Solved/false-Rejected
acceptance; exact values are not universal economic laws.

### 7.4 Abnormal margins

- Impossible/inconsistent (`OI>revenue`, `OI>gross profit`, `gross_profit<0`,
  `OI<0` with positive revenue, TTM/annual mismatch) → `REFUSED`.
- Temporary compression/restructuring/acquisition/divestiture/cyclicality →
  `APPROXIMATE` with normalized margin and evidence.
- Industry exceptions (financials/REITs) use their own metrics.

### 7.5 WACC clamp and normalization

- Materiality by impact on implied CAGR/EV: provisional >25 bps and >0.5 pp →
  conditional; >50 bps or >1 pp → refusal/strong; calibrated/versioned.
- Immaterial clamp may remain `QUALIFIED` with disclosure.
- Normalization must be evidence-backed/provenance-stamped; concealment →
  `REFUSED`; evidence-backed → `APPROXIMATE`; no silent sign/scale change.

### 7.6 Calibration governance

- Dataset: frozen T19 50-stock universe plus sector samples; minimum N per
  segment; historical gap/margin/capex distributions.
- Methodology: pre-registered; boundary tests; sensitivity; false-Solved and
  false-Rejected acceptance.
- Versioning: `calibration_id`, `calibration_version`, approval by project
  owner/quant lead; no production change without a calibration record.
- False-Rejected negative controls: AMZN/TSLA capex, utilities/energy/materials
  cyclical, NFLX/GOOGL/META structural caliber, temporary margin compression,
  acquisitions/short history must remain `APPROXIMATE` where economically valid,
  not `REFUSED`/`UNQUALIFIED`.

### 7.7 Tests

`T20-R2-FIN-001..020` cover structural/temporary/cyclical/capex/ambiguous
negative FCF, maintenance/growth/temporary/structural/reporting capex, projection
bands, abnormal margins, WACC clamp, normalization, and history. `T20-R2-FR-001..010`
cover economically valid false-Rejected controls. Exact expected statuses are in
§9.

## 8. P1 — Warning registry and severity consistency

### 8.1 Severity enum

`WarningSeverity` = `INFO`, `WARNING`, `CONDITIONAL`, `UNCONDITIONAL`, `REFUSAL`,
`NOT_APPLICABLE`, `UNKNOWN`. Each registry row has exactly one severity. Any
context-dependent policy is expressed as a deterministic selector with exact
inputs; no dual-severity row.

### 8.2 Registry

| Code | Description | Severity | Blocking policy | Scope | Required evidence | Serialization |
|---|---|---|---|---|---|---|
| `EVIDENCE_CONTEXT_MISSING` | No verified context | REFUSAL | Block qualified | BOTH | Context | Always |
| `EVIDENCE_AUTHENTICATION_FAILED` | Signature/MAC failure | REFUSAL | Block | BOTH | Auth evidence | Always |
| `EVIDENCE_REPLAY_DETECTED` | Replay | REFUSAL | Block | BOTH | Request/nonce | Always |
| `EVIDENCE_KEY_UNKNOWN` | Unknown builder key | REFUSAL | Block | BOTH | Key ID | Always |
| `EVIDENCE_KEY_REVOKED` | Revoked builder key | REFUSAL | Block | BOTH | Key status | Always |
| `EVIDENCE_SCHEMA_VERSION_UNSUPPORTED` | Old/unknown schema | REFUSAL | Block | BOTH | Version | Always |
| `EVIDENCE_M1_REFUSAL` | M1 filing-fact refusal | REFUSAL | Block | BOTH | detail_code | Always |
| `EVIDENCE_M2_REFUSAL` | M2/PIT refusal | REFUSAL | Block | BOTH | detail_code | Always |
| `EVIDENCE_M3_REFUSAL` | M3 concept refusal | REFUSAL | Block | BOTH | detail_code | Always |
| `EVIDENCE_M4_REFUSAL` | M4 cutoff refusal | REFUSAL | Block | BOTH | detail_code | Always |
| `EVIDENCE_M5_REFUSAL` | M5 snapshot refusal | REFUSAL | Block | BOTH | detail_code | Always |
| `EVIDENCE_UNKNOWN_REFUSAL` | Unknown evidence code | REFUSAL | Block | BOTH | raw code | Always |
| `EVIDENCE_CUTOFF_INVALID` | Invalid cutoff | REFUSAL | Block | BOTH | Cutoff | Always |
| `EVIDENCE_STALE` | Expired context | REFUSAL | Block | BOTH | Expiry | Always |
| `PRICE_TIMESTAMP_MISSING` | No genuine quote time | CONDITIONAL | Per-share block; enterprise only if EV verified | PER_SHARE | Quote | Always |
| `PRICE_FUTURE` | Future quote | UNCONDITIONAL | Block | BOTH | Timestamp | Always |
| `PRICE_STALE` | Stale quote | UNCONDITIONAL | Block per-share | PER_SHARE | Timestamp/window | Always |
| `PRICE_TIMESTAMP_UNTRUSTED` | Naive/hostile time | UNCONDITIONAL | Block | BOTH | Type | Always |
| `PRICE_INVALID` | Invalid price | UNCONDITIONAL | Block | BOTH | Price | Always |
| `SHARES_INVALID` | Zero/negative shares | UNCONDITIONAL | Block | BOTH | Shares | Always |
| `SHARE_BASIS_MISMATCH` | Unreconciled basis | CONDITIONAL | Block per-share; escalate if unexplained residual > calibrated materiality | PER_SHARE | Reconciliation | Always |
| `STALE_SHARE_COUNT` | Stale shares | UNCONDITIONAL | Block per-share | PER_SHARE | Effective date | Always |
| `CORPORATE_ACTION_UNADJUSTED` | Unadjusted action | UNCONDITIONAL | Block per-share | PER_SHARE | Action evidence | Always |
| `CURRENCY_MISMATCH` | Mixed currencies | UNCONDITIONAL | Block | BOTH | Currency | Always |
| `MARKET_CAP_IDENTITY_BROKEN` | Market cap identity | UNCONDITIONAL | Block | BOTH | Price×shares | Always |
| `EV_COMPONENT_MISSING` | EV component missing | UNCONDITIONAL | Block enterprise-only | ENTERPRISE | Component | Always |
| `EV_COMPONENT_STALE` | EV component stale | UNCONDITIONAL | Block enterprise-only | ENTERPRISE | Timestamp | Always |
| `EV_COMPONENT_CONFLICTING` | EV component conflict | UNCONDITIONAL | Block enterprise-only | ENTERPRISE | Conflict | Always |
| `EV_CURRENCY_MISMATCH` | EV currency mismatch | UNCONDITIONAL | Block enterprise-only | ENTERPRISE | FX | Always |
| `EV_CUTOFF_MISMATCH` | EV cutoff mismatch | UNCONDITIONAL | Block enterprise-only | ENTERPRISE | Cutoff | Always |
| `EV_DOUBLE_COUNT` | Double-counted component | UNCONDITIONAL | Block enterprise-only | ENTERPRISE | Flags | Always |
| `EV_BRIDGE_MISMATCH` | Independent recompute mismatch | UNCONDITIONAL | Block enterprise-only | ENTERPRISE | Recompute | Always |
| `NEGATIVE_FCF_STRUCTURAL` | Structural negative FCF | UNCONDITIONAL | Block | BOTH | Normalized FCF | Always |
| `NEGATIVE_FCF_TEMPORARY` | Temporary negative FCF | CONDITIONAL | Approximate only | BOTH | Normalized FCF | Always |
| `NEGATIVE_FCF_CYCLICAL` | Cyclical negative FCF | CONDITIONAL | Approximate only | BOTH | Mid-cycle | Always |
| `NEGATIVE_FCF_CAPEX` | Capex-driven negative FCF | CONDITIONAL | Approximate only | BOTH | Capex split | Always |
| `NEGATIVE_FCF_AMBIGUOUS` | Ambiguous negative FCF | UNCONDITIONAL | Block | BOTH | Insufficient evidence | Always |
| `HEAVY_CAPEX_MAINTENANCE` | Maintenance-heavy | CONDITIONAL | Approximate only | BOTH | Capex/D&A | Always |
| `HEAVY_CAPEX_GROWTH` | Growth-heavy | CONDITIONAL | Approximate only | BOTH | Growth capex | Always |
| `HEAVY_CAPEX_TEMPORARY` | Temporary cycle | CONDITIONAL | Approximate only | BOTH | History | Always |
| `HEAVY_CAPEX_STRUCTURAL` | Structural heavy | CONDITIONAL | Approximate only | BOTH | Industry/history | Always |
| `HEAVY_CAPEX_REPORTING` | Missing/inconsistent | UNCONDITIONAL | Block | BOTH | Capex consistency | Always |
| `PROJECTION_CALIBER_MISMATCH` | Projection/report gap | CONDITIONAL | Approximate only | BOTH | Caliber | Always |
| `PROJECTION_CALIBER_SEVERE` | Severe gap/sign flip | UNCONDITIONAL | Block | BOTH | Caliber | Always |
| `ABNORMAL_MARGIN_TEMPORARY` | Temporary compression | CONDITIONAL | Approximate only | BOTH | Normalized margin | Always |
| `ABNORMAL_MARGIN_RESTRUCTURING` | Restructuring | CONDITIONAL | Approximate only | BOTH | One-off | Always |
| `ABNORMAL_MARGIN_ACQUISITION` | Acquisition | CONDITIONAL | Approximate only | BOTH | Pro forma | Always |
| `ABNORMAL_MARGIN_DIVESTITURE` | Divestiture | CONDITIONAL | Approximate only | BOTH | Pro forma | Always |
| `ABNORMAL_MARGIN_CYCLICAL` | Cyclical margin | CONDITIONAL | Approximate only | BOTH | Mid-cycle | Always |
| `ABNORMAL_MARGIN_INCONSISTENT` | Impossible margin | UNCONDITIONAL | Block | BOTH | Revenue/OI | Always |
| `MISSING_HISTORY_SEVERE` | <3 years | UNCONDITIONAL | Block | BOTH | Annuals | Always |
| `MISSING_HISTORY_LIMITED` | 3–4 years | CONDITIONAL | Approximate only | BOTH | Annuals | Always |
| `WACC_CLAMP_MATERIAL` | Material clamp | CONDITIONAL | Approximate only | BOTH | Raw/clamped/impact | Always |
| `WACC_CLAMP_INFO` | Immaterial clamp | INFO | May qualify with disclosure | BOTH | Raw/clamped | Always |
| `NORMALIZATION_CONCEALMENT` | Normalization hides issue | UNCONDITIONAL | Block | BOTH | Provenance | Always |
| `REVENUE_OI_INCONSISTENCY` | Revenue/OI inconsistent | UNCONDITIONAL | Block | BOTH | Revenue/OI | Always |
| `TERMINAL_FCF_NEGATIVE` | Terminal FCF ≤0 | CONDITIONAL | Approximate/refuse | BOTH | Terminal FCF | Always |
| `TERMINAL_VALUE_INFLATED` | TV inflation | CONDITIONAL | Approximate; escalate to UNCONDITIONAL at calibrated TV-share ≥3.0 | BOTH | TV share | Always |
| `TV_SHARE_HIGH` | TV share ≥0.80 | WARNING | Disclose; may qualify if below escalation | BOTH | TV share | Always |
| `MISSING_MANDATORY_INPUT` | Required input absent | REFUSAL | Block | BOTH | Inventory | Always |
| `NON_FINITE_INPUT` | Non-finite input | REFUSAL | Block | BOTH | Finite checks | Always |
| `UNSUPPORTED_MODEL` | Methodology incompatible | NOT_APPLICABLE | Route out | BOTH | Industry/model | Always |
| `SOLVER_NOT_CONVERGED` | Solver failed | REFUSAL | Block | BOTH | Solver | Always |
| `MULTIPLE_ROOTS` | Multiple roots | REFUSAL | Block | BOTH | Solver | Always |
| `ROOT_RECOMPUTE_FAILED` | Root recompute failed | REFUSAL | Block | BOTH | Recompute | Always |
| `RESIDUAL_EXCEEDED` | Residual > tol | REFUSAL | Block | BOTH | Residual | Always |
| `NUMERICAL_INSTABILITY` | Non-finite/overflow | REFUSAL | Block | BOTH | Checks | Always |
| `DATA_QUALITY_WARNING_UNKNOWN` | Unknown warning | REFUSAL | Block | BOTH | Raw code | Always |
| `SYNTHETIC_DATA` | Synthetic data | REFUSAL | Block qualified | BOTH | Source | Always |
| `DERIVED_FCF_UNVERIFIED` | Derived FCF | CONDITIONAL | Approximate only | BOTH | Provenance | Always |
| `INDUSTRY_NOT_APPLICABLE` | Methodology incompatible | NOT_APPLICABLE | Route out | BOTH | Industry/model | Always |
| `INSUFFICIENT_DATA` | Data insufficiency | REFUSAL | Block | BOTH | Missing inputs | Always |
| `GATE_EXCEPTION` | Gate exception | REFUSAL | Block | BOTH | Exception | Always |
| `UNKNOWN_GATE_STATUS` | Unknown status | REFUSAL | Block | BOTH | Raw status | Always |
| `UNKNOWN_WARNING_CODE` | Unknown warning | REFUSAL | Block | BOTH | Raw code | Always |
| `PARTIAL_GATE_EXECUTION` | Partial gate run | REFUSAL | Block | BOTH | Gate inventory | Always |
| `SERIALIZATION_FAILURE` | Serialization failed | REFUSAL | Block | BOTH | Error | Always |
| `AUTHENTICATION_FAILED` | Final result auth failure | REFUSAL | Block | BOTH | Signature | Always |
| `KEY_UNKNOWN` | Unknown signing key | REFUSAL | Block | BOTH | Key ID | Always |
| `KEY_REVOKED` | Revoked signing key | REFUSAL | Block | BOTH | Key status | Always |
| `INPUT_HASH_MISMATCH` | Input changed | REFUSAL | Block | BOTH | Input hash | Always |
| `CONTEXT_HASH_MISMATCH` | Context changed | REFUSAL | Block | BOTH | Context hash | Always |
| `REPLAY_DETECTED` | Replay | REFUSAL | Block | BOTH | Nonce/request | Always |

### 8.3 Informational vs non-blocking

- `INFO`: disclosure only; no qualification effect.
- `WARNING`: disclosure required; may remain qualified if the calibrated policy
  says the warning is below the blocking threshold.
- `CONDITIONAL`: approximate only; never qualified.
- `UNCONDITIONAL`: refuse.
- `REFUSAL`: no result.
- `NOT_APPLICABLE`: route out.
- `UNKNOWN`: refuse.

Every registry row has one severity; `SHARE_BASIS_MISMATCH` and
`TERMINAL_VALUE_INFLATED` use deterministic escalation rules with exact inputs
(unexplained residual > calibrated materiality; TV share ≥3.0), not dual
severities.

### 8.4 Tests

`T20-R2-WARN-001..020` cover representative warnings; `T20-R2-WARN-ALL` iterates
every registry entry and asserts one severity, defined policy, scope,
serialization, and unknown-code fail-closed behavior. `TV_SHARE_HIGH` exact
thresholds are tested at 0.79/0.80/1.50/3.00.

## 9. P1 — Concrete regression test matrix

All tests below are concrete; every test ID referenced in the traceability matrix
exists here. Fixtures use the frozen `20261123` snapshot unless stated. Expected
final status is one of the six `FinalStatus` values; blocking/warning codes are
exact.

### 9.1 P0-1/P0-2/P0-3/P0-4

| ID | Requirement | Fixture / path | Expected final status | Expected codes / nullability |
|---|---|---|---|---|
| T20-R2-FQE-001..015 | Authentic final issuance | §3.4; pipeline/direct | REFUSED for invalid; payload status for valid | See §3.4; values null when refused |
| T20-R2-CTX-001..020 | Authentic context | §4.5; builder/FQE | REFUSED/UNQUALIFIED for invalid; QUALIFIED only valid | See §4.5; no qualified on failure |
| T20-R2-EV-001..018 | EV bridge | §5.5; enterprise-only | See §5.5 | EV codes; PPS null for enterprise-only |
| T20-R2-STATE-001..015 | State machine | §6.5; direct/FQE | See §6.5 | Exact codes; no erasure |

### 9.2 Cross-gate (12)

| ID | Scenario | Expected final status | Blocking codes |
|---|---|---|---|
| T20-R2-CG-001 | Negative FCF + unverified price | REFUSED | `NEGATIVE_FCF_*`, `PRICE_TIMESTAMP_MISSING`/`PRICE_*` |
| T20-R2-CG-002 | Heavy capex + abnormal margin | REFUSED | `HEAVY_CAPEX_*`, `ABNORMAL_MARGIN_INCONSISTENT` |
| T20-R2-CG-003 | Qualified evidence + invalid shares | REFUSED | `SHARES_INVALID`/`SHARE_BASIS_MISMATCH` |
| T20-R2-CG-004 | Valid price + missing evidence | REFUSED | `EVIDENCE_CONTEXT_MISSING` |
| T20-R2-CG-005 | WACC clamp + extreme projection | REFUSED | `WACC_CLAMP_MATERIAL`, `PROJECTION_CALIBER_SEVERE` |
| T20-R2-CG-006 | Mixed currencies + normalization | REFUSED | `CURRENCY_MISMATCH`; normalization cannot cure |
| T20-R2-CG-007 | Enterprise-only + invalid capital structure | REFUSED | `EV_COMPONENT_MISSING`/`EV_BRIDGE_MISMATCH` |
| T20-R2-CG-008 | Cutoff violation + valid financials | REFUSED | `EVIDENCE_CUTOFF_*` |
| T20-R2-CG-009 | Unknown warning + valid solver | REFUSED | `UNKNOWN_WARNING_CODE` |
| T20-R2-CG-010 | Exception during mandatory gate | REFUSED | `GATE_EXCEPTION` |
| T20-R2-CG-011 | Fallback API + missing context | REFUSED | `EVIDENCE_CONTEXT_MISSING` |
| T20-R2-CG-012 | Solver `SOLVED` + downstream block | REFUSED/UNQUALIFIED | downstream blocking code; solver diagnostic |

### 9.3 Paths, serialization, cutoff, false-Solved, false-Rejected, harness

| ID | Requirement | Expected |
|---|---|---|
| T20-R2-PATH-001..007 | Pipeline, collector, router, direct model, dashboard, Telegram, batch | All use authenticated FQE; no solver-status final |
| T20-R2-SER-001..005 | Round-trip, tamper, missing auth, legacy, unknown version | Verified or REFUSED; no qualified without auth |
| T20-R2-CUT-001..004 | Valid cutoff, future evidence, naive cutoff, missing timestamp | REFUSED for invalid; qualified only valid |
| T20-R2-FS-001..005 | DUK, GOOGL, ORCL, META, zero-shares/negative/abnormal | Not QUALIFIED; blocking codes |
| T20-R2-FR-001..010 | AMZN/TSLA capex, cyclical utilities/energy/materials, structural caliber, temporary margin, acquisitions | APPROXIMATE where valid; not REFUSED/UNQUALIFIED |
| T20-R2-HARNESS-001..004 | Currency production order, heavy_capex `capex`, old harness-order, old wrong-field | Expected status; old variants fail as harness defects |
| T20-R2-BASE-001..003 | Baseline before/after, restore, no state contamination | Identical baseline; no contamination |
| T20-R2-REPRO-001..003 | Frozen snapshot, cutoff, seed, deterministic output | Identical outputs |

### 9.4 Financial, warning, migration, renderer, industry, calibration

| ID | Requirement | Expected |
|---|---|---|
| T20-R2-FIN-001..020 | Negative FCF, capex, projection, margins, WACC, normalization, history | Exact classes/statuses; no auto-reject |
| T20-R2-WARN-001..020 + WARN-ALL | Warning policies, all registry entries, unknown code | One severity; deterministic; unknown refuse |
| T20-R2-MIG-001..006 | Schema, defaults, missing fields, legacy, deprecation, unknown version | Unqualified/refused for legacy/missing auth |
| T20-R2-RENDER-001..006 | Dashboard, Telegram, API, batch, collector, legacy consumer | No solver-status qualified display |
| T20-R2-IND-001..011 | All 11 GICS sectors | Methodology vs data distinction preserved |
| T20-R2-CAL-001..004 | Calibration dataset, methodology, boundary, approval/versioning | Versioned record; acceptance criteria |

### 9.5 Concrete P1 test case IDs

Common fixture: frozen `20261123` snapshot unless stated; common path:
`ValuationPipeline.run`/`benchmark.collector.collect` through the authenticated FQE
unless stated.

| ID | Fixture/path | Case | Expected |
|---|---|---|---|
| T20-R2-FIN-001 | MSFT-like structural negative FCF | Structural | `REFUSED`/`UNQUALIFIED`; `NEGATIVE_FCF_STRUCTURAL` |
| T20-R2-FIN-002 | capex-driven negative FCF | Temporary | `APPROXIMATE`; `NEGATIVE_FCF_TEMPORARY` |
| T20-R2-FIN-003 | cyclical trough | Cyclical | `APPROXIMATE`; `NEGATIVE_FCF_CYCLICAL` |
| T20-R2-FIN-004 | capex > OCF, growth separable | Capex-driven | `APPROXIMATE`; `NEGATIVE_FCF_CAPEX` |
| T20-R2-FIN-005 | <3 years history | Ambiguous | `REFUSED`; `NEGATIVE_FCF_AMBIGUOUS` |
| T20-R2-FIN-006 | maintenance capex/OCF ≥0.70 | Maintenance | `APPROXIMATE`; `HEAVY_CAPEX_MAINTENANCE` |
| T20-R2-FIN-007 | growth capex/OCF ≥0.30 | Growth | `APPROXIMATE`; `HEAVY_CAPEX_GROWTH` |
| T20-R2-FIN-008 | current/OCF ≥1, historical <0.70 | Temporary | `APPROXIMATE`; `HEAVY_CAPEX_TEMPORARY` |
| T20-R2-FIN-009 | capex/OCF ≥0.70 for ≥3 years | Structural | `APPROXIMATE`; `HEAVY_CAPEX_STRUCTURAL` |
| T20-R2-FIN-010 | missing/inconsistent capex | Reporting | `REFUSED`; `HEAVY_CAPEX_REPORTING` |
| T20-R2-FIN-011 | projection gap in conditional band | Caliber | `APPROXIMATE`; `PROJECTION_CALIBER_MISMATCH` |
| T20-R2-FIN-012 | projection gap severe/sign flip | Caliber | `REFUSED`; `PROJECTION_CALIBER_SEVERE` |
| T20-R2-FIN-013 | temporary margin compression | Margin | `APPROXIMATE`; `ABNORMAL_MARGIN_TEMPORARY` |
| T20-R2-FIN-014 | restructuring one-off | Margin | `APPROXIMATE`; `ABNORMAL_MARGIN_RESTRUCTURING` |
| T20-R2-FIN-015 | acquisition/divestiture | Margin | `APPROXIMATE`; `ABNORMAL_MARGIN_ACQUISITION`/`DIVESTITURE` |
| T20-R2-FIN-016 | OI > revenue/gross profit | Margin | `REFUSED`; `ABNORMAL_MARGIN_INCONSISTENT` |
| T20-R2-FIN-017 | material WACC clamp | WACC | `APPROXIMATE`; `WACC_CLAMP_MATERIAL` |
| T20-R2-FIN-018 | immaterial WACC clamp | WACC | `QUALIFIED` with `WACC_CLAMP_INFO` if all else |
| T20-R2-FIN-019 | normalization hides sign/scale | Normalization | `REFUSED`; `NORMALIZATION_CONCEALMENT` |
| T20-R2-FIN-020 | history 3–4 / <3 years | History | `APPROXIMATE`/`REFUSED`; `MISSING_HISTORY_LIMITED`/`SEVERE` |
| T20-R2-FR-001 | AMZN capex-driven | False-Rejected | `APPROXIMATE`; not REFUSED |
| T20-R2-FR-002 | TSLA capex-driven | False-Rejected | `APPROXIMATE`; not REFUSED |
| T20-R2-FR-003 | utility capex cycle | False-Rejected | `APPROXIMATE`; not REFUSED |
| T20-R2-FR-004 | energy cyclical | False-Rejected | `APPROXIMATE`; not REFUSED |
| T20-R2-FR-005 | materials cyclical | False-Rejected | `APPROXIMATE`; not REFUSED |
| T20-R2-FR-006 | NFLX structural caliber | False-Rejected | `APPROXIMATE`; not REFUSED |
| T20-R2-FR-007 | GOOGL/META structural caliber | False-Rejected | `APPROXIMATE`; not REFUSED |
| T20-R2-FR-008 | temporary margin compression | False-Rejected | `APPROXIMATE`; not REFUSED |
| T20-R2-FR-009 | acquisition distortion | False-Rejected | `APPROXIMATE`; not REFUSED |
| T20-R2-FR-010 | 3–4 year viable history | False-Rejected | `APPROXIMATE`; `MISSING_HISTORY_LIMITED` |
| T20-R2-WARN-001 | unknown warning | Unknown | `REFUSED`; `UNKNOWN_WARNING_CODE` |
| T20-R2-WARN-002 | generic DATA_QUALITY_WARNING | Unknown subcode | `REFUSED`; `DATA_QUALITY_WARNING_UNKNOWN` |
| T20-R2-WARN-003 | TV share 0.80 | TV policy | `WARNING`; may qualify if below escalation |
| T20-R2-WARN-004 | TV share 1.50 | TV policy | `CONDITIONAL`; `TERMINAL_VALUE_INFLATED` |
| T20-R2-WARN-005 | TV share 3.00 | TV policy | `UNCONDITIONAL`/`REFUSED`; `TERMINAL_VALUE_INFLATED` |
| T20-R2-WARN-006 | share mismatch reconcilable | Share policy | `CONDITIONAL`; `SHARE_BASIS_MISMATCH` |
| T20-R2-WARN-007 | share mismatch unexplained > materiality | Share policy | `UNCONDITIONAL`/`REFUSED`; `SHARE_BASIS_MISMATCH` |
| T20-R2-WARN-008 | WACC immaterial | WACC | `INFO`; `WACC_CLAMP_INFO` |
| T20-R2-WARN-009 | WACC material | WACC | `CONDITIONAL`; `WACC_CLAMP_MATERIAL` |
| T20-R2-WARN-010 | unsupported model | Industry | `NOT_APPLICABLE`; `UNSUPPORTED_MODEL` |
| T20-R2-WARN-011 | bank/REIT methodology | Industry | `NOT_APPLICABLE`; `INDUSTRY_NOT_APPLICABLE` |
| T20-R2-WARN-012 | synthetic data | Data | `REFUSED`; `SYNTHETIC_DATA` |
| T20-R2-WARN-013 | derived FCF | Data | `APPROXIMATE`; `DERIVED_FCF_UNVERIFIED` |
| T20-R2-WARN-014 | terminal FCF ≤0 | Terminal | `APPROXIMATE`/`REFUSED`; `TERMINAL_FCF_NEGATIVE` |
| T20-R2-WARN-015 | terminal value inflated | Terminal | `CONDITIONAL`/`UNCONDITIONAL`; `TERMINAL_VALUE_INFLATED` |
| T20-R2-WARN-016 | M1 refusal | Evidence | `REFUSED`; `EVIDENCE_M1_REFUSAL` |
| T20-R2-WARN-017 | M2 refusal | Evidence | `REFUSED`; `EVIDENCE_M2_REFUSAL` |
| T20-R2-WARN-018 | M3 refusal | Evidence | `REFUSED`; `EVIDENCE_M3_REFUSAL` |
| T20-R2-WARN-019 | M4 refusal | Evidence | `REFUSED`; `EVIDENCE_M4_REFUSAL` |
| T20-R2-WARN-020 | M5 refusal | Evidence | `REFUSED`; `EVIDENCE_M5_REFUSAL` |
| T20-R2-PATH-001 | `ValuationPipeline.run` | Pipeline | Authenticated FQE; no solver final |
| T20-R2-PATH-002 | `benchmark.collector.collect` | Collector | Authenticated FQE; no solver final |
| T20-R2-PATH-003 | `ModelRouter.run_all` | Router | Current authenticated FQE or refuse |
| T20-R2-PATH-004 | `ReverseDCFModel.run` | Direct | Authenticated FQE or refuse |
| T20-R2-PATH-005 | `dashboard.build_report` | Renderer | Verify auth; no solver final |
| T20-R2-PATH-006 | Telegram | Renderer | Verify auth; no solver final |
| T20-R2-PATH-007 | batch runner | Batch | Authenticated FQE; no solver final |
| T20-R2-SER-001 | valid envelope | Round-trip | Verified; same status/codes |
| T20-R2-SER-002 | tampered payload | Tamper | `AUTHENTICATION_FAILED`; `REFUSED` |
| T20-R2-SER-003 | missing auth | Missing | `AUTHENTICATION_FAILED`; `REFUSED` |
| T20-R2-SER-004 | legacy payload | Legacy | `UNQUALIFIED`/`REFUSED`; never qualified |
| T20-R2-SER-005 | unknown schema | Version | `EVIDENCE_SCHEMA_VERSION_UNSUPPORTED`; `REFUSED` |
| T20-R2-CUT-001 | valid cutoff | Cutoff | Pass if all else |
| T20-R2-CUT-002 | future evidence | Cutoff | `EVIDENCE_CUTOFF_INELIGIBLE`; `REFUSED` |
| T20-R2-CUT-003 | naive cutoff | Cutoff | `EVIDENCE_CUTOFF_INVALID`; `REFUSED` |
| T20-R2-CUT-004 | missing source timestamp | Cutoff | `EVIDENCE_TEMPORAL_MISMATCH`; `REFUSED` |
| T20-R2-FS-001 | DUK | False-Solved | Not QUALIFIED; negative FCF/WACC/caliber |
| T20-R2-FS-002 | GOOGL | False-Solved | Not QUALIFIED; negative FCF/caliber |
| T20-R2-FS-003 | ORCL | False-Solved | Not QUALIFIED; negative FCF/caliber |
| T20-R2-FS-004 | META | False-Solved | Not QUALIFIED; heavy capex/caliber |
| T20-R2-FS-005 | zero shares/negative FCF/abnormal margin | False-Solved | Not QUALIFIED; exact codes |
| T20-R2-HARNESS-001 | currency before normalize | Harness | `APPROXIMATE`/`REFUSED`; `CURRENCY_MISMATCH` |
| T20-R2-HARNESS-002 | `ttm.capex=0.90×OCF` | Harness | `APPROXIMATE`/`REFUSED`; `HEAVY_CAPEX_*` |
| T20-R2-HARNESS-003 | old currency harness order | Harness negative control | Must fail as harness defect |
| T20-R2-HARNESS-004 | old `capital_expenditure` field | Harness negative control | Must fail as harness defect |
| T20-R2-BASE-001 | baseline before/after | Baseline | Identical |
| T20-R2-BASE-002 | restore after mutation | Restore | Identical |
| T20-R2-BASE-003 | cross-test state | Contamination | No shared state |
| T20-R2-REPRO-001 | frozen snapshot | Reproducibility | Identical |
| T20-R2-REPRO-002 | cutoff/seed | Reproducibility | Identical |
| T20-R2-REPRO-003 | serialization order | Reproducibility | Identical hash |
| T20-R2-MIG-001 | schema required fields | Migration | Missing → `REFUSED` |
| T20-R2-MIG-002 | optional fields/defaults | Migration | Defined defaults; no qualified default |
| T20-R2-MIG-003 | missing fields | Migration | `REFUSED` |
| T20-R2-MIG-004 | legacy payload | Migration | `UNQUALIFIED`/`REFUSED` |
| T20-R2-MIG-005 | deprecation | Migration | Legacy status not final |
| T20-R2-MIG-006 | unknown version | Migration | `REFUSED` |
| T20-R2-RENDER-001 | dashboard | Renderer | Auth required; no solver final |
| T20-R2-RENDER-002 | Telegram | Renderer | Auth required; no solver final |
| T20-R2-RENDER-003 | API response | API | Final auth fields only |
| T20-R2-RENDER-004 | batch output | Batch | Final auth fields only |
| T20-R2-RENDER-005 | collector output | Collector | Final auth fields only |
| T20-R2-RENDER-006 | legacy consumer | Legacy | No qualified display |
| T20-R2-IND-001 | Information Technology | Industry | Supported/conditional; data vs capex methodology |
| T20-R2-IND-002 | Financials | Industry | Banks/insurers NOT_APPLICABLE; payments supported |
| T20-R2-IND-003 | Health Care | Industry | Mature supported/conditional; biotech NOT_APPLICABLE/conditional |
| T20-R2-IND-004 | Consumer Discretionary | Industry | Conditional; data vs cycle methodology |
| T20-R2-IND-005 | Consumer Staples | Industry | Supported; data insufficiency only |
| T20-R2-IND-006 | Industrials | Industry | Conditional; data vs cycle methodology |
| T20-R2-IND-007 | Communication Services | Industry | Conditional; data vs caliber methodology |
| T20-R2-IND-008 | Energy | Industry | Conditional; data vs cycle methodology |
| T20-R2-IND-009 | Materials | Industry | Conditional; data vs cycle methodology |
| T20-R2-IND-010 | Utilities | Industry | Conditional; regulated methodology vs data |
| T20-R2-IND-011 | Real Estate | Industry | FCF NOT_APPLICABLE; route to NAV/FFO |
| T20-R2-CAL-001 | calibration dataset | Calibration | Defined universe/N |
| T20-R2-CAL-002 | calibration methodology | Calibration | Pre-registered/boundary |
| T20-R2-CAL-003 | acceptance criteria | Calibration | False-Solved/FR gates |
| T20-R2-CAL-004 | approval/versioning | Calibration | Owner approval/version |

## 10. P1 — M1–M5 migration and renderer enforcement

### 10.1 Serialized schema

`AuthenticatedFinalQualificationV2` required fields:

- `payload` (all `FinalQualificationPayload` fields)
- `signature`, `canonicalization_version`
- `key_id`, `key_version`, `issuer_id`, `schema_version`, `contract_version`

Optional fields: `limitations`, `diagnostic_value` (with `diagnostic_only=true`).
Defaults: no defaults for required fields; missing required → `REFUSED`.
Unknown version → `REFUSED`; missing auth → `REFUSED`; legacy payload without
auth → `UNQUALIFIED`/`REFUSED`, never `QUALIFIED`.

### 10.2 Legacy migration

- `ValuationResult.status`/`TickerFacts.rd_status` remain diagnostic only.
- Legacy payload without `AuthenticatedFinalQualification` → unqualified/refused;
  migration wrapper may expose `legacy_solver_status`, never `qualified`.
- Deprecation policy: renderers must use `AuthenticatedFinalQualification.verify()`;
  a renderer using solver status fails the renderer test.
- API/batch: responses carry `final_status`, `final_qualification` envelope,
  `blocking_codes`, `warning_codes`; no qualified field from solver status.
- Tests: `T20-R2-MIG-001..006`, `T20-R2-RENDER-001..006`.

## 11. P1 — Industry and policy completeness

The 11-GICS-sector matrix from Revision 1 §9.1 is preserved:

| GICS sector | Methodology | Data vs methodology |
|---|---|---|
| Information Technology | Supported/conditional | Data for evidence/price; conditional for semis/hardware capex |
| Financials | Banks/insurers unsupported; payments supported; capital markets conditional | Methodology for banks/insurers; data for payments |
| Health Care | Pharma/medtech supported/conditional; biotech unsupported/conditional | Methodology for biotech; data for mature |
| Consumer Discretionary | Conditional (cyclical) | Data vs cycle methodology |
| Consumer Staples | Supported | Data insufficiency |
| Industrials | Conditional (cycle/capex) | Data vs cycle methodology |
| Communication Services | Conditional (content/AI capex) | Data vs caliber methodology |
| Energy | Conditional (commodity cycle) | Data vs cycle methodology |
| Materials | Conditional (commodity cycle) | Data vs cycle methodology |
| Utilities | Conditional (regulated/rate base) | Methodology for regulated returns; data for evidence/price |
| Real Estate | Unsupported FCF | Methodology; route to NAV/FFO |

Unsupported methodology → `NOT_APPLICABLE`; missing evidence for an applicable
model → `REFUSED`/`UNQUALIFIED`; conditional methodology → `APPROXIMATE` with
explicit limitations. Financial calibration policies must not override this
distinction.

## 12. Complete traceability matrix

| Second-review finding | Severity | Revision 1 location | Revision 2 location | Required tests | Resolution | Remaining dependency | Safe to implement? |
|---|---|---|---|---|---|---|---|
| P0-1 FQE enforcement | P0 | Rev1 §2 | §3 | T20-R2-FQE-001..015, T20-R2-PATH-001..007 | RESOLVED | Source-level wiring/verification | Yes after third review |
| P0-2 Context trust | P0 | Rev1 §3 | §4 | T20-R2-CTX-001..020 | RESOLVED | Source-level key/KMS wiring | Yes after third review |
| P0-3 Enterprise-only | P0 | Rev1 §4 | §5 | T20-R2-EV-001..018 | RESOLVED | Source-level EV bridge | Yes after third review |
| P0-4 State machine | P0 | Rev1 §5 | §6 | T20-R2-STATE-001..015, T20-R2-CG-001..012 | RESOLVED | Source-level gate wiring | Yes after third review |
| P1-1 Financial calibration | P1 | Rev1 §6 | §7 | T20-R2-FIN-001..020, T20-R2-FR-001..010 | RESOLVED | Empirical calibration | Yes after calibration plan |
| P1-2 Warning registry | P1 | Rev1 §7 | §8 | T20-R2-WARN-001..020, WARN-ALL | RESOLVED | None | Yes after third review |
| P1-3 Cross-gate | P1 | Rev1 §8.1 | §9.2 | T20-R2-CG-001..012 | RESOLVED | None | Yes after third review |
| P1-4 Regression | P1 | Rev1 §8.2 | §9 | All test IDs in §9 | RESOLVED | None | Yes after third review |
| P1-5 M1–M5 migration | P1 | Rev1 §3/§9.2 | §10 | T20-R2-MIG-001..006, T20-R2-RENDER-001..006 | RESOLVED | Source-level migration | Yes after third review |
| P1-6 Industry | P1 | Rev1 §9.1 | §11 | T20-R2-IND-001..011 | RESOLVED | None | Yes after third review |
| P1-7 Thresholds | P1 | Rev1 §4.5/§6.6 | §5.3/§7.6 | T20-R2-CAL-001..004, T20-R2-FIN-001..020 | RESOLVED | Empirical calibration | Yes after calibration plan |
| P1-8 Status/display | P1 | Rev1 §2.4/§5.4 | §5.4/§10 | T20-R2-STATE-001..015, T20-R2-RENDER-001..006 | RESOLVED | Source-level renderer enforcement | Yes after third review |
| P1-9 Exception/unknown | P1 | Rev1 §5.3 | §6 | T20-R2-STATE-001..015 | RESOLVED | None | Yes after third review |
| Harness T19 | P1 | Rev1 §8.2 | §9.3 | T20-R2-HARNESS-001..004 | RESOLVED | None | Yes after third review |
| IC-01 GateSeverity/registry | P1 | Second review §6 | §6/§8 | T20-R2-STATE-001..015, WARN-ALL | RESOLVED | None | Yes |
| IC-02 Dual severities | P1 | Second review §6 | §8.2 | WARN-ALL | RESOLVED | None | Yes |
| IC-03 Unregistered codes | P1 | Second review §6 | §8.2 | WARN-ALL | RESOLVED | None | Yes |
| IC-04 Undefined test IDs | P1 | Second review §6 | §9/§12 | All §9 IDs | RESOLVED | None | Yes |
| IC-05 Value nullability | P1 | Second review §6 | §5.4/§10 | T20-R2-EV-014/018, STATE-012 | RESOLVED | None | Yes |
| IC-06 Enterprise-only approximate | P1 | Second review §6 | §5.4/§6.4 | T20-R2-EV-018, STATE-012 | RESOLVED | None | Yes |
| IC-07 Hash canonicalization | P1 | Second review §6 | §3.3/§4.3 | T20-R2-FQE-010, CTX-015 | RESOLVED | Source-level implementation | Yes after third review |
| IC-08 Context trust | P0 | Second review §6 | §4 | T20-R2-CTX-001..020 | RESOLVED | Source-level KMS | Yes after third review |
| IC-09 FQE trust | P0 | Second review §6 | §3 | T20-R2-FQE-001..015 | RESOLVED | Source-level KMS | Yes after third review |
| IC-10 String status fields | P1 | Second review §6 | §3/§5/§8 | FQE/EV/WARN tests | RESOLVED | None | Yes |
| IC-11 Optional/missing gates | P1 | Second review §6 | §6.2 | T20-R2-STATE-009/010 | RESOLVED | None | Yes |
| IC-12 Cross-gate determinism | P1 | Second review §6 | §9.2 | T20-R2-CG-001..012 | RESOLVED | None | Yes |
| False-Solved | P0/P1 | Second review §7 | §3–§6 | T20-R2-FS-001..005, FQE/CTX/EV | RESOLVED | Source-level enforcement | Yes after third review |
| False-Rejected | P1 | Second review §7 | §7.6/§9.3 | T20-R2-FR-001..010 | RESOLVED | Empirical calibration | Yes after calibration plan |

## 13. Final contract self-audit

| Check | Result |
|---|---|
| Undefined types/enums | PASS — all local types defined; M1–M5 types referenced from existing modules; no undefined final enums |
| Inconsistent severity names | PASS — one `GateSeverity`/`WarningSeverity` set; `NOT_APPLICABLE` included; no dual-severity rows |
| Missing blocking codes | PASS — registry includes all codes used; layer-level M1–M5 codes cover enum values |
| Ambiguous status mappings | PASS — complete gate mapping/precedence; single expected status per test |
| Contradictory formulas | PASS — EV formula/signs/double-count rules explicit |
| Unspecified defaults | PASS — required/optional/missing/unknown behavior explicit |
| Unspecified nullability | PASS — value nullability tied to enterprise/per-share status |
| Missing exception behavior | PASS — `GATE_EXCEPTION`/`ERROR`/`PARTIAL` fail closed |
| Missing serialization behavior | PASS — signed envelope, canonicalization, verification, legacy |
| Unverifiable security assumptions | PASS — Ed25519, key registry, private-key boundary, rotation/revocation, replay |
| Unbound input/context relationships | PASS — input/context hashes, request ID/nonce, ticker/cutoff binding |
| Missing regression tests | PASS — all referenced IDs defined in §9 |
| False-Solved paths | PASS — authenticated issuance/context, EV bridge, state machine; tests |
| False-Rejected paths | PASS — calibrated negative-FCF/capex/projection/abnormal-margin policies and FR tests |

Residual work is limited to **empirical calibration** (`T20-R2-CAL-001..004`) and
**source-level implementation verification** (KMS/key wiring, renderer enforcement,
migration), each with defined acceptance tests. No unresolved P0/P1 contract gap
remains.

## 14. Final verdict

**READY FOR THIRD INDEPENDENT ROLE B REVIEW.**

Revision 2 is a complete amended contract. It resolves the second review’s P0/P1
contract gaps with authenticated final qualification/context, a complete EV
bridge, deterministic state machine, calibrated financial policy, one-severity
warning registry, concrete regression matrix, migration/renderer enforcement,
11-sector coverage, traceability, and self-audit.

**Phase 2 implementation remains unauthorized pending explicit project-owner
approval.** Even if the third independent Role B review accepts this contract,
Phase 2 may begin only after that review and separate project-owner approval. This
document is a contract, not production readiness, and no production source, test,
gate, or prior artifact was modified.
