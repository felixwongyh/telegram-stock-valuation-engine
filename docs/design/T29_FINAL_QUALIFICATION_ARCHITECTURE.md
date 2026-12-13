# T29 — Final Qualification Architecture Reset

**Status:** implemented in working tree; production evidence ingestion remains BLOCKED.  
**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。  
**Related audit:** `docs/audit/T28_ROLE_B_INDEPENDENT_T27_REVIEW.md`.

## 1. Why the old architecture failed

T25/T27 treated a Python capability object as authority:

```text
run()
  register_trusted_execution(result)       # public
  attach(...)                              # checks registry + result._identity
  evaluate(..., trusted=<caller object>)   # duck-typed
```

The capability could be created, copied or simulated:

- `register_trusted_execution(fake)` authorized a fake object;
- `evaluate(..., trusted=FakeTrusted())` accepted any object with `verify()->True`;
- a copied `ValuationResult` could be registered;
- the identity omitted issuer CIK, target ticker and configuration;
- the evidence builder checked values but not share concept/basis, accession
  provenance or OCF/capex components;
- the economic gate converted a serialized `passed=True` claim into a pass.

HMAC protected a payload, but a payload is not proof that the current inputs
executed the gates. The same defect appears at every layer: **claims were
mistaken for execution**.

## 2. New trust model

### Untrusted

- serialized facts, cached statuses and stored `final_status`;
- caller-supplied `passed=True`, `economic_validity`, `solved_eligibility`;
- caller-supplied `GateResult` collections;
- copied identity/proof objects;
- caller-created `ValuationResult` objects and copied results;
- evidence contexts whose provenance/source records are not validated.

### Trusted source

Only data obtained through controlled provider/source interfaces and checked
against the exact target valuation: ticker, issuer CIK, currency, cutoff,
period, share basis, evidence values and immutable source records.

### Trusted execution

The controlled pipeline:

```text
ReverseDCFModel.run
  -> calculate(current normalized data)
  -> model validation / price-basis gate
  -> _finalize_result (private finalizer)
       -> evidence builder(current data + context)
       -> current valuation input identity
       -> all six gates recomputed
       -> one active execution record bound to this exact result
  -> evaluate_final_qualification
  -> result.breakdown["final_status"]
```

A mathematical `Solved` is only one input. It is never the final investment
qualification.

### Explicit limitation

This design does not defend against arbitrary malicious Python code already
executing in the same interpreter. A private finalizer can be imported by such
code. The required guarantee is narrower and testable: **supported production
APIs cannot accidentally or deliberately turn caller claims, copied objects or
serialized data into a qualified SOLVED**.

## 3. Authorization boundary

### Removed

- `register_trusted_execution`
- `unregister_trusted_execution`
- `is_registered_execution`
- public `_execution=` attachment parameter
- serialized economic-pass fallback
- caller-created trusted objects

### Kept / introduced

- `TrustedQualification` has no public constructor (`TypeError`).
- `_new_execution_record(result)` is private and binds the record to the exact
  result through a weak reference.
- `_finalize_result(...)` is the private controlled finalizer used by
  `ValuationResult.run`.
- `_execute_and_issue(..., execution=record)` refuses when the record is absent,
  of the wrong exact type, bound to another result, already used, or not active.
- `evaluate_final_qualification` accepts `trusted` only when:
  - `type(trusted) is TrustedQualification`;
  - the record is in the private active ledger;
  - its HMAC verifies;
  - its facts and current identity fingerprints match;
  - all six gates are present with `owner="model-execution"` and
    `executed=True`.
- Public `attach_result_final_qualification` is **diagnostic only**. It has no
  `_execution` argument and can never authorize SOLVED.
- Public `evaluate_final_qualification(facts)` recomputes gates but remains
  UNQUALIFIED because it has no execution record.
- A serialized proof is integrity evidence only; it is not authority.

The trust boundary is therefore: **the private `_finalize_result` call inside
`ValuationResult.run`, operating on the exact result and current normalized
inputs.** No public function accepts caller-created gate results and declares
them trusted.

## 4. Identity

`analysis/valuation_input_identity.py` now includes:

- `security`: data ticker, market ticker, company name, sector, industry,
  instrument type, currency, exchange/listing/security identifier when present;
