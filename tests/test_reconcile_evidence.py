"""A reconciliation row must not claim more than the data supports.

Two defects were making the report assert things it could not know:

1. A field with no recorded algorithm version on one side was reported as
   "algorithm changed (2 -> None)". A missing version is missing evidence, not
   a version regression -- the golden baseline predates version stamping.
2. The period gap was looked up from a provenance key that is never written, so
   BAC's 2026-03-31 balance sheet was compared against a 2026-09-30 one and
   reported as an ordinary restatement.

Both produced confident-looking rows that were not true.
"""

from benchmark.reconcile import (
    FieldDelta,
    _diff,
    _period_gap_days,
    reconcile_data,
    summary,
)


def _row(**kw):
    return _diff(**kw)


# --------------------------------------------------- algorithm-change evidence

def test_two_different_versions_are_an_algorithm_change():
    r = _row(metric="revenue", layer="data", old_value=100.0, new_value=100.0,
             old_prov="derived", new_prov="vendor_reported",
             old_algo="2", new_algo="3")
    assert r.algorithm_changed is True


def test_a_missing_version_is_not_an_algorithm_change():
    """The golden has no version; that is not the same as a version going back
    in time, and reporting it as one invents a regression."""
    r = _row(metric="revenue", layer="data", old_value=100.0, new_value=100.0,
             old_prov="derived", new_prov="vendor_reported",
             old_algo="2", new_algo=None)
    assert r.algorithm_changed is False
    assert "algorithm changed" not in r.reason


def test_two_missing_versions_are_not_an_algorithm_change():
    r = _row(metric="revenue", layer="data", old_value=100.0, new_value=100.0,
             old_prov="derived", new_prov="vendor_reported",
             old_algo=None, new_algo=None)
    assert r.algorithm_changed is False


# --------------------------------------------------------- period comparability

def test_period_gap_is_computed_from_the_labels():
    assert _period_gap_days("TTM(2026-09-30)", "2026-09-30") == 0
    assert _period_gap_days("TTM(2026-03-31)", "2026-09-30") == 183
    assert _period_gap_days("2026-03-31", "2026-09-30") == 183


def test_unreadable_periods_yield_no_gap_rather_than_a_guess():
    assert _period_gap_days(None, "2026-09-30") is None
    assert _period_gap_days("not a date", "2026-09-30") is None


def test_a_period_mismatch_is_flagged_on_every_row():
    golden = {"_period_end": "TTM(2026-03-31)", "_provenance": {},
              "revenue": 100.0}
    shadow = {"_period_end": "2026-09-30", "_provenance": {},
              "revenue": 102.0}
    rows = reconcile_data(golden, shadow)
    flagged = [r for r in rows if r.period_mismatch]
    assert flagged, "a 183-day gap must not pass as a like-for-like comparison"
    assert all("not like-for-like" in r.reason for r in flagged)


def test_matching_periods_are_not_flagged():
    golden = {"_period_end": "TTM(2026-09-30)", "_provenance": {},
              "revenue": 100.0}
    shadow = {"_period_end": "2026-09-30", "_provenance": {},
              "revenue": 102.0}
    rows = reconcile_data(golden, shadow)
    assert all(not r.period_mismatch for r in rows)


def test_summary_counts_period_mismatches_separately():
    golden = {"_period_end": "TTM(2026-03-31)", "_provenance": {},
              "revenue": 100.0}
    shadow = {"_period_end": "2026-09-30", "_provenance": {},
              "revenue": 102.0}
    s = summary(reconcile_data(golden, shadow))
    assert s["period_mismatch"] > 0
