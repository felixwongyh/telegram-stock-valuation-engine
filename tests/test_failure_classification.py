"""The three ways a fetch can fail must stay distinguishable.

A vendor refusal, an empty payload and a transport failure all end as "no data",
but they are different findings: one may be retried, one says the ticker has
nothing there, and one says nothing about the ticker at all. Recording a single
"fetch failed" string threw that apart.
"""

import json

import pytest

from data.errors import FailureKind, FrozenSnapshotMissError, YahooFinanceUnavailableError
from data.providers import classify_failure


# --------------------------------------------------------------- classification

@pytest.mark.parametrize("message", [
    "Invalid Crumb",
    "HTTP 401 Unauthorized",
    "403 Forbidden",
    "429 Too Many Requests",
    "rate limit exceeded",
    "consent required",
])
def test_vendor_refusals_are_their_own_kind(message):
    assert classify_failure(RuntimeError(message)) == FailureKind.VENDOR_ERROR.value


@pytest.mark.parametrize("exc", [
    KeyError("results"),
    IndexError("list index out of range"),
    TypeError("NoneType is not subscriptable"),
    ValueError("could not convert"),
    AttributeError("no attribute"),
    json.JSONDecodeError("Expecting value", "doc", 0),
])
def test_shapeless_responses_are_missing_not_unavailable(exc):
    assert classify_failure(exc) == FailureKind.MISSING.value


@pytest.mark.parametrize("exc", [
    ConnectionError("connection reset"),
    TimeoutError("read timed out"),
    OSError("network unreachable"),
])
def test_transport_failures_are_provider_unavailable(exc):
    assert classify_failure(exc) == FailureKind.PROVIDER_UNAVAILABLE.value


def test_frozen_miss_is_never_folded_into_a_vendor_problem():
    """A frozen snapshot defect must not look like Yahoo misbehaving."""
    assert (classify_failure(FrozenSnapshotMissError("no cached data"))
            == FailureKind.FROZEN_MISS.value)


def test_unknown_is_the_default_for_nothing_to_go_on():
    assert classify_failure(None) == FailureKind.UNKNOWN.value


# ------------------------------------------------------------------ the carrier

def test_error_carries_its_kind():
    e = YahooFinanceUnavailableError("boom", kind=FailureKind.VENDOR_ERROR.value)
    assert e.kind == "vendor_error"


def test_error_without_a_kind_stays_backwards_compatible():
    """Existing raise sites and callers pass only a message."""
    assert YahooFinanceUnavailableError("boom").kind == "unknown"
    assert str(YahooFinanceUnavailableError("boom")) == "boom"


def test_the_three_kinds_are_actually_distinct():
    kinds = {k.value for k in FailureKind}
    assert {"vendor_error", "missing", "provider_unavailable"} <= kinds
    assert len(kinds) == len(list(FailureKind))


# ------------------------------------------------------- wiring into the provider

def test_provider_raises_with_a_kind_attached(monkeypatch):
    """Covers the raise site: formatting the message is not enough, the kind
    has to travel with the exception or the report cannot show it."""
    import asyncio

    from data import providers as p

    prov = p.YahooFinanceProvider()
    prov.cache_enabled = False
    prov.use_fallback = False

    def _boom(_ticker):
        raise RuntimeError("Invalid Crumb")

    monkeypatch.setattr(prov, "_get_financial_data_sync", _boom)
    with pytest.raises(p.YahooFinanceUnavailableError) as ei:
        asyncio.run(prov.get_financial_data("AMD"))
    assert ei.value.kind == FailureKind.VENDOR_ERROR.value


def test_provider_lets_a_frozen_miss_through_untouched(monkeypatch):
    """A frozen miss must stay a frozen miss: the retry story is different."""
    import asyncio

    from data import providers as p

    prov = p.YahooFinanceProvider()
    prov.cache_enabled = True
    monkeypatch.setattr(p.YahooFinanceProvider, "_cache_read", lambda self, t: None)
    monkeypatch.setattr(p.YahooFinanceProvider, "_cache_frozen", lambda self: True)
    with pytest.raises(FrozenSnapshotMissError):
        asyncio.run(prov.get_financial_data("AMD"))


def test_a_frozen_miss_raised_inside_the_fetch_is_not_rewrapped(monkeypatch):
    """The sync fetch path can itself detect a frozen miss. If that escapes as a
    generic YahooFinanceUnavailableError, a snapshot defect is reported as a
    vendor outage and the wrong remedy gets applied."""
    import asyncio

    from data import providers as p

    prov = p.YahooFinanceProvider()
    prov.cache_enabled = False
    prov.use_fallback = False

    def _frozen(_ticker):
        raise FrozenSnapshotMissError("no cached data for AMD")

    monkeypatch.setattr(prov, "_get_financial_data_sync", _frozen)
    with pytest.raises(FrozenSnapshotMissError):
        asyncio.run(prov.get_financial_data("AMD"))
