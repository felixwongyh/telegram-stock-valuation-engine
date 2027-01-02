"""T368 — acquisition authority: public surface, snapshot trust, facts binding.

T367 demonstrated four ways to reach production authority without a controlled
acquisition:

* ``T367-1`` - ``from data.acquisition import PROVIDER_CAPABILITY, claim`` was an
  ordinary import of the public module, and it minted provider authority for any
  object it was handed.
* ``T367-2/4`` - ``adopt_declared_snapshot`` granted authority on its own; the
  operator decision was enforced only by the provider's wrapper.
* ``T367-3`` - ``field_provenance`` was excluded from the bound identity even
  though ``ttm_construction_provenance()`` and SOLVED eligibility read it.
* ``T367-5`` - the final gate verified the record's MAC but never compared it
  with the facts in the evidence, so a record issued for dataset A authorised a
  self-consistent fabrication describing dataset B.

These tests drive the real repository, model and gate. They assert outcomes.

Threat boundary, stated once: none of this stops arbitrary code with unrestricted
import rights inside this interpreter (it can import ``data._provider_authority``
and claim invented data). What it does guarantee is that the *public* API cannot
mint authority, that the operator decision is enforced inside the operation that
grants it, and that no record - genuine or replayed - authorises evidence it was
not sealed to.
"""

from __future__ import annotations

import copy

import pytest

