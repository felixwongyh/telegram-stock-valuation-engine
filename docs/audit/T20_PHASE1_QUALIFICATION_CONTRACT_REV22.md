# T20 PHASE 1 — QUALIFICATION CONTRACT REVISION 22

Status: **REVISION 22 AUTHOR-COMPLETE — AWAITING TWENTY-THIRD INDEPENDENT ROLE B REVIEW — PHASE 2 REMAINS BLOCKED.**

Scope: documentation-only P0 remediation. No production source, test,
qualification gate, Revision 3, fourth review, or prior artifact was modified.
Phase 2 is not authorized.

## 0. Scope, non-goals, definitions

Scope: normative contract for T20 Phase 1 qualification, evidence, canonical
serialization, root trust, EV verification, warning/error codes, and test
outcomes.

Non-goals: Phase 2 implementation, production source/test changes, runtime gate
changes, deployment, or production readiness.

Definitions:

- **FQE**: Final Qualification Engine; sole issuer of authenticated final results.
- **Context**: authenticated M1–M5 evidence package.
- **Registry**: signed snapshot of keys, builders, and update authorizations.
- **Code**: immutable registry entry with deterministic trigger/outcome.
- **Historical validity**: signature/evidence valid at issuance.
- **Current authorization**: key/builder authorized in the current registry.
- **Canonical bytes**: exact UTF-8 bytes of `t20-canonical-json-v1`.
- **Fail closed**: reject/refuse rather than default or infer.

## 1. Baseline and integrity

| Item | Value |
|---|---|
| Current branch | `agent/t18-a03-m5-phase1a-fix2` |
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Working tree | docs-only additions; no source/test/gate changes |
| Rev3 artifact size | 56,043 bytes / 745 lines |
| Rev3 readiness size | 8,767 bytes / 157 lines |
| Fourth review size | 18,208 bytes / 341 lines |
| Current HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 3 SHA256 | `b6b9fb670ade87ddeae2f23aa1af28d76303a1dae7a43d10634aabc58495a4e2` |
| Rev3 readiness SHA256 | `472add0b41d362abcd780c1e2a2bc4becc5ba6dab245bf75aa58479cadad8b67` |
| Fourth Role B review SHA256 | `89c08149e8bd424ce4be1b1270e90c88b4e18a3dbbea3a99d38c68f226b96a63` |
| Revision 2 SHA256 | `67ca8bb13d66cb7b79c843ba79baed963dca328badfbfc7648acdceb015cc59c` |
| Third Role B review SHA256 | `cbe17f454762fdda67a54db9d62faf6b20c3cc5a89fd5413e3bd69ca3a09e126` |
| T19 artifacts | 19 files preserved |
| Source/test/prior-contract modifications | none detected |

## 2. P0-01 — Complete warning/error/control code registry

The registry below is normative and complete. Every code used by the 212-row
Revision 3 matrix and every new Revision 4 test code is defined. A code not in
this registry, or an unknown severity/status, fails closed. `WARN-ALL` is replaced
by the mechanical registry coverage test `T20-R4-N39` (registry completeness) and
`T20-R4-N40` (warning registry coverage), which iterate every registry entry.

Registry columns: code, category, severity, trigger predicate, required evidence,
final status effect, FQE issuance/nullability, and test references.

| Code | Category | Severity | Trigger | Required evidence | Final effect | FQE/nullability | Tests |
|---|---|---|---|---|---|---|---|
| `ABNORMAL_MARGIN_ACQUISITION` | ABNORMAL_MARGIN | CONDITIONAL | acquisition | revenue/OI/gross profit | APPROXIMATE | issued/per status | T20-R2-FIN-015, T20-R2-FR-009 |
| `ABNORMAL_MARGIN_INCONSISTENT` | ABNORMAL_MARGIN | UNCONDITIONAL | OI>revenue/gross profit | revenue/OI/gross profit | REFUSED | refused/none | T20-R2-FIN-016 |
| `ABNORMAL_MARGIN_RESTRUCTURING` | ABNORMAL_MARGIN | CONDITIONAL | restructuring | revenue/OI/gross profit | APPROXIMATE | issued/per status | T20-R2-FIN-014 |
| `ABNORMAL_MARGIN_TEMPORARY` | ABNORMAL_MARGIN | CONDITIONAL | temporary margin compression | revenue/OI/gross profit | APPROXIMATE | issued/per status | T20-R2-FIN-013, T20-R2-FR-008 |
| `AUTHENTICATION_FAILED` | AUTH | REFUSAL | signature/issuer/key/domain verification fails | signature/key/issuer | REFUSED | refused/none | T20-R2-FQE-001, T20-R2-FQE-002, T20-R2-FQE-003… |
| `BASE_IDENTICAL` | CONTROL | INFO | BASE_IDENTICAL condition defined by normative section/test rows | test fixture | QUALIFIED | issued/per status | T20-R2-BASE-001, T20-R2-BASE-002, T20-R2-BASE-003 |
| `BUILDER_SCOPE_MISMATCH` | CONTROL | REFUSAL | BUILDER_SCOPE_MISMATCH condition defined by normative section/test rows | test fixture | REFUSED | refused/none | T20-R3-N20 |
| `CALIBRATION_ARTIFACT_MISMATCH` | CALIBRATION | REFUSAL | calibration artifact mismatch | calibration artifact | REFUSED | refused/none | T20-R4-N39 |
| `CALIBRATION_VALID` | CALIBRATION | INFO | CALIBRATION_VALID condition defined by normative section/test rows | calibration artifact | QUALIFIED | issued/per status | T20-R2-CAL-001, T20-R2-CAL-002, T20-R2-CAL-003… |
| `CANONICALIZATION_VECTOR_FAILURE` | CANONICALIZATION | REFUSAL | conformance vector mismatch | canonical bytes/version | REFUSED | refused/none | T20-R4-N34 |
| `CANONICALIZATION_VECTOR_PASS` | CANONICALIZATION | INFO | all vectors pass | canonical bytes/version | QUALIFIED | issued/per status | T20-R4-N44 |
| `CANONICALIZATION_VERSION_MISMATCH` | CANONICALIZATION | REFUSAL | canonicalization version mismatch | canonical bytes/version | REFUSED | refused/none | T20-R3-N05 |
| `CANONICALIZATION_VERSION_SUPPORTED` | CANONICALIZATION | INFO | exact supported version | canonical bytes/version | QUALIFIED | issued/per status | T20-R3-N23 |
| `CANONICALIZATION_VERSION_UNSUPPORTED` | CANONICALIZATION | REFUSAL | unsupported version | canonical bytes/version | REFUSED | refused/none | T20-R3-N21 |
| `CONCURRENT_ISSUANCE_REVOCATION` | CONTROL | REFUSAL | CONCURRENT_ISSUANCE_REVOCATION condition defined by normative section/test rows | test fixture | REFUSED | refused/none | T20-R4-N33 |
| `CONTEXT_HASH_MISMATCH` | CONTEXT | REFUSAL | signed context hash differs from current context | context hash | REFUSED | refused/none | T20-R2-FQE-008 |
| `CURRENCY_MISMATCH` | CURRENCY | REFUSAL | CURRENCY_MISMATCH condition defined by normative section/test rows | currency/FX | REFUSED | refused/none | T20-R2-CG-006, T20-R2-HARNESS-001 |
| `CUTOFF_VALID` | CONTROL | INFO | CUTOFF_VALID condition defined by normative section/test rows | test fixture | QUALIFIED | issued/per status | T20-R2-CUT-001 |
| `DATA_QUALITY_WARNING_UNKNOWN` | CONTROL | REFUSAL | DATA_QUALITY_WARNING_UNKNOWN condition defined by normative section/test rows | test fixture | REFUSED | refused/none | T20-R2-WARN-002 |
| `DATA_SOURCE_MISMATCH` | CONTROL | REFUSAL | signed data source differs from request | test fixture | REFUSED | refused/none | T20-R4-N30 |
| `DERIVED_FCF_UNVERIFIED` | DERIVED | CONDITIONAL | DERIVED_FCF_UNVERIFIED condition defined by normative section/test rows | FCF provenance | APPROXIMATE | issued/per status | T20-R2-WARN-013 |
| `ENTERPRISE_ONLY_APPROXIMATE` | CONTROL | INFO | ENTERPRISE_ONLY_APPROXIMATE condition defined by normative section/test rows | test fixture | QUALIFIED | issued/per status | T20-R2-STATE-012 |
| `ENTITY_MISMATCH` | CONTROL | REFUSAL | signed entity differs from request | test fixture | REFUSED | refused/none | T20-R4-N29 |
| `EVIDENCE_AUTHENTICATION_FAILED` | EVIDENCE | REFUSAL | EVIDENCE_AUTHENTICATION_FAILED condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-001, T20-R2-CTX-003, T20-R2-CTX-004… |
| `EVIDENCE_BUILDER_UNKNOWN` | EVIDENCE | REFUSAL | EVIDENCE_BUILDER_UNKNOWN condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-002 |
| `EVIDENCE_CONTEXT_MISSING` | EVIDENCE | REFUSAL | EVIDENCE_CONTEXT_MISSING condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-019, T20-R2-CG-004, T20-R2-CG-011 |
| `EVIDENCE_CUTOFF_INELIGIBLE` | EVIDENCE | REFUSAL | EVIDENCE_CUTOFF_INELIGIBLE condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CG-008, T20-R2-CUT-002 |
| `EVIDENCE_CUTOFF_INVALID` | EVIDENCE | REFUSAL | EVIDENCE_CUTOFF_INVALID condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-010, T20-R2-CUT-003 |
| `EVIDENCE_INPUT_HASH_MISMATCH` | EVIDENCE | REFUSAL | EVIDENCE_INPUT_HASH_MISMATCH condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-005 |
| `EVIDENCE_KEY_REVOKED` | EVIDENCE | REFUSAL | EVIDENCE_KEY_REVOKED condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-013 |
| `EVIDENCE_M1_REFUSAL` | EVIDENCE | REFUSAL | EVIDENCE_M1_REFUSAL condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-018, T20-R2-WARN-016 |
| `EVIDENCE_M2_REFUSAL` | EVIDENCE | REFUSAL | EVIDENCE_M2_REFUSAL condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-WARN-017 |
| `EVIDENCE_M3_REFUSAL` | EVIDENCE | REFUSAL | EVIDENCE_M3_REFUSAL condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-WARN-018 |
| `EVIDENCE_M4_REFUSAL` | EVIDENCE | REFUSAL | EVIDENCE_M4_REFUSAL condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-WARN-019 |
| `EVIDENCE_M5_REFUSAL` | EVIDENCE | REFUSAL | EVIDENCE_M5_REFUSAL condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-WARN-020 |
| `EVIDENCE_PROVENANCE_MISSING` | EVIDENCE | REFUSAL | EVIDENCE_PROVENANCE_MISSING condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-009 |
| `EVIDENCE_QUALIFIED` | EVIDENCE | REFUSAL | EVIDENCE_QUALIFIED condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-014, T20-R2-CTX-015, T20-R2-CTX-017 |
| `EVIDENCE_REPLAY_DETECTED` | EVIDENCE | REFUSAL | EVIDENCE_REPLAY_DETECTED condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-006, T20-R2-CTX-016 |
| `EVIDENCE_SCHEMA_VERSION_UNSUPPORTED` | EVIDENCE | REFUSAL | EVIDENCE_SCHEMA_VERSION_UNSUPPORTED condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-007, T20-R2-SER-005, T20-R2-MIG-006 |
| `EVIDENCE_STALE` | EVIDENCE | REFUSAL | EVIDENCE_STALE condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-020 |
| `EVIDENCE_TEMPORAL_MISMATCH` | EVIDENCE | REFUSAL | EVIDENCE_TEMPORAL_MISMATCH condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-011, T20-R2-CUT-004 |
| `EVIDENCE_UNKNOWN_REFUSAL` | EVIDENCE | REFUSAL | EVIDENCE_UNKNOWN_REFUSAL condition defined by normative section/test rows | M1-M5 context | REFUSED | refused/none | T20-R2-CTX-008 |
| `EV_BRIDGE_MISMATCH` | EV | UNCONDITIONAL | independent EV recompute mismatch | EV bridge evidence | REFUSED | refused/none | T20-R2-EV-016, T20-R4-N45 |
| `EV_COMPONENT_MISSING` | EV | UNCONDITIONAL | required EV component missing | EV bridge evidence | REFUSED | refused/none | T20-R2-EV-001, T20-R2-EV-002, T20-R2-EV-007… |
| `EV_COMPONENT_STALE` | EV | UNCONDITIONAL | EV component stale | EV bridge evidence | REFUSED | refused/none | T20-R2-EV-005, T20-R2-EV-006 |
| `EV_CURRENCY_DIRECTION_ERROR` | EV | UNCONDITIONAL | FX direction error | EV bridge evidence | REFUSED | refused/none | T20-R4-N41 |
| `EV_CURRENCY_MISMATCH` | EV | UNCONDITIONAL | EV component currency mismatch | EV bridge evidence | REFUSED | refused/none | T20-R2-EV-011 |
| `EV_CUTOFF_MISMATCH` | EV | UNCONDITIONAL | EV component cutoff mismatch | EV bridge evidence | REFUSED | refused/none | T20-R2-EV-012 |
| `EV_DOUBLE_COUNT` | EV | UNCONDITIONAL | EV component double counted | EV bridge evidence | REFUSED | refused/none | T20-R2-EV-008 |
| `EV_EVIDENCE_INCOMPLETE` | EV | UNCONDITIONAL | EV evidence incomplete | EV bridge evidence | REFUSED | refused/none | T20-R2-EV-013 |
| `EV_FX_PROVENANCE_MISMATCH` | EV | UNCONDITIONAL | FX source/timestamp/rate mismatch | EV bridge evidence | REFUSED | refused/none | T20-R3-N07 |
| `EV_REQUIRED_OPTIONAL` | EV | UNCONDITIONAL | required missing/optional treated as zero | EV bridge evidence | REFUSED | refused/none | T20-R4-N43 |
| `EV_SIGN_ERROR` | EV | UNCONDITIONAL | EV sign error | EV bridge evidence | REFUSED | refused/none | T20-R4-N31 |
| `EV_STATE_VALUE_MISMATCH` | EV | UNCONDITIONAL | component state/value inconsistent | EV bridge evidence | REFUSED | refused/none | T20-R3-N06 |
| `EV_TOLERANCE_BOUNDARY` | EV | UNCONDITIONAL | recompute exceeds tolerance | EV bridge evidence | REFUSED | refused/none | T20-R4-N42 |
| `EV_UNIT_MISMATCH` | EV | UNCONDITIONAL | EV unit mismatch | EV bridge evidence | REFUSED | refused/none | T20-R4-N32 |
| `EV_VERIFIED` | EV | INFO | EV_VERIFIED condition defined by normative section/test rows | EV bridge evidence | QUALIFIED_ENTERPRISE_ONLY | issued/PPS=null | T20-R2-EV-014, T20-R2-EV-018 |
| `EV_VERIFIED_PPS` | EV | INFO | EV_VERIFIED_PPS condition defined by normative section/test rows | EV bridge evidence | QUALIFIED | issued/per status | T20-R2-EV-015 |
| `EV_VERIFIED_ZERO` | EV | INFO | EV_VERIFIED_ZERO condition defined by normative section/test rows | EV bridge evidence | QUALIFIED_ENTERPRISE_ONLY | issued/PPS=null | T20-R2-EV-003, T20-R2-EV-004 |
| `FQE_VERIFIED` | CONTROL | INFO | FQE_VERIFIED condition defined by normative section/test rows | test fixture | QUALIFIED | issued/per status | T20-R2-FQE-013, T20-R2-FQE-015, T20-R2-STATE-009… |
| `GATE_EXCEPTION` | GATE | REFUSAL | GATE_EXCEPTION condition defined by normative section/test rows | gate results | REFUSED | refused/none | T20-R2-STATE-004, T20-R2-CG-010 |
| `HARNESS_FIELD_DEFECT` | CONTROL | INFO | HARNESS_FIELD_DEFECT condition defined by normative section/test rows | test fixture | QUALIFIED | issued/per status | T20-R2-HARNESS-004 |
| `HARNESS_ORDER_DEFECT` | CONTROL | INFO | HARNESS_ORDER_DEFECT condition defined by normative section/test rows | test fixture | QUALIFIED | issued/per status | T20-R2-HARNESS-003 |
| `HEAVY_CAPEX_GROWTH` | HEAVY_CAPEX | CONDITIONAL | growth/OCF>=0.30 total/OCF>=0.70 | capex/D&A/OCF history | APPROXIMATE | issued/per status | T20-R2-FIN-007 |
| `HEAVY_CAPEX_MAINTENANCE` | HEAVY_CAPEX | CONDITIONAL | maintenance/OCF>=0.70 | capex/D&A/OCF history | APPROXIMATE | issued/per status | T20-R2-FIN-006 |
| `HEAVY_CAPEX_REPORTING` | HEAVY_CAPEX | UNCONDITIONAL | missing/inconsistent capex | capex/D&A/OCF history | REFUSED | refused/none | T20-R2-FIN-010 |
| `HEAVY_CAPEX_STRUCTURAL` | HEAVY_CAPEX | CONDITIONAL | capex/OCF>=0.70 >=3 years | capex/D&A/OCF history | APPROXIMATE | issued/per status | T20-R2-FIN-009, T20-R2-FR-003 |
| `HEAVY_CAPEX_TEMPORARY` | HEAVY_CAPEX | CONDITIONAL | current/OCF>=1 historical<0.70 | capex/D&A/OCF history | APPROXIMATE | issued/per status | T20-R2-FIN-008 |
| `HEAVY_CAPEX_WARNING` | HEAVY_CAPEX | REFUSAL | HEAVY_CAPEX_WARNING condition defined by normative section/test rows | capex/D&A/OCF history | REFUSED | refused/none | T20-R2-CG-002, T20-R2-FS-004, T20-R2-HARNESS-002 |
| `HISTORICAL_REVOCATION_POLICY` | HISTORICAL | REFUSAL | legacy policy alias under default policy | policy/config | REFUSED | refused/none | T20-R4-N79 |
| `HISTORICAL_VALID` | CONTROL | INFO | HISTORICAL_VALID condition defined by normative section/test rows | test fixture | QUALIFIED | issued/per status | T20-R3-N02 |
| `INDUSTRY_APPROXIMATE` | INDUSTRY | INFO | INDUSTRY_APPROXIMATE condition defined by normative section/test rows | industry/model | QUALIFIED | issued/per status | T20-R2-IND-004, T20-R2-IND-006, T20-R2-IND-007… |
| `INDUSTRY_NOT_APPLICABLE` | INDUSTRY | NOT_APPLICABLE | INDUSTRY_NOT_APPLICABLE condition defined by normative section/test rows | industry/model | NOT_APPLICABLE | refused/none | T20-R2-STATE-011, T20-R2-WARN-011, T20-R2-IND-002… |
| `INDUSTRY_QUALIFIED` | INDUSTRY | INFO | INDUSTRY_QUALIFIED condition defined by normative section/test rows | industry/model | QUALIFIED | issued/per status | T20-R2-IND-001, T20-R2-IND-003, T20-R2-IND-005 |
| `INPUT_HASH_MISMATCH` | INPUT | REFUSAL | signed input hash differs from current input | input hash | REFUSED | refused/none | T20-R2-FQE-007 |
| `KEY_COMPROMISED` | KEY | REFUSAL | key compromised at/before issuance | key registry | REFUSED | refused/none | T20-R3-N17 |
| `KEY_REVOKED` | KEY | REFUSAL | key revoked at issuance/current | key registry | REFUSED | refused/none | T20-R2-FQE-006, T20-R2-FQE-014 |
| `KEY_ROTATED_HISTORICAL_VALID` | KEY | INFO | KEY_ROTATED_HISTORICAL_VALID condition defined by normative section/test rows | key registry | QUALIFIED | issued/per status | T20-R3-N01 |
| `KEY_UNKNOWN` | KEY | REFUSAL | key absent from authenticated registry | key registry | REFUSED | refused/none | T20-R2-FQE-005 |
| `LEGACY_BLOCK` | LEGACY | REFUSAL | LEGACY_BLOCK condition defined by normative section/test rows | legacy payload | REFUSED | refused/none | T20-R2-STATE-007 |
| `LEGACY_UNAUTHENTICATED` | LEGACY | REFUSAL | legacy payload unauthenticated | legacy payload | REFUSED | refused/none | T20-R2-FQE-012, T20-R2-SER-004, T20-R2-MIG-004… |
| `MIGRATION_VALID` | CONTROL | INFO | MIGRATION_VALID condition defined by normative section/test rows | test fixture | QUALIFIED | issued/per status | T20-R2-MIG-002 |
| `MISSING_HISTORY_LIMITED` | MISSING_HISTORY | CONDITIONAL | 3-4 years history | annual history | APPROXIMATE | issued/per status | T20-R2-FIN-020, T20-R2-FR-010 |
| `MISSING_REQUIRED_FIELD` | MISSING_REQUIRED | REFUSAL | required field absent | serialized schema | REFUSED | refused/none | T20-R2-MIG-001, T20-R2-MIG-003 |
| `NEGATIVE_FCF_AMBIGUOUS` | NEGATIVE_FCF | UNCONDITIONAL | <3 years/missing maintenance capex | TTM/annual FCF, capex, history | REFUSED | refused/none | T20-R2-FIN-005 |
| `NEGATIVE_FCF_CAPEX` | NEGATIVE_FCF | CONDITIONAL | capex/OCF>=1 growth separable normalized>0 | TTM/annual FCF, capex, history | APPROXIMATE | issued/per status | T20-R2-FIN-004, T20-R2-FR-001, T20-R2-FR-002 |
| `NEGATIVE_FCF_CYCLICAL` | NEGATIVE_FCF | CONDITIONAL | trough<0 mid-cycle>0 | TTM/annual FCF, capex, history | APPROXIMATE | issued/per status | T20-R2-FIN-003, T20-R2-FR-004, T20-R2-FR-005 |
| `NEGATIVE_FCF_STRUCTURAL` | NEGATIVE_FCF | UNCONDITIONAL | normalized FCF <=0 2 of 3 years/no path | TTM/annual FCF, capex, history | REFUSED | refused/none | T20-R2-FIN-001, T20-R2-CG-001, T20-R2-FS-001… |
| `NEGATIVE_FCF_TEMPORARY` | NEGATIVE_FCF | CONDITIONAL | TTM<0 normalized>0 one-off | TTM/annual FCF, capex, history | APPROXIMATE | issued/per status | T20-R2-FIN-002 |
| `NORMALIZATION_CONCEALMENT` | NORMALIZATION | UNCONDITIONAL | normalization hides issue | SBC/D&A/capex/NWC | REFUSED | refused/none | T20-R2-FIN-019 |
| `NO_PROMOTION` | CONTROL | INFO | NO_PROMOTION condition defined by normative section/test rows | test fixture | QUALIFIED | issued/per status | T20-R2-STATE-008 |
| `PARTIAL_GATE_EXECUTION` | PARTIAL | REFUSAL | PARTIAL_GATE_EXECUTION condition defined by normative section/test rows | serialization | REFUSED | refused/none | T20-R2-STATE-005, T20-R2-STATE-010 |
| `PARTIAL_SERIALIZATION` | PARTIAL | REFUSAL | partial serialization | serialization | REFUSED | refused/none | T20-R3-N10 |
| `PROJECTION_CALIBER_MISMATCH` | PROJECTION | CONDITIONAL | projection/report gap conditional | projection/reported FCF | APPROXIMATE | issued/per status | T20-R2-FIN-011, T20-R2-FR-006, T20-R2-FR-007 |
| `PROJECTION_CALIBER_SEVERE` | PROJECTION | UNCONDITIONAL | severe gap/sign flip | projection/reported FCF | REFUSED | refused/none | T20-R2-FIN-012 |
| `REGISTRY_COMPLETE` | REGISTRY | INFO | registry completeness control | registry snapshot | QUALIFIED | issued/per status | T20-R4-N35 |
| `REGISTRY_CONFLICT` | REGISTRY | REFUSAL | conflicting valid snapshots/broken chain | registry snapshot | REFUSED | refused/none | T20-R4-N26 |
| `REGISTRY_ROLLBACK` | REGISTRY | REFUSAL | snapshot sequence/hash rollback | registry snapshot | REFUSED | refused/none | T20-R3-N16 |
| `REGISTRY_SIGNATURE_INVALID` | REGISTRY | REFUSAL | snapshot signature/authorization invalid | registry snapshot | REFUSED | refused/none | T20-R3-N19 |
| `REPLAY_AFTER_RESTART` | REPLAY | REFUSAL | persistent replay detected after restart | nonce/request store | REFUSED | refused/none | T20-R4-N28 |
| `REPLAY_DETECTED` | REPLAY | REFUSAL | request/nonce already consumed | nonce/request store | REFUSED | refused/none | T20-R2-FQE-009, T20-R3-N03 |
| `REPRO_IDENTICAL` | CONTROL | INFO | REPRO_IDENTICAL condition defined by normative section/test rows | test fixture | QUALIFIED | issued/per status | T20-R2-REPRO-001, T20-R2-REPRO-002, T20-R2-REPRO-003 |
| `REQUEST_MISMATCH` | CONTROL | REFUSAL | REQUEST_MISMATCH condition defined by normative section/test rows | test fixture | REFUSED | refused/none | T20-R3-N04 |
| `REQUIRED_GATE_REFUSAL` | CONTROL | REFUSAL | REQUIRED_GATE_REFUSAL condition defined by normative section/test rows | test fixture | REFUSED | refused/none | T20-R3-N08 |
| `ROOT_KEY_SUBSTITUTION` | ROOT | REFUSAL | root key/manifest substitution | root keys | REFUSED | refused/none | T20-R4-N25 |
| `ROOT_ROTATION_VALID` | ROOT | INFO | ROOT_ROTATION_VALID condition defined by normative section/test rows | root keys | QUALIFIED | issued/per status | T20-R3-N24 |
| `ROOT_THRESHOLD_FAILURE` | ROOT | REFUSAL | <2 independent root signatures | root keys | REFUSED | refused/none | T20-R4-N27 |
| `SERIALIZATION_FAILURE` | SERIALIZATION | REFUSAL | SERIALIZATION_FAILURE condition defined by normative section/test rows | serializer | REFUSED | refused/none | T20-R2-STATE-006 |
| `SHARES_INVALID` | SHARES | REFUSAL | SHARES_INVALID condition defined by normative section/test rows | share count | REFUSED | refused/none | T20-R2-CG-003, T20-R2-FS-005 |
| `SHARE_BASIS_MISMATCH` | SHARE | CONDITIONAL | SHARE_BASIS_MISMATCH condition defined by normative section/test rows | share reconciliation | APPROXIMATE | issued/per status | T20-R2-WARN-006, T20-R2-WARN-007 |
| `STATE_BLOCK` | CONTROL | REFUSAL | STATE_BLOCK condition defined by normative section/test rows | test fixture | REFUSED | refused/none | T20-R2-STATE-001, T20-R2-STATE-002, T20-R2-STATE-013… |
| `SYNTHETIC_DATA` | SYNTHETIC | REFUSAL | SYNTHETIC_DATA condition defined by normative section/test rows | data source | REFUSED | refused/none | T20-R2-WARN-012 |
| `TERMINAL_FCF_NEGATIVE` | TERMINAL | CONDITIONAL | TERMINAL_FCF_NEGATIVE condition defined by normative section/test rows | terminal FCF/TV | APPROXIMATE | issued/per status | T20-R2-WARN-014 |
| `TERMINAL_VALUE_INFLATED` | TERMINAL | CONDITIONAL | TERMINAL_VALUE_INFLATED condition defined by normative section/test rows | terminal FCF/TV | APPROXIMATE | issued/per status | T20-R2-WARN-004, T20-R2-WARN-005, T20-R2-WARN-015 |
| `TRUST_ANCHOR_UNAVAILABLE` | TRUST_ANCHOR | REFUSAL | root/registry unavailable | root manifest | REFUSED | refused/none | T20-R3-N18 |
| `TRUST_ANCHOR_UNKNOWN` | TRUST_ANCHOR | REFUSAL | unknown/substituted root | root manifest | REFUSED | refused/none | T20-R3-N22 |
| `TV_SHARE_HIGH` | TV | INFO | TV_SHARE_HIGH condition defined by normative section/test rows | TV share | QUALIFIED | issued/per status | T20-R2-WARN-003 |
| `UNKNOWN_CODE` | UNKNOWN | REFUSAL | UNKNOWN_CODE condition defined by normative section/test rows | raw code/status | REFUSED | refused/none | T20-R4-N36 |
| `UNKNOWN_ENUM` | UNKNOWN | REFUSAL | UNKNOWN_ENUM condition defined by normative section/test rows | raw code/status | REFUSED | refused/none | T20-R3-N11 |
| `UNKNOWN_GATE_STATUS` | UNKNOWN | REFUSAL | UNKNOWN_GATE_STATUS condition defined by normative section/test rows | raw code/status | REFUSED | refused/none | T20-R2-STATE-014 |
| `UNKNOWN_SEVERITY` | UNKNOWN | REFUSAL | UNKNOWN_SEVERITY condition defined by normative section/test rows | raw code/status | REFUSED | refused/none | T20-R4-N37 |
| `UNKNOWN_WARNING_CODE` | UNKNOWN | REFUSAL | UNKNOWN_WARNING_CODE condition defined by normative section/test rows | raw code/status | REFUSED | refused/none | T20-R2-STATE-003, T20-R2-WARN-001, T20-R2-CG-009 |
| `UNSUPPORTED_MODEL` | UNSUPPORTED | NOT_APPLICABLE | UNSUPPORTED_MODEL condition defined by normative section/test rows | industry/model | NOT_APPLICABLE | refused/none | T20-R2-WARN-010 |
| `WACC_CLAMP_INFO` | WACC_CLAMP | INFO | immaterial WACC clamp | raw/clamped WACC | QUALIFIED | issued/per status | T20-R2-FIN-018, T20-R2-WARN-008 |
| `WACC_CLAMP_MATERIAL` | WACC_CLAMP | CONDITIONAL | material WACC clamp | raw/clamped WACC | APPROXIMATE | issued/per status | T20-R2-FIN-017, T20-R2-WARN-009, T20-R2-CG-005 |
| `WARNING_ESCALATION` | CONTROL | REFUSAL | WARNING_ESCALATION condition defined by normative section/test rows | test fixture | REFUSED | refused/none | T20-R3-N09 |
| `WARN_ALL_COVERAGE` | CONTROL | INFO | warning coverage control | test fixture | QUALIFIED | issued/per status | T20-R4-N40 |


| `GATE_RESULTS_MISMATCH` | GATE | REFUSAL | signed gate-results tuple tampered/missing | signed gate results | REFUSED | refused/none | T20-R4-N46 |
### 2.0 Registry semantics by category/severity

| Classification | Severity | Consumer behavior | Combinations | Precedence |
|---|---|---|---|---|
| BLOCKING | REFUSAL/UNCONDITIONAL | refuse; no qualified value | terminal; cannot be overridden | 1 |
| CONDITIONAL | CONDITIONAL | approximate only; disclose | cannot become qualified | 3 |
| WARNING | WARNING/INFO | display warning; may remain qualified | non-terminal | 4/5 |
| ROUTING | NOT_APPLICABLE | route out; no value | terminal for methodology | 2 |
| CONTROL | INFO | control/success; no block | non-terminal | 6 |

Every registry row inherits this semantics from its category/severity. Unknown
category/severity/classification fails closed. Escalation is one-way: a later
PASS cannot erase a prior BLOCKING/CONDITIONAL code.

| `CALIBRATION_ROLLBACK` | CALIBRATION | REFUSAL | calibration artifact rollback/superseded mismatch | calibration artifact | REFUSED | refused/none | T20-R4-N47 |
Warning aggregation is deterministic: collect all warning codes, deduplicate by
immutable code, sort lexicographically, and never drop a warning. Any BLOCKING
code wins over CONDITIONAL/WARNING/INFO; any CONDITIONAL code prevents
QUALIFIED. A later PASS cannot erase a prior code.

