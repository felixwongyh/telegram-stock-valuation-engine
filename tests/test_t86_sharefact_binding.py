"""T86 — exact ShareFact provenance binding (adversarial).

Proves: callers cannot mint or transplant authority; the fact-level digest binds
the exact content; the path stays fail-closed because no genuine SEC ShareFact
producer exists. No test-only signer is used.
"""

from __future__ import annotations

import copy
import dataclasses
import pickle

import pytest

from analysis.share_count_evidence import (
    ShareBasis,
    ShareFactProvenance,
    ShareScope,
    _fact_digest,
    _mint_share_fact_provenance,
    _trusted_provenance,
    build_share_count_evidence,
)
from data.share_count_engine import ShareFact

CIK = "0000320193"
ACC = "0000320193-25-000001"


def _fact(**over) -> ShareFact:
    base = dict(
        value=100.0, unit="shares",
        concept="dei:EntityCommonStockSharesOutstanding", caliber="period_end",
        period_end="2025-09-30", period_start=None, period_type="instant",
        filing_date="2025-10-30", form_type="10-K", accession_number=ACC,
        source="SEC", dimensions="",
    )
    base.update(over)
    return ShareFact(**base)


def _build(fact, **kw):
    kw.setdefault("basis", ShareBasis.POINT_IN_TIME_OUTSTANDING)
    kw.setdefault("scope", ShareScope.ISSUER_WIDE)
    kw.setdefault("cik", CIK)
    return build_share_count_evidence(fact, **kw)


_TK = dict(
    basis=ShareBasis.POINT_IN_TIME_OUTSTANDING, scope=ShareScope.ISSUER_WIDE,
    cik=CIK, availability="2025-10-30", target_ticker="AAPL",
    target_share_class="Common",
)


# ---------------------------------------------------------------------------
# Caller / fixture / mock rejection — all remain UNTRUSTED_PROVENANCE
# ---------------------------------------------------------------------------
class TestCallerRejection:
    def test_direct_construction_unqualified(self):
        ev = _build(_fact())
        assert ev.qualified is False and "UNTRUSTED_PROVENANCE" in ev.reasons

    def test_source_sec_assertion_does_not_help(self):
        assert _build(_fact(source="SEC")).qualified is False

    def test_enum_or_bool_trust_assertion_rejected(self):
        f = _fact()
        object.__setattr__(f, "provenance", True)
        assert _trusted_provenance(f, **_TK) is False
        object.__setattr__(f, "provenance", ShareBasis.POINT_IN_TIME_OUTSTANDING)
        assert _trusted_provenance(f, **_TK) is False

    def test_fabricated_provenance_object_rejected(self):
        f = _fact()
        object.__setattr__(f, "provenance",
                           ShareFactProvenance(fact_digest="x", composition_digest="y",
                                               upstream=None))
        assert _trusted_provenance(f, **_TK) is False

    def test_fabricated_digest_rejected(self):
        f = _fact()
        object.__setattr__(f, "provenance",
                           ShareFactProvenance(fact_digest="deadbeef",
                                               composition_digest="cafebabe", upstream=None))
        assert _trusted_provenance(f, **_TK) is False

    def test_fixture_derived_rejected(self):
        assert _build(_fact(source="fixture")).qualified is False

    def test_mock_derived_rejected(self):
        class _Mock:
            provenance = object()  # not a ShareFactProvenance
            value = 100.0
            unit = "shares"
        assert _trusted_provenance(_Mock(), **_TK) is False

    def test_evidence_provenance_is_not_a_share_fact_provenance(self):
        from analysis.sec_evidence_ingestion import _EvidenceProvenance, SecIngestionStatus
        f = _fact()
        object.__setattr__(f, "provenance", _EvidenceProvenance(
            composition_digest=None, cik=CIK, accession=ACC, payload_sha256=None,
            status=SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED, independent=True))
        assert _trusted_provenance(f, **_TK) is False