from config import DataSource, SolverStatus
from data import acquisition
from data import SyntheticDataProvider
from data.acquisition import (
    ACQUISITION_PROVIDER,
    ACQUISITION_SYNTHETIC,
    TRUSTED_SNAPSHOT_ENV,
    FREEZE_ENV,
    acquisition_of,
    adopt_declared_snapshot,
    facts_fingerprint,
    finalize,
    is_production_acquisition,
    qualification_facts,
    record_synthetic,
    verify_serialized,
)
from data.providers import YahooFinanceProvider
from data.provenance import DataAvailability, DataOriginType, FieldProvenance
from models.reverse_dcf import ReverseDCFModel
from tests._production_shape import (
    as_provider_record,
    genuine_evidence,
    production_shaped,
    serialized_acquisition,
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _synthetic_record():
    return SyntheticDataProvider().get_financial_data("AAPL")


def _genuine_record():
    """A provider-shaped record with a genuine four-quarter TTM, sealed now."""
    return as_provider_record(
        production_shaped(_synthetic_record(), register=False), detail="t368-genuine"
    )


def _value(data):
    """Run the real production model on ``data``."""
    from types import SimpleNamespace

    profile = SimpleNamespace(
        business_type="MatureTech",
        is_financial_institution=False,
        is_reit=False,
    )
    return ReverseDCFModel().calculate(data, profile)


def _gate(evidence):
    """Ask the real final gate to accept the serialized evidence (or refuse it)."""
    from analysis.final_qualification import _authenticity_evidence_problem

    return _authenticity_evidence_problem({"evidence": evidence})


@pytest.fixture(scope="module")
def genuine_record():
    return _genuine_record()


@pytest.fixture
def snapshot_env(monkeypatch):
    """Set the operator declaration the way a deployment would."""

    def _set(frozen: bool = True, trusted: bool = True) -> None:
        monkeypatch.setenv(FREEZE_ENV, "1" if frozen else "0")
        monkeypatch.setenv(TRUSTED_SNAPSHOT_ENV, "1" if trusted else "0")

    return _set


# ---------------------------------------------------------------------------
# 1-2. the public module cannot mint provider authority (T367-1)
# ---------------------------------------------------------------------------
class TestPublicSurfaceCannotMintAuthority:
    def test_the_public_module_exports_no_capability_and_no_claim(self):
        """An ordinary import of ``data.acquisition`` must find nothing to call."""
        for name in ("PROVIDER_CAPABILITY", "ProviderCapability", "claim"):
            assert not hasattr(acquisition, name)
            assert name not in acquisition.__all__

    def test_importing_the_capability_from_the_public_module_fails(self):
        with pytest.raises(ImportError):
            exec("from data.acquisition import PROVIDER_CAPABILITY")  # noqa: S102

    def test_a_caller_cannot_open_a_production_claim(self):
        """A caller holding data still has no way to become the provider."""
        data = production_shaped(_synthetic_record(), register=False)

        assert not hasattr(acquisition, "claim")
        with pytest.raises(AttributeError):
            acquisition.claim(data, provider="yahoo")  # type: ignore[attr-defined]
        assert acquisition_of(data).kind != ACQUISITION_PROVIDER
        assert acquisition_of(data).is_production is False

    def test_synthetic_origin_stays_distinct_from_production(self):
        data = production_shaped(_synthetic_record(), register=False)
        record_synthetic(data, provider="fixture", detail="demo")
        finalize(data)

        record = acquisition_of(data)
        assert record.kind == ACQUISITION_SYNTHETIC
        assert record.is_production is False


# ---------------------------------------------------------------------------
# 3-4. snapshot adoption requires the operator decision (T367-2 / T367-4)
# ---------------------------------------------------------------------------
class TestSnapshotAdoptionNeedsOperatorTrust:
    def test_direct_adoption_without_the_declaration_grants_nothing(self, monkeypatch):
        """Calling the authority-granting operation directly is not a shortcut."""
        monkeypatch.delenv(TRUSTED_SNAPSHOT_ENV, raising=False)
        monkeypatch.delenv(FREEZE_ENV, raising=False)
        data = production_shaped(_synthetic_record(), register=False)

        assert adopt_declared_snapshot(data, provider="yahoo") is None
        assert acquisition_of(data).is_production is False

        result = _value(data)
        assert result.status is not SolverStatus.SOLVED

    def test_freezing_alone_is_not_trust(self, snapshot_env):
        snapshot_env(frozen=True, trusted=False)
        data = production_shaped(_synthetic_record(), register=False)

        assert adopt_declared_snapshot(data, provider="yahoo") is None

    def test_trust_without_freezing_is_not_trust(self, snapshot_env):
        snapshot_env(frozen=False, trusted=True)
        data = production_shaped(_synthetic_record(), register=False)

        assert adopt_declared_snapshot(data, provider="yahoo") is None

    def test_the_declared_snapshot_qualifies_as_documented(self, snapshot_env):
        snapshot_env(frozen=True, trusted=True)
        data = production_shaped(_synthetic_record(), register=False)

        record = adopt_declared_snapshot(data, provider="yahoo", detail="pinned")
        assert record is not None and record.is_production
        assert _value(data).status is SolverStatus.SOLVED

    def test_cache_contents_cannot_manufacture_the_operator_decision(
        self, monkeypatch, tmp_path
    ):
        """A snapshot on disk stays non-production unless the operator says so."""
        provider = YahooFinanceProvider()
        monkeypatch.setattr(provider, "_cache_dir", str(tmp_path))
        monkeypatch.setattr(provider, "cache_enabled", True)
        data = production_shaped(_synthetic_record(), register=False)
        as_provider_record(data)
        provider._cache_write("AAPL", data)

        # Rewrite the cached numbers: the file still carries a genuine-looking
        # record, but its fingerprint is not one this process sealed, so the bytes
        # cannot vouch for themselves.
        import json
        from pathlib import Path

        path = Path(provider._cache_path("AAPL"))
        blob = json.loads(path.read_text(encoding="utf-8"))
        blob["payload"]["ttm"]["revenue"] = 12345.0
        path.write_text(json.dumps(blob), encoding="utf-8")

        # The operator has not declared the snapshot theirs either.
        monkeypatch.delenv(TRUSTED_SNAPSHOT_ENV, raising=False)
        monkeypatch.setenv(FREEZE_ENV, "1")
        reader = YahooFinanceProvider()
        monkeypatch.setattr(reader, "_cache_dir", str(tmp_path))
        monkeypatch.setattr(reader, "cache_enabled", True)

        read = reader._cache_read("AAPL")
        assert read is None or acquisition_of(read).is_production is False


# ---------------------------------------------------------------------------
# 5-6. field provenance is part of the identity (T367-3)
# ---------------------------------------------------------------------------
class TestProvenanceIsBound:
    def test_mutating_provenance_after_the_seal_revokes_authority(self, genuine_record):
        data = copy.deepcopy(genuine_record)
        assert acquisition_of(data).is_production is True

        data.ttm.field_provenance["revenue"] = FieldProvenance(
            availability=DataAvailability.AVAILABLE,
            origin_type=DataOriginType.IMPUTED,
            derivation_method="relabelled_after_the_fact",
        )

        assert acquisition_of(data).is_production is False
        assert _value(data).status is not SolverStatus.SOLVED

    def test_clearing_provenance_after_the_seal_revokes_authority(self, genuine_record):
        data = copy.deepcopy(genuine_record)
        data.ttm.field_provenance.clear()

        assert acquisition_of(data).is_production is False

    def test_annual_only_ttm_cannot_be_qualified_by_clearing_provenance(self):
        """Removing the stamps does not turn an annual figure into a quarter sum."""
        data = production_shaped(_synthetic_record(), register=False)
        as_provider_record(data)
        # No quarterly rows to recompute from: the four-quarter claim is unproven
        # whatever the sidecar says.
        data.quarterly_income = []
        as_provider_record(data, detail="annual-only")

        before = _value(copy.deepcopy(data))
        data.ttm.field_provenance.clear()
        after = _value(copy.deepcopy(data))

        assert before.status is not SolverStatus.SOLVED
        assert after.status is not SolverStatus.SOLVED

    def test_provenance_round_trips_through_the_cache_serializer(self, genuine_record):
        """Binding provenance must not break a legitimate JSON round trip."""
        blob = YahooFinanceProvider._serialize_data_to_jsonable(genuine_record)
        restored = YahooFinanceProvider._data_from_jsonable(blob)

        from data.acquisition import data_identity

        assert restored is not None
        assert data_identity(restored) == data_identity(genuine_record)

    def test_an_unsupported_provenance_entry_is_unbound(self, genuine_record):
        from data.acquisition import data_identity

        data = copy.deepcopy(genuine_record)
        data.ttm.field_provenance["revenue"] = object()
        assert data_identity(data) is None
        assert acquisition_of(data).is_production is False


# ---------------------------------------------------------------------------
# 7-8. serialized records bind the facts of *their own* dataset (T367-5)
# ---------------------------------------------------------------------------
class TestSerializedFactsBinding:
    def _fabricated_rows(self, evidence):
        """Self-consistent rows that are *not* the ones the record was sealed to."""
        bumped = {
            name: value * 7
            for name, value in evidence["ttm_recompute"]["reported"].items()
        }
        return [
            dict(row, values={name: value * 7 for name, value in row["values"].items()})
            for row in evidence["ttm_recompute"]["rows"]
        ], bumped

    def test_a_record_from_dataset_a_cannot_authorise_dataset_b(self, genuine_record):
        """T367-5 (a): dataset A's genuine record with dataset B's facts block."""
        record = acquisition_of(genuine_record).as_dict()
        assert verify_serialized(record) is None  # genuine MAC

        evidence = dict(genuine_evidence(), acquisition=record)

        code, _ = _gate(evidence)
        assert code == "ACQUISITION_FACTS_MISMATCH"

    def test_fabricated_rows_cannot_hide_behind_the_records_own_facts(self):
        """T367-5 (b): keep the record's facts block, swap the rows it certifies."""
        evidence = genuine_evidence()  # record sealed to these facts
        rows, reported = self._fabricated_rows(evidence)
        fabricated = dict(
            evidence,
            ttm_recompute=dict(
                evidence["ttm_recompute"],
                rows=rows,
                reported=reported,
                totals=dict(reported),
            ),
        )

        code, detail = _gate(fabricated)
        assert code == "ACQUISITION_FACTS_MISMATCH"
        assert "sealed" in detail

    def test_the_evidence_facts_must_hash_to_the_record(self):
        evidence = genuine_evidence()
        evidence["qualification_facts"] = dict(
            evidence["qualification_facts"], shares=999.0
        )

        code, _ = _gate(evidence)
        assert code == "ACQUISITION_FACTS_MISMATCH"

    def test_evidence_without_a_facts_projection_is_refused(self):
        evidence = genuine_evidence()
        evidence.pop("qualification_facts")

        code, _ = _gate(evidence)
        assert code == "ACQUISITION_FACTS_MISSING"

    def test_a_serialized_record_without_facts_cannot_authorise(self):
        payload = serialized_acquisition(tamper={"facts_fingerprint": ""})
        evidence = dict(genuine_evidence(), acquisition=payload)

        code, _ = _gate(evidence)
        assert code == "ACQUISITION_FACTS_MISSING"

    def test_replaying_a_record_from_another_run_fails_closed(self):
        """A record whose facts do not describe this evidence is refused."""
        other_facts = qualification_facts(_synthetic_record())
        payload = serialized_acquisition(facts=other_facts)
        evidence = dict(genuine_evidence(), acquisition=payload)

        code, _ = _gate(evidence)
        assert code == "ACQUISITION_FACTS_MISMATCH"

    def test_the_matching_dataset_is_accepted(self):
        assert _gate(genuine_evidence()) is None


# ---------------------------------------------------------------------------
# 10-11. copies, mutations and the honest positive control
# ---------------------------------------------------------------------------
class TestCopiesAndPositiveControl:
    def test_deep_copy_mutation_invalidates_authority(self, genuine_record):
        data = copy.deepcopy(genuine_record)
        data.market.current_price = data.market.current_price * 0.5

        assert acquisition_of(data).is_production is False
        assert _value(data).status is not SolverStatus.SOLVED

    def test_an_unchanged_deep_copy_keeps_authority(self, genuine_record):
        clone = copy.deepcopy(genuine_record)
        assert acquisition_of(clone).is_production is True
        assert _value(clone).status is SolverStatus.SOLVED

    def test_genuine_unchanged_provider_acquisition_still_solves(self, genuine_record):
        result = _value(genuine_record)

        assert result.status is SolverStatus.SOLVED
        checks = (result.breakdown.get("solved_eligibility") or {}).get("checks", {})
        assert checks.get("trusted_acquisition") is True
        assert is_production_acquisition(acquisition_of(genuine_record)) is True

    def test_relabelling_a_synthetic_record_does_not_help(self):
        data = _synthetic_record()
        data.source = DataSource.YAHOO_FINANCE
        data.ttm.period_end = "TTM(2025-09-30)"

        assert acquisition_of(data).is_production is False
        assert _value(data).status is not SolverStatus.SOLVED


# ---------------------------------------------------------------------------
# 12-13. the earlier fixes stay fixed
# ---------------------------------------------------------------------------
class TestEarlierGuaranteesRemain:
    def test_t331_r2_unsigned_boolean_separation_still_holds(self):
        """The removed unsigned field has not crept back into the capability."""
        from analysis.ttm_production_identity import ProductionTtmCapability
        from dataclasses import fields as dataclass_fields

        names = {f.name for f in dataclass_fields(ProductionTtmCapability)}
        assert "fiscal_progression_ok" not in names

    def test_f3_source_bytes_still_bind_the_segment_evidence(self):
        from data.acquisition import data_fingerprint

        first = production_shaped(_synthetic_record(), register=False)
        second = copy.deepcopy(first)
        second.ttm.revenue = second.ttm.revenue + 1.0

        assert data_fingerprint(first) != data_fingerprint(second)

    def test_capability_record_carries_the_facts_fingerprint(self, genuine_record):
        record = acquisition_of(genuine_record)

        assert record.facts_fingerprint
        assert record.facts_fingerprint == facts_fingerprint(
            qualification_facts(genuine_record)
        )
        assert record.facts_fingerprint in record.as_dict().values()
