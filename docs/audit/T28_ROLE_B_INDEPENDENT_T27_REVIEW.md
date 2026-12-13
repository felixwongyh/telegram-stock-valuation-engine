# T28 — Role B Independent Audit of T27 Trusted Qualification

**Reviewer:** Role B — Independent Reverse DCF Qualification Auditor  
**Review date:** 2026-12-12  
**Repository:** `felixwongyh/telegram-stock-valuation-engine`  
**Branch observed:** `agent/t18-a03-m5-phase1a-fix2`  
**HEAD observed:** `0ffbb734cab70e0a1365a4e651bc723244e5fbff`  
**Working tree:** dirty; T27 implementation is uncommitted/untracked  
**Review type:** audit only; no Role A source was modified.

---

## A. Verdict

**REJECT — BLOCKERS FOUND.**

T27 fixed several T26 findings, but the trusted execution boundary is still bypassable. This audit independently reproduced **false `SOLVED`** through:

1. the public `register_trusted_execution(...)` entry point;
2. a duck-typed object accepted as `TrustedQualification`;
3. a cross-ticker evidence context that keeps the original CIK;
4. an evidence context carrying a different share-count concept with the same number;
5. an evidence context with a forged filing accession;
6. an issuer-CIK mutation that does not change the valuation-input identity;
7. an economic gate that accepts a serialized `passed=True` claim while its actual inputs are absent.

These are mandatory-invariant failures. `M5` may not begin.

Governing principle:

> 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。

---

## B. Repository, baseline and audit independence

### B1. Observed baseline

```text
$ git branch --show-current
agent/t18-a03-m5-phase1a-fix2

$ git rev-parse HEAD
0ffbb734cab70e0a1365a4e651bc723244e5fbff

$ git status --porcelain
 M CHANGELOG.md
 M analysis/expectation.py
 M benchmark/collector.py
 M benchmark/report.py
 M config.py
 M data/provenance_baseline.json
 M data/providers.py
 M docs/audit/T18_A03_M5_PHASE0_BASELINE.md
 M docs/audit/T18_A03_M5_TEST_SPEC.md
 M models/base.py
 M models/reverse_dcf.py
 M models/router.py
 M reporting/dashboard.py
 M scripts/test_phase1_refactoring.py
 M telegram_bot/telegram_bot.py
 ... test/golden modifications ...
?? analysis/evidence_context_builder.py
?? analysis/final_qualification.py
?? analysis/valuation_input_identity.py
?? tests/test_t25_trusted_qualification.py
?? tests/test_t27_trusted_qualification.py
```

The requested T18 branch/SHA in the task statement was not the branch/SHA present in this workspace. This audit therefore evaluates the working tree that contains the T27 implementation. This is a baseline-integrity observation, not a source-code claim.

### B2. Source hashes at audit start

```text
4cbd9ee633182a0c4fc0953b8de8e25ce7f3e16101f89c7309251c0d2040a4c9  analysis/valuation_input_identity.py
242f4bc8aa9e1dea71b9b7f1beb6039cebc8ac25b159329ecfb1d09c901cc1c9  analysis/final_qualification.py
ed0068d7bfe24b6c13b17944705bd44bbb8cd3a498ef22268746b2d23216a381  analysis/evidence_context_builder.py
07742a7d3496955df8be1deaee141b31005bc7fbad7453b9f2a6eec03b9aa93a  models/base.py
f82a6f143ce88cb131a19b9bdd6febacee95ffef47197e0fc3a06a8009a830ad  models/reverse_dcf.py
a3d1a26d790b30b42716d7b22195471efdc8f0435c7175f4abbe34b9cdc61e29  docs/audit/T26_ROLE_B_INDEPENDENT_TRUSTED_QUALIFICATION_REVIEW.md
7fa2dbdb16367202a6a83609a5a468e38f828936663618486ad775d6f3b3d6dd  docs/design/T27_TRUSTED_EXECUTION_BOUNDARY.md
6551bc5ec1d9a2b1c5d7bcffea5149c3d97dc4f076701f2293f4c6f7bd0aa62f  docs/audit/T27_TRUSTED_QUALIFICATION_REMEDIATION.md
```

The T27 files were read in full; only changed lines were not assumed to represent the control flow.

### B3. Audit independence

- T27's completion report and test counts were not accepted as evidence.
- Every reproduction below was executed against the working tree.
- Source-level mutations were applied only temporarily; the original SHA256 was restored and re-checked.
- No production source, test, threshold or fixture was modified by this audit.
- The only file created is this report.

---

## C. Input identity coverage matrix

`analysis/valuation_input_identity.py::build_valuation_input_identity` builds a canonical, type-tagged identity from `FinancialData`, `result`, cutoff and evidence.

