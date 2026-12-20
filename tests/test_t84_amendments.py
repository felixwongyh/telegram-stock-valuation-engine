"""T84 — adversarial tests for the three T82 amendments (R1/R2/R3).

These drive production functions directly. No test-only signer and no fixture path
can mint production-trusted provenance.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timezone

import pytest

from analysis.security_identity import (
    SecurityIdentity,
    SecurityIdentityStatus,
    build_security_identity,
    verified_identifier,
)
from analysis.share_count_evidence import (
    ShareBasis,
    ShareScope,
    build_share_count_evidence,
)
from analysis.valuation_input_identity import _object_fields
from data.models import MarketData
from data.share_count_engine import ShareFact

CIK = "0000320193"
ACC = "0000320193-25-000001"
CUTOFF = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _direct(status, *, ticker="GOOGL", original=None, cik=None, share_class=None):
    return SecurityIdentity(
        identifier_type="ticker+cik+class",
        original_ticker=original if original is not None else ticker,
        normalized_ticker=ticker,
        issuer_cik=cik,
        share_class=share_class,
        source="test",
        provenance={},
        validation_status=status,
    )


# ---------------------------------------------------------------------------
# R1 — verified_identifier must independently validate the record
# ---------------------------------------------------------------------------
class TestR1VerifiedIdentifier:
    def test_direct_verified_missing_cik_is_rejected(self):
        rec = _direct(SecurityIdentityStatus.VERIFIED, ticker="GOOGL",
                      cik=None, share_class="CommonStock")
        assert verified_identifier(rec) is None

    def test_direct_verified_missing_share_class_is_rejected(self):
        rec = _direct(SecurityIdentityStatus.VERIFIED, ticker="GOOGL",
                      cik=CIK, share_class=None)
        assert verified_identifier(rec) is None

    def test_direct_verified_invalid_cik_is_rejected(self):
        rec = _direct(SecurityIdentityStatus.VERIFIED, ticker="GOOGL",
                      cik="ABC", share_class="CommonStock")
        assert verified_identifier(rec) is None

    def test_direct_verified_blank_share_class_is_rejected(self):
        rec = _direct(SecurityIdentityStatus.VERIFIED, ticker="GOOGL",
                      cik=CIK, share_class="   ")
        assert verified_identifier(rec) is None

    def test_direct_verified_inconsistent_ticker_is_rejected(self):
        rec = _direct(SecurityIdentityStatus.VERIFIED, ticker="GOOGL",
                      original="AAPL", cik=CIK, share_class="CommonStock")
        assert verified_identifier(rec) is None

    def test_non_verified_status_with_full_fields_is_rejected(self):
        # All fields present and internally consistent, but status is not VERIFIED
        # → the status gate alone must reject it (no identifier).
        rec = _direct(SecurityIdentityStatus.AMBIGUOUS, ticker="GOOGL",
                      cik=CIK, share_class="CommonStock")
        assert verified_identifier(rec) is None

    def test_builder_verified_identity_still_returns_identifier(self):
        ident = build_security_identity(
            original_ticker="AAPL", issuer_cik=CIK,
            share_class="CommonStock", source="sec",
        )
        assert verified_identifier(ident) == "AAPL"

    def test_frozen_mutation_rejected(self):
        ident = build_security_identity(
            original_ticker="AAPL", issuer_cik=CIK,
            share_class="CommonStock", source="sec",
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            ident.issuer_cik = None  # type: ignore[misc]

    def test_non_security_identity_input_is_none(self):
        assert verified_identifier(None) is None
        assert verified_identifier({"ticker": "AAPL"}) is None  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# R2 — MarketData.security_identifier is read-only / derived
# ---------------------------------------------------------------------------
class TestR2MarketDataIdentity:
    """R2: the mutable ``security_identifier`` is not an identity authority.

    The read-only-property route was rejected (it broke the T72 evidence-ingestion
    contract, which assigns ``market.security_identifier``). Instead the boundary is
    proven: assignment never creates a VERIFIED identity, a mismatched identifier is
    rejected by the qualification boundary, and the identity fields stay out of the
    valuation-input fingerprint.
    """

    def test_assignment_does_not_create_verified_identity(self):
        m = MarketData()
        m.security_identifier = "MSFT"
        # The legacy ticker field is independent of the auditable identity record.
        assert m.security_identity is None
        assert verified_identifier(m.security_identity) is None

    def test_mismatched_identifier_fails_qualification_boundary(self):
        from analysis.evidence_context_builder import _security_identity_issue

        m = MarketData()
        m.security_identifier = "MSFT"  # valuation target is AAPL
        assert _security_identity_issue(m.security_identifier, "AAPL") == \
            "SECURITY_IDENTIFIER_MISMATCH"
        # A matching identifier passes the identity check (still gated downstream).
        m.security_identifier = "AAPL"
        assert _security_identity_issue(m.security_identifier, "AAPL") is None
        # Absent → no identity claim.
        m.security_identifier = None
        assert _security_identity_issue(m.security_identifier, "AAPL") is None

    def test_non_ticker_identifier_is_unverifiable(self):
        from analysis.evidence_context_builder import _security_identity_issue

        # A FIGI/CUSIP-shaped string is not a trusted ticker identity.
        assert _security_identity_issue("BBG000B9XRY4", "AAPL") == \
            "SECURITY_IDENTITY_UNVERIFIABLE"

    def test_verified_identity_record_is_separate_from_identifier_field(self):
        m = MarketData()
        m.security_identity = build_security_identity(
            original_ticker="AAPL", issuer_cik=CIK,
            share_class="CommonStock", source="sec",
        )
        assert verified_identifier(m.security_identity) == "AAPL"
        # A non-VERIFIED record never yields an identifier.
        m.security_identity = build_security_identity(original_ticker="AAPL", source="yahoo")
        assert verified_identifier(m.security_identity) is None

    def test_identity_excluded_from_valuation_input_fingerprint(self):
        assert "security_identifier" not in _object_fields(MarketData())
        assert "security_identity" not in _object_fields(MarketData())


# ---------------------------------------------------------------------------
# R3 — ShareFact must carry trustworthy SEC provenance
# ---------------------------------------------------------------------------
def _fact(*, source="SEC", caliber="period_end") -> ShareFact:
    return ShareFact(
        value=100.0, unit="shares",
        concept="dei:EntityCommonStockSharesOutstanding", caliber=caliber,
        period_end="2025-09-30", period_type="instant",
        filing_date="2025-10-30", form_type="10-K", accession_number=ACC,
        source=source, dimensions="",
    )


def _build(fact, **kw):
    return build_share_count_evidence(
        fact, basis=kw.pop("basis", ShareBasis.POINT_IN_TIME_OUTSTANDING),
        scope=kw.pop("scope", ShareScope.ISSUER_WIDE), cik=CIK, **kw,
    )


class TestR3ProvenanceBinding:
    def test_manual_fact_claiming_sec_source_rejected(self):
        ev = _build(_fact(source="SEC"))
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons

    def test_fixture_derived_fact_rejected(self):
        ev = _build(_fact(source="fixture"))
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons

    def test_string_or_enum_provenance_cannot_mint_trust(self):
        fact = _fact()
        object.__setattr__(fact, "provenance", "SEC")  # bypass frozen for the test
        ev = _build(fact)
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons

    def test_forged_evidence_provenance_still_fails(self):
        # Even the real capability class cannot validate against a bare ShareFact
        # (no composition/payload), so this fails closed.
        from analysis.sec_evidence_ingestion import _EvidenceProvenance, SecIngestionStatus

        fake = _EvidenceProvenance(
            composition_digest=None, cik=CIK, accession=ACC, payload_sha256=None,
            status=SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED, independent=True,
        )
        fact = _fact()
        object.__setattr__(fact, "provenance", fake)
        ev = _build(fact)
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons

    def test_replace_provenance_after_construction_rejected(self):
        fact = _fact()
        mutated = dataclasses.replace(fact, provenance="SEC")
        ev = _build(mutated)
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons

    def test_frozen_fact_cannot_mutate_provenance_in_place(self):
        fact = _fact()
        with pytest.raises(dataclasses.FrozenInstanceError):
            fact.provenance = "SEC"  # type: ignore[misc]

    def test_serialize_roundtrip_drops_provenance_authority(self):
        fact = _fact()
        # as_dict deliberately omits provenance → a reconstructed fact is unqualified.
        assert "provenance" not in fact.as_dict()
        rebuilt = ShareFact(**{k: v for k, v in fact.as_dict().items()})
        assert rebuilt.provenance is None
        ev = _build(rebuilt)
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons

    def test_semantic_rejections_still_precede_provenance(self):
        # A semantically-invalid fact reports its semantic reason, not provenance.
        ev = _build(_fact(caliber="weighted_basic"))  # weighted-basic as point-in-time
        assert ev.qualified is False
        assert "BASIS_MISMATCH" in ev.reasons
