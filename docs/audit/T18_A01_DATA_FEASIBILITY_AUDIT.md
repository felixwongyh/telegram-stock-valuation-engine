# T18-A01 — Historical Data Feasibility Audit

**Task:** T18-A01 (read-only)
**Branch:** `agent/reverse-dcf-stress-test`
**Starting SHA:** `1ab1923c2563fa96f1cc074a8f31615084d6f59d`
**Scope:** Audit only. No production code changed. No PR, no merge.
**Verdict:** **PARTIALLY_VERIFIED** — proceed, **narrowed** (see §9).

> Governing principle restated: a dataset containing historical *periods* is not
> point-in-time data. A period-end date is not a filing date. A current database
> of revised history is not what an investor knew. Every claim below is tagged
> **[FACT]**, **[ASSUMPTION]**, **[UNKNOWN]**, or **[RECOMMENDATION]** and backed
> by a probe that can be re-run.

---

## 1. Executive summary

The engine's production valuation path is **not** point-in-time. Its core
financial statements come from Yahoo Finance's fundamentals timeseries, which
exposes only a fiscal `asOfDate` (period end) and a `reportedValue` (latest
revision), with **no filing date**. The frozen golden snapshots therefore cannot
answer "what was knowable on date T".

However, a genuine point-in-time channel **already exists in the repo** and is
partially used: SEC EDGAR XBRL facts carry a real `filed` date, an accession
number and a form type. The share-count engine (`data/share_count_engine.py`)
already consumes `filed`/`accn`; the same EDGAR endpoint exposes the revenue,
operating-income, cash-flow and capex concepts a Reverse DCF needs, each with a
`filed` date. Probes confirm deep, filing-dated history for XBRL-era filers and
for at least one delisted XBRL-era company.

The gap is everything *around* the statements: historical **raw prices**,
**shares at trade time**, **WACC inputs** (beta, ERP), **FX**, **index
membership**, and **pre-XBRL (pre-2009) delisted** companies.

**[RECOMMENDATION]** T18 is feasible but must be **narrowed** to US SEC filers
in the XBRL era (filings from ~2009 onward), with statements reconstructed from
EDGAR as-filed facts, and with price/WACC limitations recorded rather than
papered over.

---

## 2. Architecture map — where valuation inputs come from

**[FACT]** The Reverse DCF consumes `FinancialData` (`models/reverse_dcf.py`):

| Input | Source field | Provider | PIT? |
|---|---|---|---|
| Price | `data.market.current_price` | Yahoo chart v8 | current snapshot |
| Shares | `data.ttm.shares_outstanding` (fallback `market.shares_outstanding`) | Yahoo / SEC | mixed |
| Revenue, EBIT, EBITDA, FCF, capex, ΔNWC | `data.ttm.*`, `data.annual_*` | Yahoo timeseries | **no filing date** |
| Net debt / cash / EV bridge | `data.market.*` | Yahoo quoteSummary | current |
| WACC | `valuation/wacc.py` from `config` defaults + beta | config + Damodaran snapshot | static |
| Risk-free | `TreasuryYieldProvider` | treasury.gov CSV | cached per snapshot id |
| Sector/industry | `data/industry_resolver.py` | FinanceDatabase / SEC SIC / Wikidata | current |
| Identity | `data/identity_resolver.py` | SEC CIK / OpenFIGI | current |

**[FACT]** Ingestion path: `YahooFinanceProvider.get_financial_data` →
`FinancialNormalizer.normalize_all` → `DataValidator.validate` →
`BusinessClassifier.classify` → `ReverseDCFModel.calculate` → `benchmark.collector.collect` →
`benchmark.report.build_report`.

**[FACT]** `data/models.py::FinancialStatement` carries `period_end`, `restated: bool`,
and `source_timestamp` (a **retrieval** clock, defaulting to `datetime.utcnow()`).
It carries **no `filing_date`**.

Probe (frozen `MSFT_20261123.json`):

```
annual_income[0]  period_end=2026-06-30  restated=False
                  source_timestamp=2026-11-23T10:48:17   <-- retrieval, not filing
payload contains 'filed'/'filing'/'acceptance'/'accession'?  ->  all False
```

**[FACT]** The only genuine filing timestamps in the repo live in SEC-side
modules: `data/filing_evidence.py`, `data/sec_segment_xbrl.py`,
`data/share_count_engine.py`, `data/filing_share_extractor.py`. None of them
populate the core statement's valuation lines.

---

## 3. Source inventory and PIT classification

