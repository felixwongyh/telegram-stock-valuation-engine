# T29 — Final Qualification Remediation Report

**Role:** A — Reverse DCF Qualification Architecture Engineer  
**Date:** 2026-12-12  
**Repository:** `felixwongyh/telegram-stock-valuation-engine`  
**Branch:** `agent/t18-a03-m5-phase1a-fix2`  
**HEAD:** `0ffbb734cab70e0a1365a4e651bc723244e5fbff`  
**T28 audit:** `docs/audit/T28_ROLE_B_INDEPENDENT_T27_REVIEW.md` (preserved, SHA256 `4034a4743e95b8d4e5a69bdac7087862b3b16b58ae649c34b102a89c1d1b25b0`)

## 1. T28 finding-by-finding remediation

### F-01 — Public registration authorized a fake result

**Before:** `register_trusted_execution(fake)` made a caller-created object
authoritative.

**After:** `register_trusted_execution`, `unregister_trusted_execution` and
`is_registered_execution` are removed. There is no public result-registration
API. A record is created only by the private `_finalize_result` path in
`ValuationResult.run`.

**Evidence:** `test_public_registration_api_is_gone`,
`test_fake_result_with_copied_identity_is_unqualified`.

### F-02 — Duck-typed trusted objects authorized SOLVED

**Before:** `evaluate_final_qualification` accepted any object with
`verify() -> True`, matching fingerprints and six forged `GateResult`s.

**After:** `evaluate_final_qualification` requires
`type(trusted) is TrustedQualification`, an active private execution ledger
entry, a valid HMAC, matching facts/identity fingerprints and all six
`owner="model-execution"` / `executed=True` gates. Public attachment cannot
supply a record.

**Evidence:** `test_duck_typed_trusted_and_forged_gates_are_unqualified`,
`test_trusted_qualification_is_not_constructible`.

### F-03 — Cross-ticker context with the same CIK qualified

**Before:** the builder checked CIK but not ticker; AAPL context could qualify
MSFT if the CIK was unchanged.

**After:** `ValuationEvidenceContext.ticker` is required; the builder compares it
to the target ticker and rejects `CONTEXT_TICKER_MISMATCH`.

**Evidence:** `test_cross_ticker_same_cik_is_rejected`.

### F-04 — Wrong share-count concept/basis qualified

**Before:** only the numeric share value was compared.

**After:** the builder validates target `ShareCountBasis`, context `share_basis`,
approved concept set and actual shares observation concept; it rejects a
weighted-average diluted concept when the target basis is TTM/period-end, and
checks the shares period against the TTM period.

**Evidence:** `test_wrong_share_concept_is_rejected`,
`test_wrong_basic_diluted_basis_is_rejected`,
`test_wrong_share_period_is_rejected`.

### F-05 — Forged filing accession qualified

**Before:** a syntactically valid accession was accepted without source
validation.

**After:** the context must carry an immutable `source_records` entry for every
accession with matching CIK, period, filing date and source SHA256; a
tamper-evident provenance digest must also match. A fabricated accession has no
matching record and is rejected even when the digest is recomputed.

**Evidence:** `test_forged_filing_accession_is_rejected`,
`test_wrong_filing_cik_and_future_filing_are_rejected`.

### F-06 — Issuer CIK absent from valuation identity

**Before:** changing `data.cik` left the identity unchanged and preserved SOLVED.

**After:** identity includes an `issuer` block with `data.cik`, market CIK and
issuer name; changing CIK changes the identity and invalidates the old proof.

**Evidence:** `test_cik_mutation_invalidates_old_identity`.

### F-07 — Serialized economic claim passed the economic gate

**Before:** `economic_validity={"passed": True}` could pass with no base FCF or
FCF reconciliation.

**After:** the serialized-pass fallback is removed. The gate recomputes from
finite `rd_base_fcf` and `rd_projection_vs_reported_fcf.relative_gap`; missing
inputs fail with `ECONOMIC_EVIDENCE_MISSING`.

**Evidence:** `test_missing_economic_and_numerical_inputs_fail_closed`,
`test_forged_economic_and_numerical_claims_do_not_authorize`.

### F-08 — OCF/capex mismatch accepted by the builder

**Before:** aggregate FCF was checked; components were left to a later model
check.

**After:** the builder checks OCF and capex against TTM cash-flow fields,
including capex sign, and checks reported FCF against OCF+capex when both are
authorized. `EVIDENCE_COMPONENT_MISMATCH` is returned before QUALIFIED.

**Evidence:** `test_ocf_capex_and_sign_mismatches_are_rejected`.

### F-09 — Configuration version was currency

**Before:** `facts["config_version"]` was `market.currency`.

**After:** `config_version` is an explicit model configuration marker, and the
identity includes a deterministic `configuration` block from
`DEFAULT_DCF_CONFIG` and `DEFAULT_REVERSE_DCF_CONFIG`. Changing relevant config
invalidates the old proof.

**Evidence:** `test_configuration_and_contract_mutations_invalidate_identity`.

### F-10 — Benchmark collector/report demotion

**Status:** remains conservative. Serialization never restores authority;
collector/report may report UNQUALIFIED when no live execution record exists.
This is intentional and safer than serializing authority.

**Evidence:** `test_benchmark_report_never_restores_solved_authority`,
`test_serialized_report_and_dashboard_do_not_upgrade_authority`.

### F-11 — Copied/sealed proof verifier

**Status:** sealed proof verification remains integrity-only; it is not accepted
as execution authority. No public caller can use it to set `_qualification_authority`.

### F-12 — Numerical gate trusted serialized eligibility

**Before:** all ten serialized checks could be supplied by the caller.

