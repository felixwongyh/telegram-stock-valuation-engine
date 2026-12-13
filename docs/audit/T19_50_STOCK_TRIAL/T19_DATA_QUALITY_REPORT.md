# T19 — DATA QUALITY AND EVIDENCE REPORT

## Snapshot and cutoff

| Item | Value |
|---|---|
| Snapshot ID | `20261123` |
| Snapshot saved | `2026-11-23T10:48:17Z` (per ticker around 10:48) |
| TTM period end | `2026-09-30` |
| Valuation cutoff | `2026-11-24T00:00:00Z` |
| Freeze | `UVE_SNAPSHOT_ID=20261123`, `UVE_FREEZE_CACHE=1` |
| Test type | Current-snapshot test with point-in-time cutoff; **not** a historical backtest |

The cutoff is after the snapshot save and the TTM period end. The frozen cache
prevents live fetches; no future financial statements or market prices are
admitted. This is point-in-time safe for the frozen snapshot, but it does not
establish predictive accuracy against realized outcomes.

## Coverage

| Metric | Result |
|---|---:|
| Universe | 50 |
| Fetched successfully | 49 |
| Fetch failure | 1 (`AMD`: `FrozenSnapshotMissError`) |
| Price present | 49/50 |
| Genuine quote timestamp present | **0/50** |
| Price qualification `unverifiable` | 49/50 |
| Price qualification `None` (fetch failure) | 1/50 |
| Solved (solver status) | 31 |
| No Solution In Range | 9 |
| Routed out (bank/insurer/REIT) | 9 |
| Evidence qualification key present on Solved | 31/31 |

## Price-basis integrity

The frozen payloads expose `market.as_of` (fetch time), not a genuine
`market.price_timestamp`. The price-basis gate correctly reports:

- `gate_status = unverifiable`
- `reason_code = price_timestamp_missing`
- `blocks_per_share = false` (absence is recorded, not blocking, by design)

Consequence: **every per-share figure in this trial is price-basis unverified**.
The gate does not fabricate a quote time, but it also does not withhold the
per-share number. Under the T19 strict criterion (“the price basis is valid”), no
Solved result in this snapshot is fully qualified. This is a systemic P1 data
condition, not a stock-specific model error.

The gate does correctly block definite violations (stale/future/hostile
timestamps) in the adversarial suite; the failure is the non-blocking treatment of
an absent quote timestamp, combined with the model’s `Solved` status.

## Financial evidence

- 49/50 tickers loaded TTM and annual statements; 31 Solved results carry a
  non-empty `rd_breakdown_keys` set including `solved_eligibility`,
  `solver_meta`, `fcf_base_quality`, `growth_band_verdict`,
  `projection_vs_reported_fcf`, `evidence_qualification`.
- Data quality scores are 80–86 for the processed names.
- Reconciliation found provider-vs-internal mismatches and applied automatic
  overrides (auditable in the collector’s `reconciliation_mismatches`/overrides),
  e.g. JNJ P/E -40.0%, PFE -48.1%, NEE +70.2%, CEG +88.4%, NVDA +60.6%,
  CAT +33.2%, ISRG +27.0%, LLY EV/EBITDA +54.8%. These are provider-caliber
  adjustments, not user edits; they still mean the provider’s raw multiples are
  not reliable as-is.
- The production Reverse DCF does **not** consume the M1–M4 evidence qualification
  context. Every Solved/Approximate result records
  `evidence_qualification = UNAVAILABLE_NO_EVIDENCE`: the M1–M4 gate did not
  participate. This is a systemic P1 valuation-integrity gap.

## Data-quality warnings that did not block Solved

The following are explicit in the production breakdown but do not prevent
`Solved`:

| Ticker | Warning | Base FCF | Projection vs reported | Other |
|---|---|---:|---:|---|
| DUK | `DATA_QUALITY_WARNING`, `negative_base_fcf` | -$5.16B | +216% | WACC clamped (6.00% vs raw 5.75%) |
| GOOGL | `DATA_QUALITY_WARNING`, `negative_base_fcf` | -$10.66B | +1037% | — |
| ORCL | `DATA_QUALITY_WARNING`, `negative_base_fcf` | -$33.53B | +131% | — |
| META | `DATA_QUALITY_WARNING`, `heavy_capex` (78% of OCF) | $1.71B | +3139% | — |

For all four, `solved_eligibility.passed = true`; condition 5
(`no_blocking_data_quality`) receives only `mixed_currencies`, and condition 10
accepts `DATA_QUALITY_WARNING` as a solving verdict. The gate therefore certifies
a Solved result while its own data-quality fields say the base is not a valid
cash-flow premise.

## Other data-quality observations

- **AMD**: present in the registry but absent from the frozen fixture. The collector
  correctly raised `FrozenSnapshotMissError` instead of silently fetching live data;
  AMD is retained in the denominator as a technical/snapshot failure.
- **ML artifact version**: the model was trained with scikit-learn 1.9.1 and loaded
  under 1.10.0, producing `InconsistentVersionWarning`. The classification still
  routed banks/REITs correctly, but the trial is not a pinned-ML-environment
  reproduction. This is a P3 reproducibility issue.
- **Outside-band/extreme growth**: MSFT, CAT, COST, ISRG, KO, LIN, NUE, PG, WMT,
  NFLX are Solved with `SOLVED_OUTSIDE_BASE_BAND` or `SOLVED_EXTREME_GROWTH`. The
  warnings are explicit, but the status remains Solved; this is a P2 limitation.
- **Projection-vs-reported FCF gaps >50%**: MSFT, NFLX, NKE, LIN, GE, MCD, COST,
  GOOGL, ORCL, META, DUK, WMT. The model discloses the caliber mismatch but does
  not withhold Solved; this is a P1 valuation-integrity limitation.
- **TV share not exposed**: the collector’s `rd_tv_share` is `None` for all Solved
  rows because the Reverse DCF breakdown does not expose a `tv_share` /
  `terminal_value_share` key. The terminal-value concentration cannot be audited
  from the collector output; P3 observability gap.
- **Frozen snapshot price timestamps**: the absence of genuine quote timestamps is
  a snapshot limitation; the production price-basis gate records it correctly.

## Conclusion

The frozen snapshot is reproducible and point-in-time safe (no future data; no
live fetch), but the trial **cannot establish a qualified per-share valuation**:
all 49 processed names have unverified price basis, and all 31 Solved results lack
M1–M4 evidence qualification. Four Solved results are confirmed P0 false Solved
because explicit negative/heavy-capex FCF warnings did not block the status.
Data quality is therefore **not sufficient for production acceptance**.
