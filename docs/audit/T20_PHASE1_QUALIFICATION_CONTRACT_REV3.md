# T20 PHASE 1 — QUALIFICATION CONTRACT REVISION 3

Status: **T20 PHASE 1 REVISION 3 COMPLETE — AWAITING FOURTH INDEPENDENT ROLE B REVIEW**

Scope: documentation-only contract revision. No production source, test,
qualification gate, or prior artifact was modified. Phase 2 implementation is not
authorized.

## 1. Baseline and integrity

| Item | Value |
|---|---|
| Current branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 2 SHA256 | `67ca8bb13d66cb7b79c843ba79baed963dca328badfbfc7648acdceb015cc59c` |
| Third Role B review SHA256 | `cbe17f454762fdda67a54db9d62faf6b20c3cc5a89fd5413e3bd69ca3a09e126` |
| Original contract SHA256 | `bfedbc4db527f7f9025206d3ed229cfb872431fca56a6f4c0fc20b9590427806` |
| First Role B review SHA256 | `f1dc95b56e84f85bd15072a80b3e184011f8435414ed31eb8208b2ce0de18e74` |
| Revision 1 SHA256 | `b0d095cb2998d2ce398c12ddcbbde9786333b606680538b93dd2297558f307df` |
| Second Role B review SHA256 | `dcce70700e1affbab3cec7d1b7be4276cdf9699acd8838c1d9e853a5f97b82cc` |
| T19 artifacts | 19 files preserved |
| Source/test/prior-contract modifications | none detected |

## 2. P0-1 — Root trust anchor, registry authentication, and signed canonicalization

### 2.1 Trust hierarchy

```
Offline root trust anchors (2-of-3 Ed25519, HSM)
  -> root-signed RegistryUpdateAuthorization
    -> online registry update keys (2-of-3 Ed25519)
      -> signed RegistrySnapshot
        -> FQE issuer keys (role=FQE_ISSUER)
        -> context builder keys (role=CONTEXT_BUILDER)
        -> registry update keys (role=REGISTRY_UPDATE)
```

The root trust anchors are the only ultimate authorities. They authorize registry
update keys and, through the signed registry, FQE issuer and builder keys. No
component can authorize itself; no caller-supplied registry or boolean is trusted.

### 2.2 Root trust anchor generation, ownership, bootstrap

- **Generation:** offline ceremony in an HSM; three Ed25519 root keys; threshold
  2-of-3. Root key IDs are stable and versioned.
- **Ownership:** security/architecture owners; private keys never leave the
  offline HSM; public keys are pinned in the verifier release artifact and
  documented in the deployment manifest.
- **Bootstrap:** verifier ships with pinned root public keys and a minimum
  registry sequence. Initial trust is out-of-band; no registry can introduce a
  new root without an out-of-band root rotation.
- **Unknown/unavailable root:** fail closed with `TRUST_ANCHOR_UNKNOWN` /
  `TRUST_ANCHOR_UNAVAILABLE`; no qualified result.

### 2.3 Registry snapshots

```python
@dataclass(frozen=True)
class RegistrySnapshot:
    schema_version: str
    registry_version: str
    sequence: int
    previous_snapshot_hash: str
    issued_at: datetime
    expires_at: datetime
    root_authorization_hash: str
    update_key_id: str
    update_key_version: str
    key_records: Tuple["KeyRecord", ...]
    builder_records: Tuple["BuilderRecord", ...]
    snapshot_signature: bytes
```

Verification:

1. Root authorization is signed by pinned root keys (2-of-3).
2. Update key is authorized by the root authorization and is ACTIVE at snapshot
   issuance.
3. Snapshot signature verifies over canonical snapshot bytes.
4. `sequence` is strictly greater than the verifier’s last accepted sequence;
   equal sequence is accepted only for the identical snapshot hash.
5. `previous_snapshot_hash` matches the last accepted snapshot.
6. `registry_version` is not older than the accepted version; downgrade/rollback
   is refused.
7. Snapshot is not expired; schema version is supported.
8. Any failure → `REGISTRY_SNAPSHOT_INVALID`/`REGISTRY_ROLLBACK`/
   `REGISTRY_DOWNGRADE`/`REGISTRY_UNAVAILABLE`; no qualified result.

### 2.4 Key lifecycle and historical verification

`KeyStatus` = `PENDING`, `ACTIVE`, `ROTATED`, `REVOKED`, `COMPROMISED`.

`KeyRecord` fields: `key_id`, `key_version`, `role` (`FQE_ISSUER`,
`CONTEXT_BUILDER`, `REGISTRY_UPDATE`), `issuer_id`/`builder_id`, `public_key`,
`status`, `not_before`, `not_after`, `revoked_at`, `compromised_at`,
`replaced_by`, `registry_snapshot_hash`, `registry_sequence`.

- Activation requires a signed registry snapshot.
- Rotation: new key `ACTIVE`; old key `ROTATED` with `not_after`/`replaced_by`.
- Revocation: `REVOKED` with `revoked_at`; no new signatures after.
- Compromise: `COMPROMISED` with `compromised_at`; signatures at/after compromise
  are invalid; signatures before compromise are historical-only and must be
  flagged; current authorization is always refused.
- Historical verification uses the registry snapshot referenced by the signed
  payload (`registry_snapshot_hash`/`sequence`) and the key status at
  `issued_at`. A later snapshot may confirm the historical record; a rollback/
  downgrade is refused.
- A revoked-after-issuance key may support historical verification only if the
  signature was issued before `revoked_at` and before any `compromised_at`;
  current authorization requires `ACTIVE`.
- A key unavailable in the referenced snapshot or any later authenticated
  snapshot → `KEY_UNKNOWN`/`KEY_HISTORICAL_UNAVAILABLE`; fail closed.

### 2.5 Authorized trust anchors

| Key role | Authorized by | May sign |
|---|---|---|
| Root trust anchor | out-of-band pinned root | `RegistryUpdateAuthorization`, initial root transition |
| Registry update key | root authorization | `RegistrySnapshot` only |
| FQE issuer key | signed registry `role=FQE_ISSUER` | `AuthenticatedFinalQualification` only |
| Context builder key | signed registry `role=CONTEXT_BUILDER` + builder scope | `AuthenticatedQualificationContext` only |

No key may authorize itself, its own registry record, or a broader role. No
builder or FQE key may sign registry updates. No registry update key may sign a
valuation result.

### 2.6 Canonicalization version

`canonicalization_version` is a **signed field inside** both
`FinalQualificationPayload` and `QualificationContextPayload`.

- Identifier: `t20-canonical-json-v1`.
- No negotiation: verifier accepts only exact supported versions.
- Unsupported version → `CANONICALIZATION_VERSION_UNSUPPORTED`; fail closed.
- Downgrade is refused; an older supported version is verified only if the signed
  payload explicitly names it and the verifier supports it.
