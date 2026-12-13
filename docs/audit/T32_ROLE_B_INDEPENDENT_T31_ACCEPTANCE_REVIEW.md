# T32 — Role B Independent Adversarial Acceptance Review of T31

**Role:** Role B — Independent Security, Financial Correctness and Qualification Auditor  
**Date:** 2026-12-13  
**Repository:** `felixwongyh/telegram-stock-valuation-engine`  
**Branch:** `agent/t18-a03-m5-phase1a-fix2`  
**Actual HEAD:** `0ffbb734cab70e0a1365a4e651bc723244e5fbff`  
**Pre-T31 baseline:** same HEAD; T31 is uncommitted work on top of it  
**Production code modified during T32:** none  
**Commit / push / merge / PR / deploy:** none  
**M5:** NOT STARTED  
**PRODUCTION_QUALIFICATION_READINESS:** `BLOCKED`

---

## A. Overall verdict

**REJECT.**

The four headline T30 reproductions were rechecked, and the currency and
dashboard/lifecycle fixes do reject their narrow cases. However, independent
adversarial testing found **reproducible false-SOLVED paths that T31 does not
close**:

1. **P0 — the provenance attestation does not bind the evidence context.**
   It MACs only `source_records`. A genuine attestation can be reused after
   changing observation values, ticker, valuation cutoff, or evidence currency;
   the public `ReverseDCFModel.run(..., qualification_context=...)` path returns
   `SOLVED`.
2. **P0 — evidence currency is not bound to the source-record unit.**
   USD source records plus EUR market/statements/context return `SOLVED`.
3. **P0 — the test-only issuance capability is reachable through normal Python
   production imports.** `_issue_test_provenance`, `_PROVENANCE_TOKEN`, and
   `_PROVENANCE_KEY` are importable from the production module. Any caller can
   mint an attestation.
4. **P0 — the private `_finalize_result` still manufactures a fake SOLVED
   result** on a deep-copied result. This is the unresolved T30 P0 #2.
5. **P1 — copied facts plus copied identity still authorize with a retained
   execution record.**

Because there are reproducible false-SOLVED paths, the mandatory rule
“宁可少一只 SOLVED，也不能多一只错误的 Solved” is violated. **T31 is not
accepted.**

---

## B. Repository integrity

```text
branch: agent/t18-a03-m5-phase1a-fix2
HEAD:   0ffbb734cab70e0a1365a4e651bc723244e5fbff
status: dirty, T31 uncommitted
```

Qualification-related production files present in the T31 working tree (some predate T31):

```text
analysis/evidence_context_builder.py          (untracked)
analysis/final_qualification.py               (untracked)
analysis/valuation_input_identity.py          (untracked)
analysis/expectation.py                       (modified)
analysis/valuation_qualification.py           (modified)
models/base.py                                (modified)
reporting/dashboard.py                        (modified)
```

T31 test/report files:

```text
tests/test_t31_false_solved_remediation.py
tests/audit/test_t18_a04_valuation_qualification.py   (modified fixture)
docs/audit/T31_FALSE_SOLVED_REMEDIATION.md
```

A clean pre-T31-to-T31 diff is not available because T27/T29/T30 work was also
uncommitted on the same working tree. The audit therefore inspected actual
source and used the current working tree, not T31's claims.

---

## C. Independent reproduction — P0 false SOLVEDs

All reproductions use the actual public model path:

```python
ReverseDCFModel().run(data, profile, valuation_cutoff=..., qualification_context=context)
```

The control fixture is the T18 AAPL evidence fixture, which is a valid
`SOLVED` control.

### C1. Control

```text
CONTROL SOLVED
```

### C2. Change observation value and corresponding TTM data, retain attestation

Reproduction:

```python
obs = replace(context.facts["revenue"], value=400_000_000_000.0)
forged = replace(context, facts={**context.facts, "revenue": obs})
object.__setattr__(forged, "provenance_digest", context_provenance_digest(forged))
object.__setattr__(forged, "provenance_attestation", context.provenance_attestation)
data.ttm.revenue = 400_000_000_000.0
```

