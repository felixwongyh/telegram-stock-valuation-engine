# T30 — ROLE B INDEPENDENT ADVERSARIAL AUDIT OF T29

**Auditor:** Role B — Independent Adversarial Reviewer  
**Date:** 2026-12-12  
**Repository:** `felixwongyh/telegram-stock-valuation-engine`  
**Branch:** `agent/t18-a03-m5-phase1a-fix2`  
**Actual HEAD:** `0ffbb734cab70e0a1365a4e651bc723244e5fbff`  
**Protected local main:** `730702d772c56c3ec1150dce4a79f58e9afcb76d`  
**Verdict:** **REJECT — P0 false-qualification paths remain**

---

## A. Overall verdict

T29 substantially improves the T28 trust boundary:

- public result-registration APIs are gone;
- fake results, duck-typed trusted objects, shallow/deep copies, cross-ticker
  contexts and wrong share concepts no longer authorize through public
  attachment;
- serialized economic/numerical claims do not authorize `SOLVED`;
- the benchmark/report path produces zero `SOLVED` on the frozen universe.

However, the implementation is **not safe enough for acceptance**:

1. **P0 — Currency is not enforced against the evidence or the normalized
   statements.** `ReverseDCFModel.run` with `data.market.currency = "EUR"` and an
   otherwise valid AAPL context returns `final_status = SOLVED` with no blockers.
2. **P0 — Source records are self-certifying.** A fabricated accession plus a
   matching caller-supplied source record (or observations passed to
   `build_qualification_context`) is accepted, and the same run returns `SOLVED`.
   That is synthetic evidence, not genuine M1–M5 evidence.
3. **P1 — The dashboard can display a stale `SOLVED` after the market price is
   mutated.** It checks `_qualification_authority.verify()` only; it does not
   re-evaluate the current inputs or require the active execution record.
4. **P1 — A genuine execution record remains usable after its target result is
   garbage-collected.** `evaluate_final_qualification` returns `SOLVED` for the
   retained record and matching facts.
5. **P2 — Private finalizers are importable and can authorize a fake weakref
   object.** This is the same-interpreter limitation, not a supported API, but
   it is not eliminated.
6. **P2 — `config_version` in the serialized facts is the hardcoded string
   `"reverse-dcf-config-v1"`, not the actual configuration identity.**

Production qualification readiness is **BLOCKED**: no genuine production
M1–M5 ingestion exists. M5 is **NOT AUTHORIZED**.

---

## B. Repository integrity and audit independence

Commands and observations:

```text
git rev-parse --abbrev-ref HEAD
agent/t18-a03-m5-phase1a-fix2

git rev-parse HEAD
0ffbb734cab70e0a1365a4e651bc723244e5fbff

git rev-parse refs/heads/main
730702d772c56c3ec1150dce4a79f58e9afcb76d

git rev-parse origin/main
b326a5587887b75165acf4f3c4285e44d8178c03
```

- The expected HEAD matches.
- The local `main` matches the protected SHA.
- `origin/main` does **not** match the protected local main; this audit does not
  treat `origin/main` as the protected baseline.
- The working tree is dirty and contains untracked T29/M5 audit artifacts.
- Existing user changes were not reverted or overwritten.
- No production source was modified during this audit. Only this report was
  added. Temporary attack scripts were placed outside the repository (`/tmp`).
- The environment initially lacked `numpy`/`pytest`; `requirements-ci.txt` was
  installed to execute the suites. That is a test-environment dependency
  install, not a production change.

T29 production files inspected:

```text
analysis/final_qualification.py             (new, 1450 lines)
analysis/valuation_input_identity.py        (new, 265 lines)
analysis/evidence_context_builder.py        (new, 501 lines)
analysis/valuation_qualification.py         (modified)
models/base.py                              (modified)
models/reverse_dcf.py                       (modified)
tests/test_t29_final_qualification_architecture.py (new, 27 tests)
```

