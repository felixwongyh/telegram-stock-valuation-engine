"""T370 — the public provider-issuance bypass (T369 / F-4.1).

T369 showed that ``data.acquisition.open_pending_claim`` was an ordinary public
function: an application caller could import it, open a *provider* claim on
synthetic-derived fabricated data, call ``finalize`` and hold production
authority. The same review found the qualification-facts projection covered only
four of the fourteen fields a TTM is built from.

What this module asserts, against the real model and the real final gate:

* A — ``from data.acquisition import open_pending_claim`` fails.
* B — no publicly reachable entry point mints production authority, and the
  issuance point itself refuses a caller that is not the provider seam.
* C — synthetic-derived fabricated data cannot become a trusted production
  acquisition, and cannot reach SOLVED.
* D — ``finalize`` cannot turn a caller-made (or copied) pending claim into a
  production MAC.
* E — a genuine provider acquisition still seals and still SOLVEs.
* F — the documented cache round trip still works, untrusted cache bytes still
  cannot self-authorise, and neither claim nor finalize bypasses cache trust.
* G — the widened facts projection binds every consumed value, so altering one
  that the old four-field projection ignored is refused.

Threat boundary (documented, not glossed): code with unrestricted import rights
inside this interpreter can import ``data._provider_authority`` and mint a claim.
No pure-Python mechanism separates library code from an attacker in the same
process. What is guaranteed is that the *documented application surface* has no
issuance primitive, the issuance point checks its caller, and a sealed record is
cryptographically bound to the data and the facts it was issued for.
"""

from __future__ import annotations

import copy
import inspect

import pytest