| `HISTORICAL_POLICY_DISABLED` | HISTORICAL | REFUSAL | policy false and revocation after issuance | policy/config | REFUSED | refused/none | T20-R4-N38 |
| `HISTORICAL_POLICY_ENABLED` | HISTORICAL | INFO | policy true, non-expired, issued before revocation | policy/config | QUALIFIED | issued/per status | T20-R4-N48 |
| `HISTORICAL_POLICY_MISSING` | HISTORICAL | REFUSAL | policy configuration absent | policy/config | REFUSED | refused/none | T20-R4-N72 |
| `HISTORICAL_SIGNAL_CONFLICT` | HISTORICAL | REFUSAL | historical/current signals conflict | policy/config | REFUSED | refused/none | T20-R4-N73 |
| `REVOCATION_BEFORE_ISSUANCE` | HISTORICAL | REFUSAL | revocation before issuance | registry | REFUSED | refused/none | T20-R4-N74 |
| `REVOCATION_AFTER_ISSUANCE` | HISTORICAL | REFUSAL | revocation after issuance default | registry | REFUSED | refused/none | T20-R4-N77 |
| `COMPROMISE_BEFORE_VERIFICATION` | HISTORICAL | REFUSAL | compromise before verification | registry | REFUSED | refused/none | T20-R4-N75 |
| `COMPROMISE_BEFORE_ISSUANCE` | HISTORICAL | REFUSAL | compromise before issuance | registry | REFUSED | refused/none | T20-R4-N76 |
| `REGISTRY_QUARANTINE` | REGISTRY | REFUSAL | conflicting snapshots quarantined | registry | REFUSED | refused/none | T20-R4-N49 |
| `REGISTRY_RESOLUTION_VALID` | REGISTRY | INFO | valid root-signed resolution | registry | QUALIFIED | issued/per status | T20-R4-N50 |
| `REGISTRY_RESOLUTION_INVALID` | REGISTRY | REFUSAL | invalid resolution signatures | registry | REFUSED | refused/none | T20-R4-N51 |
| `REGISTRY_RESOLUTION_REPLAY` | REGISTRY | REFUSAL | replayed resolution | registry | REFUSED | refused/none | T20-R4-N52 |
| `REGISTRY_RESOLUTION_STALE` | REGISTRY | REFUSAL | stale resolution sequence | registry | REFUSED | refused/none | T20-R4-N53 |
| `REGISTRY_CONFLICT_UNRESOLVED` | REGISTRY | REFUSAL | conflict unresolved after restart | registry | REFUSED | refused/none | T20-R4-N54 |
| `ROOT_DUPLICATE_SIGNER` | ROOT | REFUSAL | duplicate signer identity | root | REFUSED | refused/none | T20-R4-N55/N78 |
| `WARNING_SET_INCOMPLETE` | WARNING | REFUSAL | expected warning omitted | warning set | REFUSED | refused/none | T20-R4-N56 |
| `WARNING_SET_EXTRA` | WARNING | REFUSAL | unexpected warning | warning set | REFUSED | refused/none | T20-R4-N57 |
| `WARNING_SET_ORDER` | WARNING | REFUSAL | warning order noncanonical | warning set | REFUSED | refused/none | T20-R4-N58 |
| `WARNING_SET_DUPLICATE` | WARNING | REFUSAL | duplicate warning event | warning set | REFUSED | refused/none | T20-R4-N59 |
| `WARNING_SET_UNKNOWN` | WARNING | REFUSAL | unknown warning code | warning set | REFUSED | refused/none | T20-R4-N60 |
| `WARNING_SET_VALID` | WARNING | INFO | observed equals expected | warning set | QUALIFIED | issued/per status | T20-R4-N61 |
| `CONTEXT_DOMAIN_VALID` | CANONICALIZATION | INFO | context domain signature valid | canonical bytes | QUALIFIED | issued/per status | T20-R4-N62 |
| `REGISTRY_DOMAIN_VALID` | CANONICALIZATION | INFO | registry domain signature valid | canonical bytes | QUALIFIED | issued/per status | T20-R4-N63 |
| `CROSS_DOMAIN_REJECTED` | CANONICALIZATION | REFUSAL | domain interchanged | canonical bytes | REFUSED | refused/none | T20-R4-N64 |
| `ROOT_TRANSITION_VALID` | ROOT | INFO | valid old+new transition | root | QUALIFIED | issued/per status | T20-R4-N65 |
| `ROOT_RECOVERY_VALID` | ROOT | INFO | valid recovery transition | root | QUALIFIED | issued/per status | T20-R4-N66 |
| `ROOT_COMPROMISE_EMERGENCY` | ROOT | REFUSAL | emergency revocation/compromise | root | REFUSED | refused/none | T20-R4-N67 |
| `ROOT_THRESHOLD_INVALID` | ROOT | REFUSAL | threshold not satisfied | root | REFUSED | refused/none | T20-R4-N68 |
| `ROOT_TRANSITION_REPLAY` | ROOT | REFUSAL | replayed root transition | root | REFUSED | refused/none | T20-R4-N69 |
| `ROOT_TRANSITION_EXPIRED` | ROOT | REFUSAL | expired root transition | root | REFUSED | refused/none | T20-R4-N70 |
| `ROOT_TRANSITION_CONFLICT` | ROOT | REFUSAL | conflicting root transitions | root | REFUSED | refused/none | T20-R4-N71 |
| `CODE_STATUS_INVARIANT` | CONTROL | INFO | invariant category/control descriptor | registry | NOT_APPLICABLE | n/a | T20-R4-N131 |
| `ROOT_SCHEMA_UNKNOWN_FIELD` | ROOT | REFUSAL | unknown root schema field | root schema | REFUSED | refused/none | T20-R4-N81 |
| `ROOT_SCHEMA_MISSING_FIELD` | ROOT | REFUSAL | missing required root field | root schema | REFUSED | refused/none | T20-R4-N82 |
| `ROOT_SCHEMA_WRONG_TYPE` | ROOT | REFUSAL | wrong root field type | root schema | REFUSED | refused/none | T20-R4-N83 |
| `ROOT_SIGNATURE_INVALID` | ROOT | REFUSAL | invalid root signature | root schema | REFUSED | refused/none | T20-R4-N84 |
| `ROOT_SCHEMA_EXPIRED` | ROOT | REFUSAL | expired/replayed root payload | root schema | REFUSED | refused/none | T20-R4-N85 |
| `REGISTRY_THIRD_CONFLICT_BEFORE_AUTH` | REGISTRY | REFUSAL | third conflict before authorization | registry | REFUSED | refused/none | T20-R4-N86 |
| `REGISTRY_THIRD_CONFLICT_AFTER_AUTH` | REGISTRY | REFUSAL | third conflict after authorization before commit | registry | REFUSED | refused/none | T20-R4-N87 |
| `REGISTRY_THIRD_CONFLICT_COMMIT_RACE` | REGISTRY | REFUSAL | third conflict simultaneous with commit | registry | REFUSED | refused/none | T20-R4-N88 |
| `WARNING_SET_N35_EXACT` | WARNING | INFO | N35 expected/observed exact set | warning set | QUALIFIED | issued/per status | T20-R4-N89 |
| `WARNING_SET_N40_EXACT` | WARNING | INFO | N40 expected/observed exact set | warning set | QUALIFIED | issued/per status | T20-R4-N90 |
| `COMPONENT_STATUS_VALID` | EV | INFO | allowed ComponentResult enum | EV result | QUALIFIED | issued/per status | T20-R4-N91 |
| `COMPONENT_STATUS_UNKNOWN` | EV | REFUSAL | unknown ComponentResult enum | EV result | REFUSED | refused/none | T20-R4-N92 |
| `INVARIANT_PASS` | INVARIANT | INFO | all row invariants pass | registry | QUALIFIED | issued/per status | T20-R4-N93 |
| `INVARIANT_FAILURE` | INVARIANT | REFUSAL | one or more invariant failures | registry | REFUSED | refused/none | T20-R4-N94/N95 |
| `INVARIANT_UNKNOWN` | INVARIANT | REFUSAL | unknown invariant code | registry | REFUSED | refused/none | T20-R4-N96 |
| `INVARIANT_MISSING` | INVARIANT | REFUSAL | missing invariant result | registry | REFUSED | refused/none | T20-R4-N97 |
| `INVARIANT_CONTRADICTION` | INVARIANT | REFUSAL | contradictory invariant outcomes | registry | REFUSED | refused/none | T20-R4-N98 |
| `ROOT_DUPLICATE_KEY` | ROOT | REFUSAL | duplicate JSON key in root payload | root schema | REFUSED | refused/none | T20-R4-N99 |
| `ROOT_INVALID_ENCODING` | ROOT | REFUSAL | invalid UTF-8/Unicode encoding | root schema | REFUSED | refused/none | T20-R4-N100 |
| `ROOT_INVALID_TIMESTAMP` | ROOT | INFO | legacy aggregate invalid timestamp (deprecated) | root schema | NOT_APPLICABLE | n/a | T20-R4-N101 |
| `ROOT_SEQUENCE_ROLLBACK` | ROOT | REFUSAL | root sequence rollback | root schema | REFUSED | refused/none | T20-R4-N102 |
| `REGISTRY_RACE_CRASH` | REGISTRY | REFUSAL | third conflict followed by crash | registry | REFUSED | refused/none | T20-R4-N103 |
| `REGISTRY_RACE_RESTART` | REGISTRY | REFUSAL | restart after quarantine | registry | REFUSED | refused/none | T20-R4-N104 |
| `REGISTRY_RACE_DUPLICATE_DELIVERY` | REGISTRY | REFUSAL | duplicate third snapshot delivery | registry | REFUSED | refused/none | T20-R4-N105 |
| `REGISTRY_RACE_REORDER` | REGISTRY | REFUSAL | reordered snapshot delivery | registry | REFUSED | refused/none | T20-R4-N106 |
| `REGISTRY_RACE_STALE_AUTH` | REGISTRY | REFUSAL | stale authorization commit attempt | registry | REFUSED | refused/none | T20-R4-N107 |
| `WARNING_SET_EXACT_MATCH` | WARNING | INFO | expected and observed sets exactly match | warning set | QUALIFIED | issued/per status | T20-R4-N108 |
| `WARNING_SET_MULTI_CODE` | WARNING | REFUSAL | one event maps to multiple codes | warning set | REFUSED | refused/none | T20-R4-N109 |
| `WARNING_SET_MULTI_EVENT` | WARNING | REFUSAL | multiple events map to one code | warning set | REFUSED | refused/none | T20-R4-N110 |
| `WARNING_SET_CONFLICTING_PAYLOAD` | WARNING | REFUSAL | duplicate identity conflicting payload | warning set | REFUSED | refused/none | T20-R4-N111 |
| `COMPONENT_STATUS_NULL` | EV | REFUSAL | null ComponentResult status | EV result | REFUSED | refused/none | T20-R4-N112 |
| `COMPONENT_STATUS_CROSS_FIELD` | EV | REFUSAL | cross-field inconsistent ComponentResult | EV result | REFUSED | refused/none | T20-R4-N113 |
| `ED25519_VALID` | CRYPTO | INFO | RFC 8032 Ed25519 valid signature | signature | QUALIFIED | issued/per status | T20-R4-N114 |
| `ED25519_INVALID` | CRYPTO | REFUSAL | wrong message/context/key/version/length | signature | REFUSED | refused/none | T20-R4-N115 |
| `CONTEXT_REPLAY` | CRYPTO | REFUSAL | cross-operation context replay | signature | REFUSED | refused/none | T20-R4-N116 |
| `CONTEXT_UNKNOWN` | CRYPTO | REFUSAL | unknown operation context | signature | REFUSED | refused/none | T20-R4-N117 |
| `BASE64URL_INVALID` | CRYPTO | REFUSAL | noncanonical/invalid Base64url | signature | REFUSED | refused/none | T20-R4-N118 |
| `SIGNATURE_DUPLICATE_SIGNER` | CRYPTO | REFUSAL | duplicate signer identity | signature | REFUSED | refused/none | T20-R4-N119 |
| `SIGNATURE_SCHEMA_INVALID` | CRYPTO | REFUSAL | missing/unknown/null/wrong-alg Signature | signature | REFUSED | refused/none | T20-R4-N120 |
| `ROOT_ERROR_PRECEDENCE` | ROOT | REFUSAL | multi-error root payload | root schema | REFUSED | refused/none | T20-R4-N121 |
| `CAS_STALE_CONCURRENT` | REGISTRY | REFUSAL | stale CAS or concurrent authorization | registry | REFUSED | refused/none | T20-R4-N122 |
| `CAS_REPLAY` | REGISTRY | REFUSAL | replay committed/refused transition | registry | REFUSED | refused/none | T20-R4-N123 |
| `CAS_STORE_PARTIAL` | REGISTRY | REFUSAL | replay/quarantine store unavailable or partial persistence | registry | REFUSED | refused/none | T20-R4-N124 |
| `WARNING_EXAMPLE_EXACT` | WARNING | INFO | exact expected/observed warning sets | warning set | QUALIFIED | issued/per status | T20-R4-N125 |
| `WARNING_EXAMPLE_INVALID` | WARNING | REFUSAL | malformed/conflicting warning example | warning set | REFUSED | refused/none | T20-R4-N126 |
| `COMPONENT_STATUS_CROSS_SECTION` | EV | INFO | ComponentResult cross-section consistency | EV result | QUALIFIED | issued/per status | T20-R4-N127 |
| `INVARIANT_PASS_SINGLE` | INVARIANT | INFO | single authoritative invariant pass indicator | registry | QUALIFIED | issued/per status | T20-R4-N128 |
| `WARNING_ORDER_PRESENTATION` | WARNING | INFO | presentation-order reorder normalizes | warning set | QUALIFIED | issued/per status | T20-R4-N129 |
| `WARNING_ORDER_AUTHENTICATED` | WARNING | REFUSAL | authenticated sequence order changed | warning set | REFUSED | refused/none | T20-R4-N130 |
| `ROOT_TS_MISSING` | ROOT | REFUSAL | timestamp missing | root schema | REFUSED | refused/none | T20-R4-N134 |
| `ROOT_TS_NULL` | ROOT | REFUSAL | timestamp explicit null | root schema | REFUSED | refused/none | T20-R4-N135 |
| `ROOT_TS_TYPE` | ROOT | REFUSAL | timestamp wrong JSON type | root schema | REFUSED | refused/none | T20-R4-N136 |
| `ROOT_TS_LEXICAL` | ROOT | REFUSAL | timestamp invalid lexical form | root schema | REFUSED | refused/none | T20-R4-N137 |
| `ROOT_TS_CALENDAR` | ROOT | REFUSAL | timestamp invalid calendar date | root schema | REFUSED | refused/none | T20-R4-N138 |
| `ROOT_TS_TIMEZONE` | ROOT | REFUSAL | timestamp invalid timezone | root schema | REFUSED | refused/none | T20-R4-N139 |
| `ROOT_TS_NONCANONICAL` | ROOT | REFUSAL | timestamp noncanonical but parseable | root schema | REFUSED | refused/none | T20-R4-N140 |
| `SIGNATURE_CONFLICT` | CRYPTO | REFUSAL | same signer/key conflicting signatures | signature | REFUSED | refused/none | T20-R4-N141 |
| `SIGNATURE_CONTEXT_CONFLICT` | CRYPTO | REFUSAL | conflicting operation contexts | signature | REFUSED | refused/none | T20-R4-N142 |
| `SIGNATURE_STATE_CONFLICT` | CRYPTO | REFUSAL | conflicting state versions | signature | REFUSED | refused/none | T20-R4-N143 |
| `SIGNATURE_MALFORMED_MIX` | CRYPTO | REFUSAL | malformed entry mixed with valid | signature | REFUSED | refused/none | T20-R4-N144 |
| `CAS_JOURNAL_CORRUPT` | REGISTRY | REFUSAL | corrupt journal record | registry | REFUSED | refused/none | T20-R4-N145 |
| `CAS_JOURNAL_INCOMPLETE` | REGISTRY | REFUSAL | incomplete journal record | registry | REFUSED | refused/none | T20-R4-N146 |
| `CAS_RECOVERY_INTERRUPTED` | REGISTRY | REFUSAL | recovery interrupted/repeated | registry | REFUSED | refused/none | T20-R4-N147 |
| `APP_ENVELOPE_VALID` | CRYPTO | INFO | valid application envelope vector | signature | QUALIFIED | issued/per status | T20-R4-N148/N149 |
| `APP_ENVELOPE_CONTEXT` | CRYPTO | REFUSAL | modified context envelope | signature | REFUSED | refused/none | T20-R4-N150 |
| `APP_ENVELOPE_STATE` | CRYPTO | REFUSAL | modified state version envelope | signature | REFUSED | refused/none | T20-R4-N151 |
| `APP_ENVELOPE_PAYLOAD` | CRYPTO | REFUSAL | modified payload digest envelope | signature | REFUSED | refused/none | T20-R4-N152 |
| `APP_ENVELOPE_OP` | CRYPTO | REFUSAL | modified operation id envelope | signature | REFUSED | refused/none | T20-R4-N153 |
| `APP_ENVELOPE_DOMAIN` | CRYPTO | REFUSAL | modified domain envelope | signature | REFUSED | refused/none | T20-R4-N154 |
| `APP_ENVELOPE_NONCANONICAL` | CRYPTO | REFUSAL | noncanonical envelope serialization | signature | REFUSED | refused/none | T20-R4-N155 |
| `ROOT_PRECEDENCE_MATRIX` | ROOT | INFO | exhaustive precedence pair matrix | root schema | QUALIFIED | issued/per status | T20-R4-N156 |
| `CAS_UNCOMMITTED` | REGISTRY | REFUSAL | CAS uncommitted, no prior commitment | registry | REFUSED | refused/none | T20-R4-N157 |
| `CAS_COMMITTED_SAME` | REGISTRY | INFO | CAS committed same tx/identity | registry | QUALIFIED | issued/per status | T20-R4-N158 |
| `CAS_COMMITTED_DIFFERENT_TX` | REGISTRY | REFUSAL | CAS committed by different tx | registry | REFUSED | refused/none | T20-R4-N159 |
| `CAS_REPLAY_OLD` | REGISTRY | REFUSAL | old tx replay or identity collision | registry | REFUSED | refused/none | T20-R4-N160 |
| `CAS_VERSION_MISMATCH` | REGISTRY | REFUSAL | CAS version mismatch, no commitment evidence | registry | REFUSED | refused/none | T20-R4-N161 |
| `CAS_VERSION_EXHAUSTED` | REGISTRY | REFUSAL | uint64 version exhausted | registry | REFUSED | refused/none | T20-R4-N162 |
| `CAS_UNAVAILABLE` | REGISTRY | REFUSAL | CAS store unavailable | registry | REFUSED | refused/none | T20-R4-N163 |
| `CAS_CORRUPT` | REGISTRY | REFUSAL | CAS cell corrupt/contradictory | registry | REFUSED | refused/none | T20-R4-N164 |
| `CAS_READ_AFTER_WRITE_MISMATCH` | REGISTRY | REFUSAL | CAS read-after-write disagreement | registry | REFUSED | refused/none | T20-R4-N165 |
| `CANONICAL_LIMIT_EXCEEDED` | CANONICAL | REFUSAL | canonical input limit exceeded | canonical | REFUSED | refused/none | T20-R4-N166 |
| `CANONICAL_INVALID_UNICODE` | CANONICAL | REFUSAL | invalid/unpaired surrogate or UTF-8 | canonical | REFUSED | refused/none | T20-R4-N167 |
| `CANONICAL_DUPLICATE_KEY` | CANONICAL | REFUSAL | duplicate or normalization-colliding key | canonical | REFUSED | refused/none | T20-R4-N168 |
| `CANONICAL_INVALID_INTEGER` | CANONICAL | REFUSAL | invalid integer grammar/range | canonical | REFUSED | refused/none | T20-R4-N173 |
| `COMMITTED_RESULT_INVALID` | RESULT | REFUSAL | invalid committed-result schema/digest | result | REFUSED | refused/none | T20-R4-N169 |
| `IDENTITY_LEDGER_INCOMPLETE` | LEDGER | REFUSAL | ledger history incomplete after restore | ledger | REFUSED | refused/none | T20-R4-N170 |
| `IDENTITY_LEDGER_ROLLBACK` | LEDGER | REFUSAL | ledger epoch/watermark rollback | ledger | REFUSED | refused/none | T20-R4-N171 |
| `TXID_REPLAY_DETECTED` | LEDGER | REFUSAL | tx_id replay after retention/restore | ledger | REFUSED | refused/none | T20-R4-N172 |
### 2.1 Mechanical completeness rule

- Every code in the test matrix MUST exist in this registry.
- Every registry code MUST have at least one test or an explicit coverage
  rationale; the coverage tests `T20-R4-N39/N40` enforce this.
- No test may use a code absent from the registry.
- Unknown code/severity/status → `UNKNOWN_CODE`/`UNKNOWN_SEVERITY`; final
  `REFUSED`; no FQE issuance.

## 3. P0-02 — Exact Canonical JSON V1

### 3.1 Byte-level rules

`t20-canonical-json-v1` is the only canonicalization version for FQE, context,
and registry signatures. The canonical bytes are produced by:

1. **Encoding:** UTF-8 without BOM.
2. **Unicode:** NFC normalization; no unpaired surrogates.
3. **Objects:** keys sorted lexicographically by UTF-8 byte sequence; duplicate
   keys are rejected; keys must be strings; no implicit keys.
4. **Arrays:** order preserved; no sorting.
5. **Missing vs null:** missing optional fields are omitted; required fields must
   be present; explicit null is emitted as `null`.
6. **Booleans/null:** lowercase `true`/`false`; `null`.
7. **Integers:** base-10, no leading zeros, no `+`, no exponent; `-0` normalized
   to `0`.
8. **Decimals:** schema-declared scale; sign, digits, decimal point, exactly
   `scale` fractional digits; no exponent; no binary floats; `-0` normalized to
   `0`; values quantized ROUND_HALF_EVEN; overflow/underflow rejected.
9. **Strings:** RFC 8259 escaping; mandatory escapes only; non-ASCII emitted as
   UTF-8, not `\u`; control characters escaped with lowercase hex; `/` not
   escaped.
10. **Timestamps:** `YYYY-MM-DDTHH:MM:SS.ffffffZ`, exactly 6 fractional digits,
    UTC; no offsets; no leap seconds.
11. **Enums:** exact lowercase string values from the closed enum; no aliases.
12. **Unsupported types:** rejected (`CANONICALIZATION_UNSUPPORTED_TYPE`).
13. **Precision/range:** decimal max 38 significant digits; schema scale; values
    outside range rejected.
14. **Gate-results binding:** `FinalQualificationPayload` includes the full canonical `gate_results` tuple; `gate_results_digest` is supplementary. Tampering/missing gate results → `GATE_RESULTS_MISMATCH`; fail closed.
14. **Canonical output:** the UTF-8 byte sequence of the canonical JSON.
15. **Digest:** `SHA-256(canonical_bytes)`.
16. **Signature input:** `UTF8(domain) || 0x00 || UTF8(version) || 0x00 ||
    canonical_bytes`; domains: `uve:fqe:v4`, `uve:context:v4`,
    `uve:registry:v4`; no cross-domain reuse.
17. **Signature:** Ed25519 over the signature input; verifier reconstructs the
    canonical bytes and domain and verifies exactly.
18. **Version negotiation:** only exact supported versions; no downgrade;
    unsupported → `CANONICALIZATION_VERSION_UNSUPPORTED`; cross-version only with
    exact supported version; migration requires re-issuance.
19. **Alternate encoding rejection:** noncanonical numbers, escapes, duplicate
    keys, key order, Unicode normalization, timestamp offsets, or float forms are
    rejected (`CANONICALIZATION_NONCANONICAL`).

### 3.2 Conformance vectors

| Vector | Logical input | Canonical bytes | SHA256 / expected | Notes |
|---|---|---|---|---|
| V1 | `{"a":1,"b":"x"}` | `{"a":1,"b":"x"}` | `ecf9e98ec0641e23113ff3ce8bdc78d0ddd249886517fd4a7f68cc83d4e65667` | simple/key order |
| V2 | `{"amount":"123.4500","currency":"USD","timestamp":"2026-11-24T00:00:00.000000Z"}` | `{"amount":"123.4500","currency":"USD","timestamp":"2026-11-24T00:00:00.000000Z"}` | `d07ccfe7df5996bf2760d68308c0f4f3a578708568af5e0148b30072390fce6d` | decimal/timestamp |
| V3 | `{"a":null,"b":true,"c":[1,2],"d":"é"}` | `{"a":null,"b":true,"c":[1,2],"d":"é"}` | `ff73e868a18e15c53a997716ac37f8ce0eeae69f661d62a7f11eb5c0f806e082` | null/bool/array/unicode |
| V4 | `{"x":"0.00","y":"-1.250000"}` | `{"x":"0.00","y":"-1.250000"}` | `87ce6748c3706627562a421316f162850c8c0c4a58d6495af083a181c909b892` | decimal/negative zero |
| V5 | domain-separated FQE signature input over V1 | `uve:fqe:v4\\x00t20-canonical-json-v1\\x00` + V1 bytes | `3ba1927cad879261ec5d501fbfef59ff6e32c5658cb175266a6b2ccb0169eece` | domain separation |
| V6 | noncanonical key order/float/duplicate key | rejected | `CANONICALIZATION_NONCANONICAL` | alternate encoding rejection |
| V7 | `{"d":"e\u0301"}` | `{"d":"é"}` | `4b2d55d5a0a36402b38db7533df8daf769ead80bfaecae501b88df1493dfd3ec` | NFC normalization |
| V8 | `{"b":"x","a":1}` | `{"a":1,"b":"x"}` | `ecf9e98ec0641e23113ff3ce8bdc78d0ddd249886517fd4a7f68cc83d4e65667` | key ordering |
| V9 | `{"a":null}` vs `{}` | `{"a":null}` | `d091f9c83c091f79652fe8786375b3fe4ce0861a56f5bfbafedbe431877ff0e8` | null vs missing distinct |
| V10 | `{"x":"1.2"}` scale 2 | `{"x":"1.20"}` | `dee0c927976e7b47f134b949b857806d15c1959983d6b9820d2d998899920193` | decimal scale |
| V11 | `{"x":"-0.00"}` | `{"x":"0.00"}` | `8a851cd340b6960d328bb5d4a27e6882edc4259125bd8c0c023a27a19ba3344b` | negative zero normalized |
| V12 | `{"x":"1e2"}` | rejected | `CANONICALIZATION_NONCANONICAL` | exponent prohibited |
| V13 | `{"a":1,"a":2}` | rejected | `CANONICALIZATION_NONCANONICAL` | duplicate keys |
| V14 | `{"t":"2026-11-24T01:00:00+01:00"}` | `{"t":"2026-11-24T00:00:00.000000Z"}` | `30ec671d6ebfc0d67ff0f2e818cf76f2680b4f8292eb3ffb1fc8da860d031882` | UTC normalization |
| V15 | whitespace/key-order alternate | rejected | `CANONICALIZATION_NONCANONICAL` | alternate encoding |
| V16 | 39-digit decimal | rejected | `CANONICALIZATION_UNSUPPORTED_PRECISION` | precision limit |


## 4. P0-03 — Root trust and registry lifecycle

### 4.1 Root trust anchor

- `RootKeySet`: three Ed25519 root keys (`root_key_id` immutable), threshold
  2-of-3; private keys in offline HSMs; public keys in
  `TrustAnchorManifest`.
- `TrustAnchorManifest`: `manifest_version`, `threshold=2`, root public keys,
  `manifest_hash`; signed by 2-of-3 root keys over the registry domain; pinned
  out-of-band in the verifier release.
- Root initialization: offline ceremony; two independent root-key signatures over
  the manifest; public manifest hash pinned; no network bootstrap.
- Root replacement: `RootTransition` signed by 2-of-3 old root keys **and**
  2-of-3 new root keys; new manifest version; verifier accepts only the highest
  signed transition.
- Root recovery/compromise: emergency `RootTransition` signed by 2-of-3 surviving
  root keys plus project-owner authorization; if fewer than two surviving keys,
  out-of-band recovery is required; compromised root keys are revoked in the
  manifest.
- Root-key substitution: verifier checks pinned manifest hash/root key IDs;
  unknown/substituted root → `ROOT_KEY_SUBSTITUTION`; fail closed.
- Threshold failure: fewer than 2 valid independent root signatures →
  `ROOT_THRESHOLD_FAILURE`; fail closed.

### 4.1.1 RootAuthorization schema

```python
@dataclass(frozen=True)
class RootAuthorization:
    root_key_ids: Tuple[str, str]      # two distinct signer IDs
    update_key_ids: Tuple[str, ...]
    sequence_start: int
    sequence_end: int
    not_before: datetime
    not_after: datetime
    manifest_hash: str
    domain: str                        # uve:registry:v4
    signatures: Tuple[bytes, bytes]    # two independent Ed25519 signatures
```

Verification MUST reject duplicate signer IDs, fewer than two valid signatures,
unknown root keys, wrong domain/manifest hash, or out-of-range sequence.

### 4.2 Registry update keys and snapshots

- `RegistryUpdateAuthorization`: root-signed payload with update key IDs,
  sequence range, `not_before`/`not_after`, manifest hash; signed by 2-of-3 root
  keys.
- Registry update keys: 2-of-3 Ed25519; authorized only for registry snapshots.
- `RegistrySnapshot`: `schema_version`, `registry_version`, `sequence`,
  `previous_snapshot_hash`, `issued_at`, `expires_at`,
  `root_authorization_hash`, `update_key_ids`, `key_records`,
  `builder_records`, `snapshot_signature` (2-of-3 update keys).
- Snapshot verification: root authorization, update-key threshold, canonical
  snapshot bytes/domain, sequence strictly greater, previous hash match,
  registry version not older, expiry, schema; failure →
  `REGISTRY_SNAPSHOT_INVALID`/`REGISTRY_ROLLBACK`/`REGISTRY_DOWNGRADE`.
- Concurrent/conflicting snapshots: two valid snapshots with same sequence and
  different hash, or different sequences with broken previous-hash chain, are
  `REGISTRY_CONFLICT`; no last-write-wins; workers fail closed until root/owner
  resolution. No local preference.
- Snapshot expiry/historical verification: historical signatures verify against
  the snapshot referenced at issuance; archived signed snapshots may be used
  after expiry for historical verification only; current authorization requires
  a current non-expired snapshot.
- Worker consistency: shared signed registry; no unsigned/local registry; worker
  sequence mismatch/unknown/corrupt → `REGISTRY_UNAVAILABLE`/`REGISTRY_CONFLICT`;
  fail closed.

### 4.3 Key lifecycle and historical/current authorization

`KeyStatus`: `PENDING`, `ACTIVE`, `ROTATED`, `REVOKED`, `COMPROMISED`.

- `ACTIVE`: current and historical valid.
- `ROTATED`: historical valid; current not authorized.
- `REVOKED`: historical valid only if issued before `revoked_at` and not
  compromised; current not authorized.
- `COMPROMISED`: signatures at/after `compromised_at` invalid; earlier signatures
  historical-only and flagged; current never authorized.
- Historical verification uses the signed snapshot at issuance and the key
  status/times; current authorization uses the latest accepted snapshot.
- Concurrent issuance/revocation: the snapshot sequence at issuance determines
  historical validity; if the race cannot be resolved deterministically →
  `CONCURRENT_ISSUANCE_REVOCATION`; fail closed.

### 4.4 Root/registry transition outcomes

| Event | Deterministic outcome | Code | Test |
|---|---|---|---|
| Valid 2-of-3 independent root signatures | accept manifest/transition | `ROOT_ROTATION_VALID` | N24 |
| One root signature | reject | `ROOT_THRESHOLD_FAILURE` | N27 |
| Duplicate signer identity | reject | `ROOT_THRESHOLD_FAILURE` | N27 |
| Root-key/manifest substitution | reject | `ROOT_KEY_SUBSTITUTION` | N25 |
| Conflicting valid snapshots | reject until resolution | `REGISTRY_CONFLICT` | N26 |
| Stale/expired snapshot | reject | `REGISTRY_ROLLBACK` | N16 |
| Process restart + replay | reject | `REPLAY_AFTER_RESTART` | N28 |
| Revoked after issuance, verified later | historical valid; current not authorized | `HISTORICAL_VALID`/`KEY_REVOKED` | N02/N38 |
| Compromised key | invalid at/after compromise | `KEY_COMPROMISED` | N17 |
| Concurrent issuance/revocation ambiguity | reject | `CONCURRENT_ISSUANCE_REVOCATION` | N33 |
| Unavailable trust anchor | reject | `TRUST_ANCHOR_UNAVAILABLE` | N18 |
| Corrupt snapshot signature | reject | `REGISTRY_SIGNATURE_INVALID` | N19 |

### 4.4 Root/registry tests

New tests `T20-R4-N25..N28`, `N41..N44` cover root-key substitution, conflicting
snapshots, threshold failure, cross-process replay after restart, concurrent
issuance/revocation, and registry unavailability.

## 5. P0-04 — Enterprise Value verifier

### 5.1 Closed enums and types

```python
class ComponentName(str, Enum):
    CASH = "cash"
    RESTRICTED_CASH = "restricted_cash"
    SHORT_TERM_DEBT = "short_term_debt"
    LONG_TERM_DEBT = "long_term_debt"
    CURRENT_MATURITIES = "current_maturities"
    PREFERRED_EQUITY = "preferred_equity"
    MINORITY_INTEREST = "minority_interest"
    LEASE_LIABILITIES = "lease_liabilities"
    PENSION_OBLIGATIONS = "pension_obligations"
    OTHER_MATERIAL_CLAIMS = "other_material_claims"
    NON_OPERATING_ASSETS = "non_operating_assets"


class ComponentState(str, Enum):
    VERIFIED_VALUE = "verified_value"
    VERIFIED_ZERO = "verified_zero"
    NOT_APPLICABLE_WITH_EVIDENCE = "not_applicable_with_evidence"
    MISSING = "missing"
    STALE = "stale"
    CONFLICTING = "conflicting"
    UNVERIFIED = "unverified"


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


@dataclass(frozen=True)
class ComponentEvidence:
    name: ComponentName
    state: ComponentState
    amount: Optional[str]          # canonical decimal string, major units
    currency: str                  # ISO-4217
    unit: str                      # "major" or "minor"
    source: str
    source_timestamp: datetime
    statement_cutoff: datetime
    evidence_id: str
    materiality: str               # "material" / "immaterial"
    fx_rate: Optional[str]         # target currency per component currency
    fx_source: Optional[str]
    fx_timestamp: Optional[datetime]
    double_count_flag: bool


@dataclass(frozen=True)
class EnterpriseValueEvidence:
    target_ev: Optional[str]
    target_ev_currency: str
    target_ev_source: str
    target_ev_basis: TargetEvBasis
    target_ev_timestamp: datetime
    statement_cutoff: datetime
    market_cap_or_source_ev: Optional[str]
    components: Tuple[ComponentEvidence, ...]
    fx_provenance: Tuple[str, ...]
    double_count_flags: Tuple[str, ...]
    bridge_version: str


@dataclass(frozen=True)
class EnterpriseValueRequest:
    ticker: str
    valuation_cutoff: datetime
    expected_currency: str
    target_ev_basis: TargetEvBasis
    evidence_context_hash: str
    registry_snapshot_hash: str


@dataclass(frozen=True)
class ComponentResult:
    name: ComponentName
    state: ComponentState
    normalized_amount: Optional[str]
    status: str
    codes: Tuple[str, ...]


@dataclass(frozen=True)
class EnterpriseValueVerification:
    status: str
    target_ev_basis: TargetEvBasis
    source_ev: Optional[str]
    recomputed_ev: Optional[str]
    difference: Optional[str]
    tolerance: Optional[str]
    component_results: Tuple[ComponentResult, ...]
    blocking_codes: Tuple[str, ...]
    warnings: Tuple[str, ...]
    enterprise_only: bool
    per_share_eligible: bool
    value_nullability: str
```

### 5.2 Component rules

| Component | Required? | Permitted states | Value/nullability |
|---|---|---|---|
| Cash | yes | VERIFIED_VALUE, VERIFIED_ZERO | value; null only for failure |
| Restricted cash | conditional | VERIFIED_VALUE/ZERO, NOT_APPLICABLE_WITH_EVIDENCE | value/null with evidence |
| Short/long debt, current maturities | yes | VERIFIED_VALUE, VERIFIED_ZERO | value; null only for failure |
| Preferred, minority | conditional | VERIFIED_VALUE/ZERO, NOT_APPLICABLE_WITH_EVIDENCE | value/null with evidence |
| Leases | conditional | VERIFIED_VALUE/ZERO, NOT_APPLICABLE_WITH_EVIDENCE | value/null with evidence |
| Pension/other claims | optional | all states | null allowed only with evidence |
| Non-operating assets | optional | all states | null allowed only with evidence |

`MISSING`, `STALE`, `CONFLICTING`, `UNVERIFIED` never become zero; required
components block enterprise-only. `NOT_APPLICABLE_WITH_EVIDENCE` is not allowed
for debt/cash/current maturities.

### 5.3 Formula and signs

```
EV = MarketCapOrSourceEV
   + short_term_debt + long_term_debt + current_maturities
   + preferred_equity + minority_interest
   + lease_liabilities(if not in debt)
   + pension_obligations(if material) + other_material_claims
   - cash - restricted_cash(if non-operating) - non_operating_assets
```

Double-count flags: `debt_includes_current_maturities`, `debt_includes_leases`,
`cash_includes_restricted`, `preferred_in_debt`, `minority_in_debt`,
`non_operating_assets_in_market_cap`. Inconsistent flags/state/value →
`EV_DOUBLE_COUNT`.