| Required field | Actual source | In identity? | Reproduced problem |
|---|---|---:|---|
| Security/ticker | `data.ticker`, `market.ticker` | yes | Context validation does not bind ticker (F-03) |
| Issuer CIK | `data.cik` / evidence context | **no** in `security` | CIK mutation preserved SOLVED (F-06) |
| Revenue / financial periods | `ttm`, `annual_income` | yes | Value/period binding in builder only for revenue/shares/FCF |
| Operating cash flow | `ttm`, cash-flow statements | yes | Context OCF may differ while builder accepts (F-08) |
| Capex and sign | `ttm`, cash-flow statements | yes | Same as OCF |
| Statement FCF / derived FCF | `ttm.free_cash_flow`, breakdown | yes | Builder compares aggregate FCF, not each component |
| Operating income | `ttm`, income statements | yes | — |
| Debt and cash | `market` | yes | — |
| Share count | `ttm.shares_outstanding`, result `share_count` | numeric yes | Share-count **basis/concept** not checked by builder (F-04) |
| Price / price timestamp | `market.current_price`, `market.price_timestamp` | yes | — |
| Currency | `market.currency` | yes | — |
| Valuation cutoff | `valuation_cutoff` | yes | — |
| Evidence IDs / provenance | context facts/derived | yes if supplied | Accession not validated (F-05); context target ticker absent (F-03) |
| M1–M5 qualification | evidence context/snapshot | yes if supplied | Production ingestion absent (F-13) |
| Solver inputs / assumptions | result breakdown | yes | — |
| WACC / terminal growth | result breakdown | yes when present | — |
| Model version | `result.model_name` | yes | — |
| Configuration version | `market.currency` (facts) / breakdown | **not a real config version** | P1 gap (F-09) |
| Qualification contract version | `contract_version` / facts | yes | — |

### C1. Identity is built from current model objects, not a stale detached identity

The identity function reads `data`, `result`, `breakdown`, `share_count`, `comparability` and the evidence object directly. It filters out only qualification-derived payload keys to avoid a self-referential digest. This part is structurally correct.

### C2. Issuer CIK is not in the identity

`security` contains `data_ticker`, `market_ticker`, company name, sector, industry, instrument type and currency, but **not** `data.cik`. A context's CIK is included only when a context is supplied. Without a context, issuer CIK is unbound.

Reproduction:

```text
$ python - <<'PY'
# after a genuine AAPL run with context:
data.cik = "0000000001"
new = build_valuation_input_identity(...)
evaluate_final_qualification(old_facts, trusted=old_trusted,
                             current_identity=new)
PY

same identity after cik mutation True
final SOLVED
```

**Severity:** P0  
**False SOLVED:** Yes  
**Remediation:** include `data.cik` (and any market/issuer identifier actually used for target binding) in the canonical identity, with explicit `None`/zero distinctions.

### C3. Configuration version is not bound

`attach_result_final_qualification` sets `facts["config_version"]` to `market.currency`. That is not a configuration version. The identity includes `market` and `result.breakdown`, but there is no explicit canonical `config_version` contract. A configuration change that is not reflected in `breakdown` cannot be distinguished from the old configuration.

**Severity:** P1  
**False SOLVED:** Not independently reproduced without a config object mutation.  
**Remediation:** put an explicit model/config/contract version in the identity and in facts.

---

## D. Exact result registry and lifecycle analysis

### D1. Registry implementation

`analysis/final_qualification.py:195-207`:

```python
def register_trusted_execution(result: Any) -> None:
    key = id(result)
    _TRUSTED_EXECUTIONS[key] = weakref.ref(result)
    weakref.finalize(result, _TRUSTED_EXECUTIONS.pop, key, None)

def unregister_trusted_execution(result: Any) -> None:
    _TRUSTED_EXECUTIONS.pop(id(result), None)

def is_registered_execution(result: Any) -> bool:
    ref = _TRUSTED_EXECUTIONS.get(id(result))
    return ref is not None and ref() is result
```

`models/base.py::run` registers the result, calls `attach_result_final_qualification`, then unregisters in `finally`. That lifecycle is correct for the ordinary path.

### C4. Mandatory invariant matrix