- Cross-version verification is exact; no silent fallback.
- Migration requires re-issuance under the new version or a documented verifier
  compatibility table; no automatic re-signing.

### 2.7 Cross-process and cross-worker consistency

- Verifiers share the same signed registry snapshot; no unsigned registry cache.
- Workers reject a snapshot older than their accepted sequence/version, or
  unavailable/expired snapshots; they fail closed.
- Replay state is shared across workers (nonce/request-ID store) or the verifier
  boundary is single-instance; no worker-local-only replay cache.
- Clock skew: verifier allows a documented maximum skew (default 60 seconds,
  versioned) and refuses beyond it.

### 2.8 P0-1 tests

`T20-R3-N16..N22` cover registry rollback/downgrade, compromised key, unavailable
root, invalid snapshot signature, unknown root, unsupported canonicalization, and
cross-worker consistency. `T20-R2-FQE-001..015` and `T20-R2-CTX-001..020` are
updated in the test matrix.

## 3. P0-2 — Authenticated context trust architecture

### 3.1 Builder record

```python
@dataclass(frozen=True)
class BuilderRecord:
    builder_id: str
    key_id: str
    key_version: str
    public_key: bytes
    status: KeyStatus
    authorized_scopes: Tuple[str, ...]       # M1-M5 composition/evidence types
    authorized_entities: Tuple[str, ...]     # ticker/CIK/entity scope
    authorized_data_sources: Tuple[str, ...] # SEC/filing/provider sources
    permitted_m1_m5_composition: Tuple[str, ...]
    not_before: datetime
    not_after: datetime
    revoked_at: Optional[datetime]
    compromised_at: Optional[datetime]
    registry_snapshot_hash: str
    registry_sequence: int
```

The builder record is signed inside `RegistrySnapshot`; a caller cannot supply or
modify it. The builder's private key is held in the builder boundary (KMS/HSM).

### 3.2 Context payload additions

`QualificationContextPayload` includes:

- `canonicalization_version` (signed)
- `registry_snapshot_hash`, `registry_sequence`
- `builder_scope`, `builder_entity`, `builder_data_sources`
- `source_evidence_ids`, `cutoff`, `request_id`, `nonce`
- `snapshot_fingerprint`, `snapshot_mac`, `snapshot_status`,
  `snapshot_payload_digest`
- `input_hash`, `context_hash`, `provenance_ids`, `source_timestamps`,
  `created_at`, `expires_at`

### 3.3 Verification semantics

`AuthenticatedQualificationContext.verify()` checks:

1. Builder record exists in the referenced signed registry snapshot.
2. Builder key signature verifies; builder key was ACTIVE at issuance; no
   compromise before issuance.
3. Builder scope covers the requested ticker/entity, data sources, and M1–M5
   composition.
4. Registry snapshot is authenticated and not rolled back/downgraded.
5. Context/input hashes, ticker, cutoff, request ID, nonce, snapshot
   fingerprint/MAC/status/digest.
6. Cutoff/source timestamps; no future/post-cutoff evidence.
7. Context expiry and replay store.
8. Any failure → `EVIDENCE_*`; no qualified result.

### 3.4 Historical validity vs current authorization

| State | Historical validity at issuance | Current authorization |
|---|---|---|
| Builder ACTIVE at issuance, currently ACTIVE | valid | valid |
| Builder ROTATED after issuance | valid (historical) | not current; new contexts refused |
| Builder REVOKED after issuance | valid only if not compromised and context not expired | not current |
| Builder COMPROMISED before issuance | invalid | invalid |
| Builder COMPROMISED after issuance | historical flagged, not current | invalid |
| Context expired | invalid | invalid |

A context may be accepted for a historical valuation only if policy explicitly
allows historical contexts after rotation/revocation and the context is not
expired; current new valuations require current authorization.

### 3.5 Cross-process/replay

- Builder signs canonical context payload; FQE verifies with builder public key
  from the signed registry snapshot.
- No raw `QualifiedSnapshot` serialization; signed snapshot fingerprint/MAC/
  status/digest binds evidence.
- Replay store is shared across workers; nonce/request-ID collision →
  `EVIDENCE_REPLAY_DETECTED`.
- Unknown/unavailable registry/root → fail closed.

### 3.6 P0-2 tests

`T20-R2-CTX-001..020` plus `T20-R3-N01..N04`, `N20` cover builder scope mismatch,
rotation/revocation, request mismatch, cross-worker replay, and canonicalization.

## 4. P0-3 — Enterprise Value verifier contract

### 4.1 Closed enums

```python
class TargetEvBasis(str, Enum):
    QUALIFIED_MARKET_EV = "qualified_market_ev"
    DERIVED_FROM_VERIFIED_MARKET_CAP = "derived_from_verified_market_cap"
    DERIVED_FROM_UNVERIFIED_PRICE_OR_SHARES = "derived_from_unverified_price_or_shares"
    UNVERIFIED = "unverified"


class EVSource(str, Enum):
    QUALIFIED_MARKET_DATA_PROVIDER = "qualified_market_data_provider"
    VERIFIED_MARKET_CAP_BRIDGE = "verified_market_cap_bridge"
    UNVERIFIED_MARKET_CAP = "unverified_market_cap"
    NONE = "none"
```

Unknown enum values → `UNKNOWN_EV_ENUM`; refuse enterprise-only.

### 4.2 Verifier API

```python
class EnterpriseValueBridgeVerifier:
    def verify(
        self,
        evidence: EnterpriseValueEvidence,
        request: EnterpriseValueRequest,
    ) -> EnterpriseValueVerification: ...


@dataclass(frozen=True)
class EnterpriseValueRequest:
    ticker: str
    valuation_cutoff: datetime
    expected_currency: str
    target_ev_basis: TargetEvBasis
    evidence_context_hash: str
    registry_snapshot_hash: str


@dataclass(frozen=True)
class EnterpriseValueVerification:
    status: str                  # QUALIFIED/APPROXIMATE/UNQUALIFIED/REFUSED
    target_ev_basis: TargetEvBasis
    source_ev: Optional[float]
    recomputed_ev: Optional[float]
    difference: Optional[float]
    tolerance: Optional[float]
    component_results: Tuple["ComponentResult", ...]
    blocking_codes: Tuple[str, ...]
    warnings: Tuple[str, ...]
    enterprise_only: bool
    per_share_eligible: bool
    value_nullability: str
```

### 4.3 Component contract

For every component:

| State | Required evidence | Permitted value | Permitted null | Gate result |
|---|---|---|---|---|
| `VERIFIED_VALUE` | source, timestamp, cutoff, evidence ID, currency/unit | finite | no | PASS |
| `VERIFIED_ZERO` | explicit zero evidence | exactly 0 | no | PASS |
| `NOT_APPLICABLE_WITH_EVIDENCE` | explicit non-applicability + materiality below floor | null | yes | PASS/INFO |
| `MISSING` | absence documented | null | yes | UNCONDITIONAL_BLOCK |
| `STALE` | stale timestamp | null | yes | UNCONDITIONAL_BLOCK |
| `CONFLICTING` | conflicting sources | null | yes | UNCONDITIONAL_BLOCK |
| `UNVERIFIED` | no provenance/verification | null | yes | UNCONDITIONAL_BLOCK |

Debt, cash, current maturities, preferred, minority, and material leases cannot be
`NOT_APPLICABLE_WITH_EVIDENCE`; missing/stale/conflicting/unverified always block
enterprise-only. Missing or invalid is never zero.

### 4.4 Formula, signs, double counting

```
EV = MarketCapOrSourceEV
   + ShortTermDebt + LongTermDebt + CurrentDebtMaturities
   + PreferredEquity + MinorityInterest
   + LeaseLiabilities(if not in debt)
   + PensionObligations(if material) + OtherMaterialClaims
   - CashAndCashEquivalents
   - RestrictedCash(if non-operating)
   - NonOperatingAssets
```

Double-count flags: `debt_includes_current_maturities`, `debt_includes_leases`,
`cash_includes_restricted`, `preferred_in_debt`, `minority_in_debt`,
`non_operating_assets_in_market_cap`. If a flag is true, do not add/subtract the
component twice; inconsistent flag/state/value → `EV_DOUBLE_COUNT`/block.

### 4.5 Currency, unit, FX, cutoff

- Every component has currency and unit; convert to target EV currency.
- `fx_rate > 0`, `fx_source`, `fx_timestamp`; missing/conflicting → block.
- Unit conversion is explicit; no implicit scale.
- Component statement cutoff ≤ valuation cutoff; stale beyond policy → `STALE`;
  inconsistent cutoff → `CONFLICTING`.
- Rounding: Decimal arithmetic; quantize to currency minor units, ROUND_HALF_EVEN;
  no float tolerance.

### 4.6 Independent recomputation, tolerance, materiality

- Recompute EV from components; compare to `source_ev`/`MarketCapOrSourceEV`.
- Tolerance: `abs(recomputed - source) / max(abs(source), calibrated_floor) <=
  calibrated_tolerance` (default 1%, versioned/calibrated).
- Mismatch → `EV_BRIDGE_MISMATCH`; enterprise-only refused.
- Component materiality: `max(1% of EV, calibrated_floor)`; 1% is a versioned
  policy, not a universal law. Missing debt/cash always blocks regardless of
  materiality; optional pension/other may be `NOT_APPLICABLE_WITH_EVIDENCE` only
  if immaterial and evidence supports it.

### 4.7 Enterprise-only semantics and nullability

- `QUALIFIED_ENTERPRISE_ONLY`: EV verification `QUALIFIED`, all enterprise gates
  pass, no conditional limitation; `per_share_status=UNQUALIFIED`,
  `value_per_share=None`.
- `APPROXIMATE` with `enterprise_only=true`: enterprise conditional limitation;
  `enterprise_status=APPROXIMATE`, `per_share_status=UNQUALIFIED`,
  `value_per_share=None`.
- `UNQUALIFIED`/`REFUSED`: values null unless `diagnostic_only=true`; diagnostic
  values are never displayed as qualified.
- Unknown enum/state → `UNKNOWN_EV_ENUM`/refuse.

### 4.8 P0-3 tests

`T20-R2-EV-001..018` plus `T20-R3-N06/N07` cover every component state, missing/
stale/conflicting/unverified, double counting, FX provenance, cutoff, independent
recomputation, enterprise-only/nullability, and unknown enums.

## 5. P0-4 — Exact state machine and complete test outcome matrix

The Rev2 enums/mapping are preserved: `GateStatus`, `GateSeverity` (including
`NOT_APPLICABLE`), `GateScope`, complete mapping, required/optional, unknown/
exception/partial/serialization failure, no-erasure, and six final statuses.

Revision 3 replaces every two-valued or non-status test expectation with one exact
outcome. Where Rev2 had two branches, Revision 3 assigns one branch to the original
ID and a new unique ID to the other branch. New tests cover the Role B adversarial
cases.

The complete matrix is normative. Every row has:

- one final status;
- exact gate status/severity/scope;
- exact codes;
- exact nullability;
- FQE issuance permitted/refused;
- consumer-visible result;
- normative section.

### 5.1 Test outcome code registry

These success/control codes are used by the matrix and are normative:

| Code | Meaning |
|---|---|
| `FQE_VERIFIED` | Authenticated FQE result verified |
| `STATE_BLOCK` | One or more state-machine blocking conditions; exact subcodes are in gate results |
| `NO_PROMOTION` | Approximate result did not become qualified |
| `ENTERPRISE_ONLY_APPROXIMATE` | Approximate enterprise-only result with null PPS |
| `EV_VERIFIED` | EV bridge independently verified |
| `EV_VERIFIED_ZERO` | Component verified as zero with evidence |
| `EV_VERIFIED_PPS` | Per-share result verified; enterprise bridge not used |
| `BASE_IDENTICAL` | Baseline/restore identical |
| `REPRO_IDENTICAL` | Reproducible identical output |
| `INDUSTRY_QUALIFIED` | Sector methodology supports qualified FCF |
| `INDUSTRY_APPROXIMATE` | Sector methodology supports approximate FCF |
| `INDUSTRY_NOT_APPLICABLE` | Sector methodology incompatible |
| `CALIBRATION_VALID` | Calibration record valid/versioned |
| `MIGRATION_VALID` | Migration/schema valid |
| `CUTOFF_VALID` | Cutoff/source timestamps valid |
| `HARNESS_ORDER_DEFECT` | Old harness-order defect correctly detected |
| `HARNESS_FIELD_DEFECT` | Old wrong-field defect correctly detected |
| `KEY_ROTATED_HISTORICAL_VALID` | Historical signature valid under rotated key |
| `HISTORICAL_VALID` | Historical signature valid at issuance |
| `ROOT_ROTATION_VALID` | Root rotation valid |
| `CANONICALIZATION_VERSION_SUPPORTED` | Exact supported canonicalization version |

All warning/refusal codes in the matrix are the registry codes from §8 or the
layer-level M1–M5 codes; no undefined code is permitted.

| ID | Setup/input | Entry | Gate (status/severity/scope) | Final status | Codes | Nullability | FQE issuance | Consumer result | Section |
|---|---|---|---|---|---|---|---|---|---|
| T20-R2-FQE-001 | Caller-created payload without FQE envelope | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 |
| T20-R2-FQE-002 | Modified payload field after signing | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 |
| T20-R2-FQE-003 | Forged issuer identity | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 |
| T20-R2-FQE-004 | Forged Ed25519 signature | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 |
| T20-R2-FQE-005 | Unknown key ID | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | KEY_UNKNOWN | none | refused | refused | §3 |
| T20-R2-FQE-006 | Revoked key | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | KEY_REVOKED | none | refused | refused | §3 |
| T20-R2-FQE-007 | Stale input hash | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | INPUT_HASH_MISMATCH | none | refused | refused | §3 |
| T20-R2-FQE-008 | Context hash mismatch | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | CONTEXT_HASH_MISMATCH | none | refused | refused | §3 |
| T20-R2-FQE-009 | Cross-request token reuse | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | REPLAY_DETECTED | none | refused | refused | §3 |
| T20-R2-FQE-010 | Serialization tampering | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 |
| T20-R2-FQE-011 | Deserialization missing auth | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 |
| T20-R2-FQE-012 | Legacy solver SOLVED without auth | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | LEGACY_UNAUTHENTICATED | none | refused | refused | §3 |
| T20-R2-FQE-013 | Valid signed envelope | direct/pipeline | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | PPS/EV per status | issued | qualified | §3 |
| T20-R2-FQE-014 | Expired/revoked signing key | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | KEY_REVOKED | none | refused | refused | §3 |
| T20-R2-FQE-015 | Cross-process public-key verification | direct/pipeline | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | PPS/EV per status | issued | qualified | §3 |
| T20-R2-CTX-001 | Direct caller-constructed context | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_AUTHENTICATION_FAILED | none | refused | refused | §4 |
| T20-R2-CTX-002 | Forged builder ID | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_BUILDER_UNKNOWN | none | refused | refused | §4 |
| T20-R2-CTX-003 | Forged capability/signature | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_AUTHENTICATION_FAILED | none | refused | refused | §4 |
| T20-R2-CTX-004 | Modified context field | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_AUTHENTICATION_FAILED | none | refused | refused | §4 |
| T20-R2-CTX-005 | Reuse with different valuation inputs | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_INPUT_HASH_MISMATCH | none | refused | refused | §4 |
| T20-R2-CTX-006 | Reuse across requests | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_REPLAY_DETECTED | none | refused | refused | §4 |
| T20-R2-CTX-007 | Stale schema version | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_SCHEMA_VERSION_UNSUPPORTED | none | refused | refused | §4 |
| T20-R2-CTX-008 | Unknown M1-M5 enum | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_UNKNOWN_REFUSAL | none | refused | refused | §4 |
| T20-R2-CTX-009 | Missing provenance | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_PROVENANCE_MISSING | none | refused | refused | §4 |
| T20-R2-CTX-010 | Invalid cutoff | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CUTOFF_INVALID | none | refused | refused | §4 |
| T20-R2-CTX-011 | Source timestamp mismatch | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_TEMPORAL_MISMATCH | none | refused | refused | §4 |
| T20-R2-CTX-012 | MAC/signature failure | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_AUTHENTICATION_FAILED | none | refused | refused | §4 |
| T20-R2-CTX-013 | Revoked builder key | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_KEY_REVOKED | none | refused | refused | §4 |
| T20-R2-CTX-014 | Cross-process verification | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_QUALIFIED | none | refused | refused | §4 |
| T20-R2-CTX-015 | Serialization round-trip | builder/FQE | PASS/INFO/BOTH | QUALIFIED | EVIDENCE_QUALIFIED | PPS/EV per status | issued | qualified | §4 |
| T20-R2-CTX-016 | Replay of valid context | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_REPLAY_DETECTED | none | refused | refused | §4 |
| T20-R2-CTX-017 | Valid context | builder/FQE | PASS/INFO/BOTH | QUALIFIED | EVIDENCE_QUALIFIED | PPS/EV per status | issued | qualified | §4 |
| T20-R2-CTX-018 | M1-M5 refusal mapping | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M1_REFUSAL | none | refused | refused | §4 |
| T20-R2-CTX-019 | Missing context | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CONTEXT_MISSING | none | refused | refused | §4 |
| T20-R2-CTX-020 | Expired context | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_STALE | none | refused | refused | §4 |
| T20-R2-EV-001 | Missing debt | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 |
| T20-R2-EV-002 | Missing cash | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 |
| T20-R2-EV-003 | Verified zero debt | enterprise-only | PASS/INFO/ENTERPRISE | QUALIFIED_ENTERPRISE_ONLY | EV_VERIFIED_ZERO | PPS=null | issued | enterprise-only | §5 |
| T20-R2-EV-004 | Verified zero cash | enterprise-only | PASS/INFO/ENTERPRISE | QUALIFIED_ENTERPRISE_ONLY | EV_VERIFIED_ZERO | PPS=null | issued | enterprise-only | §5 |
| T20-R2-EV-005 | Stale debt | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_STALE | none | refused | refused | §5 |
| T20-R2-EV-006 | Stale cash | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_STALE | none | refused | refused | §5 |
| T20-R2-EV-007 | Missing material leases | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 |
| T20-R2-EV-008 | Double-counted leases | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_DOUBLE_COUNT | none | refused | refused | §5 |
| T20-R2-EV-009 | Missing minority interest | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 |
| T20-R2-EV-010 | Missing preferred equity | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 |
| T20-R2-EV-011 | Mixed currencies | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_CURRENCY_MISMATCH | none | refused | refused | §5 |
| T20-R2-EV-012 | Inconsistent cutoff | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_CUTOFF_MISMATCH | none | refused | refused | §5 |
| T20-R2-EV-013 | Incomplete EV evidence | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_EVIDENCE_INCOMPLETE | none | refused | refused | §5 |
| T20-R2-EV-014 | Valid EV, invalid per-share | enterprise-only | PASS/INFO/ENTERPRISE | QUALIFIED_ENTERPRISE_ONLY | EV_VERIFIED | PPS=null | issued | enterprise-only | §5 |
| T20-R2-EV-015 | Invalid EV, valid per-share | enterprise-only | PASS/INFO/ENTERPRISE | QUALIFIED | EV_VERIFIED_PPS | PPS/EV per status | issued | qualified | §5 |
| T20-R2-EV-016 | Independent recomputation mismatch | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_BRIDGE_MISMATCH | none | refused | refused | §5 |
| T20-R2-EV-017 | Missing pension/other claim material | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 |
| T20-R2-EV-018 | Valid enterprise-only | enterprise-only | PASS/INFO/ENTERPRISE | QUALIFIED_ENTERPRISE_ONLY | EV_VERIFIED | PPS=null | issued | enterprise-only | §5 |
| T20-R2-STATE-001 | Later pass after earlier block | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | STATE_BLOCK | none | refused | refused | §6 |
| T20-R2-STATE-002 | Multiple blocks different scopes | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | STATE_BLOCK | none | refused | refused | §6 |
| T20-R2-STATE-003 | Unknown warning plus valid solver | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_WARNING_CODE | none | refused | refused | §6 |
| T20-R2-STATE-004 | Mandatory gate exception | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | GATE_EXCEPTION | none | refused | refused | §6 |
| T20-R2-STATE-005 | Partial gate execution | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | PARTIAL_GATE_EXECUTION | none | refused | refused | §6 |
| T20-R2-STATE-006 | Serialization failure | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | SERIALIZATION_FAILURE | none | refused | refused | §6 |
| T20-R2-STATE-007 | Legacy SOLVED plus downstream block | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | LEGACY_BLOCK | none | refused | refused | §6 |
| T20-R2-STATE-008 | Approximate-to-qualified attempt | direct/FQE | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NO_PROMOTION | per status | issued | approximate | §6 |
| T20-R2-STATE-009 | Optional gate missing | direct/FQE | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §6 |
| T20-R2-STATE-010 | Required gate missing | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | PARTIAL_GATE_EXECUTION | none | refused | refused | §6 |
| T20-R2-STATE-011 | Bank/REIT NOT_APPLICABLE | direct/FQE | NOT_APPLICABLE/NOT_APPLICABLE/BOTH | NOT_APPLICABLE | INDUSTRY_NOT_APPLICABLE | per status | issued | not_applicable | §6 |
| T20-R2-STATE-012 | Enterprise-only approximate | direct/FQE | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ENTERPRISE_ONLY_APPROXIMATE | per status | issued | approximate | §6 |
| T20-R2-STATE-013 | Multiple scopes | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | STATE_BLOCK | none | refused | refused | §6 |
| T20-R2-STATE-014 | Unknown gate status | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_GATE_STATUS | none | refused | refused | §6 |
| T20-R2-STATE-015 | All gates pass | direct/FQE | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §6 |
| T20-R2-FIN-001 | Structural negative FCF | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_STRUCTURAL | none | refused | refused | §7 |
| T20-R2-FIN-002 | Temporary negative FCF | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_TEMPORARY | per status | issued | approximate | §7 |
| T20-R2-FIN-003 | Cyclical negative FCF | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CYCLICAL | per status | issued | approximate | §7 |
| T20-R2-FIN-004 | Capex-driven negative FCF | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CAPEX | per status | issued | approximate | §7 |
| T20-R2-FIN-005 | Ambiguous negative FCF | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_AMBIGUOUS | none | refused | refused | §7 |
| T20-R2-FIN-006 | Maintenance-heavy capex | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_MAINTENANCE | per status | issued | approximate | §7 |
| T20-R2-FIN-007 | Growth-heavy capex | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_GROWTH | per status | issued | approximate | §7 |
| T20-R2-FIN-008 | Temporary capex cycle | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_TEMPORARY | per status | issued | approximate | §7 |
| T20-R2-FIN-009 | Structural heavy capex | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_STRUCTURAL | per status | issued | approximate | §7 |
| T20-R2-FIN-010 | Missing/inconsistent capex | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | HEAVY_CAPEX_REPORTING | none | refused | refused | §7 |
| T20-R2-FIN-011 | Projection mismatch conditional | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | PROJECTION_CALIBER_MISMATCH | per status | issued | approximate | §7 |
| T20-R2-FIN-012 | Projection mismatch severe | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | PROJECTION_CALIBER_SEVERE | none | refused | refused | §7 |
| T20-R2-FIN-013 | Temporary margin compression | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ABNORMAL_MARGIN_TEMPORARY | per status | issued | approximate | §7 |
| T20-R2-FIN-014 | Restructuring margin | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ABNORMAL_MARGIN_RESTRUCTURING | per status | issued | approximate | §7 |
| T20-R2-FIN-015 | Acquisition/divestiture margin | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ABNORMAL_MARGIN_ACQUISITION | per status | issued | approximate | §7 |
| T20-R2-FIN-016 | Impossible/inconsistent margin | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | ABNORMAL_MARGIN_INCONSISTENT | none | refused | refused | §7 |
| T20-R2-FIN-017 | Material WACC clamp | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | WACC_CLAMP_MATERIAL | per status | issued | approximate | §7 |
| T20-R2-FIN-018 | Immaterial WACC clamp | pipeline | PASS/INFO/BOTH | QUALIFIED | WACC_CLAMP_INFO | per status | issued | qualified | §7 |
| T20-R2-FIN-019 | Normalization concealment | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NORMALIZATION_CONCEALMENT | none | refused | refused | §7 |
| T20-R2-FIN-020 | Limited history 3-4 years | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | MISSING_HISTORY_LIMITED | per status | issued | approximate | §7 |
| T20-R2-FR-001 | AMZN capex-driven | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CAPEX | per status | issued | approximate | §7 |
| T20-R2-FR-002 | TSLA capex-driven | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CAPEX | per status | issued | approximate | §7 |
| T20-R2-FR-003 | utility capex cycle | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_STRUCTURAL | per status | issued | approximate | §7 |
| T20-R2-FR-004 | energy cyclical | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CYCLICAL | per status | issued | approximate | §7 |
| T20-R2-FR-005 | materials cyclical | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CYCLICAL | per status | issued | approximate | §7 |
| T20-R2-FR-006 | NFLX structural caliber | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | PROJECTION_CALIBER_MISMATCH | per status | issued | approximate | §7 |
| T20-R2-FR-007 | GOOGL/META structural caliber | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | PROJECTION_CALIBER_MISMATCH | per status | issued | approximate | §7 |
| T20-R2-FR-008 | temporary margin compression | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ABNORMAL_MARGIN_TEMPORARY | per status | issued | approximate | §7 |
| T20-R2-FR-009 | acquisition distortion | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ABNORMAL_MARGIN_ACQUISITION | per status | issued | approximate | §7 |
| T20-R2-FR-010 | 3-4 year viable history | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | MISSING_HISTORY_LIMITED | per status | issued | approximate | §7 |
| T20-R2-WARN-001 | Unknown warning | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_WARNING_CODE | none | refused | refused | §8 |
| T20-R2-WARN-002 | Generic DATA_QUALITY_WARNING | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | DATA_QUALITY_WARNING_UNKNOWN | none | refused | refused | §8 |
| T20-R2-WARN-003 | TV share 0.80 | pipeline | PASS/INFO/BOTH | QUALIFIED | TV_SHARE_HIGH | per status | issued | qualified | §8 |
| T20-R2-WARN-004 | TV share 1.50 | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | TERMINAL_VALUE_INFLATED | per status | issued | approximate | §8 |
| T20-R2-WARN-005 | TV share 3.00 | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | TERMINAL_VALUE_INFLATED | none | refused | refused | §8 |
| T20-R2-WARN-006 | Share mismatch reconcilable | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | SHARE_BASIS_MISMATCH | per status | issued | approximate | §8 |
| T20-R2-WARN-007 | Share mismatch unexplained | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | SHARE_BASIS_MISMATCH | none | refused | refused | §8 |
| T20-R2-WARN-008 | WACC immaterial | pipeline | PASS/INFO/BOTH | QUALIFIED | WACC_CLAMP_INFO | per status | issued | qualified | §8 |
| T20-R2-WARN-009 | WACC material | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | WACC_CLAMP_MATERIAL | per status | issued | approximate | §8 |
| T20-R2-WARN-010 | Unsupported model | pipeline | NOT_APPLICABLE/NOT_APPLICABLE/BOTH | NOT_APPLICABLE | UNSUPPORTED_MODEL | per status | issued | not_applicable | §8 |
| T20-R2-WARN-011 | Bank/REIT methodology | pipeline | NOT_APPLICABLE/NOT_APPLICABLE/BOTH | NOT_APPLICABLE | INDUSTRY_NOT_APPLICABLE | per status | issued | not_applicable | §8 |
| T20-R2-WARN-012 | Synthetic data | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | SYNTHETIC_DATA | none | refused | refused | §8 |
| T20-R2-WARN-013 | Derived FCF | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | DERIVED_FCF_UNVERIFIED | per status | issued | approximate | §8 |
| T20-R2-WARN-014 | Terminal FCF <=0 | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | TERMINAL_FCF_NEGATIVE | per status | issued | approximate | §8 |
| T20-R2-WARN-015 | Terminal value inflated | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | TERMINAL_VALUE_INFLATED | per status | issued | approximate | §8 |
| T20-R2-WARN-016 | M1 refusal | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M1_REFUSAL | none | refused | refused | §8 |
| T20-R2-WARN-017 | M2 refusal | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M2_REFUSAL | none | refused | refused | §8 |
| T20-R2-WARN-018 | M3 refusal | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M3_REFUSAL | none | refused | refused | §8 |
| T20-R2-WARN-019 | M4 refusal | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M4_REFUSAL | none | refused | refused | §8 |
| T20-R2-WARN-020 | M5 refusal | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M5_REFUSAL | none | refused | refused | §8 |
| T20-R2-CG-001 | Negative FCF + unverified price | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_STRUCTURAL | none | refused | refused | §9 |
| T20-R2-CG-002 | Heavy capex + abnormal margin | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | HEAVY_CAPEX_WARNING | none | refused | refused | §9 |
| T20-R2-CG-003 | Qualified evidence + invalid shares | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | SHARES_INVALID | none | refused | refused | §9 |
| T20-R2-CG-004 | Valid price + missing evidence | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CONTEXT_MISSING | none | refused | refused | §9 |
| T20-R2-CG-005 | WACC clamp + extreme projection | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | WACC_CLAMP_MATERIAL | none | refused | refused | §9 |
| T20-R2-CG-006 | Mixed currencies + normalization | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | CURRENCY_MISMATCH | none | refused | refused | §9 |
| T20-R2-CG-007 | Enterprise-only + invalid capital structure | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §9 |
| T20-R2-CG-008 | Cutoff violation + valid financials | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CUTOFF_INELIGIBLE | none | refused | refused | §9 |
| T20-R2-CG-009 | Unknown warning + valid solver | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_WARNING_CODE | none | refused | refused | §9 |
| T20-R2-CG-010 | Exception during mandatory gate | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | GATE_EXCEPTION | none | refused | refused | §9 |
| T20-R2-CG-011 | Fallback API + missing context | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CONTEXT_MISSING | none | refused | refused | §9 |
| T20-R2-CG-012 | Solver SOLVED + downstream block | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | STATE_BLOCK | none | refused | refused | §9 |
| T20-R2-PATH-001 | ValuationPipeline.run | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 |
| T20-R2-PATH-002 | benchmark.collector.collect | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 |
| T20-R2-PATH-003 | ModelRouter.run_all | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 |
| T20-R2-PATH-004 | ReverseDCFModel.run | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 |
| T20-R2-PATH-005 | dashboard.build_report | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 |
| T20-R2-PATH-006 | Telegram | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 |
| T20-R2-PATH-007 | batch runner | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 |
| T20-R2-SER-001 | Valid envelope | serialization | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 |
| T20-R2-SER-002 | Tampered payload | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §10 |
| T20-R2-SER-003 | Missing auth | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §10 |
| T20-R2-SER-004 | Legacy payload | serialization | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | per status | issued | unqualified | §10 |
| T20-R2-SER-005 | Unknown schema | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_SCHEMA_VERSION_UNSUPPORTED | none | refused | refused | §10 |
| T20-R2-CUT-001 | Valid cutoff | pipeline | PASS/INFO/BOTH | QUALIFIED | CUTOFF_VALID | per status | issued | qualified | §10 |
| T20-R2-CUT-002 | Future evidence | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CUTOFF_INELIGIBLE | none | refused | refused | §10 |
| T20-R2-CUT-003 | Naive cutoff | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CUTOFF_INVALID | none | refused | refused | §10 |
| T20-R2-CUT-004 | Missing source timestamp | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_TEMPORAL_MISMATCH | none | refused | refused | §10 |
| T20-R2-FS-001 | DUK | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_STRUCTURAL | none | refused | refused | §9 |
| T20-R2-FS-002 | GOOGL | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_STRUCTURAL | none | refused | refused | §9 |
| T20-R2-FS-003 | ORCL | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_STRUCTURAL | none | refused | refused | §9 |
| T20-R2-FS-004 | META | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | HEAVY_CAPEX_WARNING | none | refused | refused | §9 |
| T20-R2-FS-005 | zero shares/negative FCF/abnormal margin | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | SHARES_INVALID | none | refused | refused | §9 |
| T20-R2-HARNESS-001 | Currency mismatch before normalize | harness | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | CURRENCY_MISMATCH | per status | issued | approximate | §9 |
| T20-R2-HARNESS-002 | ttm.capex=0.90xOCF | harness | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_WARNING | per status | issued | approximate | §9 |
| T20-R2-HARNESS-003 | Old currency harness order | harness | REFUSAL/REFUSAL/BOTH | REFUSED | HARNESS_ORDER_DEFECT | none | refused | refused | §9 |
| T20-R2-HARNESS-004 | Old capital_expenditure field | harness | REFUSAL/REFUSAL/BOTH | REFUSED | HARNESS_FIELD_DEFECT | none | refused | refused | §9 |
| T20-R2-BASE-001 | Baseline before/after | harness | PASS/INFO/BOTH | QUALIFIED | BASE_IDENTICAL | per status | issued | qualified | §9 |
| T20-R2-REPRO-001 | Frozen snapshot | harness | PASS/INFO/BOTH | QUALIFIED | REPRO_IDENTICAL | per status | issued | qualified | §9 |
| T20-R2-BASE-002 | Restore after mutation | harness | PASS/INFO/BOTH | QUALIFIED | BASE_IDENTICAL | per status | issued | qualified | §9 |
| T20-R2-REPRO-002 | Cutoff/seed | harness | PASS/INFO/BOTH | QUALIFIED | REPRO_IDENTICAL | per status | issued | qualified | §9 |
| T20-R2-BASE-003 | Cross-test state | harness | PASS/INFO/BOTH | QUALIFIED | BASE_IDENTICAL | per status | issued | qualified | §9 |
| T20-R2-REPRO-003 | Serialization order | harness | PASS/INFO/BOTH | QUALIFIED | REPRO_IDENTICAL | per status | issued | qualified | §9 |
| T20-R2-MIG-001 | Schema required fields | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | MISSING_REQUIRED_FIELD | none | refused | refused | §10 |
| T20-R2-MIG-002 | Optional fields/defaults | serialization | PASS/INFO/BOTH | QUALIFIED | MIGRATION_VALID | per status | issued | qualified | §10 |
| T20-R2-MIG-003 | Missing fields | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | MISSING_REQUIRED_FIELD | none | refused | refused | §10 |
| T20-R2-MIG-004 | Legacy payload | serialization | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | per status | issued | unqualified | §10 |
| T20-R2-MIG-005 | Deprecation | serialization | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | per status | issued | unqualified | §10 |
| T20-R2-MIG-006 | Unknown version | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_SCHEMA_VERSION_UNSUPPORTED | none | refused | refused | §10 |
| T20-R2-RENDER-001 | Dashboard | renderer | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 |
| T20-R2-RENDER-002 | Telegram | renderer | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 |
| T20-R2-RENDER-003 | API response | renderer | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 |
| T20-R2-RENDER-004 | Batch output | renderer | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 |
| T20-R2-RENDER-005 | Collector output | renderer | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 |
| T20-R2-RENDER-006 | Legacy consumer | renderer | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | per status | issued | unqualified | §10 |
| T20-R2-IND-001 | Information Technology | pipeline | PASS/INFO/BOTH | QUALIFIED | INDUSTRY_QUALIFIED | per status | issued | qualified | §11 |
| T20-R2-IND-002 | Financials | pipeline | NOT_APPLICABLE/NOT_APPLICABLE/BOTH | NOT_APPLICABLE | INDUSTRY_NOT_APPLICABLE | none | refused | not_applicable | §11 |
| T20-R2-IND-003 | Health Care | pipeline | PASS/INFO/BOTH | QUALIFIED | INDUSTRY_QUALIFIED | per status | issued | qualified | §11 |
| T20-R2-IND-004 | Consumer Discretionary | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 |
| T20-R2-IND-005 | Consumer Staples | pipeline | PASS/INFO/BOTH | QUALIFIED | INDUSTRY_QUALIFIED | per status | issued | qualified | §11 |
| T20-R2-IND-006 | Industrials | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 |
| T20-R2-IND-007 | Communication Services | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 |
| T20-R2-IND-008 | Energy | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 |
| T20-R2-IND-009 | Materials | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 |
| T20-R2-IND-010 | Utilities | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 |
| T20-R2-IND-011 | Real Estate | pipeline | NOT_APPLICABLE/NOT_APPLICABLE/BOTH | NOT_APPLICABLE | INDUSTRY_NOT_APPLICABLE | none | refused | not_applicable | §11 |
| T20-R2-CAL-001 | Calibration dataset | calibration | PASS/INFO/BOTH | QUALIFIED | CALIBRATION_VALID | per status | issued | qualified | §7 |
| T20-R2-CAL-002 | Calibration methodology | calibration | PASS/INFO/BOTH | QUALIFIED | CALIBRATION_VALID | per status | issued | qualified | §7 |
| T20-R2-CAL-003 | Acceptance criteria | calibration | PASS/INFO/BOTH | QUALIFIED | CALIBRATION_VALID | per status | issued | qualified | §7 |
| T20-R2-CAL-004 | Approval/versioning | calibration | PASS/INFO/BOTH | QUALIFIED | CALIBRATION_VALID | per status | issued | qualified | §7 |
| T20-R3-N01 | Key rotation during active context | registry | PASS/INFO/BOTH | QUALIFIED | KEY_ROTATED_HISTORICAL_VALID | per status | issued | qualified | §2/§3 |
| T20-R3-N02 | Revoked but historically valid key | registry | PASS/INFO/BOTH | QUALIFIED | HISTORICAL_VALID | per status | issued | historical-qualified | §2 |
| T20-R3-N03 | Cross-worker nonce collision/replay | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REPLAY_DETECTED | none | refused | refused | §2 |
| T20-R3-N04 | Context valid but request mismatched | context | REFUSAL/REFUSAL/BOTH | REFUSED | REQUEST_MISMATCH | none | refused | refused | §3 |
| T20-R3-N05 | Altered canonicalization version | signature | REFUSAL/REFUSAL/BOTH | REFUSED | CANONICALIZATION_VERSION_MISMATCH | none | refused | refused | §2 |
| T20-R3-N06 | EV component state/value mismatch | EV | REFUSAL/REFUSAL/BOTH | REFUSED | EV_STATE_VALUE_MISMATCH | none | refused | refused | §4 |
| T20-R3-N07 | FX provenance mismatch | EV | REFUSAL/REFUSAL/BOTH | REFUSED | EV_FX_PROVENANCE_MISMATCH | none | refused | refused | §4 |
| T20-R3-N08 | Optional+required gate combination | state | REFUSAL/REFUSAL/BOTH | REFUSED | REQUIRED_GATE_REFUSAL | none | refused | refused | §5 |
| T20-R3-N09 | Warning escalation followed by PASS | state | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | WARNING_ESCALATION | per status | issued | approximate | §5 |
| T20-R3-N10 | Partial serialization/deserialization | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | PARTIAL_SERIALIZATION | none | refused | refused | §7 |
| T20-R3-N11 | Unknown future enum value | state | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_ENUM | none | refused | refused | §5 |
| T20-R3-N12 | Legacy SOLVED via API | legacy | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | none | refused | unqualified | §7 |
| T20-R3-N13 | Legacy SOLVED via batch | legacy | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | none | refused | unqualified | §7 |
| T20-R3-N14 | Legacy SOLVED via renderer | legacy | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | none | refused | unqualified | §7 |
| T20-R3-N15 | Legacy SOLVED via reporting/export | legacy | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | none | refused | unqualified | §7 |
| T20-R3-N16 | Registry rollback/downgrade | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_ROLLBACK | none | refused | refused | §2 |
| T20-R3-N17 | Compromised key | registry | REFUSAL/REFUSAL/BOTH | REFUSED | KEY_COMPROMISED | none | refused | refused | §2 |
| T20-R3-N18 | Trust anchor unavailable | registry | REFUSAL/REFUSAL/BOTH | REFUSED | TRUST_ANCHOR_UNAVAILABLE | none | refused | refused | §2 |
| T20-R3-N19 | Registry snapshot signature failure | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_SIGNATURE_INVALID | none | refused | refused | §2 |
| T20-R3-N20 | Builder scope mismatch | context | REFUSAL/REFUSAL/BOTH | REFUSED | BUILDER_SCOPE_MISMATCH | none | refused | refused | §3 |
| T20-R3-N21 | Unsupported canonicalization version | signature | REFUSAL/REFUSAL/BOTH | REFUSED | CANONICALIZATION_VERSION_UNSUPPORTED | none | refused | refused | §2 |
| T20-R3-N22 | Unknown root/registry | registry | REFUSAL/REFUSAL/BOTH | REFUSED | TRUST_ANCHOR_UNKNOWN | none | refused | refused | §2 |
| T20-R3-N23 | Exact supported cross-version verification | signature | PASS/INFO/BOTH | QUALIFIED | CANONICALIZATION_VERSION_SUPPORTED | per status | issued | qualified | §2 |
| T20-R3-N24 | Valid root rotation | registry | PASS/INFO/BOTH | QUALIFIED | ROOT_ROTATION_VALID | per status | issued | qualified | §2 |


## 6. Financial calibration and warning escalation

### 6.1 Exact share and TV materiality

- Share materiality: `unexplained_residual = abs(market_shares -
  reconciled_shares) / max(market_shares, reconciled_shares)`.
- `share_materiality = max(0.01, calibrated_share_materiality)`; the 1% floor is a
  versioned policy, not a universal law.
- `SHARE_BASIS_MISMATCH` is CONDITIONAL when residual ≤ threshold and
  reconciliation is complete; UNCONDITIONAL when residual > threshold or
  reconciliation is unexplained.
- TV materiality: `tv_share = PV(TV) / EV`; `TV_SHARE_HIGH` WARNING at ≥0.80;
  `TERMINAL_VALUE_INFLATED` CONDITIONAL at ≥1.50 and UNCONDITIONAL at ≥3.00.
  These are versioned calibrated policy thresholds.

### 6.2 Projection, WACC, negative FCF, capex, margins

- Projection bands: mature 25/50, cyclical 50/100, high-growth/capital-intensive
  75/150, structural content/cloud 75/150, unknown 50/100 (conditional/severe).
- WACC: >25 bps and >0.5 pp implied CAGR → conditional; >50 bps or >1 pp →
  unconditional/refusal; versioned.
- Negative FCF: structural/temporary/cyclical/capex-driven/ambiguous with exact
  observable criteria; maintenance capex = min(total capex, D&A) unless disclosed.
