# T47 — Targeted Production Readiness Blocker Closure (Role A)

**Status:** implementation complete; **Production Readiness: BLOCKED**.
**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
**Scope:** RA-2 (independent SEC fetch), RA-4 (production ingestion + production
attestation signer), T46 §6.1 (`IdentityError` mapping), T46 §6.2 (RA-7
documentation), RA-5 (record only). No M5 work. No commit / push / PR / merge /
deploy.

> A technically successful test run is **not** proof of trustworthy financial
> evidence. A SOLVED result must be supported by independently verified data,
> correct financial semantics and a complete qualification chain. None of the
> T47 changes make production mint a qualified SOLVED — the chain is still
> missing a production M3 mapping composer and a provisioned production signer.

---

## 1. Baseline and repository integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD (baseline) | `4f617bc848ddb6f7145b5c481961d43c5872fde1` (`fix: enforce signed SEC debt validation (T45 accepted)`) |
| Working tree (baseline) | clean |
| Governing upstream verdicts | T46 **ACCEPT** (T45); RA-6 closed. T47 does not reopen RA-6. |

Accepted controls inspected and preserved (not modified by T47):
T34–T40 annual history reconciliation; six annual drivers bound to evidence;
T41–T44 debt/cash source qualification + concept selection; T45 signed debt;
currency hard gate; CIK/filing/period/unit/dimensional identity; evidence digest
and post-context mutation detection; final qualification fail-closed; report /
dashboard / serialization propagation.

---

## 2. Original RA-2 and RA-4 definitions (quoted from the governing audits)

**RA-2 — MANDATORY M5 design constraint — SEC facts must be independently fetched**
(`T40_ROLE_B_INDEPENDENT_T39_ACCEPTANCE_REVIEW.md` §12):

> The annual reconciliation is effective only if the context's SEC facts come
> from SEC, not from the provider snapshot. I demonstrated that deriving the
> annual facts from the mutated provider data yields `SOLVED`. M5 ingestion must
> fetch from SEC (ticker→CIK→filing→fact) and must never populate the context's
> facts from the same provider object the forecast consumes.

`T42` §8 recorded: "**Not implemented** (correctly — M5 is out of scope). The gate
is only meaningful if the context facts are independently sourced."

**RA-4 — STANDING — production ingestion + production attestation signer**
(`T40` §12):

> No ticker→CIK→filing→fact orchestration and no production signer exist. This is
> unchanged and is the reason production cannot produce a qualified SOLVED.

`T42` §9 recorded the actual production trace:
`provider snapshot → model.calculate(qualification_context=None) →
UNAVAILABLE_NO_EVIDENCE → UNQUALIFIED`.

These are the exact requirements T47 works against — not their labels.

---

## 3. Exact remediation

### RA-2 — independent SEC evidence ingestion (implemented, verified portion)

New module `analysis/sec_evidence_ingestion.py`:
`ingest_sec_evidence(data, *, cutoff, client, cik=None, ticker=None,
cik_resolver=None, require_real_client=True)`.

Trace (each step independently demonstrated):

1. **Independence gate.** `require_real_client=True` refuses any client that is
   not a real `data.sec_edgar_client.SecEdgarClient` (`SOURCE_NOT_INDEPENDENT`),
   so a duck-typed/fake client cannot masquerade as an independent source.
2. **Issuer identity.** CIK is resolved from `data.cik` (or an injected
   `cik_resolver`); a caller CIK that conflicts with the data is refused
   (`CIK_MISMATCH`), a missing CIK is `CIK_UNRESOLVED`.
3. **Independent fetch.** `client.fetch_companyfacts(cik)` obtains the
   `companyfacts` payload directly from `data.sec.gov`; a non-OK outcome is
   `SEC_FETCH_FAILED`; the payload SHA-256 and source id are preserved.
4. **Filing-dated extraction.** `data.filing_facts.extract_facts(...,
   expected_cik=cik)` yields `FilingFactObservation`s; the payload CIK must match.
5. **Concept→metric selection.** `analysis.metric_reconciliation.concept_metric`
   (the single concept table) maps each fact; only annual-duration facts
   (`10-K`/`20-F`, 300–400 days) are kept; the latest annual fact per metric is
   selected; **ambiguous periods (two distinct values for one metric/period) are
   excluded**, not silently chosen.