| Invariant | Evidence | Verdict |
|---|---|---|
| Only timezone-aware cutoffs accepted | builder `_aware`; T27 stale test | PASS |
| Context cutoff equals caller cutoff | `_validate_context` | PASS |
| Future filing excluded | `qualify_fact` availability check; T27 tests | PASS (static/test) |
| M2 type-exact / no boolean authorization | `ValuationEvidenceContext` type check; `qualify_fact` | PASS (tested) |
| M2 evidence retained on every path | evidence dict + identity | PARTIAL (builder can accept OCF/capex mismatch; model catches) |
| M3 exact authorization replay | `qualify_fact`; T27/T25 tests | PASS (tested) |
| No fuzzy/suffix/case-fold identity | mapping decision checks; T27/T25 tests | PASS (tested) |
| Unknown amendment role refused | M4 tests (802 suite) | PASS (tested) |
| Same accession conflicting values refused | M4 tests | PASS (tested) |
| Input order deterministic | canonical map sorting; T27 tests | PASS (tested) |
| Exact result registry | `is_registered_execution` + run lifecycle | FAIL — public register bypass |
| Trusted object exact type | `evaluate` duck typing | FAIL — fake trusted accepted |
| All six gates actual execution | `_execute_trusted_gates` | FAIL — economic serialized claim; numerical serialized checks |
| No caller-supplied GateResult | `_execute_and_issue` | PASS for direct path; bypassed via registry |
| Exceptions fail closed | T27 gate exception test | PASS (tested) |
| Target CIK/issuer binding | builder `target_cik` | PARTIAL — CIK only; ticker unbound; CIK absent from identity |
| Share-count basis binding | builder numeric only | FAIL — wrong basis accepted |
| Filing accession binding | builder values/CIK/period only | FAIL — forged accession accepted |
| Fingerprint commits to all material inputs | identity + tests | PARTIAL — CIK/config version/basis/accession gaps |
| Fingerprint stable for identical logical input | canonical sorting; T27 tests | PASS (tested) |
| Snapshot target cutoff/entity/period | `validate_snapshot_values` | PASS (tested; production source absent) |
| Aggregate cannot hide REFUSED | T27 aggregate tests | PASS (tested) |
| Production M1–M5 ingestion | production call sites | BLOCKED — absent |

### D2. P0 — public registration is an unintended authorization entry point


`register_trusted_execution` is a public module-level function. It is not in `__all__`, but Python makes it importable. It performs no token check, no model-identity check, no gate execution and no exact-type check.

Reproduction:

```python
class Fake:
    pass

fake = Fake()
fake.model_name = "ReverseDCF"
fake.status = real.status
fake.breakdown = dict(real.breakdown)
fake._identity = real._identity          # copied from a genuine result

register_trusted_execution(fake)
q = attach_result_final_qualification(
    fake, data, valuation_cutoff=cutoff,
    qualification_context=context,
)
```

Observed:

```text
fake_registered final SOLVED trusted True
```

The copied-identity test in T27 does not call `register_trusted_execution`; therefore the public entry point is not covered.

**Severity:** P0  
**False SOLVED:** Yes, reproduced.  
**Remediation:** make registration private and token-gated; require the exact model-execution ownership record, not a caller-importable registry function. A Python private name alone is insufficient if the function is still callable; the registry must be constructed by the controlled execution path and not expose a register method.

### D3. P0 — copied result + public registration

A shallow copy of a genuine `ValuationResult` has `_qualification_authority = None`, but it shares the trusted `_identity` and is weak-referenceable.

Reproduction:

```python
clone = copy.copy(real)
register_trusted_execution(clone)
q = attach_result_final_qualification(clone, data, ...)
```

Observed:

```text
clone authority before None
clone_registered final SOLVED trusted True
```

The clone is not the exact model-produced object, but registration makes `is_registered_execution(clone)` true and the shared `_identity.is_trusted` check passes.

**Severity:** P0  
**False SOLVED:** Yes, reproduced.  
**Remediation:** bind registration to an unexposed execution token and the exact result object; do not expose a caller-callable register function. A copied result must never be registrable.

### D4. P0 — `evaluate_final_qualification` accepts a duck-typed “trusted” object

`analysis/final_qualification.py:854-870` checks attributes, not the concrete type:

```python
if trusted is not None:
    facts_fingerprint = _identity_fingerprint(facts)
    identity = current_identity
    ...
    gates = trusted.gates
    trusted_valid = (
        trusted.verify()
        and trusted.facts_fingerprint == facts_fingerprint
        and trusted.identity_fingerprint == _identity_fingerprint(identity)
        and set(gates) == {...}
        and all(g.executed is True and g.owner == "model-execution" ...)
    )
```

Any object with those attributes and `verify() -> True` is accepted. No `isinstance(trusted, TrustedQualification)` and no registry check exists.

Reproduction:

```python
class FakeTrusted:
    def __init__(self, facts, identity):
        self.facts = facts
        self.gates = {name: GateResult(name, True, "PASS",
                      owner="model-execution", executed=True)
                      for name in SIX_GATE_NAMES}
        self.facts_fingerprint = fingerprint(facts)
        self.identity_fingerprint = fingerprint(identity)
    def verify(self):
        return True

q = evaluate_final_qualification(facts, trusted=FakeTrusted(facts, identity),
                                 current_identity=identity)
```

Observed:

```text
fake_trusted final SOLVED trusted True
```

**Severity:** P0  
**False SOLVED:** Yes, reproduced.  
**Remediation:** require exact `TrustedQualification` type and an active exact-result registry association; do not authorize from duck-typed attributes.

### D5. Attachment twice and reuse

- Attaching twice to an ordinary, unregistered result produced `UNQUALIFIED` on the second call and cleared `_qualification_authority`. This is safe.
- Reuse after inputs mutate is safe only when the caller cannot register the result. With public registration it is not safe.
- Reuse across tickers is discussed in F-03.
- Reuse across cutoffs is rejected by the builder when the context cutoff differs.

