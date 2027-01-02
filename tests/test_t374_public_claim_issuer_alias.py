"""T374 — the public provider claim-issuer alias (T373).

T373 showed that ``data/providers.py`` imported the claim issuer at module
scope, so ``from data.providers import open_claim`` was an ordinary public way
to mint a *fresh* production claim over any object: rewrite the quarterly rows,
recompute the TTM, claim again, and the seal bound the forged values. The model
then reported ``SOLVED`` with ``trusted_acquisition=True`` — the T372 owner rule
never applied, because the data was no longer the object the provider issued.

T374 removes the alias rather than renaming it. The two provider sites import
the issuer **inside the method that needs it**, so no module attribute - public
or private - resolves to it. ``data.providers`` keeps exactly the two provider
classes as its public surface.

What this does and does not buy (the boundary ``data/_provider_authority.py``
documents): an application caller using the documented API has no way to
manufacture provider authority, and every production claim still originates at
one of the two auditable sites in the provider. It is not a sandbox: code with
unrestricted import rights in this interpreter can still import the private
module by name. That was true before T374 and is stated, not hidden.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

import copy
import importlib

import pytest

from config import SolverStatus
from data import SyntheticDataProvider
from data.acquisition import (
    ACQUISITION_PROVIDER,
    acquisition_of,
    adopt_roundtrip,
    finalize,
    is_production_acquisition,
)
from data.normalizer import FinancialNormalizer
from data.validator import DataValidator
from tests._production_shape import production_shaped
from tests.test_t372_claim_mutation_bypass import (
    _checks,
    _model_input,
    _mutate,
    _run,
)

#: Every field ``compute_ttm_from_quarters`` sums, so the forged TTM is a real
#: four-quarter sum of the forged rows (T373 step 3) rather than a bare edit.
SUMMED_FIELDS = (
    "revenue",
    "gross_profit",
    "operating_income",
    "ebit",
    "ebitda",
    "net_income",
    "depreciation_amortization",
    "capex",
    "operating_cash_flow",
    "free_cash_flow",
    "change_in_nwc",
    "interest_expense",
    "income_tax",
    "stock_based_compensation",
)


def _issuer():
    """The private issuer, resolved the way an attacker would have to."""
    return importlib.import_module("data._provider_authority").open_claim


def _mutate_quarters_and_ttm(data, *, factor: float = 3.0):
    """T373 steps 2-3: rewrite the quarters, then rebuild the TTM from them."""
    for q in data.quarterly_income:
        for name in ("revenue", "operating_cash_flow", "free_cash_flow"):
            value = getattr(q, name, None)
            if value is not None:
                setattr(q, name, float(value) * factor)
    rebuilt = FinancialNormalizer.compute_ttm_from_quarters(list(data.quarterly_income))
    assert rebuilt is not None
    for name in SUMMED_FIELDS:
        value = getattr(rebuilt, name, None)
        if value is not None:
            setattr(data.ttm, name, value)
    return data


def _provider_shaped_record():
    data = SyntheticDataProvider().get_financial_data("AAPL")
    return production_shaped(data, register=False)


# ---------------------------------------------------------------------------
# A / B / C — the public surface
# ---------------------------------------------------------------------------
class TestPublicImportDenied:
    def test_from_import_of_the_issuer_is_refused(self):
        """T373's entry point: ``from data.providers import open_claim``."""

        def _attacker_import():
            from data.providers import open_claim  # noqa: F401

        with pytest.raises(ImportError):
            _attacker_import()

    def test_providers_module_has_no_such_attribute(self):
        providers = importlib.import_module("data.providers")
        assert not hasattr(providers, "open_claim")
        assert getattr(providers, "open_claim", None) is None

    def test_no_providers_attribute_is_the_issuer_object(self):
        """Stronger than the name check: nothing in the module *is* the issuer.

        A future alias under a different name (``claim``, ``mint``) would pass a
        name test and fail this one.
        """
        providers = importlib.import_module("data.providers")
        issuer = _issuer()
        leaked = [
            name
            for name, value in vars(providers).items()
            if value is issuer or getattr(value, "__func__", None) is issuer
        ]
        assert leaked == []

    def test_private_aliases_are_absent_too(self):
        """The issuer is imported inside the provider methods, not at module scope."""
        providers = importlib.import_module("data.providers")
        for name in ("_open_claim", "_issue_claim", "_claim"):
            assert not hasattr(providers, name), name

    def test_providers_public_exports_are_the_two_providers(self):
        providers = importlib.import_module("data.providers")
        assert providers.__all__ == ["SyntheticDataProvider", "YahooFinanceProvider"]

    def test_data_package_does_not_re_export_the_issuer(self):
        package = importlib.import_module("data")
        assert "open_claim" not in package.__all__
        assert not hasattr(package, "open_claim")
        assert all(
            value is not _issuer()
            for name, value in vars(package).items()
            if not name.startswith("__")
        )

    def test_provider_instances_do_not_expose_the_issuer(self):
        issuer = _issuer()
        for provider in (SyntheticDataProvider(), *self._yahoo_providers()):
            for name in dir(provider):
                if name.startswith("__"):
                    continue
                value = getattr(provider, name, None)
                assert value is not issuer, name
                assert getattr(value, "__func__", None) is not issuer, name

    @staticmethod
    def _yahoo_providers():
        from data.providers import YahooFinanceProvider

        return [YahooFinanceProvider()]

    def test_no_public_module_in_the_data_package_exposes_the_issuer(self):
        """Repository-wide guard: a new alias anywhere public fails here."""
        issuer = _issuer()
        offenders = []
        for module_name in (
            "data",
            "data.providers",
            "data.acquisition",
            "data.normalizer",
            "data.validator",
            "data.models",
            "data.ttm_integrity",
            "data.bank_registry",
            "data.reconciliation",
        ):
            module = importlib.import_module(module_name)
            for name, value in vars(module).items():
                if value is issuer or getattr(value, "__func__", None) is issuer:
                    offenders.append(f"{module_name}.{name}")
        assert offenders == []