# ---------------------------------------------------------------------------
# Exact-content binding — the digest is deterministic and field-sensitive
# ---------------------------------------------------------------------------
class TestExactContentBinding:
    def test_deterministic(self):
        f = _fact()
        assert _fact_digest(f, **_TK) == _fact_digest(f, **_TK)

    def test_int_and_float_equivalent(self):
        assert _fact_digest(_fact(value=100), **_TK) == _fact_digest(_fact(value=100.0), **_TK)

    def test_negative_zero_collapses(self):
        assert _fact_digest(_fact(value=-0.0), **_TK) == _fact_digest(_fact(value=0.0), **_TK)

    def test_non_finite_value_rejected(self):
        assert _fact_digest(_fact(value=float("nan")), **_TK) is None
        assert _fact_digest(_fact(value=float("inf")), **_TK) is None

    @pytest.mark.parametrize("field,other", [
        ("value", 101.0),
        ("unit", "thousand_shares"),
        ("concept", "us-gaap:CommonStockSharesOutstanding"),
        ("period_end", "2025-06-30"),
        ("period_start", "2025-01-01"),
        ("accession_number", "9999-99-999999"),
    ])
    def test_fact_field_change_invalidates(self, field, other):
        base = _fact_digest(_fact(), **_TK)
        assert _fact_digest(_fact(**{field: other}), **_TK) != base

    def test_filing_date_used_when_availability_absent(self):
        # When no explicit availability is given, the fact's filing_date is bound.
        kw = {**_TK, "availability": None}
        assert _fact_digest(_fact(), **kw) != _fact_digest(_fact(filing_date="2025-11-30"), **kw)

    @pytest.mark.parametrize("kw", [
        dict(cik="0000789019"),
        dict(availability="2025-12-31"),
        dict(target_ticker="MSFT"),
        dict(target_share_class="ClassA"),
        dict(composition_digest="other"),
    ])
    def test_binding_param_change_invalidates(self, kw):
        base = _fact_digest(_fact(), **_TK)
        assert _fact_digest(_fact(), **{**_TK, **kw}) != base

    def test_basis_and_scope_change_invalidate(self):
        f = _fact()
        base = _fact_digest(f, **_TK)
        assert _fact_digest(f, **{**_TK, "basis": ShareBasis.WEIGHTED_AVG_BASIC}) != base
        assert _fact_digest(f, **{**_TK, "scope": ShareScope.CLASS_SPECIFIC}) != base


# ---------------------------------------------------------------------------
# Creation boundary, replacement, serialization
# ---------------------------------------------------------------------------
class TestCreationAndReplacement:
    def test_mint_refuses_without_genuine_upstream(self):
        with pytest.raises(ValueError):
            _mint_share_fact_provenance(_fact(), upstream=None, **{
                k: v for k, v in _TK.items()})

    def test_wrong_marker_fails_verify(self):
        prov = ShareFactProvenance(fact_digest="x", composition_digest="y",
                                   upstream=None, marker=object())
        assert prov.verify(_fact(), basis=_TK["basis"], scope=_TK["scope"],
                           cik=CIK, availability="2025-10-30",
                           target_ticker="AAPL", target_share_class="Common") is False

    def test_provenance_not_picklable(self):
        prov = ShareFactProvenance(fact_digest="x", composition_digest="y", upstream=None)
        with pytest.raises(TypeError):
            pickle.dumps(prov)

    def test_deepcopy_of_bound_fact_fails(self):
        f = _fact()
        object.__setattr__(f, "provenance",
                           ShareFactProvenance(fact_digest="x", composition_digest="y",
                                               upstream=None))
        with pytest.raises(TypeError):
            copy.deepcopy(f)

    def test_replace_provenance_after_construction_rejected(self):
        mutated = dataclasses.replace(_fact(), provenance="SEC")
        assert _trusted_provenance(mutated, **_TK) is False

    def test_serialize_roundtrip_drops_authority(self):
        f = _fact()
        assert "provenance" not in f.as_dict()
        rebuilt = ShareFact(**f.as_dict())
        assert rebuilt.provenance is None
        assert _build(rebuilt).qualified is False

    def test_copy_then_modify_content_fails(self):
        # A copied capability cannot authorise modified content: the digest is
        # recomputed from the live fact, so a changed value no longer matches.
        f = _fact()
        modified = dataclasses.replace(f, value=999.0)
        assert _fact_digest(f, **_TK) != _fact_digest(modified, **_TK)


# ---------------------------------------------------------------------------
# Semantic checks remain separate from provenance
# ---------------------------------------------------------------------------
class TestSemanticsSeparateFromProvenance:
    def test_semantic_rejection_precedes_provenance(self):
        # weighted-basic fact declared as point-in-time → BASIS_MISMATCH, not provenance.
        ev = _build(_fact(caliber="weighted_basic"))
        assert ev.qualified is False and "BASIS_MISMATCH" in ev.reasons

    def test_semantically_valid_but_unqualified(self):
        ev = _build(_fact())
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons
        # semantics still populated
        assert ev.basis == "point_in_time_outstanding"
        assert ev.value == 100.0
