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
# These are not real filings. Production now binds a segment's revenue to the
# filing that states it (analysis.verified_fact), but that needs real SEC
# artifacts, which unit tests must not fetch. Tests that need to prove the
# contract *admits* properly evidenced input inject this synthetic resolver,
# which states its own fixed values so the value-binding gate is still exercised.
#
# The accession below is deliberately fabricated and is absent from the real
# local SEC registry, so no test can mistake it for a real filing.

SYNTHETIC_SOTP_ACCESSION = "0000000000-99-000001"
SYNTHETIC_SOTP_PERIOD = "2025-09-30"


class SyntheticSourceVerifier:
    """Test-only stand-in for an authoritative source resolver.

    States the filing's own revenue from ``VALUES`` (label -> amount), a fixed
    table independent of the caller's claim. Independence is the point: the
    value-binding gate must reject a segment whose revenue differs from what the
    filing states, so an echoing verifier would make those tests vacuous.
    """

    authority = "synthetic_test_resolver"

    VALUES = {
        "data processing": 1.0e10,
        "transactions": 8.0e9,
    }

    def __init__(self, *, associated: bool = True, period: str = SYNTHETIC_SOTP_PERIOD,
                 values: Optional[dict] = None):
        self.associated = associated
        self.period = period
        self._values = (
            {str(k).strip().lower(): v for k, v in values.items()}
            if values is not None
            else dict(self.VALUES)
        )

    def verify(self, *, reference, ticker, claimed_period, label=None):
        from analysis.segment_provenance import SourceVerification

        if SYNTHETIC_SOTP_ACCESSION not in (reference or ""):
            return SourceVerification(
                reference_kind="sec_accession",
                reasons=["synthetic resolver: accession not in synthetic registry"],
            )
        stated = self._values.get(str(label or "").strip().lower())
        return SourceVerification(
            verified=True,
            reference_kind="sec_accession",
            resolved_accession=SYNTHETIC_SOTP_ACCESSION,
            resolved_period=self.period,
            resolved_form="10-K",
            segment_associated=self.associated,
            verified_values=(
                {"revenue": stated}
                if (self.associated and stated is not None)
                else {}
            ),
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
