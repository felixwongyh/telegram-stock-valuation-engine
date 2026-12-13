# T31 — Targeted False-SOLVED Remediation After T30 Rejection

**Role:** Role A — Implementation and Remediation Engineer  
**Date:** 2026-12-12  
**Repository:** `felixwongyh/telegram-stock-valuation-engine`  
**Branch:** `agent/t18-a03-m5-phase1a-fix2`  
**Baseline HEAD:** `0ffbb734cab70e0a1365a4e651bc723244e5fbff`  
**Production qualification readiness:** `BLOCKED`  
**M5:** NOT STARTED  
**Commit / push / PR:** none

---

## 1. Baseline and working-tree integrity

At the start of T31:

```text
git rev-parse --abbrev-ref HEAD
agent/t18-a03-m5-phase1a-fix2

git rev-parse HEAD
0ffbb734cab70e0a1365a4e651bc723244e5fbff
```

The expected baseline matched. The working tree already contained the T27/T29
changes and untracked audit artifacts. Those existing changes were preserved;
no user changes were reverted.

T31 changed only the qualification/currency/provenance/reporting files listed
below plus the new tests and this report. No valuation threshold was weakened.

---

## 2. T30 findings addressed

| T30 finding | Status |
|---|---|
| P0 — EUR market currency with USD evidence returned `SOLVED` | FIXED |
| P0 — fabricated accession plus matching caller source record returned `SOLVED` | FIXED |
| P1 — dashboard displayed stale `SOLVED` after price mutation | FIXED |
| P1 — retained execution record survived result GC and still authorized | FIXED |
| P2 — hardcoded `config_version` | FIXED |

---

## 3. Source-code changes

### 3.1 Currency consistency hard gate

Files:

- `analysis/evidence_context_builder.py`
  - `currency_consistency()` (line 106)
  - `SUPPORTED_CURRENCIES` from `config.CURRENCY_RISK_FREE_RATES`
  - `_normalise_currency()`, `_statement_currencies()`
  - `_validate_context()` (line 353) now rejects:
    - missing market currency
    - missing TTM currency
    - missing annual/quarterly statement currency
    - missing evidence-context currency
    - unknown currency
    - any disagreement across market, statements and evidence
- `analysis/valuation_qualification.py`
  - `ValuationEvidenceContext.currency` added.
- `analysis/final_qualification.py`
  - `_attach_result_final_qualification()` recomputes currency from the actual
    normalized data and adds to qualification facts:
    - `currency`
    - `statement_currencies`
    - `evidence_currency`
    - `currency_verified`
    - `currency_mismatch` (recomputed, not trusted from serialization)
  - `_financial_gate()` (line 727) fails when `currency_verified is not True`.
- `analysis/valuation_input_identity.py`
  - The existing complete identity already includes market, TTM, annual and
    quarterly statements, context, result and configuration. The context now
    carries its currency explicitly, so currency changes alter the identity.

There is no silent USD default. Unknown or missing currency is a refusal.

### 3.2 Provenance boundary

Files:

- `analysis/evidence_context_builder.py`
  - New opaque `ProvenanceAttestation` capability (line 56).
  - Constructor raises; only private issuance can create it.
  - `_issue_test_provenance()` is a private test helper, absent from
    `__all__`, not called by Telegram or benchmark.
  - `_validate_context()` (line 428) requires an exact-type attestation whose
    MAC matches the actual source records.
  - The observations/mappings path no longer self-certifies: it constructs a
    context without an attestation and is rejected.
- `analysis/valuation_qualification.py`
  - `ValuationEvidenceContext.source_records` remains data; it is no longer
    sufficient authority by itself.
- `analysis/final_qualification.py`
  - The builder is the only context validator; production caller contexts
    without attestation fail closed.

The test fixture in `tests/audit/test_t18_a04_valuation_qualification.py`
attaches the private test attestation after creating its synthetic context. This
is an isolated test path. The normal Telegram and benchmark paths never obtain
one.

### 3.3 Dashboard and expectation revalidation

Files:

- `analysis/final_qualification.py`
  - New `validate_current_result_qualification()` (line 1516).
  - It requires:
    - exact `TrustedQualification` type;
    - active execution record;
    - record bound to the exact result object;
    - matching facts fingerprint;
    - stored status `SOLVED`;
    - a freshly rebuilt identity from the **current** data, result, cutoff,
      context and evidence.
  - Any difference returns a fresh non-qualified decision.
- `reporting/dashboard.py`
  - `_valuation_section()` (line 1264) now calls the validator on the raw
    result, not just `authority.verify()`.
  - A price, timestamp, share, statement, currency, cutoff, evidence or result
    mutation demotes the display to `UNQUALIFIED`.
  - The qualification fields are included in the safe render snapshot so a
    valid unchanged result still displays `SOLVED`.
- `analysis/expectation.py`
  - `implied_expectations()` now uses the same current-input validator and
    reports `final_status` from it.

### 3.4 Execution-record lifecycle

Files:

- `analysis/final_qualification.py`
  - `_is_active_execution()` (line 234) now also requires the target weakref to
    be alive.
  - New `_deactivate_execution()` (line 246).
  - `_attach_result_final_qualification()` deactivates a previous execution
    before issuing a new one; repeated execution leaves only the current record
    active.
  - Exception during qualification deactivates the incomplete record.
  - `evaluate_final_qualification()` rejects inactive/dead-target records.
- `models/base.py`
  - `_clone()` does not copy `_qualification_context`, `_qualified_snapshot`,
    `_qualification_evidence`, or `_qualification_cutoff`, so a clone cannot
    inherit the evidence capability or cause a deepcopy of non-copyable M1–M5
    objects.

### 3.5 Configuration diagnostic

`analysis/final_qualification.py::_config_diagnostic_version()` (line 1269)
derives `config_version` as `cfg-<first 12 hex of configuration identity>`.
It is not hardcoded and remains bound by the identity fingerprint.

---

## 4. Exact T30 reproduction results after T31

Commands were executed through the actual public model execution path
(`ReverseDCFModel.run`) and the dashboard render path.

```text
control                                  SOLVED
market currency EUR                      DATA_ERROR
statement currency EUR                   DATA_ERROR
market currency missing                  DATA_ERROR
statement/TTM currency missing           DATA_ERROR
unknown currency XYZ                     DATA_ERROR
evidence currency EUR                    DATA_ERROR
forged accession (old source record)     UNQUALIFIED
forged accession (self-certified source) UNQUALIFIED
dashboard after price mutation           UNQUALIFIED
retained record after result GC          UNQUALIFIED
old record after repeated execution      UNQUALIFIED
```

No T30 reproduction returns `SOLVED`.

---

## 5. Tests added

`tests/test_t31_false_solved_remediation.py` — 17 tests:

- control SOLVED case
- market EUR / statement EUR / missing market / missing statement / unknown
- evidence currency EUR
- fabricated accession with self-certified source record
- caller-created context without attestation
- modified source SHA256
- dashboard current-price revalidation
- dashboard currency revalidation
- result GC lifecycle
- repeated execution lifecycle
- production no-evidence path
- derived config version
- observations path cannot self-attest

---

## 6. Test execution and actual outputs

```text
T31 targeted tests
17 passed

T29 architecture tests
27 passed

T23 + T25 + T27 + T29 + T31
130 passed

T18 M1–M5 + A04/A05
802 passed

Frozen T03
5 passed

Full suite
4431 passed, 26 skipped, 0 failed, 0 errors
```

The 26 skips are optional ML/dependency skips in this environment; no failures.

### Frozen T03 49-stock replay

```text
snapshot 20261123
ticker_count 49
SOLVED                        0
UNQUALIFIED                  15
NO_SOLUTION_MATHEMATICAL     12
DATA_ERROR                   10
MODEL_NOT_APPLICABLE          6
SOLVED_OUTSIDE_ECONOMIC_BAND  6
QUALIFIED                     0
```

No ticker was `SOLVED`; no false-SOLVED ticker was produced. This is expected
while genuine production evidence ingestion is unavailable.

---

## 7. Remaining limitations

1. **Genuine production M1–M5 ingestion is still absent.**
   `PRODUCTION_QUALIFICATION_READINESS = "BLOCKED"`. Normal Telegram and
   benchmark runs have no evidence and remain `UNQUALIFIED`.
2. **The test provenance helper is private but importable in the same
   interpreter.** This is a test-only capability; it is not exposed through
   Telegram, benchmark, or the ordinary model API. It is not production
   readiness.
3. **The M5 `QualifiedSnapshot` path is not production-authorized by this
   task.** T31 does not implement genuine ingestion and does not claim that
   synthetic snapshot composition is production evidence.
4. **Private `_finalize_result` remains importable.** Same-interpreter
   malicious code is outside the supported API boundary; ordinary application
   APIs cannot obtain it.
5. **No FX conversion is supported.** T31 requires one explicitly identified
   currency across market, statements and evidence. A caller claiming converted
   inputs without a verified conversion record is refused; no conversion
   provenance is invented.
6. **No valuation thresholds were weakened.** Economic, FCF, price/share,
   financial-quality, evidence and warning gates remain as before.

---

## 8. Production readiness

```text
PRODUCTION_QUALIFICATION_READINESS = BLOCKED
M5 = NOT STARTED
```

Genuine external M1–M5 ingestion remains a separate future task and must be
independently audited. T31 is not an independent acceptance; Role B must conduct
T32.