### 5.4 FX, Decimal, tolerance, materiality

- `amount` is canonical decimal string; `unit=major|minor`; convert minor to
  major by dividing by 100 (currency-specific minor units declared).
- `fx_rate` = target currency per component currency; multiply component amount
  by `fx_rate`; `fx_rate >0`; source/timestamp required; stale/conflicting →
  `EV_FX_PROVENANCE_MISMATCH`.
- Decimal arithmetic; scale 2 for currency, 6 for FX, 12 for ratios; ROUND_HALF_EVEN.
- Recompute EV; `difference = abs(recomputed - source)`; `tolerance =
  calibrated_tolerance`; pass if `difference / max(abs(source),
  calibrated_floor) <= calibrated_tolerance`.
- Materiality = `max(calibrated_materiality_pct * abs(EV), calibrated_floor)`.
- Calibration artifact: immutable, versioned, hashed (`calibration_id`,
  `calibration_hash`, `effective_at`, `approved_by`, `supersedes`); substitution/
  rollback → `CALIBRATION_ARTIFACT_MISMATCH`.

### 5.4.1 ComponentEvidence fields

| Field | Type | Required | Nullability | Validation / consumer behavior |
|---|---|---|---|---|
| name | ComponentName | yes | no | closed enum; unknown → UNKNOWN_EV_ENUM |
| state | ComponentState | yes | no | closed enum; unknown → UNKNOWN_EV_ENUM |
| amount | decimal string | conditional | only for failure/N/A | canonical scale; state/value consistency |
| currency | ISO-4217 | yes | no | must match FX/currency context |
| unit | `major`/`minor` | yes | no | minor converted by currency minor units |
| source | string | yes | no | provenance required |
| source_timestamp | datetime | yes | no | must be ≤ cutoff |
| statement_cutoff | datetime | yes | no | must be ≤ valuation cutoff |
| evidence_id | string | yes | no | unique evidence identity |
| materiality | `material`/`immaterial` | yes | no | calibrated materiality |
| fx_rate | decimal string | conditional | yes | target per component; >0 |
| fx_source | string | conditional | yes | required if fx_rate |
| fx_timestamp | datetime | conditional | yes | must be ≤ cutoff |
| double_count_flag | bool | yes | no | inconsistency → EV_DOUBLE_COUNT |

### 5.4.2 EnterpriseValueEvidence fields

| Field | Type | Required | Nullability | Validation / consumer behavior |
|---|---|---|---|---|
| target_ev | decimal string | conditional | yes | required for QUALIFIED_MARKET_EV |
| target_ev_currency | ISO-4217 | yes | no | must match request |
| target_ev_source | string | yes | no | provenance |
| target_ev_basis | TargetEvBasis | yes | no | closed enum |
| target_ev_timestamp | datetime | yes | no | ≤ cutoff |
| statement_cutoff | datetime | yes | no | ≤ valuation cutoff |
| market_cap_or_source_ev | decimal string | conditional | yes | required for derived basis |
| components | ComponentEvidence[] | yes | no | one per required component |
| fx_provenance | string[] | yes | no | source/timestamp/rate |
| double_count_flags | string[] | yes | no | flags must be consistent |
| bridge_version | string | yes | no | supported version |

### 5.4.3 ComponentResult fields

| Field | Type | Required | Nullability | Consumer behavior |
|---|---|---|---|---|
| name | ComponentName | yes | no | closed enum |
| state | ComponentState | yes | no | closed enum |
| normalized_amount | decimal string | conditional | yes | normalized major units |
| status | ComponentStatus enum | yes | no | PASS/CONDITIONAL/BLOCK (closed) |
| codes | string[] | yes | no | registered codes |

### 5.4.4 Worked arithmetic examples

| Example | Calculation | Expected |
|---|---|---|
| Base | 1000 + 100 + 200 + 50 − 150 = 1200 | QUALIFIED_ENTERPRISE_ONLY |
| Sign error | 1000 − 100 + 200 + 50 − 150 = 1000 | REFUSED; EV_SIGN_ERROR |
| FX direction | 100 EUR × 1.10 USD/EUR = 110; inverted 0.909 = 90.9 | REFUSED; EV_CURRENCY_DIRECTION_ERROR |
| Unit mismatch | 1000 minor = 10.00 major; declared major = 1000 | REFUSED; EV_UNIT_MISMATCH |
| Stale FX | fx_timestamp > cutoff | REFUSED; EV_FX_PROVENANCE_MISMATCH |
| Duplicate debt | ST 100 + current 50 both counted = 1250 vs 1200 | REFUSED; EV_DOUBLE_COUNT |
| State/value | MISSING state + amount 100 | REFUSED; EV_STATE_VALUE_MISMATCH |
| Tolerance | source 1200, recomputed 1212, floor 1, tol 0.01 → 0.01 pass; 1212.01 → fail | PASS / REFUSED; EV_TOLERANCE_BOUNDARY |
| Required/optional | missing cash; immaterial pension N/A | REFUSED; EV_COMPONENT_MISSING |
| EV-015 | invalid EV, valid PPS; enterprise-only requested separately | QUALIFIED per-share / N45 REFUSED |

### 5.5 EV-015 resolution and numerical examples

- `T20-R2-EV-015` (per-share valid, enterprise EV invalid): final `QUALIFIED`
  per-share; enterprise-only not used; gate `PASS/INFO/PER_SHARE`; code
  `EV_VERIFIED_PPS`.
- `T20-R4-N45` (enterprise-only requested, EV invalid): final `REFUSED`;
  gate `UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE`; code `EV_BRIDGE_MISMATCH`; no
  PPS.

Numerical examples (all deterministic):

| Example | Setup | Expected |
|---|---|---|
| Sign error | Debt added as negative | `REFUSED`; `EV_SIGN_ERROR` |
| FX direction | USD component, EUR target, rate inverted | `REFUSED`; `EV_CURRENCY_DIRECTION_ERROR` |
| Unit mismatch | amount in minor units declared major | `REFUSED`; `EV_UNIT_MISMATCH` |
| Stale FX | fx timestamp > cutoff | `REFUSED`; `EV_FX_PROVENANCE_MISMATCH` |
| Duplicate debt | ST debt + current maturities both counted | `REFUSED`; `EV_DOUBLE_COUNT` |
| State/value mismatch | MISSING state with non-null value | `REFUSED`; `EV_STATE_VALUE_MISMATCH` |
| Tolerance boundary | difference/tolerance = 1.0001 | `REFUSED`; `EV_BRIDGE_MISMATCH` |
| Required/optional | missing cash + immaterial pension N/A | `REFUSED`; `EV_COMPONENT_MISSING` |
| Valid EV, invalid PPS | enterprise-only valid | `QUALIFIED_ENTERPRISE_ONLY`; PPS null |
| Invalid EV, valid PPS | per-share only | `QUALIFIED`; enterprise-only not used |

## 6. Additional fourth-review findings

- Builder scopes/entities/data sources are closed enums/identifiers
  (`BuilderScope`, `EntityId`, `DataSourceId`), versioned; exact match required.
- Historical-after-revocation policy: `ALLOW_HISTORICAL_AFTER_REVOCATION=false`
  default; if true, only non-expired contexts issued before revocation, with
  `HISTORICAL_VALID` flag.
- Root-key substitution/threshold failure: `ROOT_KEY_SUBSTITUTION`/
  `ROOT_THRESHOLD_FAILURE`; fail closed.
- Cross-process replay after restart: persistent replay store with TTL/atomic
  consume; `REPLAY_AFTER_RESTART`.
- Altered entity/data source: `ENTITY_MISMATCH`/`DATA_SOURCE_MISMATCH`.
- Concurrent issuance/revocation: snapshot sequence at issuance; ambiguous race →
  `CONCURRENT_ISSUANCE_REVOCATION`.
- Calibration artifacts: immutable/hash/version/approval/effective/supersession/
  rollback; `CALIBRATION_ARTIFACT_MISMATCH`.
- Legacy/migration codes defined in registry; no unauthenticated `SOLVED`
  display.

### 6.1 Closed builder and calibration schemas

```python
class BuilderScope(str, Enum):
    M1_FILING_FACTS = "m1_filing_facts"
    M2_PIT_CUTOFF = "m2_pit_cutoff"
    M3_CONCEPT_MAPPING = "m3_concept_mapping"
    M4_CUTOFF_RESOLUTION = "m4_cutoff_resolution"
    M5_SNAPSHOT_COMPOSITION = "m5_snapshot_composition"
    ALL_M1_M5 = "all_m1_m5"


class DataSourceId(str, Enum):
    SEC_EDGAR = "sec_edgar"
    FMP = "fmp"
    YAHOO_FINANCE = "yahoo_finance"
    TREASURY = "treasury"


@dataclass(frozen=True)
class EntityId:
    ticker: str
    cik: str
    accession: str


@dataclass(frozen=True)
class CalibrationArtifact:
    calibration_id: str
    version: str
    payload_hash: str
    effective_at: datetime
    approved_by: str
    supersedes: Optional[str]
    rollback_of: Optional[str]
```

`BuilderScope`, `DataSourceId`, `EntityId`, and `CalibrationArtifact` are
closed/versioned; unknown values fail closed (`UNKNOWN_ENUM`). Calibration
artifacts are immutable and hash-bound; substitution/rollback →
`CALIBRATION_ARTIFACT_MISMATCH`.

## 7. Test matrix

The 212 Revision 3 rows are preserved; `T20-R2-EV-015` remains the per-share-qualified case, and `T20-R4-N45` covers the enterprise-only invalid-EV branch. New unique tests `T20-R4-N25..N46` cover root-key
substitution, conflicting snapshots, threshold failure, restart replay, altered
entity/data source, EV sign/unit/currency/FX/tolerance, concurrent issuance/
revocation, canonicalization vectors, registry completeness, unknown code/
severity, historical revocation, calibration artifact substitution, and warning
registry coverage.

| ID | Setup/input | Entry | Gate (status/severity/scope) | Final status | Codes | Nullability | FQE issuance | Consumer result | Section | Purpose |
|---|---|---|---|---|---|---|---|---|---|
| T20-R2-FQE-001 | Caller-created payload without FQE envelope | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 | Verify: Caller-created payload without FQE envelope |
| T20-R2-FQE-002 | Modified payload field after signing | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 | Verify: Modified payload field after signing |
| T20-R2-FQE-003 | Forged issuer identity | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 | Verify: Forged issuer identity |
| T20-R2-FQE-004 | Forged Ed25519 signature | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 | Verify: Forged Ed25519 signature |
| T20-R2-FQE-005 | Unknown key ID | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | KEY_UNKNOWN | none | refused | refused | §3 | Verify: Unknown key ID |
| T20-R2-FQE-006 | Revoked key | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | KEY_REVOKED | none | refused | refused | §3 | Verify: Revoked key |
| T20-R2-FQE-007 | Stale input hash | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | INPUT_HASH_MISMATCH | none | refused | refused | §3 | Verify: Stale input hash |
| T20-R2-FQE-008 | Context hash mismatch | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | CONTEXT_HASH_MISMATCH | none | refused | refused | §3 | Verify: Context hash mismatch |
| T20-R2-FQE-009 | Cross-request token reuse | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | REPLAY_DETECTED | none | refused | refused | §3 | Verify: Cross-request token reuse |
| T20-R2-FQE-010 | Serialization tampering | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 | Verify: Serialization tampering |
| T20-R2-FQE-011 | Deserialization missing auth | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §3 | Verify: Deserialization missing auth |
| T20-R2-FQE-012 | Legacy solver SOLVED without auth | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | LEGACY_UNAUTHENTICATED | none | refused | refused | §3 | Verify: Legacy solver SOLVED without auth |
| T20-R2-FQE-013 | Valid signed envelope | direct/pipeline | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | PPS/EV per status | issued | qualified | §3 | Verify: Valid signed envelope |
| T20-R2-FQE-014 | Expired/revoked signing key | direct/pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | KEY_REVOKED | none | refused | refused | §3 | Verify: Expired/revoked signing key |
| T20-R2-FQE-015 | Cross-process public-key verification | direct/pipeline | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | PPS/EV per status | issued | qualified | §3 | Verify: Cross-process public-key verification |
| T20-R2-CTX-001 | Direct caller-constructed context | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_AUTHENTICATION_FAILED | none | refused | refused | §4 | Verify: Direct caller-constructed context |
| T20-R2-CTX-002 | Forged builder ID | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_BUILDER_UNKNOWN | none | refused | refused | §4 | Verify: Forged builder ID |
| T20-R2-CTX-003 | Forged capability/signature | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_AUTHENTICATION_FAILED | none | refused | refused | §4 | Verify: Forged capability/signature |
| T20-R2-CTX-004 | Modified context field | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_AUTHENTICATION_FAILED | none | refused | refused | §4 | Verify: Modified context field |
| T20-R2-CTX-005 | Reuse with different valuation inputs | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_INPUT_HASH_MISMATCH | none | refused | refused | §4 | Verify: Reuse with different valuation inputs |
| T20-R2-CTX-006 | Reuse across requests | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_REPLAY_DETECTED | none | refused | refused | §4 | Verify: Reuse across requests |
| T20-R2-CTX-007 | Stale schema version | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_SCHEMA_VERSION_UNSUPPORTED | none | refused | refused | §4 | Verify: Stale schema version |
| T20-R2-CTX-008 | Unknown M1-M5 enum | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_UNKNOWN_REFUSAL | none | refused | refused | §4 | Verify: Unknown M1-M5 enum |
| T20-R2-CTX-009 | Missing provenance | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_PROVENANCE_MISSING | none | refused | refused | §4 | Verify: Missing provenance |
| T20-R2-CTX-010 | Invalid cutoff | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CUTOFF_INVALID | none | refused | refused | §4 | Verify: Invalid cutoff |
| T20-R2-CTX-011 | Source timestamp mismatch | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_TEMPORAL_MISMATCH | none | refused | refused | §4 | Verify: Source timestamp mismatch |
| T20-R2-CTX-012 | MAC/signature failure | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_AUTHENTICATION_FAILED | none | refused | refused | §4 | Verify: MAC/signature failure |
| T20-R2-CTX-013 | Revoked builder key | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_KEY_REVOKED | none | refused | refused | §4 | Verify: Revoked builder key |
| T20-R2-CTX-014 | Cross-process verification | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_QUALIFIED | none | refused | refused | §4 | Verify: Cross-process verification |
| T20-R2-CTX-015 | Serialization round-trip | builder/FQE | PASS/INFO/BOTH | QUALIFIED | EVIDENCE_QUALIFIED | PPS/EV per status | issued | qualified | §4 | Verify: Serialization round-trip |
| T20-R2-CTX-016 | Replay of valid context | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_REPLAY_DETECTED | none | refused | refused | §4 | Verify: Replay of valid context |
| T20-R2-CTX-017 | Valid context | builder/FQE | PASS/INFO/BOTH | QUALIFIED | EVIDENCE_QUALIFIED | PPS/EV per status | issued | qualified | §4 | Verify: Valid context |
| T20-R2-CTX-018 | M1-M5 refusal mapping | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M1_REFUSAL | none | refused | refused | §4 | Verify: M1-M5 refusal mapping |
| T20-R2-CTX-019 | Missing context | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CONTEXT_MISSING | none | refused | refused | §4 | Verify: Missing context |
| T20-R2-CTX-020 | Expired context | builder/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_STALE | none | refused | refused | §4 | Verify: Expired context |
| T20-R2-EV-001 | Missing debt | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 | Verify: Missing debt |
| T20-R2-EV-002 | Missing cash | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 | Verify: Missing cash |
| T20-R2-EV-003 | Verified zero debt | enterprise-only | PASS/INFO/ENTERPRISE | QUALIFIED_ENTERPRISE_ONLY | EV_VERIFIED_ZERO | PPS=null | issued | enterprise-only | §5 | Verify: Verified zero debt |
| T20-R2-EV-004 | Verified zero cash | enterprise-only | PASS/INFO/ENTERPRISE | QUALIFIED_ENTERPRISE_ONLY | EV_VERIFIED_ZERO | PPS=null | issued | enterprise-only | §5 | Verify: Verified zero cash |
| T20-R2-EV-005 | Stale debt | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_STALE | none | refused | refused | §5 | Verify: Stale debt |
| T20-R2-EV-006 | Stale cash | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_STALE | none | refused | refused | §5 | Verify: Stale cash |
| T20-R2-EV-007 | Missing material leases | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 | Verify: Missing material leases |
| T20-R2-EV-008 | Double-counted leases | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_DOUBLE_COUNT | none | refused | refused | §5 | Verify: Double-counted leases |
| T20-R2-EV-009 | Missing minority interest | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 | Verify: Missing minority interest |
| T20-R2-EV-010 | Missing preferred equity | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 | Verify: Missing preferred equity |
| T20-R2-EV-011 | Mixed currencies | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_CURRENCY_MISMATCH | none | refused | refused | §5 | Verify: Mixed currencies |
| T20-R2-EV-012 | Inconsistent cutoff | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_CUTOFF_MISMATCH | none | refused | refused | §5 | Verify: Inconsistent cutoff |
| T20-R2-EV-013 | Incomplete EV evidence | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_EVIDENCE_INCOMPLETE | none | refused | refused | §5 | Verify: Incomplete EV evidence |
| T20-R2-EV-014 | Valid EV, invalid per-share | enterprise-only | PASS/INFO/ENTERPRISE | QUALIFIED_ENTERPRISE_ONLY | EV_VERIFIED | PPS=null | issued | enterprise-only | §5 | Verify: Valid EV, invalid per-share |
| T20-R2-EV-015 | Invalid enterprise EV, valid per-share (per-share only) | pipeline | PASS/INFO/PER_SHARE | QUALIFIED | EV_VERIFIED_PPS | per status | issued | qualified | §5 | Verify: Invalid enterprise EV, valid per-share (per-share only) |
| T20-R2-EV-016 | Independent recomputation mismatch | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_BRIDGE_MISMATCH | none | refused | refused | §5 | Verify: Independent recomputation mismatch |
| T20-R2-EV-017 | Missing pension/other claim material | enterprise-only | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §5 | Verify: Missing pension/other claim material |
| T20-R2-EV-018 | Valid enterprise-only | enterprise-only | PASS/INFO/ENTERPRISE | QUALIFIED_ENTERPRISE_ONLY | EV_VERIFIED | PPS=null | issued | enterprise-only | §5 | Verify: Valid enterprise-only |
| T20-R2-STATE-001 | Later pass after earlier block | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | STATE_BLOCK | none | refused | refused | §6 | Verify: Later pass after earlier block |
| T20-R2-STATE-002 | Multiple blocks different scopes | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | STATE_BLOCK | none | refused | refused | §6 | Verify: Multiple blocks different scopes |
| T20-R2-STATE-003 | Unknown warning plus valid solver | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_WARNING_CODE | none | refused | refused | §6 | Verify: Unknown warning plus valid solver |
| T20-R2-STATE-004 | Mandatory gate exception | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | GATE_EXCEPTION | none | refused | refused | §6 | Verify: Mandatory gate exception |
| T20-R2-STATE-005 | Partial gate execution | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | PARTIAL_GATE_EXECUTION | none | refused | refused | §6 | Verify: Partial gate execution |
| T20-R2-STATE-006 | Serialization failure | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | SERIALIZATION_FAILURE | none | refused | refused | §6 | Verify: Serialization failure |
| T20-R2-STATE-007 | Legacy SOLVED plus downstream block | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | LEGACY_BLOCK | none | refused | refused | §6 | Verify: Legacy SOLVED plus downstream block |
| T20-R2-STATE-008 | Approximate-to-qualified attempt | direct/FQE | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NO_PROMOTION | per status | issued | approximate | §6 | Verify: Approximate-to-qualified attempt |
| T20-R2-STATE-009 | Optional gate missing | direct/FQE | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §6 | Verify: Optional gate missing |
| T20-R2-STATE-010 | Required gate missing | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | PARTIAL_GATE_EXECUTION | none | refused | refused | §6 | Verify: Required gate missing |
| T20-R2-STATE-011 | Bank/REIT NOT_APPLICABLE | direct/FQE | NOT_APPLICABLE/NOT_APPLICABLE/BOTH | NOT_APPLICABLE | INDUSTRY_NOT_APPLICABLE | per status | issued | not_applicable | §6 | Verify: Bank/REIT NOT_APPLICABLE |
| T20-R2-STATE-012 | Enterprise-only approximate | direct/FQE | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ENTERPRISE_ONLY_APPROXIMATE | per status | issued | approximate | §6 | Verify: Enterprise-only approximate |
| T20-R2-STATE-013 | Multiple scopes | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | STATE_BLOCK | none | refused | refused | §6 | Verify: Multiple scopes |
| T20-R2-STATE-014 | Unknown gate status | direct/FQE | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_GATE_STATUS | none | refused | refused | §6 | Verify: Unknown gate status |
| T20-R2-STATE-015 | All gates pass | direct/FQE | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §6 | Verify: All gates pass |
| T20-R2-FIN-001 | Structural negative FCF | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_STRUCTURAL | none | refused | refused | §7 | Verify: Structural negative FCF |
| T20-R2-FIN-002 | Temporary negative FCF | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_TEMPORARY | per status | issued | approximate | §7 | Verify: Temporary negative FCF |
| T20-R2-FIN-003 | Cyclical negative FCF | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CYCLICAL | per status | issued | approximate | §7 | Verify: Cyclical negative FCF |
| T20-R2-FIN-004 | Capex-driven negative FCF | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CAPEX | per status | issued | approximate | §7 | Verify: Capex-driven negative FCF |
| T20-R2-FIN-005 | Ambiguous negative FCF | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_AMBIGUOUS | none | refused | refused | §7 | Verify: Ambiguous negative FCF |
| T20-R2-FIN-006 | Maintenance-heavy capex | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_MAINTENANCE | per status | issued | approximate | §7 | Verify: Maintenance-heavy capex |
| T20-R2-FIN-007 | Growth-heavy capex | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_GROWTH | per status | issued | approximate | §7 | Verify: Growth-heavy capex |
| T20-R2-FIN-008 | Temporary capex cycle | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_TEMPORARY | per status | issued | approximate | §7 | Verify: Temporary capex cycle |
| T20-R2-FIN-009 | Structural heavy capex | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_STRUCTURAL | per status | issued | approximate | §7 | Verify: Structural heavy capex |
| T20-R2-FIN-010 | Missing/inconsistent capex | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | HEAVY_CAPEX_REPORTING | none | refused | refused | §7 | Verify: Missing/inconsistent capex |
| T20-R2-FIN-011 | Projection mismatch conditional | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | PROJECTION_CALIBER_MISMATCH | per status | issued | approximate | §7 | Verify: Projection mismatch conditional |
| T20-R2-FIN-012 | Projection mismatch severe | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | PROJECTION_CALIBER_SEVERE | none | refused | refused | §7 | Verify: Projection mismatch severe |
| T20-R2-FIN-013 | Temporary margin compression | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ABNORMAL_MARGIN_TEMPORARY | per status | issued | approximate | §7 | Verify: Temporary margin compression |
| T20-R2-FIN-014 | Restructuring margin | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ABNORMAL_MARGIN_RESTRUCTURING | per status | issued | approximate | §7 | Verify: Restructuring margin |
| T20-R2-FIN-015 | Acquisition/divestiture margin | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ABNORMAL_MARGIN_ACQUISITION | per status | issued | approximate | §7 | Verify: Acquisition/divestiture margin |
| T20-R2-FIN-016 | Impossible/inconsistent margin | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | ABNORMAL_MARGIN_INCONSISTENT | none | refused | refused | §7 | Verify: Impossible/inconsistent margin |
| T20-R2-FIN-017 | Material WACC clamp | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | WACC_CLAMP_MATERIAL | per status | issued | approximate | §7 | Verify: Material WACC clamp |
| T20-R2-FIN-018 | Immaterial WACC clamp | pipeline | PASS/INFO/BOTH | QUALIFIED | WACC_CLAMP_INFO | per status | issued | qualified | §7 | Verify: Immaterial WACC clamp |
| T20-R2-FIN-019 | Normalization concealment | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NORMALIZATION_CONCEALMENT | none | refused | refused | §7 | Verify: Normalization concealment |
| T20-R2-FIN-020 | Limited history 3-4 years | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | MISSING_HISTORY_LIMITED | per status | issued | approximate | §7 | Verify: Limited history 3-4 years |
| T20-R2-FR-001 | AMZN capex-driven | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CAPEX | per status | issued | approximate | §7 | Verify: AMZN capex-driven |
| T20-R2-FR-002 | TSLA capex-driven | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CAPEX | per status | issued | approximate | §7 | Verify: TSLA capex-driven |
| T20-R2-FR-003 | utility capex cycle | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_STRUCTURAL | per status | issued | approximate | §7 | Verify: utility capex cycle |
| T20-R2-FR-004 | energy cyclical | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CYCLICAL | per status | issued | approximate | §7 | Verify: energy cyclical |
| T20-R2-FR-005 | materials cyclical | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | NEGATIVE_FCF_CYCLICAL | per status | issued | approximate | §7 | Verify: materials cyclical |
| T20-R2-FR-006 | NFLX structural caliber | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | PROJECTION_CALIBER_MISMATCH | per status | issued | approximate | §7 | Verify: NFLX structural caliber |
| T20-R2-FR-007 | GOOGL/META structural caliber | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | PROJECTION_CALIBER_MISMATCH | per status | issued | approximate | §7 | Verify: GOOGL/META structural caliber |
| T20-R2-FR-008 | temporary margin compression | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ABNORMAL_MARGIN_TEMPORARY | per status | issued | approximate | §7 | Verify: temporary margin compression |
| T20-R2-FR-009 | acquisition distortion | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | ABNORMAL_MARGIN_ACQUISITION | per status | issued | approximate | §7 | Verify: acquisition distortion |
| T20-R2-FR-010 | 3-4 year viable history | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | MISSING_HISTORY_LIMITED | per status | issued | approximate | §7 | Verify: 3-4 year viable history |
| T20-R2-WARN-001 | Unknown warning | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_WARNING_CODE | none | refused | refused | §8 | Verify: Unknown warning |
| T20-R2-WARN-002 | Generic DATA_QUALITY_WARNING | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | DATA_QUALITY_WARNING_UNKNOWN | none | refused | refused | §8 | Verify: Generic DATA_QUALITY_WARNING |
| T20-R2-WARN-003 | TV share 0.80 | pipeline | PASS/INFO/BOTH | QUALIFIED | TV_SHARE_HIGH | per status | issued | qualified | §8 | Verify: TV share 0.80 |
| T20-R2-WARN-004 | TV share 1.50 | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | TERMINAL_VALUE_INFLATED | per status | issued | approximate | §8 | Verify: TV share 1.50 |
| T20-R2-WARN-005 | TV share 3.00 | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | TERMINAL_VALUE_INFLATED | none | refused | refused | §8 | Verify: TV share 3.00 |
| T20-R2-WARN-006 | Share mismatch reconcilable | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | SHARE_BASIS_MISMATCH | per status | issued | approximate | §8 | Verify: Share mismatch reconcilable |
| T20-R2-WARN-007 | Share mismatch unexplained | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | SHARE_BASIS_MISMATCH | none | refused | refused | §8 | Verify: Share mismatch unexplained |
| T20-R2-WARN-008 | WACC immaterial | pipeline | PASS/INFO/BOTH | QUALIFIED | WACC_CLAMP_INFO | per status | issued | qualified | §8 | Verify: WACC immaterial |
| T20-R2-WARN-009 | WACC material | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | WACC_CLAMP_MATERIAL | per status | issued | approximate | §8 | Verify: WACC material |
| T20-R2-WARN-010 | Unsupported model | pipeline | NOT_APPLICABLE/NOT_APPLICABLE/BOTH | NOT_APPLICABLE | UNSUPPORTED_MODEL | per status | issued | not_applicable | §8 | Verify: Unsupported model |
| T20-R2-WARN-011 | Bank/REIT methodology | pipeline | NOT_APPLICABLE/NOT_APPLICABLE/BOTH | NOT_APPLICABLE | INDUSTRY_NOT_APPLICABLE | per status | issued | not_applicable | §8 | Verify: Bank/REIT methodology |
| T20-R2-WARN-012 | Synthetic data | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | SYNTHETIC_DATA | none | refused | refused | §8 | Verify: Synthetic data |
| T20-R2-WARN-013 | Derived FCF | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | DERIVED_FCF_UNVERIFIED | per status | issued | approximate | §8 | Verify: Derived FCF |
| T20-R2-WARN-014 | Terminal FCF <=0 | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | TERMINAL_FCF_NEGATIVE | per status | issued | approximate | §8 | Verify: Terminal FCF <=0 |
| T20-R2-WARN-015 | Terminal value inflated | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | TERMINAL_VALUE_INFLATED | per status | issued | approximate | §8 | Verify: Terminal value inflated |
| T20-R2-WARN-016 | M1 refusal | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M1_REFUSAL | none | refused | refused | §8 | Verify: M1 refusal |
| T20-R2-WARN-017 | M2 refusal | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M2_REFUSAL | none | refused | refused | §8 | Verify: M2 refusal |
| T20-R2-WARN-018 | M3 refusal | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M3_REFUSAL | none | refused | refused | §8 | Verify: M3 refusal |
| T20-R2-WARN-019 | M4 refusal | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M4_REFUSAL | none | refused | refused | §8 | Verify: M4 refusal |
| T20-R2-WARN-020 | M5 refusal | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_M5_REFUSAL | none | refused | refused | §8 | Verify: M5 refusal |
| T20-R2-CG-001 | Negative FCF + unverified price | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_STRUCTURAL | none | refused | refused | §9 | Verify: Negative FCF + unverified price |
| T20-R2-CG-002 | Heavy capex + abnormal margin | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | HEAVY_CAPEX_WARNING | none | refused | refused | §9 | Verify: Heavy capex + abnormal margin |
| T20-R2-CG-003 | Qualified evidence + invalid shares | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | SHARES_INVALID | none | refused | refused | §9 | Verify: Qualified evidence + invalid shares |
| T20-R2-CG-004 | Valid price + missing evidence | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CONTEXT_MISSING | none | refused | refused | §9 | Verify: Valid price + missing evidence |
| T20-R2-CG-005 | WACC clamp + extreme projection | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | WACC_CLAMP_MATERIAL | none | refused | refused | §9 | Verify: WACC clamp + extreme projection |
| T20-R2-CG-006 | Mixed currencies + normalization | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | CURRENCY_MISMATCH | none | refused | refused | §9 | Verify: Mixed currencies + normalization |
| T20-R2-CG-007 | Enterprise-only + invalid capital structure | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EV_COMPONENT_MISSING | none | refused | refused | §9 | Verify: Enterprise-only + invalid capital structure |
| T20-R2-CG-008 | Cutoff violation + valid financials | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CUTOFF_INELIGIBLE | none | refused | refused | §9 | Verify: Cutoff violation + valid financials |
| T20-R2-CG-009 | Unknown warning + valid solver | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_WARNING_CODE | none | refused | refused | §9 | Verify: Unknown warning + valid solver |
| T20-R2-CG-010 | Exception during mandatory gate | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | GATE_EXCEPTION | none | refused | refused | §9 | Verify: Exception during mandatory gate |
| T20-R2-CG-011 | Fallback API + missing context | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CONTEXT_MISSING | none | refused | refused | §9 | Verify: Fallback API + missing context |
| T20-R2-CG-012 | Solver SOLVED + downstream block | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | STATE_BLOCK | none | refused | refused | §9 | Verify: Solver SOLVED + downstream block |
| T20-R2-PATH-001 | ValuationPipeline.run | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 | Verify: ValuationPipeline.run |
| T20-R2-PATH-002 | benchmark.collector.collect | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 | Verify: benchmark.collector.collect |
| T20-R2-PATH-003 | ModelRouter.run_all | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 | Verify: ModelRouter.run_all |
| T20-R2-PATH-004 | ReverseDCFModel.run | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 | Verify: ReverseDCFModel.run |
| T20-R2-PATH-005 | dashboard.build_report | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 | Verify: dashboard.build_report |
| T20-R2-PATH-006 | Telegram | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 | Verify: Telegram |
| T20-R2-PATH-007 | batch runner | path | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §9 | Verify: batch runner |
| T20-R2-SER-001 | Valid envelope | serialization | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 | Verify: Valid envelope |
| T20-R2-SER-002 | Tampered payload | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §10 | Verify: Tampered payload |
| T20-R2-SER-003 | Missing auth | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | AUTHENTICATION_FAILED | none | refused | refused | §10 | Verify: Missing auth |
| T20-R2-SER-004 | Legacy payload | serialization | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | per status | issued | unqualified | §10 | Verify: Legacy payload |
| T20-R2-SER-005 | Unknown schema | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_SCHEMA_VERSION_UNSUPPORTED | none | refused | refused | §10 | Verify: Unknown schema |
| T20-R2-CUT-001 | Valid cutoff | pipeline | PASS/INFO/BOTH | QUALIFIED | CUTOFF_VALID | per status | issued | qualified | §10 | Verify: Valid cutoff |
| T20-R2-CUT-002 | Future evidence | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CUTOFF_INELIGIBLE | none | refused | refused | §10 | Verify: Future evidence |
| T20-R2-CUT-003 | Naive cutoff | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_CUTOFF_INVALID | none | refused | refused | §10 | Verify: Naive cutoff |
| T20-R2-CUT-004 | Missing source timestamp | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_TEMPORAL_MISMATCH | none | refused | refused | §10 | Verify: Missing source timestamp |
| T20-R2-FS-001 | DUK | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_STRUCTURAL | none | refused | refused | §9 | Verify: DUK |
| T20-R2-FS-002 | GOOGL | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_STRUCTURAL | none | refused | refused | §9 | Verify: GOOGL |
| T20-R2-FS-003 | ORCL | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | NEGATIVE_FCF_STRUCTURAL | none | refused | refused | §9 | Verify: ORCL |
| T20-R2-FS-004 | META | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | HEAVY_CAPEX_WARNING | none | refused | refused | §9 | Verify: META |
| T20-R2-FS-005 | zero shares/negative FCF/abnormal margin | pipeline | REFUSAL/REFUSAL/BOTH | REFUSED | SHARES_INVALID | none | refused | refused | §9 | Verify: zero shares/negative FCF/abnormal margin |
| T20-R2-HARNESS-001 | Currency mismatch before normalize | harness | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | CURRENCY_MISMATCH | per status | issued | approximate | §9 | Verify: Currency mismatch before normalize |
| T20-R2-HARNESS-002 | ttm.capex=0.90xOCF | harness | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | HEAVY_CAPEX_WARNING | per status | issued | approximate | §9 | Verify: ttm.capex=0.90xOCF |
| T20-R2-HARNESS-003 | Old currency harness order | harness | REFUSAL/REFUSAL/BOTH | REFUSED | HARNESS_ORDER_DEFECT | none | refused | refused | §9 | Verify: Old currency harness order |
| T20-R2-HARNESS-004 | Old capital_expenditure field | harness | REFUSAL/REFUSAL/BOTH | REFUSED | HARNESS_FIELD_DEFECT | none | refused | refused | §9 | Verify: Old capital_expenditure field |
| T20-R2-BASE-001 | Baseline before/after | harness | PASS/INFO/BOTH | QUALIFIED | BASE_IDENTICAL | per status | issued | qualified | §9 | Verify: Baseline before/after |
| T20-R2-REPRO-001 | Frozen snapshot | harness | PASS/INFO/BOTH | QUALIFIED | REPRO_IDENTICAL | per status | issued | qualified | §9 | Verify: Frozen snapshot |
| T20-R2-BASE-002 | Restore after mutation | harness | PASS/INFO/BOTH | QUALIFIED | BASE_IDENTICAL | per status | issued | qualified | §9 | Verify: Restore after mutation |
| T20-R2-REPRO-002 | Cutoff/seed | harness | PASS/INFO/BOTH | QUALIFIED | REPRO_IDENTICAL | per status | issued | qualified | §9 | Verify: Cutoff/seed |
| T20-R2-BASE-003 | Cross-test state | harness | PASS/INFO/BOTH | QUALIFIED | BASE_IDENTICAL | per status | issued | qualified | §9 | Verify: Cross-test state |
| T20-R2-REPRO-003 | Serialization order | harness | PASS/INFO/BOTH | QUALIFIED | REPRO_IDENTICAL | per status | issued | qualified | §9 | Verify: Serialization order |
| T20-R2-MIG-001 | Schema required fields | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | MISSING_REQUIRED_FIELD | none | refused | refused | §10 | Verify: Schema required fields |
| T20-R2-MIG-002 | Optional fields/defaults | serialization | PASS/INFO/BOTH | QUALIFIED | MIGRATION_VALID | per status | issued | qualified | §10 | Verify: Optional fields/defaults |
| T20-R2-MIG-003 | Missing fields | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | MISSING_REQUIRED_FIELD | none | refused | refused | §10 | Verify: Missing fields |
| T20-R2-MIG-004 | Legacy payload | serialization | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | per status | issued | unqualified | §10 | Verify: Legacy payload |
| T20-R2-MIG-005 | Deprecation | serialization | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | per status | issued | unqualified | §10 | Verify: Deprecation |
| T20-R2-MIG-006 | Unknown version | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | EVIDENCE_SCHEMA_VERSION_UNSUPPORTED | none | refused | refused | §10 | Verify: Unknown version |
| T20-R2-RENDER-001 | Dashboard | renderer | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 | Verify: Dashboard |
| T20-R2-RENDER-002 | Telegram | renderer | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 | Verify: Telegram |
| T20-R2-RENDER-003 | API response | renderer | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 | Verify: API response |
| T20-R2-RENDER-004 | Batch output | renderer | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 | Verify: Batch output |
| T20-R2-RENDER-005 | Collector output | renderer | PASS/INFO/BOTH | QUALIFIED | FQE_VERIFIED | per status | issued | qualified | §10 | Verify: Collector output |
| T20-R2-RENDER-006 | Legacy consumer | renderer | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | per status | issued | unqualified | §10 | Verify: Legacy consumer |
| T20-R2-IND-001 | Information Technology | pipeline | PASS/INFO/BOTH | QUALIFIED | INDUSTRY_QUALIFIED | per status | issued | qualified | §11 | Verify: Information Technology |
| T20-R2-IND-002 | Financials | pipeline | NOT_APPLICABLE/NOT_APPLICABLE/BOTH | NOT_APPLICABLE | INDUSTRY_NOT_APPLICABLE | none | refused | not_applicable | §11 | Verify: Financials |
| T20-R2-IND-003 | Health Care | pipeline | PASS/INFO/BOTH | QUALIFIED | INDUSTRY_QUALIFIED | per status | issued | qualified | §11 | Verify: Health Care |
| T20-R2-IND-004 | Consumer Discretionary | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 | Verify: Consumer Discretionary |
| T20-R2-IND-005 | Consumer Staples | pipeline | PASS/INFO/BOTH | QUALIFIED | INDUSTRY_QUALIFIED | per status | issued | qualified | §11 | Verify: Consumer Staples |
| T20-R2-IND-006 | Industrials | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 | Verify: Industrials |
| T20-R2-IND-007 | Communication Services | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 | Verify: Communication Services |
| T20-R2-IND-008 | Energy | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 | Verify: Energy |
| T20-R2-IND-009 | Materials | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 | Verify: Materials |
| T20-R2-IND-010 | Utilities | pipeline | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | INDUSTRY_APPROXIMATE | per status | issued | approximate | §11 | Verify: Utilities |
| T20-R2-IND-011 | Real Estate | pipeline | NOT_APPLICABLE/NOT_APPLICABLE/BOTH | NOT_APPLICABLE | INDUSTRY_NOT_APPLICABLE | none | refused | not_applicable | §11 | Verify: Real Estate |
| T20-R2-CAL-001 | Calibration dataset | calibration | PASS/INFO/BOTH | QUALIFIED | CALIBRATION_VALID | per status | issued | qualified | §7 | Verify: Calibration dataset |
| T20-R2-CAL-002 | Calibration methodology | calibration | PASS/INFO/BOTH | QUALIFIED | CALIBRATION_VALID | per status | issued | qualified | §7 | Verify: Calibration methodology |
| T20-R2-CAL-003 | Acceptance criteria | calibration | PASS/INFO/BOTH | QUALIFIED | CALIBRATION_VALID | per status | issued | qualified | §7 | Verify: Acceptance criteria |
| T20-R2-CAL-004 | Approval/versioning | calibration | PASS/INFO/BOTH | QUALIFIED | CALIBRATION_VALID | per status | issued | qualified | §7 | Verify: Approval/versioning |
| T20-R3-N01 | Key rotation during active context | registry | PASS/INFO/BOTH | QUALIFIED | KEY_ROTATED_HISTORICAL_VALID | per status | issued | qualified | §2/§3 | Verify: Key rotation during active context |
| T20-R3-N02 | Revoked but historically valid key | registry | PASS/INFO/BOTH | QUALIFIED | HISTORICAL_VALID | per status | issued | historical-qualified | §2 | Verify: Revoked but historically valid key |
| T20-R3-N03 | Cross-worker nonce collision/replay | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REPLAY_DETECTED | none | refused | refused | §2 | Verify: Cross-worker nonce collision/replay |
| T20-R3-N04 | Context valid but request mismatched | context | REFUSAL/REFUSAL/BOTH | REFUSED | REQUEST_MISMATCH | none | refused | refused | §3 | Verify: Context valid but request mismatched |
| T20-R3-N05 | Altered canonicalization version | signature | REFUSAL/REFUSAL/BOTH | REFUSED | CANONICALIZATION_VERSION_MISMATCH | none | refused | refused | §2 | Verify: Altered canonicalization version |
| T20-R3-N06 | EV component state/value mismatch | EV | REFUSAL/REFUSAL/BOTH | REFUSED | EV_STATE_VALUE_MISMATCH | none | refused | refused | §4 | Verify: EV component state/value mismatch |
| T20-R3-N07 | FX provenance mismatch | EV | REFUSAL/REFUSAL/BOTH | REFUSED | EV_FX_PROVENANCE_MISMATCH | none | refused | refused | §4 | Verify: FX provenance mismatch |
| T20-R3-N08 | Optional+required gate combination | state | REFUSAL/REFUSAL/BOTH | REFUSED | REQUIRED_GATE_REFUSAL | none | refused | refused | §5 | Verify: Optional+required gate combination |
| T20-R3-N09 | Warning escalation followed by PASS | state | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | APPROXIMATE | WARNING_ESCALATION | per status | issued | approximate | §5 | Verify: Warning escalation followed by PASS |
| T20-R3-N10 | Partial serialization/deserialization | serialization | REFUSAL/REFUSAL/BOTH | REFUSED | PARTIAL_SERIALIZATION | none | refused | refused | §7 | Verify: Partial serialization/deserialization |
| T20-R3-N11 | Unknown future enum value | state | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_ENUM | none | refused | refused | §5 | Verify: Unknown future enum value |
| T20-R3-N12 | Legacy SOLVED via API | legacy | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | none | refused | unqualified | §7 | Verify: Legacy SOLVED via API |
| T20-R3-N13 | Legacy SOLVED via batch | legacy | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | none | refused | unqualified | §7 | Verify: Legacy SOLVED via batch |
| T20-R3-N14 | Legacy SOLVED via renderer | legacy | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | none | refused | unqualified | §7 | Verify: Legacy SOLVED via renderer |
| T20-R3-N15 | Legacy SOLVED via reporting/export | legacy | CONDITIONAL_BLOCK/CONDITIONAL/BOTH | UNQUALIFIED | LEGACY_UNAUTHENTICATED | none | refused | unqualified | §7 | Verify: Legacy SOLVED via reporting/export |
| T20-R3-N16 | Registry rollback/downgrade | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_ROLLBACK | none | refused | refused | §2 | Verify: Registry rollback/downgrade |
| T20-R3-N17 | Compromised key | registry | REFUSAL/REFUSAL/BOTH | REFUSED | KEY_COMPROMISED | none | refused | refused | §2 | Verify: Compromised key |
| T20-R3-N18 | Trust anchor unavailable | registry | REFUSAL/REFUSAL/BOTH | REFUSED | TRUST_ANCHOR_UNAVAILABLE | none | refused | refused | §2 | Verify: Trust anchor unavailable |
| T20-R3-N19 | Registry snapshot signature failure | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_SIGNATURE_INVALID | none | refused | refused | §2 | Verify: Registry snapshot signature failure |
| T20-R3-N20 | Builder scope mismatch | context | REFUSAL/REFUSAL/BOTH | REFUSED | BUILDER_SCOPE_MISMATCH | none | refused | refused | §3 | Verify: Builder scope mismatch |
| T20-R3-N21 | Unsupported canonicalization version | signature | REFUSAL/REFUSAL/BOTH | REFUSED | CANONICALIZATION_VERSION_UNSUPPORTED | none | refused | refused | §2 | Verify: Unsupported canonicalization version |
| T20-R3-N22 | Unknown root/registry | registry | REFUSAL/REFUSAL/BOTH | REFUSED | TRUST_ANCHOR_UNKNOWN | none | refused | refused | §2 | Verify: Unknown root/registry |
| T20-R3-N23 | Exact supported cross-version verification | signature | PASS/INFO/BOTH | QUALIFIED | CANONICALIZATION_VERSION_SUPPORTED | per status | issued | qualified | §2 | Verify: Exact supported cross-version verification |
| T20-R3-N24 | Valid root rotation | registry | PASS/INFO/BOTH | QUALIFIED | ROOT_ROTATION_VALID | per status | issued | qualified | §2 | Verify: Valid root rotation |
| T20-R4-N25 | Root-key substitution | registry | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_KEY_SUBSTITUTION | none | refused | refused | §4 | Verify: Root-key substitution |
| T20-R4-N26 | Conflicting signed registry snapshots | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_CONFLICT | none | refused | refused | §4 | Verify: Conflicting signed registry snapshots |
| T20-R4-N27 | Root threshold-signature failure | registry | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_THRESHOLD_FAILURE | none | refused | refused | §4 | Verify: Root threshold-signature failure |
| T20-R4-N28 | Cross-process replay after restart | replay | REFUSAL/REFUSAL/BOTH | REFUSED | REPLAY_AFTER_RESTART | none | refused | refused | §4 | Verify: Cross-process replay after restart |
| T20-R4-N29 | Altered entity after signing | context | REFUSAL/REFUSAL/BOTH | REFUSED | ENTITY_MISMATCH | none | refused | refused | §6 | Verify: Altered entity after signing |
| T20-R4-N30 | Altered data source after signing | context | REFUSAL/REFUSAL/BOTH | REFUSED | DATA_SOURCE_MISMATCH | none | refused | refused | §6 | Verify: Altered data source after signing |
| T20-R4-N31 | EV sign error | EV | REFUSAL/REFUSAL/BOTH | REFUSED | EV_SIGN_ERROR | none | refused | refused | §5 | Verify: EV sign error |
| T20-R4-N32 | EV unit mismatch | EV | REFUSAL/REFUSAL/BOTH | REFUSED | EV_UNIT_MISMATCH | none | refused | refused | §5 | Verify: EV unit mismatch |
| T20-R4-N33 | Concurrent issuance/revocation race | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CONCURRENT_ISSUANCE_REVOCATION | none | refused | refused | §4 | Verify: Concurrent issuance/revocation race |
| T20-R4-N34 | Canonicalization conformance vector failure | canonicalization | REFUSAL/REFUSAL/BOTH | REFUSED | CANONICALIZATION_VECTOR_FAILURE | none | refused | refused | §3 | Verify: Canonicalization conformance vector failure |
| T20-R4-N35 | Registry completeness control | registry | PASS/INFO/BOTH | QUALIFIED | REGISTRY_COMPLETE | per status | issued | qualified | §2 | Verify: Registry completeness control |
| T20-R4-N36 | Unknown future code | registry | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_CODE | none | refused | refused | §2 | Verify: Unknown future code |
| T20-R4-N37 | Unknown severity | registry | REFUSAL/REFUSAL/BOTH | REFUSED | UNKNOWN_SEVERITY | none | refused | refused | §2 | Verify: Unknown severity |
| T20-R4-N38 | Historical revocation default policy disabled | registry | REFUSAL/REFUSAL/BOTH | REFUSED | HISTORICAL_POLICY_DISABLED | none | refused | refused | §7.3 | Verify: default policy disabled -> refused |
| T20-R4-N39 | Calibration artifact substitution | calibration | REFUSAL/REFUSAL/BOTH | REFUSED | CALIBRATION_ARTIFACT_MISMATCH | none | refused | refused | §5 | Verify: Calibration artifact substitution |
| T20-R4-N40 | Warning registry coverage control | registry | PASS/INFO/BOTH | QUALIFIED | WARN_ALL_COVERAGE | per status | issued | qualified | §2 | Verify: Warning registry coverage control |
| T20-R4-N41 | EV currency direction error | EV | REFUSAL/REFUSAL/BOTH | REFUSED | EV_CURRENCY_DIRECTION_ERROR | none | refused | refused | §5 | Verify: EV currency direction error |
| T20-R4-N42 | EV tolerance boundary | EV | REFUSAL/REFUSAL/BOTH | REFUSED | EV_TOLERANCE_BOUNDARY | none | refused | refused | §5 | Verify: EV tolerance boundary |
| T20-R4-N43 | EV required/optional component combination | EV | REFUSAL/REFUSAL/BOTH | REFUSED | EV_REQUIRED_OPTIONAL | none | refused | refused | §5 | Verify: EV required/optional component combination |
| T20-R4-N44 | Canonicalization conformance vector pass | canonicalization | PASS/INFO/BOTH | QUALIFIED | CANONICALIZATION_VECTOR_PASS | per status | issued | qualified | §3 | Verify: Canonicalization conformance vector pass |
| T20-R4-N45 | Enterprise-only invalid EV branch | EV | UNCONDITIONAL/UNCONDITIONAL/ENTERPRISE | REFUSED | EV_BRIDGE_MISMATCH | none | refused | refused | §5 | Verify: Enterprise-only invalid EV branch |