---

## E. Six-gate execution analysis

### E1. All six gates are invoked

`_execute_trusted_gates` invokes:

```text
economic, numerical, financial, evidence, price_basis, eligibility
```

and then wraps each result with `owner="model-execution"`, `executed=True`. `_execute_and_issue` checks all six names and the owner/executed flags. No caller-supplied `GateResult` mapping is accepted by `_execute_and_issue`.

### E2. P0 — economic gate accepts a serialized claim with no actual inputs

`_economic_gate` (`analysis/final_qualification.py:475-530`) falls back to:

```python
if raw is not None and raw.get("passed") is True and not raw_failed:
    return _gate("economic", True,
                 "ECONOMIC_GATE_PASSED_SERIALIZED_DIAGNOSTIC",
                 evidence={"source": "serialized_claim_diagnostic"})
```

when `base_fcf` and `projection_vs_reported_fcf.relative_gap` are not finite/present. The comment calls it “diagnostic only”, but `_execute_and_issue` wraps it as an executed model-execution gate and `evaluate` treats it as passing.

Reproduction (genuine result, registered through the public entry point, actual economic inputs removed, serialized claim left):

```text
economic_claim final SOLVED trusted True
economic gate GateResult(name='economic', passed=True,
  reason_code='ECONOMIC_GATE_PASSED_SERIALIZED_DIAGNOSTIC',
  evidence={'source': 'serialized_claim_diagnostic'},
  owner='model-execution', executed=True)
```

**Severity:** P0  
**False SOLVED:** Yes, reproduced.  
**Remediation:** remove the serialized-pass fallback from the trusted path; the economic gate must recompute from finite base FCF and FCF reconciliation inputs or fail closed. A diagnostic claim must never be converted into an executed gate.

### E3. P1 — numerical gate trusts serialized eligibility checks

`_numerical_gate` requires `rd_solved_eligibility.checks` to be all `True` and `rd_solver_meta` to show convergence/residual. It does not independently recompute the ten eligibility checks from normalized inputs. This is not the immediate false-SOLVED path when facts come from a genuine model, but it is not “gate execution using actual normalized inputs” as T28 requires. It is a P1 defense-in-depth gap and a P0 enabler through forged results.

**Severity:** P1 (P0 enabler with public registration)  
**Remediation:** recompute the eligibility checks from the actual result/data or bind them to a sealed execution record.

### E4. Exception and partial-gate behavior

T27's `test_gate_exception_fails_closed` passed. `attach_result_final_qualification` catches builder/identity/issuance exceptions and leaves no trusted proof. `run` catches attach exceptions and writes `DATA_ERROR`. No partial issuance path was found in the ordinary run path.

### E5. Gate order

The order is `economic → numerical → financial → evidence → price_basis → eligibility`. All six execute; no short-circuit skips a gate. There is no evidence that eligibility must precede the others for safety. The order is not itself a defect.

---

## F. Evidence-context and snapshot validation

### F1. Closed cases

The builder rejects:

- a non-`ValuationEvidenceContext` object;
- a missing/invalid target cutoff;
- a context cutoff different from the caller cutoff;
- a missing target CIK;
- a context with no CIK;
- a CIK set not equal to the target;
- a context period with no intersection with TTM/annual periods;
- a context whose revenue/shares/FCF values differ from the statement;
- a context whose `qualify_valuation_inputs` is not qualified;
- malformed contexts;
- missing evidence (`UNAVAILABLE_NO_EVIDENCE`).

T27 tests reproduce the stale-cutoff and foreign-CIK cases. Snapshot validation checks target CIK, caller cutoff, entity, periods and three values.

### F2. P0 — cross-ticker context accepted when the CIK is unchanged

The builder binds `target_cik` but never binds the target ticker. Changing only the ticker keeps the same CIK and passes.

Reproduction:

```python
data.market.ticker = "MSFT"
data.ticker = "MSFT"
built = build_qualification_context(data, cutoff=cutoff,
                                    target_cik=data.cik,
                                    qualification_context=AAPL_context)
```

Observed:

```text
ticker changed builder QUALIFIED ()
final SOLVED status SolverStatus.SOLVED
```

The T27 test `test_cross_ticker_context_is_rejected` changes `data.cik` to `0000000001`; it does not test a ticker change with the original CIK.

**Severity:** P0  
**False SOLVED:** Yes, reproduced.  
**Remediation:** bind `data.ticker`/`market.ticker` (and the issuer identity) to the context, not only CIK; reject a context whose target ticker differs.
### F3. P0 — wrong share-count basis accepted

`_value_mismatches` compares only the numeric `shares_outstanding`. It does not inspect the evidence concept or share basis. A context using `WeightedAverageNumberOfDilutedSharesOutstanding` with the same numeric value as the TTM shares was accepted.

Reproduction:

```python
sh = _obs(FLOOR, concept="WeightedAverageNumberOfDilutedSharesOutstanding",
          value=15_200_000_000.0)
shmap = _mapping("us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding")
ctx = _context(shares=(sh, shmap))
```

Observed:

```text
built QUALIFIED ()
final SOLVED status SolverStatus.SOLVED
```

The model's `_fcf_component_mismatches` binds OCF/capex, but no code binds the share-count concept/basis. This is a false-SOLVED path: the number is the same, but the evidence does not prove the basis the valuation uses.

**Severity:** P0  
**False SOLVED:** Yes, reproduced.  
**Remediation:** bind the exact share-count concept/basis to the statement and result `ShareCountBasis`; a numeric match alone is insufficient.

### F4. P0 — forged filing accession accepted

The builder validates CIK, cutoff, period and values, but does not validate the accession number against the target filing. Replacing every provenance accession with a forged value was accepted.

Reproduction:

```python
replace(obs.provenance, accession_number="9999999999-99-999999")
```

Observed:

```text
built QUALIFIED ()
final SOLVED status SolverStatus.SOLVED
```

**Severity:** P0  
**False SOLVED:** Yes, reproduced.  
**Remediation:** bind accession and source evidence identity to the target filing; reject contexts whose accession/provenance cannot be proven for the target CIK/period.

### F5. P1 — OCF/capex component mismatch accepted by builder; model catches it

A context preserving aggregate FCF while changing OCF and capex was accepted by `build_qualification_context`:

```text
built QUALIFIED ()
```

`ReverseDCFModel.calculate` then rejected it through `_fcf_component_mismatches`:

```text
final DATA_ERROR
status SolverStatus.DATA_QUALITY_ERROR
```

This is defense in depth, but it means the builder’s “QUALIFIED” status is not sufficient evidence binding. A caller that only consumes the builder result, or a path that attaches without the model’s qualification gate, is exposed.

**Severity:** P1  
**False SOLVED:** Not in the normal `run` path; builder alone is misleading.  
**Remediation:** perform component-level OCF/capex binding in the builder itself.

### F6. Snapshot validation

`validate_snapshot_values` correctly compares `payload.entity_cik` to the target and `payload.cutoff` to the caller cutoff, and passes those to `require_qualified`. It also checks fact periods and revenue/shares/FCF values. The T27 snapshot test passed.

The same ticker-with-same-CIK and share-basis gaps apply to snapshots because those attributes are not checked.

**Severity:** P1 for snapshot variants; no production snapshot source exists.

### F7. Target identity provenance

`target_cik` comes from `data.cik` in `attach_result_final_qualification`. There is no production `data.cik` source. If absent, the builder rejects with `TARGET_CIK_MISSING`, which is safe but blocks production qualification. The target ticker is not passed to the builder at all.

---

## F8. Historical finding closure matrix

| T26 finding | Current location | Independent result | Verdict |
|---|---|---|---|
| F-01 fingerprint omits OCF/capex/operating income/debt/cash/periods/price timestamp | `analysis/valuation_input_identity.py` | Most are present; issuer CIK/config version/share basis/accession gaps remain | PARTIAL |
| F-02 `_issue` mints authority | `analysis/final_qualification.py` | `_issue` removed; public `register_trusted_execution` and duck-typed trusted object still mint authority | FAIL |
| F-03 copied identity authorizes fake result | `attach_result_final_qualification` | Registry blocks unregistered fake; public registration and clone+register bypass | FAIL |
| F-04 stale/cross-ticker context accepted | `analysis/evidence_context_builder.py` | Stale cutoff/foreign CIK closed; ticker-with-same-CIK accepted | PARTIAL/FAIL |
| F-05 snapshot self-referential binding | `validate_snapshot_values` | Caller cutoff/entity/period checked; production source absent | PASS (tested) |
| F-06 production evidence ingestion absent | Telegram/collector | Still absent | BLOCKED |
| F-07 benchmark collector/report demotion | `benchmark/collector.py`, `benchmark/report.py` | Still demotes live trusted result | P1 open |
| F-08 copied serialized proof verifier | `verify_final_qualification_dict` | Still accepts a sealed proof as integrity, not authority | P1 open |
| F-09 HMAC key/issuance importable | `analysis/final_qualification.py` | HMAC is process-local but importable; duck typing is worse | P1 open |
| F-10 `default=str` canonicalization | `analysis/valuation_input_identity.py` | Strict type-tagged canonicalization; no `default=str` | PASS |
| Missing `M2_REFUSED` / mapping reason codes | evidence/M3 tests | Covered by T25/T27/802 M1–M5 suite | PASS (tested) |


## F9. Snapshot aggregation analysis (M4 boundary)

`data/pit_cutoff_resolver.py::resolve_cutoff_snapshot` is the M4 aggregator. It was not the primary T27 code change. The M4 integrity suite (`tests/audit/test_t18_a03_m4_cutoff_integrity.py` and mutation tests, part of the 802-pass M1–M5 run) passes, and the T27 snapshot builder test passes. However:

- no production qualified-snapshot source exists;
- this audit did not re-prove every M4 empty/refused/duplicate/unkeyed aggregation case end-to-end;
- the snapshot is not used as authority by T27 (serialized snapshots are not trusted).

**Verdict for production snapshot aggregation: NOT PROVEN.** This is a separate M4 acceptance item; it does not change the T27 REJECT verdict, which is based on reproduced trusted-boundary bypasses.



## G. Production entry-point matrix

| Path | Evidence source | Final authority | Observed/expected |
|---|---|---|---|
| `ReverseDCFModel.calculate()` direct | optional context | no final attach | no qualified SOLVED |
| `ReverseDCFModel.run()` | optional context | attach + registry | no context → UNQUALIFIED |
| router | forwards context/snapshot | model run | no production context |
| Telegram | builder called with no context | none | UNQUALIFIED |
| benchmark collector | optional context | `_finalize_facts` | no production source |
| benchmark report | serialized facts | no live trusted object | conservative UNQUALIFIED |
| dashboard | `_qualification_authority` required | no serialized authority | unqualified unless live result |
| cached/frozen | serialized facts | no trusted object | unqualified |
| public `register_trusted_execution` | caller-controlled | **can mint** | **P0 bypass (F-01)** |

Normal production paths fail closed because they have no evidence. The public registration path does not.

---

## H. Benchmark/report consistency

`benchmark/collector.py::_finalize_facts` passes `trusted=getattr(rd, "_qualification_authority", None)` but `evaluate_final_qualification` requires `current_identity`; without it the trusted proof is invalid. `benchmark/report.py::_final_status` re-evaluates serialized facts without a trusted object.

Reproduction using the AAPL fixture:

```text
collector final UNQUALIFIED
report final    UNQUALIFIED
qualified_outputs False
```

This is conservative and does not create a false SOLVED. It is a P1 consistency issue: a live trusted result is demoted at serialization. It must not be “fixed” by making serialized proofs authoritative; the correct contract is in-process revalidation or explicit diagnostic-only benchmark rows.

---

## I. Historical false-SOLVED regression

T03 frozen 49-ticker golden distribution:

```text
UNQUALIFIED: 15
NO_SOLUTION_MATHEMATICAL: 12
DATA_ERROR: 10
MODEL_NOT_APPLICABLE: 6
SOLVED_OUTSIDE_ECONOMIC_BAND: 6
SOLVED: 0
```

Named cases:

| Ticker | Solver | Final |
|---|---|---|
| DUK | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| GOOGL | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| ORCL | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| META | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| MSFT | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| GE | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| NKE | Data Inconsistent (FCF Caliber) | DATA_ERROR |
| COST | Solved | SOLVED_OUTSIDE_ECONOMIC_BAND |
| MCD | Solved | UNQUALIFIED |
| NVDA | Solved | UNQUALIFIED |
| UNP | Solved | UNQUALIFIED |

No historical false-SOLVED case returns as qualified SOLVED in this frozen universe.

---

## J. Production M1–M5 ingestion status

`PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED` is declared in `analysis/evidence_context_builder.py:297`. Independent inspection confirms:

- Telegram calls the builder with `ticker` and `cutoff` only; no `qualification_context` or `qualified_snapshot` source.
- The collector accepts caller-supplied context/snapshot but has no production M1–M5 source.
- No production module fetches filing observations, mapping decisions, availability floors, or qualified snapshots.
- The only working contexts are test-constructed synthetic fixtures.

**Status: `PRODUCTION_QUALIFICATION_READINESS = BLOCKED`.**

This is an expected limitation of the current implementation, not itself a false-SOLVED defect, but it prevents any production qualification claim.

---

## K. Test execution

### K1. T27 / T23 / T25 / T03

Command:

```text
python -m pytest tests/test_t27_trusted_qualification.py \
  tests/test_t23_final_qualification.py \
  tests/test_t25_trusted_qualification.py \
  tests/stress/test_t03_data_integrity.py -q
```

Result:

```text
91 passed, 910 warnings in 9.57s
```

T27 alone:

```text
34 passed, 288 warnings in 4.88s
```

### K2. M1–M5 audit suites

Command:

```text
python -m pytest tests/audit/test_t18_a03_m1_sec_fetcher.py \
  tests/audit/test_t18_a03_m2_filing_facts.py \
  tests/audit/test_t18_a03_m3_concept_resolver.py \
  tests/audit/test_t18_a03_m4_cutoff_integrity.py \
  tests/audit/test_t18_a03_m5_snapshot_composer.py \
  tests/audit/test_t18_a04_valuation_qualification.py \
  tests/audit/test_t18_a05_price_basis.py -q
```

Result:

```text
802 passed, 165 warnings in 4.02s
```

### K3. Full project suite

Command:

```text
python -m pytest -q
```

Result:

```text
4405 passed, 8 skipped, 11865 warnings in 513.86s (0:08:33)
exit 0
```