Observed:

```text
VALUE_MUTATION SOLVED
```

Expected: `UNQUALIFIED` / refusal. The attestation was issued for source records,
not for this observation value.

Source:

- `analysis/evidence_context_builder.py:51-53` — MAC covers only
  `source_records`.
- `analysis/evidence_context_builder.py:426-428` — verification calls
  `attestation.verify(records)` only.
- `analysis/evidence_context_builder.py:400-425` — source-record equality is
  field-by-field metadata, not observation-value binding.

**False ELIGIBLE possible: YES. P0.**

### C3. Change ticker, retain attestation

Reproduction: set `data.ticker = "MSFT"`, `data.market.ticker = "MSFT"`, and
`context.ticker = "MSFT"`; source records and CIK unchanged.

Observed:

```text
TICKER_REUSE SOLVED
```

Expected: refusal. The source record does not bind ticker; the attestation does
not bind the context ticker. Same CIK does not prove same security/ticker.

**False ELIGIBLE possible: YES. P0.**

### C4. Change valuation cutoff, retain attestation

Reproduction: set context cutoff, `data.market.as_of`, and
`data.market.price_timestamp` to `2024-03-01T00:00:00Z`; source records unchanged.

Observed:

```text
CUTOFF_REUSE SOLVED
```

Expected: refusal. The attestation does not bind the cutoff; `_validate_context`
only compares `context.cutoff` to the caller-supplied cutoff at lines 370-371.
The source filing is still accepted for the new cutoff.

**False ELIGIBLE possible: YES. P0.**

### C5. Change evidence currency while source unit remains USD

Reproduction: set market, TTM, annual and quarterly currencies to `EUR`; set
`context.currency = "EUR"`; leave source record `unit = "USD"`.

Observed:

```text
CURRENCY_REUSE_SOURCE_USD SOLVED
```

Expected: refusal. `currency_consistency()` checks data/context currencies but
does not compare `context.currency` with the source record `unit` or with
observation provenance unit. The source-record loop at lines 418-425 checks the
observation unit against the record, not the context currency against the
record.

**False ELIGIBLE possible: YES. P0.**

### C6. Test-only issuance through normal production imports

Reproduction:

```python
from analysis.evidence_context_builder import _issue_test_provenance
object.__setattr__(context, "provenance_attestation",
                   _issue_test_provenance(context.source_records))
```

Observed:

```text
TEST_HELPER_REISSUE SOLVED
```

The helper is importable from the production module. In addition, the private
module globals are importable:

```python
from analysis.evidence_context_builder import _PROVENANCE_TOKEN, _PROVENANCE_KEY
ProvenanceAttestation._issue({"x": 1}, _token=_PROVENANCE_TOKEN).verify({"x": 1})
```

Observed:

```text
object 32
True
```

The private name is not a trust boundary. A caller can mint an attestation with
the module token, and the MAC key is available to the caller.

Source:

- `analysis/evidence_context_builder.py:71-92`
- `_PROVENANCE_TOKEN` / `_PROVENANCE_KEY` module globals.

**False ELIGIBLE possible: YES. P0.**

### C7. Private finalizer still manufactures fake SOLVED

Reproduction:

```python
fake = copy.deepcopy(genuine_result)
_finalize_result(fake, data, valuation_cutoff=..., qualification_context=context)
```

Observed:

```text
PRIVATE_FINALIZER SOLVED SOLVED
```

Expected: a deep-copied/fake result must not be able to obtain a new execution
record. This is the T30 P0 #2 path and it remains open.

Source: `analysis/final_qualification.py:1497-1513`.

**False ELIGIBLE possible: YES. P0.**

---

## D. Currency hard gate — findings

The narrow T31 currency cases pass:

```text
EUR market / USD statements / USD evidence        DATA_ERROR
EUR statement / USD market / USD evidence          DATA_ERROR
missing market currency                            DATA_ERROR
missing TTM/statement currency                     DATA_ERROR
unknown currency                                   DATA_ERROR
EUR evidence with USD data                         DATA_ERROR
```

They are not sufficient. The following remains broken:

- **P0 — source unit vs context currency is unchecked.**
  `currency_consistency()` at `analysis/evidence_context_builder.py:106-160`
  checks market/statement/evidence currencies, not source record `unit`.
  `_validate_context()` at lines 418-425 checks record unit only against
  observation provenance unit. A caller can set all data/context currency to
  EUR while source records remain USD and receive `SOLVED`.
- **P0 — currency is not in the attestation.**
  `_source_records_mac()` hashes source records only; changing context currency
  does not invalidate a copied attestation.
- **P1 — no FX conversion provenance.** There is no supported conversion record
  or rate. A caller that changes all currency fields to EUR can pass without any
  conversion evidence; the correct behavior is refusal.

**Currency mismatch can produce SOLVED: YES. P0.**

---

## E. Provenance boundary — findings

The implementation does not establish an independent provenance boundary:

1. **Attestation issuance is not independently trustworthy.**
   `_issue_test_provenance` is in the production module and importable;
   `_PROVENANCE_TOKEN` and `_PROVENANCE_KEY` are importable globals. The
   attestation is not issued only after verified external ingestion.
2. **Attestation verification covers only source-record metadata.** It does not
   cover observation values, mappings, ticker, CIK target, period, currency,
   valuation cutoff, or the evidence context payload.
3. **A matching digest is not independent provenance.** The test can recompute
   `provenance_digest` after changing values, and the attestation still verifies
   because it never saw the values.
4. **A caller-created observation plus matching caller-created source record is
   still possible when an attestation is copied or minted.** T31 only rejects
   the narrow forged-accession-without-attestation case.
5. **Replay/copy is not rejected.** The same attestation works after changing
   values, ticker, cutoff, and currency.

Source locations:

- `analysis/evidence_context_builder.py:51-92` — MAC/issuance/verification.
- `analysis/evidence_context_builder.py:353-428` — context validation.
- `analysis/evidence_context_builder.py:400-404` — digest is content
  consistency only.
- `analysis/valuation_qualification.py:486-510` — context fields; currency is
  a separate caller field, not bound by the attestation.

**Caller-controlled self-certifying evidence path: YES. P0 REJECT.**

---

## F. Dashboard and report revalidation

Independent mutation matrix against a valid result and
`ValuationReportBuilder._valuation_section`:

```text
price                 demoted
price_timestamp       demoted
shares                demoted
revenue               demoted
operating_cash_flow   demoted
capex                 demoted
fcf                   demoted
debt                  demoted
cash                  demoted
currency              demoted
ticker                demoted
cik                   demoted
assumptions           demoted
model                 demoted
evidence_source       demoted
deepcopy              demoted
```

Positive control with unchanged inputs still displays `SOLVED`. The T31
dashboard revalidation is effective for the tested fields.

Residual P1: `result.breakdown["final_status"]` remains `SOLVED` after a
mutation. Known production report paths revalidate, but a serialized consumer
that reads that field directly can still display a stale `SOLVED`. The field is
not a trustworthy display surface. This is a P1 residual, not the primary P0
because the audited dashboard/expectation paths revalidate.

---

## G. Execution lifecycle

Independent results:

```text
control                         SOLVED
after result GC                 UNQUALIFIED
old record after repeat         UNQUALIFIED
old authority with wrong facts  UNQUALIFIED
copied facts + copied identity  SOLVED
```

The dead-result and repeated-execution fixes work. However, **copied facts and
copied identity with a retained record still return SOLVED** (P1). It is the
same logical facts, not a different execution, but it means a caller can replay
the authority through the public `evaluate_final_qualification` API without the
original result object. This should be closed or explicitly documented as a
same-facts replay boundary.

---

## H. Positive control and financial correctness

Positive control: T18 AAPL fixture returns `SOLVED` through the intended model
path.

Frozen T03 replay independently executed:

```text
tickers 49
UNQUALIFIED                   15
NO_SOLUTION_MATHEMATICAL      12
DATA_ERROR                    10
MODEL_NOT_APPLICABLE           6
SOLVED_OUTSIDE_ECONOMIC_BAND   6
SOLVED                         0
```

No ticker was `SOLVED`; no false-SOLVED ticker appeared in the frozen universe.
This does not offset the P0 caller-controlled paths above. The replay does not
exercise caller-supplied qualification contexts.

---

## I. Test execution results

All commands were run independently on the actual working tree.

```text
python -m pytest tests/test_t31_false_solved_remediation.py -q
17 passed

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
4431 passed, 26 skipped, 0 failed, 0 errors

python -m pytest tests/stress/test_t03_data_integrity.py -q
5 passed
```

The T31 test suite is green but does not exercise the P0 value/ticker/cutoff/
currency replay cases. Green tests are therefore not acceptance evidence.

---

## J. Production readiness

`PRODUCTION_QUALIFICATION_READINESS = "BLOCKED"` remains set at
`analysis/final_qualification.py:40`.

Normal Telegram path:

- `telegram_bot/telegram_bot.py:164-174` calls
  `build_qualification_context(data, ticker, cutoff)` with no genuine SEC/M1–M5
  evidence. It therefore remains unqualified.

Normal benchmark path:

- `benchmark/collector.py:300-316` accepts no production evidence and remains
  unqualified when none is supplied.

M5 is **NOT STARTED**.

No recommendation for production deployment is made.

---

## K. Findings summary

| ID | Severity | Finding | False SOLVED possible | Remediation |
|---|---|---|---|---|
| T32-P0-01 | P0 | Attestation MAC covers only source records; value mutation reuses attestation | Yes | Bind attestation to full evidence-context canonical payload (values, mappings, ticker, CIK, period, currency, cutoff, source records) |
| T32-P0-02 | P0 | Ticker change reuses same attestation | Yes | Bind ticker/security identity into attestation or evidence record |
| T32-P0-03 | P0 | Cutoff change reuses same attestation | Yes | Bind valuation cutoff and cutoff policy into attestation |
| T32-P0-04 | P0 | Context currency EUR with source unit USD returns SOLVED | Yes | Require context/evidence currency == source record unit; require FX conversion provenance for conversions |
| T32-P0-05 | P0 | `_issue_test_provenance` and module token/key are importable; caller can mint attestations | Yes | Move test issuance to an isolated test-only module/process; never expose issuance globals or a minting classmethod in production |
| T32-P0-06 | P0 | Private `_finalize_result` still creates a new execution record for a deep-copied/fake result | Yes | Make finalization non-callable from outside the model execution boundary; bind record creation to the exact live model invocation |
| T32-P1-01 | P1 | Copied facts + copied identity with retained record still returns SOLVED | Same-facts replay | Require the exact result object or an unforgeable one-shot execution token; reject copied facts/identity replay |
| T32-P1-02 | P1 | Serialized `breakdown["final_status"]` remains stale `SOLVED` | Display risk | Do not serialize final status as authority; require revalidation at every consumer or remove the field from report payloads |
| T32-P2-01 | P2 | `QualifiedSnapshot` path is not covered by the currency/provenance attestation contract | Not in this audit | Separate M5 authorization task |
| T32-P2-02 | P2 | No genuine production M1–M5 ingestion; readiness remains blocked | Not applicable | Separate future production-ingestion task and independent audit |

---

## L. Formal verdict

**REJECT.**

T31 improves the narrow currency, dashboard, GC, and config cases, and its
regression suite passes. It does **not** close the actual T30 failure class:
attestation is not bound to the evidence context, currency is not bound to the
source unit, test issuance is importable, and the private finalizer still mints
fake SOLVED. These are independently reproduced false-SOLVED paths.

**M5 must not begin.** Production qualification readiness remains `BLOCKED`.
A narrowly scoped remediation task is required; no production code was modified
during T32.
