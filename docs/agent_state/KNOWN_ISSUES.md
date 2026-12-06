# KNOWN ISSUES

Issues found during the stress-test protocol, with status and evidence.
Severity is about *valuation trustworthiness*, not code aesthetics.

| ID | Severity | Area | Summary | Status |
| --- | --- | --- | --- | --- |
| KI-01 | INFO | test infra | `.cache/yahoo_finance/` can be polluted by live fetches; 9 extras incl. `AMD_20261123.json` broke a provenance test until removed | MITIGATED (backed up, cache reset) |

_(New issues appended as discovered. Each entry must cite a reproducible probe
and a report under `reports/stress_tests/`.)_

---

## KI-02 — FALSE-SOLVED at the report status layer (HIGH)

**Found by:** T08 (`reports/stress_tests/solved_validation/test_t08_false_solved.py`)
**Severity:** HIGH — this is exactly the "错误判定为 Solved" class the protocol
exists to eliminate. It affects every 50-ticker audit / benchmark report.

**Symptom.** `benchmark/report._final_status` returns plain `SOLVED` for tickers
whose stored `growth_band_verdict` is `SOLVED_OUTSIDE_BASE_BAND`,
`SOLVED_EXTREME_GROWTH`, or `DATA_QUALITY_WARNING`.

**Proof (real MSFT, frozen 20261123):**
- `status = Solved`, `growth_band_verdict = SOLVED_OUTSIDE_BASE_BAND`
- `implied_revenue_cagr = 0.377` vs plausibility band `[-0.08, 0.35]`
- `relative_residual = 6.3e-11`, `converged = True`
- `_final_status(...) -> SOLVED / "unique root inside the price residual bar"`

**Root cause.** `benchmark/report.py:167-169` compares the verdict against the
*short* strings `"OUTSIDE_BASE_BAND"` / `"WITHIN_BASE_BAND"`, but
`config.GrowthBandVerdict` stores `"SOLVED_OUTSIDE_BASE_BAND"` /
`"SOLVED_WITHIN_BASE_BAND"`. The comparison is dead code. `benchmark/report.py`
imports no enum, so the two vocabularies were free to drift.

**Why the existing test missed it.** `tests/test_report_status.py:93` feeds
`rd_growth_band_verdict="OUTSIDE_BASE_BAND"` (the short string), which matches
the dead branch. Real runs store the long enum value, which does not.

**Blast radius.** `benchmark/report.py` only. `reporting/dashboard.py` labels the
same verdicts correctly (it uses the full enum strings), and
`benchmark/verify_fix.py` uses `startswith("SOLVED_")`, so neither is affected.

**Fix.** Compare against `GrowthBandVerdict.*.value` (import the enum) and treat
any `SOLVED_*` verdict that is not `WITHIN_BASE_BAND` as `OUT_OF_BAND`; treat
`DATA_QUALITY_WARNING` as its own non-SOLVED status. Correct the masking test to
use real enum values.

---

## KI-03 — MEDIUM — WACC clamp computed but never disclosed (FIXED, T05)

**Where.** `valuation/wacc.py` computes `wacc_clamped`, `wacc_raw`,
`wacc_clamp_reason` and `wacc_clamp_note()`. Repo-wide grep found **no consumer**;
the reverse-DCF `breakdown` exposed only the clamped `wacc`.

**Impact.** A reader sees a discount rate that is really a guard-rail band edge
(6% floor / 25% ceiling) presented as a model output. Measured incidence at the
frozen snapshot: 5/49 clamp — BRK-B 4.51%, DUK 5.75%, NEE 5.82%, O 5.93%,
SO 5.72%. BRK-B, DUK and O are reported SOLVED, so their valuations are driven
by the 6% floor with no disclosure.

**Fix.** Surface the disclosure end to end: `breakdown["wacc_clamped"|
"wacc_raw"|"wacc_clamp_reason"]` -> `Facts.rd_wacc_*` -> `TickerReport.wacc_*`.
Disclosure only; no status logic changed (a clamp is an annotation, not a
verdict).

**Guard.** T05 `test_clamped_wacc_is_disclosed_in_breakdown_and_report` fails
with `KeyError: 'wacc_clamped'` if the disclosure is removed.

---

## KI-04 — MEDIUM — DATA_QUALITY_WARNING evidence never reached the report (FIXED, T07)

**Where.** `models/reverse_dcf.py` builds `fcf_base_quality` (reason, base FCF,
OCF, capex, capex/OCF, note) and derives `growth_band_verdict =
DATA_QUALITY_WARNING` from it. `benchmark/collector.py` copied the verdict only;
`benchmark/report.py`'s `TickerReport` had no field for the evidence.

**Impact.** 4/49 names (DUK, GOOGL, META, ORCL) carried a bare warning label in
the report. A reader could see that the cash-flow base was distrusted but not
why, nor by how much — the claim was unfalsifiable.

**Fix.** `Facts.rd_fcf_base_quality` / `Facts.rd_fcf_source` and
`TickerReport.fcf_base_quality` / `.fcf_source` now carry the block end to end.

**Guard.** T07 asserts the evidence survives the real `collect()` pipeline for
all four names; T10 G13 zeroes the wiring and is killed.