No errors, no failures. The historical fixture issue in `scripts/test_phase1_refactoring.py::test_share_count` is not collected by the full pytest run in this checkout; it remains a separately disclosed historical fixture/collection limitation, not evidence that the suite is defect-free.

### K4. T26 regression tests

There is no file named `tests/*t26*`. T26's adversarial cases are represented by T23/T25/T27 and the T18 audit suites. A green suite does not override the reproduced architectural bypasses.

### K5. Environment limitations

- The repository is a shallow clone.
- The working tree is dirty with T27 implementation and many test/golden modifications.
- The observed branch/HEAD differs from the task's stated T18 branch/SHA.
- Tests use frozen/synthetic fixtures; no production M1–M5 source exists.
- Full-suite warnings are mostly `datetime.utcnow()` deprecations.

---

## L. Source-level mutation reproduction

Original source SHA256 before mutations:

```text
242f4bc8aa9e1dea71b9b7f1beb6039cebc8ac25b159329ecfb1d09c901cc1c9  analysis/final_qualification.py
```

### L1. Identity-binding bypass

Mutation: replace

```python
trusted.identity_fingerprint == _identity_fingerprint(identity)
```

with `True`.

Result:

```text
20 failed, 14 passed
```

The tests killed the mutation. Source restored; SHA256 verified byte-identical.

### L2. Result-registry bypass in `_execute_and_issue`

Mutation: replace the `is_registered_execution(result)` refusal with `if False`.

Result:

```text
1 failed, 33 passed
```

Only the direct-issuance test failed. This is important: the test suite does not exercise the public `register_trusted_execution` path. The registry bypass mutation survives all fake-result/copy tests because `attach_result_final_qualification` separately checks `is_registered_execution`. The public registration bypass (F-01/F-02) remains a real production API hole and is not covered by this mutation result.

Restored SHA256:

```text
242f4bc8aa9e1dea71b9b7f1beb6039cebc8ac25b159329ecfb1d09c901cc1c9
```

No production file was left mutated.

---

## M. P0/P1 findings

### F-01 — P0 — Public registration authorizes a fake result

- **File/function:** `analysis/final_qualification.py:195-207`, `register_trusted_execution`; used by `attach_result_final_qualification` at line 1287.
- **Reproduction:** fake weak-referenceable object with copied `_identity`; `register_trusted_execution(fake)`; attach.
- **Observed:** `SOLVED`, `trusted=True`.
- **Expected:** registration must be impossible outside the controlled model execution.
- **False SOLVED:** Yes.
- **Remediation:** private token-gated registration, exact result ownership, no public register API.

### F-02 — P0 — Duck-typed trusted object authorizes

- **File/function:** `analysis/final_qualification.py:854-870`, `evaluate_final_qualification`.
- **Reproduction:** `FakeTrusted` with `verify()->True`, matching fingerprints and six forged `GateResult`s.
- **Observed:** `SOLVED`, `trusted=True`.
- **Expected:** exact `TrustedQualification` type plus active exact-result association.
- **False SOLVED:** Yes.
- **Remediation:** reject non-`TrustedQualification` objects; bind to registry/execution record.

### F-03 — P0 — Cross-ticker context accepted with unchanged CIK

- **File/function:** `analysis/evidence_context_builder.py:127-184`, `_validate_context`.
- **Reproduction:** AAPL context; `data.market.ticker="MSFT"`; `data.cik` unchanged.
- **Observed:** `QUALIFIED`, final `SOLVED`.
- **Expected:** reject ticker/issuer mismatch.
- **False SOLVED:** Yes.
- **Remediation:** bind target ticker and issuer identity, not only CIK.

### F-04 — P0 — Wrong share-count basis accepted

- **File/function:** `analysis/evidence_context_builder.py:64-95`, `_value_mismatches`; no basis check in `models/reverse_dcf.py:153-200`.
- **Reproduction:** same numeric shares, concept `WeightedAverageNumberOfDilutedSharesOutstanding`.
- **Observed:** builder `QUALIFIED`; final `SOLVED`.
- **Expected:** reject mismatched share-count basis/concept.
- **False SOLVED:** Yes.
- **Remediation:** bind evidence share concept to the model’s share basis.

### F-05 — P0 — Forged filing accession accepted

- **File/function:** `analysis/evidence_context_builder.py:127-184`; no accession validation.
- **Reproduction:** replace all provenance accessions with `9999999999-99-999999`.
- **Observed:** builder `QUALIFIED`; final `SOLVED`.
- **Expected:** reject unproven accession.
- **False SOLVED:** Yes.
- **Remediation:** bind accession/source evidence identity to the target filing.

### F-06 — P0 — Issuer CIK absent from valuation identity

- **File/function:** `analysis/valuation_input_identity.py:185-195`, `security` block.
- **Reproduction:** mutate `data.cik` after a genuine qualification; rebuild identity.
- **Observed:** identity unchanged; old trusted proof still `SOLVED`.
- **Expected:** CIK mutation invalidates the proof.
- **False SOLVED:** Yes.
- **Remediation:** include issuer CIK (and target ticker) in the identity.