`git diff --stat` shows 42 modified tracked files plus the new T29 files. The
T29 changes are additive to the T27/T25 layers; no production file was changed
by this audit.

---

## C. Complete invariant matrix

| Invariant | Result | Evidence |
|---|---|---|
| Public registration removed | PASS | `hasattr(fq, "register_trusted_execution") is False`; T29 test |
| Fake result cannot be attached | PASS | A1: `UNQUALIFIED` |
| Duck-typed trusted cannot authorize | PASS | A2: `UNQUALIFIED` |
| Shallow/deep copies cannot attach | PASS | A3: `UNQUALIFIED` |
| Cross-ticker same CIK rejected | PASS | A4: `UNQUALIFIED`, `EVIDENCE_REJECTED` |
| Wrong share basis/concept rejected | PASS | A5: `UNQUALIFIED` |
| Fabricated accession rejected if source record untouched | PASS | A6: `UNQUALIFIED` |
| Fabricated accession rejected if source record also fabricated | **FAIL** | A6b: `SOLVED` |
| CIK mutation invalidates | PASS | A7: `UNQUALIFIED` |
| Serialized economic pass cannot authorize | PASS | A8: `UNQUALIFIED` |
| OCF/capex inconsistency cannot authorize | PASS | A9: `DATA_ERROR`, not `SOLVED` |
| Currency substitution cannot authorize | **FAIL** | A10: `SOLVED` |
| Market data mutation after qualification cannot display qualified | **FAIL** | P1 stale dashboard |
| Stale record after result GC cannot authorize | **FAIL** | P1 lifecycle |
| Private finalizer cannot authorize fake result | **FAIL** | P2 private path |

---

## D. Public control-flow analysis and attack reproductions

The exercised production path was:

```text
tests.audit.test_t18_a04_valuation_qualification._model_data()
  -> FinancialNormalizer.normalize_all
  -> DataValidator.validate
  -> ReverseDCFModel.run(data, profile, valuation_cutoff=..., qualification_context=...)
  -> ReverseDCFModel.calculate
  -> ValuationResult.run finalizer
  -> analysis.final_qualification._finalize_result
  -> build_qualification_context
  -> build_valuation_input_identity
  -> _execute_trusted_gates
  -> evaluate_final_qualification
```

`ReverseDCFModel.run` is the supported model execution path; it invokes
`models/base.py::ValuationResult.run` at line 2455 and `_finalize_result` at
line 2526. `attach_result_final_qualification` is public but diagnostic only
(`analysis/final_qualification.py:1397`).

### Attack 1 — Fake result and copied identity

**API:** `attach_result_final_qualification(fake, data, ...)`  
**Reproduction:** fake `SimpleNamespace` with `model_name`, `status`,
`breakdown` and `_identity` copied from a genuine result.  
**Observed:** `UNQUALIFIED`.  
**Expected:** no `SOLVED`.  
**Result:** **PASS**.

### Attack 2 — Duck-typed trusted object

**API:** `evaluate_final_qualification(facts, trusted=Duck(), current_identity=identity)`  
**Reproduction:** `Duck` has `verify()->True`, matching fingerprints and six
forged `GateResult`s with `owner="model-execution"`, `executed=True`.  
**Observed:** `UNQUALIFIED`.  
**Expected:** no `SOLVED`.  
**Result:** **PASS**.

### Attack 3 — Cloning and authority transfer

**API:** `attach_result_final_qualification` on `copy.copy` / `copy.deepcopy`;
`evaluate_final_qualification` with the genuine record on copied facts.  
**Observed:**

```text
copy attach: UNQUALIFIED
deepcopy attach: UNQUALIFIED
genuine record + cloned facts: SOLVED
```

The last line uses the genuine execution record and the same genuine facts; it
does not attach authority to the clone. No public result-authority transfer was
observed. **PASS for result transfer**, with the lifecycle caveat in F.

