"""
tests/conftest.py - Synthetic test fixtures
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent.resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data import FinancialNormalizer, SyntheticDataProvider, DataValidator
from classification.classifier import BusinessClassifier


@pytest.fixture(scope="session")
def synthetic_provider():
    return SyntheticDataProvider()


@pytest.fixture(scope="session")
def aapl_data(synthetic_provider):
    data = synthetic_provider.get_financial_data("AAPL")
    data = FinancialNormalizer.normalize_all(data)
    data = DataValidator.validate(data)
    return data


@pytest.fixture(scope="session")
def msft_data(synthetic_provider):
    data = synthetic_provider.get_financial_data("MSFT")
    data = FinancialNormalizer.normalize_all(data)
    data = DataValidator.validate(data)
    return data


@pytest.fixture(scope="session")
def nvda_data(synthetic_provider):
    data = synthetic_provider.get_financial_data("NVDA")
    data = FinancialNormalizer.normalize_all(data)
    data = DataValidator.validate(data)
    return data


def _load(synthetic_provider, ticker):
    data = synthetic_provider.get_financial_data(ticker)
    data = FinancialNormalizer.normalize_all(data)
    data = DataValidator.validate(data)
    return data


@pytest.fixture(scope="session")
def nbis_data(synthetic_provider):
    return _load(synthetic_provider, "NBIS")


@pytest.fixture(scope="session")
def amt_data(synthetic_provider):
    return _load(synthetic_provider, "AMT")


@pytest.fixture(scope="session")
def xom_data(synthetic_provider):
    return _load(synthetic_provider, "XOM")


@pytest.fixture(scope="session")
def amt_profile(amt_data):
    return BusinessClassifier().classify(amt_data)


@pytest.fixture(scope="session")
def xom_profile(xom_data):
    return BusinessClassifier().classify(xom_data)


@pytest.fixture(scope="session")
def aapl_profile(aapl_data):
    return BusinessClassifier().classify(aapl_data)


# ---------------------------------------------------------------------------
# Synthetic SOTP source verification (TEST INFRASTRUCTURE ONLY)
# ---------------------------------------------------------------------------
#
# These are not real filings. The repository has no resolver that ties an
# external segment's numbers to a filing, so the production default verifier
# can never set ``segment_associated`` and external segments stay
# PENDING_VALIDATION. Tests that need to prove the contract *admits* properly
# evidenced input inject this synthetic resolver instead.
#
# The accession below is deliberately fabricated and is absent from the real
# local SEC registry, so no test can mistake it for a real filing.

SYNTHETIC_SOTP_ACCESSION = "0000000000-99-000001"
SYNTHETIC_SOTP_PERIOD = "2025-09-30"


class SyntheticSourceVerifier:
    """Test-only stand-in for an authoritative source resolver."""

    authority = "synthetic_test_resolver"

    def __init__(self, *, associated: bool = True, period: str = SYNTHETIC_SOTP_PERIOD):
        self.associated = associated
        self.period = period

    def verify(self, *, reference, ticker, claimed_period, label=None):
        from analysis.segment_provenance import SourceVerification

        if SYNTHETIC_SOTP_ACCESSION not in (reference or ""):
            return SourceVerification(
                reference_kind="sec_accession",
                reasons=["synthetic resolver: accession not in synthetic registry"],
            )
        return SourceVerification(
            verified=True,
            reference_kind="sec_accession",
            resolved_accession=SYNTHETIC_SOTP_ACCESSION,
            resolved_period=self.period,
            resolved_form="10-K",
            segment_associated=self.associated,
            authority=self.authority,
            reasons=["synthetic test evidence (not a real filing)"],
        )


@pytest.fixture
def synthetic_source_verifier():
    """A verifier that accepts the synthetic accession only."""
    return SyntheticSourceVerifier()


@pytest.fixture
def sotp_with_verifier():
    """TEST-ONLY factory: build an ``SOTPModel`` with an injected verifier.

    The production constructor takes no verifier and ``calculate`` refuses one in
    kwargs, so the positive path can only be exercised by setting the private
    attribute. That is ordinary in-process assignment — the same power as
    monkeypatching, which no library can prevent — and is confined to test code
    precisely because it is *not* a supported interface.
    """

    def build(verifier, conglomerate_discount: float = 0.10):
        from models.sotp import SOTPModel

        model = SOTPModel(conglomerate_discount)
        model._source_verifier = verifier
        return model

    return build
