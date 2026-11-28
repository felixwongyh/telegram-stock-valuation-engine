"""
data/errors.py - Data provider errors (fail loud, no silent demo substitution).
"""
from __future__ import annotations

from enum import Enum


class FailureKind(str, Enum):
    """Why a data fetch produced nothing usable.

    These are kept apart because they mean different things operationally:
    ``VENDOR_ERROR`` is the vendor answering "no" (a crumb, a consent wall, a
    gated module) and may work on retry; ``MISSING`` is the vendor answering
    "yes" with nothing in it; ``PROVIDER_UNAVAILABLE`` is transport or a crash,
    where nothing can be concluded about the ticker at all. Collapsing them into
    one "fetch failed" hides which of the three a given ticker suffered.
    """

    VENDOR_ERROR = "vendor_error"
    MISSING = "missing"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    FROZEN_MISS = "frozen_miss"
    UNKNOWN = "unknown"


class YahooFinanceUnavailableError(Exception):
    """Yahoo Finance could not supply usable data for the requested ticker.

    ``kind`` says *why*, because "fetch failed" is too coarse to act on: a
    vendor refusal, a rate limit and an empty response all land here, and they
    need different responses.
    """

    #: One of the FailureKind values; defaults to unknown for older callers.
    kind: str = "unknown"

    def __init__(self, message: str = "", *, kind: str = "unknown") -> None:
        super().__init__(message)
        self.kind = kind


class UnknownSyntheticTickerError(Exception):
    """No curated synthetic fixture exists for this ticker."""


class FrozenSnapshotMissError(Exception):
    """A frozen run asked for data the frozen cache does not hold.

    Raised instead of fetching: a frozen snapshot's whole purpose is that the
    market inputs cannot change mid-run. Silently downloading on a miss would mix
    a frozen snapshot with live data and make the run unreproducible (§1.3.2).
    """


__all__ = [
    "FailureKind",
    "UnknownSyntheticTickerError",
    "YahooFinanceUnavailableError",
    "FrozenSnapshotMissError",
]