from config import SolverStatus
from data import SyntheticDataProvider
from data import acquisition
from data.acquisition import (
    ACQUISITION_PROVIDER,
    ACQUISITION_SYNTHETIC,
    TRUSTED_SNAPSHOT_ENV,
    FREEZE_ENV,
    acquisition_of,
    adopt_declared_snapshot,
    finalize,
    project_facts,
    record_synthetic,
)
from data.ttm_integrity import TTM_SUMMED_FIELDS
from models.reverse_dcf import ReverseDCFModel
from tests._production_shape import (
    QUARTER_ENDS,
    as_provider_record,
    genuine_evidence,
    production_shaped,
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _synthetic_record():
    return SyntheticDataProvider().get_financial_data("AAPL")


def _value(data):
    """Run the real production model on ``data``."""
    from types import SimpleNamespace

    profile = SimpleNamespace(
        business_type="MatureTech",
        is_financial_institution=False,
        is_reit=False,
    )
    return ReverseDCFModel().calculate(data, profile)


def _checks(result):
    return (result.breakdown.get("solved_eligibility") or {}).get("checks", {})


def _gate(evidence):
    from analysis.final_qualification import _authenticity_evidence_problem

    return _authenticity_evidence_problem({"evidence": evidence})


def _fabricated_dataset():
    """T369's construction: synthetic output plus fabricated quarterly rows."""
    data = production_shaped(_synthetic_record(), register=False)
    for row in data.quarterly_income:
        row.revenue = float(row.revenue or 0.0) * 1.5
        row.operating_cash_flow = float(row.operating_cash_flow or 0.0) * 1.5
        row.capex = float(row.capex or 0.0) * 1.5
        row.free_cash_flow = float(row.free_cash_flow or 0.0) * 1.5
    data.ttm.revenue = sum(float(r.revenue or 0.0) for r in data.quarterly_income)
    data.ttm.operating_cash_flow = sum(
        float(r.operating_cash_flow or 0.0) for r in data.quarterly_income
    )
    data.ttm.capex = sum(float(r.capex or 0.0) for r in data.quarterly_income)
    data.ttm.free_cash_flow = sum(
        float(r.free_cash_flow or 0.0) for r in data.quarterly_income
    )
    return data


def _pending_record_for(data):
    """The pending record the seam opened for ``data`` (attacker's stolen copy)."""
    from data._provider_authority import open_claim

    open_claim(data, provider="yahoo", detail="t370-pending")
    stored = acquisition._stored(data)  # noqa: SLF001 - emulates the attacker
    assert stored is not None and stored.pending
    return stored


@pytest.fixture(scope="module")
def genuine_record():
    return as_provider_record(
        production_shaped(_synthetic_record(), register=False), detail="t370-genuine"
    )


@pytest.fixture
def snapshot_env(monkeypatch):
    def _set(frozen: bool = True, trusted: bool = True) -> None:
        monkeypatch.setenv(FREEZE_ENV, "1" if frozen else "0")
        monkeypatch.setenv(TRUSTED_SNAPSHOT_ENV, "1" if trusted else "0")

    return _set


# ---------------------------------------------------------------------------
# A. the public import must fail
# ---------------------------------------------------------------------------
class TestPublicImportFails:
    def test_explicit_public_import_raises(self):
        with pytest.raises(ImportError):
            exec(  # noqa: S102 - the import *is* the assertion
                "from data.acquisition import open_pending_claim"
            )

    def test_the_name_is_gone_from_the_module(self):
        assert not hasattr(acquisition, "open_pending_claim")
        assert "open_pending_claim" not in acquisition.__all__

    def test_star_import_offers_no_issuance_primitive(self):
        namespace: dict = {}
        exec("from data.acquisition import *", namespace)  # noqa: S102
        for name in namespace:
            if name.startswith("__"):
                continue
            attribute = namespace[name]
            assert not (
                inspect.isfunction(attribute) and "claim" in name.lower()
            ), f"star import exposed an issuance primitive: {name}"


# ---------------------------------------------------------------------------
# B. no public entry point mints production authority
# ---------------------------------------------------------------------------
class TestNoPublicIssuance:
    def test_the_issuance_point_refuses_a_caller_without_the_capability(self):
        data = production_shaped(_synthetic_record(), register=False)

        with pytest.raises(PermissionError):
            acquisition._issue_pending(data, provider="yahoo")  # noqa: SLF001
        with pytest.raises(PermissionError):
            acquisition._issue_pending(  # noqa: SLF001
                data, provider="yahoo", capability=object()
            )
        assert acquisition_of(data).is_production is False

    def test_record_synthetic_grants_no_production_authority(self):
        data = production_shaped(_synthetic_record(), register=False)
        record_synthetic(data, provider="fixture", detail="demo")
        sealed = finalize(data)

        assert sealed is not None and sealed.kind == ACQUISITION_SYNTHETIC
        assert acquisition_of(data).is_production is False
        assert _value(data).status is not SolverStatus.SOLVED

    def test_finalize_alone_grants_nothing_without_a_claim(self):
        data = production_shaped(_synthetic_record(), register=False)
        object.__delattr__(data, acquisition._RECORD_ATTR)  # noqa: SLF001

        assert finalize(data) is None
        assert acquisition_of(data).is_production is False

    def test_every_public_callable_is_a_predicate_reader_or_demo_writer(self):
        """The public surface may read, seal and record demo origin - not mint."""
        allowed = {
            "record_synthetic",       # demo origin only
            "finalize",              # seals a claim this process issued
            "adopt_roundtrip",       # only fingerprints this process sealed
            "adopt_declared_snapshot",  # enforces the operator decision
        }
        for name in acquisition.__all__:
            attribute = getattr(acquisition, name)
            if not inspect.isfunction(attribute):
                continue
            assert name in allowed or name.startswith(
                ("is_", "data_", "facts_", "project_", "qualification_",
                 "verify_", "describe", "acquisition_", "operator_")
            ), f"unexpected public function on the acquisition surface: {name}"


# ---------------------------------------------------------------------------
# C. synthetic-derived fabricated data
# ---------------------------------------------------------------------------
class TestSyntheticDerivedFabrication:
    def test_public_claim_then_finalize_cannot_authorise_fabricated_rows(self):
        data = _fabricated_dataset()

        # What T369 did: import the public claim function and use it.
        with pytest.raises(ImportError):
            exec("from data.acquisition import open_pending_claim")  # noqa: S102
        with pytest.raises(PermissionError):
            acquisition._issue_pending(data, provider="yahoo")  # noqa: SLF001

        # Whatever ``finalize`` does with the inherited *demo* claim, it can
        # never produce production authority.
        sealed = finalize(data)
        assert sealed is None or sealed.kind == ACQUISITION_SYNTHETIC
        record = acquisition_of(data)
        assert record.is_production is False

        result = _value(data)
        assert result.status is not SolverStatus.SOLVED
        assert _checks(result).get("trusted_acquisition") is False

    def test_fabricated_rows_with_a_stolen_pending_claim_are_refused(self):
        donor = production_shaped(_synthetic_record(), register=False)
        pending = _pending_record_for(donor)

        victim = _fabricated_dataset()
        object.__setattr__(victim, acquisition._RECORD_ATTR, pending)  # noqa: SLF001

        assert finalize(victim) is None
        assert acquisition_of(victim).is_production is False
        assert _value(victim).status is not SolverStatus.SOLVED

    def test_relabelled_source_does_not_help(self):
        data = _fabricated_dataset()
        data.source = "Yahoo Finance (Real)"

        assert acquisition_of(data).is_production is False
        assert _value(data).status is not SolverStatus.SOLVED


# ---------------------------------------------------------------------------
# D. direct finalize cannot mint a production MAC
# ---------------------------------------------------------------------------
class TestDirectFinalize:
    def test_a_copied_pending_record_cannot_seal_different_data(self):
        donor = production_shaped(_synthetic_record(), register=False)
        pending = _pending_record_for(donor)

        victim = production_shaped(_synthetic_record(), register=False)
        victim.ttm.revenue = (victim.ttm.revenue or 0.0) + 1.0  # not the donor's data
        object.__setattr__(victim, acquisition._RECORD_ATTR, copy.copy(pending))  # noqa: SLF001

        assert finalize(victim) is None
        assert acquisition_of(victim).is_production is False

    def test_a_claim_does_travel_with_a_byte_identical_copy(self):
        """Documented: the claim is bound to the *data*, so a faithful copy seals.

        Nothing is gained: the sealed record still describes the provider's own
        data. Only content the claim was not issued for is refused.
        """
        donor = production_shaped(_synthetic_record(), register=False)
        pending = _pending_record_for(donor)
        copy_of_donor = copy.deepcopy(donor)

        sealed = finalize(copy_of_donor)

        assert sealed is not None and sealed.is_production is True
        assert acquisition_of(copy_of_donor).is_production is True
        assert pending.ticket

    def test_a_pending_record_cannot_be_sealed_twice(self):
        donor = production_shaped(_synthetic_record(), register=False)
        pending = _pending_record_for(donor)
        assert finalize(donor) is not None  # consumes the ticket

        victim = production_shaped(_synthetic_record(), register=False)
        object.__setattr__(victim, acquisition._RECORD_ATTR, pending)  # noqa: SLF001

        assert finalize(victim) is None

    def test_a_pending_record_without_a_ticket_is_refused(self):
        data = production_shaped(_synthetic_record(), register=False)
        pending = _pending_record_for(data)
        object.__setattr__(pending, "ticket", "")

        assert finalize(data) is None
        assert acquisition_of(data).is_production is False

    def test_the_gate_refuses_evidence_without_a_production_record(self):
        evidence = genuine_evidence()
        evidence["acquisition"] = {"kind": ACQUISITION_PROVIDER, "provider": "yahoo"}

        code, _ = _gate(evidence)
        assert code == "ACQUISITION_NOT_PRODUCTION"


# ---------------------------------------------------------------------------
# E. positive control
# ---------------------------------------------------------------------------
class TestPositiveControl:
    def test_genuine_provider_acquisition_still_seals_and_solves(self, genuine_record):
        record = acquisition_of(genuine_record)

        assert record.kind == ACQUISITION_PROVIDER
        assert record.is_production is True
        assert record.facts_fingerprint

        result = _value(genuine_record)
        assert result.status is SolverStatus.SOLVED
        assert _checks(result).get("trusted_acquisition") is True

    def test_the_gate_accepts_the_matching_evidence(self):
        assert _gate(genuine_evidence()) is None

    def test_the_record_round_trips_through_the_cache(self, genuine_record, monkeypatch, tmp_path, snapshot_env):
        from data.providers import YahooFinanceProvider

        snapshot_env(frozen=True, trusted=True)
        provider = YahooFinanceProvider()
        monkeypatch.setattr(provider, "_cache_dir", str(tmp_path))
        monkeypatch.setattr(provider, "cache_enabled", True)
        provider._cache_write("AAPL", genuine_record)

        restored = provider._cache_read("AAPL")

        assert restored is not None
        assert acquisition_of(restored).is_production is True
        assert _value(restored).status is SolverStatus.SOLVED


# ---------------------------------------------------------------------------
# F. cache controls
# ---------------------------------------------------------------------------
class TestCacheControls:
    def test_documented_round_trip_keeps_authority(self, genuine_record):
        assert acquisition_of(copy.deepcopy(genuine_record)).is_production is True

    def test_public_claim_and_finalize_cannot_bypass_cache_trust(
        self, genuine_record, monkeypatch, tmp_path
    ):
        import json
        from pathlib import Path

        from data.providers import YahooFinanceProvider

        monkeypatch.delenv(TRUSTED_SNAPSHOT_ENV, raising=False)
        monkeypatch.setenv(FREEZE_ENV, "1")
        provider = YahooFinanceProvider()
        monkeypatch.setattr(provider, "_cache_dir", str(tmp_path))
        monkeypatch.setattr(provider, "cache_enabled", True)
        provider._cache_write("AAPL", genuine_record)
        # Make the cached bytes describe data this process never sealed, so the
        # fingerprint is not one adoption may reuse.
        path = Path(provider._cache_path("AAPL"))
        blob = json.loads(path.read_text(encoding="utf-8"))
        blob["payload"]["ttm"]["revenue"] = 4242.0
        path.write_text(json.dumps(blob), encoding="utf-8")

        with pytest.raises(ImportError):
            exec("from data.acquisition import open_pending_claim")  # noqa: S102

        reader = YahooFinanceProvider()
        monkeypatch.setattr(reader, "_cache_dir", str(tmp_path))
        monkeypatch.setattr(reader, "cache_enabled", True)
        read = reader._cache_read("AAPL")

        assert read is None or acquisition_of(read).is_production is False

    def test_untrusted_cache_bytes_cannot_self_authorise(self, genuine_record, monkeypatch, tmp_path):
        import json
        from pathlib import Path

        from data.providers import YahooFinanceProvider

        provider = YahooFinanceProvider()
        monkeypatch.setattr(provider, "_cache_dir", str(tmp_path))
        monkeypatch.setattr(provider, "cache_enabled", True)
        provider._cache_write("AAPL", genuine_record)
        path = Path(provider._cache_path("AAPL"))
        blob = json.loads(path.read_text(encoding="utf-8"))
        blob["payload"]["ttm"]["revenue"] = 4242.0
        path.write_text(json.dumps(blob), encoding="utf-8")

        monkeypatch.delenv(TRUSTED_SNAPSHOT_ENV, raising=False)
        monkeypatch.setenv(FREEZE_ENV, "1")
        reader = YahooFinanceProvider()
        monkeypatch.setattr(reader, "_cache_dir", str(tmp_path))
        monkeypatch.setattr(reader, "cache_enabled", True)
        read = reader._cache_read("AAPL")

        assert read is None or acquisition_of(read).is_production is False

    def test_declared_snapshot_needs_the_operator_decision(self, snapshot_env, monkeypatch):
        monkeypatch.delenv(TRUSTED_SNAPSHOT_ENV, raising=False)
        data = production_shaped(_synthetic_record(), register=False)
        assert adopt_declared_snapshot(data, provider="yahoo") is None

        snapshot_env(frozen=True, trusted=True)
        assert adopt_declared_snapshot(data, provider="yahoo") is not None


# ---------------------------------------------------------------------------
# G. facts completeness
# ---------------------------------------------------------------------------
def test_the_normalizer_and_the_projection_share_one_field_list():
    """Drift guard (supplement to the behavioural tests above).

    The projection binds ``TTM_SUMMED_FIELDS``; if the normalizer ever grows a
    summed field without joining that constant, the projection would silently
    stop covering a consumed value. The behaviour tests cannot see a field the
    fixtures never populate, so the wiring itself is asserted here.
    """
    from data import normalizer as normalizer_module
    from data.models import FinancialStatement
    from data.normalizer import FinancialNormalizer
    from data.ttm_integrity import TTM_SUMMED_FIELDS

    # Wiring: the normalizer must consume the shared constant, not a private copy.
    assert "TTM_SUMMED_FIELDS" in inspect.getsource(normalizer_module)

    # Behaviour: every declared field really is summed over the four quarters.
    quarters = [
        FinancialStatement(
            period_end=end,
            period_type="quarterly",
            **{name: 1.0 for name in TTM_SUMMED_FIELDS},
        )
        for end in ("2026-06-30", "2026-09-30", "2026-12-31", "2027-03-31")
    ]
    ttm = FinancialNormalizer.compute_ttm_from_quarters(quarters)

    assert ttm is not None
    for name in TTM_SUMMED_FIELDS:
        assert getattr(ttm, name) == 4.0, name


class TestFactsCompleteness:
    def test_the_projection_binds_every_field_a_ttm_is_built_from(self, genuine_record):
        record = acquisition_of(genuine_record)
        import json

        facts = json.loads(record.facts_json)

        assert set(TTM_SUMMED_FIELDS) <= set(facts["ttm"])
        assert "eps" in facts["ttm"]
        assert len(facts["quarters"]) == 4
        for row in facts["quarters"]:
            assert set(TTM_SUMMED_FIELDS) <= set(row["values"])
            assert row["period_end"]
            assert "period_type" in row
        assert facts["window_end"]
        assert facts["shares"] is not None

    def test_a_consumed_value_outside_the_old_four_fields_is_bound(self):
        """``gross_profit`` was not in the old projection; it is now."""
        evidence = genuine_evidence()
        rows = [dict(row) for row in evidence["ttm_recompute"]["rows"]]
        rows[0] = dict(
            rows[0],
            values=dict(rows[0]["values"], gross_profit=1.0),
        )
        tampered = dict(
            evidence,
            ttm_recompute=dict(evidence["ttm_recompute"], rows=rows),
        )

        code, _ = _gate(tampered)
        assert code == "ACQUISITION_FACTS_MISMATCH"

    def test_altering_a_consumed_ttm_value_is_refused(self):
        evidence = genuine_evidence()
        reported = dict(evidence["ttm_recompute"]["reported"])
        reported["operating_income"] = (reported.get("operating_income") or 0.0) + 1.0
        tampered = dict(
            evidence,
            ttm_recompute=dict(evidence["ttm_recompute"], reported=reported),
        )

        code, _ = _gate(tampered)
        assert code == "ACQUISITION_FACTS_MISMATCH"

    def test_missing_and_zero_are_distinct_facts(self):
        rows = [
            {"period_end": end, "period_type": "quarterly", "values": {"revenue": 10.0}}
            for end in QUARTER_ENDS
        ]
        missing = project_facts(rows=rows, reported={"revenue": None}, shares=1.0)
        zero = project_facts(rows=rows, reported={"revenue": 0.0}, shares=1.0)

        assert missing["ttm"]["revenue"] is None
        assert zero["ttm"]["revenue"] == 0.0
        from data.acquisition import facts_fingerprint

        assert facts_fingerprint(missing) != facts_fingerprint(zero)

    def test_the_share_count_is_bound(self):
        evidence = genuine_evidence()
        share = dict(evidence["share_count"], consumed=evidence["share_count"]["consumed"] + 1.0)
        tampered = dict(evidence, share_count=share)

        code, _ = _gate(tampered)
        assert code == "ACQUISITION_FACTS_MISMATCH"

    def test_a_post_seal_change_to_a_non_core_field_revokes_authority(self, genuine_record):
        data = copy.deepcopy(genuine_record)
        data.ttm.gross_profit = (data.ttm.gross_profit or 0.0) + 1.0

        assert acquisition_of(data).is_production is False
        assert _value(data).status is not SolverStatus.SOLVED

    def test_the_model_evidence_carries_the_widened_facts(self, genuine_record):
        result = _value(genuine_record)
        evidence = result.breakdown["solved_eligibility"]["evidence"]
        recompute = evidence["ttm_recompute"]

        assert set(recompute["values_fields"]) == set(TTM_SUMMED_FIELDS)
        for row in recompute["rows"]:
            assert set(TTM_SUMMED_FIELDS) <= set(row["values"])
        assert "eps" in recompute["reported"]