### Attack 4 — Cross-ticker evidence substitution

**API:** `ReverseDCFModel.run` with AAPL context and `data.ticker = "MSFT"`.  
**Observed:** `UNQUALIFIED`, blocker `EVIDENCE_REJECTED`.  
**Expected:** rejection. **PASS**.

### Attack 5 — Wrong share basis

**API:** `ReverseDCFModel.run` with numerically identical shares but concept
`WeightedAverageNumberOfDilutedSharesOutstanding` while target basis is `ttm`.  
**Observed:** `UNQUALIFIED`, `EVIDENCE_REJECTED` / `PRICE_BASIS_UNVERIFIABLE`.  
**Expected:** rejection. **PASS**.

### Attack 6 — Fabricated accession

**6a — source record untouched:**  
`accession_number` changed to `9999999999-99-999999`, digest recomputed, no
matching source record. **Observed:** `UNQUALIFIED`, `EVIDENCE_REJECTED`.
**PASS.**

**6b — source record self-certified:**  
Same fabricated accession, plus a caller-created source record under the
fabricated accession. **Observed:** `SOLVED`, blockers `[]`.  
**Expected:** rejection. **FAIL — P0.**

The builder validates the source record against the same caller-supplied
observation, not against a genuine external record. See
`analysis/evidence_context_builder.py:276-300` and `:447-474`.

### Attack 7 — CIK mutation

**API:** `ReverseDCFModel.run` with `data.cik = "0000000001"` and the original
AAPL context.  
**Observed:** `UNQUALIFIED`, `EVIDENCE_REJECTED`. **PASS**.

### Attack 8 — Serialized economic-pass injection

**API:** `evaluate_final_qualification(facts)` with
`rd_base_fcf = None`, `rd_economic_validity = {"passed": True}`.  
**Observed:** `UNQUALIFIED`. **PASS**.

### Attack 9 — OCF/capex inconsistency

**API:** `ReverseDCFModel.run` with OCF/capex observations inconsistent with the
model statement.  
**Observed:** `DATA_ERROR`, not `SOLVED`; blockers include
`SOLVER_DATA_ERROR(...)` and `ECONOMIC_EVIDENCE_MISSING`.  
**Expected:** no qualification. **PASS for false-SOLVED**, though the status is
`DATA_ERROR` rather than an explicit `EVIDENCE_REJECTED` (P2 diagnostic issue).

### Attack 10 — Incorrect configuration / currency identity

**API:** `ReverseDCFModel.run` with `data.market.currency = "EUR"` and the
original AAPL context.  
**Observed:** `SOLVED`, blockers `[]`.  
**Expected:** identity validation failure / `UNQUALIFIED` or `DATA_ERROR`.  
**FAIL — P0.**

The context has no currency field (`ValuationEvidenceContext`, lines 486-511),
`_validate_context` does not compare currency, and `_financial_gate` checks only
the serialized `currency_mismatch` list (`analysis/final_qualification.py:686-722`).
The `_attach` facts build `currency_mismatch` only from the breakdown
(`:1318-1343`), so a changed market currency is invisible.

---

## E. Historical finding closure matrix

| T28 finding | T29 status | Independent result |
|---|---|---|
| Public result registration | Closed | PASS |
| Duck-typed trusted | Closed | PASS |
| Status-only / forged gates | Closed for public evaluate | PASS |
| Cross-ticker evidence | Closed | PASS |
| Wrong share basis | Closed | PASS |
| Fabricated accession | **Partially closed** | FAIL when source record is fabricated |
| Missing taxonomy / M3 identity | Preserved through M2/M3 replay | PASS (tested) |
| M2 eligible/codes contradiction | Preserved | PASS |
| Authorizer not on public path | Public attach no authority | PASS |
| Authorization evidence discarded | Retained in `FinalQualification` / breakdown | PASS (tests) |
| Downstream refusal evidence loss | Evidence gate blocks | PASS |
| Fingerprint evidence omission | Identity includes security/issuer/config/evidence | PASS |
| Unresolved floor branch not exercised | Not independently re-audited | NOT PROVEN |
| Empty snapshot | T23/T29 tests | PASS |
| Invalid cutoff snapshot evidence loss | T23/T29 tests | PASS |
| Invalid-cutoff M2/M3 evidence loss | T23/T29 tests | PASS |
| Missing M2_REFUSED / mapping codes | T23/T29 tests | PASS |
| Currency/configuration identity | **FAIL** | P0 |

---

## F. Execution authority lifecycle

### F1 — Result GC leaves a usable record

Reproduction:

```python
record = result._qualification_authority
facts = result.breakdown["qualification_input_identity"]
identity = facts["valuation_input_identity"]
del result
gc.collect()
evaluate_final_qualification(facts, trusted=record, current_identity=identity)
```

Observed: `SOLVED`. The record remains active after its weakref target is gone.
This is not a new false input (the facts are the genuine executed facts), but it
is a stale execution record and a lifecycle gap. **P1.**

### F2 — Private finalizer authorizes a fake weakref object

Reproduction:

```python
class Fake: pass
fake = Fake()
fake.model_name = result.model_name
fake.status = result.status
fake.breakdown = dict(result.breakdown)
fake._identity = result._identity
_finalize_result(fake, data, valuation_cutoff=..., qualification_context=...)
```

Observed: `SOLVED`, `fake._qualification_authority is not None`. This requires
importing a private finalizer. It is the same-interpreter limitation, not a
supported public API. **P2**, but it means the private boundary is not
cryptographically enforced.

### F3 — Other lifecycle cases

| Case | Result |
|---|---|
| Repeated execution of same result | New record; both can produce `SOLVED`; no public transfer |
| Result replacement | Public attach on replacement cannot authorize |
| Cross-ticker result substitution | Public attach cannot authorize |
| Copied result/identity | Public attach cannot authorize |
| Reused genuine record | `evaluate` with genuine facts returns `SOLVED`; no result attachment |
| Missing/duplicated/forged gates | Duck/gate objects fail exact-type + active-record checks |
| Direct private finalizer | Can authorize a fake weakref object (P2) |
| Input mutation after trusted record | `evaluate` rejects mismatched facts/identity |
| Market-data mutation after qualification | Dashboard can still display stale `SOLVED` (P1) |

### F4 — Stale dashboard after market-price mutation

Reproduction:

```python
result = ReverseDCFModel.run(...)          # SOLVED
data.market.current_price *= 2
ValuationReportBuilder._valuation_section({"ReverseDCF": result}, data)
```

Observed line:

```text
‣ 最终资格: **SOLVED** — all mandatory qualification gates passed
```

The dashboard checks only `_qualification_authority.verify()` at
`reporting/dashboard.py:1258` and `:1308`; it does not re-evaluate current inputs
or require the active record. **P1.**

---

## G. Complete production data-flow trace

1. **Telegram** (`telegram_bot/telegram_bot.py:105-176`):
   - Yahoo provider -> normalizer -> validator -> classifier;
   - `build_qualification_context(data, ticker=ticker, cutoff=...)` with **no
     observations/snapshot**;
   - builder returns `UNAVAILABLE_NO_EVIDENCE`;
   - router calls `ReverseDCFModel.run` with `qualification_context=None`;
   - finalizer attaches `UNQUALIFIED` / `EVIDENCE_UNAVAILABLE`.
2. **Benchmark collector** (`benchmark/collector.py:250-316`):
   - accepts optional `qualification_context` / `qualified_snapshot`;
   - builds context; `_finalize_facts` calls `evaluate_final_qualification`
     with no trusted record;
   - even a qualified live context is conservatively `UNQUALIFIED` after
     serialization.
