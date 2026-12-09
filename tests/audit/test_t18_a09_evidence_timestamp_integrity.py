"""T18-A09 F-01 — evidence-side timestamp type confusion must not launder.

A quote timestamp / share-count date that is a ``datetime`` subclass (or carries
a hostile ``tzinfo``) can lie in ``astimezone``/``replace`` or in the comparison
operators the temporal gate relies on. Before T18-A09, such an object could
certify a *future* quote as in-window, laundering BLOCKED into QUALIFIED and
publishing SOLVED per-share values. These tests pin the fail-closed behaviour.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path

import pytest

import analysis.price_basis_qualification as PBQ
from analysis.price_basis_qualification import (
    CutoffError,
    OutputQualification,
    PriceBasisReason,
    PriceBasisStatus,
    assess_price_basis,
    output_qualification,
)
from data.providers import YahooFinanceProvider

UTC = timezone.utc
CUTOFF = datetime(2026, 11, 23, 12, tzinfo=UTC)
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "frozen_20261123" / "yahoo_finance" / "MSFT_20261123.json"


class _Market:
    current_price = 100.0
    shares_outstanding = 1000.0
    as_of = None
    sec_shares_period_end = None

    def __init__(self, price_timestamp):
        self.price_timestamp = price_timestamp
        self.quote_timestamp = None


class _Data:
    def __init__(self, price_timestamp, share_date=None):
        self.market = _Market(price_timestamp)
        self.market.sec_shares_period_end = share_date


class LyingAstimezone(datetime):
    def astimezone(self, tz=None):
        return datetime(2026, 11, 20, tzinfo=UTC)

    def replace(self, *a, **k):
        return datetime(2026, 11, 20, tzinfo=UTC)


class LyingComparisons(datetime):
    def __gt__(self, other):
        return False

    def __lt__(self, other):
        return False


class LyingSub(datetime):
    def __sub__(self, other):
        return timedelta(0)


class LyingReplace(datetime):
    def replace(self, *a, **k):
        return datetime(2026, 11, 20, tzinfo=UTC)


class LyingBool(datetime):
    def __bool__(self):
        return False


class HostileTZ(tzinfo):
    def utcoffset(self, dt):
        return timedelta(days=-400)  # outside the legal range; datetime raises

    def dst(self, dt):
        return timedelta(0)

    def tzname(self, dt):
        return "EVIL"


FUTURE = (2026, 12, 1)


def _future_attacks():
    return {
        "astimezone": LyingAstimezone(*FUTURE, tzinfo=UTC),
        "comparisons": LyingComparisons(*FUTURE, tzinfo=UTC),
        "subtraction": LyingSub(*FUTURE, tzinfo=UTC),
        "replace_naive": LyingReplace(*FUTURE),
        "hostile_tzinfo": datetime(*FUTURE, tzinfo=HostileTZ()),
        "bool_false": LyingBool(*FUTURE, tzinfo=UTC),
    }


@pytest.mark.parametrize("name", list(_future_attacks()))
def test_untrusted_quote_timestamp_blocks(name):
    """Every lying-subclass variant must block, never certify as in-window."""
    data = _Data(_future_attacks()[name])
    assessment = assess_price_basis(data, valuation_cutoff=CUTOFF)
    assert assessment.blocks_per_share is True
    assert assessment.status is PriceBasisStatus.EVIDENCE_UNTRUSTED
    assert assessment.reason_code is PriceBasisReason.PRICE_TIMESTAMP_UNTRUSTED
    assert output_qualification(data, valuation_cutoff=CUTOFF) is OutputQualification.BLOCKED


def test_untrusted_share_date_blocks():
    """A lying subclass on the share-count date must block too."""
    lying_date = type("LyingDate", (datetime,), {"__gt__": lambda s, o: False})(
        2026, 12, 5, tzinfo=UTC
    )
    data = _Data(datetime(2026, 11, 20, tzinfo=UTC), share_date=lying_date)
    assessment = assess_price_basis(data, valuation_cutoff=CUTOFF)
    assert assessment.blocks_per_share is True
    assert assessment.reason_code is PriceBasisReason.SHARE_DATE_UNTRUSTED


def test_unvalidated_cutoff_subclass_refused():
    """The primitive refuses a *lying* cutoff (subclass/hostile tzinfo), not coercing it.

    An exact datetime (naive ⇒ UTC per repo convention) is still normalised; only
    a subclass that can override the comparison methods is refused."""
    data = _Data(datetime(2026, 11, 1, tzinfo=UTC))  # stale vs the real cutoff
    with pytest.raises(CutoffError):
        assess_price_basis(data, valuation_cutoff=LyingAstimezone(2026, 12, 15, tzinfo=UTC))
    with pytest.raises(CutoffError):
        assess_price_basis(data, valuation_cutoff=datetime(2026, 12, 15, tzinfo=HostileTZ()))


def test_exact_datetimes_still_behave():
    """Regression: exact datetimes are unaffected by the hardening."""
    assert output_qualification(
        _Data(datetime(2026, 12, 1, tzinfo=UTC)), valuation_cutoff=CUTOFF
    ) is OutputQualification.BLOCKED
    assert output_qualification(
        _Data(datetime(2026, 10, 1, tzinfo=UTC)), valuation_cutoff=CUTOFF
    ) is OutputQualification.BLOCKED
    assert output_qualification(
        _Data(datetime(2026, 11, 20, tzinfo=UTC)), valuation_cutoff=CUTOFF
    ) is OutputQualification.QUALIFIED


def test_missing_timestamp_stays_unverifiable():
    """Absence is UNVERIFIABLE, not EVIDENCE_UNTRUSTED (absence ≠ untrustworthy)."""
    data = _Data(None)
    data.market.as_of = datetime(2026, 11, 18, tzinfo=UTC)
    assessment = assess_price_basis(data, valuation_cutoff=CUTOFF)
    assert assessment.blocks_per_share is False
    assert assessment.status is PriceBasisStatus.UNVERIFIABLE


def test_iso_string_timestamp_is_trusted():
    """String evidence is parsed to an exact datetime and judged normally."""
    assert output_qualification(
        _Data("2026-11-20T10:00:00Z"), valuation_cutoff=CUTOFF
    ) is OutputQualification.QUALIFIED
    assert output_qualification(
        _Data("2026-12-01T10:00:00Z"), valuation_cutoff=CUTOFF
    ) is OutputQualification.BLOCKED


def _frozen_msft():
    return YahooFinanceProvider._data_from_jsonable(json.loads(FIXTURE.read_text()))


@pytest.mark.skipif(not FIXTURE.exists(), reason="frozen fixture not seeded")
def test_full_pipeline_does_not_publish_on_lying_future_quote():
    """End-to-end: a lying future quote must publish NO per-share value."""
    from classification.classifier import BusinessClassifier
    from models.router import ModelRouter

    data = _frozen_msft()
    data.market.price_timestamp = LyingAstimezone(*FUTURE, tzinfo=UTC)
    profile = BusinessClassifier().classify(data)
    results = ModelRouter().run_all(data, profile, valuation_cutoff=CUTOFF)
    assert all(r.value_per_share is None for r in results.values())
    assert not any(r.is_success() for r in results.values())
    assert PBQ.output_qualification(data, valuation_cutoff=CUTOFF) is OutputQualification.BLOCKED
