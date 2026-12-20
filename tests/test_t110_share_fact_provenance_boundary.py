"""T110 — trust-boundary repair: P1 (authenticated origin) + P6 (marker) + binding.

Exercises the repaired producer against the T109 REJECT findings.
"""

from __future__ import annotations

import copy
from dataclasses import replace

import pytest

from analysis.share_fact_producer import (
    ComposedShareProvenance,
    ingest_share_facts,
    produce_share_facts,
    trusted_share_provenance,
)
from tests.test_t108_share_fact_producer import _CUTOFF_OK, _fact, _genuine, _id_kwargs


# ---------------------------------------------------------------------------
# P1 — fabricated facts cannot obtain trusted provenance
# ---------------------------------------------------------------------------
class TestP1:
    def test_old_shape_rejected(self):
        # The former public shape passed an iterable of facts as the first arg.
        with pytest.raises(TypeError):
            ingest_share_facts([_fact()], cutoff=_CUTOFF_OK)

    def test_produce_share_facts_never_mints(self):
        sf = produce_share_facts([_fact()], cutoff=_CUTOFF_OK).facts[0]
        assert sf.provenance is None
        assert trusted_share_provenance(sf, **_id_kwargs()) is False

    def test_fabricated_fact_with_fake_digest_gets_no_provenance(self):
        # Plausible cik/accession/url/form/period + fake 64-hex digest.
        fabricated = _fact(value=1000.0, identity=_ident_fake())
        r = produce_share_facts([fabricated], cutoff=_CUTOFF_OK)
        assert r.facts and all(f.provenance is None for f in r.facts)
        for f in r.facts:
            assert trusted_share_provenance(f, **_id_kwargs()) is False


def _ident_fake():
    from tests.test_t102_t101_amendments import _A_CLEAN, _ident
    return _ident(_A_CLEAN, "f" * 64)


# ---------------------------------------------------------------------------
# P6 — direct construction / marker
# ---------------------------------------------------------------------------
class TestP6:
    def test_direct_construction_fails(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        # Copy every field but the marker (defaults to None on direct construction).
        direct = ComposedShareProvenance(
            cik=genuine.provenance.cik, accession=genuine.provenance.accession,
            form=genuine.provenance.form, period=genuine.provenance.period,
            instance_url=genuine.provenance.instance_url,
            payload_sha256=genuine.provenance.payload_sha256,
            availability=genuine.provenance.availability,
            metric=genuine.provenance.metric, caliber=genuine.provenance.caliber,
            period_type=genuine.provenance.period_type, value=genuine.provenance.value,
            unit=genuine.provenance.unit, scope=genuine.provenance.scope,
            concept=genuine.provenance.concept, period_end=genuine.provenance.period_end,
            dimensions=genuine.provenance.dimensions,
            target_share_class=genuine.provenance.target_share_class,
            period_start=genuine.provenance.period_start,
            filing_date=genuine.provenance.filing_date,
            fact_digest=genuine.provenance.fact_digest,
            observation_digest=genuine.provenance.observation_digest,
        )
        assert direct.marker is None
        assert trusted_share_provenance(replace(genuine, provenance=direct), **_id_kwargs()) is False

    def test_marker_none_explicit(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        assert trusted_share_provenance(
            replace(genuine, provenance=replace(genuine.provenance, marker=None)),
            **_id_kwargs()) is False

    def test_marker_incorrect(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        assert trusted_share_provenance(
            replace(genuine, provenance=replace(genuine.provenance, marker=object())),
            **_id_kwargs()) is False

    def test_copied_provenance_other_fact(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        with pytest.raises(TypeError):
            copy.copy(genuine.provenance)  # non-serialisable → not copyable
        # A transplant to a different fact still fails verification.
        other = replace(genuine, value=4242.0)
        assert trusted_share_provenance(other, **_id_kwargs()) is False


# ---------------------------------------------------------------------------
# Complete verification binding
# ---------------------------------------------------------------------------
class TestBinding:
    def test_omitted_identity_fails(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        assert trusted_share_provenance(genuine) is False

    def test_partial_identity_fails(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        assert trusted_share_provenance(genuine, cik="320193") is False

    def test_observation_digest_recomputed(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        bad = replace(genuine.provenance, observation_digest="deadbeef")
        assert trusted_share_provenance(replace(genuine, provenance=bad), **_id_kwargs()) is False

    def test_stored_field_tamper_breaks_observation_digest(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        bad = replace(genuine.provenance, value="9999")
        assert trusted_share_provenance(replace(genuine, provenance=bad), **_id_kwargs()) is False

    def test_changed_availability(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        kw = dict(_id_kwargs())
        kw["availability"] = "2000-01-01T00:00:00+00:00"
        assert trusted_share_provenance(genuine, **kw) is False

    def test_changed_payload_digest(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        kw = dict(_id_kwargs())
        kw["payload_sha256"] = "b" * 64
        assert trusted_share_provenance(genuine, **kw) is False

    def test_wrong_cik(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        kw = dict(_id_kwargs())
        kw["cik"] = "999999"
        assert trusted_share_provenance(genuine, **kw) is False

    def test_wrong_form(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        kw = dict(_id_kwargs())
        kw["form"] = "10-Q"
        assert trusted_share_provenance(genuine, **kw) is False

    def test_wrong_instance_url(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        kw = dict(_id_kwargs())
        kw["instance_url"] = "https://www.sec.gov/Archives/edgar/data/320193/other/x.xml"
        assert trusted_share_provenance(genuine, **kw) is False

    def test_cross_filing_transplant(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        other_accession = "000032019324000456"
        moved = replace(genuine, accession_number=other_accession)
        kw = dict(_id_kwargs())
        kw["accession"] = other_accession
        assert trusted_share_provenance(moved, **kw) is False

    def test_mutated_scope_metric_via_provenance(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        bad = replace(genuine.provenance, metric="weighted_avg_basic")
        assert trusted_share_provenance(replace(genuine, provenance=bad), **_id_kwargs()) is False

    def test_mutated_fact_digest(self, monkeypatch):
        genuine = _genuine(monkeypatch)
        bad = replace(genuine.provenance, fact_digest="deadbeef")
        assert trusted_share_provenance(replace(genuine, provenance=bad), **_id_kwargs()) is False


# ---------------------------------------------------------------------------
# T93 name-collision resolution
# ---------------------------------------------------------------------------
class TestNameCollision:
    def test_no_t93_collision(self):
        import analysis.share_fact_producer as sp
        # New producer uses an unambiguous name; the T93 minting name is not reused.
        assert hasattr(sp, "_mint_composed_share_provenance")
        assert not hasattr(sp, "_mint_share_fact_provenance")
        # T93 minting function remains present and untouched.
        import analysis.share_count_evidence as sce
        assert hasattr(sce, "_mint_share_fact_provenance")
