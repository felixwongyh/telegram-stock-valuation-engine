"""SOTP segment / SEC XBRL association evidence lock.

Every fixture here is a hand-built miniature of a structure observed in a real
filing during the sprint, with the real shapes preserved and the volume
removed. The shapes that matter, and why:

* ``BRK_B_*`` — business-segment axis defined by an *embedded* definition
  linkbase inside the ``.xsd`` (BRK-B ships no separate ``_def.xml``), and the
  segment members carry **no labels** at all, so identity must come from the
  member QName.
* ``JPM_*`` — a bank whose segment revenue concept is
  ``RevenuesNetOfInterestExpense``, not ``Revenues``, and whose segment facts
  carry ``ConsolidationItemsAxis = OperatingSegmentsMember``.
* ``CAT_*`` — the trap: ``FinancingReceivablePortfolioSegmentAxis`` has
  "Segment" in its name but is not a business segment, and the same member has
  both an operating-segment total and a geography-subdivided slice.
* ``V_*`` — no business-segment axis at all: a pure negative control.

All network access is faked. No test in this file touches the SEC.
"""
from __future__ import annotations

import json

from data.sec_segment_xbrl import (
    INSUFFICIENT_DATA,
    PERIOD_MISMATCH,
    SEGMENT_MEMBER_NOT_FOUND,
    VALUE_MISMATCH,
    VERIFIED,
    FilingArtifactStore,
    SecSegmentXbrlResolver,
    build_taxonomy,
    canonical_qname,
    classify_domain,
    parse_instance,
    tolerance_for_decimals,
    values_match,
)


# ---------------------------------------------------------------------------
# Fake SEC transport
# ---------------------------------------------------------------------------


class _Resp:
    def __init__(self, status_code=200, text="", payload=None):
        self.status_code = status_code
        self.text = text
        self.content = text.encode("utf-8") if text else b""
        self._payload = payload

    def json(self):
        if self._payload is not None:
            return self._payload
        return json.loads(self.text)


class FakeSec:
    """Serves filing artifacts by URL substring; records every URL touched."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, headers=None, **kw):
        self.calls.append(url)
        for needle, resp in self.routes.items():
            if needle in url:
                return resp
        return _Resp(404, "")

    def close(self):
        pass


def _index_key(accession: str) -> str:
    """URL fragment for a filing directory index.

    EDGAR archive paths use the dash-stripped accession, so a route key built
    from the dashed form would never match.
    """
    return f"/{accession.replace('-', '')}/index.json"


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------

_NS = '''xmlns:xbrli="http://www.xbrl.org/2003/instance"
     xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
     xmlns:us-gaap="http://fasb.org/us-gaap/2025"
     xmlns:srt="http://fasb.org/srt/2025"
     xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
     xmlns:link="http://www.xbrl.org/2003/linkbase"
     xmlns:xlink="http://www.w3.org/1999/xlink"
     xmlns:dei="http://xbrl.sec.gov/dei/2025"
     xmlns:co="http://example.com/co/2025"'''


def _unit(uid="usd"):
    return (
        f'<xbrli:unit id="{uid}">'
        "<xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>"
    )


def _ctx_duration(cid, start, end, dims=()):
    members = "".join(
        f'<xbrldi:explicitMember dimension="{a}">{m}</xbrldi:explicitMember>'
        for a, m in dims
    )
    seg = f"<xbrli:segment>{members}</xbrli:segment>" if members else ""
    return (
        f'<xbrli:context id="{cid}">'
        '<xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">'
        "0000000000</xbrli:identifier></xbrli:entity>"
        f"<xbrli:period><xbrli:startDate>{start}</xbrli:startDate>"
        f"<xbrli:endDate>{end}</xbrli:endDate></xbrli:period>"
        f"{seg}</xbrli:context>"
    )


def _fact(concept, ctx, value, decimals="-6", unit="usd", prefix="us-gaap"):
    return (
        f'<{prefix}:{concept} contextRef="{ctx}" unitRef="{unit}" '
        f'decimals="{decimals}">{value}</{prefix}:{concept}>'
    )


def _instance(body):
    return f'<?xml version="1.0" encoding="UTF-8"?><xbrli:xbrl {_NS}>{body}</xbrli:xbrl>'


def _def_linkbase(axis_domain, domain_members, labels=None):
    """Definition+label linkbase.

    ``axis_domain`` maps axis qname -> domain qname. ``domain_members`` maps
    domain qname -> [member qnames]. QNames use the linkbase underscore form,
    which is what a real ``href`` fragment looks like.
    """
    parts = []
    for axis, dom in axis_domain.items():
        parts.append(f'<link:loc xlink:type="locator" xlink:label="l_{axis}" xlink:href="#{axis}"/>')
        parts.append(f'<link:loc xlink:type="locator" xlink:label="l_{dom}" xlink:href="#{dom}"/>')
    for dom, members in domain_members.items():
        for m in members:
            parts.append(f'<link:loc xlink:type="locator" xlink:label="l_{m}" xlink:href="#{m}"/>')
    for axis, dom in axis_domain.items():
        parts.append(
            f'<link:definitionArc xlink:type="arc" '
            f'xlink:arcrole="http://xbrl.org/int/dim/arcrole/dimension-domain" '
            f'xlink:from="l_{axis}" xlink:to="l_{dom}"/>'
        )
    for dom, members in domain_members.items():
        for m in members:
            parts.append(
                f'<link:definitionArc xlink:type="arc" '
                f'xlink:arcrole="http://xbrl.org/int/dim/arcrole/domain-member" '
                f'xlink:from="l_{dom}" xlink:to="l_{m}"/>'
            )
    for m, text in (labels or {}).items():
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        parts.append(f'<link:loc xlink:type="locator" xlink:label="lb_{m}" xlink:href="#{m}"/>')
        parts.append(
            f'<link:label xlink:type="resource" xlink:label="lab_{m}" '
            f'xlink:role="http://www.xbrl.org/2003/role/label">{safe}</link:label>'
        )
        parts.append(
            f'<link:labelArc xlink:type="arc" '
            f'xlink:arcrole="http://www.xbrl.org/2003/arcrole/concept-label" '
            f'xlink:from="lb_{m}" xlink:to="lab_{m}"/>'
        )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<link:linkbase {_NS}>'
        f'<link:definitionLink xlink:type="extended" '
        f'xlink:role="http://example.com/role/Segments">{"".join(parts)}</link:definitionLink>'
        "</link:linkbase>"
    )


# ---------------------------------------------------------------------------
# BRK-B: embedded linkbase, unlabelled members, Revenues
# ---------------------------------------------------------------------------

BRKB_CIK = "1067983"
BRKB_ACC = "0001193125-26-083899"

_BRKB_INSTANCE = _instance(
    _unit()
    + _ctx_duration("c_man", "2025-01-01", "2025-12-31",
                    [("us-gaap:StatementBusinessSegmentsAxis", "co:ManufacturingBusinessesMember")])
    + _ctx_duration("c_bnsf", "2025-01-01", "2025-12-31",
                    [("us-gaap:StatementBusinessSegmentsAxis", "co:BurlingtonNorthernSantaFeCorporationMember")])
    + _ctx_duration("c_man_prior", "2024-01-01", "2024-12-31",
                    [("us-gaap:StatementBusinessSegmentsAxis", "co:ManufacturingBusinessesMember")])
    # Consolidated total: no dimension. Must never be borrowed for a segment.
    + _ctx_duration("c_total", "2025-01-01", "2025-12-31")
    + _fact("Revenues", "c_man", 78390000000)
    + _fact("Revenues", "c_bnsf", 23441000000)
    + _fact("Revenues", "c_man_prior", 77148000000)
    + _fact("Revenues", "c_total", 424232000000)
)

def _linkbase_inner(axis_domain, domain_members, labels=None):
    """Return the inner XML of a definition+label linkbase (no wrapper)."""
    full = _def_linkbase(axis_domain, domain_members, labels)
    inner = full.split("<link:definitionLink", 1)[1]
    inner = "<link:definitionLink" + inner.rsplit("</link:linkbase>", 1)[0]
    return inner


# BRK-B ships its linkbases embedded in the .xsd and does not label members.
_BRKB_XSD = f"""<?xml version="1.0" encoding="UTF-8"?>
<xs:schema {_NS} xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:annotation><xs:appinfo>
  {_linkbase_inner(
      {"us-gaap_StatementBusinessSegmentsAxis": "us-gaap_SegmentDomain"},
      {"us-gaap_SegmentDomain": [
          "co_ManufacturingBusinessesMember",
          "co_BurlingtonNorthernSantaFeCorporationMember",
      ]},
      labels=None,
  )}
  </xs:appinfo></xs:annotation>