| T20-R4-N46 | Gate-results tamper after signing | signature | REFUSAL/REFUSAL/BOTH | REFUSED | GATE_RESULTS_MISMATCH | none | refused | refused | §3 | Verify: Gate-results tamper after signing |
All consumers (API, batch, renderer, reporting/export) MUST call the single `FinalQualificationVerifier.verify()` API; no consumer may implement its own verification or infer qualification from solver status.

## 7.1 Fail-closed rules

Unknown code/severity/category/classification, malformed/duplicate codes,
missing required fields, unsupported canonicalization, unknown enum, invalid
registry/root/snapshot, expired context, and replay all MUST result in
`REFUSED` or `UNKNOWN_*`; no default severity and no permissive fallback.

## 7.2 Versioning and compatibility

Only exact supported schema/canonicalization/contract versions are accepted.
Downgrade, rollback, cross-version fallback, or silent migration is prohibited;
migration requires re-issuance under a supported version. Historical
verification uses the exact signed version and registry snapshot.

| T20-R4-N47 | Calibration artifact rollback | calibration | REFUSAL/REFUSAL/BOTH | REFUSED | CALIBRATION_ROLLBACK | none | refused | refused | §6.1 | Verify: Calibration artifact rollback |
## 7.3 Revision 5 amendments

### 7.3.1 Historical revocation policy (P0-01)

Default `ALLOW_HISTORICAL_AFTER_REVOCATION=false`: historical cryptographic
validity is retained, but qualification is `REFUSED` (`HISTORICAL_POLICY_DISABLED`,
N38). Explicit `ALLOW_HISTORICAL_AFTER_REVOCATION=true` plus non-expired context,
issuance before revocation, and no compromise yields `QUALIFIED` (`HISTORICAL_POLICY_ENABLED`,
N48). Missing policy → `HISTORICAL_POLICY_MISSING` (N72); conflicting signals →
`HISTORICAL_SIGNAL_CONFLICT` (N73); revocation before issuance →
`REVOCATION_BEFORE_ISSUANCE` (N74); compromise before verification/issuance →
`COMPROMISE_BEFORE_VERIFICATION`/`COMPROMISE_BEFORE_ISSUANCE` (N75/N76);
revocation after issuance default → `REVOCATION_AFTER_ISSUANCE` (N77). No
implicit/environment default can enable historical qualification.

### 7.3.2 Conflicting signed snapshots (P1-01)

State machine: `NO_CONFLICT` → `QUARANTINED` on two valid threshold-signed
snapshots with same sequence/different hash or broken previous-hash chain. In
`QUARANTINED`, neither snapshot is accepted; all qualification is `REFUSED`
(`REGISTRY_QUARANTINE`, N49). Resolution payload: `resolution_sequence` greater
than both sequences, `snapshot_hash`, 2-of-3 root signatures, `reason`, domain
`uve:registry:v4`. Valid → `RESOLVED`/`REGISTRY_RESOLUTION_VALID` (N50);
invalid/replayed/stale → `REGISTRY_RESOLUTION_INVALID`/`REPLAY`/`STALE`
(N51/N52/N53); restart while quarantined → `REGISTRY_CONFLICT_UNRESOLVED` (N54);
new conflict during resolution → `REGISTRY_QUARANTINE`. No root/owner
discretionary choice; no last-write-wins.

### 7.3.3 Root schemas and duplicate signer (P1-02/P1-03)

`TrustAnchorManifest` fields: `manifest_version`, `threshold=2`, `root_keys`
(3 records), `manifest_hash`, two independent root signatures, `not_before`,
`not_after`. `RootTransition` fields: `from_manifest_hash`, `to_manifest_hash`,
`sequence`, two old-root signatures, two new-root signatures, `reason`
(`REPLACEMENT|RECOVERY|COMPROMISE|EMERGENCY`), domain. All fields required;
unknown/replayed/expired/conflicting → `ROOT_TRANSITION_*`; duplicate signer
identity → `ROOT_DUPLICATE_SIGNER` (N55/N78), threshold invalid → N68. Valid
transition N65, recovery N66, compromise/emergency N67, replay N69, expired N70,
conflict N71.

### 7.3.4 Registry semantic completeness (P1-04)

Every registry row’s `Trigger` is its deterministic predicate; non-control codes
have code-specific triggers. Control/success code predicates: `FQE_VERIFIED`=valid
envelope; `STATE_BLOCK`=prior blocking gate; `NO_PROMOTION`=no approximate→qualified
promotion; `ENTERPRISE_ONLY_APPROXIMATE`=enterprise-only approximate;
`EV_VERIFIED`=bridge verified; `EV_VERIFIED_ZERO`=zero with evidence;
`EV_VERIFIED_PPS`=per-share verified; `BASE_IDENTICAL`/`REPRO_IDENTICAL`=deterministic
equality; `INDUSTRY_*`=sector policy; `CALIBRATION_VALID`=artifact hash/version/
approval; `MIGRATION_VALID`=schema valid; `CUTOFF_VALID`=timestamps valid;
`HARNESS_*`=old defect detected; `KEY_ROTATED_HISTORICAL_VALID`/`HISTORICAL_VALID`=
historical validity; `ROOT_ROTATION_VALID`=root transition valid;
`CANONICALIZATION_VERSION_SUPPORTED`=exact supported version; `REGISTRY_COMPLETE`/
`WARN_ALL_COVERAGE`=coverage controls. Consumer behavior/precedence follows §2.0;
section is the matrix row’s section.

### 7.3.5 Warning enumeration (P1-05)

Events: `code`, `gate`, `severity`, `scope`, `source`, `evidence_id`. Deduplicate
by `(code, gate, scope, source, evidence_id)`, map to immutable code, sort by
code/gate/scope, build canonical set. N35 input = expected condition set; N40
input = observed event set; both assert `observed_warning_codes ==
expected_warning_codes`. Omitted/extra/reordered/duplicate/unknown/suppressed/
escalated → `WARNING_SET_*` (N56–N60); valid N61.

### 7.3.6 Domain vectors V17/V18 (P1-06)

| Vector | Domain | Canonical bytes | SHA256 |
|---|---|---|---|
| V17 | `uve:context:v4` | `{"context_id":"ctx-1","cutoff":"2026-11-24T00:00:00.000000Z","ticker":"AAPL"}` | `e3ae17b0000c733daca6656773a2873f75ba79abff58a589e89874eb7dbb459d` |
| V18 | `uve:registry:v4` | `{"registry_version":"2026-11-24","sequence":1}` | `bef72efee08994d20336396de9b230e7f7ca05991311d3191bcbc063646933a0` |

FQE/context/registry domains MUST NOT be interchangeable; cross-domain →
`CROSS_DOMAIN_REJECTED` (N64).

### 7.3.7 EV-015 amendment (P1-07)

Original `T20-R2-EV-015` used `ENTERPRISE` scope while testing per-share validity.
Revised scope: `PER_SHARE`; reason: per-share is independently valid and
enterprise-only is a separate request. Affected section §5.5 and row
`T20-R2-EV-015`; enterprise-only branch is `T20-R4-N45` (REFUSED). The original
row is preserved by ID; the amendment is explicit and cannot create false
enterprise-only qualification.

### 7.3.8 Counts

Revision 5 preserves all 235 Revision 4 IDs and adds 31 new IDs (N48–N78), for
266 total rows. Registry: 129 Revision 4 codes + 31 new codes = 160. V1–V16
remain unchanged; V17/V18 are added.

| T20-R4-N48 | Historical policy explicitly enabled | registry | PASS/INFO/BOTH | QUALIFIED | HISTORICAL_POLICY_ENABLED | per status | issued | historical-qualified | §7.3 | Verify: Historical policy explicitly enabled |
| T20-R4-N49 | Conflicting snapshots quarantined | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_QUARANTINE | none | refused | refused | §7.3 | Verify: Conflicting snapshots quarantined |
| T20-R4-N50 | Valid root resolution | registry | PASS/INFO/BOTH | QUALIFIED | REGISTRY_RESOLUTION_VALID | per status | issued | qualified | §7.3 | Verify: Valid root resolution |
| T20-R4-N51 | Invalid resolution signatures | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_RESOLUTION_INVALID | none | refused | refused | §7.3 | Verify: Invalid resolution signatures |
| T20-R4-N52 | Resolution replay | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_RESOLUTION_REPLAY | none | refused | refused | §7.3 | Verify: Resolution replay |
| T20-R4-N53 | Stale resolution sequence | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_RESOLUTION_STALE | none | refused | refused | §7.3 | Verify: Stale resolution sequence |
| T20-R4-N54 | Restart while conflict unresolved | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_CONFLICT_UNRESOLVED | none | refused | refused | §7.3 | Verify: Restart while conflict unresolved |
| T20-R4-N55 | Duplicate signer identity | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_DUPLICATE_SIGNER | none | refused | refused | §7.3 | Verify: Duplicate signer identity |
| T20-R4-N56 | Warning set incomplete | warning | REFUSAL/REFUSAL/BOTH | REFUSED | WARNING_SET_INCOMPLETE | none | refused | refused | §7.3 | Verify: Warning set incomplete |
| T20-R4-N57 | Warning set extra | warning | REFUSAL/REFUSAL/BOTH | REFUSED | WARNING_SET_EXTRA | none | refused | refused | §7.3 | Verify: Warning set extra |
| T20-R4-N58 | Non-canonical serialization order | warning | REFUSAL/REFUSAL/BOTH | REFUSED | WARNING_SET_ORDER | none | refused | refused | §7.3 | Verify: non-canonical raw serialization |
| T20-R4-N59 | Warning set duplicate | warning | REFUSAL/REFUSAL/BOTH | REFUSED | WARNING_SET_DUPLICATE | none | refused | refused | §7.3 | Verify: Warning set duplicate |
| T20-R4-N60 | Warning set unknown | warning | REFUSAL/REFUSAL/BOTH | REFUSED | WARNING_SET_UNKNOWN | none | refused | refused | §7.3 | Verify: Warning set unknown |
| T20-R4-N61 | Warning set valid | warning | PASS/INFO/BOTH | QUALIFIED | WARNING_SET_VALID | per status | issued | qualified | §7.3 | Verify: Warning set valid |
| T20-R4-N62 | V17 context domain | canonicalization | PASS/INFO/BOTH | QUALIFIED | CONTEXT_DOMAIN_VALID | per status | issued | qualified | §7.3 | Verify: V17 context domain |
| T20-R4-N63 | V18 registry domain | canonicalization | PASS/INFO/BOTH | QUALIFIED | REGISTRY_DOMAIN_VALID | per status | issued | qualified | §7.3 | Verify: V18 registry domain |
| T20-R4-N64 | Cross-domain signature | canonicalization | REFUSAL/REFUSAL/BOTH | REFUSED | CROSS_DOMAIN_REJECTED | none | refused | refused | §7.3 | Verify: Cross-domain signature |
| T20-R4-N65 | Valid root transition | root | PASS/INFO/BOTH | QUALIFIED | ROOT_TRANSITION_VALID | per status | issued | qualified | §7.3 | Verify: Valid root transition |
| T20-R4-N66 | Valid root recovery | root | PASS/INFO/BOTH | QUALIFIED | ROOT_RECOVERY_VALID | per status | issued | qualified | §7.3 | Verify: Valid root recovery |
| T20-R4-N67 | Root compromise emergency | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_COMPROMISE_EMERGENCY | none | refused | refused | §7.3 | Verify: Root compromise emergency |
| T20-R4-N68 | Invalid root threshold | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_THRESHOLD_INVALID | none | refused | refused | §7.3 | Verify: Invalid root threshold |
| T20-R4-N69 | Replayed root transition | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_TRANSITION_REPLAY | none | refused | refused | §7.3 | Verify: Replayed root transition |
| T20-R4-N70 | Expired root transition | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_TRANSITION_EXPIRED | none | refused | refused | §7.3 | Verify: Expired root transition |
| T20-R4-N71 | Conflicting root transitions | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_TRANSITION_CONFLICT | none | refused | refused | §7.3 | Verify: Conflicting root transitions |
| T20-R4-N72 | Missing historical policy | historical | REFUSAL/REFUSAL/BOTH | REFUSED | HISTORICAL_POLICY_MISSING | none | refused | refused | §7.3 | Verify: Missing historical policy |
| T20-R4-N73 | Conflicting historical signals | historical | REFUSAL/REFUSAL/BOTH | REFUSED | HISTORICAL_SIGNAL_CONFLICT | none | refused | refused | §7.3 | Verify: Conflicting historical signals |
| T20-R4-N74 | Revocation before issuance | historical | REFUSAL/REFUSAL/BOTH | REFUSED | REVOCATION_BEFORE_ISSUANCE | none | refused | refused | §7.3 | Verify: Revocation before issuance |
| T20-R4-N75 | Compromise before verification | historical | REFUSAL/REFUSAL/BOTH | REFUSED | COMPROMISE_BEFORE_VERIFICATION | none | refused | refused | §7.3 | Verify: Compromise before verification |
| T20-R4-N76 | Compromise before issuance | historical | REFUSAL/REFUSAL/BOTH | REFUSED | COMPROMISE_BEFORE_ISSUANCE | none | refused | refused | §7.3 | Verify: Compromise before issuance |
| T20-R4-N77 | Revocation after issuance default | historical | REFUSAL/REFUSAL/BOTH | REFUSED | REVOCATION_AFTER_ISSUANCE | none | refused | refused | §7.3 | Verify: Revocation after issuance default |
| T20-R4-N78 | Duplicate signer alternate encoding | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_DUPLICATE_SIGNER | none | refused | refused | §7.3 | Verify: Duplicate signer alternate encoding |
| T20-R4-N79 | Legacy historical policy code under default | historical | REFUSAL/REFUSAL/BOTH | REFUSED | HISTORICAL_REVOCATION_POLICY | none | refused | refused | §7.4 | Verify: Legacy historical policy code under default |
| T20-R4-N80 | Code/status invariant passes | registry | PASS/INFO/BOTH | QUALIFIED | INVARIANT_PASS | per status | issued | qualified | §7.4 | Verify: invariant pass |
| T20-R4-N81 | Root schema unknown field | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_SCHEMA_UNKNOWN_FIELD | none | refused | refused | §7.5 | Verify: Root schema unknown field |
| T20-R4-N82 | Root schema missing field | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_SCHEMA_MISSING_FIELD | none | refused | refused | §7.5 | Verify: Root schema missing field |
| T20-R4-N83 | Root schema wrong type | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_SCHEMA_WRONG_TYPE | none | refused | refused | §7.5 | Verify: Root schema wrong type |
| T20-R4-N84 | Root signature invalid | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_SIGNATURE_INVALID | none | refused | refused | §7.5 | Verify: Root signature invalid |
| T20-R4-N85 | Root schema expired/replayed | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_SCHEMA_EXPIRED | none | refused | refused | §7.5 | Verify: Root schema expired/replayed |
| T20-R4-N86 | Third conflict before authorization | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_THIRD_CONFLICT_BEFORE_AUTH | none | refused | refused | §7.6 | Verify: Third conflict before authorization |
| T20-R4-N87 | Third conflict after authorization before commit | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_THIRD_CONFLICT_AFTER_AUTH | none | refused | refused | §7.6 | Verify: Third conflict after authorization before commit |
| T20-R4-N88 | Third conflict simultaneous with commit | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_THIRD_CONFLICT_COMMIT_RACE | none | refused | refused | §7.6 | Verify: Third conflict simultaneous with commit |
| T20-R4-N89 | N35 exact warning set | warning | PASS/INFO/BOTH | QUALIFIED | WARNING_SET_N35_EXACT | per status | issued | qualified | §7.7 | Verify: N35 exact warning set |
| T20-R4-N90 | N40 exact warning set | warning | PASS/INFO/BOTH | QUALIFIED | WARNING_SET_N40_EXACT | per status | issued | qualified | §7.7 | Verify: N40 exact warning set |
| T20-R4-N91 | ComponentResult allowed enum | EV | PASS/INFO/BOTH | QUALIFIED | COMPONENT_STATUS_VALID | per status | issued | qualified | §7.8 | Verify: ComponentResult allowed enum |
| T20-R4-N92 | ComponentResult unknown enum | EV | REFUSAL/REFUSAL/BOTH | REFUSED | COMPONENT_STATUS_UNKNOWN | none | refused | refused | §7.8 | Verify: ComponentResult unknown enum |
## 7.4 Revision 6 amendments

### 7.4.1 N38 and global code/status invariant (P0-01)

N38 now carries only `HISTORICAL_POLICY_DISABLED` and is `REFUSED`. The legacy
code `HISTORICAL_REVOCATION_POLICY` is retained as an immutable refusal alias
with registry effect `REFUSED` and is exercised by N79. Global invariant:

| Code final effect | Permitted row final status |
|---|---|
| REFUSED | REFUSED |
| QUALIFIED | QUALIFIED or QUALIFIED_ENTERPRISE_ONLY |
| APPROXIMATE | APPROXIMATE |
| NOT_APPLICABLE | NOT_APPLICABLE |
| INFO/control | must be compatible with row; no contradiction |

A code with a QUALIFIED effect in a REFUSED row, a REFUSED code in a QUALIFIED
row, a blocking code in a warning-only row, or a warning-only code used as a
blocking result is invalid. The consistency test N80 runs over all 280 rows and
fails closed with `CODE_STATUS_INVARIANT` if violated.

### 7.4.2 Closed root schemas (P1-01)

`TrustAnchorManifest` fields: `manifest_version` (string, required, non-null),
`threshold` (int=2, required), `root_keys` (3 records, required),
`manifest_hash` (SHA256, required), `signatures` (2 independent signatures,
required), `not_before`/`not_after` (UTC, required). `RootTransition` fields:
`from_manifest_hash`, `to_manifest_hash`, `sequence` (monotonic int), two old-root
signatures, two new-root signatures, `reason` enum
`REPLACEMENT|RECOVERY|COMPROMISE|EMERGENCY`, `domain` `uve:registry:v4`. Recovery,
compromise, and emergency payloads use the same required fields plus
`compromised_at`/`emergency_reason` and owner authorization. Canonical JSON V1
applies; unknown fields, missing required fields, explicit null, duplicate fields,
wrong types, invalid IDs/timestamps/sequences/signatures/threshold, expiry, and
replay → `ROOT_SCHEMA_UNKNOWN_FIELD`/`ROOT_SCHEMA_MISSING_FIELD`/
`ROOT_SCHEMA_WRONG_TYPE`/`ROOT_SIGNATURE_INVALID`/`ROOT_SCHEMA_EXPIRED`/
`ROOT_THRESHOLD_INVALID`; tests N81–N85 and N68.

### 7.4.3 Third conflicting snapshot races (P1-02)

If a third conflicting snapshot arrives before resolution authorization → N86
`REGISTRY_THIRD_CONFLICT_BEFORE_AUTH`; after authorization but before commit →
N87 `REGISTRY_THIRD_CONFLICT_AFTER_AUTH`; simultaneously with commit → N88
`REGISTRY_THIRD_CONFLICT_COMMIT_RACE`. In all cases the third snapshot is
quarantined, the pending resolution is invalidated, no snapshot becomes active,
the sequence does not advance, a new 2-of-3 resolution is required, restart
remains `QUARANTINED`, and consumer status is `REFUSED`; no FQE.

### 7.4.4 Exact N35/N40 warning assertions (P1-03)

N35 input = expected warning event list derived from the complete condition set;
N40 input = observed warning event list. Both compute canonical sets by
`(code, gate, scope, source, evidence_id)`, deduplicate, map to registry codes,
and assert `expected_warning_codes == observed_warning_codes`; ordering is
lexicographic by code/gate/scope. N89/N90 assert the exact sets; N56–N61 cover
missing/extra/reordered/duplicate/unknown/valid events. Any mismatch fails closed
with `WARNING_SET_*`.

### 7.4.5 ComponentResult closed enum (P2-01)

`ComponentResult.status` is the closed enum `PASS`, `CONDITIONAL`, `BLOCK`.
`PASS` requires no blocking codes; `CONDITIONAL` requires at least one conditional
code and no blocking code; `BLOCK` requires at least one blocking code and null
normalized value. Unknown value → `COMPONENT_STATUS_UNKNOWN`, `REFUSED`; tests
N91 (allowed) and N92 (unknown). Serialization uses the exact enum strings.

### 7.4.6 N38 amendment log (P2-02)

- Revision 4: N38 `QUALIFIED` with `HISTORICAL_REVOCATION_POLICY`.
- Revision 5: N38 `REFUSED` but still included the QUALIFIED-effect code.
- Sixth review: cross-section contradiction.
- Revision 6: N38 code set reduced to `HISTORICAL_POLICY_DISABLED`; legacy code
  changed to `REFUSED` and moved to N79; global invariant N80 added.
- Affected rows: N38, N79, N80; affected sections §7.3.1 and §7.4.1.
- No false qualification: default policy has no QUALIFIED-effect code; N48 is
  the only explicit policy-enabled qualification.

### 7.4.7 Counts

Revision 6 preserves all 266 Revision 5 IDs and adds 14 new IDs (N79–N92), for
280 total rows. Registry: 160 Revision 5 codes + 13 new codes = 173. V1–V18 are
unchanged.

| T20-R4-N93 | Invariant pass | invariant | PASS/INFO/BOTH | QUALIFIED | INVARIANT_PASS | per status | issued | qualified | §7.5 | Verify: Invariant pass |
| T20-R4-N94 | Single invariant failure | invariant | REFUSAL/REFUSAL/BOTH | REFUSED | INVARIANT_FAILURE | none | refused | refused | §7.5 | Verify: Single invariant failure |
| T20-R4-N95 | Multiple invariant failures | invariant | REFUSAL/REFUSAL/BOTH | REFUSED | INVARIANT_FAILURE | none | refused | refused | §7.5 | Verify: Multiple invariant failures |
| T20-R4-N96 | Unknown invariant code | invariant | REFUSAL/REFUSAL/BOTH | REFUSED | INVARIANT_UNKNOWN | none | refused | refused | §7.5 | Verify: Unknown invariant code |
| T20-R4-N97 | Missing invariant result | invariant | REFUSAL/REFUSAL/BOTH | REFUSED | INVARIANT_MISSING | none | refused | refused | §7.5 | Verify: Missing invariant result |
| T20-R4-N98 | Contradictory invariant outcomes | invariant | REFUSAL/REFUSAL/BOTH | REFUSED | INVARIANT_CONTRADICTION | none | refused | refused | §7.5 | Verify: Contradictory invariant outcomes |
| T20-R4-N99 | Root duplicate JSON key | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_DUPLICATE_KEY | none | refused | refused | §7.5 | Verify: Root duplicate JSON key |
| T20-R4-N100 | Root invalid encoding | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_INVALID_ENCODING | none | refused | refused | §7.5 | Verify: Root invalid encoding |
| T20-R4-N101 | Legacy aggregate invalid timestamp (deprecated; non-normative) | root | PASS/INFO/BOTH | NOT_APPLICABLE | ROOT_INVALID_TIMESTAMP | n/a | not applicable | descriptor only | §7.8.1 | Verify: legacy aggregate is not emitted |
| T20-R4-N102 | Root sequence rollback | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_SEQUENCE_ROLLBACK | none | refused | refused | §7.5 | Verify: Root sequence rollback |
| T20-R4-N103 | Third conflict followed by crash | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_RACE_CRASH | none | refused | refused | §7.5 | Verify: Third conflict followed by crash |
| T20-R4-N104 | Restart after quarantine | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_RACE_RESTART | none | refused | refused | §7.5 | Verify: Restart after quarantine |
| T20-R4-N105 | Duplicate third snapshot delivery | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_RACE_DUPLICATE_DELIVERY | none | refused | refused | §7.5 | Verify: Duplicate third snapshot delivery |
| T20-R4-N106 | Reordered snapshot delivery | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_RACE_REORDER | none | refused | refused | §7.5 | Verify: Reordered snapshot delivery |
| T20-R4-N107 | Stale authorization commit | registry | REFUSAL/REFUSAL/BOTH | REFUSED | REGISTRY_RACE_STALE_AUTH | none | refused | refused | §7.5 | Verify: Stale authorization commit |
| T20-R4-N108 | Exact warning set match | warning | PASS/INFO/BOTH | QUALIFIED | WARNING_SET_EXACT_MATCH | per status | issued | qualified | §7.5 | Verify: Exact warning set match |
| T20-R4-N109 | One warning to multiple codes | warning | REFUSAL/REFUSAL/BOTH | REFUSED | WARNING_SET_MULTI_CODE | none | refused | refused | §7.5 | Verify: One warning to multiple codes |
| T20-R4-N110 | Multiple warnings to one code | warning | REFUSAL/REFUSAL/BOTH | REFUSED | WARNING_SET_MULTI_EVENT | none | refused | refused | §7.5 | Verify: Multiple warnings to one code |
| T20-R4-N111 | Duplicate identity conflicting payload | warning | REFUSAL/REFUSAL/BOTH | REFUSED | WARNING_SET_CONFLICTING_PAYLOAD | none | refused | refused | §7.5 | Verify: Duplicate identity conflicting payload |
| T20-R4-N112 | Null ComponentResult status | EV | REFUSAL/REFUSAL/BOTH | REFUSED | COMPONENT_STATUS_NULL | none | refused | refused | §7.5 | Verify: Null ComponentResult status |
| T20-R4-N113 | Cross-field inconsistent ComponentResult | EV | REFUSAL/REFUSAL/BOTH | REFUSED | COMPONENT_STATUS_CROSS_FIELD | none | refused | refused | §7.5 | Verify: Cross-field inconsistent ComponentResult |
## 7.5 Revision 7 amendments

### 7.5.1 N80 invariant pass/failure semantics (P1-01/P2-01/P2-02)

`CODE_STATUS_INVARIANT` is retained only as the N80 **pass** control indicator
(CONTROL/INFO/QUALIFIED). It never represents failure. Failure outcomes are
`INVARIANT_FAILURE` (REFUSED), `INVARIANT_UNKNOWN` (REFUSED),
`INVARIANT_MISSING` (REFUSED), and `INVARIANT_CONTRADICTION` (REFUSED).
`INVARIANT_PASS` (INFO/QUALIFIED) is the explicit pass code. Multiple failures
aggregate under `INVARIANT_FAILURE`; the evaluator reports all violated row IDs,
sets final status REFUSED, FQE none, consumer refused. Unknown invariant codes,
missing results, and contradictory outcomes fail closed. Tests N93 (pass), N94
(single), N95 (multiple), N96 (unknown), N97 (missing), N98 (contradictory).

### 7.5.2 Closed root schemas (P1-02/P1-03)

All root objects use Canonical JSON V1, Ed25519 signatures (algorithm id
`Ed25519`), base64url public keys/signatures, and domain `uve:registry:v4`.

| Object | Field | Type | Required | Nullable | Validation / rejection |
|---|---|---|---|---|---|
| TrustAnchorManifest | manifest_version | string | yes | no | exact `1`; unknown -> ROOT_SCHEMA_UNKNOWN_FIELD |
| TrustAnchorManifest | threshold | int | yes | no | exactly 2; otherwise ROOT_THRESHOLD_INVALID |
| TrustAnchorManifest | root_keys | array of RootKeyRecord | yes | no | exactly 3 unique root_ids; duplicates -> ROOT_DUPLICATE_SIGNER |
| TrustAnchorManifest | manifest_hash | SHA256 hex | yes | no | lowercase 64 hex; invalid -> ROOT_SCHEMA_WRONG_TYPE |
| TrustAnchorManifest | signatures | array of Signature | yes | no | exactly 2 independent signers; invalid -> ROOT_SIGNATURE_INVALID |
| TrustAnchorManifest | not_before/not_after | UTC RFC3339 | yes | no | `YYYY-MM-DDTHH:MM:SS.ffffffZ`; invalid -> ROOT_TS_MISSING/ROOT_TS_NULL/ROOT_TS_TYPE/ROOT_TS_LEXICAL/ROOT_TS_CALENDAR/ROOT_TS_TIMEZONE/ROOT_TS_NONCANONICAL (exact per §7.8.1; legacy aggregate deprecated) |
| RootKeyRecord | root_id | string | yes | no | 1..64 ASCII `[A-Za-z0-9._-]`; invalid -> ROOT_SCHEMA_WRONG_TYPE |
| RootKeyRecord | public_key | base64url | yes | no | Ed25519 32-byte key; invalid -> ROOT_SCHEMA_WRONG_TYPE |
| RootKeyRecord | not_before/not_after | UTC RFC3339 | yes | no | validity window; expired -> ROOT_SCHEMA_EXPIRED |
| RootTransition | from_manifest_hash/to_manifest_hash | SHA256 hex | yes | no | must match current/next; otherwise ROOT_TRANSITION_CONFLICT |
| RootTransition | sequence | int | yes | no | strictly greater than current; rollback -> ROOT_SEQUENCE_ROLLBACK |
| RootTransition | old_signatures/new_signatures | array of Signature | yes | no | 2-of-3 each; duplicate signer -> ROOT_DUPLICATE_SIGNER |
| RootTransition | reason | enum | yes | no | REPLACEMENT/RECOVERY/COMPROMISE/EMERGENCY; unknown -> ROOT_SCHEMA_WRONG_TYPE |
| Recovery/Compromise/Emergency | compromised_at/emergency_reason | UTC/string | yes for those reasons | no | required; missing -> ROOT_SCHEMA_MISSING_FIELD |

Duplicate JSON keys -> ROOT_DUPLICATE_KEY; unknown fields ->
ROOT_SCHEMA_UNKNOWN_FIELD; missing required -> ROOT_SCHEMA_MISSING_FIELD; explicit
null in non-nullable -> ROOT_SCHEMA_WRONG_TYPE; invalid UTF-8/Unicode ->
ROOT_INVALID_ENCODING; invalid timestamp -> ROOT_TS_MISSING/ROOT_TS_NULL/ROOT_TS_TYPE/ROOT_TS_LEXICAL/ROOT_TS_CALENDAR/ROOT_TS_TIMEZONE/ROOT_TS_NONCANONICAL; sequence
rollback -> ROOT_SEQUENCE_ROLLBACK; replay -> ROOT_SCHEMA_EXPIRED. Validation
order is: canonical parse, duplicate-key, unknown-field, required/null/type,
identifier/encoding, timestamp, sequence, signatures/threshold, replay. The
validator returns the deterministic complete ordered error set, not first-error
only. Tests N81–N85, N99–N102, N68.

### 7.5.3 Third-conflict race contract (P1-04)

Each snapshot has `snapshot_id`, `sequence`, `snapshot_hash`, and
`state_version`. Registry state is a monotonic `state_version`; authorization is
bound to `(snapshot_id, sequence, state_version)`. Commit uses compare-and-swap
on `state_version` and the authorized snapshot hash; a mismatch invalidates the
authorization. Quarantine is persisted in the replay store before returning.

| Case | Event | Outcome | Code | Test |
|---|---|---|---|---|
| A | third conflict before authorization | quarantine, no active snapshot | REGISTRY_THIRD_CONFLICT_BEFORE_AUTH | N86 |
| B | after authorization before commit | invalidate pending auth, quarantine | REGISTRY_THIRD_CONFLICT_AFTER_AUTH | N87 |
| C | concurrent with commit | commit loses CAS, quarantine | REGISTRY_THIRD_CONFLICT_COMMIT_RACE | N88 |
| D | conflict then crash | persisted quarantine on restart | REGISTRY_RACE_CRASH | N103 |
| E | restart after quarantine | remain quarantined | REGISTRY_RACE_RESTART | N104 |
| F | duplicate third delivery | idempotent same snapshot_id/hash | REGISTRY_RACE_DUPLICATE_DELIVERY | N105 |
| G | reordered delivery | canonical order by sequence, no commit | REGISTRY_RACE_REORDER | N106 |
| H | stale authorization commit | CAS rejects obsolete state_version | REGISTRY_RACE_STALE_AUTH | N107 |

All cases REFUSED, no FQE, consumer refused; a new resolution requires a
sequence greater than every observed snapshot and fresh 2-of-3 signatures.

### 7.5.4 Exact warning-set examples (P1-05)

Warning identity is `(code, gate, scope, source, evidence_id)`. Expected and
observed events are deduplicated, mapped to registry codes, and compared as sets
`expected_warning_codes == observed_warning_codes`; ordering is normalized, not
used for equality. Examples:

| Case | Expected | Observed | Result |
|---|---|---|---|
| exact | `{W1,W2}` | `{W1,W2}` | PASS (N108) |
| missing | `{W1,W2}` | `{W1}` | WARNING_SET_INCOMPLETE (N56) |
| extra | `{W1}` | `{W1,W2}` | WARNING_SET_EXTRA (N57) |
| reordered same set | `{W1,W2}` | `{W2,W1}` | PASS after normalization (N108); non-canonical serialization is N58 |
| duplicate | `{W1}` | `{W1,W1}` | WARNING_SET_DUPLICATE (N59) |
| unknown | `{W1}` | `{W1,W9}` | WARNING_SET_UNKNOWN (N60) |
| one event multiple codes | `{W1}` | `{W1,W2}` from one event | WARNING_SET_MULTI_CODE (N109) |
| multiple events one code | `{W1}` | one code from two events | WARNING_SET_MULTI_EVENT (N110) |
| conflicting payload | `{W1}` | duplicate identity different payload | WARNING_SET_CONFLICTING_PAYLOAD (N111) |

N35 expected set and N40 observed set are the canonical sets; N89/N90 assert
their exact values. No count-only or subset comparison is permitted.

### 7.5.5 ComponentResult authoritative enum (P1-06)

§5.4.3’s `status: string` is superseded. The single authoritative definition is
`ComponentStatus = PASS | CONDITIONAL | BLOCK`. `PASS` requires no blocking code;
`CONDITIONAL` requires a conditional code and no blocking code; `BLOCK` requires a
blocking code and null normalized value. Unknown, missing, null, or cross-field
inconsistent status -> `COMPONENT_STATUS_UNKNOWN`/`COMPONENT_STATUS_NULL`/
`COMPONENT_STATUS_CROSS_FIELD`, REFUSED. All consumers and FQE boundaries use
this enum; no legacy string may be interpreted as PASS. Tests N91/N92/N112/N113.

### 7.5.6 Counts

Revision 7 preserves all 280 Revision 6 IDs and adds 21 new IDs (N93–N113), for
301 total rows. Registry: 173 Revision 6 codes + 20 new codes = 193. V1–V18 are
unchanged.

| T20-R4-N114 | Ed25519 valid signature | crypto | PASS/INFO/BOTH | QUALIFIED | ED25519_VALID | per status | issued | qualified | §7.6 | Verify: Ed25519 valid signature |
| T20-R4-N115 | Ed25519 invalid signature | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | ED25519_INVALID | none | refused | refused | §7.6 | Verify: Ed25519 invalid signature |
| T20-R4-N116 | Cross-context replay | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | CONTEXT_REPLAY | none | refused | refused | §7.6 | Verify: Cross-context replay |
| T20-R4-N117 | Unknown operation context | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | CONTEXT_UNKNOWN | none | refused | refused | §7.6 | Verify: Unknown operation context |
| T20-R4-N118 | Noncanonical Base64url | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | BASE64URL_INVALID | none | refused | refused | §7.6 | Verify: Noncanonical Base64url |
| T20-R4-N119 | Duplicate signer identity | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | SIGNATURE_DUPLICATE_SIGNER | none | refused | refused | §7.6 | Verify: Duplicate signer identity |
| T20-R4-N120 | Signature schema invalid | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | SIGNATURE_SCHEMA_INVALID | none | refused | refused | §7.6 | Verify: Signature schema invalid |
| T20-R4-N121 | Root multi-error precedence | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_ERROR_PRECEDENCE | none | refused | refused | §7.6 | Verify: Root multi-error precedence |
| T20-R4-N122 | Stale CAS/concurrent authorization | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_STALE_CONCURRENT | none | refused | refused | §7.6 | Verify: Stale CAS/concurrent authorization |
| T20-R4-N123 | Committed/refused transition replay | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_REPLAY | none | refused | refused | §7.6 | Verify: Committed/refused transition replay |
| T20-R4-N124 | Store unavailable/partial persistence | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_STORE_PARTIAL | none | refused | refused | §7.6 | Verify: Store unavailable/partial persistence |
| T20-R4-N125 | Exact warning example | warning | PASS/INFO/BOTH | QUALIFIED | WARNING_EXAMPLE_EXACT | per status | issued | qualified | §7.6 | Verify: Exact warning example |
| T20-R4-N126 | Invalid warning example | warning | REFUSAL/REFUSAL/BOTH | REFUSED | WARNING_EXAMPLE_INVALID | none | refused | refused | §7.6 | Verify: Invalid warning example |
| T20-R4-N127 | ComponentResult cross-section | EV | PASS/INFO/BOTH | QUALIFIED | COMPONENT_STATUS_CROSS_SECTION | per status | issued | qualified | §7.6 | Verify: ComponentResult cross-section |
| T20-R4-N128 | Single invariant pass indicator | invariant | PASS/INFO/BOTH | QUALIFIED | INVARIANT_PASS_SINGLE | per status | issued | qualified | §7.6 | Verify: Single invariant pass indicator |
| T20-R4-N129 | Presentation-order reorder | warning | PASS/INFO/BOTH | QUALIFIED | WARNING_ORDER_PRESENTATION | per status | issued | qualified | §7.6 | Verify: Presentation-order reorder |
| T20-R4-N130 | Authenticated sequence reorder | warning | REFUSAL/REFUSAL/BOTH | REFUSED | WARNING_ORDER_AUTHENTICATED | none | refused | refused | §7.6 | Verify: Authenticated sequence reorder |
## 7.6 Revision 8 protocol closure

### 7.6.1 Ed25519 signed-message protocol (P1-01)

Protocol version: `1`. Algorithm: RFC 8032 Ed25519, PureEdDSA; Ed25519ph and
Ed25519ctx are prohibited. Public key: 32 raw bytes, base64url unpadded (43
chars). Signature: 64 raw bytes, base64url unpadded (86 chars). Signed message
bytes are exactly:

```
UTF8("UVE") || 0x00 || UTF8("1") || 0x00 ||
UTF8(operation_id) || 0x00 ||
UTF8(key_id) || 0x00 ||
UTF8(protocol_domain) || 0x00 ||
UTF8(state_version_decimal) || 0x00 ||
UTF8(payload_sha256_hex)
```

`payload_sha256_hex` is lowercase SHA-256 of Canonical JSON V1 payload bytes.
`operation_id` is one of `root_transition`, `root_recovery`,
`root_compromise`, `emergency_revocation`. `protocol_domain` is
`uve:registry:v8`. Verification uses RFC 8032 §5.1.7 with the exact public key
and message above; no implicit key selection. RFC 8032 §7.1 published vectors are
the conformance source; no fabricated cryptographic digests are used here.
Rejections: wrong message/context/key/version -> ED25519_INVALID or
CONTEXT_REPLAY; malformed length -> ED25519_INVALID; N114/N115.

### 7.6.2 Cross-context replay protection (P1-02)

Each operation has a unique `operation_id` in the signed envelope. The same
payload under a different operation_id, state_version, key_id, or protocol_domain
is a different message and must fail verification. Unknown operation_id ->
CONTEXT_UNKNOWN. Recovery-as-transition, transition-as-emergency,
compromise-as-recovery, same-payload/different-context, same-signature/different-
state-version, and different-operation-id cases are all REFUSED. N116/N117.

### 7.6.3 Base64url canonicality (P1-03)

Alphabet: `A-Z a-z 0-9 - _`; unpadded; no whitespace; no `=`; maximum input
4096 chars. Public key length exactly 43; signature exactly 86; empty invalid.
Decode, then re-encode; re-encoded text must equal input byte-for-byte. Trailing
bits must be zero; non-zero trailing bits, padding, standard Base64 `+/`, invalid
characters, wrong length, whitespace, or empty -> BASE64URL_INVALID. All key and
signature fields use this same profile. N118.

### 7.6.4 Signature object and ordering (P1-04)

Signature object fields: `signer_id` (string 1..64 `[A-Za-z0-9._-]`, required,
non-null), `key_id` (string 1..64, required), `alg` (exact `Ed25519`, required),
`sig` (base64url 86 chars, required), `op_context` (closed operation id,
required), `state_version` (integer, required). Ordering is semantically
irrelevant and normalized by `(signer_id, key_id)` before threshold evaluation;
non-canonical order is accepted after normalization. Duplicate `signer_id` or
duplicate `key_id` -> SIGNATURE_DUPLICATE_SIGNER. Duplicate identical signatures
are deduplicated only after duplicate-signer rejection; conflicting signatures
from the same signer -> SIGNATURE_DUPLICATE_SIGNER. Missing/unknown/null/wrong-alg
-> SIGNATURE_SCHEMA_INVALID. Threshold is 2 distinct signer_ids among the three
root keys; duplicate identities cannot inflate threshold. N119/N120.

### 7.6.5 Root validation precedence (P1-05)

Stages in order: (1) input bytes/UTF-8, (2) JSON parse, (3) duplicate-key
rejection, (4) schema shape, (5) unknown-field, (6) required-field, (7)
type/nullability, (8) canonical representation, (9) identifier/timestamp, (10)
sequence/state-version, (11) signer uniqueness, (12) key authorization, (13)
signature verification, (14) threshold, (15) replay, (16) state transition.
The validator returns the complete ordered error set, not first-error only.
Highest-priority blocking error determines final status REFUSED; all errors are
retained for consumer. Codes: ROOT_DUPLICATE_KEY, ROOT_SCHEMA_UNKNOWN_FIELD,
ROOT_SCHEMA_MISSING_FIELD, ROOT_SCHEMA_WRONG_TYPE, ROOT_INVALID_ENCODING,
ROOT_TS_MISSING/ROOT_TS_NULL/ROOT_TS_TYPE/ROOT_TS_LEXICAL/ROOT_TS_CALENDAR/ROOT_TS_TIMEZONE/ROOT_TS_NONCANONICAL, ROOT_SEQUENCE_ROLLBACK, ROOT_SIGNATURE_INVALID,
ROOT_THRESHOLD_INVALID, ROOT_SCHEMA_EXPIRED. Multi-error vector N121.

### 7.6.6 CAS cases I–O and durable state (P1-06)

State is `(state_version, active_snapshot_hash, pending_authorization,
quarantine_set, replay_set)`, persisted via a durable journal. Authorization is
bound to `(snapshot_id, sequence, state_version, payload_hash)`. Commit is a CAS
on `state_version`; the journal record is written before acknowledgement; replay
and quarantine are written in the same journal transaction. Cases:

| Case | Event | CAS / state | Persisted result | Code | Test |
|---|---|---|---|---|---|
| I | stale CAS version | CAS fails | no change | CAS_STALE_CONCURRENT | N122 |
| J | concurrent authorization | one wins CAS; other fails | one auth consumed | CAS_STALE_CONCURRENT | N122 |
| K | replay committed transition | replay_set hit | no change | CAS_REPLAY | N123 |
| L | replay refused transition | replay_set hit | no change | CAS_REPLAY | N123 |
| M | replay store unavailable | fail closed | no commit | CAS_STORE_PARTIAL | N124 |
| N | quarantine store unavailable | fail closed | no commit | CAS_STORE_PARTIAL | N124 |
| O | partial persistence | journal recovery rolls back/incomplete | deterministic replay/refuse | CAS_STORE_PARTIAL | N124 |

No transition is accepted unless replay and quarantine guarantees are durable.
Crash before commit -> no state change; during persistence -> journal recovery;
after durable commit before acknowledgement -> retry returns committed result;
incomplete transaction -> rollback; stale authorization -> CAS_STALE_CONCURRENT.
All cases REFUSED where acceptance is not durably proven; no FQE.

### 7.6.7 Warning examples and N58 ordering (P1-07/P2-02)

Concrete examples: exact expected `{W1,W2}`, observed `{W1,W2}` -> PASS N125;
missing `{W1}` -> WARNING_SET_INCOMPLETE; extra `{W1,W2}` -> WARNING_SET_EXTRA;
duplicate `{W1,W1}` -> WARNING_SET_DUPLICATE; unknown `{W1,W9}` ->
WARNING_SET_UNKNOWN; malformed identity -> WARNING_EXAMPLE_INVALID N126;
one event -> multiple codes -> WARNING_SET_MULTI_CODE; multiple events -> one
code -> WARNING_SET_MULTI_EVENT; duplicate identity conflicting payload ->
WARNING_SET_CONFLICTING_PAYLOAD. Presentation order is normalized and irrelevant
(N129); authenticated sequence order is significant and changing it is
WARNING_ORDER_AUTHENTICATED (N130). N58 applies to non-canonical raw serialization,
not to a normalized presentation reorder.

### 7.6.8 ComponentResult single definition (P1-08)

§5.4.3’s `status: string` is removed. The sole authoritative definition is:
`ComponentStatus = PASS | CONDITIONAL | BLOCK`. `PASS` no blocking code;
`CONDITIONAL` conditional code/no blocking; `BLOCK` blocking code/null normalized
value. Missing/null/unknown/cross-field inconsistent -> COMPONENT_STATUS_UNKNOWN/
COMPONENT_STATUS_NULL/COMPONENT_STATUS_CROSS_FIELD, REFUSED. All consumers and
FQE use this enum; no legacy string may be interpreted as PASS. Cross-section
check N127; N91/N92/N112/N113 remain.

### 7.6.9 Single invariant pass indicator (P2-01)

`INVARIANT_PASS` is the sole pass outcome (INFO/QUALIFIED). `CODE_STATUS_INVARIANT`
is a category/control descriptor only and does not independently represent a
second pass outcome; N80 remains a control row, N93 uses INVARIANT_PASS.
INVARIANT_FAILURE/UNKNOWN/MISSING/CONTRADICTION remain REFUSED. N128 asserts the
single pass indicator.

### 7.6.10 Counts

Revision 8 preserves all 301 Revision 7 IDs and adds 17 new IDs (N114–N130), for
318 total rows. Registry: 193 Revision 7 codes + 17 new codes = 210. V1–V18 are
unchanged.

| T20-R4-N131 | CODE_STATUS_INVARIANT category descriptor | invariant | PASS/INFO/BOTH | NOT_APPLICABLE | CODE_STATUS_INVARIANT | n/a | not applicable | descriptor only | §7.7 | Verify: CODE_STATUS_INVARIANT category descriptor |
| T20-R4-N132 | RFC 8032 TEST 2 non-empty vector | crypto | PASS/INFO/BOTH | QUALIFIED | ED25519_VALID | per status | issued | qualified | §7.7 | Verify: RFC 8032 TEST 2 non-empty vector |
| T20-R4-N133 | RFC 8032 TEST 1 empty vector | crypto | PASS/INFO/BOTH | QUALIFIED | ED25519_VALID | per status | issued | qualified | §7.7 | Verify: RFC 8032 TEST 1 empty vector |
## 7.7 Revision 9 normative closure

### 7.7.1 RFC 8032 Ed25519 vectors (P1-01)

Primitive conformance uses RFC 8032 §7.1, PureEdDSA, Ed25519ph/Ed25519ctx
prohibited. TEST 1 (empty message):

- seed: `9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60`
- public key: `d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a`
- message: empty bytes
- signature: `e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155`
  `5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b`

TEST 2 (message `72`):

- seed: `4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb`
- public key: `3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c`
- message: `72`
- signature: `92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da`
  `085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00`

Verification procedure: reconstruct PKCS#8 Ed25519 private key from the seed,
sign the exact message, compare public key and signature bytes to the RFC values.
TEST 2 was independently re-executed with OpenSSL 3.5.9: signature and public key
matched. TEST 1 is transcribed from RFC 8032 §7.1; OpenSSL 3.5.9 refuses a
zero-length `pkeyutl -rawin` buffer, so the empty case is verified against the RFC
text, not re-executed. These are primitive RFC vectors, not application-envelope
vectors; the application envelope remains separately defined in §7.6.1.
N114/N115/N132/N133.

### 7.7.2 Closed Signature object (P1-02/P1-04)

Allowed fields exactly: `signer_id`, `key_id`, `alg`, `sig`, `op_context`,
`state_version`. All are required and non-nullable; `alg` is exactly `Ed25519`;
`sig` is 86-char unpadded Base64url; `op_context` is a closed operation id;
`state_version` is a non-negative integer. No optional fields, nested objects, or
extension fields are allowed. Unknown field, missing field, explicit null,
duplicate JSON key, nested object, wrong type, wrong algorithm, or invalid
signer/key identifier -> `SIGNATURE_SCHEMA_INVALID`. Extensions require a new
protocol version; they are not silently ignored.

Processing order: raw parse -> schema validation -> identity normalization ->
duplicate detection -> ordering -> key authorization -> signature verification ->
distinct-signer threshold. Identical duplicate entries are rejected (not
deduplicated into extra votes); same signer/different key, same key/different
signer, same signer/key/different signature, and malformed-plus-valid mixtures are
all `SIGNATURE_DUPLICATE_SIGNER` or `SIGNATURE_SCHEMA_INVALID`. Reordered valid
entries are normalized by `(signer_id,key_id)`; normalization cannot erase a
conflict. Threshold is 2 distinct authorized signer_ids; duplicate identities
never inflate it. N119/N120.

### 7.7.3 Complete root stage-to-result mapping (P1-03)

| Stage | Condition | Code | Status | FQE | Consumer | Aggregation | Mutation |
|---|---|---|---|---|---|---|---|
| 1 | bytes/UTF-8 invalid | ROOT_INVALID_ENCODING | REFUSED | none | refused | stop | none |
| 2 | JSON parse fail | ROOT_SCHEMA_WRONG_TYPE | REFUSED | none | refused | stop | none |
| 3 | duplicate JSON key | ROOT_DUPLICATE_KEY | REFUSED | none | refused | stop | none |
| 4 | schema shape invalid | ROOT_SCHEMA_WRONG_TYPE | REFUSED | none | refused | stop | none |
| 5 | unknown field | ROOT_SCHEMA_UNKNOWN_FIELD | REFUSED | none | refused | accumulate | none |
| 6 | missing required | ROOT_SCHEMA_MISSING_FIELD | REFUSED | none | refused | accumulate | none |
| 7 | type/null invalid | ROOT_SCHEMA_WRONG_TYPE | REFUSED | none | refused | accumulate | none |
| 8 | non-canonical | ROOT_SCHEMA_WRONG_TYPE | REFUSED | none | refused | accumulate | none |
| 9 | identifier/timestamp | ROOT_TS_MISSING/ROOT_TS_NULL/ROOT_TS_TYPE/ROOT_TS_LEXICAL/ROOT_TS_CALENDAR/ROOT_TS_TIMEZONE/ROOT_TS_NONCANONICAL per §7.8.1 | REFUSED | none | refused | accumulate | none |
| 10 | sequence rollback | ROOT_SEQUENCE_ROLLBACK | REFUSED | none | refused | accumulate | none |
| 11 | duplicate signer | ROOT_DUPLICATE_SIGNER | REFUSED | none | refused | accumulate | none |
| 12 | key unauthorized | ROOT_SIGNATURE_INVALID | REFUSED | none | refused | accumulate | none |
| 13 | signature invalid | ROOT_SIGNATURE_INVALID | REFUSED | none | refused | accumulate | none |
| 14 | threshold invalid | ROOT_THRESHOLD_INVALID | REFUSED | none | refused | accumulate | none |
| 15 | replay/expired | ROOT_SCHEMA_EXPIRED | REFUSED | none | refused | accumulate | none |
| 16 | transition conflict | ROOT_TRANSITION_CONFLICT | REFUSED | none | refused | accumulate | none |

The validator returns the complete ordered error set. Highest-priority blocking
error determines REFUSED; all errors are retained. State, replay, and quarantine
are mutated only after all 16 stages pass. Multi-error examples: duplicate key +
unknown field -> ROOT_DUPLICATE_KEY only (stage 3 stop); missing field + bad
timestamp + duplicate signer -> all three accumulated, final REFUSED; bad
signature + threshold -> both accumulated, final REFUSED. N121.

## 7.8 Revision 10 deterministic closure

### 7.8.1 Stage 9 exact timestamp mapping (P1-01)

Stage 9 applies after stages 1–8. Conditions: absent -> ROOT_TS_MISSING; explicit
null -> ROOT_TS_NULL; non-string -> ROOT_TS_TYPE; invalid lexical RFC3339 ->
ROOT_TS_LEXICAL; invalid calendar/out-of-range -> ROOT_TS_CALENDAR; invalid or
missing timezone -> ROOT_TS_TIMEZONE; parseable noncanonical -> ROOT_TS_NONCANONICAL;
valid canonical -> continue. Every error is REFUSED, FQE none, consumer refused,
accumulated, no state mutation. Precedence within stage 9 is
missing/null/type/lexical/calendar/timezone/noncanonical; earliest is primary, all
applicable retained. N134–N140.

§7.8.1 is the sole authoritative stage-9 mapping. `ROOT_INVALID_TIMESTAMP` is a
deprecated aggregate retained only as N101 non-normative compatibility evidence;
it is not emitted by stage 9. No old stage-9 mapping is independently executable.

### 7.8.2 Complete Signature conflict table (P1-02)

Processing order: parse -> schema -> identity normalization -> duplicate/conflict
detection -> ordering -> key authorization -> signature verification -> threshold.
Conflict detection is before cryptographic verification.

| Class | Result | Code | Final/FQE |
|---|---|---|---|
| same signer/key/signature | refuse | SIGNATURE_CONFLICT | REFUSED/none |
| same signer/key/different signature | refuse | SIGNATURE_CONFLICT | REFUSED/none |
| same signer/different keys | refuse | SIGNATURE_CONFLICT | REFUSED/none |
| different signers/same key | refuse | SIGNATURE_CONFLICT | REFUSED/none |
| different signers/keys valid, ≥2 distinct authorized | continue | none | QUALIFIED |
| different signers/keys valid, <2 distinct authorized | continue | ROOT_THRESHOLD_INVALID | REFUSED/none |
| malformed + valid | refuse | SIGNATURE_MALFORMED_MIX | REFUSED/none |
| unauthorized/expired + valid | refuse | SIGNATURE_CONFLICT | REFUSED/none |
| valid + invalid signature | refuse | SIGNATURE_CONFLICT | REFUSED/none |
| reversed valid order, ≥2 distinct authorized | continue after normalization | none | QUALIFIED |
| reversed valid order, <2 distinct authorized | continue after normalization | ROOT_THRESHOLD_INVALID | REFUSED/none |
| conflicting versions/contexts | refuse | SIGNATURE_CONTEXT_CONFLICT | REFUSED/none |
| conflicting state versions | refuse | SIGNATURE_STATE_CONFLICT | REFUSED/none |
| semantic duplicate different raw JSON | refuse | SIGNATURE_CONFLICT | REFUSED/none |

No conflict is discarded; duplicates cannot inflate the 2-distinct-signer
threshold. N119/N120/N141–N144.

### 7.8.3 CAS-authoritative commit protocol (P1-03)

**Authoritative source of truth:** the durable CAS cell. The journal is intent and
recovery projection only.

Immutable transaction identity: `(tx_id, operation_domain, expected_version,
payload_digest, authorization_digest, intended_transition)`. A retry must match
all six fields. CAS cell schema: `version` (uint64, monotonic), `state`
(`UNCOMMITTED` or `COMMITTED`), `tx_id`, `identity_digest`, `commit_hash`,
`replay_id`, `quarantine_id`. Journal states: `ABSENT`, `PREPARED`,
`COMMITTED_PROJECTION`, `ABORTED`, `RECOVERY_REQUIRED`.

Durability boundary: CAS linearization is the successful atomic compare; durable
commitment is established only when the CAS write is durably completed (fsync +
read-back). Success is returned only after durable commitment. A crash before
linearization or before durable completion is definitely not committed. A crash
after durable completion is committed; recovery reads CAS. If CAS is unavailable
or corrupt, the outcome is indeterminate and fail-closed, never `ABORTED`.

Exact write order: journal `PREPARED` fsync/read-back -> atomic durable CAS
(`COMMITTED`, `tx_id`, `identity_digest`, `commit_hash`) -> journal
`COMMITTED_PROJECTION` -> success. Journal projection may lag and is repaired from
CAS. Replay/quarantine are CAS-backed projections; stores must be available
before CAS; after CAS, repair from CAS. They are not commit authorities.

Same-transaction retry: after CAS failure, read CAS. Matching `COMMITTED` +
same `tx_id` + same `identity_digest` -> return original committed result; no
second CAS, no version increment, no ABORTED. Same `tx_id` + different
`identity_digest` -> `CAS_REPLAY` and quarantine; original commitment preserved.
Different `tx_id` -> `CAS_STALE_CONCURRENT`; original commitment preserved.
`UNCOMMITTED` -> no commit; retry may reattempt expected-version CAS.

The table below preserves legacy aggregate labels for historical continuity;
§7.12.1 is the only normative code classification.

| Crash/state | Journal durable | CAS durable | Outcome | Recovery | Final journal | Code/status | Retry | Idempotent |
|---|---|---|---|---|---|---|---|---|
| before journal write | ABSENT | UNCOMMITTED | no commit | abort | ABSENT | HISTORICAL_CAS_STORE_PARTIAL/NOT_EMITTED | YES | YES |
| during journal write | ABSENT | UNCOMMITTED | no commit | discard partial | ABSENT | CAS_JOURNAL_INCOMPLETE/REFUSED | YES | YES |
| after journal write before ack | PREPARED | UNCOMMITTED | no commit | abort | ABORTED | CAS_JOURNAL_INCOMPLETE/REFUSED | YES | YES |
| before CAS | PREPARED | UNCOMMITTED | no commit | abort | ABORTED | HISTORICAL_CAS_STALE_CONCURRENT/NOT_EMITTED | YES | YES |
| during CAS before linearization | PREPARED | UNCOMMITTED | no commit | abort | ABORTED | HISTORICAL_CAS_STALE_CONCURRENT/NOT_EMITTED | YES | YES |
| after linearization before durable completion | PREPARED | UNCOMMITTED | no commit | abort | ABORTED | HISTORICAL_CAS_STALE_CONCURRENT/NOT_EMITTED | YES | YES |
| after durable completion before ack | PREPARED | COMMITTED same tx | commit | repair journal | COMMITTED_PROJECTION | committed result | YES | YES |
| CAS ack lost | PREPARED | COMMITTED same tx | commit | read CAS; repair | COMMITTED_PROJECTION | committed result | YES | YES |
| CAS conflict, CAS UNCOMMITTED | PREPARED | UNCOMMITTED | no commit | abort | ABORTED | HISTORICAL_CAS_STALE_CONCURRENT/NOT_EMITTED | YES | YES |
| CAS conflict, CAS COMMITTED other tx | PREPARED | COMMITTED other tx | no commit for this tx | abort this journal | ABORTED | HISTORICAL_CAS_STALE_CONCURRENT/NOT_EMITTED | YES | YES |
| concurrent retry loser, CAS COMMITTED same tx | PREPARED | COMMITTED same tx | commit | return original | COMMITTED_PROJECTION | committed result | YES | YES |
| concurrent retry loser, CAS UNCOMMITTED | PREPARED | UNCOMMITTED | no commit | abort | ABORTED | HISTORICAL_CAS_STALE_CONCURRENT/NOT_EMITTED | YES | YES |
| same tx_id, different identity | PREPARED | COMMITTED same tx | no new commit; original preserved | quarantine | RECOVERY_REQUIRED | HISTORICAL_CAS_REPLAY/NOT_EMITTED | NO | YES |
| old tx after later commits | PREPARED | COMMITTED other tx | no commit | abort | ABORTED | HISTORICAL_CAS_STALE_CONCURRENT/NOT_EMITTED | YES | YES |
| journal projection lost | PREPARED | COMMITTED same tx | commit | repair journal | COMMITTED_PROJECTION | committed result | YES | YES |
| journal corrupt, CAS committed same tx | RECOVERY_REQUIRED | COMMITTED same tx | commit | rebuild journal | COMMITTED_PROJECTION | committed result | YES | YES |
| journal corrupt, CAS uncommitted | RECOVERY_REQUIRED | UNCOMMITTED | no commit | abort | ABORTED | CAS_JOURNAL_CORRUPT/REFUSED | YES | YES |
| CAS unavailable/corrupt | any | indeterminate | indeterminate | fail closed | RECOVERY_REQUIRED | HISTORICAL_CAS_STORE_PARTIAL/NOT_EMITTED | YES | YES |
| version exhausted | PREPARED | UNCOMMITTED | no commit | fail closed | ABORTED | HISTORICAL_CAS_STALE_CONCURRENT/NOT_EMITTED | NO | YES |
| recovery twice | any | same CAS | same outcome | idempotent | same | same | YES | YES |
| two recovery workers | any | same CAS | one projection | CAS read | same | same | YES | YES |

No CAS `UNCOMMITTED` or journal projection can create commitment. No conflict
against another committed transaction invalidates that transaction. No same-tx
retry may return `ABORTED` when CAS is `COMMITTED` with matching identity.
N122–N124/N145–N147.

### 7.8.4 Application-envelope vectors (P1-04)

Test key: RFC 8032 TEST 1 seed `9d61b19d…`; public
`d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a`.
Domain `uve:registry:v8`, operation `root_transition`, key `root-1`, state `1`.
Envelope = `UVE || 0x00 || 1 || 0x00 || op || 0x00 || key || 0x00 || domain ||
0x00 || state || 0x00 || payload_sha256_hex`.

| Vector | Payload | Payload SHA256 | Envelope hex | Signature hex | Result |
|---|---|---|---|---|---|
| A valid nonempty | `{"amount":"1.00"}` | `ecd4beb07d489cdc999ba7c40e5d86d2e433e3c5248ab08cf368a85c93fb8040` | `555645003100726f6f745f7472616e736974696f6e00726f6f742d31007576653a72656769737472793a763800310065636434626562303764343839636463393939626137633430653564383664326534333365336335323438616230386366333638613835633933666238303430` | `4f7a7a09bb3d7ef51b125ffffe7dd121f5a25d17d4f345e3790c5fee3ff4b68ae7613c9dbd14fa01bccca6107c3874d298efe5ca4b0049ed4987815d6ef1e502` | VALID |
| B valid empty object | `{}` | `44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a` | `555645003100726f6f745f7472616e736974696f6e00726f6f742d31007576653a72656769737472793a763800310034343133366661333535623336373861313134366164313666376538363439653934666234666332316665373765383331306330363066363163616166663861` | `8ecb54d83e703da0ba26ee3c814d12fd05adc5816db73a1c65dae18fc95dee92bd63d867c94cbd56306793be4817aef9e0e76c413d66b9add46b45e2a3fd4c02` | VALID |

Negative vectors reuse vector A signature while modifying exactly one field:
context -> APP_ENVELOPE_CONTEXT; state -> APP_ENVELOPE_STATE; payload digest ->
APP_ENVELOPE_PAYLOAD; operation id -> APP_ENVELOPE_OP; domain ->
APP_ENVELOPE_DOMAIN; noncanonical serialization -> APP_ENVELOPE_NONCANONICAL.
All REFUSED, FQE none, consumer refused. Vectors were generated with PyNaCl from
the stated seed and independently re-verified; no fabricated signatures. N148–
N155.

### 7.8.5 Root precedence pair matrix (P2-01)

Stages have a total order 1..16. For any pair (i,j), the earlier stage is primary;
the later is retained if it executes. Stages 1–4 are stop stages: later stages do
not execute. Stages 5–16 are accumulate stages: both errors are retained. Compact
pair matrix: `primary(i,j)=min(i,j)`; `retained={i,j}` if min>4, else `{min}`;
`later_executes = min(i,j)>4`. This is exhaustive for all 120 unordered pairs.
All blocking outcomes are REFUSED, FQE none, consumer refused, no state mutation.
N156.

### 7.8.6 Counts

Revision 10 preserves all 321 Revision 9 IDs and adds 23 new IDs (N134–N156), for
344 total rows. Registry: 210 Revision 9 codes + 22 new codes = 232. V1–V18 are
unchanged.

| T20-R4-N134 | Timestamp missing | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_TS_MISSING | none | refused | refused | §7.8 | Verify: Timestamp missing |
| T20-R4-N135 | Timestamp explicit null | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_TS_NULL | none | refused | refused | §7.8 | Verify: Timestamp explicit null |
| T20-R4-N136 | Timestamp wrong type | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_TS_TYPE | none | refused | refused | §7.8 | Verify: Timestamp wrong type |
| T20-R4-N137 | Timestamp invalid lexical | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_TS_LEXICAL | none | refused | refused | §7.8 | Verify: Timestamp invalid lexical |
| T20-R4-N138 | Timestamp invalid calendar | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_TS_CALENDAR | none | refused | refused | §7.8 | Verify: Timestamp invalid calendar |
| T20-R4-N139 | Timestamp invalid timezone | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_TS_TIMEZONE | none | refused | refused | §7.8 | Verify: Timestamp invalid timezone |
| T20-R4-N140 | Timestamp noncanonical | root | REFUSAL/REFUSAL/BOTH | REFUSED | ROOT_TS_NONCANONICAL | none | refused | refused | §7.8 | Verify: Timestamp noncanonical |
| T20-R4-N141 | Signature same signer/key conflict | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | SIGNATURE_CONFLICT | none | refused | refused | §7.8 | Verify: Signature same signer/key conflict |
| T20-R4-N142 | Signature context conflict | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | SIGNATURE_CONTEXT_CONFLICT | none | refused | refused | §7.8 | Verify: Signature context conflict |
| T20-R4-N143 | Signature state conflict | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | SIGNATURE_STATE_CONFLICT | none | refused | refused | §7.8 | Verify: Signature state conflict |
| T20-R4-N144 | Signature malformed mix | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | SIGNATURE_MALFORMED_MIX | none | refused | refused | §7.8 | Verify: Signature malformed mix |
| T20-R4-N145 | Journal corrupt | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_JOURNAL_CORRUPT | none | refused | refused | §7.8 | Verify: Journal corrupt |
| T20-R4-N146 | Journal incomplete | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_JOURNAL_INCOMPLETE | none | refused | refused | §7.8 | Verify: Journal incomplete |
| T20-R4-N147 | Recovery interrupted/repeated | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_RECOVERY_INTERRUPTED | none | refused | refused | §7.8 | Verify: Recovery interrupted/repeated |
| T20-R4-N148 | Application envelope valid nonempty | crypto | PASS/INFO/BOTH | QUALIFIED | APP_ENVELOPE_VALID | per status | issued | qualified | §7.8 | Verify: Application envelope valid nonempty |
| T20-R4-N149 | Application envelope valid empty object | crypto | PASS/INFO/BOTH | QUALIFIED | APP_ENVELOPE_VALID | per status | issued | qualified | §7.8 | Verify: Application envelope valid empty object |
| T20-R4-N150 | Application envelope context modified | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | APP_ENVELOPE_CONTEXT | none | refused | refused | §7.8 | Verify: Application envelope context modified |
| T20-R4-N151 | Application envelope state modified | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | APP_ENVELOPE_STATE | none | refused | refused | §7.8 | Verify: Application envelope state modified |
| T20-R4-N152 | Application envelope payload modified | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | APP_ENVELOPE_PAYLOAD | none | refused | refused | §7.8 | Verify: Application envelope payload modified |
| T20-R4-N153 | Application envelope operation modified | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | APP_ENVELOPE_OP | none | refused | refused | §7.8 | Verify: Application envelope operation modified |
| T20-R4-N154 | Application envelope domain modified | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | APP_ENVELOPE_DOMAIN | none | refused | refused | §7.8 | Verify: Application envelope domain modified |
| T20-R4-N155 | Application envelope noncanonical | crypto | REFUSAL/REFUSAL/BOTH | REFUSED | APP_ENVELOPE_NONCANONICAL | none | refused | refused | §7.8 | Verify: Application envelope noncanonical |
| T20-R4-N156 | Root precedence pair matrix | root | PASS/INFO/BOTH | QUALIFIED | ROOT_PRECEDENCE_MATRIX | per status | issued | qualified | §7.8 | Verify: Root precedence pair matrix |
## 7.9 Revision 12 deterministic commit vectors

CAS cell is authoritative; journal is projection. `C` means CAS `COMMITTED` with
matching `tx_id`; `U` means CAS `UNCOMMITTED`; `P` means journal `PREPARED`.

| Vector | Initial state | Fault/sequence | Durable state | Recovery | Final outcome |
|---|---|---|---|---|---|
| A | P/U | crash before CAS | P/U | abort journal | no commit; ABORTED |
| B | P/U | CAS succeeds, journal projection not written | P/C | read CAS; repair journal | commit; COMMITTED_PROJECTION |
| C | P/U | CAS expected version stale | P/U | abort journal | no commit; ABORTED |
| D | P/U | CAS succeeds, CAS ack lost | P/C | read CAS; repair | commit; COMMITTED_PROJECTION |
| E | P/U | journal ack lost after CAS | P/C | read CAS; repair | commit; COMMITTED_PROJECTION |
| F | P/U | concurrent retry of same tx | winner P/C; loser P/U | CAS one winner; loser abort | winner commit; loser ABORTED |
| G | P/C | recovery twice | P/C then projection | idempotent | same commit |
| H | P/C | two recovery workers | P/C | both read CAS; one projection | same commit |
| I | P/U | CAS contains different tx_id | P/C(other) | abort this journal | no commit for this tx; ABORTED |
| J | COMMITTED_PROJECTION/U | journal says committed, CAS old | projection/U | CAS wins; correct journal | no commit; ABORTED |

Every vector has one authoritative CAS outcome. No journal projection can create
commitment without CAS `COMMITTED` and matching `tx_id`. N122–N124/N145–N147.

## 7.10 Revision 13 authoritative CAS tables and vectors

### 7.10.1 Transaction classification

The table below preserves legacy aggregate labels for historical continuity;
§7.12.1 is the only normative code classification.

| CAS observation | Identity relation | Outcome | Code | Final | FQE | Retry | Quarantine |
|---|---|---|---|---|---|---|---|
| UNCOMMITTED | expected tx | no commit | CAS_STALE_CONCURRENT | REFUSED | none | YES | NO |
| COMMITTED | same tx_id, same identity_digest | committed result | none | QUALIFIED | per later | YES | NO |
| COMMITTED | same tx_id, different identity_digest | refuse; original preserved | CAS_REPLAY | REFUSED | none | NO | YES |
| COMMITTED | different tx_id | conflict; original preserved | CAS_STALE_CONCURRENT | REFUSED | none | YES | NO |
| unexpected version | same tx_id, same identity, CAS COMMITTED | committed result | none | QUALIFIED | per later | YES | NO |
| unexpected version | same tx_id, same identity, CAS UNCOMMITTED | no commit | CAS_STALE_CONCURRENT | REFUSED | none | YES | NO |
| unexpected version | different tx_id | stale conflict | CAS_STALE_CONCURRENT | REFUSED | none | YES | NO |
| unavailable/corrupt | any | indeterminate; fail closed | CAS_STORE_PARTIAL | REFUSED | none | YES | NO |

### 7.10.2 Retry decision

| Condition | Action | Second CAS? | Result |
|---|---|---|---|
| CAS COMMITTED same tx_id/identity | return original | NO | committed result |
| CAS COMMITTED same tx_id/different identity | quarantine | NO | HISTORICAL_CAS_REPLAY/NOT_EMITTED |
| CAS COMMITTED different tx_id | conflict | NO | HISTORICAL_CAS_STALE_CONCURRENT/NOT_EMITTED |
| CAS UNCOMMITTED | may reattempt expected-version CAS | YES | per CAS outcome |
| CAS unavailable/corrupt | fail closed | NO | HISTORICAL_CAS_STORE_PARTIAL/NOT_EMITTED |
| version at uint64 max | no increment | NO | HISTORICAL_CAS_STALE_CONCURRENT/NOT_EMITTED |

### 7.10.3 Version, ABA and tx_id

- CAS version is monotonic uint64 `0..2^64-1`; wraparound is prohibited. At max,
  fail closed with `CAS_STALE_CONCURRENT`; no reuse.
- ABA is prevented by binding `version`, `tx_id`, `identity_digest`, and
  `commit_hash` in one CAS cell; restoring an old version cannot restore the old
  tx identity.
- `tx_id` is a 128-bit UUIDv4, globally unique for the qualification scope and
  retained for the replay-retention window. Collision or same `tx_id` with a
  different `identity_digest` -> `CAS_REPLAY` + quarantine.
- Old `tx_id` replay after later commits -> `CAS_STALE_CONCURRENT`; the later
  commitment remains authoritative. Duplicate `tx_id` with identical identity ->
  idempotent committed result.

### 7.10.4 Deterministic vectors

| Vector | Initial/sequence | Durable state | Expected outcome |
|---|---|---|---|
| R13-01 | worker A commits T; worker B retry loses CAS | CAS COMMITTED T, same identity | B returns committed result; no second CAS |
| R13-02 | retry T with same tx_id, different payload | CAS COMMITTED T, different identity | CAS_REPLAY; quarantine; original preserved |
| R13-03 | retry T with same tx_id, different authorization | CAS COMMITTED T, different identity | CAS_REPLAY; quarantine; original preserved |
| R13-04 | CAS commits T; acknowledgement lost | CAS COMMITTED T | retry reads CAS; returns committed result |
| R13-05 | two retries after T committed | CAS COMMITTED T | both return committed result; no increment |
| R13-06 | old T retried after later tx U commits | CAS COMMITTED U | CAS_STALE_CONCURRENT; U preserved |
| R13-07 | CAS compare fails, CAS UNCOMMITTED | CAS UNCOMMITTED | no commit; retry may reattempt |
| R13-08 | CAS conflict with other committed tx | CAS COMMITTED U | no commit for T; CAS_STALE_CONCURRENT; U preserved |
| R13-09 | CAS unavailable/corrupt | indeterminate | CAS_STORE_PARTIAL; fail closed |
| R13-10 | version at uint64 max | CAS UNCOMMITTED | CAS_STALE_CONCURRENT; no wrap |
| R13-11 | same tx_id, different identity collision | CAS COMMITTED T | CAS_REPLAY; quarantine; original preserved |

Every vector has one final outcome. No vector returns `ABORTED` for a matching
committed transaction.

### 7.10.5 Amendment log

Revision 12 baseline; thirteenth-review findings P1-01/P1-02/P1-03/P2-01.
Amended §7.8.3 and added §7.10.1–§7.10.5. No matrix rows or registry codes added;
344 rows/232 codes and V1–V18 remain unchanged. False commitment is prevented by
CAS being the sole durable commit proof; false abort is prevented by same-tx
retry reading CAS and returning the original commitment.

| T20-R4-N157 | CAS uncommitted | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_UNCOMMITTED | none | refused | refused | §7.12 | Verify: CAS uncommitted |
| T20-R4-N158 | CAS committed same tx | registry | PASS/INFO/BOTH | QUALIFIED | CAS_COMMITTED_SAME | per status | issued | qualified | §7.12 | Verify: CAS committed same tx |
| T20-R4-N159 | CAS committed different tx | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_COMMITTED_DIFFERENT_TX | none | refused | refused | §7.12 | Verify: CAS committed different tx |
| T20-R4-N160 | Old tx replay/identity collision | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_REPLAY_OLD | none | refused | refused | §7.12 | Verify: Old tx replay/identity collision |
| T20-R4-N161 | CAS version mismatch | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_VERSION_MISMATCH | none | refused | refused | §7.12 | Verify: CAS version mismatch |
| T20-R4-N162 | CAS version exhausted | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_VERSION_EXHAUSTED | none | refused | refused | §7.12 | Verify: CAS version exhausted |
| T20-R4-N163 | CAS unavailable | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_UNAVAILABLE | none | refused | refused | §7.12 | Verify: CAS unavailable |
| T20-R4-N164 | CAS corrupt/contradictory | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_CORRUPT | none | refused | refused | §7.12 | Verify: CAS corrupt/contradictory |
| T20-R4-N165 | CAS read-after-write mismatch | registry | REFUSAL/REFUSAL/BOTH | REFUSED | CAS_READ_AFTER_WRITE_MISMATCH | none | refused | refused | §7.12 | Verify: CAS read-after-write mismatch |
## 7.11 Revision 14 canonical identity and commit hashes

### 7.11.1 Canonical JSON V1 profile

UTF-8 without BOM; Unicode NFC normalization; object keys sorted by UTF-8 byte
order; no whitespace; duplicate keys rejected; unknown fields rejected; strings
as UTF-8 JSON strings; integers only (no floats); booleans lowercase `true/false`;
`null` only where explicitly allowed; arrays preserve order; no trailing bytes.
Domain separation: `UVE:identity:1\0` for identity, `UVE:commit:1\0` for commit.

### 7.11.2 Identity object

Exact fields: `schema_version` (integer 1), `tx_id` (UUIDv4 string), `operation_domain`
(string), `expected_version` (uint64), `payload_digest` (64 lowercase hex),
`authorization_digest` (64 lowercase hex), `intended_transition` (string),
`tenant_id` (string). No optional fields; null/absent rejected. Mutable operational
metadata (timestamps, worker IDs, journal state) is excluded.

`identity_digest = SHA-256("UVE:identity:1\0" || canonical_bytes)`, lowercase hex.

### 7.11.3 Commit object

Exact fields: `commit_schema_version` (1), `identity_digest`, `previous_version`
(uint64), `new_version` (uint64), `tx_id`, `committed_result_digest` (SHA-256 of
canonical committed result), `previous_commit_hash` (64 hex; 64 zeros for first).
`commit_hash = SHA-256("UVE:commit:1\0" || canonical_bytes)`, lowercase hex.
Commit schema version change changes the hash.

### 7.11.4 Conformance vectors

Base identity canonical bytes:
`{"authorization_digest":"44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a","expected_version":7,"intended_transition":"root_transition","operation_domain":"root_transition","payload_digest":"ecd4beb07d489cdc999ba7c40e5d86d2e433e3c5248ab08cf368a85c93fb8040","schema_version":1,"tenant_id":"tenant-a","tx_id":"123e4567-e89b-42d3-a456-426614174000"}`

| Vector | Change | identity_digest | commit_hash |
|---|---|---|---|
| ID-1 | base | `30644064a50ddfc689fddda6ad43a8f748a7fb7823be225aa2ba40e2eb786389` | `8055380f8b6e91da0489d7031a347bb490b611608df79dc637fa806fa27847a7` |
| ID-2 | authorization `a*64` | `e05fe96ae1b67ca2732f2b4a9f896480581896ce7fa927deafd2c68b2300b458` | `153d1c03f2f7fb8db0bd96023d3db95afbe298b3d6c852cc7ba04f50cb4e012b` |
| ID-3 | payload `b*64` | `35d2e92d28d3327e50ad33d92086a03ffeffe3cb68111e92d9f1448c20d1ac54` | `d2c1e115230d0098ae64b7d2143800c1a11bcefe3c51af8e8a2cc03750d56b97` |
| ID-4 | tenant-b | `e2870b2bbbb63cbb97b80fb389bd63276fd45a51c47c6b77bee5862c7fb2db76` | `d22a4d1a269f56920b040cb8a7441edcab39daa0be198266fe4c77d16c3c38c8` |

Reordered fields produce identical bytes. NFC composed/decomposed produce identical
bytes. Null-vs-absent, duplicate keys, unknown fields, floats, invalid UTF-8, and
noncanonical hex are rejected. Integer range is uint64. Commit schema version 2
produces a different commit hash.

## 7.12 Revision 14 exact CAS classification and tx_id lifecycle

### 7.12.1 Exact codes

| State | Code | Final | Commitment | Retry | Quarantine |
|---|---|---|---|---|---|
| UNCOMMITTED, no prior commitment | CAS_UNCOMMITTED | REFUSED | none | YES | NO |
| COMMITTED same tx/identity | CAS_COMMITTED_SAME | QUALIFIED | original | YES | NO |
| COMMITTED same tx/different identity | CAS_REPLAY_OLD | REFUSED | original preserved | NO | YES |
| COMMITTED different tx | CAS_COMMITTED_DIFFERENT_TX | REFUSED | other preserved | YES | NO |
| old tx replay after later commit | CAS_REPLAY_OLD | REFUSED | later preserved | NO | YES |
| version mismatch, no commitment evidence | CAS_VERSION_MISMATCH | REFUSED | none | YES | NO |
| uint64 max | CAS_VERSION_EXHAUSTED | REFUSED | none | NO | NO |
| CAS unavailable | CAS_UNAVAILABLE | REFUSED | indeterminate | YES | NO |
| CAS corrupt/contradictory | CAS_CORRUPT | REFUSED | indeterminate | NO | YES |
| read-after-write disagreement | CAS_READ_AFTER_WRITE_MISMATCH | REFUSED | indeterminate | YES | NO |

No two materially different states share a code. Legacy `CAS_STALE_CONCURRENT`,
`CAS_REPLAY`, and `CAS_STORE_PARTIAL` are deprecated non-normative descriptors and
MUST NOT be emitted. Replacement mapping: `CAS_STALE_CONCURRENT` ->
`CAS_VERSION_MISMATCH` for no-commit conflicts or `CAS_COMMITTED_DIFFERENT_TX`
when another tx committed; `CAS_REPLAY` -> `CAS_REPLAY_OLD`; `CAS_STORE_PARTIAL`
-> `CAS_UNAVAILABLE` (or `CAS_CORRUPT` for corrupt evidence).

### 7.12.2 tx_id lifecycle

`tx_id` is UUIDv4, globally unique in the qualification namespace, with 122 bits
of entropy. Reuse is prohibited permanently. Committed tx_id history is retained
for the life of the qualification ledger; replay detection retention is permanent
for committed IDs. Journal retention is at least as long as CAS history; quarantine
retention is permanent for refused identity collisions. Compaction/GC must not
delete committed tx_id or commitment history. Backup/restore preserves history;
missing history fails closed, never treats an old tx as new. Expired/unknown tx_id
reuse is rejected with CAS_REPLAY_OLD. The durable CAS ledger is the non-reuse
enforcement mechanism.

### 7.12.3 Deterministic vectors

R13-01–R13-11 remain, with codes updated per §7.12.1: same-tx retry ->
CAS_COMMITTED_SAME; identity collision/old replay -> CAS_REPLAY_OLD; other-tx
commit -> CAS_COMMITTED_DIFFERENT_TX; uncommitted -> CAS_UNCOMMITTED; version
mismatch -> CAS_VERSION_MISMATCH; max -> CAS_VERSION_EXHAUSTED; unavailable ->
CAS_UNAVAILABLE; corrupt -> CAS_CORRUPT; read mismatch ->
CAS_READ_AFTER_WRITE_MISMATCH. Each has one final outcome.

| T20-R4-N166 | Canonical limit exceeded | canonical | REFUSAL/REFUSAL/BOTH | REFUSED | CANONICAL_LIMIT_EXCEEDED | none | refused | refused | §7.13 | Verify: Canonical limit exceeded |
| T20-R4-N167 | Invalid Unicode/UTF-8 | canonical | REFUSAL/REFUSAL/BOTH | REFUSED | CANONICAL_INVALID_UNICODE | none | refused | refused | §7.13 | Verify: Invalid Unicode/UTF-8 |
| T20-R4-N168 | Duplicate/normalization-colliding key | canonical | REFUSAL/REFUSAL/BOTH | REFUSED | CANONICAL_DUPLICATE_KEY | none | refused | refused | §7.13 | Verify: Duplicate/normalization-colliding key |
| T20-R4-N173 | Invalid integer grammar/range | canonical | REFUSAL/REFUSAL/BOTH | REFUSED | CANONICAL_INVALID_INTEGER | none | refused | refused | §7.13 | Verify: Invalid integer grammar/range |
| T20-R4-N169 | Invalid committed-result schema | result | REFUSAL/REFUSAL/BOTH | REFUSED | COMMITTED_RESULT_INVALID | none | refused | refused | §7.14 | Verify: Invalid committed-result schema |
| T20-R4-N170 | Identity ledger incomplete | ledger | REFUSAL/REFUSAL/BOTH | REFUSED | IDENTITY_LEDGER_INCOMPLETE | none | refused | refused | §7.15 | Verify: Identity ledger incomplete |
| T20-R4-N171 | Identity ledger rollback | ledger | REFUSAL/REFUSAL/BOTH | REFUSED | IDENTITY_LEDGER_ROLLBACK | none | refused | refused | §7.15 | Verify: Identity ledger rollback |
| T20-R4-N172 | tx_id replay detected | ledger | REFUSAL/REFUSAL/BOTH | REFUSED | TXID_REPLAY_DETECTED | none | refused | refused | §7.15 | Verify: tx_id replay detected |
## 7.13 Revision 15 canonical serialization closure

### 7.13.1 String encoding

UTF-8 without BOM. Apply NFC before validation, duplicate detection, and encoding.
Strings are emitted with: quotation mark `\"`; reverse solidus `\\`; control
U+0000–U+001F as lowercase `\u00xx` (including NUL as `\u0000`, tab as
`\u0009`, LF as `\u000a`, CR as `\u000d`); slash `/` is not escaped; non-ASCII
characters are literal UTF-8; unpaired surrogates, invalid UTF-8, and invalid
Unicode scalar values are rejected with `CANONICAL_INVALID_UNICODE`.

### 7.13.2 Duplicate and normalization order

1. Parse source preserving raw key spellings. 2. Decode JSON escapes. 3. Apply
NFC. 4. Detect duplicate decoded keys and normalization collisions. 5. Reject with
`CANONICAL_DUPLICATE_KEY` before schema/unknown-field processing. 6. Validate
field names/schema. 7. Emit canonical bytes. First/last-wins is prohibited.

### 7.13.3 Data model and limits

Object keys sorted by UTF-8 bytes; integers `0|[1-9][0-9]*`, range `0..2^64-1`;
negative zero and leading zeros rejected; no floats; booleans lowercase; null only
where explicitly allowed; arrays preserve order; nested objects sorted; unknown
fields rejected; invalid UTF-8 rejected.

Limits: input 1,048,576 bytes; canonical output 1,048,576; string 65,536; object
members 256; array elements 1,024; nesting depth 16; transaction fields 32;
committed result 65,536; ledger record 131,072; hash input 1,048,576. Exceeding a
limit -> `CANONICAL_LIMIT_EXCEEDED`, REFUSED, no CAS, no partial processing;
retry after reducing input. Depth 17 or member 257 is rejected before hashing.

### 7.13.4 Algorithm

Parse -> duplicate/NFC check -> schema/unknown check -> type/range/limit check ->
sort keys by UTF-8 bytes -> emit strings per §7.13.1 -> integers/booleans/null ->
concatenate without whitespace. Reject on first violation in the order above.
Identity hash: `SHA-256("UVE:identity:1\0" || bytes)`. Commit hash:
`SHA-256("UVE:commit:1\0" || bytes)`. No silent reinterpretation of historical
digests.

## 7.14 Committed-result schema and hash chain

Committed-result fields: `result_schema_version` (1), `identity_digest`, `tx_id`,
`commit_sequence` (uint64), `cas_version` (uint64), `qualification_outcome`
(closed enum), `result_code` (closed registry code). No timestamps, worker IDs,
retry counters, or journal metadata. Unknown/missing/null/wrong type ->
`COMMITTED_RESULT_INVALID`.

`committed_result_digest = SHA-256("UVE:result:1\0" || canonical_bytes)`.
Base result canonical bytes:
`{"cas_version":8,"commit_sequence":1,"identity_digest":"30644064a50ddfc689fddda6ad43a8f748a7fb7823be225aa2ba40e2eb786389","qualification_outcome":"QUALIFIED","result_code":"CAS_COMMITTED_SAME","result_schema_version":1,"tx_id":"123e4567-e89b-42d3-a456-426614174000"}`
digest `d1423486b02c064792d158d14e96905f62564f78dc1f8d2f03e6f9aa9b83ea19`.
Commit with this result digest hashes to
`3f29294ab6b78e0bc1498a6d69423320ede1bff2cc094d522cebc5f8ea0d73e9`.
Dependency order: identity -> result -> commit; no circular dependency.

## 7.15 Permanent identity ledger

The identity ledger is authoritative for tx_id non-reuse, not for qualification
commitment (CAS remains the commit proof). Record: `ledger_epoch`, `sequence`,
`tx_id`, `identity_digest`, `commit_hash`, `state` (`RESERVED`, `COMMITTED`,
`TOMBSTONE`), `prev_hash`, `record_hash` (SHA-256 over canonical record with
domain `UVE:ledger:1\0`). Append-only hash chain; reservation before CAS; commit
record after CAS; tombstone on refusal/collision; permanent tx_id retention.

Restore/rollback: verify against an externally anchored monotonic checkpoint that
cannot roll back with the business database. Missing/incomplete history ->
`IDENTITY_LEDGER_INCOMPLETE`; epoch/watermark rollback ->
`IDENTITY_LEDGER_ROLLBACK`; tx_id reuse/replay -> `TXID_REPLAY_DETECTED`. Fail
closed: no new transactions, no treating unknown old tx as new, no journal-only
reconstruction, no claim of non-reuse. Resume only after independent checkpoint
reconciliation. Compaction preserves tx_id/identity_digest/tombstones and chain
verification; backups preserve ledger continuity; restored systems reject IDs
used after the snapshot.

## 7.16 Revision 15 vectors