| # | Source | Dataset | Coverage | PIT class | Evidence |
|---|---|---|---|---|---|
| S1 | Yahoo Finance | fundamentals timeseries v1 | annual/quarterly, ~4y | **CURRENT_ONLY** | `asOfDate`+`reportedValue`, no `filed`; values are latest revision |
| S2 | Yahoo Finance | chart v8 | 10y monthly | **PIT_PARTIALLY_VERIFIED** | historical closes real, but **split/dividend-adjusted to today** |
| S3 | SEC EDGAR | `companyconcept` / `companyfacts` | XBRL era ~2009+ | **PIT_VERIFIED** (date granularity) | `filed`, `accn`, `form`, `end` all present |
| S4 | SEC EDGAR | submissions index | full filing history | **PIT_VERIFIED** | `filingDate`, `acceptanceDateTime`, form, accession |
| S5 | SEC EDGAR | 10-K/20-F XBRL instance | XBRL era | **PIT_VERIFIED** | segment revenue with `filing_date` |
| S6 | treasury.gov | daily par yield CSV | multi-decade | **PIT_VERIFIED** (by date) | daily historical series; only cached per snapshot id in-repo |
| S7 | Damodaran | Betas by Sector (US) | one snapshot | **CURRENT_ONLY** | `_meta.as_of = 2026-01`, single bundled file |
| S8 | config.py | ERP 0.055, RF 0.045, TG 0.025 | n/a | **CURRENT_ONLY** | hardcoded defaults, no vintage |
| S9 | Yahoo quoteSummary | sector/industry | current | **CURRENT_ONLY** | live classification |
| S10 | FinanceDatabase / SEC SIC / Wikidata | industry | current | **CURRENT_ONLY** | current mapping |
| S11 | OpenFIGI / SEC | CIK, FIGI | current | **PIT_PARTIALLY_VERIFIED** | CIK stable, but ticker→CIK is *today's* mapping |
| S12 | FX | — | — | **UNAVAILABLE** | no FX conversion code; currency mismatch only detected, never converted |
| S13 | Index membership | — | — | **UNAVAILABLE** | no historical constituent data anywhere in repo |
| S14 | Delisted pre-XBRL | — | — | **UNAVAILABLE** | see §5, Lehman 404 |
| S15 | Delisted XBRL-era | SEC EDGAR | ~2009–delisting | **PIT_VERIFIED** (statements) | see §5, Twitter |

---

## 4. Concrete evidence: filing date ≠ period end

**[FACT]** SEC filing dates paired with the core statement's `period_end`
(from the frozen golden) show lags of **25–51 days** — the window during which
the data did not yet exist publicly:

| Ticker | core `period_end` | SEC `filed` | lag (days) |
|---|---|---|---|
| MSFT | 2026-06-30 | 2026-07-29 | 29 |
| NVDA | 2026-01-31 | 2026-02-25 | 25 |
| KO | 2025-12-31 | 2026-02-20 | 51 |
| JNJ | 2025-12-31 | 2026-02-11 | 42 |
| WMT | 2026-01-31 | 2026-03-13 | 41 |

**[FACT]** Direct EDGAR probe (read-only, `companyconcept`, MSFT CIK 0000789019):

```
Revenues                        10-K FY facts=15
  end=2010-06-30  filed=2010-07-30  accn=0001193125-10-171791  val=62,484,000,000
NetCashProvidedByUsedInOperatingActivities  10-K FY facts=39
  end=2026-06-30  filed=2026-07-29  accn=0001193125-26-323660
OperatingIncomeLoss             10-K FY facts=91   filed=2026-07-29
PaymentsToAcquirePropertyPlantAndEquipment  10-K FY facts=51   filed=2026-07-29
```

A valuation dated, say, 2026-07-01 must therefore **not** see FY2026-06-30
statements (filed 2026-07-29). A system keyed on `period_end` alone would leak
them.

**[FACT]** Delisted XBRL-era company (Twitter, CIK 0001418091, delisted 2022):

```
Revenues  10-K FY facts=24   end=2021-12-31  filed=2022-02-16  accn=0001418091-22-000029
NetCashProvidedByUsedInOperatingActivities  end=2021-12-31  filed=2022-02-16
```

So **statements for delisted XBRL-era companies are reconstructable** from SEC.

**[FACT]** Tag continuity is not guaranteed: for Twitter,
`Revenues` has data while `RevenueFromContractWithCustomerExcludingAssessedTax`
returns 0 facts. A concept resolver is required; a single hardcoded tag is not
enough.

---

## 5. What cannot currently be reconstructed