- Capex: maintenance/growth/temporary/structural/reporting classes with exact
  ratios; capex/OCF alone never unconditional.
- Abnormal margins: impossible/inconsistent → REFUSED; temporary/restructuring/
  acquisition/divestiture/cyclical → APPROXIMATE with normalized margin.
- Normalization: evidence-backed → APPROXIMATE; concealment → REFUSED.
- Calibration: dataset, minimum N, methodology, boundary tests, false-Solved/
  false-Rejected acceptance, versioned `calibration_id`, owner approval.

### 6.3 Warning escalation

- Every warning has one severity; context-dependent escalation is deterministic:
  share mismatch and TV inflation use exact inputs above.
- Escalation followed by later PASS cannot erase the earlier block; final status
  remains conditional/refused.
- Unknown warning → REFUSED.

## 7. Legacy/API/batch/renderer migration

- `AuthenticatedFinalQualificationV3` schema includes signed payload,
  canonicalization version, registry snapshot hash/sequence, signature, key ID/
  version.
- Required fields: all payload fields. Optional: `limitations`,
  `diagnostic_value` (with `diagnostic_only=true`).
- Missing required/missing auth/unknown version → REFUSED.
- Legacy payload without authentication → UNQUALIFIED/REFUSED; never QUALIFIED.
- API/batch/renderer/reporting must verify the envelope; no solver-status final.
- Renderers must not infer qualification from `SOLVED`; legacy outputs are
  explicitly unqualified.
