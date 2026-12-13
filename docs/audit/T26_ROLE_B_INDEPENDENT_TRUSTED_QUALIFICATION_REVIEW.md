# T26 — Role B Independent Review of T25 Trusted Qualification

**Reviewer:** Role B — Independent Reverse DCF Qualification Auditor  
**Review date:** 2026-12-12  
**Repository:** `felixwongyh/telegram-stock-valuation-engine`  
**Branch:** `agent/t18-a03-m5-phase1a-fix2`  
**HEAD:** `0ffbb734cab70e0a1365a4e651bc723244e5fbff`  
**Repository state:** shallow clone; working tree dirty (T25 implementation uncommitted)

---

## A. Verdict

**REJECT — BLOCKERS FOUND.**

The trusted-qualification boundary is not safe against in-process forgery and does not bind all material financial inputs. Two independent false-SOLVED paths were reproduced:

1. `TrustedQualification._issue(...)` can mint a valid proof for six forged gates without any gate execution.
2. `attach_result_final_qualification(...)` trusts a copied `ModelIdentity` and issues a trusted proof for a fabricated result object.

In addition, the fingerprint omits material underlying inputs. Mutating OCF, capex, operating income, debt, cash, price timestamp, financial period end, or statement shares after a genuine qualification leaves the old proof valid and still returns `SOLVED`.

A third production defect is that the evidence builder accepts a stale/cross-ticker `ValuationEvidenceContext`: neither the context cutoff nor the context ticker/CIK is bound to the valuation being qualified. A context from 2024-06-01 was accepted for a 2034 cutoff and produced `SOLVED`.

Production evidence ingestion is also not implemented. Telegram and the benchmark collector have no M1–M5 source; they pass no context. This does not itself create a false SOLVED, but it means production qualification readiness is not demonstrated.

Because at least one mandatory condition fails, the T25 completion verdict cannot be accepted.

---

## B. Repository and baseline integrity

### B1. Git baseline

```text
$ git branch --show-current
agent/t18-a03-m5-phase1a-fix2

$ git rev-parse HEAD
0ffbb734cab70e0a1365a4e651bc723244e5fbff

$ git rev-parse --is-shallow-repository
true

$ git remote -v
origin  https://github.com/felixwongyh/telegram-stock-valuation-engine.git (fetch)
origin  https://github.com/felixwongyh/telegram-stock-valuation-engine.git (push)
```

Working tree is dirty. T25 implementation files are uncommitted:

- `analysis/final_qualification.py` (untracked)
- `analysis/evidence_context_builder.py` (untracked)
- `models/base.py`
- `models/reverse_dcf.py`
- `models/router.py`
- `benchmark/collector.py`
- `benchmark/report.py`
- `analysis/expectation.py`
- `reporting/dashboard.py`
- `telegram_bot/telegram_bot.py`
- `tests/test_t25_trusted_qualification.py` (untracked)
- T23/T03/T16/T17/T18 test updates

No production source was modified by this Role B review. The only file created by Role B is this report.

### B2. Audit independence

- The T25 completion report was not used as evidence.
- All test runs and adversarial reproductions in this report were executed against the working tree.
- The T25 completion report's stated `4353 passed / 26 skipped` was independently reproduced.
- The T25 tests are green, but they do not cover the defects below.

---

## C. P0 findings

### F-01 — P0 — Fingerprint omits material underlying financial inputs

**File:** `analysis/final_qualification.py`  
**Functions:** `_material_qualification_inputs` (lines 57–87), `qualification_input_fingerprint` (lines 90–93)

The fingerprint commits to a selected list:

```text
ticker, rd_status, rd_growth_band_verdict, rd_solver_meta,
rd_implied_revenue_cagr, rd_base_fcf, rd_projection_vs_reported_fcf,
rd_economic_validity, rd_solved_eligibility, rd_evidence_qualification,
rd_financial_qualification, rd_fcf_base_quality, price_qualification,
price, shares_ttm, revenue, currency_mismatch, valuation_cutoff,
model_version, config_version, evidence_fingerprint
```

It does not include the underlying values that produce those facts:

- operating cash flow;
- capital expenditure and its sign/period;
- statement free cash flow (only `rd_base_fcf`, a derived value, is bound);
- operating income;
- total debt;
- cash;
- financial statement period end / period identity;
- share-count basis (only `shares_ttm` numeric value is bound);
- price timestamp;
- evidence source records, CIK/accession/period, or context/snapshot identity (only an aggregate `evidence_fingerprint` is bound, and the context path supplies `None` for it — see F-04).

**Independent reproduction:** a genuine trusted result was obtained from the T18 AAPL synthetic context. The original `TrustedQualification` was retained. One underlying data field was changed after qualification, then `evaluate_final_qualification(original_facts, trusted=original_proof)` was called.

Observed:

```text
base                              SOLVED
operating_cash_flow               SOLVED
capital_expenditure               SOLVED
operating_income                  SOLVED
total_debt                        SOLVED
cash                              SOLVED
price_timestamp                   SOLVED
period_end                        SOLVED
shares_outstanding (data)         SOLVED
```

The fingerprint was unchanged for every mutation (`fingerprint_same True`). This is a direct violation of the T26 requirement: a material input mutation must invalidate the old proof.

**Severity:** P0  
**False ELIGIBLE/SOLVED possible:** Yes  
**Remediation required:** Yes — the trusted proof must bind a canonical, value-complete financial evidence record (statement values, periods, OCF, capex, debt, cash, share basis, price timestamp, evidence IDs/provenance, and cutoff), not just the post-solve decision fields.

---

### F-02 — P0 — `TrustedQualification._issue` can mint authority without gate execution

**File:** `analysis/final_qualification.py`  
**Functions:** `TrustedQualification._issue` (lines 116–140), `evaluate_final_qualification` (lines 766–823)

`_issue` is reachable in-process:

```python
TrustedQualification._issue(
    gates,
    qualification_input_fingerprint(facts),
    _token=analysis.final_qualification._TRUST_ISSUE_TOKEN,
)
```

The token and HMAC key are module globals. Python private naming is not a process security boundary, and `_issue` performs no gate execution; it only checks that the caller supplied all six gate names and then signs arbitrary `GateResult` objects.

**Independent reproduction:** six forged gates were constructed with `passed=True`, `owner="model-execution"`, `executed=True`; `_issue` signed them; `evaluate_final_qualification(forged_facts, trusted=forged_proof)` returned:

```text
forged_issue SOLVED trusted True proof True
```

**Severity:** P0  
**False SOLVED possible:** Yes  
**Remediation required:** Yes — issuance must be unreachable except through a function that actually executes the six gates and derives the gate results itself; the proof should bind an execution record (gate inputs/evidence digests) rather than a caller-supplied gate mapping. A process-local secret alone is not sufficient when the issuance function is importable.

---

### F-03 — P0 — `attach_result_final_qualification` trusts a copied `ModelIdentity`

**File:** `analysis/final_qualification.py`  
**Function:** `attach_result_final_qualification` (lines 1091–1182), trusted check at lines 1163–1172

The only trusted-result check is:

```python
identity = getattr(result, "_identity", None)
if getattr(identity, "is_trusted", False) is True:
    gates = _execute_trusted_gates(facts)
    trusted = TrustedQualification._issue(...)
```

It checks the identity object's standing, but not that the result object is the result the model produced. A caller can copy `_identity` from a genuine result onto a fabricated `SimpleNamespace`/`ValuationResult` and call the public attach function.

**Independent reproduction:**

```python
real = ReverseDCFModel().run(...)
fake = SimpleNamespace(
    model_name="ReverseDCF",
    status=SolverStatus.SOLVED,
    breakdown=dict(real.breakdown),
    _identity=real._identity,      # copied from a genuine result
)
q = attach_result_final_qualification(fake, data, ...)
```

Observed:

```text
fake attach SOLVED trusted True same identity? True
```

**Severity:** P0  
**False SOLVED possible:** Yes  
**Remediation required:** Yes — authorization must bind the exact result object (e.g., the existing `_AUTHORIZED_RESULTS`/`_authorization_of` contract in `models/base.py`), not just the identity object. A copied identity must not authorize a new result.

---

### F-04 — P0 — Stale and cross-ticker evidence contexts are accepted

**Files:**

- `analysis/evidence_context_builder.py` — `_validate_context` (lines 85–108), `build_qualification_context` (lines 136–198)
- `analysis/final_qualification.py` — `evidence_qualification_from_context` (lines 994–1012), `attach_result_final_qualification` facts (lines 1133–1159)

The builder validates only the three values (`revenue`, `shares_outstanding`, `free_cash_flow`) against the statement. It does not compare:

- `context.cutoff` to the caller's `cutoff` / `valuation_cutoff`;
- the context entity/ticker/CIK to `data.market.ticker` / `data.ticker`;
- the context's source filing periods to the statement periods.

