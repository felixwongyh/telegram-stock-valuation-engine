"""T366 — F-4 acquisition authority: adversarial regressions.

T365 demonstrated that data a caller created - or a record a caller attached -
could reach ``SOLVED`` by carrying metadata that said "provider". These tests
drive the real production model and the real final gate and assert outcomes, not
helper return values.

The threat model is the one ``data/acquisition`` states: this stops relabelled,
fabricated, decoded, transplanted and copied-then-mutated records. It does not
claim to stop code that imports the module and claims data it invented.

Two boundaries, deliberately different:

* **Derived qualification** (``analysis/sec_evidence_*``) grades *evidence
  quality* from the data. It is a judgement, it is not signed, and no value of it
  can authorise production.
* **Acquisition authority** (``data/acquisition``) is a MAC over the exact
  consumed values, issued only inside a provider call. It is the only thing the
  Gate accepts as "this is a production input".

Residual window, stated rather than hidden: a claim seals on first read, so code
that already holds a genuine claim could mutate the data and have that mutation
sealed. The production pipeline closes that window by sealing at the end of the
trusted preparation path, before any model runs; an outside party cannot obtain
a claim at all.
"""

from __future__ import annotations

import copy
import json

import pytest

from config import DataSource, SolverStatus
from data import SyntheticDataProvider
from data import acquisition
from data.acquisition import (
    ACQUISITION_PROVIDER,
    ACQUISITION_SYNTHETIC,
    AcquisitionRecord,
    acquisition_of,
    finalize,
    is_production_acquisition,
    record_synthetic,
    verify_serialized,
)
from data.providers import YahooFinanceProvider
from models.reverse_dcf import ReverseDCFModel
from models.solved_eligibility import check_solved_eligibility
from tests._production_shape import (
    as_provider_record,
    genuine_evidence,
    production_shaped,
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _synthetic_record():
    return SyntheticDataProvider().get_financial_data("AAPL")


def _genuine_record():
    """A provider-shaped record with a genuine four-quarter TTM, sealed now."""
    return as_provider_record(
        production_shaped(_synthetic_record(), register=False), detail="t366-genuine"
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


def _checks(result):
    return (result.breakdown.get("solved_eligibility") or {}).get("checks", {})


def _gate(evidence, facts=None):
    from analysis.final_qualification import _authenticity_evidence_problem

    return _authenticity_evidence_problem({"evidence": evidence}, facts)


@pytest.fixture(scope="module")
def genuine_record():
    return _genuine_record()


# ---------------------------------------------------------------------------
# 1. fabricated records attached to fabricated data
# ---------------------------------------------------------------------------
class TestFabricatedRecordCannotAuthorise:
    def test_synthetic_data_with_fabricated_quarters_and_attached_record(self):
        """T365 path 1: rewrite the fixture, then attach a provider-shaped record."""
        source = _genuine_record()
        forged = copy.deepcopy(source)
        # Fabricate: inflate revenue, then rebuild the TTM from fabricated rows.
        for stmt in [forged.ttm, *forged.quarterly_income, *forged.annual_income]:
            if stmt is not None and stmt.revenue is not None:
                stmt.revenue = stmt.revenue * 1.5
        forged = production_shaped(forged, register=False)
        forged.source = DataSource.YAHOO_FINANCE
        # Attach the genuine record's visible metadata, as T365 did.
        object.__setattr__(forged, "_acquisition_record", acquisition_of(source))

        result = _value(forged)

        assert result.status is not SolverStatus.SOLVED
        assert _checks(result)["trusted_acquisition"] is False
        assert acquisition_of(forged).is_production is False

    def test_hand_built_record_object_does_not_verify(self, genuine_record):
        """A record cannot be constructed, and one rebuilt field-by-field fails."""
        with pytest.raises(TypeError):
            AcquisitionRecord()

        forged = object.__new__(AcquisitionRecord)
        real = acquisition_of(genuine_record)
        for name in (
            "kind",
            "provider",
            "detail",
            "data_fingerprint",
            "pending",
            "identity_json",
        ):
            object.__setattr__(forged, name, getattr(real, name))
        object.__setattr__(forged, "mac", "0" * 64)

        data = production_shaped(_synthetic_record(), register=False)
        object.__setattr__(data, "_acquisition_record", forged)

        result = _value(data)
        assert result.status is not SolverStatus.SOLVED
        assert acquisition_of(data).is_production is False
        assert verify_serialized(forged.as_dict()) is not None


# ---------------------------------------------------------------------------
# 2. no public path to production authority
# ---------------------------------------------------------------------------
class TestNoPublicIssuance:
    def test_public_synthetic_recorder_never_grants_production(self):
        data = _genuine_record()
        record_synthetic(data, provider="synthetic", detail="relabel attempt")
        finalize(data)

        assert acquisition_of(data).kind == ACQUISITION_SYNTHETIC
        assert acquisition_of(data).is_production is False
        assert _value(data).status is not SolverStatus.SOLVED
        # T368 / T367-1: the public module no longer offers a claim at all, so
        # the old capability check has nothing to raise from - the boundary moved
        # to "the name does not exist".
        assert not hasattr(acquisition, "claim")
        assert not hasattr(acquisition, "PROVIDER_CAPABILITY")

    def test_eligibility_api_rejects_a_boolean_shaped_acquisition(self):
        """The serialized record must verify; ``kind="provider"`` is not evidence."""
        from tests.test_t364_period_requirements_and_acquisition import (
            _eligibility_kwargs,
        )

        forged = {"kind": ACQUISITION_PROVIDER, "provider": "yahoo", "detail": "x"}
        assert verify_serialized(forged) is not None

        kwargs = _eligibility_kwargs()
        assert check_solved_eligibility(**kwargs).ok is False  # baseline: no record
        kwargs["acquisition"] = forged
        assert check_solved_eligibility(**kwargs).ok is False


# ---------------------------------------------------------------------------
# 3-5. binding to the exact data
# ---------------------------------------------------------------------------
class TestExactDataBinding:
    def test_deep_copied_record_mutated_after_acquisition_cannot_solve(self, genuine_record):
        """A copy keeps the seal; changing a consumed value must break it."""
        mutated = copy.deepcopy(genuine_record)
        mutated.market.current_price = mutated.market.current_price * 0.25

        assert acquisition_of(mutated).is_production is False
        assert _value(mutated).status is not SolverStatus.SOLVED

    def test_genuine_record_copied_onto_different_data_cannot_solve(self, genuine_record):
        """Transplanting the record: the fingerprint belongs to other data."""
        other = production_shaped(_synthetic_record(), register=False)
        other.market.current_price = other.market.current_price * 0.5
        object.__setattr__(other, "_acquisition_record", acquisition_of(genuine_record))

        assert acquisition_of(other).is_production is False
        assert _value(other).status is not SolverStatus.SOLVED

    def test_unchanged_deep_copy_keeps_authority(self, genuine_record):
        """Documented policy: a copy of the same data is the same data."""
        clone = copy.deepcopy(genuine_record)
        assert acquisition_of(clone).is_production is True
        assert _value(clone).status is SolverStatus.SOLVED


# ---------------------------------------------------------------------------
# 6-7. JSON / cache round-trip
# ---------------------------------------------------------------------------
class TestCacheAndJsonRoundTrip:
    def _blob(self, data):
        return YahooFinanceProvider._serialize_data_to_jsonable(data)

    def test_unmodified_decode_carries_no_authority(self, genuine_record):
        """Decoding is not acquiring: a JSON round-trip of genuine data is inert."""
        decoded = YahooFinanceProvider._data_from_jsonable(self._blob(genuine_record))

        assert decoded is not None
        assert acquisition_of(decoded).is_production is False
        assert _value(decoded).status is not SolverStatus.SOLVED

    def test_modified_cache_payload_cannot_solve(self, genuine_record):
        blob = self._blob(genuine_record)
        blob["payload"]["ttm"]["revenue"] = blob["payload"]["ttm"]["revenue"] * 2.0

        decoded = YahooFinanceProvider._data_from_jsonable(blob)
        assert decoded is not None
        assert acquisition_of(decoded).is_production is False
        assert _value(decoded).status is not SolverStatus.SOLVED

    def test_self_supplied_digest_in_cache_payload_is_ignored(self, genuine_record):
        """A digest inside caller-writable cache data proves nothing about origin."""
        real = acquisition_of(genuine_record)
        blob = self._blob(genuine_record)
        blob["acquisition"] = dict(
            real.as_dict(), detail="self-declared", mac="deadbeef"
        )
        blob["payload"]["ttm"]["revenue"] = blob["payload"]["ttm"]["revenue"] * 3.0

        decoded = YahooFinanceProvider._data_from_jsonable(blob)
        assert decoded is not None
        assert acquisition_of(decoded).is_production is False
        assert verify_serialized(blob["acquisition"]) is not None
        assert _value(decoded).status is not SolverStatus.SOLVED

    def test_same_process_cache_roundtrip_keeps_authority(self, tmp_path, genuine_record):
        """Legitimate caching: data this process acquired reads back as acquired."""
        provider = YahooFinanceProvider(cache_enabled=False)
        provider._cache_dir = str(tmp_path)
        provider.cache_enabled = True
        provider._cache_write("AAPL", genuine_record)

        read = provider._cache_read("AAPL")

        assert read is not None
        assert acquisition_of(read).is_production is True
        assert _value(read).status is SolverStatus.SOLVED

    def test_cold_cache_without_operator_declaration_is_not_authority(
        self, tmp_path, genuine_record, monkeypatch
    ):
        """A cache file holding data this process never acquired is not evidence."""
        from data.providers import resolve_snapshot_id

        foreign = copy.deepcopy(genuine_record)  # not what this process acquired
        for stmt in [foreign.ttm, *foreign.quarterly_income]:
            if stmt is not None and stmt.revenue is not None:
                stmt.revenue = stmt.revenue * 1.75
        path = tmp_path / f"AAPL_{resolve_snapshot_id()}.json"
        blob = YahooFinanceProvider._serialize_data_to_jsonable(foreign)
        path.write_text(json.dumps(blob), encoding="utf-8")

        monkeypatch.setenv("UVE_FREEZE_CACHE", "1")
        monkeypatch.delenv("UVE_TRUST_FROZEN_SNAPSHOT", raising=False)

        provider = YahooFinanceProvider(cache_enabled=False)
        provider._cache_dir = str(tmp_path)
        provider.cache_enabled = True

        read = provider._cache_read("AAPL")

        assert read is not None  # frozen: the pinned file is still read
        assert acquisition_of(read).is_production is False
        assert _value(read).status is not SolverStatus.SOLVED


# ---------------------------------------------------------------------------
# 8. fail-closed defaults
# ---------------------------------------------------------------------------
class TestFailClosed:
    def test_missing_acquisition_evidence_is_refused(self):
        evidence = genuine_evidence()
        evidence.pop("acquisition")
        code, _ = _gate(evidence)
        assert code == "ACQUISITION_EVIDENCE_MISSING"

    def test_forged_serialized_acquisition_is_refused(self):
        evidence = genuine_evidence()
        evidence["acquisition"] = dict(evidence["acquisition"], mac="0" * 64)
        code, _ = _gate(evidence)
        assert code == "ACQUISITION_NOT_PRODUCTION"

    def test_pending_record_is_refused(self):
        record = acquisition_of(_genuine_record())
        forged = dict(record.as_dict(), pending=True)
        code, _ = _gate(dict(genuine_evidence(), acquisition=forged))
        assert code == "ACQUISITION_NOT_PRODUCTION"

    def test_synthetic_serialized_record_is_refused(self):
        code, _ = _gate(dict(genuine_evidence(), acquisition={"kind": "synthetic"}))
        assert code == "ACQUISITION_NOT_PRODUCTION"

    def test_unknown_acquisition_is_not_production(self):
        assert is_production_acquisition(acquisition_of(_synthetic_record())) is False
        assert (
            is_production_acquisition(AcquisitionRecord.__new__(AcquisitionRecord))
            is False
        )


# ---------------------------------------------------------------------------
# 9. positive control
# ---------------------------------------------------------------------------
class TestPositiveControl:
    def test_genuine_acquisition_still_solves(self, genuine_record):
        result = _value(genuine_record)

        assert result.status is SolverStatus.SOLVED
        assert _checks(result)["trusted_acquisition"] is True
        assert is_production_acquisition(acquisition_of(genuine_record)) is True

    def test_gate_accepts_the_matching_serialized_record(self, genuine_record):
        record = acquisition_of(genuine_record).as_dict()

        assert verify_serialized(record) is None
        # T368 / T367-5: the record is bound to its own data's qualification
        # facts, so the evidence it travels with has to describe the same
        # dataset. ``genuine_evidence()`` seals its record to the rows and share
        # count it carries - that pairing is the one a real run produces.
        evidence = genuine_evidence()
        assert _gate(evidence) is None

    def test_a_record_for_another_dataset_does_not_authorise_this_evidence(
        self, genuine_record
    ):
        """T368 / T367-5: data A's record cannot authorise data B's evidence."""
        record = acquisition_of(genuine_record).as_dict()

        evidence = dict(genuine_evidence(), acquisition=record)
        assert verify_serialized(record) is None  # the MAC is genuine
        code, detail = _gate(evidence)
        assert code == "ACQUISITION_FACTS_MISMATCH"
        assert "facts" in detail or "sealed" in detail

    def test_record_is_bound_to_its_own_data(self):
        """Two different datasets produce different seals; neither transfers."""
        first = _genuine_record()
        second = production_shaped(_synthetic_record(), register=False)
        second.market.current_price = second.market.current_price * 0.9
        as_provider_record(second)

        assert (
            acquisition_of(first).data_fingerprint
            != acquisition_of(second).data_fingerprint
        )
