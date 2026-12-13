# T21 — CURRENT STATE ARCHITECTURE ASSESSMENT

## 1. Baseline

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Current branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD (historical) | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Python | 3.13 per CI |
| Working tree | Pre-existing modified/untracked audit documents; no source/test/CI changes made by T21 |

`git status --short` shows pre-existing modifications to
`docs/audit/T18_A03_M5_PHASE0_BASELINE.md` and
`docs/audit/T18_A03_M5_TEST_SPEC.md`, plus untracked T18/T20 audit artifacts.
They were preserved, not modified.

Recent history includes T18-A04–A13 evidence-boundary work and the T18-A03-M5
Phase 1A FIX2 commit (`0ffbb73`). The current HEAD is therefore a documentation/
audit branch state, not a newly released production commit.

## 2. Actual runtime architecture

```
Telegram / CLI
  └─ ValuationPipeline.run(ticker)
       ├─ YahooFinanceProvider.get_financial_data(ticker)
       │    ├─ local .cache/yahoo_finance/<TICKER>_<snapshot>.json
       │    ├─ Yahoo chart + fundamentals-timeseries + quoteSummary
       │    ├─ optional SEC/FMP/Treasury secondary sources
       │    └─ optional synthetic fallback (only when explicitly enabled)
       ├─ FinancialNormalizer.normalize_all(data)
       ├─ DataValidator.validate(data)
       ├─ MLHybridClassifier.classify(data) / rule fallback
       ├─ ModelRouter.run_all(...)
       │    ├─ DCF / ReverseDCF / Multiples / NAV / Bank / SOTP / Unit Economics
       │    └─ optional qualification_context gate for ReverseDCF
       ├─ ScenarioAnalyzer / SensitivityAnalyzer / RiskAnalyzer
       ├─ ExpectationAnalyzer / ModelAgreementAnalyzer / MonteCarloSimulator
       ├─ ValuationReportBuilder.build_report(...)
       └─ Telegram reply chunks / console print
```

There is **no durable valuation-run database**, no job queue, no append-only
valuation history, no external CAS, no anchor service, no identity ledger, and
no KMS/HSM integration.

## 3. Actual workflows

| Workflow | Reads | Writes / side effects | Retryable | Concurrent | Duplicate harmful? | Atomic? | Evidence retained |
|---|---|---|---|---|---|---|---|
| Telegram `/val` / `/val_fast` | user update, ticker | Telegram messages | User can resend | Yes, handlers async | Duplicate report possible; not financially harmful | No end-to-end transaction | Report text only in chat; no run record |
| Market data ingestion | Yahoo/SEC/Treasury/FMP HTTP | Local JSON cache | Yes (GET) | Yes | Duplicate GET harmless; cache races possible | File replace only | Cache JSON + `fetched_at`, provenance fields |
| Financial statement ingestion | Provider payloads | `FinancialData` in memory | Yes | Yes | Same input yields same data | No DB transaction | `field_provenance`, `source`, `fetched_at` |
| Normalization | `FinancialData` | In-memory derived fields | Yes | Yes | Deterministic for same input | No | Algorithm versions in provenance |
| Validation/reconciliation | `FinancialData` | In-memory quality flags, overrides | Yes | Yes | Same input same result | No | `DataQualityFlags`, reconciliation report |
| Classification | normalized data | profile in memory | Yes | Yes | Deterministic/ML model state | No | profile fields, confidence audit |
| Reverse DCF | TTM/market/profile | `ValuationResult` in memory | Yes | Yes | Same inputs same result | No | breakdown, solver metadata, notes |
| Qualification | evidence context | verdict in memory | Yes | Yes | Same evidence same verdict | No | reason codes, qualified values |
| Report generation | all in-memory results | report string | Yes | Yes | Same inputs same report modulo timestamps | No | report text only |
| Telegram delivery | report text | external Telegram message | At-least-once by resend | Yes | Duplicate message possible | No | Chat history; no local delivery record |
| Historical reconstruction | cache/snapshots if present | none | Yes if snapshot exists | Yes | N/A | No | Only raw cache/shadow snapshot, not run output |

## 4. Persistence and dependencies

| Component | Actual persistence | Evidence |
|---|---|---|
| Yahoo cache | `.cache/yahoo_finance/<TICKER>_<snapshot>.json`, 4h TTL/freeze, temp file + `os.replace` | `data/providers.py:1535-1585` |
| Treasury cache | `.cache/treasury_yield/treasury_yield_<snapshot>.json`, same atomic replace | `data/providers.py:260-306` |
| Shadow snapshots | `data/shadow_snapshots/<SNAPSHOT_ID>/<TICKER>/` raw JSON + manifest SHA-256 | `data/shadow_snapshot.py:27-45`, writer around 359-396 |
| ML artifacts | `classification/_ml_artifacts/*.pkl` | `classification/ml_classifier.py:983-1108` |
| Valuation runs | **none** | No DB/run table; `ValuationPipeline.run` returns a string |
| Audit logs | Python logging to `logs/` | `config.py` logger/path configuration |
| Dependencies | numpy, scipy, pandas, yfinance, Telegram, httpx/aiohttp, pytest/pyright | `requirements.txt`, `requirements-ci.txt` |