| Vector | Case | Expected |
|---|---|---|
| C-01 | quote/backslash/control/NUL | exact §7.13.1 escapes; valid |
| C-02 | NFC vs decomposed | identical canonical bytes |
| C-03 | duplicate source key | CANONICAL_DUPLICATE_KEY |
| C-04 | NFC-colliding keys | CANONICAL_DUPLICATE_KEY |
| C-05 | unpaired surrogate | CANONICAL_INVALID_UNICODE |
| C-06 | invalid UTF-8 | CANONICAL_INVALID_UNICODE |
| C-07 | uint64 max | valid; 2^64 rejected |
| C-08 | negative zero/leading zero | rejected |
| C-09 | input exactly 1,048,576 | valid if schema valid |
| C-10 | input 1,048,577 | CANONICAL_LIMIT_EXCEEDED |
| C-11 | depth 16 | valid; depth 17 rejected |
| C-12 | object 256/257, array 1024/1025 | boundary accepted/rejected |
| R-01 | base result | digest d1423486… |
| H-01 | identity→result→commit | commit 3f29294a… |
| L-01 | tx_id reservation then commit | one ledger record; no reuse |
| L-02 | same tx_id different identity | TXID_REPLAY_DETECTED |
| L-03 | older ledger restore | IDENTITY_LEDGER_INCOMPLETE |
| L-04 | watermark rollback | IDENTITY_LEDGER_ROLLBACK |
| L-05 | missing permanent history | fail closed; no new tx |
| L-06 | checkpoint reconciliation | resume after verified anchor |
| L-07 | compacted tombstones | tx_id/identity retained; replay rejected |

All rejected vectors are REFUSED, FQE none, no CAS, no partial processing.
Historical R13-01–R13-11, ID-1–ID-4, V1–V18 remain.

## 7.17 Revision 16 exact canonical vectors

Domain for all valid vectors: `SHA-256("UVE:canonical:1\0" || canonical_bytes)`,
lowercase hex. Invalid vectors have no digest and no canonical output.

| ID | Type | Exact input bytes (hex/UTF-8) | Expected canonical bytes/digest | Outcome |
|---|---|---|---|---|
| C-01 | positive | `7b2273223a22615c22625c5c635c75303030305c75303030315c7530303166227d` | `7b2273223a22615c22625c5c635c75303030305c75303030315c7530303166227d`; `caece0fb0115f60767e67af9625439f164fb91ae6182d278c15bddc25c314268` | accept |
| C-02 | positive/NFC | `7b2273223a22436166655c7530333031227d` (decomposed) | `7b2273223a22436166c3a9227d`; `9f8d2e1897add5f70b5967bb5873e08b6b5216ff29ba15251456da9b32f51f27` | accept |
| C-03 | negative/duplicate | `7b2261223a312c2261223a327d` | none | CANONICAL_DUPLICATE_KEY at duplicate stage |
| C-04 | negative/NFC collision | `7b22c3a9223a312c22655c7530333031223a327d` | none | CANONICAL_DUPLICATE_KEY at NFC-collision stage |
| C-05 | negative/surrogate | `7b2273223a225c7564383030227d` | none | CANONICAL_INVALID_UNICODE |
| C-06 | negative/UTF-8 | `7b2273223a22ff227d` | none | CANONICAL_INVALID_UNICODE |
| C-07 | boundary/int max | `7b226e223a31383434363734343037333730393535313631357d` | same; `983730918a070f6f11d82b2d989366082c385492341a41a39e0b8032df8e31ee` | accept |
| C-08a | negative/negative zero | `7b226e223a2d307d` | none | CANONICAL_INVALID_INTEGER at integer grammar stage |
| C-08b | negative/leading zero | `7b226e223a30317d` | none | CANONICAL_INVALID_INTEGER at integer grammar stage |
| C-09 | boundary/max input | `{"s":"` + 1,048,568 × `61` + `"}` = 1,048,576 bytes | `9d23602ec684a76100a640dd63c477d2d7267941ec3b7d9d38f75333d3799927` | accept |
| C-10 | boundary/over input | same generator with 1,048,569 × `61` = 1,048,577 bytes | none | CANONICAL_LIMIT_EXCEEDED |
| C-11 | boundary/depth 16 | `[`×16 + `0` + `]`×16 | `67a22b2ce723a33e4e5135ec51a2097bd67166447c1700b0fe656f774aff1847` | accept |
| C-11b | boundary/depth 17 | `[`×17 + `0` + `]`×17 | none | CANONICAL_LIMIT_EXCEEDED |
| C-12a | boundary/object 256 | exact canonical vector in §7.20.1 | §7.20.1 canonical UTF-8 key order; digest `4091dcd86e5c7166cf838065b8fa0d055e891a937365f53780f689433a971a5b` | accept |
| C-12b | boundary/object 257 | same with 257 members | none | CANONICAL_LIMIT_EXCEEDED |
| C-12c | boundary/array 1024 | `[` + 1024 zeros + `]` | `2de94b201e44b06b2840c23001f65a702f8d7e0151951ec659d4635d25d29b2c` | accept |
| C-12d | boundary/array 1025 | same with 1025 zeros | none | CANONICAL_LIMIT_EXCEEDED |

## 7.18 Closed qualification_outcome enum

Permitted literals: `QUALIFIED`, `QUALIFIED_ENTERPRISE_ONLY`, `UNQUALIFIED`,
`APPROXIMATE`, `REFUSED`, `NOT_APPLICABLE`.

- `QUALIFIED`: terminal success; all qualification gates passed.
- `QUALIFIED_ENTERPRISE_ONLY`: terminal success limited to enterprise-only scope.
- `UNQUALIFIED`: terminal non-success; eligibility/quality failed without refusal.
- `APPROXIMATE`: terminal success with approximation disclosure.
- `REFUSED`: terminal fail-closed refusal.
- `NOT_APPLICABLE`: terminal model/business-type inapplicability.

Missing, null, empty, non-string, case variants, whitespace variants, deprecated
or unknown literals -> `COMMITTED_RESULT_INVALID`; no FQE; no CAS mutation.
Vectors O-01–O-06 valid; O-07 `qualified` lowercase reject; O-08 ` QUALIFIED`
whitespace reject; O-09 empty/null/missing reject; O-10 unknown reject.

## 7.19 External anchor protocol

### 7.19.1 Anchor record

Fields: `anchor_schema_version` (1), `anchor_id`, `ledger_id`, `ledger_epoch`
(uint64), `sequence` (uint64), `previous_anchor_digest` (64 hex), `ledger_root`
(64 hex), `last_covered_sequence` (uint64), `created_order` (RFC3339 UTC),
`auth_alg` (`HMAC-SHA256` for test profile), `key_id`, `signature` (64 hex).
Canonical JSON V1; `anchor_digest = SHA-256("UVE:anchor:1\0" || bytes_without_signature)`;
`signature = HMAC-SHA256(key, "UVE:anchor-sig:1\0" || anchor_digest)`.

Test-only example (NOT production security): canonical bytes
`{"anchor_id":"anchor-test-1","anchor_schema_version":1,"auth_alg":"HMAC-SHA256","created_order":"2026-01-01T00:00:00.000000Z","key_id":"test-key-1","last_covered_sequence":10,"ledger_epoch":1,"ledger_id":"ledger-test-1","ledger_root":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","previous_anchor_digest":"0000000000000000000000000000000000000000000000000000000000000000","sequence":1}`;
digest `f1ca8b2d6fe0b84d80ecba14b585f0ff05e3e38c1d4e835818af72a92c9090ec`;
test HMAC `069c07b95f605a787da245d3fe10b01fabfaf3cbb361a9060d79151a3662b60b`.

### 7.19.2 Trust boundary

Anchor store and key MUST be outside the rollback failure domain of business DB
and identity ledger; a replica/bucket/copy in the same domain does not qualify.
HMAC key in KMS/HSM; key rotation validates key_id, epoch, not_before/not_after;
revoked/unknown/expired keys -> `TRUST_ANCHOR_UNKNOWN`; unavailable ->
`TRUST_ANCHOR_UNAVAILABLE`. Integrity (digest) and authenticity (HMAC) are
separate. Replay/rollback detected by sequence monotonicity and
previous_anchor_digest chain; an older correctly signed record is rejected.

### 7.19.3 Ordering

Reserve ledger append (RESERVED) -> fsync/readback -> anchor record -> external
append -> readback/HMAC verify -> reservation usable -> transaction processing.
Anchor append is durable before reservation becomes usable. A timeout is
indeterminate: read anchor first, then retry idempotently; never assume failure.

### 7.19.4 Crash matrix

| Crash point | Local ledger | Anchor | Proven | Action | Reuse possible |
|---|---|---|---|---|---|
| before ledger append | none | prior | no reservation | abort | no |
| after append before anchor | RESERVED | prior | reservation only | fail closed; reconcile | no |
| after anchor append before readback | RESERVED | new | uncertain remote | read anchor; verify | no |
| after anchor readback before ack | RESERVED | new | anchored | mark usable | no |
| after ack before transaction | RESERVED | new | anchored | continue | no |
| anchor append fails | RESERVED | prior | no anchor | IDENTITY_LEDGER_INCOMPLETE | no |
| anchor unavailable | any | unknown | indeterminate | TRUST_ANCHOR_UNAVAILABLE | no |
| anchor rollback | any | old | regression | IDENTITY_LEDGER_ROLLBACK | no |

### 7.19.5 Restore/reconciliation

Old business DB -> ledger/anchor verify; if anchored and complete, resume; else
`IDENTITY_LEDGER_INCOMPLETE`. Old ledger -> anchor newer; verify continuity; else
`IDENTITY_LEDGER_ROLLBACK`. Both old -> anchor current; require replay from anchor;
else fail closed. Anchor older -> `IDENTITY_LEDGER_ROLLBACK`. Missing entries/
tombstones/hash discontinuity -> `IDENTITY_LEDGER_INCOMPLETE`; sequence regression/
fork -> `IDENTITY_LEDGER_ROLLBACK`; anchor unavailable -> `TRUST_ANCHOR_UNAVAILABLE`;
cross-region conflict -> quarantine and operator reconciliation; compaction must
preserve tombstones and chain; key rotation during recovery uses only trusted
key set; missing non-reuse proof -> no new reservations. Resume only after
checkpoint verification against the independent anchor.

### 7.19.6 Permanence proof

Non-reuse evidence = durable ledger record (RESERVED/COMMITTED/TOMBSTONE) plus
anchored sequence covering it. If either is missing/unverifiable, fail closed and
do not reserve. Assumptions: independent anchor trust domain, KMS/HSM key
custody, durable append/fsync, authenticated monotonic checkpoints. Residual
risks: anchor compromise, key compromise, correlated disaster, operator error.

## 7.20 Revision 17 exact C-12 and O-vector closure

### 7.20.1 Exact C-12 family

All valid vectors use `SHA-256("UVE:canonical:1\0" || canonical_bytes)`.

| ID | Exact definition | Bytes/length | Expected |
|---|---|---|---|
| C-12e | empty object `{}` | `7b7d` / 2 | digest `2550b9e7dc22502f95284beb43aa72e4935f75c2825f760022b55a38a4a9ac40`; accept |
| C-12f | empty array `[]` | `5b5d` / 2 | digest `f7359103c4e4dab06c0fb1e9843ec2efa62004ced6d39ff8dfd3fb315fc50510`; accept |
| C-12a | canonical object with exactly keys `k0`..`k255`, values `0`..`255`; serialize Canonical JSON V1 with keys sorted by UTF-8 bytes | exact canonical UTF-8, 2597 bytes | digest `4091dcd86e5c7166cf838065b8fa0d055e891a937365f53780f689433a971a5b`; accept |
| C-12b | same generator with exactly 257 members `k0`..`k256` | 2608 bytes | reject `CANONICAL_LIMIT_EXCEEDED` at object-member limit; no digest |
| C-12c | exactly 1024 zeros `concat("[", join(",", ["0" for 0..1023]), "]")` | 2049 bytes | digest `2de94b201e44b06b2840c23001f65a702f8d7e0151951ec659d4635d25d29b2c`; accept |
| C-12d | same generator with exactly 1025 zeros | 2051 bytes | reject `CANONICAL_LIMIT_EXCEEDED` at array-element limit; no digest |

The generator expressions are complete: every member/element, separator, and
count is specified; no ellipsis or inherited bytes.

### 7.20.2 Exact O-01–O-14 vectors

Input is the UTF-8 bytes of the shown JSON object; parse result is for
`qualification_outcome`.

| ID | Input hex | Bytes | Value | Result |
|---|---|---|---|---|
| O-01 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a225155414c4946494544227d` | 37 | `QUALIFIED` | accept |
| O-02 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a225155414c49464945445f454e54455250524953455f4f4e4c59227d` | 53 | `QUALIFIED_ENTERPRISE_ONLY` | accept |
| O-03 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a22554e5155414c4946494544227d` | 39 | `UNQUALIFIED` | accept |
| O-04 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a22415050524f58494d415445227d` | 39 | `APPROXIMATE` | accept |
| O-05 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a2252454655534544227d` | 35 | `REFUSED` | accept |
| O-06 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a224e4f545f4150504c494341424c45227d` | 42 | `NOT_APPLICABLE` | accept |
| O-07 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a227175616c6966696564227d` | 37 | `qualified` | reject `COMMITTED_RESULT_INVALID` |
| O-08 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a22205155414c4946494544227d` | 38 | leading space | reject `COMMITTED_RESULT_INVALID` |
| O-09 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a22227d` | 28 | empty | reject `COMMITTED_RESULT_INVALID` |
| O-10 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a6e756c6c7d` | 30 | null | reject `COMMITTED_RESULT_INVALID` |
| O-11 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a224655545552455f56414c5545227d` | 40 | future/unknown | reject `COMMITTED_RESULT_INVALID` |
| O-12 | `7b7d` | 2 | missing | reject `COMMITTED_RESULT_INVALID` |
| O-13 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a317d` | 27 | non-string | reject `COMMITTED_RESULT_INVALID` |
| O-14 | `7b227175616c696669636174696f6e5f6f7574636f6d65223a225155414c494649454420227d` | 38 | trailing space | reject `COMMITTED_RESULT_INVALID` |

Rejected vectors perform no FQE and no CAS mutation.

## 7.21 Historical vs normative CAS reconciliation

Historical §7.8.3/§7.10.1 observations are immutable audit evidence. They are not
current emission authority. Current emissions use only §7.12.1 exact codes.

| Historical code | Historical meaning | Current normative replacement | Emission |
|---|---|---|---|
| `CAS_STALE_CONCURRENT` | stale/concurrent CAS | `CAS_VERSION_MISMATCH` or `CAS_COMMITTED_DIFFERENT_TX` | prohibited |
| `CAS_REPLAY` | replay of committed/refused transition | `CAS_REPLAY_OLD` | prohibited |
| `CAS_STORE_PARTIAL` | store unavailable/partial | `CAS_UNAVAILABLE` or `CAS_CORRUPT` | prohibited |

Current `REFUSED` results MUST carry a §7.12.1 code. Historical replay may preserve
old fields as immutable historical evidence, but MUST NOT emit them as new results
or convert them through aliases/fallbacks. Historical parsing is permitted;
current serialization is prohibited.

## 7.22 Complete external anchor concurrency and recovery protocol

### 7.22.1 Data model and CAS

Anchor tuple: `(anchor_id, ledger_id, epoch, sequence, previous_anchor_digest,
ledger_root, last_covered_sequence, auth_alg, key_id, signature)`. Immutable fields:
anchor_id, ledger_id, epoch, sequence, previous_anchor_digest, ledger_root,
last_covered_sequence, auth material. Anchor append CAS compares
`(anchor_id, ledger_id, epoch, sequence, previous_anchor_digest)`; successful CAS
increments sequence by exactly 1. Sequence is monotonic uint64, no wrap/reuse.
Epoch is monotonic uint64; new epoch requires an authenticated `EpochTransition`
naming the final old-epoch digest; old-epoch writers are rejected.

### 7.22.2 Concurrent writers, timeout, fork

Two writers with same expected tuple: one CAS wins; loser rereads authoritative
anchor. If loser's record digest is already authoritative -> idempotent success;
if different successor -> `IDENTITY_LEDGER_ROLLBACK` and quarantine; if
unavailable -> `TRUST_ANCHOR_UNAVAILABLE`. Timeout is indeterminate: read anchor,
verify sequence/previous/root/epoch/auth; if intended record authoritative ->
success; if a different successor -> conflict; if unreadable -> fail closed.
Fork = two authenticated histories with same trusted predecessor and incompatible
successors; neither auto-selected; `IDENTITY_LEDGER_ROLLBACK`; quarantine;
operator reconciliation with authenticated evidence. HMAC alone is not
concurrency/rollback proof; linearizable CAS is a prerequisite.

### 7.22.3 Crash matrix

| Crash point | Ledger | Anchor | Recovery | Reservation |
|---|---|---|---|---|
| before ledger append | prior | prior | abort | no |
| after ledger append before fsync | prior/partial | prior | discard partial | no |
| after fsync before anchor | RESERVED | prior | reconcile; fail closed | no |
| during anchor CAS | RESERVED | prior/winner | read anchor | no |
| anchor CAS loser | RESERVED | other winner | reread; conflict/idempotent | no |
| anchor commit before readback | RESERVED | new | readback/auth | no |
| readback auth failure | RESERVED | new | fail closed | no |
| after readback before usable | RESERVED | new | mark usable | yes after verify |
| timeout unknown outcome | RESERVED | unknown | read anchor | no until resolved |
| epoch transition interrupted | RESERVED | old/new | verify transition | no |
| fork detected | RESERVED | fork | quarantine | no |
| key rotation interrupted | RESERVED | prior/new | trusted key set | no |
| compaction interrupted | prior | prior | restore checkpoint | no |
| restore interrupted | partial | prior/new | fail closed | no |
| cross-region divergence | divergent | divergent | quarantine | no |
| anchor unavailable | any | unknown | TRUST_ANCHOR_UNAVAILABLE | no |

### 7.22.4 Restore/reconciliation

Old business DB + current ledger/anchor -> verify anchor continuity; recover lag
only if proven. Old ledger + newer anchor -> replay from anchor or
`IDENTITY_LEDGER_ROLLBACK`. Both old -> require anchor checkpoint replay; else
fail closed. Anchor older -> `IDENTITY_LEDGER_ROLLBACK`. Missing entries/tombstones/
hash discontinuity -> `IDENTITY_LEDGER_INCOMPLETE`. Fork/conflicting histories ->
quarantine; no auto-select. Anchor/key unavailable -> `TRUST_ANCHOR_UNAVAILABLE`.
Cross-region divergence -> quarantine; no new reservations. Compaction preserves
tombstones and chain. Restore never erases tx_id history. Non-reuse proof requires
ledger record plus anchor coverage; if unavailable, no new reservations.

### 7.22.5 Permanence proof

Under independent anchor trust, linearizable anchor CAS, KMS/HSM key custody,
durable append/fsync, and authenticated monotonic checkpoints, a reserved/
committed/tombstoned tx_id remains in the ledger and is covered by an anchor
sequence; rollback cannot remove both without failing anchor verification.
Runtime must enforce these prerequisites; compromise of the anchor/key trust
domain voids the proof. Residual risks: anchor/key compromise, correlated
disaster, operator error, lost external availability.

### 7.20.3 C-12a occurrence audit

| Section | Representation | Classification |
|---|---|---|
| §7.17 | cross-reference to §7.20.1 | exact cross-reference, non-duplicative |
| §7.20.1 | normative canonical object/UTF-8 sort/digest | sole normative source |
| Historical notes | no other C-12a bytes | none |

No ellipsis, inherited bytes, or conflicting digest remains. The canonical C-12a
object is the §7.20.1 generator: keys `k0` through `k255`, values `0` through
`255`, serialized with UTF-8-byte-sorted keys; length 2597; digest
`4091dcd86e5c7166cf838065b8fa0d055e891a937365f53780f689433a971a5b`.

## 7.23 Revision 18 anchor state and transition closure

### 7.23.1 State fields

| Field | Type | Mutability | Integrity role |
|---|---|---|---|
| anchor_id | UUIDv4 | immutable | anchor namespace |
| ledger_id | UUIDv4 | immutable | ledger binding |
| epoch | uint64 | monotonic | epoch rollback detection |
| sequence | uint64 | monotonic, global | duplicate/replay detection |
| previous_anchor_digest | 64 hex | immutable per record | chain linkage |
| ledger_root | 64 hex | immutable per record | checkpoint binding |
| last_covered_sequence | uint64 | monotonic | ledger coverage |
| auth_alg | enum | immutable | authentication |
| key_id | string | immutable | key binding |
| signature | 64 hex | immutable | authenticity |

Anchor CAS tuple: `(anchor_id, ledger_id, epoch, sequence,
previous_anchor_digest)`. Successful CAS writes `sequence+1` and the new
`previous_anchor_digest`; sequence never wraps or resets across epochs. Epoch
transition is one atomic CAS that writes `epoch+1` and `sequence+1`; old-epoch
writers fail.

### 7.23.2 Epoch transition

`EpochTransition` fields: `transition_id`, `old_epoch`, `new_epoch`,
`old_final_digest`, `new_anchor_id`, `auth_alg`, `key_id`, `signature`. CAS input:
`(anchor_id, old_epoch, old_final_digest, expected_sequence)`. Success writes the
new epoch record with `new_epoch=old_epoch+1`, `sequence=expected_sequence+1`,
`previous_anchor_digest=old_final_digest`. Failure returns `CAS_STALE_CONCURRENT`
if no transition committed, `CAS_COMMITTED_SAME` if the same `transition_id` is
authoritative, or `IDENTITY_LEDGER_ROLLBACK` if a different transition won. Old
epoch writers are rejected; rollback to an earlier epoch is
`IDENTITY_LEDGER_ROLLBACK`.

### 7.23.3 Fork evidence

Fork condition: two authenticated records share the same `previous_anchor_digest`
and epoch but have different `anchor_id`/`ledger_root` successors. Retain both
records and their authentication material. `ForkEvidence` fields: `fork_id`,
`predecessor_digest`, `left_anchor_digest`, `right_anchor_digest`, `epoch`,
`sequence`, `evidence_hash`. Neither branch is selected automatically; state is
`QUARANTINED`, code `IDENTITY_LEDGER_ROLLBACK`; no new reservations or commits;
operator reconciliation must record an authenticated resolution. Evidence
survives restart/restore/compaction/backup.

### 7.23.4 Timeout/idempotency

Operation identity: `op_id = SHA-256("UVE:anchor-op:1\0" || tx_id ||
identity_digest || epoch || expected_sequence || intended_anchor_digest)`.
After timeout, read anchor; if `op_id`/intended digest is authoritative ->
success; if a different successor exists -> `CAS_COMMITTED_DIFFERENT_TX` or
`IDENTITY_LEDGER_ROLLBACK`; if unavailable -> `TRUST_ANCHOR_UNAVAILABLE`; never
blindly append a second distinct record. Duplicate requests reuse `op_id`;
different content with same `op_id` -> `CAS_REPLAY_OLD`/quarantine.

### 7.23.5 Crash boundaries

| Boundary | Local | Anchor | Proven | Action | Commit? |
|---|---|---|---|---|---|
| before reservation | prior | prior | no | abort | no |
| reservation append | partial | prior | no | discard | no |
| reservation fsync | RESERVED | prior | reservation | reconcile | no |
| before anchor CAS | RESERVED | prior | no anchor | fail closed | no |
| during anchor CAS | RESERVED | prior/winner | uncertain | read anchor | no |
| CAS loser | RESERVED | other | conflict | reread/quarantine | no |
| CAS winner before ack | RESERVED | new | anchored | verify | no until verify |
| ack lost | RESERVED | new | anchored | read/verify | yes after verify |
| readback mismatch | RESERVED | new | uncertain | quarantine | no |
| auth failure | RESERVED | new | unauthenticated | quarantine | no |
| epoch CAS winner | RESERVED | new epoch | transitioned | verify | no until verify |
| epoch CAS loser | RESERVED | other epoch | conflict | reread | no |
| fork detected | RESERVED | fork | fork | quarantine | no |
| key rotation | RESERVED | prior/new | uncertain | trusted keys | no |
| compaction | prior | prior | no | restore checkpoint | no |
| restore | partial | prior/new | uncertain | reconcile | no |
| cross-region | divergent | divergent | fork/lag | quarantine | no |

### 7.23.6 Restore/reconciliation

| Case | Outcome |
|---|---|
| ledger and anchor agree | continue |
| ledger ahead of anchor | suspend; replay missing anchor records |
| anchor ahead of ledger | replay from authenticated anchor |
| checkpoint stale | reconstruct from anchor; verify |
| checkpoint ahead of ledger | suspend; restore missing segment |
| missing segment | IDENTITY_LEDGER_INCOMPLETE |
| corrupt segment | IDENTITY_LEDGER_INCOMPLETE |
| anchor unavailable | TRUST_ANCHOR_UNAVAILABLE |
| anchor stale/inconsistent | IDENTITY_LEDGER_ROLLBACK |
| two restored copies | quarantine; one authoritative after reconciliation |
| concurrent recovery | CAS one winner; loser rereads |
| epoch conflict | IDENTITY_LEDGER_ROLLBACK |
| sequence conflict | IDENTITY_LEDGER_ROLLBACK |
| predecessor conflict | fork evidence; quarantine |
| committed tx absent locally | reconstruct from anchor or suspend |
| local tx without anchor | suspend; no commit |
| fork evidence | quarantine; no new reservations |
| compaction removed record | restore checkpoint; else IDENTITY_LEDGER_INCOMPLETE |

No case permits new reservation without proven ledger/anchor continuity.

### 7.23.7 Provider prerequisites

Linearizable CAS, strongly consistent read-after-write, durable acknowledgement,
monotonic version, authentication/integrity, independent failure domain, no
ordinary local backup rollback, and defined provider failover. Documentation cannot
prove deployed compliance.

## 7.24 Legacy CAS occurrence inventory

| Section | Legacy label | Classification | Current replacement |
|---|---|---|---|
| §7.8.3 | CAS_STALE_CONCURRENT | historical observation | CAS_VERSION_MISMATCH or CAS_COMMITTED_DIFFERENT_TX |
| §7.8.3 | CAS_REPLAY | historical observation | CAS_REPLAY_OLD |
| §7.8.3 | CAS_STORE_PARTIAL | historical observation | CAS_UNAVAILABLE or CAS_CORRUPT |
| §7.10.1 | same labels | historical observation | same mappings |
| §7.12.1 | declarations | non-emittable legacy identifiers | current exact codes |
| §7.21 | reconciliation table | normative prohibition/mapping | current exact codes |

Historical table cells now read `HISTORICAL_* / NOT_EMITTED`; no current path may
emit a legacy label. Current REFUSED results use §7.12.1 codes only.

## 7.25 Revision 19 unified protocol state model

Canonical fields used by every protocol section: `tx_id` (UUIDv4), `identity_digest`
(SHA-256 of §7.11 identity bytes), `op_id` (SHA-256 of the exact operation payload),
`epoch` (uint64), `sequence` (uint64, global), `predecessor_digest` (64 hex),
`anchor_generation` (uint64), `commit_status` (`UNCOMMITTED|COMMITTED|ABORTED`),
`recovery_status` (`CLEAN|SUSPENDED|QUARANTINED`), `fork_status`
(`NONE|DETECTED|RESOLVED`), `compaction_watermark` (uint64).

Operation identities:
- transaction: `op_id = SHA-256("UVE:tx-op:1\0" || tx_id || identity_digest ||
  expected_epoch || expected_sequence || payload_digest)`.
- epoch: `transition_id = SHA-256("UVE:transition-id:1\0" || canonical_transition)`.
- recovery: `recovery_id = SHA-256("UVE:recovery:1\0" || evidence_digests)`.
- compaction: `compaction_id = SHA-256("UVE:compaction:1\0" || watermark ||
  ledger_root)`.

No section may redefine these fields. A committed transaction requires
`commit_status=COMMITTED` with matching `op_id` and anchor coverage.

## 7.26 Epoch transition: identity, authentication, CAS

Transition fields: `transition_schema_version` (1), `ledger_id`, `anchor_id`,
`old_epoch`, `new_epoch`, `old_sequence`, `new_sequence`, `old_final_digest`,
`new_anchor_digest`, `auth_alg`, `key_id`, `signature`. Canonical JSON V1;
`transition_id` and `transition_digest` are computed over the canonical bytes
without `signature`:
`transition_id = SHA-256("UVE:transition-id:1\0" || bytes)`;
`transition_digest = SHA-256("UVE:transition:1\0" || bytes)`;
`signature = HMAC-SHA256(key, "UVE:transition-sig:1\0" || transition_digest)`.

Valid test vector (test-only key, not production security):
`{"anchor_id":"anchor-test-1","auth_alg":"HMAC-SHA256","key_id":"test-key-1","ledger_id":"ledger-test-1","new_anchor_digest":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","new_epoch":2,"new_sequence":11,"old_epoch":1,"old_final_digest":"f1ca8b2d6fe0b84d80ecba14b585f0ff05e3e38c1d4e835818af72a92c9090ec","old_sequence":10,"transition_schema_version":1}`
`transition_id=1395b5225f351f3ef3ee4913482919fc1f64e31da319ec4d664508e3907bfab3`;
`transition_digest=974bcca7499497d8dd53e0b443cea60bec698721de8ea440e11574c347dbb5e1`;
test HMAC `81fb95a51115d83843f591d3cc8fefd2265b8976aee30d0d198f1474e1093946`.

CAS input: `(anchor_id, ledger_id, old_epoch, old_sequence,
old_final_digest, anchor_generation)`; success writes `new_epoch=old_epoch+1`,
`new_sequence=old_sequence+1`, `new_anchor_digest`, `anchor_generation+1`.
Failure mapping: expected-version mismatch -> `CAS_VERSION_MISMATCH`; competing
winner -> `CAS_COMMITTED_DIFFERENT_TX`; identical winner -> `CAS_COMMITTED_SAME`;
duplicate identity/different payload -> `CAS_REPLAY_OLD`; invalid auth ->
`TRUST_ANCHOR_UNKNOWN`; unavailable -> `TRUST_ANCHOR_UNAVAILABLE`; unknown outcome
-> read anchor and apply winner-discovery below.

Winner discovery: read anchor at strong consistency; verify authenticated
transition envelope, `transition_digest`, `old_final_digest`, `old_epoch`,
`old_sequence`, and `new_sequence=old_sequence+1`; identical -> idempotent success;
different successor -> `CAS_COMMITTED_DIFFERENT_TX` + quarantine; unreadable ->
`TRUST_ANCHOR_UNAVAILABLE`; stale read -> retry read, never CAS.

Sequence proof: every accepted transition requires
`new_sequence = old_sequence+1`, `new_epoch = old_epoch+1`, and
`old_final_digest` equal to the authenticated predecessor; no reset/skip/reuse;
old-epoch writers fail CAS. No epoch transition may discard predecessor evidence.

## 7.27 Normal commit and exhaustive crash boundaries

Ordered normal commit: O1 reserve ledger; O2 ledger append; O3 fsync/readback;
O4 anchor CAS; O5 anchor durable ack; O6 anchor readback/auth; O7 mark usable;
O8 commit projection; O9 checkpoint; O10 compaction eligible.

| Boundary | Local | Anchor | Proven | Retry identity | Commit? | Recovery |
|---|---|---|---|---|---|---|
| before O1 | prior | prior | none | op_id | no | abort |
| O1 before durable | partial | prior | none | op_id | no | discard |
| O2 after append before fsync | RESERVED | prior | reservation | op_id | no | discard/reconcile |
| O3 after fsync | RESERVED | prior | reservation | op_id | no | anchor CAS |
| O4 before CAS | RESERVED | prior | no anchor | op_id | no | CAS |
| O4 during CAS | RESERVED | prior/winner | uncertain | op_id | no | read anchor |
| O4 CAS loser | RESERVED | other | conflict | op_id | no | reread/quarantine |
| O5 after CAS before ack | RESERVED | new | anchored | op_id | no | verify |
| O5 ack lost | RESERVED | new | anchored | op_id | yes after verify | read/verify |
| O6 auth failure | RESERVED | new | unauthenticated | op_id | no | quarantine |
| O7 before usable | RESERVED | new | anchored | op_id | no | mark usable |
| O8 projection | COMMITTED | new | commit | op_id | yes | continue |
| O9 checkpoint before durable | COMMITTED | new | commit | checkpoint_id | yes | rebuild |
| O9 checkpoint durable | COMMITTED | new | commit | checkpoint_id | yes | continue |
| O10 compaction before watermark | COMMITTED | new | commit | compaction_id | yes | retain |
| O10 watermark publish | COMMITTED | new | commit+watermark | compaction_id | yes | verify |
| O10 watermark crash | COMMITTED | new | prior watermark | compaction_id | yes | retry compaction |
| restore during O9/O10 | mixed | new | evidence precedence | recovery_id | no until verified | suspend/quarantine |
| concurrent recovery | mixed | new | CAS winner | recovery_id | no until winner | reread |

Every atomic operation (ledger append, anchor CAS, checkpoint commit, watermark
publish) requires its named durable atomicity; otherwise the row is non-atomic and
handled by the listed recovery.

## 7.28 Restore evidence precedence and matrix

Precedence: authenticated anchor > authenticated ledger > tombstones/compaction
watermark > checkpoints > backups > unauthenticated/stale local state. A checkpoint
or backup never overrides a newer authenticated anchor.

| Case | Detection | Outcome |
|---|---|---|
| ledger=anchor | digests equal | continue |
| ledger ahead | anchor older | suspend; replay anchor |
| anchor ahead | ledger older | reconstruct from anchor |
| stale checkpoint | checkpoint < anchor | rebuild checkpoint |
| checkpoint ahead | checkpoint > ledger | suspend; restore segment |
| missing segment | chain gap | IDENTITY_LEDGER_INCOMPLETE |
| corrupt segment | hash/CRC fail | IDENTITY_LEDGER_INCOMPLETE |
| anchor unavailable | read fail | TRUST_ANCHOR_UNAVAILABLE |
| anchor stale/inconsistent | digest/sequence mismatch | IDENTITY_LEDGER_ROLLBACK |
| two restored copies | same snapshot | one anchor CAS winner; loser quarantine |
| concurrent recovery | recovery_id race | CAS winner; loser rereads |
| epoch conflict | epoch mismatch | IDENTITY_LEDGER_ROLLBACK |
| sequence conflict | sequence mismatch | IDENTITY_LEDGER_ROLLBACK |
| predecessor conflict | digest mismatch | fork evidence; quarantine |
| committed tx absent locally | anchor has it | reconstruct from anchor |
| local tx without anchor | anchor absent | suspend; no commit |
| fork evidence | fork_id exists | quarantine; no new tx |
| compaction removed record | watermark gap | restore checkpoint; else INCOMPLETE |
| ledger unavailable | read fail | IDENTITY_LEDGER_INCOMPLETE |
| ledger/anchor conflict | authenticated mismatch | quarantine |
| key rotation interrupted | old key unavailable | TRUST_ANCHOR_UNKNOWN; suspend |

