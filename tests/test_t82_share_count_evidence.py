"""T82 — adversarial tests for the SEC share-count evidence contract.

Facts are built from the production ``ShareFact`` dataclass with realistic SEC
concept/caliber values. These are **fixture** facts (hand-constructed), not live
SEC evidence; the point is to prove the validator refuses semantic mixing.
"""

from __future__ import annotations

from datetime import datetime, timezone


from analysis.share_count_evidence import (
    ShareBasis,
    ShareScope,
    build_share_count_evidence,
)
from data.share_count_engine import ShareFact

CIK = "0000320193"
ACC = "0000320193-25-000001"
CUTOFF = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _fact(caliber: str, *, concept: str = "dei:EntityCommonStockSharesOutstanding",
          value: float = 100.0, unit: str = "shares", dimensions: str = "",
          filing_date: str = "2025-10-30", accession: str = ACC,
          form: str = "10-K") -> ShareFact:
    return ShareFact(
        value=value, unit=unit, concept=concept, caliber=caliber,
        period_end="2025-09-30", period_type="instant",
        filing_date=filing_date, form_type=form, accession_number=accession,
        source="fixture", dimensions=dimensions,
    )


class TestBasisSemantics:
    def test_point_in_time_semantics_pass_but_unqualified_without_provenance(self):
        ev = build_share_count_evidence(
            _fact("period_end"), basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.ISSUER_WIDE, cik=CIK, expected_cik=CIK,
            expected_accession=ACC, cutoff=CUTOFF,
        )
        # Semantics accepted ...
        assert ev.basis == "point_in_time_outstanding"
        assert ev.scope == "issuer_wide"
        assert ev.value == 100.0
        assert ev.currency_applicable is False
        # ... but a caller-supplied fact has no trusted provenance → fail closed.
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons

    def test_weighted_basic_not_treated_as_point_in_time(self):
        ev = build_share_count_evidence(
            _fact("weighted_basic"), basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.ISSUER_WIDE, cik=CIK,
        )
        assert ev.qualified is False
        assert "BASIS_MISMATCH" in ev.reasons

    def test_weighted_diluted_not_treated_as_point_in_time(self):
        ev = build_share_count_evidence(
            _fact("weighted_diluted"), basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.ISSUER_WIDE, cik=CIK,
        )
        assert ev.qualified is False
        assert "BASIS_MISMATCH" in ev.reasons

    def test_weighted_diluted_accepted_for_its_own_role(self):
        ev = build_share_count_evidence(
            _fact("weighted_diluted"), basis=ShareBasis.WEIGHTED_AVG_DILUTED,
            scope=ShareScope.ISSUER_WIDE, cik=CIK,
        )
        assert ev.basis == "weighted_avg_diluted"
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons


class TestScopeSemantics:
    def test_class_specific_is_not_issuer_wide(self):
        # A dimensioned (class) fact must not be used as an issuer-wide total.
        ev = build_share_count_evidence(
            _fact("period_end", dimensions="ClassAMember"),
            basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.ISSUER_WIDE, cik=CIK,
        )
        assert ev.qualified is False
        assert "ISSUER_SCOPE_IS_CLASS" in ev.reasons

    def test_issuer_wide_not_allocated_to_a_class(self):
        # An issuer-wide fact cannot be presented as a class-specific count.
        ev = build_share_count_evidence(
            _fact("period_end", dimensions=""),
            basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.CLASS_SPECIFIC, cik=CIK, class_member="ClassAMember",
        )
        assert ev.qualified is False
        assert "CLASS_SCOPE_UNSUPPORTED" in ev.reasons

    def test_class_specific_accepted_with_matching_member(self):
        ev = build_share_count_evidence(
            _fact("period_end", dimensions="ClassAMember"),
            basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.CLASS_SPECIFIC, cik=CIK, class_member="ClassAMember",
        )
        assert ev.scope == "class_specific"
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons


class TestIdentityAndCutoff:
    def test_wrong_cik_rejected(self):
        ev = build_share_count_evidence(
            _fact("period_end"), basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.ISSUER_WIDE, cik="9999999999", expected_cik=CIK,
        )
        assert ev.qualified is False
        assert "CIK_MISMATCH" in ev.reasons

    def test_wrong_accession_rejected(self):
        ev = build_share_count_evidence(
            _fact("period_end", accession="0000-99-999999"),
            basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.ISSUER_WIDE, cik=CIK, expected_accession=ACC,
        )
        assert ev.qualified is False
        assert "ACCESSION_MISMATCH" in ev.reasons

    def test_availability_after_cutoff_rejected(self):
        ev = build_share_count_evidence(
            _fact("period_end"), basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.ISSUER_WIDE, cik=CIK, cutoff=CUTOFF,
            availability="2026-06-01T00:00:00",
        )
        assert ev.qualified is False
        assert "AVAILABILITY_AFTER_CUTOFF" in ev.reasons

    def test_unit_mismatch_rejected(self):
        ev = build_share_count_evidence(
            _fact("period_end", unit="shares_millions"),
            basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.ISSUER_WIDE, cik=CIK,
        )
        assert ev.qualified is False
        assert "UNIT_MISMATCH" in ev.reasons

    def test_missing_basis_rejected(self):
        ev = build_share_count_evidence(
            _fact("period_end"), basis="point_in_time_outstanding",  # a str, not the enum
            scope=ShareScope.ISSUER_WIDE, cik=CIK,
        )
        assert ev.qualified is False
        assert "BASIS_MISSING" in ev.reasons

    def test_non_positive_value_rejected(self):
        ev = build_share_count_evidence(
            _fact("period_end", value=0.0),
            basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.ISSUER_WIDE, cik=CIK,
        )
        assert ev.qualified is False
        assert "VALUE_INVALID" in ev.reasons