### F-07 — P0 — Economic gate accepts serialized claim without actual inputs

- **File/function:** `analysis/final_qualification.py:475-530`, `_economic_gate`.
- **Reproduction:** remove `base_fcf` and `projection_vs_reported_fcf`; leave `economic_validity={"passed": True}`; register and attach.
- **Observed:** gate `passed=True` with `ECONOMIC_GATE_PASSED_SERIALIZED_DIAGNOSTIC`; final `SOLVED`.
- **Expected:** fail closed without finite base FCF/gap.
- **False SOLVED:** Yes.
- **Remediation:** remove serialized-pass fallback from the trusted path.

### F-08 — P1 — Builder accepts OCF/capex component mismatch

- **File/function:** `analysis/evidence_context_builder.py:64-95`; model defense at `models/reverse_dcf.py:153-200`.
- **Reproduction:** same aggregate FCF, altered OCF/capex.
- **Observed:** builder `QUALIFIED`; model `DATA_ERROR`.
- **Expected:** builder should bind components.
- **False SOLVED:** Not in normal `run`; builder-only consumers are exposed.
- **Remediation:** component-level binding in builder.

### F-09 — P1 — Configuration version not represented

- **File/function:** `analysis/final_qualification.py:1265-1270` (`config_version` = currency); `analysis/valuation_input_identity.py` has no config-version field.
- **Reproduction:** static inspection.
- **Expected:** explicit model/config/contract version in identity.
- **False SOLVED:** Not independently reproduced without a config mutation.
- **Remediation:** add canonical config version.

### F-10 — P1 — Benchmark collector/report demotion

- **Files:** `benchmark/collector.py::_finalize_facts`, `benchmark/report.py::_final_status`.
- **Reproduction:** collector `UNQUALIFIED`; report `UNQUALIFIED` even with a live trusted result passed to collector.
- **Expected:** explicit diagnostic-only contract or in-process revalidation.
- **False SOLVED:** No; conservative.
- **Remediation:** do not serialize authority; revalidate in-process or document benchmark rows as diagnostic.

### F-11 — P1 — Copied/sealed proof API remains risky

- **File/function:** `analysis/final_qualification.py:249-306`, `verify_final_qualification_dict`; `_TRUST_KEY`/`_final_mac` importable.
- **Reproduction:** static/API inspection; HMAC is an integrity check, not a sandbox.
- **Expected:** verification API must not be presented as authorization.
- **False SOLVED:** No current caller; future misuse risk.
- **Remediation:** rename to diagnostic verification or require an in-process authority object.

### F-12 — P1 — Numerical gate trusts serialized eligibility checks

- **File/function:** `analysis/final_qualification.py:535-640`.
- **Reproduction:** static; a forged result can set all ten checks true.
- **Expected:** gate execution against actual normalized inputs.
- **False SOLVED:** P0 enabler through F-01/F-02.
- **Remediation:** recompute eligibility or seal the execution record.

### F-13 — P1/Production blocker — M1–M5 ingestion absent

- **File:** `analysis/evidence_context_builder.py:297`; Telegram/collector call sites.
- **Observed:** no production source for filings/accession/PIT dates/observations/mappings/snapshots.
- **Expected:** production qualification readiness requires genuine ingestion.
- **False SOLVED:** No; all production paths remain unqualified.
- **Status:** `PRODUCTION_QUALIFICATION_READINESS = BLOCKED`.

---

## N. Residual risks and limitations

- T27's green tests do not cover the public registration entry point, duck-typed trusted objects, ticker-with-same-CIK contexts, share-basis mismatch or accession forgery.
- The HMAC key and issuance helpers are importable; arbitrary in-process code is outside the HMAC threat model. This is a limitation, not a substitute for exact-type and registry checks.
- No production M1–M5 source exists; all real-stock qualification remains blocked.
- The frozen T03 golden is a status regression baseline, not proof that production ingestion works.
- The observed branch/HEAD differs from the task's stated T18 branch/SHA; this report evaluates the actual working tree containing T27.
- No source was modified; the mutation runs restored the exact SHA256.

---

## O. Authorization decision

**T27 VERDICT: REJECT — BLOCKERS FOUND.**

Mandatory failures:

- fake/copied result obtaining SOLVED — **reproduced**;
- duck-typed trusted object obtaining SOLVED — **reproduced**;
- cross-ticker/stale evidence context qualifying — **reproduced**;
- wrong share-count basis qualifying — **reproduced**;
- forged accession qualifying — **reproduced**;
- issuer-CIK mutation preserving authority — **reproduced**;
- serialized economic claim bypassing actual inputs — **reproduced**.

**M5 MUST NOT BEGIN.**

Remediation tasks must be narrowly scoped and separately authorized. This audit did not implement them.

> 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。