No PostgreSQL/SQLite/Redis/S3/KMS dependency exists in the requirements.

## 5. Existing safeguards (real, verified)

- Provider cache uses temp-file + `os.replace`, avoiding torn visible JSON.
- `UVE_FREEZE_CACHE`/snapshot ID prevents TTL deletion of archival snapshots.
- `FinancialNormalizer` stamps derived fields with `DataOriginType` and algorithm
  versions (`data/provenance.py`, `data/algorithm_versions.py`).
- `DataValidator` computes source quality and valuation usability; reconciliation
  can apply >25% overrides with an audit log (`data/validator.py`,
  `data/reconciliation.py`).
- `analysis/valuation_qualification.py` is a fail-closed M1–M4 evidence gate for
  valuation inputs; ReverseDCF optionally consumes `ValuationEvidenceContext`
  (`models/reverse_dcf.py:309-469`).
- `analysis/price_basis_qualification.py` blocks definite future/stale price or
  share-date violations; missing timestamps are recorded as `UNVERIFIABLE`.
- Reverse DCF has explicit solver statuses, residual checks, terminal-value
  suppression, and a SOLVED eligibility gate (`models/reverse_dcf.py`).
- CI runs a pristine checkout, fixture integrity check, explicit order A/B for
  bank/status tests, then the full suite (`.github/workflows/ci.yml`).
- 181 test files exist, including audit/stress tests for evidence, PIT, false
  SOLVED, cache isolation, determinism, and snapshot contracts.

## 6. Verified limitations

1. **No valuation-run record.** A report is rendered and sent; the inputs,
   qualification verdict, model versions, outputs and warnings are not persisted
   as one immutable record. Historical reconstruction depends on cache files and
   whatever the operator retained.
2. **No job/retry ledger.** Telegram handlers call the pipeline directly; a crash
   or restart loses in-flight state. There is no durable job status.
3. **No local transaction boundary.** Cache writes, classification, model runs,
   report rendering and Telegram delivery are not one atomic unit.
4. **Cache is not an audit store.** The 4h TTL deletes non-frozen cache entries;
   cache schema changes invalidate old entries. It is a performance cache, not a
   valuation archive.
5. **Shadow snapshots are not on the production path.** They are built by
   `benchmark/build_shadow_snapshot.py` and verified by tests, but
   `ValuationPipeline.run` does not write a shadow snapshot for each run.
6. **No delivery acknowledgement record.** Telegram `reply_markdown`/`reply_text`
   calls are fire-and-forget from the pipeline's perspective; partial chunk
   delivery is not persisted.
7. **No multi-instance coordination.** A single polling bot process is assumed;
   two bot processes could race on the same cache files and duplicate work.
8. **No external authority.** There is no external CAS/anchor/idempotency service
   to consult; the application's external interactions are provider GETs and
   Telegram sends.
9. **No signing/KMS.** API/Telegram credentials are environment secrets; no
   application-level signed records or HSM custody.
10. **Reproducibility is partial.** Hashes and provenance exist for some evidence
    objects, but there is no canonical `run_id` binding input snapshot, model
    version, config, qualification and output together.

## 7. Most important verified risks

| Risk | Evidence | Impact |
|---|---|---|
| A historical valuation cannot be reconstructed from a run record | No run table; report string only | Cannot distinguish data change from model change or reproduce a past report |
| Cache expiry/schema change erases inputs | `data/providers.py:1535-1585` | Same ticker may produce a different valuation later with no retained input |
| Crash during a run loses job state | Direct handler call; no job table | User retry can duplicate work; partial delivery cannot be reconciled |
| Telegram delivery is not durable | `telegram_bot.py:353-402` | Duplicate or partial messages; no local acknowledgement |
| Multi-instance deployment would race | Local cache only | Duplicate work/overwrites; no coordination |
| Qualification evidence is optional in production | `models/reverse_dcf.py:439-446` notes production path may lack context | A SOLVED result can be produced without M1–M4 evidence; status remains explicit but not a full audit record |

## 8. Evidence index

- Entry/pipeline: `main.py:64-150`, `telegram_bot/telegram_bot.py:105-270`.
- Delivery: `telegram_bot/telegram_bot.py:353-402`.
- Provider cache: `data/providers.py:260-306`, `1535-1585`.
- Shadow snapshots: `data/shadow_snapshot.py:27-45`, `359-396`.
- Normalization/provenance: `data/normalizer.py:404-528`, `data/provenance.py:27-95`, `data/algorithm_versions.py:1-90`.
- Validation: `data/validator.py:15-232`.
- Reverse DCF qualification/solver: `models/reverse_dcf.py:309-469`, `1146-1238`.
- Reporting: `reporting/dashboard.py:769-900`.
- CI: `.github/workflows/ci.yml`.
- Dependencies: `requirements.txt`, `requirements-ci.txt`.

## 9. Assessment conclusion

The current system is a **single-instance, read-mostly valuation service** with
strong local evidence/provenance gates but **no durable valuation-run history and
no application orchestration ledger**. T20's distributed transaction protocol is
not present and is not automatically required by this deployment model.

The highest-value missing capability is a local transactional run/audit store
with immutable input/output snapshots, not an external CAS or identity ledger.

**T21 CURRENT STATE ASSESSMENT COMPLETE.**
