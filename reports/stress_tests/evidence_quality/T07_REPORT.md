# T07 — Evidence Quality

TEST ID: T07
TEST NAME: Warning evidence chain (a status must carry its proof)
TEST DATE: 2026-12-03
GIT COMMIT: 9c6ce3c (+ this suite)
FILE: `tests/stress/test_t07_evidence_quality.py`

TEST OBJECTIVE:
Every warning the engine emits must be auditable: which input tripped it, what
the numbers were, and which FCF convention produced the base. A warning with no
recorded evidence is an unfalsifiable claim.

RESULT: `6 passed`.

UNIVERSE EVIDENCE (frozen snapshot, 4 flagged names):

| Ticker | reason | base FCF | capex/OCF |
|---|---|---|---|
| DUK | negative_base_fcf | -5.16B | 1.45 |
| GOOGL | negative_base_fcf | -10.66B | 0.89 |
| META | heavy_capex | +1.71B | 0.78 |
| ORCL | negative_base_fcf | -33.53B | 1.61 |

## BUG DISCOVERED & FIXED — KI-04 (MEDIUM): warning evidence never left the model

`reverse_dcf` computes `fcf_base_quality` (reason + base FCF + OCF + capex +
capex/OCF + note) and sets `growth_band_verdict = DATA_QUALITY_WARNING` from it.
`benchmark/collector.py` captured the verdict but NOT the evidence block, and
`TickerReport` had no field for it. So all four warnings reached the report as a
bare label: the reader was told "cash-flow base unreliable" with nothing to check.

**Fix.** Carry `fcf_base_quality` -> `Facts.rd_fcf_base_quality` and
`fcf_source` -> `Facts.rd_fcf_source`, expose both on
`TickerReport.fcf_base_quality` / `.fcf_source`. Serialization is `asdict`, so
they appear in the report JSON automatically.

**Verification.** `test_warning_evidence_survives_into_ticker_report` runs the
REAL `collect()` pipeline for all four names and asserts the evidence survives
into the entry. Mutation G13 (zero the wiring) is killed by this suite, so the
link is load-bearing.

INVARIANTS ENFORCED:
- reason <-> arithmetic: `negative_base_fcf` iff base < 0.
- `heavy_capex` requires capex/OCF >= 0.5 and a positive base.
- `fcf_source` names a known convention (`reported`, `derived_ocf_capex`, or
  `...+sbc_normalized`).
- names outside the flagged set (MSFT, KO) are not flagged.

FALSE SOLVED COUNT: 0.

REMAINING RISKS: `heavy_capex` uses a fixed 0.5 capex/OCF threshold; T07 checks
the threshold is applied consistently, not that 0.5 is the right cut.

NEXT ACTION: T04 — cross-industry coverage.
