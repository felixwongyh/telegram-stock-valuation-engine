"""T18-A02 — adversarial tests for point-in-time data contracts.

Every test exercises the real validation path in ``data.pit_contracts`` — no
mock of the validator itself, no assertion on an isolated helper that production
never calls. A refusal must be *because of* the injected defect: each negative
test asserts the specific reason code, so a test cannot pass for the wrong
reason.

The positive baseline (``valid_obs``) proves the contract is not simply refusing
everything: without it, every negative test would be vacuous.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from data.pit_contracts import (
    DataQualityStatus,
    IdentityBinding,
    PitObservation,
    PitReasonCode,
    PitValuationSnapshot,
    PitVintageRef,
    PriceBasis,
    RestatementStatus,
    canonical_hash,
    check_identity_binding,
    resolve_observations,
)

UTC = timezone.utc

# A cutoff and an observation that are admissible by construction.
CUTOFF = datetime(2010, 8, 15, tzinfo=UTC)
PERIOD_END = date(2010, 6, 30)
FILED = date(2010, 7, 30)          # 30 days after period end, before cutoff
AVAIL = datetime(2010, 7, 30, tzinfo=UTC)
RETRIEVED = datetime(2026, 12, 6, tzinfo=UTC)   # "today", after the cutoff on purpose


def valid_obs(**overrides) -> PitObservation:
    base = dict(
        entity_id="CIK0000789019",
        metric="revenue",
        value=62_484_000_000.0,
        period_end=PERIOD_END,
        filing_date=FILED,
        public_availability_timestamp=AVAIL,
        retrieved_at=RETRIEVED,
        currency="USD",
        unit="USD",
        source_id="sec_companyconcept",
        source_document_id="0001193125-10-171791",
        accession_number="0001193125-10-171791",
        restatement_status=RestatementStatus.ORIGINAL,
    )
    base.update(overrides)
    return PitObservation(**base)


# ---------------------------------------------------------------------------
# Baseline: the contract admits a correct observation (anti-vacuity)
# ---------------------------------------------------------------------------
def test_valid_observation_is_admitted():
    v = valid_obs().validate(information_cutoff=CUTOFF)
    assert v.ok, f"baseline observation refused: {v.codes}"
    assert v.issues == ()


def test_retrieved_at_after_cutoff_is_allowed():
    """Retrieval happens today for any past cutoff; it is provenance, not
    knowability, and must NOT be a FUTURE_INFORMATION refusal."""
    v = valid_obs(retrieved_at=datetime(2027, 1, 1, tzinfo=UTC)).validate(information_cutoff=CUTOFF)
    assert v.ok
    assert PitReasonCode.FUTURE_INFORMATION.value not in v.codes


# ---------------------------------------------------------------------------
# Temporal refusals
# ---------------------------------------------------------------------------
def test_future_filing_is_refused():
    """Availability after the cutoff -> FUTURE_INFORMATION."""
    v = valid_obs(
        public_availability_timestamp=datetime(2010, 9, 1, tzinfo=UTC),
    ).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.FUTURE_INFORMATION)


def test_missing_filing_date_is_refused():
    v = valid_obs(filing_date=None).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.UNKNOWN_PUBLICATION_TIME)


def test_missing_public_availability_is_refused():
    v = valid_obs(public_availability_timestamp=None).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.UNKNOWN_PUBLICATION_TIME)


def test_missing_cutoff_is_refused():
    """No cutoff means the invariant cannot be checked -> fail closed."""
    v = valid_obs().validate(information_cutoff=None)
    assert not v.ok
    assert v.has(PitReasonCode.UNKNOWN_PUBLICATION_TIME)


def test_period_end_substituted_for_filing_date_is_refused():
    """filing_date == period_end is a period-end substitution, not a filing."""
    v = valid_obs(filing_date=PERIOD_END).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.UNKNOWN_PUBLICATION_TIME)


def test_filing_date_before_period_end_is_temporal_conflict():
    v = valid_obs(filing_date=date(2010, 6, 1)).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.TEMPORAL_CONFLICT)


def test_restatement_after_cutoff_is_refused():
    v = valid_obs(
        restatement_status=RestatementStatus.AMENDED,
        restatement_timestamp=datetime(2010, 9, 1, tzinfo=UTC),
    ).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.RESTATEMENT_NOT_AVAILABLE)


def test_amended_without_restatement_timestamp_is_refused():
    v = valid_obs(restatement_status=RestatementStatus.AMENDED, restatement_timestamp=None)
    assert not v.validate(information_cutoff=CUTOFF).ok
    assert v.validate(information_cutoff=CUTOFF).has(PitReasonCode.RESTATEMENT_NOT_AVAILABLE)


def test_availability_before_filing_timestamp_is_temporal_conflict():
    v = valid_obs(
        filing_timestamp=datetime(2010, 7, 30, 12, tzinfo=UTC),
        public_availability_timestamp=datetime(2010, 7, 30, 6, tzinfo=UTC),  # before filing time
    ).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.TEMPORAL_CONFLICT)


def test_naive_availability_timestamp_is_refused():
    """UTC is not silently assumed for a naive timestamp."""
    v = valid_obs(public_availability_timestamp=datetime(2010, 7, 30)).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)


def test_naive_retrieved_at_is_refused():
    v = valid_obs(retrieved_at=datetime(2026, 12, 6)).check_structure()
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)


def test_naive_cutoff_is_refused():
    v = valid_obs().validate(information_cutoff=datetime(2010, 8, 15))
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)


# ---------------------------------------------------------------------------
# Provenance / versioning refusals
# ---------------------------------------------------------------------------
def test_missing_accession_is_refused():
    v = valid_obs(accession_number=None, source_version=None, revision_id=None)
    assert not v.validate(information_cutoff=CUTOFF).ok
    assert v.validate(information_cutoff=CUTOFF).has(PitReasonCode.DATA_VERSION_MISSING)


def test_missing_source_provenance_is_refused():
    v = valid_obs(source_id=None)
    assert not v.validate(information_cutoff=CUTOFF).ok
    assert v.validate(information_cutoff=CUTOFF).has(PitReasonCode.SOURCE_PROVENANCE_MISSING)


def test_missing_source_document_id_is_refused():
    v = valid_obs(source_document_id=None)
    assert not v.validate(information_cutoff=CUTOFF).ok
    assert v.validate(information_cutoff=CUTOFF).has(PitReasonCode.SOURCE_PROVENANCE_MISSING)


# ---------------------------------------------------------------------------
# Unit / currency refusals
# ---------------------------------------------------------------------------
def test_missing_unit_is_refused():
    v = valid_obs(unit=None).check_structure()
    assert not v.ok
    assert v.has(PitReasonCode.UNIT_MISMATCH)


def test_missing_currency_is_refused():
    v = valid_obs(currency=None).check_structure()
    assert not v.ok
    assert v.has(PitReasonCode.CURRENCY_MISMATCH)


def test_empty_metric_is_refused():
    v = valid_obs(metric="").check_structure()
    assert not v.ok
    assert v.has(PitReasonCode.METRIC_MISSING)


def test_non_finite_value_is_refused():
    for bad in (float("nan"), float("inf"), "100"):
        v = valid_obs(value=bad).check_structure()
        assert not v.ok, f"{bad!r} accepted as value"
        assert v.has(PitReasonCode.VALUE_MISSING)


# ---------------------------------------------------------------------------
# Alternate-field leakage: a future price on an otherwise valid observation
# ---------------------------------------------------------------------------
def test_future_data_through_price_timestamp_is_refused():
    """Even if every observation field is fine, a snapshot whose price is dated
    after the cutoff must refuse — the leak cannot enter through another field."""
    snap = _valid_snapshot(market_price_timestamp=datetime(2010, 9, 1, tzinfo=UTC))
    v = snap.validate()
    assert not v.ok
    assert v.has(PitReasonCode.FUTURE_INFORMATION)


# ---------------------------------------------------------------------------
# Duplicate / conflict
# ---------------------------------------------------------------------------
def test_conflicting_duplicate_observations_are_refused():
    a = valid_obs(value=1.0)
    b = valid_obs(value=2.0, accession_number="0001193125-10-999999",
                  source_document_id="0001193125-10-999999")
    chosen, v = resolve_observations([a, b], information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.DUPLICATE_CONFLICT)
    assert chosen == ()  # the conflicting key is dropped, not silently chosen


def test_identical_duplicates_keep_one_deterministically():
    a = valid_obs(value=5.0, revision_id="r1")
    b = valid_obs(value=5.0, revision_id="r2")
    chosen, v = resolve_observations([b, a], information_cutoff=CUTOFF)  # order reversed
    assert v.ok
    assert len(chosen) == 1
    assert chosen[0].revision_id == "r2"  # highest revision wins


def test_resolution_is_order_independent():
    obs = [
        valid_obs(metric="revenue", value=1.0, revision_id="r1"),
        valid_obs(metric="operating_income", value=2.0, revision_id="r1"),
        valid_obs(metric="revenue", value=3.0, period_end=date(2009, 6, 30),
                  filing_date=date(2009, 7, 30),
                  public_availability_timestamp=datetime(2009, 7, 30, tzinfo=UTC)),
    ]
    import itertools
    hashes = set()
    for perm in itertools.permutations(obs):
        chosen, _ = resolve_observations(list(perm), information_cutoff=CUTOFF)
        hashes.add(canonical_hash([canonical_hash(o) for o in chosen]))
    assert len(hashes) == 1, "resolution depends on input order"


# ---------------------------------------------------------------------------
# Identity: ticker reused by a different company
# ---------------------------------------------------------------------------
def test_ticker_reused_by_different_company_is_refused():
    """Ticker 'ABC' belonged to issuer A before 2015 and issuer B after. A
    valuation of issuer A dated 2016 must not resolve through B's binding."""
    bindings = [
        IdentityBinding("ABC", "CIK-A", datetime(2000, 1, 1, tzinfo=UTC),
                        datetime(2015, 1, 1, tzinfo=UTC)),
        IdentityBinding("ABC", "CIK-B", datetime(2015, 1, 1, tzinfo=UTC), None),
    ]
    # Asking for issuer A at 2016 -> the covering binding says CIK-B.
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bindings)
    assert not v.ok
    assert v.has(PitReasonCode.IDENTITY_UNVERIFIED)
    # And the same ticker/instant for the correct issuer resolves.
    ok = check_identity_binding(ticker="ABC", entity_id="CIK-B",
                                instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bindings)
    assert ok.ok


