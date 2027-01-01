"""
tests/conftest.py - Synthetic test fixtures
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import pytest

ROOT = Path(__file__).parent.parent.resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data import FinancialNormalizer, SyntheticDataProvider, DataValidator
from classification.classifier import BusinessClassifier


#: Modules that assert *authorization* semantics and therefore must run with the
#: evidence seam CLOSED. Everything else may inject read-only client doubles and
#: gets the seam opened for the duration of the test (T356).
_SEAM_CLOSED_MODULES = (
    "test_t343_",
    "test_t347_",
    "test_t351_",
    "test_t354_",
    "test_t356_",
)


def _module_wants_closed_seam(request) -> bool:
    path = str(getattr(request.node, "path", "") or "")
    name = path.rsplit("/", 1)[-1]
    if "/tests/audit/" in path.replace("\\", "/"):
        return True
    return name.startswith(_SEAM_CLOSED_MODULES)


@pytest.fixture(autouse=True)
def _evidence_seam_scope(request):
    """Open the explicit test-only evidence seam around each test by default.

    The seam is a ``ContextVar`` and confers no transport authority (T356): it
    only lets a test inject a read-only client double into the parsers. Tests
    that assert authorization semantics opt out via ``_SEAM_CLOSED_MODULES``.
    """
    if _module_wants_closed_seam(request):
        yield
        return
    from data.sec_edgar_client import test_sec_seam as _seam

    with _seam():
        yield


@pytest.fixture
def test_sec_seam():
    """Opt-in test-only evidence seam (not autouse).

    T356: tests that inject arbitrary (non-``SecEdgarClient``) doubles must ask
    for this fixture or use ``with test_sec_seam()``. It never authorizes a
    production transport.
    """
    from data.sec_edgar_client import test_sec_seam as _seam

    with _seam():
        yield


@pytest.fixture(autouse=True)
def _inject_test_verifier_trust(monkeypatch):
    """T165 — inject test trust via a scoped monkeypatch, never via env vars.

    The production ``_trusted_public_key`` is left untouched; we replace the
    module attribute only for the duration of each test. The wrapper honours a
    real production anchor, production-only mode, and a malformed anchor, and
    only falls back to the ephemeral test key when no production trust is
    configured. ``monkeypatch`` restores the original afterwards, so nothing
    leaks into other tests, and a clean subprocess never inherits this trust.
    """
    import os

    import analysis.evidence_context_builder as ecb
    from analysis.production_signer import ENV_VERIFIER_MODULUS, require_production_signer
    from tests.support.t33_provenance import TEST_PUBLIC_KEY

    real = ecb._trusted_public_key

    def _patched():
        anchor = real()
        if anchor is not None:
            return anchor
        if require_production_signer():
            return None
        if str(os.environ.get(ENV_VERIFIER_MODULUS, "")).strip():
            return None  # malformed production anchor -> fail closed
        return TEST_PUBLIC_KEY

    monkeypatch.setattr(ecb, "_trusted_public_key", _patched)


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


# ---------------------------------------------------------------------------
# Pristine-checkout fixture seeding
# ---------------------------------------------------------------------------
# ``.cache`` is git-ignored, so a fresh clone has none of the frozen 20261123
# snapshot the BANK-P0 / status-matrix / provenance suites assert against.
# Seed it once per session from the version-controlled fixtures. The seed is
# idempotent and manifest-verified, so a warm cache costs one hash pass and a
# divergent cache aborts rather than being silently replaced.
#
# ``UVE_SKIP_FIXTURE_SEED=1`` opts out (useful when a developer deliberately
# wants to observe the "missing snapshot" failure path).
import os as _os


@pytest.fixture(scope="session", autouse=True)
def _seed_frozen_fixtures():
    if _os.environ.get("UVE_SKIP_FIXTURE_SEED") == "1":
        return
    import sys as _sys

    _root = str(ROOT)
    if _root not in _sys.path:
        _sys.path.insert(0, _root)
    from scripts import seed_test_fixtures as _seed

    try:
        _seed.main([])
    except _seed.FixtureError as exc:  # surface as a clear collection error
        pytest.exit(f"frozen-fixture seeding failed: {exc}", returncode=1)


# ---------------------------------------------------------------------------
# Test-side ``SecondaryProfileProvider._MEM`` isolation
# ---------------------------------------------------------------------------
# ``_MEM`` is a class attribute: a ticker resolved by one test stays cached for
# every later test in the same process, so a test that expects "unknown ticker"
# passes or fails depending on collection order. Snapshot and restore it around
# each test so the cache cannot leak across test boundaries.
@pytest.fixture(autouse=True)
def _isolate_secondary_profile_mem():
    from data.secondary_profile import SecondaryProfileProvider

    saved = dict(SecondaryProfileProvider._MEM)
    try:
        yield
    finally:
        SecondaryProfileProvider._MEM.clear()
        SecondaryProfileProvider._MEM.update(saved)