3. **Benchmark report** (`benchmark/report.py::_final_status`):
   - calls `evaluate_final_qualification(facts)` with no trusted record;
   - cannot produce `SOLVED`.
4. **Model router** (`models/router.py:54-89`):
   - uses `ReverseDCFModel.run`, not `calculate`, for the supported path.
5. **Cache / serialization**:
   - `final_qualification` and `final_status` are data; no authority object is
     serialized; report path does not regain authority.
6. **Dashboard** (`reporting/dashboard.py:1258,1308,1318`):
   - reads `_qualification_authority` and `_final_qualification` from the
     result; no re-evaluation; stale display is possible.
7. **Expectation** (`analysis/expectation.py:167-...`):
   - checks `authority.verify()` and `_final_qualification.final_status`; same
     no-re-evaluation pattern, though it normally calls `run` again.

**Conclusion:** the normal Telegram/benchmark path currently produces
`UNQUALIFIED` because it has no evidence. The dashboard is not fail-closed
against post-qualification input mutation. The public model `run` path still
accepts caller-supplied evidence contexts and can produce `SOLVED` (P0 findings).

---

## H. Production M1–M5 evidence ingestion

`PRODUCTION_QUALIFICATION_READINESS = "BLOCKED"` is present at
`analysis/final_qualification.py:40`.

Verified:

- Telegram has no SEC filing / M1–M5 source; it calls the builder with no
  observations or snapshot (`telegram_bot/telegram_bot.py:164-176`).
- Benchmark has no production ingestion; it only accepts optional caller
  contexts/snapshots (`benchmark/collector.py:250-316`).
- No production caller constructs `FilingFactObservation`, `MappingDecision`,
  `ValuationEvidenceContext`, or `QualifiedSnapshot` from a genuine external
  filing source in the normal path.
- Test contexts are synthetic (`tests/audit/test_t18_a04_valuation_qualification.py`)
  and use synthetic source records.
- `build_qualification_context` observations path self-generates source records
  (`analysis/evidence_context_builder.py:447-474`); that is not independent
  provenance.

**PRODUCTION_QUALIFICATION_READINESS = BLOCKED. M5 MUST REMAIN NOT STARTED.**

---

## I. Additional adversarial mutations

With a genuine trusted record, the following fact mutations were passed to
`evaluate_final_qualification`:

```text
price            -> UNQUALIFIED
shares_ttm       -> UNQUALIFIED
revenue          -> UNQUALIFIED
rd_base_fcf      -> UNQUALIFIED
valuation_cutoff -> UNQUALIFIED
config_version   -> UNQUALIFIED
rd_status        -> DATA_ERROR
price_qualification -> UNQUALIFIED
```

This confirms the trusted record is bound to the exact facts. The failures are
the paths where the **current data is changed before `run`** (currency) or where
the **result is displayed without re-evaluation** (dashboard), not the
record-fingerprint path.

Additional observations:

- Unknown evidence status -> `EVIDENCE_UNKNOWN_STATUS`, not pass.
- Missing price/share/evidence -> non-solving.
- Duplicate/forged gates -> not accepted by exact-type/active-record checks.
- Serialized legacy `SOLVED` -> recomputed, not trusted.
- `verify_final_qualification_dict` remains a public integrity verifier; it can
  return `True` for a sealed payload, but it is not consumed as execution
  authority by the report path. **P2** semantic risk if a future caller treats
  it as authority.
- `config_version` in `_attach` is hardcoded `"reverse-dcf-config-v1"`
  (`analysis/final_qualification.py:1339`), not the actual configuration
  identity. **P2** diagnostic defect.

---

## J. Test execution results

### T29 adversarial suite

```text
python -m pytest tests/test_t29_final_qualification_architecture.py -q
27 passed
```

### T23 + T25 + T27 + T29

