"""T115 — D1 share-specific Evidence provenance bridge.

Bridges a genuine Phase C ``ShareFact`` (verified ``ComposedShareProvenance``) to the
T93 ``build_share_count_evidence`` trust boundary via a distinct
``BridgedShareFactProvenance``. Additive; does not change ``ShareFactProvenance``.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
from types import SimpleNamespace

import pytest

from analysis.share_count_evidence import (
    ShareBasis,
    ShareFactProvenance,
    ShareScope,
    _trusted_provenance,
    build_share_count_evidence,
)
from analysis.share_evidence_bridge import BridgedShareFactProvenance, bridge_share_fact
from analysis.share_fact_producer import ComposedShareProvenance
from data.share_count_engine import ShareFact
from tests.test_t108_share_fact_producer import (
    _A_CLEAN,
    _CUTOFF_OK,
    _XML,
    _FakeTransport,
    _fact,
    _filing,
    _genuine,
    _id_kwargs,
    _setup_transport,
    ingest_share_facts,
)
from tests.test_t108_share_fact_producer import produce_share_facts  # re-exported helper
from tests.test_t102_t101_amendments import _B_CLEAN, _B_RAW


def _ident_from_prov(g):
    pc = g.provenance
    return dict(cik=pc.cik, accession=pc.accession, payload_sha256=pc.payload_sha256,
                form=pc.form, period=pc.period, instance_url=pc.instance_url,
                availability=pc.availability)


def _bridged(monkeypatch):
    g = _genuine(monkeypatch)
    return bridge_share_fact(g, **_ident_from_prov(g),
                             basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
                             scope=ShareScope.ISSUER_WIDE)


def _evidence(bridged, *, basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
              scope=ShareScope.ISSUER_WIDE):
    pc = bridged.provenance.phase_c
    return build_share_count_evidence(
        bridged, basis=basis, scope=scope, cik=pc.cik,
        expected_cik=pc.cik, expected_accession=pc.accession,
        cutoff=_CUTOFF_OK, availability=pc.availability,
    )


# ---------------------------------------------------------------------------
# Positive
# ---------------------------------------------------------------------------
class TestBridgePositive:
    def test_genuine_fact_passes_bridge(self, monkeypatch):
        b = _bridged(monkeypatch)
        assert isinstance(b, ShareFact)
        assert isinstance(b.provenance, BridgedShareFactProvenance)

    def test_provenance_verifies_against_exact_fact(self, monkeypatch):
        b = _bridged(monkeypatch)
        pc = b.provenance.phase_c
        assert _trusted_provenance(
            b, basis=ShareBasis.POINT_IN_TIME_OUTSTANDING, scope=ShareScope.ISSUER_WIDE,
            cik=pc.cik, availability=pc.availability) is True

    def test_identity_and_payload_unchanged(self, monkeypatch):
        b = _bridged(monkeypatch)
        assert b.provenance.phase_c.payload_sha256 == hashlib.sha256(_XML).hexdigest()
        assert b.accession_number == _A_CLEAN
        assert b.provenance.phase_c.accession == _A_CLEAN

    def test_availability_and_dimensions_unchanged(self, monkeypatch):
        g = _genuine(monkeypatch)
        b = bridge_share_fact(g, **_id_kwargs())
        assert b.dimensions == g.dimensions
        assert b.provenance.phase_c.availability == g.provenance.availability

    def test_evidence_accepts_genuine_bridged_fact(self, monkeypatch):
        ev = _evidence(_bridged(monkeypatch))
        assert ev.qualified is True
        assert ev.reasons == ()
        assert ev.accession == _A_CLEAN

    def test_unqualified_unless_independently_qualified(self, monkeypatch):
        # Genuine → evidence qualified; fabricated (no Phase C provenance) → refused.
        assert _evidence(_bridged(monkeypatch)).qualified is True
        fabricated = produce_share_facts([_fact()], cutoff=_CUTOFF_OK).facts[0]
        with pytest.raises(ValueError):
            bridge_share_fact(fabricated, **_id_kwargs())

    def test_evidence_refuses_wrong_scope(self, monkeypatch):
        # Issuer-wide fact claimed as class-specific → refused (no provenance blessing).
        ev = _evidence(_bridged(monkeypatch), scope=ShareScope.CLASS_SPECIFIC)
        assert ev.qualified is False
        assert "CLASS_SCOPE_UNSUPPORTED" in ev.reasons


# ---------------------------------------------------------------------------
# Negative — provenance / identity / content
# ---------------------------------------------------------------------------
class TestBridgeNegative:
    def test_fabricated_fact_no_phase_c_provenance(self):
        fabricated = produce_share_facts([_fact()], cutoff=_CUTOFF_OK).facts[0]
        with pytest.raises(ValueError):
            bridge_share_fact(fabricated, **_id_kwargs())

    def test_direct_composed_provenance_rejected(self, monkeypatch):
        g = _genuine(monkeypatch)
        direct = replace(g.provenance, marker=None)  # marker cleared → not trusted
        with pytest.raises(ValueError):
            bridge_share_fact(replace(g, provenance=direct), **_id_kwargs())

    def test_direct_bridged_provenance_rejected(self, monkeypatch):
        b = _bridged(monkeypatch)
        pc = b.provenance.phase_c
        # Direct construction uses the default marker (None) → not trusted, even with
        # otherwise-correct identity args (only the marker blocks it).
        direct = BridgedShareFactProvenance(
            phase_c=pc, fact_digest=b.provenance.fact_digest)
        fake = replace(b, provenance=direct)
        assert _trusted_provenance(fake, basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                   scope=ShareScope.ISSUER_WIDE, cik=pc.cik,
                                   availability=pc.availability) is False

    def test_wrong_target_share_class_arg(self, monkeypatch):
        # The bridge binds the caller's declared target_share_class to the fact.
        b = _bridged(monkeypatch)
        pc = b.provenance.phase_c
        assert _trusted_provenance(b, basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                   scope=ShareScope.ISSUER_WIDE, cik=pc.cik,
                                   availability=pc.availability,
                                   target_share_class="ClassX") is False

    def test_transplanted_phase_c_provenance(self, monkeypatch):
        g = _genuine(monkeypatch)
        # Attach genuine fact A's Phase C provenance to a different fact B.
        with pytest.raises(ValueError):
            bridge_share_fact(replace(g, value=9999.0), **_id_kwargs())

    def test_wrong_cik(self, monkeypatch):
        with pytest.raises(ValueError):
            bridge_share_fact(_genuine(monkeypatch), **{**_id_kwargs(), "cik": "999999"})

    def test_wrong_accession(self, monkeypatch):
        with pytest.raises(ValueError):
            bridge_share_fact(_genuine(monkeypatch),
                              **{**_id_kwargs(), "accession": "000032019324000456"})

    def test_wrong_payload_digest(self, monkeypatch):
        with pytest.raises(ValueError):
            bridge_share_fact(_genuine(monkeypatch), **{**_id_kwargs(), "payload_sha256": "b" * 64})

    def test_wrong_url_or_form(self, monkeypatch):
        kw = dict(_id_kwargs())
        kw["instance_url"] = "https://www.sec.gov/Archives/edgar/data/320193/other/x.xml"
        with pytest.raises(ValueError):
            bridge_share_fact(_genuine(monkeypatch), **kw)
        with pytest.raises(ValueError):
            bridge_share_fact(_genuine(monkeypatch), **{**_id_kwargs(), "form": "10-Q"})

    def test_wrong_availability(self, monkeypatch):
        with pytest.raises(ValueError):
            bridge_share_fact(_genuine(monkeypatch),
                              **{**_id_kwargs(), "availability": "2000-01-01T00:00:00+00:00"})

    def test_wrong_metric(self, monkeypatch):
        g = _genuine(monkeypatch)
        with pytest.raises(ValueError):
            bridge_share_fact(replace(g, provenance=replace(g.provenance, metric="weighted_avg_basic")),
                              **_id_kwargs())

    def test_wrong_caliber(self, monkeypatch):
        g = _genuine(monkeypatch)
        with pytest.raises(ValueError):
            bridge_share_fact(replace(g, caliber="weighted_avg_basic"), **_id_kwargs())

    def test_wrong_dimensions(self, monkeypatch):
        g = _genuine(monkeypatch)
        with pytest.raises(ValueError):
            bridge_share_fact(replace(g, dimensions='xbrl-dims/v1:[["A","B"]]'), **_id_kwargs())

    def test_wrong_class_identity(self, monkeypatch):
        g = _genuine(monkeypatch)
        with pytest.raises(ValueError):
            bridge_share_fact(replace(g, provenance=replace(g.provenance, target_share_class="ClassX")),
                              **_id_kwargs())

    def test_modified_value(self, monkeypatch):
        g = _genuine(monkeypatch)
        with pytest.raises(ValueError):
            bridge_share_fact(replace(g, value=4242.0), **_id_kwargs())

    def test_modified_unit(self, monkeypatch):
        g = _genuine(monkeypatch)
        with pytest.raises(ValueError):
            bridge_share_fact(replace(g, unit="shares_millions"), **_id_kwargs())

    def test_cross_filing_bridged_transplant(self, monkeypatch):
        b = _bridged(monkeypatch)
        moved = replace(b, value=9999.0)
        assert _trusted_provenance(moved, basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                   scope=ShareScope.ISSUER_WIDE) is False

    def test_legacy_untrusted_sharefact(self):
        legacy = ShareFact(
            value=1000.0, unit="shares", concept="EntityCommonStockSharesOutstanding",
            caliber="period_end_dei", period_end="2025-09-30", period_type="instant",
            filing_date="2025-10-30", form_type="10-K", accession_number=_A_CLEAN,
            source="edgartools", dimensions="xbrl-dims/v1:[]",
        )
        with pytest.raises(ValueError):
            bridge_share_fact(legacy, **_id_kwargs())

    def test_fake_t66_upstream_rejected(self, monkeypatch):
        g = _genuine(monkeypatch)
        fake = replace(g, provenance=SimpleNamespace(cik="320193", accession=_A_CLEAN))
        with pytest.raises(ValueError):
            bridge_share_fact(fake, **_id_kwargs())


class TestFinancialUnchanged:
    def test_share_fact_provenance_branch_unchanged(self):
        # A fabricated financial ShareFactProvenance (upstream None) still fails closed.
        prov = ShareFactProvenance(fact_digest="x", composition_digest="y", upstream=None)
        legacy = ShareFact(
            value=1000.0, unit="shares", concept="EntityCommonStockSharesOutstanding",
            caliber="period_end", period_end="2025-09-30", period_type="instant",
            filing_date="2025-10-30", form_type="10-K", accession_number=_A_CLEAN,
            source="edgar", dimensions="xbrl-dims/v1:[]", provenance=prov,
        )
        assert _trusted_provenance(legacy, basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                   scope=ShareScope.ISSUER_WIDE) is False


class TestG1ReadSideSubstitution:
    """T116 G1: a bridged provenance must not retain trust when its embedded Phase C
    provenance is substituted with one from a DIFFERENT accession.

    The second fact shares cik + availability with the first, so the bridge's cik /
    availability / fact-digest checks all pass for the substituted object — only the
    read-side ``pc.verify`` (Phase C accession/payload binding) can reject it. This
    isolates the T116 M1 mutation.
    """

    def _genuine_b(self, monkeypatch):
        _setup_transport(monkeypatch)
        from data import filing_share_extractor as fse
        monkeypatch.setattr(
            fse, "_get_latest_filings",
            lambda cik, forms, limit=5: [_filing(_B_CLEAN, _B_RAW)],
        )
        fse.FilingShareExtractor._MEM.clear()
        r = ingest_share_facts("X", cutoff=_CUTOFF_OK, client=_FakeTransport(_XML))
        assert r.facts, "second producer produced no facts"
        return r.facts[0]

    def test_substituted_different_accession_rejected(self, monkeypatch):
        basis, scope = ShareBasis.POINT_IN_TIME_OUTSTANDING, ShareScope.ISSUER_WIDE

        # 1. Genuine fact A (accession A1) bridged and trusted.
        b = _bridged(monkeypatch)
        pc_a = b.provenance.phase_c
        assert _trusted_provenance(b, basis=basis, scope=scope, cik=pc_a.cik,
                                   availability=pc_a.availability) is True

        # 2. Genuine fact B from a different accession; same cik + availability.
        pc_b = self._genuine_b(monkeypatch).provenance
        assert isinstance(pc_b, ComposedShareProvenance)
        assert pc_b.accession != pc_a.accession
        assert pc_b.cik == pc_a.cik
        assert pc_b.availability == pc_a.availability

        # 3. Substitute PC_B into P_A (non-mutating); keep fact A + declarations.
        tampered = replace(b, provenance=replace(b.provenance, phase_c=pc_b))
        assert tampered.accession_number == b.accession_number

        # 4. Read-side gate rejects the substituted object; the original stays trusted.
        assert _trusted_provenance(tampered, basis=basis, scope=scope, cik=pc_a.cik,
                                   availability=pc_a.availability) is False
        assert _trusted_provenance(b, basis=basis, scope=scope, cik=pc_a.cik,
                                   availability=pc_a.availability) is True

        # 5. Public Evidence boundary refuses it (UNTRUSTED_PROVENANCE, not an exception).
        ev = build_share_count_evidence(
            tampered, basis=basis, scope=scope, cik=pc_a.cik,
            expected_cik=pc_a.cik, expected_accession=pc_a.accession,
            cutoff=_CUTOFF_OK, availability=pc_a.availability,
        )
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons
