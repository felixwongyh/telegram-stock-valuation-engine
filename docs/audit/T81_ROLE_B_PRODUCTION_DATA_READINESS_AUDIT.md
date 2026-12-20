# T81 — Role B: Read-Only Production Data Readiness Audit

**Role:** Independent Reviewer (Role B). Read-only. No production/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** (matches expected). T76/T78/T80 uncommitted, preserved.
- **T76/T78 source+test hashes unchanged**: `historical_evidence_snapshot.py` `40fd7df0…`, `evidence_context_builder.py` `b1cdfa67…`, `models/reverse_dcf.py` `12da38e4…`, `final_qualification.py` `62991e6d…`, `test_t78…` `68fefd14…`.
- **T80 = test cache isolation only** (production source untouched by T80): new `tests/_isolated_cache.py` (65), `tests/audit/conftest.py` (25), `tests/stress/conftest.py` (18), `tests/test_t80_cache_isolation.py` (111); modified `tests/audit/test_t16_ki_audit.py`, `test_t16_mutation_audit.py`, `test_t17_universe_vintage.py`, `tests/stress/test_t03_data_integrity.py`, `tests/test_provenance_four_tickers.py`, `tests/test_status_matrix.py`. These are test-only.
- Production `.py` changes are **only** T76/T78 (`evidence_context_builder`, `historical_evidence_snapshot`, `reverse_dcf`, `final_qualification`). No T80 production change. No commit/push/merge/PR/deploy.

## 2. Production call graph (traced from code, not tests)

| Edge | Caller (production) | Status |
|---|---|---|
| Market data → `MarketData` | `data/providers.py` | **live** |
| SEC EDGAR → `extract_facts` | `analysis/sec_evidence_ingestion.py:493` | **test-only** (no production caller) |
| SEC fact selection (M2) / M3 composer / annual reconciliation / SEC bridge / `compose_snapshot` | `analysis/sec_evidence_ingestion.py`, `sec_concept_mapping_composer.py`, `sec_evidence_bridge.py`, `historical_evidence_snapshot.py` | **test-only** |
| Evidence Context Builder | `telegram_bot/telegram_bot.py:166`, `final_qualification.py:1449`, `benchmark/collector.py:342` | **live**, but **no SEC evidence supplied** |
| Reverse DCF solver | `models/router.py:79` → `ReverseDCFModel.run`; `analysis/expectation.py:134` | **live** |
| Final Qualification | `models/base.py:2573-2600` (`_begin_result_execution`→`_finalize_result(_execution_token)`) | **live**, controlled |
| Report / dashboard | `reporting/dashboard.py`, `benchmark/report.py` (consume `final_status`) | **live** |

**Key fact:** the SEC ingestion → M2 → M3 → reconciliation → bridge → `compose_snapshot` chain is imported **only by tests** and `sec_evidence_bridge.py` (self). No production entry point (`/val`, benchmark, expectation) supplies `observations`/`mappings`/`qualified_snapshot`. `telegram_bot` comment: "This entry point has no SEC evidence source yet, so the builder returns an explicit unqualified result." `benchmark/collector.py` accepts `qualification_context`/`qualified_snapshot` as **parameters** (default `None`) and builds none itself. Therefore **every production path reaches the final qualification with no SEC evidence → unqualified**.

## 3. MarketData identity status

- `MarketData` (`data/models.py:86`) has **no** declared `security_identifier` field; `data/providers.py` **never** sets it. Production reads it via `getattr(..., None)` (`evidence_context_builder.py:1370-1371,1750`, `valuation_input_identity.py:215`) → **always `None`**.
- Ticker (`data.ticker`) is the operational identity; T76 binds it into the snapshot MAC/fingerprint and validates it against the independent target at consumption.
- **Cross-security (same CIK):** blocked **only** when a `qualified_snapshot` is supplied (T76 `SNAPSHOT_SECURITY_MISMATCH`). Since no production path supplies a snapshot, the cross-qualify path is **not reachable** in production.
- **Missing identity:** blocks the evidence-ingestion branch (`SECURITY_IDENTITY_UNVERIFIABLE`) — but that branch is not reached in production.
- No guessed mappings introduced.

## 4. Metric-by-metric TTM / balance-sheet readiness

SEC composer (`analysis/sec_concept_mapping_composer.py`) + `CanonicalMetric` (`analysis/metric_reconciliation.py:40`). Ingestion is **annual-only** (`_ANNUAL_FORM_PREFIXES=("10-K","20-F")`, `_MIN/MAX_ANNUAL_DAYS=300/400`); the module docstring states **"TTM/balance-sheet SEC extraction is a documented follow-up."**

| Metric | SEC concept(s) | Period | Annual | Quarterly | TTM | Notes |
|---|---|---|---|---|---|---|
| Revenue | `Revenues`, `RevenueFromContract...` | duration | ✅ | ❌ | ❌ | annual only |
| Operating income | `OperatingIncomeLoss` | duration | ✅ | ❌ | ❌ | banks often absent (U-1) |
| D&A | `Depreciation*` | duration | ✅ | ❌ | ❌ | annual only |
| CapEx | `PaymentsToAcquirePropertyPlantAndEquipment` | duration | ✅ | ❌ | ❌ | annual only |
| Change in NWC | `IncreaseDecreaseInWorkingCapital` | duration | ✅ | ❌ | ❌ | annual only |
| Income tax | tax concepts | duration | ✅ | ❌ | ❌ | annual only |
| Cash & equivalents | `CashAndCashEquivalentsAtCarryingValue` | instant | ✅ | ❌ | ❌ | balance-sheet instant |
| Short-term debt | `ShortTermBorrowings`, `CurrentPortionOfLongTermDebt`, `CurrentDebtTotal` | instant | ✅ | ❌ | ❌ | disjoint components, refuse ambiguous totals |
| Long-term debt | `LongTermDebt`, `LongTermDebtNoncurrent` | instant | ✅ | ❌ | ❌ | refuse `LongTermDebtTotal` ambiguity |
| Shares outstanding | **not a composer concept** | — | ⚠️ | ❌ | ❌ | `DEFAULT_REQUIRED` includes it, but composer does not produce it; must be sourced separately (`MarketData.sec_share_count` / provider) |

**Annual evidence is not TTM support.** Quarterly and TTM SEC extraction are **absent** (documented follow-up). `build_qualification_context` runs TTM/BS reconcilers only when a TTM fact is supplied — no production path supplies one.

## 5. Qualification / SOLVED integrity

- **Solver SOLVED ≠ final QUALIFIED.** The model `status` (math) is distinct from `breakdown["final_status"]` (authoritative). The final status is produced by the controlled finalizer `models/base.py:2573-2600` (`_begin_result_execution` lease → `_finalize_result(_execution_token)`), not by the solver.
- **Current target ticker:** final qualification calls the builder with `target_ticker=data.ticker`; T78 forwards `data.ticker` into `evidence_qualification_from_snapshot(..., ticker=...)`.
- **Currency mismatch blocks:** `final_qualification.py:843-862` (`CURRENCY_MISMATCH` when `currency_verified is not True` or mixed currencies).
- **Share identity blocks:** `apply_share_basis_gate` (`base.py:2565`) + price-basis gate (`2566`); stale/future/blocked statuses (`final_qualification.py:969`).
- **No silent repair of negatives / no synthetic missing periods:** ingestion/qualification refuse rather than fill (`INCOMPLETE_ANNUAL_FACTS`, `NO_ANNUAL_FACTS`, refusal codes).
- **Stale dashboard/report:** `reporting/dashboard.py` and `benchmark/report.py` consume `final_status` (derived from the qualification object, never `rd_status`); `base.py:2041-2042,2070-2071` downgrade a copied `final_status` to `UNQUALIFIED`.
- **No alternate public bypass:** `attach_final_qualification` is a public **diagnostic** (`_execution=None`, "can never authorize SOLVED"); only `_finalize_result` (with a lease token from `_begin_result_execution`) authorizes. `evidence_qualification_from_snapshot` now **requires** `ticker` (T78).
- **Residual:** `evidence_qualification_from_snapshot` is exported and, if called directly with a matching ticker, would return `QUALIFIED` for that snapshot — but no production caller invokes it outside the builder-first path, and the snapshot capability cannot be forged (opaque, non-serializable, keyed HMAC).

## 6. Evidence authority

- SEC ingestion/bridge/composer record provenance (accession, period, unit, mapping decision); they never set `qualified=True` (structurally `False`).
- Snapshot capability: opaque, immutable, non-serializable (`__reduce__`/`__reduce_ex__` raise; `copy`/`deepcopy` return same object; direct ctor raises); MAC is a **static** process-local HMAC (`_CAPABILITY_KEY`), **not** a production signer.
- Production signer **unavailable** (`verifier_trust_anchor()` None without `ENV_VERIFIER_MODULUS`); no test-only signer reaches a production qualification route (tests use the static HMAC capability, which is the same non-production boundary).
- A caller-controlled/mock/fixture object cannot become production-qualified: qualification requires a genuine `QualifiedSnapshot` from `compose_snapshot` (opaque capability) **and** the independent target ticker **and** the other gates.

## 7. Prioritized findings

- **P1-1 (critical data chain absent — blocks qualification, no false SOLVED):** The SEC evidence chain (extract → M2 → M3 → reconciliation → bridge → `compose_snapshot`) is **not wired into any production caller**. `/val`, benchmark, and expectation supply no observations/snapshot → every production valuation is **unqualified** by construction. Evidence: `telegram_bot.py:164-168`, `benchmark/collector.py:290-352`, `analysis/expectation.py:134`; SEC modules imported only by tests. Failure mode: **blocks** qualification (does not create a false SOLVED). Minimum remediation: a production adapter that builds observations/mappings from SEC facts and passes them into `build_qualification_context` (gated, behind an explicit flag). Required test: end-to-end that a real snapshot flows into final qualification and only then may reach QUALIFIED.
- **P1-2 (TTM/BS SEC extraction absent — blocks TTM/BS qualification):** Ingestion is annual-only; TTM/balance-sheet SEC extraction is a "documented follow-up". Evidence: `sec_evidence_ingestion.py:29-32,68-70`. Failure mode: **blocks** TTM/BS qualification. Remediation: implement TTM/quarterly derivation (10-Q cumulative → standalone) + BS instant facts with period/currency/cutoff validation. Test: TTM derivation correctness + period-mismatch refusal.
- **P1-3 (`security_identifier` never populated):** `MarketData` lacks the field; provider never sets it → always `None`. Evidence: `data/models.py:86`, `data/providers.py` (no `security_identifier`). Failure mode: the evidence-ingestion branch would refuse every snapshot (`SECURITY_IDENTITY_UNVERIFIABLE`) if wired; today it blocks via absence of evidence. Remediation: declare + populate `security_identifier` from the provider symbol (Yahoo ticker), validated against the requested ticker. Test: identity populated and cross-checked; non-ticker shapes refused.
- **P2-1 (shares_outstanding not a composer metric):** `DEFAULT_REQUIRED` requires `shares_outstanding` but `CanonicalMetric`/composer do not produce it. Evidence: `historical_evidence_snapshot.py:63-68`, `metric_reconciliation.py:40-77`. Failure mode: blocks snapshot composition unless sourced elsewhere; risk of mixing provider vs SEC share basis. Remediation: add SEC share concepts (`dei:EntityCommonStockSharesOutstanding`, weighted-average diluted) with basis provenance. Test: share-basis caliber selection.
- **P2-2 (static HMAC, no production signer):** capability authority is a static key, not a signer. Evidence: `historical_evidence_snapshot.py:_CAPABILITY_KEY`, `production_signer.py:verifier_trust_anchor`. Failure mode: does not create a false SOLVED (capability still requires genuine `compose_snapshot`), but is not production-grade authenticity. Remediation: provision the RSA signer + verify (out of scope here; no signer added).
- **P3-1 (cache/snapshot-pin test sensitivity):** audit/stress/provenance tests depend on the frozen snapshot pin + AMD cache presence (T80 isolates this; still env-sensitive). Evidence: T80 conftests + `_isolated_cache.py`. Non-blocking; addressed by T80 isolation.

No finding yields a **false SOLVED** in the current production path (the absence of evidence fails **closed** to unqualified).

## 8. Minimum safe implementation sequence

1. Declare + populate `MarketData.security_identifier` from the provider symbol (validated vs requested ticker) — closes P1-3.
2. Add SEC share-count concepts to the composer (basis provenance) — closes P2-1.
3. Implement TTM/quarterly + balance-sheet SEC extraction with period/currency/cutoff validation — closes P1-2.
4. Wire a gated production adapter: SEC facts → observations/mappings → `build_qualification_context` → `qualified_snapshot` into `router.run_all`/`ReverseDCF` — closes P1-1 (behind an explicit flag; default off).
5. Provision the production signer + verification — closes P2-2 (separate task; no signer here).
6. Regression: end-to-end GOOG/GOOGL cross-security refusal, TTM derivation, currency-mismatch refusal, stale-price refusal, and a positive control that a fully-evidenced valuation can reach QUALIFIED.

## 9. Production readiness verdict

**BLOCKED.** Real market + financial data cannot flow through the complete valuation/qualification pipeline to a QUALIFIED result: the SEC evidence chain is not wired into any production caller, the `security_identifier` is never populated, and TTM/balance-sheet SEC extraction is not implemented. Every production path currently fails **closed** to unqualified (no false SOLVED observed). Live wiring is **NOT AUTHORIZED**. M5 remains **PROHIBITED**.

No code or test changes were made by Role B; no commit/push/merge/PR/deploy.

**Report SHA256:** `a95814aea9218c3d47f5bad84fc3701bf901eafcc39a64a8ceb0059a4d139b1a`
