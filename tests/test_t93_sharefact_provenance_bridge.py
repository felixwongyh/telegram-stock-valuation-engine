"""T93 — Genuine SEC ShareFact provenance bridge components.

Tests the bounded, additive bridge scaffolding:
- ``canonical_dimensions`` (deterministic structured dimensions; replaces str(dict)).
- ``SecProvenance.dimensions`` and its ``as_dict`` coverage.
- ``ComposedObservation`` share fields and ``as_dict``.
- ``_composition_digest`` covering the share-observation fields.
- ``SecEdgarClient.fetch_raw`` (verbatim XML + sha256, no JSON requirement).

The genuine end-to-end positive provenance path is NOT exercised here: it needs a
real SEC filing-instance fetch, which is unavailable offline. Fail-closed behaviour
is asserted (a valid ShareFact is still UNTRUSTED_PROVENANCE).
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from analysis.sec_concept_mapping_composer import ComposedObservation
from analysis.sec_evidence_ingestion import _composition_digest
from analysis.metric_reconciliation import CanonicalMetric
from analysis.share_count_evidence import (
    ShareBasis,
    ShareScope,
    build_share_count_evidence,
)
from data.filing_facts import SecProvenance
from tests._sec_test_transport import sec_test_client
from data.sec_edgar_client import SecFetchStatus, TEST_USER_AGENT
from data.share_count_engine import ShareFact, _DIMENSIONS_INVALID, canonical_dimensions


# ---------------------------------------------------------------------------
# canonical_dimensions — deterministic structured dimensions
# ---------------------------------------------------------------------------
class TestCanonicalDimensions:
    def test_order_independent(self):
        a = canonical_dimensions({"b": "Y", "a": "X"})
        b = canonical_dimensions({"a": "X", "b": "Y"})
        assert a == b == 'xbrl-dims/v1:[["a","X"],["b","Y"]]'

    def test_iterable_of_pairs_equivalent_to_mapping(self):
        assert canonical_dimensions([("a", "X"), ("b", "Y")]) == \
            canonical_dimensions({"a": "X", "b": "Y"})

    def test_missing_distinct_from_empty_and_empty_list(self):
        assert canonical_dimensions(None) is None
        assert canonical_dimensions({}) == "xbrl-dims/v1:[]"
        assert canonical_dimensions(None) != canonical_dimensions({})

    def test_legacy_string_tagged_opaque(self):
        assert canonical_dimensions("") == "xbrl-dims/legacy:"
        assert canonical_dimensions("ClassA") == "xbrl-dims/legacy:ClassA"

    def test_no_case_folding(self):
        assert canonical_dimensions({"a": "X"}) != canonical_dimensions({"a": "x"})

    def test_no_whitespace_stripping(self):
        assert canonical_dimensions({"a": "X"}) != canonical_dimensions({"a": " X"})
        assert canonical_dimensions({"a": "X"}) != canonical_dimensions({"a": "X "})

    def test_malformed_non_string_member_fails_closed(self):
        assert canonical_dimensions({"a": 1}) is _DIMENSIONS_INVALID
        assert canonical_dimensions({1: "X"}) is _DIMENSIONS_INVALID

    def test_malformed_structure_fails_closed(self):
        assert canonical_dimensions(42) is _DIMENSIONS_INVALID
        assert canonical_dimensions([("a", "X", "extra")]) is _DIMENSIONS_INVALID

    def test_deterministic_round_trip(self):
        s = canonical_dimensions({"us-gaap:StatementClassOfStockAxis": "ClassA"})
        assert s == 'xbrl-dims/v1:[["us-gaap:StatementClassOfStockAxis","ClassA"]]'
        # idempotent for the canonical string
        assert canonical_dimensions(s) == s


# ---------------------------------------------------------------------------
# SecProvenance.dimensions
# ---------------------------------------------------------------------------
def _prov(**over) -> SecProvenance:
    base = dict(
        cik="0000320193", accession_number="A1", form="10-K",
        filed=date(2025, 10, 30), period_end=date(2025, 9, 30),
        concept="dei:EntityCommonStockSharesOutstanding", unit="shares",
        source_evidence_id="sec:x", source_sha256="deadbeef",
    )
    base.update(over)
    return SecProvenance(**base)


class TestSecProvenanceDimensions:
    def test_default_empty(self):
        assert _prov().dimensions == ()
        assert _prov().as_dict()["dimensions"] == []

    def test_dimensions_in_as_dict(self):
        p = _prov(dimensions=(("ax", "ClassA"),))
        assert p.as_dict()["dimensions"] == [["ax", "ClassA"]]


# ---------------------------------------------------------------------------
# ComposedObservation share fields
# ---------------------------------------------------------------------------
def _obs(**over) -> ComposedObservation:
    base = dict(
        metric=CanonicalMetric.REVENUE,
        fact=SimpleNamespace(value=100.0),
        decision=SimpleNamespace(status=SimpleNamespace(value="accepted"),
                                 fingerprint=lambda: "fp"),
        concept="dei:EntityCommonStockSharesOutstanding", namespace="dei",
        unit="shares", period_end=date(2025, 9, 30), accession_number="A1",
        cik="0000320193", form="10-K", rule_id="r", rule_rationale="rr", priority=0,
    )
    base.update(over)
    return ComposedObservation(**base)


class TestComposedObservationShareFields:
    def test_defaults(self):
        o = _obs()
        assert o.dimensions == () and o.caliber is None and o.scope is None
        assert o.period_start is None and o.availability is None
        assert o.target_ticker is None and o.target_share_class is None

    def test_share_fields_in_as_dict(self):
        o = _obs(
            dimensions=(("ax", "ClassA"),), caliber="period_end_dei",
            scope="issuer_wide", availability=datetime(2025, 10, 30, tzinfo=timezone.utc),
            target_ticker="AAPL", target_share_class="Common",
        )
        d = o.as_dict()
        assert d["dimensions"] == [["ax", "ClassA"]]
        assert d["caliber"] == "period_end_dei"
        assert d["scope"] == "issuer_wide"
        assert d["target_ticker"] == "AAPL"
        assert d["target_share_class"] == "Common"
        assert d["availability"] is not None


# ---------------------------------------------------------------------------
# _composition_digest covers the share-observation fields
# ---------------------------------------------------------------------------
def _digest_comp(**obs_over):
    obs = SimpleNamespace(
        metric=SimpleNamespace(value="shares_outstanding"),
        concept="dei:EntityCommonStockSharesOutstanding",
        unit="shares", period_end=date(2025, 9, 30),
        accession_number="A1", cik="320193",
        fact=SimpleNamespace(value=100.0,
                             provenance=SimpleNamespace(as_dict=lambda: {"source_sha256": "s1"})),
        decision=SimpleNamespace(fingerprint=lambda: "fp1"),
        availability=None, caliber=None, scope=None, target_ticker=None,
        target_share_class=None,
    )
    for k, v in obs_over.items():
        setattr(obs, k, v)
    return SimpleNamespace(accepted=(obs,), annual={}, refusals=(), debt_selection_ok=None)


class TestCompositionDigestCoversShareFields:
    @pytest.mark.parametrize("field,value", [
        ("caliber", "period_end_dei"),
        ("scope", "issuer_wide"),
        ("target_ticker", "AAPL"),
        ("target_share_class", "ClassA"),
        ("availability", datetime(2025, 10, 30, tzinfo=timezone.utc)),
    ])
    def test_share_field_changes_digest(self, field, value):
        assert _composition_digest(_digest_comp()) != \
            _composition_digest(_digest_comp(**{field: value}))

    def test_dimensions_change_digest(self):
        # dimensions flow through provenance.as_dict() → composition digest.
        base = _digest_comp()
        other = _digest_comp()
        other.accepted[0].fact.provenance = SimpleNamespace(
            as_dict=lambda: {"source_sha256": "s1", "dimensions": [["ax", "ClassB"]]})
        assert _composition_digest(base) != _composition_digest(other)


# ---------------------------------------------------------------------------
# SecEdgarClient.fetch_raw — verbatim bytes + sha256, no JSON requirement
# ---------------------------------------------------------------------------
class _Resp:
    def __init__(self, status: int, content: bytes):
        self.status_code = status
        self.content = content


class _Client:
    def __init__(self, resp):
        self._resp = resp

    def get(self, url, headers=None):  # noqa: ARG002
        return self._resp

    def close(self):
        pass


def _client(resp):
    return sec_test_client(user_agent=TEST_USER_AGENT, allow_test_user_agent=True,
                          client=_Client(resp), min_interval_seconds=0.0,
                          sleep_fn=lambda _s: None)


class TestFetchRaw:
    def test_raw_xml_ok_and_sha(self):
        body = b"<xbrl><fact>1</fact></xbrl>"
        out = _client(_Resp(200, body)).fetch_raw("https://data.sec.gov/x/y_htm.xml")
        assert out.status is SecFetchStatus.OK
        assert out.body == body
        assert out.sha256 == hashlib.sha256(body).hexdigest()

    def test_json_path_still_rejects_non_json(self):
        out = _client(_Resp(200, b"<not-json>")).fetch_companyfacts("0000320193")
        assert out.status is SecFetchStatus.MALFORMED_JSON

    def test_raw_empty_body_not_ok(self):
        out = _client(_Resp(200, b"")).fetch_raw("https://data.sec.gov/x/y_htm.xml")
        assert out.status is SecFetchStatus.EMPTY_BODY


# ---------------------------------------------------------------------------
# Fail-closed preserved: no positive provenance path offline
# ---------------------------------------------------------------------------
class TestFailClosedPreserved:
    def test_valid_sharefact_still_untrusted(self):
        fact = ShareFact(
            value=100.0, unit="shares",
            concept="dei:EntityCommonStockSharesOutstanding", caliber="period_end",
            period_end="2025-09-30", period_start=None, period_type="instant",
            filing_date="2025-10-30", form_type="10-K", accession_number="A1",
            source="filing_xbrl", dimensions="",
        )
        ev = build_share_count_evidence(
            fact, basis=ShareBasis.POINT_IN_TIME_OUTSTANDING, scope=ShareScope.ISSUER_WIDE,
            cik="0000320193", target_ticker="AAPL", target_share_class="Common",
        )
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons
