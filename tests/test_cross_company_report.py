"""The cross-company report must state what it checked, not only what it found.

A section that prints "0 annual fallbacks" is worth more than a silent absence:
it tells the reader the check ran. A report that only lists problems leaves
"no problems" and "not looked at" looking identical, which is the difference
between an audit and a summary.
"""

from benchmark.validate_ttm_integrity import _md_table


def _ticker(name, construction, imputed=()):
    return {
        "ticker": name, "available": True,
        "ttm_period": "TTM(2026-09-30)", "ttm_construction": construction,
        "fields": {}, "ttm_incomplete_fields": list(imputed),
    }


def _report(results):
    return {
        "generated": "2026-01-01T00:00:00+00:00", "snapshot_id": "S",
        "n_tickers": len(results), "n_available": len(results),
        "classification_registry": {}, "results": results,
    }


def test_a_clean_run_says_it_checked_and_found_nothing():
    md = _md_table(_report([_ticker("A", "SUM_4Q")]))
    assert "Annual fallback used by 0 ticker(s)" in md
    assert "No ticker needed it" in md
    assert "No field in any available ticker was short-summed" in md


def test_an_annual_fallback_is_named_and_explained():
    md = _md_table(_report([_ticker("A", "SUM_4Q"),
                            _ticker("B", "ANNUAL_FALLBACK")]))
    assert "Annual fallback used by 1 ticker(s)" in md
    assert "relabelled fiscal year" in md or "fiscal year wearing" in md
    # The ticker is named, not merely counted.
    assert "| ANNUAL_FALLBACK | B | 1 |" in md


def test_a_short_summed_field_is_named_per_ticker():
    md = _md_table(_report([_ticker("C", "SUM_4Q", ["revenue", "net_income"])]))
    assert "| C | revenue, net_income |" in md
    assert "Tickers with a short-summed field: **1**" in md


def test_construction_is_reported_per_ticker_not_inferred_from_the_label():
    """Every TTM row must carry how it was built, because a period label alone
    cannot distinguish a four-quarter sum from a relabelled year."""
    md = _md_table(_report([_ticker("A", "SUM_4Q"),
                            _ticker("B", "ANNUAL_FALLBACK")]))
    block = md.split("## How each TTM was built")[1].split("##")[0]
    assert "SUM_4Q" in block and "ANNUAL_FALLBACK" in block
    assert "A, C" not in block  # sanity: no bleed from another fixture


def test_field_classification_is_published():
    """A STOCK field must never be presented as summable, so the class each
    reported field belongs to has to be in the report."""
    md = _md_table(_report([_ticker("A", "SUM_4Q")]))
    assert "## Field classification" in md
    for field in ("revenue", "cash", "total_debt"):
        assert f"| {field} |" in md