Each recovery has `recovery_id`, exact reads/writes, CAS, retry identity, and
release condition: only a verified anchor checkpoint and matching ledger history
release `SUSPENDED`/`QUARANTINED`; no release by local snapshot alone.

## 7.29 Permanent tx_id non-reuse and compaction proof

Identity evidence: append-only ledger record `(tx_id, identity_digest, state,
epoch, sequence, prev_hash, record_hash)` plus anchor coverage. States:
RESERVED, COMMITTED, TOMBSTONE. Retention is permanent; deletion prohibited.
Compaction may remove payload bodies only below `compaction_watermark`, but MUST
retain tx_id, identity_digest, state, record_hash, and anchor coverage. Compaction
protocol: compute candidate watermark -> CAS watermark with `compaction_id` ->
retain tombstones -> verify chain -> publish; crash before CAS leaves old
watermark; crash after CAS before publish resumes idempotently; failed verification
does not publish. A stale backup cannot roll back the watermark; restored node
must verify anchor checkpoint and watermark before accepting tx. Epoch/fork/key
rotation preserve the same identity records; fork evidence is retained until
authenticated resolution. Non-reuse proof: for any used tx_id, a ledger record and
anchor coverage exist; restoring an older snapshot cannot remove both without
failing anchor verification. Assumptions: independent anchor, linearizable CAS,
permanent retention, KMS/HSM custody. If these cannot be demonstrated, no new
reservation is allowed.

## 7.30 Fifteen adversarial scenarios

| # | Scenario | Outcome |
|---|---|---|
| 1 | two writers same transition | one CAS winner; loser rereads |
| 2 | different transitions same predecessor | one winner; loser CAS_COMMITTED_DIFFERENT_TX/quarantine |
| 3 | CAS success, response lost | read anchor; idempotent success |
| 4 | timeout then stale read | retry read; no CAS until consistent |
| 5 | transition succeeds, local persistence fails | anchor authoritative; recovery reconstructs |
| 6 | local persistence succeeds, CAS fails | no commit; ledger ABORTED |
| 7 | crash after each durable operation | §7.27 row outcome |
| 8 | two restored copies | one anchor CAS winner; loser quarantine |
| 9 | compaction crash before/after watermark | old watermark / idempotent resume |
| 10 | backup predates identity commitment | anchor verification fails; no new tx |
| 11 | used tx_id after compaction | tombstone/anchor record rejects replay |
| 12 | same tx_id different payloads on forks | fork evidence; quarantine; no silent choice |
| 13 | key rotation during recovery | trusted key set; suspend if unavailable |
| 14 | fork evidence during restore | quarantine; no new reservations |
| 15 | recovery response lost | recovery_id retry; idempotent |

All outcomes are fail-closed unless authenticated evidence proves continuity.

## 7.31 Revision 20 authoritative operation inventory

Every operation below has a stable `operation_id`; all protocol sections use these
IDs. Durable operations = 26. Each operation has four mandatory boundary classes:
`B` before, `D` during/partial, `L` after local durability, `E` after external
durability; `A` acknowledgement-loss applies where an acknowledgement exists.
Non-applicable classes are explicitly marked `N/A` in §7.32.

| ID | Family | Durable writes / external CAS |
|---|---|---|
| A1 | tx reserve | ledger RESERVED append |
| A2 | tx append | ledger fsync/readback |
| A3 | tx anchor CAS | external anchor CAS |
| A4 | tx anchor ack | external durable acknowledgement |
| A5 | tx projection | local COMMITTED projection |
| B1 | epoch transition | external epoch CAS |
| B2 | epoch ack | external durable acknowledgement |
| C1 | checkpoint create | local checkpoint write |
| C2 | checkpoint fsync | local fsync/readback |
| D1 | checkpoint publish | checkpoint CAS |
| E1 | compaction prepare | snapshot manifest |
| F1 | compaction execute | rewritten segments |
| G1 | compaction verify | chain/watermark verification |
| H1 | watermark advance | watermark CAS |
| I1 | tombstone persist | ledger TOMBSTONE append |
| J1 | anchor update | external anchor CAS |
| K1 | restore verify | read/auth anchor/ledger |
| K2 | restore apply | local state replacement |
| L1 | reconcile read | authoritative read |
| L2 | reconcile CAS | external CAS |
| M1 | fork record | fork evidence append |
| N1 | key rotate publish | key manifest CAS |
| N2 | key rotate verify | key verification |
| O1 | recovery ack | recovery acknowledgement record |
| P1 | checkpoint read | local readback |
| P2 | compaction publish | watermark publication |

## 7.32 Exhaustive crash-boundary matrix

For each row, `B/D/L/E/A` outcomes use: `none` = no durable effect; `partial` =
discard incomplete; `local` = local durable only; `external` = external durable
only; `both` = both durable; `unknown` = authoritative read required; `commit` =
may report committed only after authenticated external evidence. `Retry` is the
same `operation_id`; a changed payload with the same ID is `CAS_REPLAY_OLD`.

| Op | B | D | L | E | A | Recovery/terminal |
|---|---|---|---|---|---|---|
| A1 | none | partial | local | N/A | N/A | discard partial; retry A1 |
| A2 | local | partial | local | N/A | N/A | readback; retry A2 |
| A3a | local | local | local | N/A | N/A | external not submitted; retry A3 |
| A3b | local | local | local | unknown | unknown | external outcome unknown; read anchor; retry A3 |
| A3c | local | local | local | external | unknown | external CAS accepted; read anchor; commit if matching |
| A4 | local | local | local | external | unknown | read anchor; commit if matching |
| A5 | local | partial | local | external | N/A | rebuild projection |
| B1a | local | local | local | N/A | N/A | transition not submitted; retry B1 |
| B1b | local | local | local | unknown | unknown | outcome unknown; read transition; retry B1 |
| B1c | local | local | local | external | unknown | transition accepted; read/verify; commit if matching |
| B2 | local | local | local | external | unknown | read transition; commit if matching |
| C1 | local | partial | local | N/A | N/A | discard/rebuild checkpoint |
| C2 | local | partial | local | N/A | N/A | readback; retry C2 |
| D1a | local | local | local | N/A | N/A | checkpoint CAS not submitted; retry D1 |
| D1b | local | local | local | unknown | unknown | outcome unknown; read checkpoint CAS |
| D1c | local | local | local | external | unknown | checkpoint CAS accepted; read/verify |
| E1 | local | partial | local | N/A | N/A | discard manifest |
| F1 | local | partial | local | N/A | N/A | restore pre-compaction copy |
| G1 | local | N/A | local | N/A | N/A | verify; no publish on fail |
| H1a | local | local | local | N/A | N/A | watermark CAS not submitted; retry H1 |
| H1b | local | local | local | unknown | unknown | outcome unknown; read watermark |
| H1c | local | local | local | external | unknown | watermark accepted; read/verify |
| I1 | local | partial | local | N/A | N/A | discard partial tombstone |
| J1a | local | local | local | N/A | N/A | anchor CAS not submitted; retry J1 |
| J1b | local | local | local | unknown | unknown | outcome unknown; read anchor |
| J1c | local | local | local | external | unknown | anchor accepted; read/verify |
| K1 | local | N/A | local | N/A | N/A | fail closed on auth fail |
| K2 | local | partial | local | N/A | N/A | suspend; rerun K1/K2 |
| L1 | local | N/A | local | N/A | N/A | read authoritative anchor |
| L2a | local | local | local | N/A | N/A | reconcile CAS not submitted; retry L2 |
| L2b | local | local | local | unknown | unknown | outcome unknown; read anchor |
| L2c | local | local | local | external | unknown | reconcile accepted; read/verify |
| M1 | local | partial | local | N/A | N/A | preserve partial evidence; quarantine |
| N1a | local | local | local | N/A | N/A | key CAS not submitted; retry N1 |
| N1b | local | local | local | unknown | unknown | outcome unknown; read key manifest |
| N1c | local | local | local | external | unknown | key manifest accepted; read/verify |
| N2 | local | N/A | local | N/A | N/A | fail closed on verification |
| O1 | local | partial | local | N/A | unknown | read recovery record; idempotent |
| P1 | local | N/A | local | N/A | N/A | fail closed on readback |
| P2 | local | partial | local | external | unknown | read watermark; idempotent |

Coverage: 26 operations × 4 mandatory classes = 104 boundaries; A applies to 10
acknowledgement-bearing operations. Any operation not in this table is a protocol
defect; the inventory is the completeness check. A timeout is `unknown`, never
`none`; authoritative read precedes any retry.

## 7.33 Deterministic restore/reconciliation procedures

Every case uses `recovery_id = SHA-256("UVE:recovery:1\0" || evidence_digests)`.
`verify` = authenticate anchor/ledger, verify chain, epoch, sequence, predecessor.
`apply` = atomically replace local state only after verify. `quarantine` = retain
all evidence and prohibit normal commits/epoch/compaction until release.

| Case | Predicate | Ordered operations | Terminal/release |
|---|---|---|---|
| R1 ledger=anchor | equal digests | verify -> resume | CLEAN |
| R2 ledger ahead | anchor older | verify anchor -> read missing ledger -> apply | CLEAN after match |
| R3 anchor ahead | ledger older | verify anchor -> replay ledger -> apply | CLEAN after match |
| R4 same seq/diff predecessor | mismatch | verify -> record fork evidence -> quarantine | release only authorized resolution |
| R5 two successors same predecessor | authenticated fork | retain both -> M1 -> quarantine | release only authorized resolution |
| R6a missing segment, anchor has authenticated record | chain gap; anchor record present | verify -> read anchor -> reconstruct | CLEAN after match |
| R6b missing segment, anchor lacks record | chain gap; anchor absent | verify -> no reconstruction | INCOMPLETE; no normal ops |
| R7a corrupt segment, anchor has authenticated record | hash fail; anchor record present | verify -> isolate -> restore from anchor | CLEAN after match |
| R7b corrupt segment, anchor lacks record | hash fail; anchor absent | verify -> isolate -> no reconstruction | INCOMPLETE; no normal ops |
| R8 missing checkpoint | absent | verify anchor -> rebuild C1/C2/D1 | CLEAN |
| R9 corrupt checkpoint | hash fail | verify anchor -> discard -> rebuild | CLEAN |
| R10 stale checkpoint | checkpoint < anchor | verify anchor -> rebuild | CLEAN |
| R11 anchor unavailable | read fail | no local authority -> suspend | release only anchor auth |
| R12 anchor stale | sequence/digest mismatch | verify -> L1/L2 -> quarantine | release only verified anchor |
| R13 anchor auth fail | auth fail | preserve evidence -> quarantine | release only trusted key |
| R14 two restored copies | divergent | both verify -> one anchor CAS winner -> loser quarantine | winner CLEAN; loser release by verification |
| R15 concurrent recovery | recovery_id race | CAS one winner -> loser reread | winner CLEAN; loser verify |
| R16a tx in one copy, anchor has commitment | evidence mismatch; anchor present | verify anchor -> reconstruct | CLEAN |
| R16b tx in one copy, anchor lacks commitment | evidence mismatch; anchor absent | verify anchor -> suspend | SUSPENDED |
| R17a compaction gap, authenticated evidence covers gap | watermark gap; anchor/ledger evidence present | verify -> restore segment/checkpoint | CLEAN |
| R17b compaction gap, evidence missing | watermark gap; evidence absent | verify -> no reconstruction | INCOMPLETE; no normal ops |
| R18a watermark conflict, authenticated anchor watermark wins | CAS mismatch; anchor auth valid | read anchor -> apply anchor | CLEAN |
| R18b watermark conflict, anchor unauthenticated/conflicting | CAS mismatch; auth invalid/conflict | preserve evidence -> quarantine | QUARANTINED |
| R19 fork during restore | fork evidence | M1 -> quarantine | authorized resolution only |
| R20a key rotation overlap, trusted key available | old key invalid; new key trusted | verify old/new -> resume | CLEAN |
| R20b key rotation overlap, trusted key unavailable | old key invalid; no trusted key | preserve evidence -> suspend | SUSPENDED |
| R21 recovery ack lost | recovery committed/unknown | read O1 -> idempotent retry | CLEAN if matching |

`SUSPENDED` permits only read/verify/recovery; `QUARANTINED` permits only evidence
preservation and authorized reconciliation. No normal transaction, epoch, or
compaction is allowed until the release condition is met.

## 7.34 Identity lifecycle, invariant, and fault model

States: `UNSEEN` -> `RESERVED` -> `COMMITTED` -> `TOMBSTONED`; any authenticated
conflict -> `CONFLICTED`; any unresolved evidence -> `QUARANTINED`. Re-acceptance
is prohibited for RESERVED/COMMITTED/TOMBSTONED/CONFLICTED/QUARANTINED. An
incomplete RESERVED identity is not released; it remains permanent unless an
authorized recovery proves it was never accepted, in which case it becomes
TOMBSTONED (still non-reusable).

Invariant: for every tx_id that entered RESERVED or later, no future state accepts
it as new. Induction: base reservation appends permanent evidence; normal commit
preserves it; epoch transition carries the same ledger; compaction retains
tx_id/identity/tombstone; restore verifies anchor/watermark before use; fork
preserves both histories and quarantines; key rotation preserves records; recovery
retains evidence. No path deletes the only record.

Fault model: external anchor durable/linearizable CAS, independent failure domain,
permanent identity-history retention, authenticated keys in KMS/HSM, no rollback
by ordinary local restore, and provider failover preserving monotonicity. If any
is unavailable/violated: no new reservation, no watermark rollback, no empty-ledger
reconstruction, qualification prohibited until restored.

Impossibility boundary: if all local copies and all trusted external evidence can
be erased/rolled back together, prior use cannot be distinguished from non-use.
The contract then remains permanently blocked or requires a new cryptographically
non-overlapping identity namespace with external authorization and non-overlap
proof. It does not claim unconditional non-reuse.

Three claims: (A) mathematical invariant under the fault model; (B) implementation
prerequisites; (C) production evidence. A is not C; B must be enforced and C tested.

## 7.35 Twenty adversarial scenarios

| # | Scenario | Outcome |
|---|---|---|
| 1 | crash after every local write | §7.32 L row; retry same ID |
| 2 | crash after every external write | §7.32 E row; read anchor |
| 3 | crash after every ack | §7.32 A row; idempotent read |
| 4 | duplicate commit retry | same op_id; committed result |
| 5 | concurrent commit retry | one CAS winner; loser rereads |
| 6 | concurrent epoch transition | one transition winner; loser rereads |
| 7 | compaction interrupted after watermark | old watermark until CAS; idempotent |
| 8 | tombstone write lost | retain RESERVED; no reuse |
| 9 | backup older than watermark | anchor/watermark verification fails; no new tx |
| 10 | two copies conflicting successors | fork evidence; quarantine |
| 11 | anchor unavailable during restore | SUSPENDED; no normal ops |
| 12 | anchor timeout after CAS | read anchor; idempotent success/conflict |
| 13 | key rotation during compaction | trusted key set; suspend if unavailable |
| 14 | key rotation during restore | verify old/new keys; suspend if unverifiable |
| 15 | fork evidence after compaction | retain fork evidence; quarantine |
| 16 | all local ledgers lost | anchor-only recovery; else permanently blocked |
| 17 | external anchor unavailable | SUSPENDED; no reservation |
| 18 | external anchor permanently lost | permanently blocked; no new namespace without proof |
| 19 | recovery ack lost | O1 idempotent read |
| 20 | committed tx_id replayed after lifecycle | tombstone/anchor rejects; no reuse |

All outcomes preserve identity evidence; none permits normal acceptance without
authenticated continuity.

## 7.36 Crash-row correction and coverage

| Original | Distinct states | Corrected rows | Recovery | Verification |
|---|---|---|---|---|
| A3 | not submitted; unknown; accepted | A3a/A3b/A3c | retry A3; read anchor; verify | external state distinguished |
| B1 | not submitted; unknown; accepted | B1a/B1b/B1c | retry B1; read transition; verify | epoch state distinguished |
| D1 | not submitted; unknown; accepted | D1a/D1b/D1c | retry D1; read checkpoint CAS | checkpoint state distinguished |
| H1 | not submitted; unknown; accepted | H1a/H1b/H1c | retry H1; read watermark | watermark state distinguished |
| J1 | not submitted; unknown; accepted | J1a/J1b/J1c | retry J1; read anchor | anchor state distinguished |
| L2 | not submitted; unknown; accepted | L2a/L2b/L2c | retry L2; read anchor | reconcile state distinguished |
| N1 | not submitted; unknown; accepted | N1a/N1b/N1c | retry N1; read key manifest | key state distinguished |

Coverage: 26 operations × B/D/L/E = 104 mandatory boundary classes; each corrected
row has exactly one recovery classification. A3c/B1c/D1c/H1c/J1c/L2c/N1c require
authenticated external evidence before commit; A3a/B1a/D1a/H1a/J1a/L2a/N1a may
retry the same operation ID; A3b/B1b/D1b/H1b/J1b/L2b/N1b are indeterminate until
the authoritative read completes.

## 7.37 Restore-case truth tables (split cases)

| Case | Predicate | Evidence | Action | Retry | Terminal |
|---|---|---|---|---|---|
| R6a | segment missing; anchor record | authenticated | reconstruct | recovery_id | CLEAN after match |
| R6b | segment missing; no anchor record | unauthenticated/absent | no reconstruction | none | INCOMPLETE |
| R7a | corrupt; anchor record | authenticated | restore from anchor | recovery_id | CLEAN after match |
| R7b | corrupt; no anchor record | unauthenticated/absent | no reconstruction | none | INCOMPLETE |
| R16a | tx one copy; anchor commitment | authenticated | reconstruct | recovery_id | CLEAN |
| R16b | tx one copy; no anchor commitment | absent | suspend | none | SUSPENDED |
| R17a | compaction gap; evidence covers | authenticated | restore segment/checkpoint | recovery_id | CLEAN |
| R17b | gap; evidence missing | absent | no reconstruction | none | INCOMPLETE |
| R18a | watermark conflict; anchor valid | authenticated | apply anchor watermark | recovery_id | CLEAN |
| R18b | watermark conflict; anchor invalid/conflict | unauthenticated/conflicting | quarantine | none | QUARANTINED |
| R20a | key rotation; trusted key available | authenticated | verify old/new | recovery_id | CLEAN |
| R20b | key rotation; no trusted key | unavailable | suspend | none | SUSPENDED |

No case retains multiple terminal outcomes. `CLEAN` requires authenticated
continuity; absence of evidence never selects `CLEAN`.

## 7.38 Identity lifecycle transition proof

Identity states: UNSEEN, RESERVED, COMMITTED, TOMBSTONED, CONFLICTED, QUARANTINED.
Permanent consumption: RESERVED or later. No transition returns to UNSEEN.

| Operation | Before | After | History discard | Reuse possible |
|---|---|---|---|---|
| normal commit | RESERVED | COMMITTED | no | no |
| epoch transition | any | same identity state | no | no |
| checkpoint create | any | same | no | no |
| checkpoint restore | any | same/verified | no | no |
| compaction prepare | any | same | no | no |
| compaction execute | any | same | payload only | no |
| compaction finalize | any | same | no | no |
| watermark advance | any | same | no | no |
| tombstone persist | COMMITTED | TOMBSTONED | no | no |
| tombstone recovery | any | same | no | no |
| interrupted compaction | any | same/INCOMPLETE | no | no |
| stale backup | any | verified or blocked | no | no |
| two-copy restore | any | one authoritative | no | no |
| fork detection | any | CONFLICTED/QUARANTINED | no | no |
| fork resolution | CONFLICTED | TOMBSTONED/QUARANTINED | no | no |
| key rotation | any | same | no | no |
| recovery ack | any | same | no | no |
| anchor timeout | any | same/unknown | no | no |
| anchor unavailable | any | SUSPENDED | no | no |
| anchor rollback/loss | any | QUARANTINED/blocked | no | no |
| ledger corruption | any | INCOMPLETE/QUARANTINED | no | no |
| missing segment | any | INCOMPLETE | no | no |
| unknown commit | RESERVED | RESERVED/QUARANTINED | no | no |
| concurrent reserve | UNSEEN | one RESERVED; loser rejected | no | no |

Invariant: for every tx_id entering RESERVED or later, no future state accepts it
as new. Induction: base reservation is durable; commit/epoch/checkpoint/compaction/
watermark/tombstone/restore/fork/key rotation/recovery preserve or strengthen the
record; no operation deletes the only evidence. Critical cases: watermark without
tombstone is impossible because watermark CAS requires retained tombstone proof;
tombstone ack loss retries same ID; stale backup fails anchor/watermark verification;
fork resolution retains both histories; key rotation preserves identity scope;
anchor unavailability prohibits reservation; all-local loss blocks without anchor;
permanent anchor loss remains blocked unless a formally authorized non-overlapping
namespace is established.

Fault model: external anchor durable/linearizable CAS, independent failure domain,
permanent retention, authenticated KMS/HSM keys, no local-backup rollback. If any
is unavailable/violated: no reservation, no watermark rollback, no empty-ledger
reconstruction, qualification blocked.

Claims: (A) mathematical invariant under fault model; (B) implementation
prerequisites; (C) production evidence. A does not prove C.

## 7.39 Cross-section consistency

| Transition | Inventory | Crash | Restore | Identity | Terminal |
|---|---|---|---|---|---|
| normal commit | A1–A5 | §7.32 | R1–R5 | RESERVED→COMMITTED | commit/CAS |
| epoch | B1–B2 | §7.32 | R12/R14 | same | epoch+1 |
| checkpoint | C1–D1/P1 | §7.32 | R8–R10 | same | verified |
| compaction | E1–H1 | §7.32 | R17–R18 | same | watermark |
| tombstone | I1 | §7.32 | R17 | COMMITTED→TOMBSTONED | permanent |
| anchor | J1 | §7.32 | R11–R13 | same | external |
| restore | K1–K2 | §7.32 | R1–R21 | same/verified | CLEAN/SUSPENDED/QUARANTINED |
| fork | M1 | §7.32 | R19 | CONFLICTED | quarantine |
| key rotation | N1–N2 | §7.32 | R20 | same | verified/suspend |
| recovery ack | O1 | §7.32 | R21 | same | idempotent |

## 7.40 Targeted adversarial scenarios

| # | Scenario | Terminal |
|---|---|---|
| 1 | seven ambiguous rows split | A3a–N1c single outcomes |
| 2 | every split state | read/retry/quarantine |
| 3 | R6/R7/R16/R17/R18/R20 predicates | single terminal |
| 4 | recovery failure after each step | retry recovery_id |
| 5 | watermark advanced, tombstone missing | impossible; no watermark CAS |
| 6 | tombstone ack lost | same ID retry; no second identity |
| 7 | stale backup after compaction | anchor/watermark verification fails |
| 8 | fork resolution different histories | both retained; quarantine |
| 9 | key rotation during identity recovery | trusted key or suspend |
| 10 | anchor permanently lost | permanently blocked |
| 11 | all local ledgers lost | anchor-only or blocked |
| 12 | unknown commit then replay | RESERVED/QUARANTINED; no reuse |
| 13 | concurrent same tx_id | one RESERVED; loser rejected |

All outcomes prohibit identity reuse and normal acceptance without authenticated
continuity.

## 7.41 Authoritative external request protocol

Local absence of a submission marker or acknowledgement does **not** prove
non-submission. A request may have been transmitted, not processed, processed with
a lost response, or accepted. Local state therefore maps to multiple possible
external histories and MUST be handled as `OUTCOME_UNKNOWN` until an authoritative
query resolves it.

Canonical request fields: `namespace`, `tx_id`, `request_digest`, `epoch`,
`expected_sequence`, `predecessor_digest`, `payload_digest`. `request_digest =
SHA-256("UVE:request:1\0" || canonical_request)`. `idempotency_key =
SHA-256("UVE:req:1\0" || namespace || tx_id || request_digest || epoch)`.
Test vector: namespace `ns-test`, tx_id `tx-test-1`, request_digest 64×`a`,
epoch 1 -> `e07b4dd37448e6e531d45aaf1220b3f66f9f36db6aba527b722019a64b0236d8`.

Authoritative query response must be authenticated and carry `namespace`, `tx_id`,
`request_digest`, `epoch`, `sequence`, `predecessor_digest`, `status`, `record_digest`,
`auth_alg`, `key_id`, `signature`. Verification: namespace/tx_id/epoch/request_digest
match; signature valid; key trusted/not revoked; record digest matches; predecessor
and sequence continuous; read is linearizable/strongly consistent. A received
response is not authoritative without all checks.

Outcome enum: `CONFIRMED_NOT_ACCEPTED`, `CONFIRMED_ACCEPTED`, `CONFLICT`,
`OUTCOME_UNKNOWN`, `EXTERNAL_AUTHORITY_UNAVAILABLE`, `INVALID_OR_UNVERIFIABLE_RESPONSE`.
Mapping:
- CONFIRMED_ACCEPTED -> commit only with matching record digest.
- CONFIRMED_NOT_ACCEPTED -> retry same idempotency key/request digest.
- CONFLICT -> quarantine; no new identity.
- OUTCOME_UNKNOWN -> query; no retry with new identity.
- EXTERNAL_AUTHORITY_UNAVAILABLE -> SUSPENDED.
- INVALID_OR_UNVERIFIABLE_RESPONSE -> QUARANTINED.

Retry never changes tx_id, request_digest, idempotency_key, namespace, or epoch.
Same key + same digest is idempotent; same key + different digest is CONFLICT.
Timeout is never rejection. Unknown outcome never releases the identity.

| Local state | Possible external histories | Safe action |
|---|---|---|
| no local ack | not sent / sent-not-processed / accepted-lost | query authority; OUTCOME_UNKNOWN |
| local RESERVED | not sent / accepted | query; commit only on match |
| local ack | accepted / duplicate | query; idempotent |
| local write failed | not sent / accepted | query; no new identity |

Mandatory cases: never transmitted; transmitted not processed; processed ack lost;
accepted local ledger write fails; ack received local persistence fails; delayed
acceptance after retry; conflicting stale replica; duplicate same digest; same
identity different digest; authority unavailable indefinitely. Each maps to the
table above; no case assumes non-submission.

## 7.42 Authoritative anchor evidence and deterministic restore

Authoritative anchor evidence must include: source endpoint/namespace; `anchor_id`,
`ledger_id`; canonical record bytes; `auth_alg`, `key_id`, `signature`; `epoch`,
`sequence`, `predecessor_digest`, `record_digest`; `last_covered_sequence`; read
consistency marker. Verification order: source identity -> signature/key validity
-> canonical digest -> epoch/sequence continuity -> predecessor linkage ->
freshness (`sequence >= known_authoritative_sequence`) -> conflict check. A valid
signature alone is not freshness or authority.

Predicate values are `TRUE`, `FALSE`, `INDETERMINATE`. `INDETERMINATE` never selects
CLEAN or RELEASE; it selects the fail-closed row.

| Case | Predicate (all must be TRUE) | Ordered action | Terminal |
|---|---|---|---|
| R6a | anchor record authentic; tx/namespace matches; sequence continuous; gap covered | Q1 read -> V1 verify -> W1 apply -> R1 release | CLEAN |
| R6b | anchor record absent or unauthenticated | Q1 read -> no write | INCOMPLETE |
| R7a | corrupt local; anchor record authentic/continuous | Q1 -> V1 -> W1 replace -> R1 | CLEAN |
| R7b | corrupt local; anchor absent/unauthenticated | Q1 -> no write | INCOMPLETE |
| R16a | anchor commitment authentic; tx matches; sequence continuous | Q1 -> V1 -> W1 reconstruct -> R1 | CLEAN |
| R16b | anchor commitment absent/unauthenticated | Q1 -> no write | SUSPENDED |
| R17a | authenticated evidence covers gap; watermark continuous | Q1 -> V1 -> W1 restore -> R1 | CLEAN |
| R17b | evidence missing or unauthenticated | Q1 -> no write | INCOMPLETE |
| R18a | anchor watermark authentic and newer; continuity valid | Q1 -> V1 -> W1 apply watermark -> R1 | CLEAN |
| R18b | anchor watermark unauthenticated/conflicting | Q1 -> preserve evidence | QUARANTINED |
| R20a | trusted old/new key; signature valid; continuity valid | Q1 -> V1 -> W1 verify -> R1 | CLEAN |
| R20b | trusted key unavailable/unverifiable | Q1 -> no write | SUSPENDED |

Each Q1/V1/W1/R1 has a stable operation ID, retry identity, durable result, crash
behavior, and acknowledgement-loss behavior. A recovery failure repeats the same
operation ID; a changed payload is CONFLICT. Release requires authenticated
continuity and identity evidence; local reconstruction alone never releases.

## 7.43 Permanent identity transition proof

Consumed identity: any tx_id entering RESERVED or later. Evidence tuple:
`(namespace, tx_id, request_digest, epoch, reservation_record, commit_record,
tombstone_record, anchor_coverage)`. Normal commit durable order:
I1 append RESERVED + fsync -> I2 anchor CAS (idempotency key) -> I3 read/verify
acceptance -> I4 append COMMITTED + fsync -> I5 release. RESERVED is durable before
any external consumption. A crash after I2 before I3 is OUTCOME_UNKNOWN; identity
stays RESERVED.

| Operation | Durable order | Linearization | Preserves invariant |
|---|---|---|---|
| normal commit | I1,I2,I3,I4,I5 | anchor CAS | yes |
| epoch transition | ledger epoch record, anchor CAS | anchor CAS | yes |
| checkpoint create | checkpoint write+fsync | fsync | yes |
| checkpoint restore | verify anchor/checkpoint, apply | verified read | yes |
| compaction prepare | manifest write | fsync | yes |
| compaction execute | rewrite payloads | segment commit | yes |
| compaction finalize | verify chain | verification | yes |
| watermark advance | tombstone proof, CAS | CAS | yes |
| tombstone persist | append+fsync | fsync | yes |
| tombstone recovery | read/verify, no delete | verified read | yes |
| interrupted compaction | retain old watermark | none | yes |
| stale backup | reject by anchor/watermark | verified read | yes |
| two-copy restore | one anchor CAS winner | CAS | yes |
| fork detection | retain both, quarantine | evidence write | yes |
| fork resolution | retain both, authorized resolution | CAS | yes |
| key rotation | publish key manifest, verify old/new | key CAS | yes |
| recovery ack | append recovery record | fsync | yes |
| anchor timeout | query same idempotency key | query | yes |
| anchor unavailable | suspend; no reservation | none | yes |
| anchor rollback/loss | quarantine; no resume | none | yes |
| ledger corruption | INCOMPLETE; no delete | none | yes |
| missing segment | INCOMPLETE; no delete | none | yes |
| unknown commit | keep RESERVED; query | query | yes |
| concurrent reserve | one RESERVED; loser rejected | CAS | yes |

Induction: base I1 consumes; each operation either preserves the record, strengthens
it, or enters SUSPENDED/QUARANTINED; no operation deletes the only evidence. Critical
cases: watermark without tombstone impossible (CAS precondition); tombstone ack
loss retries same ID; stale backup fails verification; fork retains both histories;
key rotation preserves namespace; anchor unavailable prohibits reservation; all
local loss blocks; permanent anchor loss remains blocked unless a formally
authorized non-overlapping namespace with historical binding is established.

Fault model: durable linearizable anchor CAS, authoritative query, independent
failure domain, permanent retention, KMS/HSM custody, no local-backup rollback.
Violation -> no reservation, no watermark rollback, no empty-ledger resume,
qualification blocked. (A) mathematical invariant under model; (B) contract
requirements; (C) production evidence not proven.

## 7.44 Cross-section consistency

| Section | Operation IDs | Terminal/evidence |
|---|---|---|
| inventory/crash | A1–P2 | §7.32/§7.36 |
| external request | request idempotency key | §7.41 outcomes |
| restore | R1–R21 + splits | §7.42 predicates |
| identity | I1–I5 | §7.43 |
| epoch | B1–B2 | transition id/digest |
| compaction/watermark | E1–H1 | tombstone proof |
| fork/key/recovery | M1/N1/N2/O1 | quarantine/suspend |

No section may emit a legacy CAS code, reuse a tx_id, release without authenticated
continuity, or select CLEAN on INDETERMINATE evidence.

## 7.45 Adversarial self-review

| # | Counterexample | Result |
|---|---|---|
| 1 | two external histories, same local state | query authority; OUTCOME_UNKNOWN |
| 2 | invalid/stale anchor | never CLEAN; INCOMPLETE/QUARANTINED |
| 3 | repeated recovery different identity | CONFLICT; quarantine |
| 4 | crash between durable writes | RESERVED retained; query |
| 5 | compaction removes needed identity | prohibited by watermark precondition |
| 6 | old backup restores consumed ID | verification fails; blocked |
| 7 | fork resolution drops branch | both histories retained; quarantine |
| 8 | key rotation makes evidence unreadable | trusted key or suspend |
| 9 | all evidence lost | no empty-ledger resume; blocked |
| 10 | request never sent vs sent-unprocessed | indistinguishable; query |
| 11 | accepted but local write fails | RESERVED + query; no reuse |
| 12 | ack lost after acceptance | query same idempotency key |
| 13 | duplicate same digest | idempotent |
| 14 | same identity different digest | CONFLICT |
| 15 | authority unavailable | SUSPENDED |
| 16 | stale replica response | INVALID/UNVERIFIABLE; quarantine |
| 17 | delayed acceptance after retry | query; idempotent |
| 18 | watermark newer than tombstone set | precondition violation; no advance |
| 19 | quarantine persistence interrupted | retry same recovery ID |
| 20 | recovery ack lost | read recovery record; idempotent |

All outcomes are fail-closed and prohibit identity reuse.

## 8. Self-audit

| Check | Result |
|---|---|
| Every matrix code in registry | PASS (mechanical check §2.1) |
| Every registry code tested/covered | PASS (N39/N40) |
| Canonical vectors deterministic | PASS (§3.2) |
| Signature domains separated | PASS (§3.1) |
| Root/registry transitions complete | PASS (§4) |
| Historical/current authorization separated | PASS (§4.3) |
| EV types/formula/FX/tolerance | PASS (§5) |
| Calibration artifacts immutable | PASS (§5.4) |
| All 212 original IDs preserved | PASS (matrix) |
| New IDs unique | PASS (N25–N44) |
| Single-valued test outcomes | PASS |
| No unresolved fourth-review P0 | PASS (conditions mapped) |

Residual risks: empirical calibration values, operational KMS/HSM/registry
implementation, and source-level wiring require Phase 2 work and a fifth review.

## 9. Final status

**REVISION 22 AUTHOR-COMPLETE — AWAITING TWENTY-THIRD INDEPENDENT ROLE B REVIEW — PHASE 2 REMAINS BLOCKED.**

Phase 2 remains unauthorized. A fifth independent Role B review and explicit
project-owner approval are required before any Phase 2 implementation.