6. **Reconciliation (annual history).** `reconcile_annual_history_for_context`
   compares the provider's annual history — revenue, operating income, D&A,
   income tax, capex, change-in-NWC — against the SEC annual facts, period-matched
   via `select_annual_observation`. Any non-OK report or reconciler exception is
   `RECONCILIATION_REFUSED`. The TTM material and balance-sheet reconcilers are
   anchored to the **TTM** period; feeding them annual facts would be a period
   mismatch by construction, so they are **not** run here — they remain in
   `build_qualification_context`, which has TTM facts (TTM/balance-sheet SEC
   extraction is a documented follow-up, see §11). This still covers every R-1
   metric (all six are annual drivers): a provider annual operating income that is
   really pretax diverges from the SEC `OperatingIncomeLoss` fact and is refused.

The provider snapshot is **only the thing being checked**; it never enters the
evidence. The result carries `observations`, `annual_observations`,
`reconciliation`, `payload_sha256`, `source_id`, `independent=True`, and a
terminal status. Because binding these observations into a
`ValuationEvidenceContext` still needs a production **M3 concept composer** and a
provisioned **production signer**, a fully reconciled result is
`EVIDENCE_READY_UNQUALIFIED` and `qualified is False` — never `QUALIFIED`.

**Live proof (real SEC, read-only):** `SecEdgarClient(contact_email=…)` fetched
Apple `companyfacts` (HTTP 200, sha256 `f085735b…`), extracted **25,598** facts,
and selected FY2026 10-K annual facts (revenue 478,834M; operating income
158,063M; D&A 8,700M; tax 27,062M; capex 9,041M). Ambiguous legacy periods were
correctly excluded. This proves the fetch/extract/select path is operational; it
is **not** a qualified fact (no M3 composer, no signer).

### RA-4 — production signer (capability implemented; **not operational**)

New module `analysis/production_signer.py`:

* `production_signer_info()` → `AVAILABLE` / `UNAVAILABLE_NO_KEY` /
  `UNAVAILABLE_INVALID_KEY`. A production RSA private key is loaded **only** from
  `UVE_EVIDENCE_SIGNING_KEY` + `UVE_EVIDENCE_SIGNING_MODULUS`; it is never
  hard-coded and never read from `tests/support`.
* `sign_context(context)` raises `SignerUnavailable` when no usable key is
  provisioned; it refuses when its modulus is not the verifier's trust anchor.
* The verifier (`analysis.evidence_context_builder._trusted_public_key`) now
  trusts a provisioned production public key (`UVE_ATTESTATION_PUBLIC_MODULUS`)
  when present, and in production-only mode (`UVE_REQUIRE_PRODUCTION_SIGNER=1`)
  with no production key configured it trusts **nothing** — the isolated test key
  can never qualify production evidence.

**Operational status: `UNAVAILABLE_NO_KEY`.** No production key pair is
provisioned in this environment, and no KMS/HSM exists. The mechanism is proven
with an ephemeral test key pair (see tests), which is explicitly **not**
operational provisioning.

---

## 4. Source files and functions changed

| File | Change |
|---|---|
| `analysis/sec_evidence_ingestion.py` | **new** — `ingest_sec_evidence`, `_select_annual`, `_reconciliation_context`, `SecIngestionResult`, `SecIngestionStatus` |
| `analysis/production_signer.py` | **new** — `production_signer_info/status/available`, `sign_context`, `verifier_trust_anchor`, `require_production_signer`, `SignerUnavailable` |
| `analysis/evidence_context_builder.py` | `_trusted_public_key()` added; `ProvenanceAttestation.verify` uses it (trust-anchor override + production-mode isolation) |
| `tests/test_t47_production_signer.py` | **new** — 10 tests |
| `tests/test_t47_sec_evidence_ingestion.py` | **new** — 12 tests |
| `tests/test_t47_identity_error.py` | **new** — 3 tests |
| `docs/audit/T47_PRODUCTION_READINESS_TRIAL/run_t47.py` + `t47_trial.json` | **new** — frozen-trial regression harness + output |