**After:** the gate requires actual finite price, TTM shares, revenue, base FCF,
FCF gap, CAGR, band and solver metadata before consulting the checks. Serialized
checks are diagnostics, not the sole proof.

**Evidence:** `test_forged_economic_and_numerical_claims_do_not_authorize`,
`test_missing_economic_and_numerical_inputs_fail_closed`.

### F-13 — Production M1–M5 ingestion absent

**Status:** `PRODUCTION_QUALIFICATION_READINESS = BLOCKED`.

There is still no production source for genuine filings, accessions,
availability dates, observations, mappings and qualified snapshots. Real stocks
without evidence remain UNQUALIFIED. M5 must not begin.

## 2. Old versus new authorization

| Concern | T25/T27 | T29 |
|---|---|---|
| Result registration | public `register_trusted_execution` | removed |
| Caller-created result | registrable | public attach cannot authorize |
| Trusted object | duck-typed attributes | exact type + active record + exact result weakref |
| Attachment | public, could issue | public is diagnostic only; private `_finalize_result` issues |
| Copied result | could be registered | no execution record; public attach unqualified |
| Copied identity | could be attached | no execution record; unqualified |
| Serialized proof | sometimes treated as capability | integrity only; never authority |
| Economic gate | serialized pass fallback | recomputed actual inputs |
| Numerical gate | serialized checks | actual inputs + solver meta + checks |
| Identity | omitted CIK/ticker/config | ticker + CIK + config + contract + cutoff |
| Share evidence | numeric only | basis + concept + period + source |
| Accession | shape only | immutable source record + digest |
| FCF components | later model check | builder rejects mismatch |

## 3. Actual normalized input flow

```text
provider/source data
  -> FinancialNormalizer / DataValidator
  -> ReverseDCFModel.calculate (actual model)
  -> price-basis and share-basis gates
  -> _finalize_result
       -> build_qualification_context(data, context)
            - target ticker/CIK/cutoff
            - share basis/concept/period
            - provenance digest/source records
            - revenue/shares/FCF/OCF/capex values
       -> build_valuation_input_identity(data, result, ...)
            - security, issuer CIK, configuration, cutoff
            - TTM/annual statements, market, result breakdown, evidence
       -> _execute_trusted_gates(facts)
            - economic / numerical / financial / evidence / price / eligibility
       -> _execute_and_issue(facts, identity, result, execution=record)
       -> evaluate_final_qualification(facts, trusted=record, current_identity)
  -> final_status
```

## 4. Tests

### T29 adversarial suite

`tests/test_t29_final_qualification_architecture.py` — 27 tests:

- public registration absent;
- fake result with copied identity;
- shallow/deep copies;
- duck-typed trusted object and forged six gates;
- direct issuance refusal;
- non-constructible trusted object;
- cross-ticker same-CIK;
- cross-CIK;
- CIK mutation;
- changed WACC/TG/currency/contract;
- wrong share concept;
- wrong basic/diluted basis;
- wrong share period;
- forged accession;
- wrong filing CIK/future filing;
- OCF/capex/sign mismatch;
- missing economic/numerical inputs;
- forged economic/numerical claims;
- cached/replayed serialized SOLVED;
- benchmark report;
- missing/malformed/builder exception;
- public attach without execution;
- configuration/contract mutation;
- model execution exception;
- serialized report/dashboard authority.

### Commands and results

```text
python -m pytest tests/test_t29_final_qualification_architecture.py -q
27 passed

python -m pytest tests/test_t23_final_qualification.py \
  tests/test_t25_trusted_qualification.py \
  tests/test_t27_trusted_qualification.py \
  tests/test_t29_final_qualification_architecture.py -q
113 passed

python -m pytest tests/audit/test_t18_a03_m1_sec_fetcher.py \
  tests/audit/test_t18_a03_m2_filing_facts.py \
  tests/audit/test_t18_a03_m3_concept_resolver.py \
  tests/audit/test_t18_a03_m4_cutoff_integrity.py \
  tests/audit/test_t18_a03_m5_snapshot_composer.py \
  tests/audit/test_t18_a04_valuation_qualification.py \
  tests/audit/test_t18_a05_price_basis.py -q
802 passed

python -m pytest -q
4432 passed, 8 skipped, 0 failed, 0 errors
(12,135 warnings; all are pre-existing datetime.utcnow()/fixture-scope/
scikit-learn version warnings, not T29 failures)
```

Frozen T03:

```text
5 passed
UNQUALIFIED 15 / NO_SOLUTION_MATHEMATICAL 12 / DATA_ERROR 10 /
MODEL_NOT_APPLICABLE 6 / SOLVED_OUTSIDE_ECONOMIC_BAND 6 / SOLVED 0
```

No threshold, warning strictness or economic band was changed.

## 5. Remaining limitations

1. **Same-interpreter malicious code** can import private finalizers. This design
   protects supported production APIs, not an interpreter that already executes
   hostile code.
2. **No production M1–M5 source** exists. Test contexts use synthetic evidence
   and synthetic source records; production remains BLOCKED.
3. **Benchmark/report** deliberately demote serialized qualification to
   UNQUALIFIED because serialization cannot preserve execution authority.
4. **Sealed proofs** remain integrity evidence only; they are not authorization.
5. **T28 baseline discrepancy:** the observed branch/HEAD differs from the T28
   report's requested T18 baseline; this report records the actual working tree.
6. No `commit`, `push`, `merge` or deployment was performed.

## 6. Acceptance decision

The T28 bypasses are closed in the supported public path:

- no public registration API;
- no duck-typed trusted authorization;
- no copied result/identity authorization;
- ticker + CIK + share basis + source record binding;
- economic/numerical gates recomputed from actual inputs;
- serialized claims remain diagnostic only;
- production readiness remains **BLOCKED**.

M5 must not begin without separate authorization.