def test_no_identity_binding_is_refused():
    v = check_identity_binding(ticker="XYZ", entity_id="CIK-1",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=[])
    assert not v.ok
    assert v.has(PitReasonCode.IDENTITY_UNVERIFIED)


def test_overlapping_identity_bindings_are_refused():
    bindings = [
        IdentityBinding("ABC", "CIK-A", datetime(2000, 1, 1, tzinfo=UTC), None),
        IdentityBinding("ABC", "CIK-B", datetime(2010, 1, 1, tzinfo=UTC), None),
    ]
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bindings)
    assert not v.ok
    assert v.has(PitReasonCode.IDENTITY_UNVERIFIED)


# ---------------------------------------------------------------------------
# Snapshot contract
# ---------------------------------------------------------------------------
def _valid_snapshot(**overrides) -> PitValuationSnapshot:
    base = dict(
        valuation_timestamp=datetime(2010, 8, 1, tzinfo=UTC),
        information_cutoff_timestamp=CUTOFF,
        entity_id="CIK0000789019",
        ticker_at_time="MSFT",
        market_price=25.0,
        market_price_timestamp=datetime(2010, 8, 1, tzinfo=UTC),
        market_price_basis=PriceBasis.RAW,
        market_price_currency="USD",
        share_count=8_700_000_000.0,
        share_count_timestamp=datetime(2010, 7, 30, tzinfo=UTC),
        financial_data_version_ids=("0001193125-10-171791",),
        wacc_vintage=PitVintageRef(
            version_id="wacc-2010.08",
            public_availability_timestamp=datetime(2010, 7, 1, tzinfo=UTC),
            source_id="damodaran",
        ),
        model_version="reverse_dcf-1.0",
        input_hash="deadbeef",
    )
    base.update(overrides)
    return PitValuationSnapshot(**base)


