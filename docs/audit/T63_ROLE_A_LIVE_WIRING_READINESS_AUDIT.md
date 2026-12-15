# T63 — ROLE A: LIVE VALUATION WIRING READINESS AUDIT (READ-ONLY)

**Role:** Role A. **Read-only audit** — no production source, test, solver, qualification,
signer, or Telegram code changed. Only this report + `T63_PROGRESS.md` created.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

**Final status:** T61 ACCEPTED · T62 ACCEPTED · **T63 = read-only readiness audit** ·
Live wiring **NOT AUTHORIZED** · Production Readiness **BLOCKED** · Production signer
**NOT PROVISIONED** · TTM/BS ingestion **INCOMPLETE** · M5 **PROHIBITED**.

---

## Part A — Repository integrity

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `b24cca3bce0e289d1ad8f1b0fd9e042d94f4b4c4` |
| Shallow clone | `true` |
| Working tree | **clean** (`git status --short` → 0 entries) |
| Existing reports | `docs/audit/T60_*`, `T61_*`, `T62_ROLE_B_…`, `T62_PROGRESS.md` (not overwritten) |

> Note: the T62 report recorded HEAD `4f617bc`; current HEAD is `b24cca3` (the T62
> docs commit). The two audited module hashes still match T62 → **no production change
> since T62 acceptance.**

Baseline hashes (sha256, captured this audit):

| Module | sha256 |
|---|---|
| `analysis/sec_evidence_ingestion.py` | `6905e0079b82cf83749aaee887da44d91fa1936682046a4227f71410a1caef90` |
| `analysis/sec_concept_mapping_composer.py` | `b7a82d9d8053c86a881a15f21c631569894c34b39f062a70d38d8f02d85e6f9f` |
| `analysis/evidence_context_builder.py` | `29f688803c55aee6cfd9ac8763c71e863e8b117f71a915701da71322cd876b42` |
| `analysis/final_qualification.py` | `bab0b1fbc299d4e8318b0bcf48f3049cdfef5204fe2f0ec1cb00e5eca4f16e2f` |
| `analysis/historical_evidence_snapshot.py` | `ffc5e66359b7f8c274f9d3742e2b44cc970d641954b779dfef6186ff149d18d5` |
| `analysis/price_basis_qualification.py` | `1570f3e3bb52ad363d396951c30894ca1a808ebe391a04293c0f1485f04cba98` |
| `analysis/production_signer.py` | `4d3fc425765b6e25cabf27d8c65783609a71e3ec99e80f92b8babc48fc22ea2f` |
| `analysis/valuation_qualification.py` | `598730d42875f996f29398efecd36271c9ef135e99621680abd37229ac9e744e` |
| `models/base.py` | `7e5cc9f98871ec4bd4d67d61126811609495a3ebd21ec2adfe0b5fcbc5eb086d` |
| `models/dcf.py` | `f0c0e195ddc533b309f15a76e7c6c18d6c95ecc8b1c924f6747c082e5afaa91b` |
| `models/reverse_dcf.py` | `91af2292ab1ae2d6f7dace372f1e31ce3fcf64c3139f1ecb454fda311675379a` |
| `models/solved_eligibility.py` | `626f07763b133bc88811b83cc3681a08de5f1f667e4e86d2b9bffe7ee874e0ee` |

---

## Part B — Actual valuation execution call graph

Traced from the real Telegram handlers through the live pipeline (not helpers/tests).

| # | Stage | Module::function (line) | In/Out | In production? | Bypass qualification? | Provider/SEC |
|---|---|---|---|---|---|---|
| 1 | User request | `telegram_bot/telegram_bot.py::val_cmd` (L380) / `val_fast_cmd` (L398) | Update → report text | **Yes** | n/a | n/a |
| 2 | Ticker resolve | `ValuationPipeline.run` `ticker.strip().upper()` (L116) | str → str | **Yes** | n/a | n/a |
| 3 | Market+snapshot | `YahooFinanceProvider().get_financial_data(ticker)` (L123) | ticker → `FinancialData` | **Yes** | n/a | **Provider** (`.cache/yahoo_finance`, 4h TTL) |
| 4 | Historical financials | same `FinancialData` (annual/cashflow/balance history) | — | **Yes** | n/a | **Provider only** |
| 5 | Valuation inputs | `FinancialNormalizer.normalize_all` (L140); `DataValidator.validate` (L141) | data → data | **Yes** | n/a | **Provider only** |
| 6 | Reverse-DCF solve | `ModelRouter().run_all(..., qualification_context=None, qualified_snapshot=None)` (L173) → `models/base.py::run` → `ReverseDCFModel.calculate` | data → `ValuationResult` | **Yes** | **Solver: YES** (context None ⇒ T18-A04 gate skipped, L579) | **Provider only** |
| 7 | Qualification context | `build_qualification_context(data, ticker, cutoff)` (L166) — **no** observations/mappings/context/snapshot | data → `UNAVAILABLE_NO_EVIDENCE` | **Yes** | — | **SEC: NONE** |
| 8 | Final decision | `models/base.py::run` → `_finalize_result` → `evaluate_final_qualification` (L2581); revalidated by `validate_current_result_qualification` | result → `final_status` | **Yes** | **Demotes** (never SOLVED w/o trusted+evidence, L~1225) | **SEC: NONE** |
| 9 | Report/dashboard | `ValuationReportBuilder.build_report` (L268); ReverseDCF revalidated (dashboard L1280) | → text | **Yes** | **Demotes** (label “未资格化诊断值”) | **SEC: NONE** |
| 10 | Cache/serialize | **No persistent valuation-result cache**; only market-data disk cache; report returned as Telegram text | — | **Yes** | n/a | Provider cache only |

**Conclusion:** the entire live path is **provider-only**. `ingest_sec_evidence` is
**not called** anywhere in production (`grep` finds zero non-test callers). The
pipeline deliberately passes `qualification_context=None`, so the Reverse-DCF evidence
gate is skipped at solve time; the authoritative `final_status` is nevertheless demoted
to UNQUALIFIED downstream (Part G).

---

## Part C — Actual SEC ingestion call graph and integration point

`analysis/sec_evidence_ingestion.py::ingest_sec_evidence` (L243), verified against T62:

1. `production_signer_status()` → `signer_status` (currently `UNAVAILABLE_NO_KEY`).
2. `_normalise_cutoff(cutoff)` (L230) → `CUTOFF_INVALID` if `None`/naive/non-datetime.
3. `client is None` → constructs `SecEdgarClient()` (L292, production UA, real transport)
   → `independent=True`; construction failure → `SOURCE_NOT_INDEPENDENT`.
4. `client is not None` → `isinstance(SecEdgarClient)` else `SOURCE_NOT_INDEPENDENT`
   (when `require_real_client=True`); **always `independent=False`** (caller/test seam).
5. Resolve/validate CIK; `client.fetch_companyfacts(cik)` (actual response: json/sha256).
6. `extract_facts(payload, expected_cik=…)` (M2, CIK-checked).
7. Cutoff/availability gate (L333–357) — drop facts with `availability > cutoff`.
8. `compose_metric_observations(...)` (M3 composer, L423).
9. `reconcile_annual_history_for_context(...)` (annual reconciliation).
10. `debt_selection_ok is False` → `DEBT_SELECTION_REFUSED` → `RECONCILIATION_REFUSED`.
11. `SecIngestionResult(EVIDENCE_READY_UNQUALIFIED, …)` (L508) with `independent=independent`;
    `qualified` is a property that **always returns `False`** (L120).

**Integration point (where the result must eventually enter):** the pipeline’s current
`build_qualification_context(...)` call site (`telegram_bot/telegram_bot.py` L164–171).
That call currently passes **no** evidence, so the builder returns `UNAVAILABLE_NO_EVIDENCE`
and `_evidence.context`/`_evidence.snapshot` are `None`.

**Calling `ingest_sec_evidence` is NOT sufficient.** `build_qualification_context` builds a
context only from `observations` **and** `mappings` (both required; L1613–1628):
`ValuationEvidenceContext(cutoff, facts=dict(observations), mappings=dict(mappings), …)`.
`SecIngestionResult` exposes `observations` (concept→`FilingFactObservation`) and
`annual_observations` (metric→tuple) but **no `mappings` dict**. So the wiring must also
supply the M2/M3 concept→metric mappings (from the composer’s `ComposedObservation`
decisions) before the builder can construct a context — and even then the context is only
*qualified* after the production signer signs it (Part F).

---

## Part D — Mandatory downstream gates (definition + LOW-2 assessment)

A SEC ingestion output may influence a production qualification decision **only** when
all of the following are independently satisfied (none is implied by another):

1. **Source independence** — `independent=True` (only the `client=None` construction path).
2. **Successful M3 mapping** — `composition_refusals` empty for all material drivers.
3. **Annual reconciliation success** — `reconciliation["annual"]["ok"] is True`.
4. **Evidence completeness** — every material driver + TTM + balance-sheet present (Part E).
5. **Evidence-context identity** — context bound to the target CIK/ticker/share-basis.
6. **Evidence-context cutoff** — context cutoff == the valuation cutoff (T61 tz-aware).
7. **Currency consistency** — no `currency_mismatch` / `FX_CONVERSION_UNSUPPORTED`.
8. **Ticker and CIK consistency** — payload CIK == target CIK.
9. **Filing/fiscal-period consistency** — annual 10-K/20-F 300–400 d; latest period.
10. **Qualification authority** — a process-local `TrustedQualification` issued by the
    model-execution finalizer.
11. **Production signer** — provisioned and verified (`AVAILABLE`, not `UNAVAILABLE_NO_KEY`).
12. **Final report revalidation** — `validate_current_result_qualification` confirms the
    executed identity still matches the current inputs.

**LOW-2 (`reconciled=True` for a caller-supplied client):** `SecIngestionResult.reconciled`
is `status is EVIDENCE_READY_UNQUALIFIED`, **independent of `independent`**. A caller/test
client can therefore be `reconciled=True, independent=False`. **Current downstream
consumers:** a repository-wide search shows `.reconciled` is read **only by a test**
(`tests/test_t59_m3_sec_ingestion_integration.py:376`); **no production consumer** treats
`reconciled` as independence or qualification. → **No current defect; future-wiring note.**
The next wiring must gate on `independent` **and** `qualified`, never on `reconciled`.

---

## Part E — Ingestion coverage assessment

| Item | Classification |
|---|---|
| SEC annual income/cash-flow drivers (6) | **Implemented & independently verified** (T47/T59/T61; T62) |
| TTM income & cash-flow SEC extraction | **Not implemented** (module docstring L28–32: documented follow-up) |
| Balance-sheet (instant) SEC extraction | **Not implemented** (`extract_facts` is duration/annual-focused) |
| Debt & cash reconciliation | **Partially** — annual debt components validated in ingestion (`debt_selection_ok`); **not connected** to live; cash/BS not reconciled live |
| Finance lease treatment | **Not implemented** (no lease concept extracted) |
| EV→equity bridge consuming SEC evidence | **Not connected** (models consume provider data; evidence gate only in ReverseDCF *when a context is present*) |
| Market cap / share-count identity | **Implemented** (`apply_share_basis_gate`, `apply_price_basis_gate`) — provider-based |
| Currency consistency | **Partially** (`currency_mismatch` gate; `FX_CONVERSION_UNSUPPORTED` in builder) |
| Historical restatements / amended filings | **Implemented in `filing_facts`** (amended = new observation) — not exercised live |
| Filing availability / valuation cutoff | **Implemented** (T59 cutoff gate; T61 mandatory tz-aware) |

---

## Part F — Production signer and qualification dependency

- **Signer capability** exists (`analysis/production_signer.py`) but requires an
  env-provisioned RSA key (`UVE_EVIDENCE_SIGNING_KEY` / `UVE_EVIDENCE_SIGNING_MODULUS`);
  it never hard-codes a key and never falls back to the test key. Runtime probe:
  `production_signer_status()` → **`UNAVAILABLE_NO_KEY`**.
- The **verifier** (RSA public key) lives in `analysis/evidence_context_builder.py`; the
  **only private key** lives in isolated test support (`tests/support/t33_provenance.py`),
  which is **not** in the production import graph.
- **What must be signed:** the evidence context (facts/observations + mappings + ticker +
  share basis + cutoff + digests), bound to the valuation inputs.
- **Why a missing signer prevents SOLVED:** `evaluate_final_qualification` authorises
  `SOLVED` **only** via a process-local `TrustedQualification` whose evidence gate passed
  (`analysis/final_qualification.py` L~1204 + L~1225: `if final == SOLVED and not trusted_valid:
  final = UNQUALIFIED`). Without a provisioned signer, no *qualified* context can be minted,
  so the evidence gate fails and `final_status` is never `SOLVED`. **This is the correct
  fail-closed posture**, not a defect.

---

## Part G — False-SOLVED and bypass audit

| ID | Finding | Severity | Evidence / reproduction |
|---|---|---|---|
| G-1 | Solver `status` can be `SOLVED` with no evidence gate (context None) | **LOW (mitigated)** | `/val` → ReverseDCF `SolverStatus.SOLVED`; `final_status` demoted to `UNQUALIFIED`; report prints “未资格化诊断值，非估值结论” (dashboard L~1286) |
| G-2 | `reconciled=True` for a caller client (LOW-2) | **LOW (future)** | No production consumer of `.reconciled`; only a test reads it |
| G-3 | Provider snapshot promoted to independent evidence | **LOW (mitigated)** | T61: caller client → `independent=False`; provider replay = reconciliation input only |
| G-4 | Missing SEC evidence treated as zero / silently omitted | **Not found** | Builder → `UNAVAILABLE_NO_EVIDENCE`; ReverseDCF runs on provider data (not zero); annual-only explicitly documented |
| G-5 | Stale cached `SOLVED` survives changed evidence/cutoff | **Not found** | No persistent result cache; `validate_current_result_qualification` rebuilds current identity and `_demote_serialized_result` refuses stale `final_status=="SOLVED"` |
| G-6 | Dashboard/report displays stale qualification | **LOW (mitigated)** | Dashboard revalidates at render (L1280) and labels unqualified |
| G-7 | A caller can bypass the final qualification decision | **MEDIUM (design gap for wiring)** | `ValuationPipeline.run` builds/returns the report **without** checking `final_status`; safety relies on downstream revalidation (models finalizer + dashboard/expectation). A *new* caller reading `result.status` directly could mislabel SOLVED. **Must be addressed before live wiring: gate on `final_status`/`independent`, never `result.status`. |
| G-8 | Missing TTM/BS coverage silently read as complete evidence | **Not found** | Builder returns `UNAVAILABLE_NO_EVIDENCE`; ingestion reconciles **annual only** and `qualified` is `False` |

No artificial findings were created. No HIGH/CRITICAL false-SOLVED path was found; the
system’s final-qualification layer already refuses SOLVED without trusted, signed, complete
evidence.

---

## Part H — Proposed next implementation milestones (narrowly scoped, not implemented)

**M-A (SEC evidence bridge — the immediate next step).**
1. Entry point to modify: `telegram_bot/telegram_bot.py::ValuationPipeline.run` (L164–171).
2. Placement: after `valuation_cutoff = live_valuation_cutoff()` (L157), call
   `ingest_sec_evidence(data, cutoff=valuation_cutoff, cik=data.cik, ticker=ticker)`
   (no `client=` → production construction; `client=None`).
3. Cutoff source: the **single** `valuation_cutoff` (tz-aware UTC; Part B L157).
4. Identity checks: require `result.independent is True`, payload CIK == target CIK,
   `result.reconciliation["annual"]["ok"] is True`, `composition_refusals` empty.
5. Downstream status checks: gate on `independent` **and** (eventually) `qualified`; never
   on `reconciled` alone.
6. Failure behavior: on any refusal → keep `build_qualification_context` at
   `UNAVAILABLE_NO_EVIDENCE` (today’s behaviour); never fabricate a context.
7. Incomplete TTM/BS: keep `UNQUALIFIED` (do **not** claim completeness).
8. Missing signer: `qualified` stays `False`; `final_status` never SOLVED.
9. Provider-only fallback: `independent=False`; reconciliation input only.
10. Report/cache revalidation: keep `validate_current_result_qualification` at render.
11. New integration tests: see Part I.
12. Regression: T33/T37/T39/T41/T43/T47/T49/T51/T55/T57/T59/T61 suites + full suite.

**Required pre-condition (must precede M-A):** extend the ingestion output to expose the
`observations` **and** `mappings` that `build_qualification_context` requires (Part C). Without
this bridge, calling `ingest_sec_evidence` cannot produce a context.

**M-B (TTM/BS SEC extraction)** — separate milestone; do not combine with M-A.
**M-C (production signer provisioning + verifier publication)** — operational, separate.
**M-D (live wiring authorization + M5)** — only after M-A..M-C and an independent review.

---

## Part I — Required test inventory (do not add in T63)

**Existing protections:** `test_t27_trusted_qualification`, `test_t29_final_qualification_architecture`,
`test_t31_false_solved_remediation`, `test_t33_complete_evidence_binding`,
`test_t37_*` (5), `test_t39_annual_evidence_binding`, `test_t41_debt_cash_source_qualification`,
`test_t43_debt_concept_overlap`, `test_t47_*` (3), `test_t49_*`, `test_t51_*`,
`test_t55_sec_concept_mapping_composer`, `test_t57_sec_debt_component_validation`,
`test_t59_m3_sec_ingestion_integration`, `test_t61_sec_provenance_boundary`, `tests/audit/*`.

**Missing integration tests (to add with M-A):**
- `ValuationPipeline.run` constructs the real client and calls `ingest_sec_evidence` with the live cutoff.
- Caller-supplied client is refused (no `client=` in production).
- M3 composer executes on the live path (composition_refusals surfaced).
- SEC/provider annual reconciliation feeds the builder.
- CIK/ticker mismatch, currency mismatch, cutoff mismatch refused.
- Incomplete annual evidence / missing TTM / missing BS → `UNQUALIFIED`.
- Negative debt / debt-family overlap → `RECONCILIATION_REFUSED`.
- Missing production signer → `qualified=False`, `final_status != SOLVED`.
- Provider-only fallback → `independent=False`.
- Solver `SOLVED` but `final_status == UNQUALIFIED` (no false display).
- Cache/report revalidation + stale evidence context demotion.
- Final `final_status` propagates to Telegram/report output.

> **No test currently imports both `ValuationPipeline` and `ingest_sec_evidence`** — the
> live-wiring integration surface is entirely untested (expected: not wired).

---

## Part J — Work explicitly NOT performed

- No production source, test, solver, qualification, signer, or Telegram code changed.
- No live wiring implemented; `ingest_sec_evidence` still has **no production caller**.
- No TTM/BS extraction, no signer provisioning, no key generation, no M5.
- No commit / push / merge / PR / deploy.
- No historical audit evidence deleted or rewritten.

---

## Completion criteria & final status

The actual production valuation path is traced end-to-end (Part B); the SEC ingestion
integration point and its exact (non-trivial) bridge are identified (Part C); the next
implementation scope is unambiguous (Part H).

- **T61: Role B ACCEPTED.**
- **T62: Role B ACCEPTED.**
- **T63: read-only readiness audit (this document).**
- **Live wiring: NOT AUTHORIZED.**
- **Production Readiness: BLOCKED.**
- **Production signer: NOT PROVISIONED (`UNAVAILABLE_NO_KEY`).**
- **TTM/BS ingestion: INCOMPLETE.**
- **M5: PROHIBITED.**

No self-certification of Production Readiness is made.

---

**Report SHA256 (of the body above):** `73429e3b65ee070dc66ab5f6bab460611853b22ee9f6e4413b2eba923965f1a1`
