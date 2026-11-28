# Golden Reconciliation Report

Snapshot under test: `shadow-20261128`  
Generated: 2026-11-28T13:13:41.134015+00:00

## Scope and honesty rules

- The frozen golden in `.cache/yahoo_finance` is **read, never written**.
- Shadow data is compared at **TTM cadence**, because the golden is TTM.
  Comparing an annual shadow to a TTM golden would report a period shift
  as a data change.
- A row is only called *material* above 0.5%. Below that a vendor's
  rounding is indistinguishable from a real move.
- **No golden value is proposed for replacement here.** This phase
  produces evidence; the decision to re-baseline is human.

## AMD

Golden period: `TTM(2026-09-30)`  
Shadow period: `2026-09-30`  
Material changes: **4** of 9

| Field | Golden | Shadow | Δ% | Golden origin | Shadow origin | Reason |
|---|---|---|---|---|---|---|
| revenue | 45.44B | 45.44B | +0.00% | unknown_legacy | vendor_reported | within materiality tolerance |
| ebitda | 11.31B | 11.31B | +0.00% | unknown_legacy | vendor_reported | within materiality tolerance |
| ebit | 8.27B | 8.27B | +0.00% | unknown_legacy | vendor_reported | within materiality tolerance |
| net_income | 7.62B | 7.62B | +0.00% | unknown_legacy | vendor_reported | within materiality tolerance |
| cash | — | 7.40B | — | — | vendor_reported | **newly available (vendor_reported)** |
| total_debt | — | 8.92B | — | — | vendor_reported | **newly available (vendor_reported)** |
| stockholders_equity | — | 68.39B | — | — | vendor_reported | **newly available (vendor_reported)** |
| shares_outstanding | 1.61B | 1.64B | +1.74% | unknown_legacy | vendor_reported | **source changed (unknown_legacy -> vendor_reported) and value moved +1.74%** |
| free_cash_flow | 7.06B | 7.06B | +0.00% | unknown_legacy | vendor_reported | within materiality tolerance |

Golden fingerprint median value: **None** (n_solved=None, agreement=None)

## BAC

Golden period: `TTM(2026-03-31)`  
Shadow period: `2026-09-30`  
Material changes: **7** of 9  
**These two statements cover different periods (183d apart). Every row below compares different points in time, so a value that moved may have moved because the period moved -- not because the data or the algorithm changed. Read this section as a period comparison, not a restatement check.**

| Field | Golden | Shadow | Δ% | Golden origin | Shadow origin | Reason |
|---|---|---|---|---|---|---|
| revenue | 117.94B | 120.45B | +2.13% | derived | vendor_reported | **source changed (derived -> vendor_reported) and value moved +2.13%; WARNING statements cover different periods (183d apart) so this is not like-for-like** |
| ebitda | — | — | — | — | — | absent in both; WARNING statements cover different periods (183d apart) so this is not like-for-like |
| ebit | — | — | — | — | — | absent in both; WARNING statements cover different periods (183d apart) so this is not like-for-like |
| net_income | 31.61B | 31.38B | -0.75% | derived | vendor_reported | **source changed (derived -> vendor_reported) and value moved -0.75%; WARNING statements cover different periods (183d apart) so this is not like-for-like** |
| cash | — | 258.28B | — | — | vendor_reported | **newly available (vendor_reported); WARNING statements cover different periods (183d apart) so this is not like-for-like** |
| total_debt | — | 380.92B | — | — | vendor_reported | **newly available (vendor_reported); WARNING statements cover different periods (183d apart) so this is not like-for-like** |
| stockholders_equity | — | 296.75B | — | — | vendor_reported | **newly available (vendor_reported); WARNING statements cover different periods (183d apart) so this is not like-for-like** |
| shares_outstanding | 8.00B | 6.92B | -13.43% | — | vendor_reported | **source changed (None -> vendor_reported) and value moved -13.43%; WARNING statements cover different periods (183d apart) so this is not like-for-like** |
| free_cash_flow | 56.57B | 59.20B | +4.65% | derived | vendor_reported | **source changed (derived -> vendor_reported) and value moved +4.65%; WARNING statements cover different periods (183d apart) so this is not like-for-like** |

Golden fingerprint median value: **38.21** (n_solved=4, agreement=Weak)

## JPM

Golden period: `TTM(2026-09-30)`  
Shadow period: `2026-09-30`  
Material changes: **4** of 9

| Field | Golden | Shadow | Δ% | Golden origin | Shadow origin | Reason |
|---|---|---|---|---|---|---|
| revenue | 198.65B | 198.65B | +0.00% | derived | vendor_reported | within materiality tolerance |
| ebitda | — | — | — | — | — | absent in both |
| ebit | — | — | — | — | — | absent in both |
| net_income | 65.98B | 65.98B | +0.00% | derived | vendor_reported | within materiality tolerance |
| cash | — | 326.27B | — | — | vendor_reported | **newly available (vendor_reported)** |
| total_debt | — | 531.50B | — | — | vendor_reported | **newly available (vendor_reported)** |
| stockholders_equity | — | 372.37B | — | — | vendor_reported | **newly available (vendor_reported)** |
| shares_outstanding | 2.93B | 2.66B | -9.50% | unknown_legacy | vendor_reported | **source changed (unknown_legacy -> vendor_reported) and value moved -9.50%** |
| free_cash_flow | -84.16B | -84.16B | +0.00% | derived | vendor_reported | within materiality tolerance |

Golden fingerprint median value: **152.74** (n_solved=4, agreement=Weak)

## MSFT

Golden period: `TTM(2026-09-30)`  
Shadow period: `2026-09-30`  
Material changes: **3** of 9

| Field | Golden | Shadow | Δ% | Golden origin | Shadow origin | Reason |
|---|---|---|---|---|---|---|
| revenue | 346.44B | 346.44B | +0.00% | derived | vendor_reported | within materiality tolerance |
| ebitda | 222.94B | 222.94B | +0.00% | derived | vendor_reported | within materiality tolerance |
| ebit | 180.81B | 180.81B | +0.00% | derived | vendor_reported | within materiality tolerance |
| net_income | 142.63B | 142.63B | +0.00% | derived | vendor_reported | within materiality tolerance |
| cash | — | 20.28B | — | — | vendor_reported | **newly available (vendor_reported)** |
| total_debt | — | 57.20B | — | — | vendor_reported | **newly available (vendor_reported)** |
| stockholders_equity | — | 470.51B | — | — | vendor_reported | **newly available (vendor_reported)** |
| shares_outstanding | 7.43B | 7.43B | -0.07% | unknown_legacy | vendor_reported | within materiality tolerance |
| free_cash_flow | 59.96B | 59.96B | +0.00% | derived | vendor_reported | within materiality tolerance |

Golden fingerprint median value: **214.26** (n_solved=6, agreement=Very Strong)