Pre-existing (HEAD) lint debt in `analysis/evidence_context_builder.py`
(`F401`×3, `F811`, `F402`, `F822` for an undefined `__all__` entry) is **not**
introduced by T47 and was left untouched (out of scope). New/changed T47 files
pass `ruff --select E4,E7,E9,F`.

---

## 5. M1–M4 operational status

| Layer | Module | Status |
|---|---|---|
| M1 authentication | `data/sec_edgar_client.py`, `data/filing_facts.py::extract_facts` | **Operational** (live-proven) |
| M2 restatement/eligibility | `data/filing_facts.py::check_eligibility` | Operational |
| M3 concept authorization | `data/sec_concept_resolver.py::resolve_concept`, `ALLOWED_SEC_CONCEPTS`/`concept_metric` | Concept→metric table operational; **production `MappingDecision` composer NOT wired** (tests construct mappings) |
| M4 temporal cutoff | `data/pit_cutoff_resolver.py` | Operational |
| Orchestration (fetch→extract→select→reconcile annual) | `analysis/sec_evidence_ingestion.py` | **Implemented + tested (T47)** |
| TTM material + balance-sheet SEC extraction/reconciliation | — | **Deferred (follow-up)**: TTM/instant-fact extraction not built; those reconcilers stay in `build_qualification_context` |
| Binding to a qualified context | `analysis/valuation_qualification.py`, `analysis/evidence_context_builder.py` | Present, but needs a production M3 composer + provisioned signer |

---

## 6. Production signer operational status

**Not operational.** Only the isolated test key exists; no production key pair is
provisioned and no KMS/HSM is available. `production_signer_status()` returns
`UNAVAILABLE_NO_KEY`. The mechanism and isolation are tested; provisioning is an
explicit, documented blocker (see §11).

---

## 7. IdentityError handling (T46 §6.1)

Verified controlled end-to-end; **no production code change was required**:

* `analysis/final_qualification.py::_finalize_result` wraps
  `build_valuation_input_identity` in `except Exception` → no identity, result is
  not SOLVED; `evaluate_final_qualification` catches `IdentityError` →
  `MATERIAL_INPUT_UNREPRESENTABLE` → `DATA_ERROR`; `validate_current_result_qualification`
  catches it → demotes.
* `models/base.py` wraps `_finalize_result` in `except Exception` → `DATA_ERROR`.
* The bot entry point has a top-level `except Exception` (defense in depth).

`tests/test_t47_identity_error.py` forces an `IdentityError` in the model path
and in revalidation and asserts **no exception escapes** and the result is never
`SOLVED`. Identity failures are never converted to warnings/approximate/SOLVED.

---

## 8. RA-7 limitation (preserved)

Unknown debt concepts that are **jointly omitted** by both the provider and the
SEC selection cannot always be detected (T45 RA-7). T47 preserves that documented
limitation. Adding a new debt concept/alias to an accepted representation
requires explicit semantic review; T47 introduces **no** speculative aliases and
no speculative complexity to "solve" a LOW limitation without evidence of a
false-SOLVED path.

---

## 9. Tests added and exact results

| Command | Result |
|---|---|
| `pytest tests/test_t47_production_signer.py` | **10 passed** |
| `pytest tests/test_t47_sec_evidence_ingestion.py` | **14 passed** |
| `pytest tests/test_t47_identity_error.py` | **3 passed** |
| `pytest tests/test_t33_complete_evidence_binding.py` | **25 passed** (no verifier regression) |
| Consolidated evidence/qualification batch (T33, T37×2, T41, T43, T18-a04, T47×3) | **201 passed** |
| `pytest tests/test_t37_depreciation_fallback.py test_t37_fcf_sbc_disclosure.py test_t37_refusal_taxonomy.py test_t39_annual_evidence_binding.py` | **61 passed** |

The ingestion tests exercise the **real** `SecEdgarClient` with an injected
offline HTTP transport and the real `extract_facts`/`concept_metric` path. They
cover: non-SEC client refused; CIK unresolved/mismatch; fetch failure; no annual
facts; incomplete material facts; **pretax income cannot masquerade as operating
income**; latest-annual selection; provider mutation does not change evidence;
reconciliation refusal; reconciler exception → refusal; positive path is
`EVIDENCE_READY_UNQUALIFIED` and `qualified is False`; and a **real**
`reconcile_annual_history_for_context` run on independently extracted facts —
aligned provider reconciles, while a provider operating income that is really
pretax (50B vs SEC 30B) is `RECONCILIATION_REFUSED`.