</xs:schema>"""


def _brkb_routes():
    return {
        _index_key(BRKB_ACC): _Resp(payload={
            "directory": {"item": [
                {"name": "brka-20251231.xsd"},
                {"name": "brka-20251231_htm.xml"},
            ]}
        }),
        "brka-20251231_htm.xml": _Resp(text=_BRKB_INSTANCE),
        "brka-20251231.xsd": _Resp(text=_BRKB_XSD),
        "submissions/CIK": _Resp(payload={
            "filings": {"recent": {
                "form": ["10-K"],
                "accessionNumber": [BRKB_ACC],
                "filingDate": ["2026-03-02"],
                "reportDate": ["2025-12-31"],
            }}
        }),
    }


# ---------------------------------------------------------------------------
# JPM: bank revenue concept + ConsolidationItemsAxis
# ---------------------------------------------------------------------------

JPM_CIK = "19617"
JPM_ACC = "0001628280-26-008131"

_JPM_INSTANCE = _instance(
    _unit()
    + _ctx_duration("c_ccb", "2025-01-01", "2025-12-31", [
        ("srt:ConsolidationItemsAxis", "us-gaap:OperatingSegmentsMember"),
        ("us-gaap:StatementBusinessSegmentsAxis", "co:ConsumerCommunityBankingMember"),
    ])
    + _ctx_duration("c_cib", "2025-01-01", "2025-12-31", [
        ("srt:ConsolidationItemsAxis", "us-gaap:OperatingSegmentsMember"),
        ("us-gaap:StatementBusinessSegmentsAxis", "co:CommercialAndInvestmentBankMember"),
    ])
    + _fact("RevenuesNetOfInterestExpense", "c_ccb", 76029000000)
    + _fact("RevenuesNetOfInterestExpense", "c_cib", 78454000000)
)

_JPM_DEF = _def_linkbase(
    {"us-gaap_StatementBusinessSegmentsAxis": "us-gaap_SegmentDomain"},
    {"us-gaap_SegmentDomain": [
        "co_ConsumerCommunityBankingMember",
        "co_CommercialAndInvestmentBankMember",
    ]},
    labels={
        "co_ConsumerCommunityBankingMember": "Consumer & Community Banking",
        "co_CommercialAndInvestmentBankMember": "Commercial & Investment Bank",
    },
)


def _jpm_routes():
    return {
        _index_key(JPM_ACC): _Resp(payload={
            "directory": {"item": [
                {"name": "jpm-20251231_def.xml"},
                {"name": "jpm-20251231_htm.xml"},
            ]}
        }),
        "jpm-20251231_htm.xml": _Resp(text=_JPM_INSTANCE),
        "jpm-20251231_def.xml": _Resp(text=_JPM_DEF),
        "submissions/CIK": _Resp(payload={
            "filings": {"recent": {
                "form": ["10-K"],
                "accessionNumber": [JPM_ACC],
                "filingDate": ["2026-02-13"],
                "reportDate": ["2025-12-31"],
            }}
        }),
    }


# ---------------------------------------------------------------------------
# CAT: the "Segment" name trap + geography-subdivided slice
# ---------------------------------------------------------------------------

CAT_CIK = "18230"
CAT_ACC = "0000018230-26-000008"

_CAT_INSTANCE = _instance(
    _unit()
    # The genuine operating-segment total.
    + _ctx_duration("c_ci_total", "2025-01-01", "2025-12-31", [
        ("srt:ConsolidationItemsAxis", "us-gaap:OperatingSegmentsMember"),
        ("us-gaap:StatementBusinessSegmentsAxis", "co:ConstructionIndustriesMember"),
    ])
    # A geography-subdivided slice of the same member: NOT the segment total.
    + _ctx_duration("c_ci_na", "2025-01-01", "2025-12-31", [
        ("srt:ConsolidationItemsAxis", "co:OperatingSegmentsExcludingIntersegmentEliminationMember"),
        ("srt:StatementGeographicalAxis", "srt:NorthAmericaMember"),
        ("us-gaap:StatementBusinessSegmentsAxis", "co:ConstructionIndustriesMember"),
    ])
    # An intersegment elimination for the same member: negative, not the total.
    + _ctx_duration("c_ci_elim", "2025-01-01", "2025-12-31", [
        ("srt:ConsolidationItemsAxis", "us-gaap:IntersegmentEliminationMember"),
        ("us-gaap:StatementBusinessSegmentsAxis", "co:ConstructionIndustriesMember"),
    ])
    # A financing-receivable "segment" fact: the name trap.
    + _ctx_duration("c_finrec", "2025-01-01", "2025-12-31", [
        ("us-gaap:FinancingReceivablePortfolioSegmentAxis", "co:CustomerMember"),
    ])
    + _fact("Revenues", "c_ci_total", 25060000000)
    + _fact("Revenues", "c_ci_na", 14064000000)
    + _fact("Revenues", "c_ci_elim", -260000000)
    + _fact("Revenues", "c_finrec", 999000000)
)

_CAT_DEF = _def_linkbase(
    {
        "us-gaap_StatementBusinessSegmentsAxis": "us-gaap_SegmentDomain",
        # Deliberately present and deliberately NOT a segment domain.
        "us-gaap_FinancingReceivablePortfolioSegmentAxis":
            "us-gaap_FinancingReceivablePortfolioSegmentDomain",
        "srt_StatementGeographicalAxis": "srt_SegmentGeographicalDomain",
    },
    {
        "us-gaap_SegmentDomain": ["co_ConstructionIndustriesMember"],
        "us-gaap_FinancingReceivablePortfolioSegmentDomain": ["co_CustomerMember"],
        "srt_SegmentGeographicalDomain": ["srt_NorthAmericaMember"],
    },
)


def _cat_routes():
    return {
        _index_key(CAT_ACC): _Resp(payload={
            "directory": {"item": [
                {"name": "cat-20251231_def.xml"},
                {"name": "cat-20251231_htm.xml"},
            ]}
        }),
        "cat-20251231_htm.xml": _Resp(text=_CAT_INSTANCE),
        "cat-20251231_def.xml": _Resp(text=_CAT_DEF),
        "submissions/CIK": _Resp(payload={
            "filings": {"recent": {
                "form": ["10-K"],
                "accessionNumber": [CAT_ACC],
                "filingDate": ["2026-02-13"],
                "reportDate": ["2025-12-31"],
            }}
        }),
    }


# ---------------------------------------------------------------------------
# V: no business-segment axis at all
# ---------------------------------------------------------------------------

V_CIK = "1403161"
V_ACC = "0001403161-26-000134"

_V_INSTANCE = _instance(
    _unit()
    + _ctx_duration("c_dps", "2025-10-01", "2026-09-30", [
        ("srt:ProductOrServiceAxis", "co:DataProcessingRevenuesMember"),
    ])
    + _fact("Revenues", "c_dps", 16000000000)
)

_V_DEF = _def_linkbase(
    {"srt_ProductOrServiceAxis": "srt_ProductsAndServicesDomain"},
    {"srt_ProductsAndServicesDomain": ["co_DataProcessingRevenuesMember"]},
)


def _v_routes():
    return {
        _index_key(V_ACC): _Resp(payload={
            "directory": {"item": [
                {"name": "v-20260930_def.xml"},
                {"name": "v-20260930_htm.xml"},
            ]}
        }),
        "v-20260930_htm.xml": _Resp(text=_V_INSTANCE),
        "v-20260930_def.xml": _Resp(text=_V_DEF),
        "submissions/CIK": _Resp(payload={
            "filings": {"recent": {
                "form": ["10-K"],
                "accessionNumber": [V_ACC],
                "filingDate": ["2026-11-05"],
                "reportDate": ["2026-09-30"],
            }}
        }),
    }


def _resolver(tmp_path, routes, offline=False):
    client = FakeSec(routes)
    store = FilingArtifactStore(tmp_path / "cache", offline=offline, client=client)
    return SecSegmentXbrlResolver(store=store), client


# ===========================================================================
# Pure parsing
# ===========================================================================
class TestParseInstance:
    def test_contexts_carry_full_dimension_set(self):
        facts, units, contexts = parse_instance(_CAT_INSTANCE)
        na = [f for f in facts if f.context_id == "c_ci_na"][0]
        assert len(na.dimensions) == 3
        assert dict(na.dimensions)["srt:StatementGeographicalAxis"] == "srt:NorthAmericaMember"

    def test_units_read_measure_text_not_tag(self):
        _facts, units, _ctx = parse_instance(_JPM_INSTANCE)
        assert units["usd"] == ("iso4217_USD",)

    def test_fact_without_context_is_dropped(self):
        xml = _instance(_unit() + _fact("Revenues", "missing", 1))
        facts, _u, _c = parse_instance(xml)
        assert facts == []

    def test_instant_and_duration_distinguished(self):
        xml = _instance(
            _unit()
            + '<xbrli:context id="i"><xbrli:entity><xbrli:identifier scheme="s">1</xbrli:identifier>'
            "</xbrli:entity><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant>"
            "</xbrli:period></xbrli:context>"
            + _fact("Assets", "i", 100)
        )
        facts, _u, _c = parse_instance(xml)
        assert facts[0].period_type == "instant"

    def test_malformed_and_empty_return_nothing(self):
        assert parse_instance("<not-xml") == ([], {}, {})
        assert parse_instance("") == ([], {}, {})


class TestCanonicalQName:
    def test_colon_and_underscore_forms_agree(self):
        assert canonical_qname("us-gaap:Revenues") == canonical_qname("us-gaap_Revenues")

    def test_href_fragment_is_stripped(self):
        assert canonical_qname("https://x/y.xsd#us-gaap_Revenues") == "us-gaap_Revenues"

    def test_empty_is_empty(self):
        assert canonical_qname(None) == ""


class TestTolerance:
    def test_decimals_minus_six_is_half_a_million(self):
        assert tolerance_for_decimals(-6, 25060000000.0) == 500000.0

    def test_absent_decimals_is_tight_not_generous(self):
        # A broad default tolerance is how unrelated figures start matching.
        # The fallback is 1e-9 relative, i.e. about one dollar on a billion.
        assert tolerance_for_decimals(None, 1_000_000_000.0) < 2.0

    def test_value_within_tolerance_matches(self):
        assert values_match(25060400000.0, 25060000000.0, -6)

    def test_value_outside_tolerance_does_not_match(self):
        assert not values_match(25060900000.0, 25060000000.0, -6)


# ===========================================================================
# Axis semantics — the name trap
# ===========================================================================
class TestAxisSemantics:
    def test_business_segment_domain_is_operating_segment(self):
        cls, _ = classify_domain("us-gaap:SegmentDomain", "us-gaap:StatementBusinessSegmentsAxis")
        assert cls == "operating_segment"

    def test_financing_receivable_segment_axis_is_not_a_segment(self):
        # "Segment" appears in the axis name; the domain says otherwise.
        cls, _ = classify_domain(
            "us-gaap:FinancingReceivablePortfolioSegmentDomain",
            "us-gaap:FinancingReceivablePortfolioSegmentAxis",
        )
        assert cls != "operating_segment"

    def test_geography_axis_is_geography(self):
        cls, _ = classify_domain("srt:SegmentGeographicalDomain", "srt:StatementGeographicalAxis")
        assert cls == "geography"

    def test_product_axis_is_product(self):
        cls, _ = classify_domain("srt:ProductsAndServicesDomain", "srt:ProductOrServiceAxis")
        assert cls == "product"

    def test_axis_with_no_domain_is_unknown_not_guessed(self):
        cls, ev = classify_domain(None, "us-gaap:StatementBusinessSegmentsAxis")
        assert cls == "unknown"
        assert "no dimension-domain arc" in ev

    def test_cat_taxonomy_separates_the_two_segment_like_axes(self):
        tax = build_taxonomy([_CAT_DEF])
        assert tax.operating_segment_axes() == ["us-gaap_StatementBusinessSegmentsAxis"]
        assert "us-gaap_FinancingReceivablePortfolioSegmentAxis" in tax.axis_to_domain
        sem = tax.semantics_for("us-gaap_FinancingReceivablePortfolioSegmentAxis")
        assert not sem.is_operating_segment

    def test_embedded_xsd_linkbase_is_parsed(self):
        tax = build_taxonomy([_BRKB_XSD])
        assert tax.operating_segment_axes() == ["us-gaap_StatementBusinessSegmentsAxis"]
        assert len(tax.domain_to_members["us-gaap_SegmentDomain"]) == 2


# ===========================================================================
# Filing load
# ===========================================================================
class TestLoadFiling:
    def test_brkb_loads_with_metadata(self, tmp_path):
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, ev = r.load_filing(BRKB_CIK, BRKB_ACC, expected_form="10-K")
        assert f is not None
        assert ev.form_type == "10-K"
        assert ev.reporting_period == "2025-12-31"
        assert ev.instance_document == "brka-20251231_htm.xml"
        assert len(ev.instance_sha256) == 64

    def test_missing_filing_is_source_not_found_never_substituted(self, tmp_path):
        r, _ = _resolver(tmp_path, {})
        f, ev = r.load_filing("999", "0000000000-00-000000")
        assert f is None
        assert ev.validation_status == "SOURCE_NOT_FOUND"

    def test_wrong_form_is_rejected(self, tmp_path):
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, ev = r.load_filing(BRKB_CIK, BRKB_ACC, expected_form="10-Q")
        assert f is None
        assert ev.reason_codes == ["FORM_MISMATCH"]

    def test_period_mismatch_is_rejected(self, tmp_path):
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, ev = r.load_filing(BRKB_CIK, BRKB_ACC, expected_period="2020-12-31")
        assert f is None
        assert ev.validation_status == PERIOD_MISMATCH

    def test_filing_without_instance_is_reported(self, tmp_path):
        routes = {_index_key(BRKB_ACC): _Resp(payload={
            "directory": {"item": [{"name": "readme.txt"}]}
        })}
        r, _ = _resolver(tmp_path, routes)
        f, ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        assert f is None
        assert ev.reason_codes == ["INSTANCE_NOT_FOUND"]


# ===========================================================================
# Segment association — the positive cases
# ===========================================================================
class TestSegmentAssociation:
    def test_brkb_manufacturing_verified_without_member_labels(self, tmp_path):
        """BRK-B labels no members; identity must come from the QName."""
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, _ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        ev = r.resolve_segment(f, label="Manufacturing Businesses",
                               claimed={"revenue": 78390000000.0})
        assert ev.validation_status == VERIFIED
        assert ev.segment_associated
        assert ev.member_qname == "co_ManufacturingBusinessesMember"
        assert ev.member_label is None  # honest: the filing has no label
        assert ev.matched_fact_values["revenue"] == 78390000000.0
        assert "MEMBER_MATCHED_BY_EXACT_QNAME" in ev.reason_codes

    def test_jpm_uses_bank_revenue_concept_not_revenues(self, tmp_path):
        """A hardcoded ``Revenues`` assumption would fail this filing."""
        r, _ = _resolver(tmp_path, _jpm_routes())
        f, _ev = r.load_filing(JPM_CIK, JPM_ACC)
        ev = r.resolve_segment(f, label="Consumer & Community Banking",
                               claimed={"revenue": 76029000000.0})
        assert ev.validation_status == VERIFIED
        assert ev.matched_concepts == ["us-gaap:RevenuesNetOfInterestExpense"]
        assert ev.matched_units["revenue"] == "iso4217_USD"

    def test_consolidation_items_axis_does_not_block_association(self, tmp_path):
        """``ConsolidationItemsAxis = OperatingSegmentsMember`` is a label, not a slice."""
        r, _ = _resolver(tmp_path, _jpm_routes())
        f, _ev = r.load_filing(JPM_CIK, JPM_ACC)
        ev = r.resolve_segment(f, label="Consumer & Community Banking",
                               claimed={"revenue": 76029000000.0})
        assert ev.segment_associated

    def test_cat_operating_segment_total_verified(self, tmp_path):
        r, _ = _resolver(tmp_path, _cat_routes())
        f, _ev = r.load_filing(CAT_CIK, CAT_ACC)
        ev = r.resolve_segment(f, label="Construction Industries",
                               claimed={"revenue": 25060000000.0})
        assert ev.validation_status == VERIFIED
        assert ev.matched_fact_values["revenue"] == 25060000000.0
        assert ev.dimension_role == "operating_segment"

    def test_explicit_member_qname_is_authoritative(self, tmp_path):
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, _ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        ev = r.resolve_segment(f, label="anything at all",
                               member_qname="co:BurlingtonNorthernSantaFeCorporationMember",
                               claimed={"revenue": 23441000000.0})
        assert ev.validation_status == VERIFIED
        assert "MEMBER_MATCHED_BY_EXPLICIT_QNAME" in ev.reason_codes


# ===========================================================================
# Segment association — the refusals
# ===========================================================================
class TestRefusals:
    def test_geography_subdivided_slice_is_not_the_segment_total(self, tmp_path):
        """14.064B is North-America-only; the segment total is 25.06B."""
        r, _ = _resolver(tmp_path, _cat_routes())
        f, _ev = r.load_filing(CAT_CIK, CAT_ACC)
        ev = r.resolve_segment(f, label="Construction Industries",
                               claimed={"revenue": 14064000000.0})
        assert ev.validation_status == VALUE_MISMATCH
        assert not ev.segment_associated

    def test_intersegment_elimination_is_not_the_segment_total(self, tmp_path):
        r, _ = _resolver(tmp_path, _cat_routes())
        f, _ev = r.load_filing(CAT_CIK, CAT_ACC)
        ev = r.resolve_segment(f, label="Construction Industries",
                               claimed={"revenue": -260000000.0})
        assert ev.validation_status == VALUE_MISMATCH
        assert not ev.segment_associated

    def test_no_business_segment_axis_is_refused(self, tmp_path):
        """V has product/geography axes only. A product line is not a segment."""
        r, _ = _resolver(tmp_path, _v_routes())
        f, _ev = r.load_filing(V_CIK, V_ACC)
        ev = r.resolve_segment(f, label="Data Processing Revenues",
                               claimed={"revenue": 16000000000.0})
        assert ev.validation_status == SEGMENT_MEMBER_NOT_FOUND
        assert ev.reason_codes == ["NO_OPERATING_SEGMENT_AXIS"]
        assert not ev.segment_associated

    def test_financing_receivable_member_is_not_a_business_segment(self, tmp_path):
        r, _ = _resolver(tmp_path, _cat_routes())
        f, _ev = r.load_filing(CAT_CIK, CAT_ACC)
        ev = r.resolve_segment(f, label="Customer",
                               claimed={"revenue": 999000000.0})
        assert ev.validation_status == SEGMENT_MEMBER_NOT_FOUND
        assert not ev.segment_associated

    def test_unknown_member_is_not_matched(self, tmp_path):
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, _ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        ev = r.resolve_segment(f, label="Aerospace Division",
                               claimed={"revenue": 1.0})
        assert ev.validation_status == SEGMENT_MEMBER_NOT_FOUND
        assert not ev.segment_associated

    def test_wrong_value_is_value_mismatch(self, tmp_path):
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, _ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        ev = r.resolve_segment(f, label="Manufacturing Businesses",
                               claimed={"revenue": 80000000000.0})
        assert ev.validation_status == VALUE_MISMATCH
        assert not ev.segment_associated

    def test_member_disclosed_but_no_claim_is_insufficient_not_verified(self, tmp_path):
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, _ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        ev = r.resolve_segment(f, label="Manufacturing Businesses", claimed={})
        assert ev.validation_status == INSUFFICIENT_DATA
        assert not ev.segment_associated

    def test_prior_year_only_period_is_period_mismatch(self, tmp_path):
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, _ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        ev = r.resolve_segment(f, label="Manufacturing Businesses",
                               claimed={"revenue": 77148000000.0},
                               claimed_period="2019-12-31")
        assert ev.validation_status == PERIOD_MISMATCH

    def test_consolidated_total_is_never_borrowed_for_a_segment(self, tmp_path):
        """The 424B consolidated figure must not satisfy a segment claim."""
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, _ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        ev = r.resolve_segment(f, label="Manufacturing Businesses",
                               claimed={"revenue": 424232000000.0})
        assert ev.validation_status == VALUE_MISMATCH

    def test_duplicate_disclosure_prefers_bare_segment_axis_and_records_all(self, tmp_path):
        """BRK-B states Revenues twice; the bare-axis fact wins, both are kept."""
        routes = _brkb_routes()
        routes["brka-20251231_htm.xml"] = _Resp(text=_instance(
            _unit()
            + _ctx_duration("c_bare", "2025-01-01", "2025-12-31", [
                ("us-gaap:StatementBusinessSegmentsAxis", "co:ManufacturingBusinessesMember"),
            ])
            + _ctx_duration("c_tagged", "2025-01-01", "2025-12-31", [
                ("srt:ConsolidationItemsAxis", "us-gaap:OperatingSegmentsMember"),
                ("us-gaap:StatementBusinessSegmentsAxis", "co:ManufacturingBusinessesMember"),
            ])
            + _fact("Revenues", "c_bare", 78390000000)
            + _fact("Revenues", "c_tagged", 78487000000)
        ))
        r, _ = _resolver(tmp_path, routes)
        f, _ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        ev = r.resolve_segment(f, label="Manufacturing Businesses",
                               claimed={"revenue": 78390000000.0})
        assert ev.validation_status == VERIFIED
        assert ev.matched_fact_values["revenue"] == 78390000000.0
        # Both candidate values survive in the evidence for audit.
        alts = ev.alternative_values["revenue"]
        assert set(alts.values()) == {78390000000.0, 78487000000.0}

    def test_true_ambiguity_with_equal_shape_is_refused(self, tmp_path):
        """Same shape, different values: nothing can separate them, so refuse."""
        routes = _brkb_routes()
        routes["brka-20251231_htm.xml"] = _Resp(text=_instance(
            _unit()
            + _ctx_duration("c_a", "2025-01-01", "2025-12-31", [
                ("us-gaap:StatementBusinessSegmentsAxis", "co:ManufacturingBusinessesMember"),
            ])
            + _ctx_duration("c_b", "2025-01-01", "2025-12-31", [
                ("us-gaap:StatementBusinessSegmentsAxis", "co:ManufacturingBusinessesMember"),
            ])
            + _fact("Revenues", "c_a", 78390000000)
            + _fact("Revenues", "c_b", 78487000000)
        ))
        r, _ = _resolver(tmp_path, routes)
        f, _ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        ev = r.resolve_segment(f, label="Manufacturing Businesses",
                               claimed={"revenue": 78390000000.0})
        assert ev.validation_status == "DIMENSION_AMBIGUOUS"
        assert not ev.segment_associated


# ===========================================================================
# Offline behaviour — the defect that started this
# ===========================================================================
class TestOffline:
    def test_offline_resolver_makes_no_network_call(self, tmp_path):
        client = FakeSec(_brkb_routes())
        store = FilingArtifactStore(tmp_path / "cache", offline=True, client=client)
        r = SecSegmentXbrlResolver(store=store)
        f, ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        assert f is None
        assert ev.validation_status == "SOURCE_NOT_FOUND"
        assert client.calls == []

    def test_offline_replays_from_cache(self, tmp_path):
        # Warm the cache online, then prove an offline resolver reads it.
        r1, _ = _resolver(tmp_path, _brkb_routes())
        f1, _ = r1.load_filing(BRKB_CIK, BRKB_ACC)
        assert f1 is not None

        client2 = FakeSec({})
        store2 = FilingArtifactStore(tmp_path / "cache", offline=True, client=client2)
        r2 = SecSegmentXbrlResolver(store=store2)
        f2, ev2 = r2.load_filing(BRKB_CIK, BRKB_ACC)
        assert f2 is not None
        assert client2.calls == []
        ev = r2.resolve_segment(f2, label="Manufacturing Businesses",
                                claimed={"revenue": 78390000000.0})
        assert ev.validation_status == VERIFIED

    def test_cache_key_includes_accession_and_parser_version(self, tmp_path):
        store = FilingArtifactStore(tmp_path / "c", offline=True, parser_version="7")
        p = store._path_for("1067983", "0001193125-26-083899", "x.xml")
        assert "000119312526083899" in str(p)
        assert "v7" in str(p)

    def test_tampered_cache_is_not_trusted(self, tmp_path):
        r1, _ = _resolver(tmp_path, _brkb_routes())
        r1.load_filing(BRKB_CIK, BRKB_ACC)
        # Corrupt a cached artifact; the digest check must reject it.
        for p in (tmp_path / "cache").rglob("*.xml"):
            if p.name.endswith(".meta.json"):
                continue
            p.write_text("<xbrli:xbrl/>")
            break
        client2 = FakeSec({})
        store2 = FilingArtifactStore(tmp_path / "cache", offline=True, client=client2)
        f2, ev2 = SecSegmentXbrlResolver(store=store2).load_filing(BRKB_CIK, BRKB_ACC)
        assert f2 is None
        assert ev2.validation_status == "SOURCE_NOT_FOUND"


# ===========================================================================
# Evidence contract
# ===========================================================================
class TestEvidenceContract:
    def test_verified_evidence_does_not_promote_unrelated_dimensions(self, tmp_path):
        """Association is one component; it must not set the other three."""
        r, _ = _resolver(tmp_path, _brkb_routes())
        f, _ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        ev = r.resolve_segment(f, label="Manufacturing Businesses",
                               claimed={"revenue": 78390000000.0})
        assert ev.segment_associated
        assert ev.period_validated
        assert not ev.economic_activity_validated
        assert not ev.valuation_basis_validated
        assert not ev.reconciliation_validated

    def test_evidence_serialises_round_trip(self, tmp_path):
        r, _ = _resolver(tmp_path, _jpm_routes())
        f, _ev = r.load_filing(JPM_CIK, JPM_ACC)
        ev = r.resolve_segment(f, label="Consumer & Community Banking",
                               claimed={"revenue": 76029000000.0})
        d = ev.as_dict()
        assert json.loads(json.dumps(d)) == d
        for key in (
            "issuer_cik", "accession_number", "form_type", "filing_date",
            "reporting_period", "instance_document", "instance_sha256",
            "axis_qname", "member_qname", "dimension_role", "context_ids",
            "matched_concepts", "matched_fact_values", "matched_units",
            "matched_periods", "fact_decimals", "validation_status",
            "reason_codes", "parser_version", "evidence_schema_version",
        ):
            assert key in d, key

    def test_evidence_records_instance_digest_and_artifacts(self, tmp_path):
        r, _ = _resolver(tmp_path, _brkb_routes())
        _f, ev = r.load_filing(BRKB_CIK, BRKB_ACC)
        assert len(ev.instance_sha256) == 64
        names = {a["name"] for a in ev.artifacts}
        assert "brka-20251231_htm.xml" in names
        assert all("sha256" in a for a in ev.artifacts)

    def test_failure_never_leaves_segment_associated_true(self, tmp_path):
        r, _ = _resolver(tmp_path, _v_routes())
        f, _ev = r.load_filing(V_CIK, V_ACC)
        ev = r.resolve_segment(f, label="Data Processing Revenues",
                               claimed={"revenue": 16000000000.0})
        assert ev.segment_associated is False
        assert ev.reasons  # a refusal always explains itself


# ===========================================================================
# SourceVerifier adapter — the SOTP trust boundary
# ===========================================================================


class _Identity:
    """Minimal identity resolver stand-in keyed by ticker."""

    def __init__(self, mapping):
        self.mapping = mapping

    def resolve(self, ticker):
        from types import SimpleNamespace

        return SimpleNamespace(cik=self.mapping.get(ticker.upper()))


class TestSourceVerifierAdapter:
    def _verifier(self, tmp_path, routes, mapping, claimed=None):
        from data.sec_segment_xbrl import SecXbrlSegmentVerifier

        resolver, _client = _resolver(tmp_path, routes)
        return SecXbrlSegmentVerifier(
            resolver=resolver,
            claimed_values=claimed or {},
            identity_resolver=_Identity(mapping),
        )

    def test_real_segment_is_associated(self, tmp_path):
        v = self._verifier(
            tmp_path, _brkb_routes(), {"BRK-B": BRKB_CIK},
            claimed={"Manufacturing Businesses": {"revenue": 78390000000.0}},
        )
        out = v.verify(reference=f"10-K {BRKB_ACC}", ticker="BRK-B",
                       claimed_period="2025-12-31",
                       label="Manufacturing Businesses")
        assert out.verified and out.segment_associated
        assert out.authority == "sec_xbrl_segment"
        assert out.resolved_accession == BRKB_ACC

    def test_cik_comes_from_ticker_not_from_caller(self, tmp_path):
        """A caller cannot retarget a real accession at another issuer."""
        v = self._verifier(
            tmp_path, _brkb_routes(), {"BRK-B": BRKB_CIK},
            claimed={"Manufacturing Businesses": {"revenue": 78390000000.0}},
        )
        # Claim to be a different company while citing BRK-B's accession.
        out = v.verify(reference=f"10-K {BRKB_ACC}", ticker="OTHER",
                       claimed_period="2025-12-31",
                       label="Manufacturing Businesses")
        assert not out.segment_associated
        assert any("CIK" in r for r in out.reasons)

    def test_forged_accession_for_real_cik_is_not_associated(self, tmp_path):
        v = self._verifier(
            tmp_path, _brkb_routes(), {"BRK-B": BRKB_CIK},
            claimed={"Manufacturing Businesses": {"revenue": 78390000000.0}},
        )
        out = v.verify(reference="10-K 0001193125-26-999999", ticker="BRK-B",
                       claimed_period="2025-12-31",
                       label="Manufacturing Businesses")
        assert not out.segment_associated
        assert not out.verified or not out.segment_associated

    def test_real_accession_cited_by_wrong_issuer_is_refused(self, tmp_path):
        """EDGAR serves a filing directory under any CIK in the URL.

        So the artifact fetch can succeed even when the accession belongs to a
        different company. Attribution must come from the issuer's own
        submissions index, which is what this test pins.
        """
        # Routes that would happily serve BRK-B's artifacts for any CIK, plus a
        # submissions index for CIK 999 that does not list the accession.
        routes = _brkb_routes()
        routes["submissions/CIK"] = _Resp(payload={
            "filings": {"recent": {
                "form": ["10-K"],
                "accessionNumber": ["0000000000-26-000001"],
                "filingDate": ["2026-01-01"],
                "reportDate": ["2025-12-31"],
            }}
        })
        r, _ = _resolver(tmp_path, routes)
        f, ev = r.load_filing("999", BRKB_ACC)
        assert f is None
        assert "ACCESSION_NOT_FILED_BY_ISSUER" in ev.reason_codes

    def test_adapter_refuses_wrong_issuer_even_when_artifacts_resolve(self, tmp_path):
        routes = _brkb_routes()
        routes["submissions/CIK"] = _Resp(payload={
            "filings": {"recent": {
                "form": ["10-K"],
                "accessionNumber": ["0000000000-26-000001"],
                "filingDate": ["2026-01-01"],
                "reportDate": ["2025-12-31"],
            }}
        })
        v = self._verifier(
            tmp_path, routes, {"BRK-B": BRKB_CIK, "OTHER": "999"},
            claimed={"Manufacturing Businesses": {"revenue": 78390000000.0}},
        )
        out = v.verify(reference=f"10-K {BRKB_ACC}", ticker="OTHER",
                       claimed_period="2025-12-31",
                       label="Manufacturing Businesses")
        assert not out.segment_associated
        assert not out.verified

    def test_hostile_mirror_serving_artifacts_under_forged_cik_is_refused(self, tmp_path):
        """Worst case: the source serves *real* artifacts under a forged CIK.

        A mirror that ignores the CIK in the path defeats any check based on
        "the fetch succeeded". Attribution has to come from the submissions
        index, and this pins that it does.
        """
        from data.sec_segment_xbrl import FilingArtifactStore, SecSegmentXbrlResolver

        class _Mirror:
            """Serves BRK-B's real content for any CIK in the URL."""

            def __init__(self, inner):
                self.inner = inner

            def get(self, url, headers=None, **kw):
                name = url.rsplit("/", 1)[-1]
                if name == "_submissions.json":
                    return _Resp(payload={"filings": {"recent": {
                        "form": ["10-K"],
                        "accessionNumber": ["0000000000-26-000001"],
                        "filingDate": ["2026-01-01"],
                        "reportDate": ["2025-12-31"],
                    }}})
                if name == "index.json":
                    name = "_index.json"
                if name == "brka-20251231_htm.xml":
                    return _Resp(text=_BRKB_INSTANCE)
                if name == "brka-20251231.xsd":
                    return _Resp(text=_BRKB_XSD)
                if name == "_index.json":
                    return _Resp(payload={"directory": {"item": [
                        {"name": "brka-20251231.xsd"},
                        {"name": "brka-20251231_htm.xml"},
                    ]}})
                return _Resp(404, "")

        store = FilingArtifactStore(tmp_path / "c", client=_Mirror(None))
        f, ev = SecSegmentXbrlResolver(store=store).load_filing("999", BRKB_ACC)
        assert f is None
        assert "ACCESSION_NOT_FILED_BY_ISSUER" in ev.reason_codes

    def test_segment_not_in_filing_is_not_associated(self, tmp_path):
        v = self._verifier(
            tmp_path, _v_routes(), {"V": V_CIK},
            claimed={"Data Processing Revenues": {"revenue": 16000000000.0}},
        )
        out = v.verify(reference=f"10-K {V_ACC}", ticker="V",
                       claimed_period="2026-09-30",
                       label="Data Processing Revenues")
        assert not out.segment_associated

    def test_period_mismatch_fails_verification(self, tmp_path):
        v = self._verifier(
            tmp_path, _brkb_routes(), {"BRK-B": BRKB_CIK},
            claimed={"Manufacturing Businesses": {"revenue": 78390000000.0}},
        )
        out = v.verify(reference=f"10-K {BRKB_ACC}", ticker="BRK-B",
                       claimed_period="2019-12-31",
                       label="Manufacturing Businesses")
        assert not out.verified
        assert not out.segment_associated

    def test_reference_without_accession_is_rejected(self, tmp_path):
        v = self._verifier(tmp_path, _brkb_routes(), {"BRK-B": BRKB_CIK})
        out = v.verify(reference="the annual report", ticker="BRK-B",
                       claimed_period="2025-12-31", label="x")
        assert out.reference_kind == "absent"
        assert not out.segment_associated

    def test_no_claimed_values_never_claims_numbers_were_checked(self, tmp_path):
        v = self._verifier(tmp_path, _brkb_routes(), {"BRK-B": BRKB_CIK})
        out = v.verify(reference=f"10-K {BRKB_ACC}", ticker="BRK-B",
                       claimed_period="2025-12-31",
                       label="Manufacturing Businesses")
        assert not out.segment_associated
        assert any("no asserted financial values" in r for r in out.reasons)
