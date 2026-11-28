# Cross-Company TTM Validation

Generated: 2026-11-28T13:11:58.211644+00:00  
Frozen snapshot: `20261123`  
Tickers requested: **50**, with a frozen baseline: **49**

## What this validates

Per ticker and per field: the temporal classification, the TTM method it implies, how many quarters were present, the window actually used, and whether any integrity check failed (duplicate period, missing quarter, non-contiguous window, suspected cumulative YTD).

**It does not validate the vendor's numbers.** That is what SEC corroboration in the shadow snapshot is for. Arithmetic consistency and data truth are different claims and are reported separately.

## Field verdicts

| Ticker | Field | Class | TTM method | Qtrs | Window | Status | Reason |
|---|---|---|---|---|---|---|---|
| NVDA | revenue | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| NVDA | ebitda | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| NVDA | ebit | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| NVDA | net_income | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| NVDA | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| NVDA | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NVDA | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NVDA | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NVDA | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| MSFT | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MSFT | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MSFT | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MSFT | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MSFT | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MSFT | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| MSFT | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| MSFT | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| MSFT | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| AVGO | revenue | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| AVGO | ebitda | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| AVGO | ebit | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| AVGO | net_income | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| AVGO | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| AVGO | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| AVGO | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| AVGO | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| AVGO | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| ORCL | revenue | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| ORCL | ebitda | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| ORCL | ebit | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| ORCL | net_income | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| ORCL | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| ORCL | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| ORCL | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| ORCL | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| ORCL | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| CRM | revenue | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| CRM | ebitda | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| CRM | ebit | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| CRM | net_income | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| CRM | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| CRM | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CRM | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CRM | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CRM | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| AMD | — | — | — | — | — | **ABSENT** (FrozenSnapshotMissError) | — |
| GOOGL | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GOOGL | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GOOGL | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GOOGL | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GOOGL | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GOOGL | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| GOOGL | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| GOOGL | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| GOOGL | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| META | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| META | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| META | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| META | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| META | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| META | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| META | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| META | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| META | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| NFLX | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NFLX | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NFLX | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NFLX | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NFLX | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NFLX | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NFLX | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NFLX | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NFLX | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| VZ | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| VZ | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| VZ | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| VZ | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| VZ | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| VZ | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| VZ | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| VZ | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| VZ | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| AMZN | revenue | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| AMZN | ebitda | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| AMZN | ebit | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| AMZN | net_income | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| AMZN | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| AMZN | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| AMZN | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| AMZN | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| AMZN | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| TSLA | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| TSLA | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| TSLA | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| TSLA | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| TSLA | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| TSLA | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| TSLA | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| TSLA | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| TSLA | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| MCD | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MCD | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MCD | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MCD | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MCD | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MCD | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| MCD | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| MCD | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| MCD | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| NKE | revenue | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| NKE | ebitda | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| NKE | ebit | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| NKE | net_income | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| NKE | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| NKE | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NKE | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NKE | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NKE | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| BKNG | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| BKNG | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| BKNG | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| BKNG | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| BKNG | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| BKNG | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BKNG | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BKNG | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BKNG | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| PG | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PG | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PG | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PG | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PG | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PG | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| PG | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| PG | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| PG | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| KO | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| KO | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| KO | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| KO | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| KO | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| KO | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| KO | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| KO | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| KO | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| WMT | revenue | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| WMT | ebitda | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| WMT | ebit | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| WMT | net_income | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| WMT | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| WMT | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| WMT | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| WMT | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| WMT | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-10-31..2026-07-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| COST | revenue | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| COST | ebitda | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| COST | ebit | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| COST | net_income | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| COST | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| COST | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| COST | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| COST | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| COST | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-11-30..2026-08-31 | OK | period ends follow a 52/53-week fiscal calendar, not calendar quarter ends; a few days of drift per year is expected |
| XOM | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| XOM | ebitda | FLOW | SUM_4Q | 0 | — | ABSENT | no quarterly rows carried this field |
| XOM | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| XOM | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| XOM | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| XOM | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| XOM | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| XOM | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| XOM | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| CVX | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CVX | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CVX | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CVX | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CVX | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CVX | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CVX | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CVX | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CVX | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 6 | 2025-12-31..2026-09-30 | OK | — |
| SLB | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| SLB | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| SLB | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| SLB | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| SLB | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| SLB | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| SLB | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| SLB | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| SLB | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| COP | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| COP | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| COP | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| COP | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| COP | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| COP | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| COP | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| COP | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| COP | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 6 | 2025-12-31..2026-09-30 | OK | — |
| LIN | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| LIN | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| LIN | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| LIN | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| LIN | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| LIN | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| LIN | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| LIN | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| LIN | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| FCX | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| FCX | ebitda | FLOW | SUM_4Q | 0 | — | ABSENT | no quarterly rows carried this field |
| FCX | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| FCX | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| FCX | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| FCX | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| FCX | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| FCX | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| FCX | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| NUE | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NUE | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NUE | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NUE | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NUE | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NUE | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NUE | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NUE | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NUE | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| CAT | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CAT | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CAT | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CAT | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CAT | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CAT | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CAT | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CAT | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CAT | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| GE | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GE | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GE | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GE | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GE | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GE | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| GE | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| GE | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| GE | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| UPS | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| UPS | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| UPS | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| UPS | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| UPS | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| UPS | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| UPS | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| UPS | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| UPS | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| BA | revenue | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| BA | ebitda | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| BA | ebit | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| BA | net_income | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| BA | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| BA | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BA | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BA | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BA | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| UNP | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| UNP | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| UNP | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| UNP | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| UNP | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| UNP | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| UNP | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| UNP | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| UNP | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| LLY | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| LLY | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| LLY | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| LLY | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| LLY | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| LLY | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| LLY | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| LLY | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| LLY | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| JNJ | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| JNJ | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| JNJ | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| JNJ | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| JNJ | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| JNJ | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| JNJ | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| JNJ | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| JNJ | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| PFE | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PFE | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PFE | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PFE | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PFE | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PFE | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| PFE | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| PFE | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| PFE | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| ISRG | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| ISRG | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| ISRG | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| ISRG | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| ISRG | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| ISRG | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| ISRG | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| ISRG | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| ISRG | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| MRNA | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MRNA | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MRNA | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MRNA | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MRNA | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| MRNA | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| MRNA | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| MRNA | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| MRNA | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| JPM | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| JPM | ebitda | FLOW | SUM_4Q | 0 | — | ABSENT | no quarterly rows carried this field |
| JPM | ebit | FLOW | SUM_4Q | 0 | — | ABSENT | no quarterly rows carried this field |
| JPM | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| JPM | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| JPM | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| JPM | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| JPM | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| JPM | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| BAC | revenue | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| BAC | ebitda | FLOW | SUM_4Q | 0 | — | ABSENT | no quarterly rows carried this field |
| BAC | ebit | FLOW | SUM_4Q | 0 | — | ABSENT | no quarterly rows carried this field |
| BAC | net_income | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| BAC | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| BAC | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BAC | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BAC | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BAC | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-09-30..2026-09-30 | BLOCKED | 2026-03-31 -> 2026-09-30 is 183 days; a quarter is missing between them (+1 more) |
| GS | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GS | ebitda | FLOW | SUM_4Q | 0 | — | ABSENT | no quarterly rows carried this field |
| GS | ebit | FLOW | SUM_4Q | 0 | — | ABSENT | no quarterly rows carried this field |
| GS | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GS | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| GS | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| GS | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| GS | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| GS | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| V | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| V | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| V | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| V | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| V | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| V | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| V | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| V | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| V | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| CB | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CB | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CB | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CB | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CB | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CB | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CB | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CB | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CB | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| BRK-B | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| BRK-B | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| BRK-B | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| BRK-B | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| BRK-B | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| BRK-B | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BRK-B | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BRK-B | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| BRK-B | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| NEE | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NEE | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NEE | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NEE | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NEE | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| NEE | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NEE | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NEE | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| NEE | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| DUK | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| DUK | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| DUK | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| DUK | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| DUK | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| DUK | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| DUK | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| DUK | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| DUK | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| CEG | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CEG | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CEG | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CEG | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CEG | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| CEG | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CEG | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CEG | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| CEG | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| SO | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| SO | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| SO | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| SO | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| SO | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| SO | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| SO | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| SO | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| SO | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| PLD | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PLD | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PLD | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PLD | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PLD | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| PLD | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| PLD | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| PLD | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| PLD | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| O | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| O | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| O | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| O | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| O | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| O | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| O | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| O | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| O | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| AMT | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| AMT | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| AMT | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| AMT | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| AMT | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| AMT | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| AMT | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| AMT | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| AMT | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |
| VICI | revenue | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| VICI | ebitda | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| VICI | ebit | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| VICI | net_income | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| VICI | free_cash_flow | FLOW | SUM_4Q | 5 | 2025-12-31..2026-09-30 | OK | — |
| VICI | cash | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| VICI | total_debt | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| VICI | stockholders_equity | STOCK | LATEST_QUARTER_BALANCE | 0 | — | ABSENT | no quarterly rows carried this field |
| VICI | shares_outstanding | STOCK | LATEST_QUARTER_BALANCE | 5 | 2025-12-31..2026-09-30 | OK | — |