```text
python -m pytest tests/test_t23_final_qualification.py \
  tests/test_t25_trusted_qualification.py \
  tests/test_t27_trusted_qualification.py \
  tests/test_t29_final_qualification_architecture.py -q
113 passed
```

### T18 M1–M5 + T18-A04/A05

```text
802 passed
```

### Full suite

```text
python -m pytest -q
4414 passed, 26 skipped, 0 failed, 0 errors
```

The 26 skips are optional ML/dependency skips in the current environment; no
failures. Warnings are pre-existing deprecation/fixture/version warnings.

### Frozen T03 replay

`tests/stress/test_t03_data_integrity.py`: `5 passed`.

Independent replay over the frozen `20261123` snapshot:

```text
snapshot 20261123
ticker_count 49
SOLVED                       0
UNQUALIFIED                 15
NO_SOLUTION_MATHEMATICAL    12
DATA_ERROR                  10
MODEL_NOT_APPLICABLE         6
SOLVED_OUTSIDE_ECONOMIC_BAND 6
QUALIFIED                    0
REFUSED                      0
```

No ticker was `SOLVED`; therefore there is no false-SOLVED ticker in the frozen
replay. This is consistent with production evidence being unavailable.

---

## K. Findings

### P0-1 — Currency substitution can produce `SOLVED`

- **File/function:** `analysis/evidence_context_builder.py::_validate_context`
  (230-330); `analysis/final_qualification.py::_financial_gate` (686-722);
  `_attach_result_final_qualification` facts (1318-1343).
- **Reproduction:** valid AAPL context, `data.market.currency = "EUR"`,
  `ReverseDCFModel.run(...)`.
- **Observed:** `final_status = "SOLVED"`, blockers `[]`.
- **Expected:** `UNQUALIFIED` / `DATA_ERROR` currency mismatch.
- **False `SOLVED` possible:** **YES.**
- **Remediation required:** bind context/evidence currency and compare market,
  statement and model currency before qualification; add a hard currency gate.

### P0-2 — Source records are self-certifying; fabricated accession can produce `SOLVED`

- **File/function:** `analysis/evidence_context_builder.py:276-300` and
  `:447-474`; `ValuationEvidenceContext.source_records`
  (`analysis/valuation_qualification.py:508-511`).
- **Reproduction:** replace accession with `9999999999-99-999999`, add a
  matching caller-supplied source record, recompute digest, run the public model.
- **Observed:** `SOLVED`, blockers `[]`.
- **Expected:** rejection; source records must come from genuine ingestion.
- **False `SOLVED` possible:** **YES** through the public `run` context API.
- **Remediation required:** do not derive source records from the same
  observations; require an external, independently authenticated provenance
  capability (or make `run` refuse caller contexts outside the test/M5
  boundary). Production readiness remains BLOCKED.

### P1-1 — Dashboard displays stale `SOLVED` after market-price mutation

- **File/function:** `reporting/dashboard.py:1258,1308,1318`.
- **Reproduction:** run a qualified result; mutate `data.market.current_price`;
  call `ValuationReportBuilder._valuation_section`.
- **Observed:** `最终资格: **SOLVED** — all mandatory qualification gates passed`.
- **Expected:** re-evaluate or invalidate authority when current inputs change.
- **False qualified display possible:** **YES.**
- **Remediation required:** re-run final qualification against the current
  inputs before rendering, or clear authority on data mutation.

### P1-2 — Stale execution record survives result GC

- **File/function:** `analysis/final_qualification.py::evaluate_final_qualification`
  trusted block (877-950); `_is_active_execution` (234-239).
- **Reproduction:** retain `record`, delete result, `gc.collect()`, evaluate
  matching facts/identity.
- **Observed:** `SOLVED`.
- **Expected:** a record bound to a dead result should not remain usable.
- **Remediation required:** check `trusted._result_ref()` is alive and matches a
  live result for the current execution.

### P2-1 — Private finalizer can authorize a fake weakref object