def test_valid_snapshot_is_admitted():
    v = _valid_snapshot().validate()
    assert v.ok, v.codes


def test_snapshot_missing_share_count_is_refused():
    v = _valid_snapshot(share_count=None).validate()
    assert not v.ok
    assert v.has(PitReasonCode.HISTORICAL_SHARE_COUNT_MISSING)


def test_snapshot_missing_price_is_refused():
    v = _valid_snapshot(market_price=None).validate()
    assert not v.ok
    assert v.has(PitReasonCode.HISTORICAL_PRICE_MISSING)


def test_snapshot_adjusted_price_basis_is_refused():
    v = _valid_snapshot(market_price_basis=PriceBasis.ADJUSTED).validate()
    assert not v.ok
    assert v.has(PitReasonCode.PRICE_BASIS_UNVERIFIED)


def test_snapshot_unverified_price_basis_is_refused():
    v = _valid_snapshot(market_price_basis=PriceBasis.UNVERIFIED).validate()
    assert not v.ok
    assert v.has(PitReasonCode.PRICE_BASIS_UNVERIFIED)


def test_snapshot_missing_fx_for_non_usd_is_refused():
    v = _valid_snapshot(market_price_currency="EUR").validate()
    assert not v.ok
    assert v.has(PitReasonCode.FX_UNAVAILABLE)
    # with an FX vintage it passes the FX check
    v2 = _valid_snapshot(market_price_currency="EUR",
                         fx_vintages=(PitVintageRef(
                             version_id="ecb-2010-08-01",
                             public_availability_timestamp=datetime(2010, 8, 1, tzinfo=UTC),
                             source_id="ecb"),)).validate()
    assert not v2.has(PitReasonCode.FX_UNAVAILABLE)