# ---------------------------------------------------------------------------
# D — the T373 reproduction
# ---------------------------------------------------------------------------
class TestFreshClaimAfterMutationIsImpossible:
    def test_the_public_route_is_gone(self):
        """Step 4 of the attack no longer resolves to a callable issuer."""
        with pytest.raises(ImportError):
            from data.providers import open_claim  # noqa: F401

    def test_mutated_claim_cannot_be_reissued_and_does_not_seal(self):
        data = _mutate_quarters_and_ttm(_model_input())
        # T373 step 4: mint a fresh claim through the public provider module.
        with pytest.raises(ImportError):
            from data.providers import open_claim  # noqa: F401

        # Step 5: the *original* pending claim no longer covers the data, and
        # there is no way to issue another one from public code.
        assert finalize(data) is None
        assert not is_production_acquisition(acquisition_of(data))

    def test_mutated_claim_cannot_reach_solved(self):
        data = _mutate_quarters_and_ttm(_model_input())
        result = _run(data)
        checks = _checks(result)
        assert result.status is not SolverStatus.SOLVED
        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
        assert checks.get("trusted_acquisition") is False
        assert result.breakdown.get("implied_revenue_cagr") is None
        assert result.breakdown.get("rejected_implied_revenue_cagr") is not None

    def test_mutated_record_without_any_claim_gets_no_authority(self):
        """No claim at all: the demo ceiling applies, never production authority."""
        data = _mutate_quarters_and_ttm(_provider_shaped_record())
        record = finalize(data)
        assert record is None or not is_production_acquisition(record)
        assert not is_production_acquisition(acquisition_of(data))
        result = _run(data)
        assert result.status is not SolverStatus.SOLVED
        assert _checks(result).get("trusted_acquisition") is False


# ---------------------------------------------------------------------------
# E — the genuine provider path still seals and still solves
# ---------------------------------------------------------------------------
class TestGenuineProviderStillWorks:
    def test_provider_claim_seals_as_production(self):
        data = _model_input()
        record = finalize(data)
        assert record is not None and not record.pending
        assert record.kind == ACQUISITION_PROVIDER
        assert is_production_acquisition(record)
        assert is_production_acquisition(acquisition_of(data))

    def test_qualified_provider_record_still_reaches_solved(self):
        """The existing qualified fixture: the positive control must not move."""
        data = _model_input()
        finalize(data)
        result = _run(data)
        assert result.status is SolverStatus.SOLVED
        assert _checks(result).get("trusted_acquisition") is True
        assert result.breakdown.get("implied_revenue_cagr") is not None


# ---------------------------------------------------------------------------
# F / G / H — T372 and preparation regressions, re-asserted here
# ---------------------------------------------------------------------------
class TestRetainedProtections:
    def test_owner_mutation_at_seal_is_still_refused(self):
        data = _mutate(_model_input())
        assert finalize(data) is None
        assert _run(data).status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED

    def test_canonical_preparation_still_seals(self):
        raw = _provider_shaped_record()
        from data._provider_authority import open_claim

        open_claim(raw, provider="test-fixture", detail="t374-prepare")
        prepared = DataValidator.validate(FinancialNormalizer.normalize_all(raw))
        record = finalize(prepared)
        assert record is not None and not record.pending
        assert is_production_acquisition(record)

    def test_second_finalize_returns_the_same_seal(self):
        """One claim, one seal: a repeat call reports the seal, it does not mint one."""
        data = _model_input()
        first = finalize(data)
        second = finalize(data)
        assert first is not None and second is not None
        assert second.data_fingerprint == first.data_fingerprint
        assert second.mac == first.mac
        assert is_production_acquisition(second)

    def test_copy_of_a_sealed_record_keeps_authority_only_at_the_same_identity(self):
        """T368 roundtrip: identical bytes are the same data; a decode that differs is not."""
        data = _model_input()
        assert finalize(data) is not None
        same = copy.deepcopy(data)
        assert is_production_acquisition(acquisition_of(same))
        mutated = copy.deepcopy(data)
        mutated.ttm.revenue = float(mutated.ttm.revenue) * 1.01
        assert not is_production_acquisition(acquisition_of(mutated))

    def test_roundtrip_adoption_requires_the_exact_fingerprint(self):
        """Serialization replay: a decode only re-acquires at the same identity."""
        data = _model_input()
        assert finalize(data) is not None
        assert adopt_roundtrip(copy.deepcopy(data), provider="test-fixture") is not None
        tampered = copy.deepcopy(data)
        tampered.ttm.revenue = float(tampered.ttm.revenue) * 1.01
        assert adopt_roundtrip(tampered, provider="test-fixture") is None
        assert not is_production_acquisition(acquisition_of(tampered))
