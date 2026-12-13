# T27 — Trusted Qualification Remediation

**Role:** Role A — Reverse DCF Qualification Remediation Engineer  
**Date:** 2026-12-12  
**Repository:** `felixwongyh/telegram-stock-valuation-engine`  
**Branch:** `agent/t18-a03-m5-phase1a-fix2`  
**HEAD:** `0ffbb734cab70e0a1365a4e651bc723244e5fbff`  
**Working tree:** dirty; T25/T26 changes were already uncommitted

## A. Baseline

- T26 report preserved at `docs/audit/T26_ROLE_B_INDEPENDENT_TRUSTED_QUALIFICATION_REVIEW.md`.
- T26 SHA256: `a3d1a26d790b30b42716d7b22195471efdc8f0435c7175f4abbe34b9cdc61e29`.
- T25 implementation files were already uncommitted; no commit/push/PR was made.
- New T27 module SHA256 at report time:
  - `analysis/valuation_input_identity.py`: `4cbd9ee633182a0c4fc0953b8de8e25ce7f3e16101f89c7309251c0d2040a4c9`
  - `analysis/final_qualification.py`: `242f4bc8aa9e1dea71b9b7f1beb6039cebc8ac25b159329ecfb1d09c901cc1c9`
  - `analysis/evidence_context_builder.py`: `ed0068d7bfe24b6c13b17944705bd44bbb8cd3a498ef22268746b2d23216a381`
  - `models/base.py`: `07742a7d3496955df8be1deaee141b31005bc7fbad7453b9f2a6eec03b9aa93a`

## B. T26 finding closure

| T26 finding | Status | Change | Evidence |
|---|---|---|---|
| F-01 incomplete fingerprint | FIXED | New `analysis/valuation_input_identity.py`; complete normalized identity includes OCF, capex/sign, FCF, operating income, debt, cash, revenue, shares, share basis, price/timestamp, statement periods, filing accession/CIK, context/snapshot provenance, cutoff, contract/model versions, WACC/terminal growth/solver breakdown | 16 one-field mutation tests; identity changes and old proof is refused |
| F-02 `_issue` minting | FIXED | Removed `_issue` and gate-accepting `_create`; `_execute_and_issue` executes six gates itself; `TrustedQualification` has no public constructor | `test_issue_and_gate_constructor_are_not_public_authority`; source mutation 20 failures |
| F-03 copied identity/fake result | FIXED | `ReverseDCFModel.run` registers the exact result object; `attach` requires `is_registered_execution(result)` | fake, shallow-copy, deep-copy tests; source mutation 2 failures |
| F-04 stale/cross-ticker context | FIXED | `build_qualification_context` requires explicit target CIK/cutoff; compares context cutoff, CIK and periods; attach uses it | stale cutoff, cross-CIK, period tests |
| F-05 self-referential snapshot | FIXED | `validate_snapshot_values` now compares payload entity/cutoff/period against caller target before `require_qualified` | foreign CIK, old cutoff, missing target tests |
| F-06 production ingestion absent | NOT IMPLEMENTED | No M1–M5 production source; Telegram/collector pass no evidence; builder returns `UNAVAILABLE_NO_EVIDENCE` | all real stocks remain unqualified |
| F-07 benchmark inconsistency | MITIGATED | Collector cannot preserve the in-process capability; `evaluate` requires current identity, so collector/report both explicitly unqualified; report never promotes cached proof | benchmark report agreement test |
| F-08 public verifier implication | MITIGATED | `verify_final_qualification_dict` remains an integrity check only; `evaluate_final_qualification` never uses it as authority | serialized-proof replay test |
| F-09 HMAC/global claims | DOCUMENTED | HMAC is integrity only; arbitrary same-process code is out of scope; no security claim beyond that | design doc |
| F-10 canonicalization/contract | FIXED | Type-preserving canonical serialization rejects unsupported/non-finite values; contract version is part of identity | non-finite fail-closed tests; contract mutation test |

## C. Exact source changes

### `analysis/valuation_input_identity.py` (new)

- `canonical_value` / `canonical_json`: deterministic, type-tagged serialization.
- Rejects unsupported objects, non-string mapping keys, non-finite floats and
  excessive nesting; no `default=str`.
- `build_valuation_input_identity(data, result, ...)` captures complete normalized
  inputs and evidence identity.
- `valuation_input_fingerprint`.

### `analysis/final_qualification.py`

- `_canonical_json` delegates to strict `canonical_json`.
- `qualification_input_fingerprint(facts)` now fingerprints **all** serialized
  facts, not a selected field list.
- `TrustedQualification`:
  - no `_issue`;
  - no gate-accepting `_create`;
  - stores facts fingerprint, identity fingerprint, gates and HMAC;
  - `verify()` checks the full execution record.