def test_snapshot_missing_wacc_vintage_is_refused():
    v = _valid_snapshot(wacc_vintage=None).validate()
    assert not v.ok
    assert v.has(PitReasonCode.WACC_VINTAGE_MISSING)


def test_snapshot_missing_data_versions_is_refused():
    v = _valid_snapshot(financial_data_version_ids=()).validate()
    assert not v.ok
    assert v.has(PitReasonCode.DATA_VERSION_MISSING)


def test_snapshot_missing_input_hash_is_refused():
    v = _valid_snapshot(input_hash=None).validate()
    assert not v.ok
    assert v.has(PitReasonCode.DATA_VERSION_MISSING)


def test_snapshot_naive_timestamp_is_refused():
    v = _valid_snapshot(market_price_timestamp=datetime(2010, 8, 1)).validate()
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)


def test_snapshot_share_count_after_cutoff_is_refused():
    v = _valid_snapshot(share_count_timestamp=datetime(2010, 9, 1, tzinfo=UTC)).validate()
    assert not v.ok
    assert v.has(PitReasonCode.FUTURE_INFORMATION)


# ---------------------------------------------------------------------------
# §6 — a structurally valid observation is NOT thereby historically verified
# ---------------------------------------------------------------------------
def test_structure_valid_does_not_imply_temporal_valid():
    """Proves the four concerns are separate: an observation can pass structure
    yet fail temporal, and vice-versa."""
    obs = valid_obs(public_availability_timestamp=datetime(2010, 9, 1, tzinfo=UTC))
    assert obs.check_structure().ok is True        # structurally fine
    assert obs.check_temporal(CUTOFF).ok is False  # temporally not knowable


def test_data_quality_status_is_never_promoted():
    """Validation must not change data_quality_status; an UNVERIFIED value stays
    UNVERIFIED even when the contract admits it."""
    obs = valid_obs(data_quality_status=DataQualityStatus.UNVERIFIED)
    assert obs.validate(information_cutoff=CUTOFF).ok
    assert obs.data_quality_status is DataQualityStatus.UNVERIFIED


# ---------------------------------------------------------------------------
# Hashing determinism
# ---------------------------------------------------------------------------
def test_canonical_hash_is_stable_and_order_independent_for_dicts():
    a = canonical_hash({"b": 1, "a": 2})
    b = canonical_hash({"a": 2, "b": 1})
    assert a == b


def test_canonical_hash_differs_when_value_changes():
    assert canonical_hash(valid_obs(value=1.0)) != canonical_hash(valid_obs(value=2.0))