The signer tests cover: no key → unavailable + `sign_context` raises; malformed /
too-small / mismatched-modulus / missing-anchor → invalid; provisioned key signs a
verifiable context; **production-mode rejects the test-signed context**;
caller observations without a signature never qualify.

---

## 10. Regression results

**Frozen 50-stock trial** (snapshot `20261212`, cutoff `2026-12-12T23:59:59Z`,
same price basis / financial source policy / model config / routing):

| Metric | T47 | T45 baseline |
|---|---|---|
| Solved | 19 | 19 |
| FCF Reconciliation Uncertainty | 9 | 9 |
| No Solution In Range | 9 | 9 |
| None (routed out) | 9 | 9 |
| Negative Base FCF | 3 | 3 |
| Historical Input Unverified | 1 | 1 |
| Errors | 0 | 0 |
| Final qualified | **0** | **0** |
| **Status diffs vs T45** | **0** | — |

Evidence-context availability: **0/50** (production still builds no context).
Actual production evidence coverage: **0/50** (no production signer). The trial
does **not** prove production qualification; it only confirms regression
consistency.

**Full suite:** `pytest tests/ -q` → **34 failed / 4672 passed / 26 skipped**
(528.58 s). The 34 failures are **exactly** the pre-existing RA-5 set recorded in
T42 §10 — `test_t02_reverse_correctness` (7), `test_non_finite_chain` (15),
`test_false_solved_prevention` (3), `test_share_class_basis_gate` (2),
`test_t05_market_regime` (2), `test_t06_extreme_inputs` (1), `test_t10_mutation`
(1), `test_t11_regression` (1), `test_mutation_guards` (1),
`test_reporting_integrity_repair` (1). None are T47 files; the +27 passed over the
T45 baseline (4645 → 4672) are the T47 tests. RA-5 remains out of scope.

---

## 11. Remaining blockers

1. **Production M3 concept composer (RA-2 remainder).** Converting independently
   fetched `FilingFactObservation`s into `MappingDecision`s (and thus a
   `ValuationEvidenceContext`) is not wired. The tests build mappings by hand;
   production needs a reviewed composer that uses `resolve_concept` semantics.
2. **TTM + balance-sheet SEC extraction/reconciliation (follow-up).** The T47
   ingestion reconciles the **annual** history (all six R-1 drivers). TTM material
   reconciliation and the debt/cash balance-sheet gate are anchored to the TTM
   snapshot period; they stay in `build_qualification_context` and require TTM /
   instant-fact SEC extraction, which is not built. Until then, the balance-sheet
   debt/cash gate is exercised only by the T45 test suite, not by production
   ingestion.
3. **Production signer provisioning (RA-4 remainder).** A real RSA key pair must
   be provisioned (`UVE_EVIDENCE_SIGNING_KEY`/`UVE_EVIDENCE_SIGNING_MODULUS`) and
   its public half configured on the verifier (`UVE_ATTESTATION_PUBLIC_MODULUS`),
   with rotation and secure storage (KMS/HSM). Until then `production_signer_status()`
   is `UNAVAILABLE_NO_KEY`.
4. **Production wiring.** `telegram_bot`/`benchmark/collector` must call
   `ingest_sec_evidence` + the M3 composer + the signer + `build_qualification_context`
   on the real path. Not done (would require (1) and (3) and a network-dependent
   production path).
5. **RA-5 (separate maintenance).** 34 pre-existing T37/T39 stale status-string
   assertions remain red; out of scope, not modified.

---

## 12. Production Readiness verdict

**BLOCKED.**

RA-2's independent fetch/extract/select/reconcile is implemented and verified
(live SEC proof). RA-4's signer **capability** and production-mode isolation are
implemented and tested. But **no production M3 composer is wired and no
production key is provisioned**, so the production path still returns
`UNAVAILABLE_NO_EVIDENCE → UNQUALIFIED` and cannot mint a qualified SOLVED. No
existing gate was weakened; no threshold was relaxed; no fallback value was
introduced. M5 must not start.
