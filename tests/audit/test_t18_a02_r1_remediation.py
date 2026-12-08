"""T18-A02-R1 — remediation tests for the three independent-review findings.

R1: RestatementStatus.UNKNOWN must fail closed (not be treated as ORIGINAL).
R2: WACC and FX vintages must carry verifiable temporal eligibility, not just a
    version string.
R3: check_identity_binding must validate every binding and never leak TypeError
    on malformed input.

Every test drives the real validation path. Negative tests assert the specific
reason code, and positive baselines prove the contract is not refusing all input.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from data.pit_contracts import (
    IdentityBinding,
    PitObservation,
    PitReasonCode,
    PitValuationSnapshot,
    PitVintageRef,
    PriceBasis,
    RestatementStatus,
    check_identity_binding,
    resolve_observations,
)

UTC = timezone.utc
CUTOFF = datetime(2010, 8, 15, tzinfo=UTC)
PERIOD_END = date(2010, 6, 30)
FILED = date(2010, 7, 30)
AVAIL = datetime(2010, 7, 30, tzinfo=UTC)


def obs(**o) -> PitObservation:
    base = dict(
        entity_id="CIK0000789019", metric="revenue", value=62_484_000_000.0,
        period_end=PERIOD_END, filing_date=FILED,
        public_availability_timestamp=AVAIL, currency="USD", unit="USD",
        source_id="sec_companyconcept", source_document_id="acc-1",
        accession_number="acc-1", restatement_status=RestatementStatus.ORIGINAL,
    )
    base.update(o)
    return PitObservation(**base)


# ===========================================================================
# R1 — restatement status
# ===========================================================================
def test_r1_original_is_admitted():
    v = obs(restatement_status=RestatementStatus.ORIGINAL).validate(information_cutoff=CUTOFF)
    assert v.ok, v.codes


def test_r1_amended_available_before_cutoff_is_admitted():
    v = obs(
        restatement_status=RestatementStatus.AMENDED,
        restatement_timestamp=datetime(2010, 8, 1, tzinfo=UTC),
    ).validate(information_cutoff=CUTOFF)
    assert v.ok, v.codes


def test_r1_unknown_is_refused():
    """The core R1 defect: UNKNOWN must not pass as if it were ORIGINAL."""
    v = obs(restatement_status=RestatementStatus.UNKNOWN).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.RESTATEMENT_NOT_AVAILABLE)


def test_r1_amended_without_timestamp_is_refused():
    v = obs(restatement_status=RestatementStatus.AMENDED, restatement_timestamp=None)
    assert not v.validate(information_cutoff=CUTOFF).ok
    assert v.validate(information_cutoff=CUTOFF).has(PitReasonCode.RESTATEMENT_NOT_AVAILABLE)


def test_r1_amended_after_cutoff_is_refused():
    v = obs(
        restatement_status=RestatementStatus.AMENDED,
        restatement_timestamp=datetime(2010, 9, 1, tzinfo=UTC),
    ).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.RESTATEMENT_NOT_AVAILABLE)


def test_r1_amended_naive_restatement_timestamp_is_refused():
    v = obs(restatement_status=RestatementStatus.AMENDED,
            restatement_timestamp=datetime(2010, 8, 1)).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)


# ===========================================================================
# R2 — WACC / FX vintage temporal eligibility
# ===========================================================================
def _snap(**o) -> PitValuationSnapshot:
    base = dict(
        valuation_timestamp=datetime(2010, 8, 1, tzinfo=UTC),
        information_cutoff_timestamp=CUTOFF, entity_id="CIK0000789019",
        market_price=25.0, market_price_timestamp=datetime(2010, 8, 1, tzinfo=UTC),
        market_price_basis=PriceBasis.RAW, market_price_currency="USD",
        share_count=8.7e9, share_count_timestamp=datetime(2010, 7, 30, tzinfo=UTC),
        financial_data_version_ids=("acc-1",),
        wacc_vintage=PitVintageRef(
            version_id="wacc-2010.08",
            public_availability_timestamp=datetime(2010, 7, 1, tzinfo=UTC),
            source_id="damodaran",
        ),
        model_version="reverse_dcf-1.0", input_hash="deadbeef",
    )
    base.update(o)
    return PitValuationSnapshot(**base)


def test_r2_valid_wacc_vintage_is_admitted():
    assert _snap().validate().ok


def test_r2_missing_wacc_vintage_is_refused():
    v = _snap(wacc_vintage=None).validate()
    assert not v.ok
    assert v.has(PitReasonCode.WACC_VINTAGE_MISSING)


def test_r2_wacc_vintage_missing_availability_is_refused():
    ref = PitVintageRef(version_id="wacc-x", public_availability_timestamp=None, source_id="damodaran")
    v = _snap(wacc_vintage=ref).validate()
    assert not v.ok
    assert v.has(PitReasonCode.UNKNOWN_PUBLICATION_TIME)


def test_r2_wacc_vintage_future_availability_is_refused():
    ref = PitVintageRef(version_id="wacc-x",
                        public_availability_timestamp=datetime(2011, 1, 1, tzinfo=UTC),
                        source_id="damodaran")
    v = _snap(wacc_vintage=ref).validate()
    assert not v.ok
    assert v.has(PitReasonCode.FUTURE_INFORMATION)


def test_r2_wacc_vintage_naive_availability_is_refused():
    ref = PitVintageRef(version_id="wacc-x",
                        public_availability_timestamp=datetime(2010, 7, 1),
                        source_id="damodaran")
    v = _snap(wacc_vintage=ref).validate()
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)


def test_r2_wacc_vintage_missing_provenance_is_refused():
    ref = PitVintageRef(version_id="wacc-x",
                        public_availability_timestamp=datetime(2010, 7, 1, tzinfo=UTC),
                        source_id=None)
    v = _snap(wacc_vintage=ref).validate()
    assert not v.ok
    assert v.has(PitReasonCode.SOURCE_PROVENANCE_MISSING)


def test_r2_wacc_vintage_missing_version_id_is_refused():
    ref = PitVintageRef(version_id="",
                        public_availability_timestamp=datetime(2010, 7, 1, tzinfo=UTC),
                        source_id="damodaran")
    v = _snap(wacc_vintage=ref).validate()
    assert not v.ok
    assert v.has(PitReasonCode.WACC_VINTAGE_MISSING)


def test_r2_version_string_alone_does_not_prove_availability():
    """A future-dated WACC vintage is refused even though its version string
    looks plausible — proving the string is not taken as proof of availability."""
    ref = PitVintageRef(version_id="wacc-2010.08",   # plausible name
                        public_availability_timestamp=datetime(2012, 1, 1, tzinfo=UTC),
                        source_id="damodaran")
    v = _snap(wacc_vintage=ref).validate()
    assert not v.ok and v.has(PitReasonCode.FUTURE_INFORMATION)


def test_r2_non_usd_without_fx_vintage_is_refused():
    v = _snap(market_price_currency="EUR").validate()
    assert not v.ok
    assert v.has(PitReasonCode.FX_UNAVAILABLE)


def test_r2_valid_fx_vintage_is_admitted():
    v = _snap(market_price_currency="EUR", fx_vintages=(PitVintageRef(
        version_id="ecb-2010-08-01",
        public_availability_timestamp=datetime(2010, 8, 1, tzinfo=UTC),
        source_id="ecb"),)).validate()
    assert v.ok, v.codes


def test_r2_fx_vintage_future_availability_is_refused():
    v = _snap(market_price_currency="EUR", fx_vintages=(PitVintageRef(
        version_id="ecb-2010-09-15",
        public_availability_timestamp=datetime(2010, 9, 15, tzinfo=UTC),
        source_id="ecb"),)).validate()
    assert not v.ok
    assert v.has(PitReasonCode.FUTURE_INFORMATION)


def test_r2_fx_vintage_missing_availability_is_refused():
    v = _snap(market_price_currency="EUR", fx_vintages=(PitVintageRef(
        version_id="ecb-x", public_availability_timestamp=None, source_id="ecb"),)).validate()
    assert not v.ok
    assert v.has(PitReasonCode.UNKNOWN_PUBLICATION_TIME)


def test_r2_fx_vintage_naive_availability_is_refused():
    v = _snap(market_price_currency="EUR", fx_vintages=(PitVintageRef(
        version_id="ecb-x", public_availability_timestamp=datetime(2010, 8, 1),
        source_id="ecb"),)).validate()
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)


def test_r2_fx_vintage_missing_provenance_is_refused():
    v = _snap(market_price_currency="EUR", fx_vintages=(PitVintageRef(
        version_id="ecb-x",
        public_availability_timestamp=datetime(2010, 8, 1, tzinfo=UTC),
        source_id=None),)).validate()
    assert not v.ok
    assert v.has(PitReasonCode.SOURCE_PROVENANCE_MISSING)


# ===========================================================================
# R3 — identity binding fail-closed on malformed input
# ===========================================================================
def _bindings():
    return [
        IdentityBinding("ABC", "CIK-A", datetime(2000, 1, 1, tzinfo=UTC),
                        datetime(2015, 1, 1, tzinfo=UTC)),
        IdentityBinding("ABC", "CIK-B", datetime(2015, 1, 1, tzinfo=UTC), None),
    ]


def test_r3_valid_binding_resolves():
    v = check_identity_binding(ticker="ABC", entity_id="CIK-B",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=_bindings())
    assert v.ok


def test_r3_naive_valid_from_is_refused():
    bad = [IdentityBinding("ABC", "CIK-A", datetime(2000, 1, 1), None)]  # naive valid_from
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bad)
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)


def test_r3_naive_valid_to_is_refused():
    bad = [IdentityBinding("ABC", "CIK-A", datetime(2000, 1, 1, tzinfo=UTC),
                           datetime(2015, 1, 1))]  # naive valid_to
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bad)
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)


def test_r3_invalid_interval_is_refused():
    bad = [IdentityBinding("ABC", "CIK-A", datetime(2015, 1, 1, tzinfo=UTC),
                           datetime(2010, 1, 1, tzinfo=UTC))]  # valid_to < valid_from
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bad)
    assert not v.ok
    assert v.has(PitReasonCode.TEMPORAL_CONFLICT)


def test_r3_missing_entity_identity_is_refused():
    bad = [IdentityBinding("ABC", "", datetime(2000, 1, 1, tzinfo=UTC), None)]
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bad)
    assert not v.ok
    assert v.has(PitReasonCode.IDENTITY_UNVERIFIED)


def test_r3_missing_ticker_is_refused():
    bad = [IdentityBinding("", "CIK-A", datetime(2000, 1, 1, tzinfo=UTC), None)]
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bad)
    assert not v.ok
    assert v.has(PitReasonCode.IDENTITY_UNVERIFIED)


def test_r3_malformed_binding_is_not_silently_discarded():
    """A malformed binding alongside a valid-looking one must refuse, not be
    dropped to leave an apparently unambiguous (but incomplete) history."""
    bad = [
        IdentityBinding("ABC", "CIK-A", datetime(2000, 1, 1), None),  # naive
        IdentityBinding("ABC", "CIK-A", datetime(2000, 1, 1, tzinfo=UTC), None),
    ]
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bad)
    assert not v.ok, "malformed binding was silently discarded"


def test_r3_malformed_binding_does_not_raise_typeerror():
    """The validation path must not leak TypeError/comparison exceptions for
    expected malformed inputs."""
    bad = [IdentityBinding("ABC", "CIK-A", datetime(2000, 1, 1), datetime(2015, 1, 1))]  # both naive
    try:
        v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                                   instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bad)
    except TypeError as exc:  # pragma: no cover
        raise AssertionError(f"check_identity_binding leaked TypeError: {exc}") from exc
    assert not v.ok


def test_r3_naive_instant_is_refused():
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                               instant=datetime(2016, 6, 1), bindings=_bindings())
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)


# ===========================================================================
# FIX1 — restatement_status runtime type is enforced (dataclasses do not
# enforce annotations, so None / "unknown" / arbitrary objects must fail closed)
# ===========================================================================
MALFORMED_STATUSES = [None, "unknown", "original", 42, object(), 1.0, ["ORIGINAL"]]


def test_fix1_original_is_admissible():
    assert obs(restatement_status=RestatementStatus.ORIGINAL).validate(
        information_cutoff=CUTOFF).ok


def test_fix1_amended_before_cutoff_is_admissible():
    v = obs(restatement_status=RestatementStatus.AMENDED,
            restatement_timestamp=datetime(2010, 8, 1, tzinfo=UTC)).validate(
                information_cutoff=CUTOFF)
    assert v.ok, v.codes


def test_fix1_unknown_is_refused():
    v = obs(restatement_status=RestatementStatus.UNKNOWN).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.RESTATEMENT_NOT_AVAILABLE)


def test_fix1_none_is_refused():
    v = obs(restatement_status=None).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.RESTATEMENT_STATUS_INVALID)


def test_fix1_string_unknown_is_refused():
    v = obs(restatement_status="unknown").validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.RESTATEMENT_STATUS_INVALID)


def test_fix1_string_original_is_refused():
    """A string that *looks* valid must not be coerced to ORIGINAL."""
    v = obs(restatement_status="original").validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.RESTATEMENT_STATUS_INVALID)


def test_fix1_arbitrary_object_is_refused():
    v = obs(restatement_status=object()).validate(information_cutoff=CUTOFF)
    assert not v.ok
    assert v.has(PitReasonCode.RESTATEMENT_STATUS_INVALID)


def test_fix1_int_and_list_are_refused():
    for bad in (42, 1.0, ["ORIGINAL"]):
        v = obs(restatement_status=bad).validate(information_cutoff=CUTOFF)
        assert not v.ok, f"{bad!r} was admitted"
        assert v.has(PitReasonCode.RESTATEMENT_STATUS_INVALID), f"{bad!r} wrong code"


def test_fix1_malformed_status_rejected_by_structure_too():
    """check_structure (no cutoff) also rejects a malformed status, so the guard
    is not dependent on a cutoff being supplied."""
    v = obs(restatement_status="original").check_structure()
    assert not v.ok
    assert v.has(PitReasonCode.RESTATEMENT_STATUS_INVALID)


def test_fix1_resolve_observations_does_not_admit_malformed_status():
    """The refusal must survive the real resolve path, not just validate()."""
    for bad in MALFORMED_STATUSES:
        chosen, _ = resolve_observations(
            [obs(restatement_status=bad)], information_cutoff=CUTOFF)
        assert chosen == (), f"resolve admitted a malformed status {bad!r}"


def test_fix1_resolve_observations_still_admits_valid_original():
    """Anti-vacuity: the resolve path is not simply refusing everything."""
    chosen, _ = resolve_observations(
        [obs(restatement_status=RestatementStatus.ORIGINAL)], information_cutoff=CUTOFF)
    assert len(chosen) == 1