| Input | Status | Why |
|---|---|---|
| **Raw (unadjusted) historical price at date T** | **[UNKNOWN]** | Yahoo chart returns *adjusted* closes; adjustment encodes future splits/dividends (mild look-ahead). A raw-close source is unconfirmed. |
| **Shares outstanding at trade time** | PARTIAL | SEC `dei:EntityCommonStockSharesOutstanding` is filed-dated (cover page), but must be paired to the price date and corporate actions. |
| **Beta at date T** | UNAVAILABLE | only a single Damodaran 2026-01 snapshot; no vintage series. |
| **Equity risk premium at date T** | UNAVAILABLE | hardcoded 0.055; no historical ERP series. |
| **Risk-free at date T** | PARTIAL | treasury.gov has the history, but the repo caches one curve per snapshot id; it must be re-keyed to the valuation date. |
| **FX rates at date T** | UNAVAILABLE | no conversion code; non-USD filers cannot be made comparable. |
| **Historical index membership** | UNAVAILABLE | no constituent history; survivorship cannot be eliminated. |
| **Pre-XBRL delisted financials** | UNAVAILABLE | EDGAR `companyconcept` 404s (Lehman CIK 0000806856 → HTTP 404). XBRL era begins ~2009. |
| **Historical ticker→company identity** | PARTIAL | CIK is stable, but the resolver maps *today's* ticker→CIK; a reused ticker would resolve to the wrong issuer historically. |

---

## 6. Point-in-time data architecture proposal

### 6.1 Observation record (append-only, immutable)

```
entity_id            # CIK (stable identity anchor)
ticker_at_time       # ticker as of the valuation date, with source
metric               # e.g. revenue, operating_income, ocf, capex
value, currency, unit
period_start, period_end
filing_date          # SEC `filed` (date granularity)
filing_timestamp     # acceptanceDateTime when available; else NULL (never invented)
public_availability_timestamp = filing_date 00:00 with conservative convention
source_id            # "sec_companyconcept" | ...
source_document_id   # accession number
source_version       # accession; a restatement is a NEW version, not an overwrite
retrieved_at
restatement_status   # original | amended | unknown
revision_id
data_quality_status
```

### 6.2 Valuation snapshot record

```
valuation_timestamp
information_cutoff_timestamp       # the T of the invariant
company_identity_at_time           # CIK + ticker_at_time
market_price_timestamp             # timestamp of the price used
share_count_timestamp
financial_data_version_ids[]       # accessions consumed
FX_data_version_ids[]
WACC_assumption_version
model_version
input_hash, output_hash
```

### 6.3 Temporal invariant (fail-closed)

```
public_availability_timestamp <= information_cutoff_timestamp
```

If any input violates it, the observation is **rejected** with a reason code,
not silently dropped or forward-filled.

### 6.4 Conservative availability convention

**[RECOMMENDATION]** SEC gives a filing **date** (`filed`), not an intraday
public time, for most facts. Use the conservative convention
`public_availability = filing_date T00:00:00Z` and document it. Where
`acceptanceDateTime` is available (submissions index), prefer it. **Never invent
an intraday timestamp.** When only a date exists, an intraday valuation on that
date is treated as *not yet available*.

### 6.5 Rejection reason codes

`FUTURE_INFORMATION`, `UNKNOWN_PUBLICATION_TIME`, `RESTATEMENT_NOT_AVAILABLE`,
`HISTORICAL_SHARE_COUNT_MISSING`, `FX_UNAVAILABLE`, `IDENTITY_UNVERIFIED`,
`DATA_VERSION_MISSING`, `TEMPORAL_CONFLICT`, `UNIT_INCONSISTENT`,
`PRICE_BASIS_MISMATCH`, `DUPLICATE_CONFLICT`.

---

## 7. Prioritized leakage risks

| # | Risk | Severity | Where | Mitigation |
|---|---|---|---|---|
| L1 | Statements keyed on `period_end` leak ~25–51 days early | **HIGH** | S1 core path | key on `filed`; invariant |
| L2 | Adjusted price encodes future splits/dividends | **HIGH** | S2 | require raw closes; else flag `PRICE_BASIS_MISMATCH` |
| L3 | Today's ticker→CIK mis-resolves a reused ticker | **HIGH** | S11 | resolve identity as of date; require CIK pin |
| L4 | Revised Yahoo values substituted for as-filed | **HIGH** | S1 | use SEC as-filed accessions only |
| L5 | Current shares substituted for historical | **HIGH** | §2 | require filed-dated share count; else reject |
| L6 | Survivorship: only currently-listed 50 names | **MEDIUM** | registry | add delisted XBRL-era names; record exclusions |
| L7 | Static beta/ERP/TG applied to old dates | **MEDIUM** | S7/S8 | version WACC assumptions per date; label |
| L8 | Missing FX silently treated as parity | **MEDIUM** | S12 | reject non-USD unless FX versioned |
| L9 | Current index membership implied | **MEDIUM** | S13 | state limitation; no constituent claims |
| L10 | Forward-filled missing periods | **MEDIUM** | normalizer | reject, never fill across gaps |

---

## 8. Feasibility recommendation

**[RECOMMENDATION] PROCEED — NARROWED.** Not BLOCKED, because a genuine
filing-dated PIT channel exists (SEC XBRL) and already has partial in-repo
support. Narrowing conditions:

1. **Universe:** US SEC filers with XBRL-era filings (~FY2009 onward). Pre-2009
   delisted companies are excluded (financials unavailable).
2. **Statements:** reconstruct from EDGAR `companyconcept`/`companyfacts`,
   keyed on `filed` + accession; concept resolver for tag continuity.
3. **Prices:** must be raw closes at the valuation date. If only adjusted
   closes are available, the run is marked `PRICE_BASIS_MISMATCH` and cannot
   claim SOLVED.
4. **Shares:** filed-dated (`dei:EntityCommonStockSharesOutstanding`), paired to
   the price date; never today's count.
5. **WACC:** freeze and version the assumption set per valuation date; label as
   assumption, not observation. Beta/ERP lack vintages — record this.
6. **FX:** non-USD filers are rejected (`FX_UNAVAILABLE`) until an FX vintage
   source is added.
7. **Survivorship:** include delisted XBRL-era names where statements exist;
   record every inclusion/exclusion reason. Never claim bias-free.
8. **Scope of claims:** a prototype over a handful of names across ≥2
   industries. **Not** a claim that the engine values "every company".

---

## 9. Verdict and separation of knowledge

**Verdict: PARTIALLY_VERIFIED.** The SEC financial channel is PIT-verified at
date granularity with reproducible accession-level lineage. The price, WACC,
FX and index channels are current-only or unavailable.

**Verified facts**
- Yahoo core statements carry no filing date; only `period_end` + retrieval clock.
- SEC `companyconcept` carries `filed`/`accn`/`form` for revenue, operating
  income, OCF and capex, with deep history for XBRL-era filers.
- Real filing lags of 25–51 days versus period end (MSFT, NVDA, KO, JNJ, WMT).
- Delisted XBRL-era statements exist (Twitter); pre-XBRL do not (Lehman 404).
- Repo already consumes `filed`/`accn` in the share-count engine.
- No FX conversion, no index-membership data, no delisted-price handling.

**Assumptions**
- `filed` date at T00:00Z is a conservative availability bound.
- CIK is a stable identity anchor across the XBRL era.
- treasury.gov daily history can be re-keyed to arbitrary valuation dates.

**Unknowns**
- Whether a free/raw (unadjusted) historical close source is available and
  license-compatible with reproducible evaluation.
- Historical beta/ERP vintages.
- Historical FX vintages.
- Whether enough delisted XBRL-era names with prices exist for a non-trivial sample.

**Recommendations** — as §8.

---

## 10. Proposed micro-task queue (T18-A02 onward)

| ID | Objective | Files (expected) | Acceptance |
|---|---|---|---|
| A02 | Define PIT observation + snapshot dataclasses and rejection codes (no I/O) | `data/pit_models.py` (new) | unit tests for schema + code coverage |
| A03 | SEC companyconcept fetcher → PIT observations (filed-dated), concept resolver | `data/pit_sec.py` (new) | ≥3 tickers, 2 industries, facts carry `filed` |
| A04 | Temporal guard: reject `availability > cutoff`; adversarial tests | `data/pit_guard.py` (new) | every reason code has a killing test |
| A05 | Price-basis audit: raw vs adjusted close reconciliation | `data/pit_price.py` (new) | explicit `PRICE_BASIS_MISMATCH` when unadjusted unavailable |
| A06 | Snapshot builder: freeze cutoff, hash inputs/outputs | `benchmark/pit_snapshot.py` (new) | reproducible input/output hashes |
| A07 | Prototype backtest over ≥2 industries incl. 1 delisted XBRL-era name | `benchmark/pit_backtest.py` (new) | errors computed with no look-ahead; exclusions recorded |
| A08 | Outcome evaluation separated from input reconstruction | `benchmark/pit_outcome.py` (new) | outcomes fetched only post-cutoff |
| A09 | Adversarial + mutation suite for temporal controls | `tests/audit/test_t18_*.py` | all mutants killed by intended test |
| A10 | Independent audit + final T18 report | `docs/audit/T18_FINAL_AUDIT.md` | verdict CLEAN/PARTIAL/FAILED/BLOCKED |

**[RECOMMENDATION]** Do not begin A02 until this report is reviewed. A02–A04
are the leakage-critical core; A05 (price basis) is the highest-risk unknown
and should be resolved before any SOLVED claim is attempted.

---

## 11. Reproducibility of this audit

Every probe above is read-only and re-runnable:

- Frozen-snapshot inspection: `json.load('.cache/yahoo_finance/MSFT_20261123.json')`.
- Filing lag table: pairs the golden `annual_income[0].period_end` with
  `.cache/filing_evidence.json` `as_of`.
- EDGAR probes: `GET https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/us-gaap/{concept}.json`
  with a descriptive User-Agent (SEC fair-access policy).
- No snapshot file was written; `.cache/` is unchanged by this audit.