- `_execute_and_issue(facts, identity, result)` requires the exact registered
  result, executes all six gates and constructs the record; gate
  ownership/name/execution are checked.
- `_TRUSTED_EXECUTIONS` registry:
  - `register_trusted_execution(result)`;
  - `unregister_trusted_execution(result)`;
  - `is_registered_execution(result)`.
- `attach_result_final_qualification`:
  - builds the complete valuation identity;
  - calls `build_qualification_context` with `target_cik=getattr(data,"cik",None)`
    and the valuation cutoff;
  - only issues when the exact result is registered and the model identity is trusted;
  - passes `current_identity` to `evaluate`.
- `evaluate_final_qualification(..., current_identity=...)`:
  - requires current identity for a trusted record;
  - compares current identity fingerprint and full facts fingerprint;
  - uses the executed facts, not a caller-mutated copy;
  - catches unrepresentable material inputs and fails closed.
- `FINAL_QUALIFICATION_SCHEMA` remains `t25-trusted-final-qualification-v1` for
  compatibility; the new identity schema is `t27-valuation-input-identity-v1`.

### `analysis/evidence_context_builder.py`

- `_validate_context` now requires target cutoff and target CIK, checks context
  cutoff, all observation CIKs and statement-period intersection.
- `validate_snapshot_values` now requires target CIK/cutoff, checks snapshot
  entity/cutoff/period before `require_qualified`.
- `build_qualification_context` accepts explicit `target_cik`.

### `models/base.py`

- `ReverseDCFModel.run` registers the exact result before attach and unregisters
  in `finally`; final qualification exception remains fail-closed (`DATA_ERROR`).
- `ValuationResult._clone` drops `_qualification_authority` on both shallow and
  deep copies; a clone is a payload copy, never a qualified execution.

### Tests

- New `tests/test_t27_trusted_qualification.py` (33 cases).
- Existing T18/T23/T25 fixtures were updated only where the stricter target CIK,
  cutoff, period and explicit current identity are now required.
- No test assertion was weakened to obtain `SOLVED`.

## D. Adversarial results

Independently reproduced and now refused:

- OCF, capex, capex sign, FCF, operating income, debt, cash, revenue, shares,
  share basis, price, price timestamp, statement period, currency, solver input,
  model version, contract version, filing accession and CIK mutations.
- Forged six-gate results / direct issuance: no public `_issue`/`_create`.
- Copied `ModelIdentity`, fake result, shallow copy and deep copy.
- Cross-ticker and cross-cutoff evidence context.
- Foreign snapshot, stale snapshot, missing target identity.
- Missing/malformed evidence.
- Cached historical `SOLVED` and serialized proof replay.
- Gate exception.
- Benchmark report cross-path consistency.

## E. Test results

```text
T23 + T25 + T27: 86 passed
T27 alone: 34 passed
Full suite: 4405 passed, 8 skipped, 0 failed, 0 errors
T03 frozen 49-ticker: 5 passed
```

Full-suite warnings: 46,864 (mostly `datetime.utcnow()` deprecations and
pytest-asyncio/deprecation warnings). No failures were hidden as environment
issues.

Source-level mutation checks:

```text
identity binding bypass: 20 failed, 13 passed
result registry bypass:  2 failed, 31 passed
source restored byte-identically (SHA256 equal)
```

## F. Real-stock status

The frozen T03 universe remains unchanged: no stock has production M1–M5
evidence, so **zero qualified SOLVED** is the expected and observed result.
NVDA, GOOGL, META, MSFT, ORCL, DUK, GE, NKE, COST, MCD and UNP were checked by
the T03 suite; no previous false-SOLVED case returned as qualified.

## G. Residual limitations

1. **Production M1–M5 ingestion is not implemented.** No real stock can be
   qualified end-to-end. This is explicit: `PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED`.
2. `FinancialData` does not carry a production CIK field; evidence contexts now
   require an explicit target CIK. Production must supply it from the identity
   resolver when ingestion is implemented.
3. The qualified snapshot path has no production source; it fails closed without
   target identity.
4. `FINAL_QUALIFICATION_SCHEMA` remains the T25 contract name for compatibility;
   the material identity has its own T27 schema. A future migration may rename it.
5. HMAC is an integrity mechanism only. Arbitrary code already executing in the
   same Python process is outside this design's security guarantees.
6. `verify_final_qualification_dict` / `verify_final_qualification_for_facts`
   are integrity checks, not authorization. They must not be used to promote
   serialized facts to `SOLVED`.

## H. Authorization

**T27 implementation is complete for the T26 P0/P1 boundary defects.**

**Production qualification readiness is NOT claimed** because genuine M1–M5
ingestion is not implemented. No commit, push, merge or deployment was performed.