- `issuer`: `data.cik`, market CIK, issuer name;
- `configuration`: deterministic dataclass fields of `DEFAULT_DCF_CONFIG` and
  `DEFAULT_REVERSE_DCF_CONFIG`;
- `valuation_cutoff`, contract version, model version, TTM/annual statements,
  market data, result breakdown, solver inputs, share count basis and evidence
  context.

Changing ticker, CIK, currency, cutoff, WACC/terminal-growth assumptions,
configuration or contract version changes the identity. An old proof then fails
the identity fingerprint check.

## 5. Evidence provenance and share basis

`analysis/valuation_qualification.ValuationEvidenceContext` now carries:

```text
ticker
share_basis
share_concept
provenance_digest
source_records
```

`analysis/evidence_context_builder` validates:

1. **Target ticker** exactly equals `context.ticker`.
2. **Target CIK** equals every context CIK.
3. **Share basis** exactly equals the model’s `ShareCountBasis`.
4. **Share concept** is in the approved concept set for that basis and equals
   the actual shares observation concept.
5. **Share period** equals the TTM period.
6. **Provenance digest** is recomputed from the context facts/derived
   provenance.
7. **Source record** exists for every accession, with matching CIK, period,
   filing date and source SHA256.
8. **Values** for revenue/shares/FCF match the statement.
9. **FCF components** OCF and capex match the TTM cash-flow fields; reported FCF
   must equal OCF+capex when both components are authorized.

Equal numbers do not establish equal financial meaning. A weighted-average
diluted share count cannot substitute for period-end/TTM shares merely because
the number matches. A syntactically valid accession is not proof of a real
filing; without a matching immutable source record the context is refused.

## 6. Gates

### Economic gate

The serialized-pass fallback is removed. The gate requires finite actual
`rd_base_fcf` and a finite `rd_projection_vs_reported_fcf.relative_gap`, then
recomputes:

- positive base FCF;
- FCF caliber gap within tolerance;
- no extreme implied growth.

Missing inputs fail closed with `ECONOMIC_EVIDENCE_MISSING`.

### Numerical gate

The numerical gate no longer treats a serialized eligibility map as
authoritative. It requires:

- finite implied revenue CAGR;
- finite positive price, TTM shares and revenue;
- a solving growth-band verdict;
- finite positive base FCF and finite FCF reconciliation gap;
- solver metadata: converged, no multiple roots, finite residual within `1e-4`;
- all ten eligibility checks, used as diagnostics alongside the actual inputs.

A forged `checks={}` or missing actual price/shares/revenue cannot pass.

### Other gates

Financial, evidence, price-basis and eligibility gates still run in the
controlled execution path. Evidence/price-basis/eligibility failures cannot be
upgraded by serialized claims.

## 7. Benchmark behavior

Serialization never restores SOLVED authority. `benchmark/collector.py` and
`benchmark/report.py` may conservatively demote a live qualified result to
UNQUALIFIED when no in-process trusted execution record exists. This is
acceptable and safer than serializing authority. Diagnostic implied CAGR/margins
remain diagnostic and are not presented as qualified valuation conclusions.

## 8. Production readiness

`PRODUCTION_QUALIFICATION_READINESS = BLOCKED`.

Reasons:

- no production M1–M5 ingestion source supplies real filings, accessions,
  availability dates, observations, mappings and qualified snapshots;
- test contexts use synthetic evidence and synthetic immutable source records;
- real stocks without evidence remain UNQUALIFIED;
- M5 must not begin.

## 9. Test and regression expectations

- T29 adversarial suite: `tests/test_t29_final_qualification_architecture.py`.
- T23/T25/T27 qualification suites must remain green.
- M1–M5 audit suites must remain green.
- Frozen T03 49-ticker replay must keep `SOLVED = 0`.
- Full project suite must pass.
- No qualification threshold, economic threshold or financial-warning strictness
  was changed.

## 10. Invariants

1. No public registration API can authorize a result.
2. No duck-typed trusted object can authorize SOLVED.
3. No copied result/identity can authorize SOLVED.
4. A different ticker with the same CIK cannot qualify.
5. An incompatible share-count concept/basis cannot qualify.
6. A fabricated accession without a source record cannot qualify.
7. Changing CIK/ticker/config/cutoff invalidates prior authority.
8. Serialized economic/numerical claims cannot pass gates.
9. OCF/capex component mismatch is rejected before QUALIFIED.
10. Missing inputs fail closed; no threshold weakening.