`evidence_qualification_from_context` also emits no evidence fingerprint, so `facts["evidence_fingerprint"]` is `None` for the context path.

**Independent reproduction 1 — stale cutoff:**

```text
context old cutoff 2024-06-01 00:00:00+00:00
caller cutoff       2034-05-30 00:00:00+00:00
build_qualification_context(...) -> QUALIFIED ()
ReverseDCFModel.run(..., valuation_cutoff=2034-05-30, qualification_context=old_context)
final_status = SOLVED
fact cutoff  = 2034-05-30
evidence cutoff = 2024-06-01
```

**Independent reproduction 2 — cross-ticker context:**

```text
context built for AAPL
data.market.ticker changed to MSFT
build_qualification_context(data, cutoff=context.cutoff, qualification_context=AAPL_context)
-> QUALIFIED ()
```

The context's CIK/accession/period provenance was not checked against the MSFT valuation.

**Severity:** P0  
**False SOLVED possible:** Yes  
**Remediation required:** Yes — bind the context/snapshot identity, ticker/CIK, filing period, and cutoff to the exact valuation inputs. A stale or cross-entity context must be rejected, not merely value-compared.

---

### F-05 — P0 — Qualified snapshot binding is self-referential

**Files:**

- `analysis/evidence_context_builder.py` — `validate_snapshot_values` (lines 111–133)
- `analysis/final_qualification.py` — `evidence_qualification_from_snapshot` (lines 1015–1052)

`validate_snapshot_values` calls:

```python
require_qualified(snapshot, cutoff=payload.cutoff, entity_cik=payload.entity_cik)
```

That checks the snapshot against its own cutoff and entity, not against the caller's cutoff or the valuation's ticker/CIK. The builder never compares `payload.cutoff` to the `cutoff` argument and never compares `payload.entity_cik` to the target security. A snapshot from another entity or an older cutoff with matching three values can pass.

**Severity:** P0  
**False SOLVED possible:** Yes (static inspection; no production snapshot source exists to reproduce end-to-end)  
**Remediation required:** Yes — pass the caller cutoff and target CIK/ticker into `require_qualified`, and require exact binding; reject self-consistent but stale/foreign snapshots.

---

### F-06 — P0 — Production evidence ingestion is not implemented

**Files and call sites:**

- `telegram_bot/telegram_bot.py` lines 161–175: builder called with no `qualification_context` / `qualified_snapshot`; comment explicitly says “This entry point has no SEC evidence source yet.”
- `benchmark/collector.py` lines 297–317: builder accepts caller-supplied context/snapshot, but `collect()` has no M1–M5 source and no production caller supplies one.
- `analysis/evidence_context_builder.py` lines 195–198: no evidence returns `UNAVAILABLE_NO_EVIDENCE`.
- `main.py` demo path delegates to `ValuationPipeline`; same Telegram path.

**Explicit status:**

```text
PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED
```

There is no production source that fetches filing observations, mapping decisions, cutoff eligibility, or a qualified snapshot. The only valid contexts in tests are test-constructed (`tests/audit/test_t18_a04_valuation_qualification.py`). Therefore no real stock can currently be production-qualified.

This is not by itself a false-SOLVED defect, but it blocks production qualification readiness and contradicts any claim of production readiness.

**Severity:** P0 (production readiness blocker)  
**False SOLVED possible:** No direct false SOLVED; it makes all real stocks unqualified.  
**Remediation required:** Yes — implement the production M1–M5 ingestion pipeline and bind it to ticker, filing periods, and cutoff.

---

## D. P1 findings

### F-07 — P1 — Benchmark/report cross-path demotes a live trusted result

**Files:**

- `benchmark/collector.py` `_finalize_facts` (lines 215–242), trusted pass at lines 570–573
- `benchmark/report.py` `_final_status` (lines 185–198), `build_entry` (lines 201–246)

A live collector can be `SOLVED` when `_finalize_facts` receives the in-process trusted capability. `build_report` then calls `evaluate_final_qualification(facts)` without any trusted capability, so the same serialized row becomes `UNQUALIFIED`.

**Independent reproduction (constructed facts with all collector fingerprint fields):**

```text
collector final SOLVED
report final    UNQUALIFIED
qualified_outputs False
```

This is conservative and does not create a false SOLVED. It is not a consistent production qualification design: a live trusted result is silently demoted at serialization. The correct fix is an in-process aggregation path that revalidates trusted authority against the exact facts without serializing a capability, or an explicit contract that benchmark rows are diagnostic only.