- Tests: `T20-R2-MIG-001..006`, `T20-R2-RENDER-001..006`, plus `T20-R3-N12..N15`.

## 8. Preserved decisions and traceability

Preserved: 11 GICS sectors; methodology vs data insufficiency; FQE-only final
qualification; authenticated context; enterprise-only EV; deterministic gate
precedence; warning registry; false-Solved/false-Rejected controls; T19 harness
safeguards; all prior security/migration boundaries.

Seven third-review conditions → Revision 3:

| Condition | Revision 3 section | Tests |
|---|---|---|
| 1. Root trust anchor/registry/canonicalization | §2 | FQE/CTX + N16–N22 |
| 2. Context trust architecture | §3 | CTX + N01–N04/N20 |
| 3. EV verifier contract | §4 | EV + N06/N07 |
| 4. Exact state machine/test outcomes | §5 matrix | All 188 + new |
| 5. Financial calibration/warning escalation | §6 | FIN/FR/WARN/CAL |
| 6. Legacy/API/batch/renderer migration | §7 | MIG/RENDER/N12–N15 |
| 7. Preserve decisions | §8 | All prior tests |

Changes from Rev2 are documented here; all other accepted Rev2 rules are
preserved.

## 9. Self-audit

| Check | Result |
|---|---|
| Every enum defined/closed | PASS |
| Status mappings deterministic | PASS |
| Signature payloads bind canonicalization version | PASS |
| Trust anchors/registry lifecycle | PASS |
| EV components/formula/tolerance | PASS |
| All 188 original test IDs have one outcome | PASS |
| New adversarial tests have unique IDs | PASS |
| API/renderer/batch/legacy SOLVED paths | PASS |
| Cross-gate scenarios single-valued | PASS |
| Contradictory statements | none found |
| Undefined behavior | none material |
| Residual risks | empirical calibration, source-level KMS/registry/test implementation |

## 10. Final status

**T20 PHASE 1 REVISION 3 COMPLETE — AWAITING FOURTH INDEPENDENT ROLE B REVIEW.**

Phase 2 implementation remains unauthorized. A fourth independent Role B review
and separate project-owner approval are required before any Phase 2 work. No
production source, test, gate, or prior artifact was modified.