- **File/function:** `analysis/final_qualification.py::_finalize_result` (1420)
  and `_new_execution_record` (211).
- **Reproduction:** import private finalizer, fake object with copied `_identity`,
  call `_finalize_result`.
- **Observed:** `SOLVED`, fake receives authority.
- **Status:** same-interpreter/private API limitation; not a supported production
  API. Documented, not a P0 for the normal path, but the private boundary is not
  cryptographically enforced.

### P2-2 — Hardcoded `config_version`

- **File:** `analysis/final_qualification.py:1339`.
- **Observed:** facts always get `"reverse-dcf-config-v1"`, independent of the
  actual `DEFAULT_*_CONFIG`.
- **Expected:** actual configuration identity. Identity fingerprint does include
  the real config, so trusted qualification is still bound; the diagnostic
  field is misleading.

### P2-3 — OCF/capex mismatch status is `DATA_ERROR`, not an explicit evidence refusal

- **File/function:** `_attach` / `ReverseDCFModel` path.
- **Observed:** no `SOLVED`, but status `DATA_ERROR` with solver data-quality
  reasons. It is fail-closed, but the diagnostic path is less precise than the
  claimed `EVIDENCE_REJECTED`.

---

## L. Acceptance criteria assessment

| Criterion | Result |
|---|---|
| No false `SOLVED` path | **FAIL** (currency; self-certified source) |
| No future-information leakage | Not independently disproven; T18 tests pass |
| Malformed/unprovable inputs fail closed | **PARTIAL** (P0 exceptions) |
| M2/M3 contracts preserved | PASS in tested contexts |
| Evidence retained | PASS |
| Snapshot aggregation cannot hide REFUSED | Not changed; T18 tests pass |
| Fingerprints commit to material evidence | PASS for trusted facts; **currency not enforced** |
| Input ordering cannot change result | PASS in T23/T29 tests |
| Historical findings closed | **PARTIAL** (source self-cert; currency) |
| Public API tests prove critical behavior | PASS for fake/duck/copy; gaps in currency/source |
| High-risk mutations killed | Not independently source-mutated in this audit (audit-only); **NOT PROVEN** |
| No unresolved blocker | **FAIL** (P0s) |
| Full tests honestly reported | PASS |

---

## M. Final authorization decision

**T29 closes most T28 attack surfaces but does not close every T28 P0.**

Explicit answers:

1. **Does T29 close every T28 P0 finding?**
   **NO.** Public registration, duck-typed trusted objects, copied results and
   cross-ticker contexts are closed. Fabricated provenance with a matching
   self-certified source record and currency substitution remain open.

2. **Can any supported production API still manufacture false `SOLVED`?**
   **YES.** `ReverseDCFModel.run` with a caller-supplied synthetic/self-certified
   evidence context, and with a changed market currency, both returned `SOLVED`.

3. **Can copied, stale, or serialized results regain `SOLVED` authority?**
   Public `attach`/report cannot; copied results do not attach. A stale
   execution record can still produce a trusted `FinalQualification` after its
   result is GC'd, and the dashboard can display a stale `SOLVED` after input
   mutation.

4. **Does the complete production pipeline enforce qualification?**
   The normal Telegram/benchmark path has no evidence and returns `UNQUALIFIED`;
   it does not enforce currency or revalidate dashboard output.

5. **Does genuine production M1–M5 evidence ingestion exist?**
   **NO.** `PRODUCTION_QUALIFICATION_READINESS = BLOCKED`.

6. **Is production qualification readiness BLOCKED or READY?**
   **BLOCKED.**

7. **Is M5 authorized?**
   **NO. M5 MUST REMAIN NOT STARTED.**

**FINAL VERDICT: REJECT — P0 false-qualification paths remain.**

The governing principle remains: 宁可少一只 `SOLVED`，也不能多一只错误的 `SOLVED`.