**Severity:** P1  
**False SOLVED possible:** No.  
**Remediation required:** Before claiming consistent production qualification, yes.

### F-08 — P1 — Copied serialized proof is accepted by the public verifier

**File:** `analysis/final_qualification.py`  
**Functions:** `verify_final_qualification_dict` (lines 219–260), `verify_final_qualification_for_facts` (lines 159–174)

`verify_final_qualification_dict` accepts a serialized `FinalQualification` payload with a valid `_final_mac`. `verify_final_qualification_for_facts` then binds it to facts. It is not used by `evaluate_final_qualification` as authority, and dashboard/expectation now use the in-process `_qualification_authority`, so this is not a current false-SOLVED path. However, the public API says “proof” and returns `True` for a copied proof; any future caller could treat it as authority. The name and export make misuse likely.

**Severity:** P1  
**False SOLVED possible:** No current production caller; API-level risk.  
**Remediation required:** Rename/restrict to diagnostic verification or require an in-process authority object.

### F-09 — P1 — HMAC key and issuance functions are importable module globals

**File:** `analysis/final_qualification.py` lines 39–40, 116–140, 211–216

`_TRUST_KEY = secrets.token_bytes(32)` is process-local and not serialized or logged. That part is sound. But `_TRUST_KEY`, `_TRUST_ISSUE_TOKEN`, `_issue`, and `_final_mac` are importable. The process trust boundary is the Python process, not the private naming convention. This is the enabling condition for F-02 and for minting a `FinalQualification` proof.

**Severity:** P1 (enabling P0 F-02)  
**Remediation required:** Yes, together with F-02.

### F-10 — P1 — Canonicalization uses `default=str` and omits contract version

**File:** `analysis/final_qualification.py` lines 47–54, 57–87

`_canonical_json` uses `default=str`; distinct non-JSON objects with the same string representation can collide. The fingerprint also does not include `qualification_contract_version` (it is present in facts but not in `_material_qualification_inputs`). A proof issued under one contract version can be applied to facts carrying another.

**Severity:** P1  
**Remediation required:** Restrict material inputs to exact JSON primitives/containers, fail closed on unsupported types, and include the contract version in the fingerprint.

---

## E. Fingerprint completeness matrix

| Material field | In fingerprint? | Mutation after proof | Observed final |
|---|---|---|---|
| ticker | yes | facts ticker changed | not SOLVED (proof invalid) |
| statement period end | **no** | data.ttm.period_end | **SOLVED** |
| revenue | yes | facts revenue changed | not SOLVED |
| operating cash flow | **no** | data.ttm.operating_cash_flow | **SOLVED** |
| capex | **no** | data.ttm.capital_expenditure | **SOLVED** |
| derived FCF | partial (`rd_base_fcf`) | data.ttm.free_cash_flow | **SOLVED** |
| operating income | **no** | data.ttm.operating_income | **SOLVED** |
| debt | **no** | data.market.total_debt | **SOLVED** |
| cash | **no** | data.market.cash | **SOLVED** |
| shares numeric | yes (`shares_ttm`) | data.ttm.shares_outstanding | **SOLVED** |
| share-count basis | **no** | share basis metadata | **SOLVED** |
| price | yes | facts price changed | not SOLVED |
| price timestamp | **no** | data.market.price_timestamp | **SOLVED** |
| currency | partial (`currency_mismatch`, `config_version`) | data.market.currency | **SOLVED** |
| valuation cutoff (facts) | yes | facts cutoff changed | not SOLVED |
| evidence context cutoff | **no** | context cutoff stale | **SOLVED** (F-04) |
| evidence entity/ticker | **no** | context ticker changed | **QUALIFIED** (F-04) |
| evidence IDs/provenance | only aggregate `evidence_fingerprint`; context path `None` | context provenance changed | **SOLVED** |
| M1–M5 qualification blob | yes (`rd_evidence_qualification`) | blob changed | not SOLVED |
| model version | yes (`model_name`) | changed | not SOLVED |
| config version | yes (`currency` only) | changed | not SOLVED |
| contract version | **no** | changed | not tested; static gap |
| solver inputs | partial (`rd_solver_meta`) | WACC/growth not in facts | **not proven** |

The omissions are not cosmetic: eight of them directly produced `SOLVED` with the old proof.

---

## F. HMAC and issuance-boundary analysis