## How each TTM was built

A trailing-twelve-month figure can be summed from four quarters or approximated by relabelling one fiscal year. Only the first is a true TTM, so the construction is reported rather than left to be inferred from the period label.

| Construction | Tickers | Count |
|---|---|---|
| SUM_4Q | AMT, AMZN, AVGO, BA, BAC, BKNG, BRK-B, CAT, CB, CEG, COP, COST, CRM, CVX, DUK, FCX, GE, GOOGL, GS, ISRG, JNJ, JPM, KO, LIN, LLY, MCD, META, MRNA, MSFT, NEE, NFLX, NKE, NUE, NVDA, O, ORCL, PFE, PG, PLD, SLB, SO, TSLA, UNP, UPS, V, VICI, VZ, WMT, XOM | 49 |
| UNAVAILABLE | AMD | 1 |

**Annual fallback used by 0 ticker(s).** No ticker needed it: every available company supplied four contiguous quarters, so each TTM covers the twelve months it claims.

## Fields summed over fewer than four quarters

A quarter with no value is skipped by the sum, so that field becomes a partial total that still carries a twelve-month label. Provenance stamps such a field IMPUTED; these are the fields that carry it.

No field in any available ticker was short-summed (0 of 49 tickers).

## Field classification

A STOCK field is a balance at one instant and must never be summed over four quarters; a FLOW field is a quantity over a period and must be. The registry below is the rule the per-field verdicts are checked against, so a misclassification is visible rather than silent.

| Field | Class | TTM method |
|---|---|---|
| revenue | FLOW | SUM_4Q |
| ebitda | FLOW | SUM_4Q |
| ebit | FLOW | SUM_4Q |
| net_income | FLOW | SUM_4Q |
| free_cash_flow | FLOW | SUM_4Q |
| cash | STOCK | LATEST_QUARTER_BALANCE |
| total_debt | STOCK | LATEST_QUARTER_BALANCE |
| stockholders_equity | STOCK | LATEST_QUARTER_BALANCE |
| shares_outstanding | STOCK | LATEST_QUARTER_BALANCE |

## Totals

- Fields blocked by an integrity error: **16**
- Fields absent from the quarterly data: **155**
- Tickers whose TTM is a relabelled fiscal year: **0**
- Tickers with a short-summed field: **0**

## Tickers with no frozen baseline

`AMD`

These are reported absent, not filled. A TTM built from another date's data and labelled with the frozen date is exactly the relabelling this project forbids.