| Question | Finding |
|---|---|
| Key generation | `secrets.token_bytes(32)` at module import (line 39) |
| Process-local | Yes |
| Predictable | No (OS CSPRNG) |
| Serialized/logged | No evidence of serialization or logging |
| Restart invalidates old in-process authority | Yes (new key; serialized `_final_mac` fails) |
| Copied proof reuse | `verify_final_qualification_for_facts` accepts same-facts copied proof; `evaluate` does not |
| `_issue` mint without execution | **Yes — reproduced** (F-02) |
| Gate results independently derived | `_execute_trusted_gates` does derive them, but `_issue` accepts caller-supplied gates |
| All six gates execute exactly once | `_execute_trusted_gates` calls six once; `_issue` only checks names |
| Gate owner/provenance forgeable | **Yes** — `_issue` accepts arbitrary `GateResult(owner="model-execution", executed=True)` |
| Exceptions/partial gates authorize | `_issue` rejects missing names; forged six pass; attach exception yields `DATA_ERROR`/`UNQUALIFIED` (tested) |

---

## G. Production evidence-ingestion analysis

| Question | Answer |
|---|---|
| Where does production obtain M1–M5 evidence? | **Nowhere.** Telegram builder call has no context; collector accepts only caller-supplied context/snapshot. |
| Actual source records | None in production path. Tests use `tests/audit/test_t18_a04_valuation_qualification.py` synthetic context. |
| Filing periods / cutoff resolution | Context supplies its own cutoff; builder does not compare it to the valuation cutoff (F-04). |
| Observations/mapping qualification | `qualify_valuation_inputs` exists and is used, but no production observations are ingested. |
| Source values bound to valuation inputs | Only revenue/shares/FCF values are compared; OCF/capex/debt/cash/periods/price timestamp are not (F-01). |
| Missing evidence becomes qualified? | No; `UNAVAILABLE_NO_EVIDENCE`. |
| Entry point bypass | Telegram and collector go through builder; `ReverseDCFModel.calculate` can be called directly with a context/snapshot (explicit API). `attach_result_final_qualification` is a public bypass (F-03). |
| Stale snapshot reuse | Not prevented against target ticker/cutoff (F-05). |

**Status: `PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED`.**

---

## H. Cross-path consistency

| Path | Final status behavior | Finding |
|---|---|---|
| direct `calculate(context)` | no final attach; model status only | direct API cannot produce final SOLVED; safe |
| `run(context)` | final attach with trusted proof | live trusted can SOLVED |
| router | forwards context to `run` | consistent |
| Telegram | builder returns no evidence → UNQUALIFIED | no production evidence |
| benchmark collector | `_finalize_facts(trusted=...)` can SOLVED | live capability |
| benchmark report | re-evaluates facts without trusted → UNQUALIFIED | conservative demotion (F-07) |
| dashboard | requires `_qualification_authority` and final SOLVED | safe against copied proof |
| expectation | requires `_qualification_authority` and final SOLVED | safe against copied proof |

The live collector → report demotion is not a false-SOLVED defect, but it is a production qualification inconsistency and must be resolved before claiming consistent production qualification.

---

## I. Real-stock verification (T03 frozen universe, 49 tickers)

Distribution from `tests/stress/t03_status_golden.json`:

```text
UNQUALIFIED: 15
NO_SOLUTION_MATHEMATICAL: 12
DATA_ERROR: 10
MODEL_NOT_APPLICABLE: 6
SOLVED_OUTSIDE_ECONOMIC_BAND: 6
SOLVED: 0
```

Required names:

| Ticker | Solver | Final |
|---|---|---|
| NVDA | Solved | UNQUALIFIED |
| GOOGL | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| META | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| MSFT | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| ORCL | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| DUK | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| GE | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| NKE | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| COST | Solved | SOLVED_OUTSIDE_ECONOMIC_BAND |
| MCD | Solved | UNQUALIFIED |
| UNP | Solved | UNQUALIFIED |

No previous false-SOLVED case returns as qualified `SOLVED`.

Real NVDA direct production path:

```text
solver status        : Solved
evidence build       : UNAVAILABLE_NO_EVIDENCE
final status         : UNQUALIFIED
report final         : UNQUALIFIED
qualified_outputs    : False
implied revenue CAGR : 0.3007 (diagnostic only)
```

No real stock has sufficient production evidence; this is reported honestly.

---

## J. Financial qualification / presentation

- Negative base FCF: `DATA_ERROR`/`UNQUALIFIED`; no SOLVED.
- Abnormal capex: GE/NKE/GOOGL/META/MSFT/ORCL/DUK are `DATA_ERROR`; no SOLVED.
- Projection-versus-reported FCF: `DATA_ERROR`; no SOLVED.
- WACC/growth assumptions: solver may `Solved`; final remains unqualified without evidence.
- Share-count basis: **not in fingerprint** (F-01).
- Price basis: status is bound, but price timestamp is not (F-01).
- Unknown financial/FCF warning: `UNKNOWN_FCF_BASE_QUALITY`/`DATA_ERROR`.
- Implied CAGR/margin: labelled diagnostic in `analysis/expectation.py` and `reporting/dashboard.py`.
- Dashboard/Telegram: unqualified Reverse DCF is labelled diagnostic; `qualified_outputs=False` in report.

No threshold was weakened in this review.

---

## K. Test execution

Independently reproduced:

```text
$ python -m pytest tests/test_t23_final_qualification.py \
    tests/test_t25_trusted_qualification.py \
    tests/stress/test_t03_data_integrity.py \
    tests/audit/test_t18_a04_valuation_qualification.py -q
106 passed
```

```text
$ python -m pytest -q
4353 passed, 26 skipped, 10884 warnings in 86.87s
exit 0
```

```text
$ python -m pytest tests/test_t23_final_qualification.py -q -rs
24 passed
```

T19/T22/T24 named test files are not present in this checkout. T19 regression data is consumed by `tests/test_t23_final_qualification.py`; T22/T24 historical behavior is covered by the T16/T17/T18/T23/T25 suites. This is a test-organization observation, not a claim that every historical case is independently covered.

26 skips: 3 obsolete T16 mutation cases plus 23 pre-existing environment/optional-dependency skips. No errors.

The green suite does not cover F-01–F-06; this is why the T25 completion report's green result is insufficient.

---

## L. Source-level mutation results (T25 harness re-run)

Representative T25 mutations were re-run against production source and restored byte-identically:

| Mutation | Result |
|---|---|
| P0-1 bypass model context gate | killed — 1 failed |
| P0-2 serialized authority | killed — 26 failed |
| P0-4 fingerprint binding removed | killed — 14 failed |
| P0-5 HMAC verify forced true | killed — 1 failed |
| P0-6 stored status allowlist removed | killed — 1 failed |
| P1 financial unknown accepted | killed — 1 failed |
| P1 downstream diagnostic label removed | killed — 1 failed |
| P0-3 FCF component binding removed | killed — 1 failed |

All restored with SHA256 equality. These results show the tested guards work; they do not cover the untested issuance/identity/fingerprint paths in F-02/F-03/F-01.

---

## M. Required remediation (separate tasks; Role B did not implement)

1. Bind the proof to a complete financial evidence record. Include OCF, capex (sign/period), statement FCF, operating income, debt, cash, share-count basis, price timestamp, statement periods, evidence IDs/CIK/accession/period, context/snapshot identity, and contract version in the fingerprint. Add adversarial tests that mutate each and require proof invalidation.
2. Make issuance unreachable without execution. Remove or make `_issue` inaccessible to ordinary callers; derive gates inside the issuance function; bind a signed execution record, not caller-supplied gates.
3. Bind authorization to the exact result object. `attach_result_final_qualification` must require the same result-object authorization used by `models/base.py` (`_AUTHORIZED_RESULTS` / `_authorization_of`), not a copied `_identity`.
4. Bind evidence context/snapshot identity. Compare context cutoff, entity CIK/ticker, filing period, and snapshot cutoff/entity to the valuation; reject stale/cross-entity evidence.
5. Implement production M1–M5 ingestion or explicitly keep all production outputs unqualified and stop claiming production readiness.
6. Resolve live-collector vs report capability demotion with an in-process revalidation path, not a serialized capability.

---

## N. Limitations

- T26 was an audit-only review; no production source was modified.
- No production M1–M5 source exists, so no real stock can be qualified end-to-end.
- The F-05 snapshot finding is static inspection; no production snapshot source was available for end-to-end reproduction.
- The T19/T22/T24 test suites are not present under those names in this checkout; coverage is via T16/T17/T18/T23/T25 and the full suite.
- The full suite is green, but green tests do not prove the missing invariants.

---

## O. Authorization decision

**T25 VERDICT: REJECT.**

**M5 may not begin.**

The governing principle remains:

> 宁可少一只 Solved，也不能多一只错误的 Solved。
