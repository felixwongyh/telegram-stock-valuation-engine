"""T214 — isolated XBRL instance fact parser (parser-only).

Synthetic XML fixtures only. No network. Asserts exact Decimal semantics, that
Inline XBRL scale/sign are never applied to instance facts, dimensional facts are
preserved (not promoted/dropped), and every ambiguity fails closed with an
explicit issue.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from data.filing_instance_facts import QName, parse_consolidated_facts

XBRLI = "http://www.xbrl.org/2003/instance"
XBRLDI = "http://xbrl.org/2006/xbrldi"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
ISO4217 = "http://www.xbrl.org/2003/iso4217"
US_GAAP = "http://fasb.org/us-gaap/2023"
CUSTOM = "http://example.com/custom/2023"


def _wrap(body: str, extra_ns: str = "") -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<xbrli:xbrl xmlns:xbrli="{XBRLI}" xmlns:xbrldi="{XBRLDI}" '
        f'xmlns:xsi="{XSI}" xmlns:iso4217="{ISO4217}" '
        f'xmlns:us-gaap="{US_GAAP}" xmlns:custom="{CUSTOM}" {extra_ns}>'
        f"{body}</xbrli:xbrl>"
    )


CTX_INSTANT = (
    '<xbrli:context id="c1"><xbrli:entity>'
    '<xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier>'
    "</xbrli:entity><xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period></xbrli:context>"
)
CTX_DURATION = (
    '<xbrli:context id="c1"><xbrli:entity>'
    '<xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier>'
    "</xbrli:entity><xbrli:period><xbrli:startDate>2022-10-01</xbrli:startDate>"
    "<xbrli:endDate>2023-09-30</xbrli:endDate></xbrli:period></xbrli:context>"
)
UNIT_USD = '<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>'

FACT_CASH = (
    '<us-gaap:CashAndCashEquivalentsAtCarryingValue contextRef="c1" unitRef="usd" decimals="-6">'
    "29965000000</us-gaap:CashAndCashEquivalentsAtCarryingValue>"
)


def _codes(result):
    return {i.code for i in result.issues}


# 1. Valid instant fact
def test_valid_instant_fact():
    r = parse_consolidated_facts(_wrap(CTX_INSTANT + UNIT_USD + FACT_CASH))
    assert r.ok, r.issues
    (f,) = r.facts
    assert f.concept == QName(US_GAAP, "CashAndCashEquivalentsAtCarryingValue")
    assert f.value == Decimal("29965000000")
    assert f.numeric is True and f.is_nil is False
    assert f.unit is not None and f.unit.canonical() == f"{{{ISO4217}}}USD"
    assert f.context.entity_scheme == "http://www.sec.gov/CIK"
    assert f.context.entity_identifier == "0000320193"
    assert f.context.period.period_type == "instant"
    assert f.context.period.instant == date(2023, 9, 30)
    assert f.context.is_consolidated is True
    assert f.decimals == "-6"


# 2. Valid duration fact
def test_valid_duration_fact():
    body = (
        CTX_DURATION + UNIT_USD
        + '<us-gaap:Revenues contextRef="c1" unitRef="usd" decimals="-6">383285000000</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (f,) = r.facts
    assert f.context.period.period_type == "duration"
    assert f.context.period.start == date(2022, 10, 1)
    assert f.context.period.end == date(2023, 9, 30)
    assert f.context.period.instant is None
    assert f.value == Decimal("383285000000")


# 3. Empty-dimension consolidated context
def test_empty_dimension_context_is_consolidated():
    r = parse_consolidated_facts(_wrap(CTX_INSTANT + UNIT_USD + FACT_CASH))
    (f,) = r.facts
    assert f.context.dimensions == ()
    assert f.context.is_consolidated is True
    assert r.consolidated_facts() == r.facts


# 4. Explicit dimensional context preserved (not promoted to consolidated)
def test_explicit_dimension_preserved_not_promoted():
    ctx = (
        '<xbrli:context id="c1"><xbrli:entity>'
        '<xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier>'
        "</xbrli:entity><xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        '<xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementBusinessSegmentsAxis">'
        "custom:IPhoneMember</xbrldi:explicitMember></xbrli:segment></xbrli:context>"
    )
    body = ctx + UNIT_USD + '<us-gaap:Revenues contextRef="c1" unitRef="usd">100</us-gaap:Revenues>'
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (f,) = r.facts
    assert f.context.is_consolidated is False
    (dim,) = f.context.dimensions
    assert dim.kind == "explicit"
    assert dim.axis == QName(US_GAAP, "StatementBusinessSegmentsAxis")
    assert dim.member == QName(CUSTOM, "IPhoneMember")
    assert r.consolidated_facts() == ()


# 5. Typed dimension preservation
def test_typed_dimension_preserved():
    ctx = (
        '<xbrli:context id="c1"><xbrli:entity>'
        '<xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier>'
        "</xbrli:entity><xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        '<xbrli:scenario><xbrldi:typedMember dimension="custom:ProductAxis">'
        "<custom:ProductDimension>Widget</custom:ProductDimension>"
        "</xbrldi:typedMember></xbrli:scenario></xbrli:context>"
    )
    body = ctx + UNIT_USD + '<us-gaap:Revenues contextRef="c1" unitRef="usd">100</us-gaap:Revenues>'
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (f,) = r.facts
    (dim,) = f.context.dimensions
    assert dim.kind == "typed"
    assert dim.axis == QName(CUSTOM, "ProductAxis")
    assert "ProductDimension" in dim.typed_content and "Widget" in dim.typed_content
    assert f.context.is_consolidated is False


# 6. QName namespace collision (same local name, different namespace)
def test_qname_namespace_collision_preserved():
    body = (
        CTX_INSTANT + UNIT_USD
        + '<us-gaap:Revenues contextRef="c1" unitRef="usd">111</us-gaap:Revenues>'
        + '<custom:Revenues contextRef="c1" unitRef="usd">222</custom:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    assert len(r.facts) == 2
    by_ns = {f.concept.namespace: f for f in r.facts}
    assert by_ns[US_GAAP].value == Decimal("111")
    assert by_ns[CUSTOM].value == Decimal("222")
    assert all(f.concept.local_name == "Revenues" for f in r.facts)


# 7. Simple unit
def test_simple_unit():
    r = parse_consolidated_facts(_wrap(CTX_INSTANT + UNIT_USD + FACT_CASH))
    unit = r.facts[0].unit
    assert unit is not None
    assert unit.numerator == (QName(ISO4217, "USD"),)
    assert unit.denominator == ()
    assert unit.is_divide() is False


# 8. Divide unit preserves numerator and denominator
def test_divide_unit_preserved():
    unit = (
        '<xbrli:unit id="usd_per_shares"><xbrli:divide>'
        "<xbrli:unitNumerator><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unitNumerator>"
        "<xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator>"
        "</xbrli:divide></xbrli:unit>"
    )
    body = CTX_INSTANT + unit + (
        '<us-gaap:EarningsPerShareBasic contextRef="c1" unitRef="usd_per_shares" decimals="2">6.13</us-gaap:EarningsPerShareBasic>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    u = r.facts[0].unit
    assert u is not None and u.is_divide() is True
    assert u.numerator == (QName(ISO4217, "USD"),)
    assert u.denominator == (QName(XBRLI, "shares"),)
    assert u.canonical() == f"{{{ISO4217}}}USD/{{{XBRLI}}}shares"
    assert r.facts[0].value == Decimal("6.13")


# 9. Exact Decimal parsing including a large financial value
def test_exact_decimal_large_value():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="usd">123456789012345678901234567890123</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    (f,) = r.facts
    assert isinstance(f.value, Decimal)
    assert f.value == Decimal("123456789012345678901234567890123")


# 10. decimals is metadata, never a multiplier
def test_decimals_is_metadata_not_multiplier():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="usd" decimals="-6">1234</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    (f,) = r.facts
    assert f.decimals == "-6"
    assert f.value == Decimal("1234")  # NOT 1234 * 10**6


# 11. Negative instance value preserved as-is
def test_negative_value_preserved():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="usd">-5000000</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    (f,) = r.facts
    assert f.value == Decimal("-5000000")


# 12. Missing context reference
def test_missing_context_reference():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="nope" unitRef="usd">1</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert "MISSING_CONTEXT" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


# 13. Missing unit reference
def test_missing_unit_reference():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="nope">1</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert "MISSING_UNIT" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


# 14. Duplicate IDs (context and unit) must not fabricate facts
def test_duplicate_context_and_unit_ids():
    body = (
        CTX_INSTANT + CTX_INSTANT  # same id="c1" twice
        + UNIT_USD + UNIT_USD       # same id="usd" twice
        + '<us-gaap:Revenues contextRef="c1" unitRef="usd">1</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    codes = _codes(r)
    assert "DUPLICATE_CONTEXT_ID" in codes
    assert "DUPLICATE_UNIT_ID" in codes
    assert r.facts == ()
    assert r.ok is False


# 15. xsi:nil is preserved as nil, never zero
def test_xsi_nil_not_zero():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="usd" xsi:nil="true"/>'
    )
    r = parse_consolidated_facts(_wrap(body))
    (f,) = r.facts
    assert f.is_nil is True
    assert f.value is None
    assert f.value != 0


# 16. Malformed numeric lexical value is refused explicitly
def test_malformed_numeric_value():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="usd">abc</us-gaap:Revenues>'
        '<us-gaap:Other contextRef="c1" unitRef="usd">NaN</us-gaap:Other>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert "MALFORMED_NUMERIC_VALUE" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


# 17. Malformed XML
def test_malformed_xml():
    r = parse_consolidated_facts("<xbrli:xbrl><unclosed>")
    assert r.facts == ()
    assert r.ok is False
    assert _codes(r) == {"MALFORMED_XML"}


# 18. Exact duplicate vs conflicting duplicate
def test_exact_duplicate_kept_once():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="usd">100</us-gaap:Revenues>'
        '<us-gaap:Revenues contextRef="c1" unitRef="usd">100</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    assert len(r.facts) == 1
    assert r.facts[0].value == Decimal("100")


def test_conflicting_duplicate_fails_closed():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="usd">100</us-gaap:Revenues>'
        '<us-gaap:Revenues contextRef="c1" unitRef="usd">200</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert "CONFLICTING_DUPLICATE_FACT" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


# Inline XBRL scale/sign are NOT applied to instance facts
def test_inline_scale_sign_not_applied():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="usd" scale="3" sign="-" decimals="0">500</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    (f,) = r.facts
    # Neither scaled (x1000) nor sign-flipped: instance text is the instance value.
    assert f.value == Decimal("500")


# Nonnumeric facts stay nonnumeric
def test_nonnumeric_fact_not_treated_as_numeric():
    body = CTX_INSTANT + (
        '<dei:EntityRegistrantName contextRef="c1">Apple Inc.</dei:EntityRegistrantName>'
    ).replace("dei:", "custom:")
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (f,) = r.facts
    assert f.numeric is False
    assert f.value is None
    assert f.lexical_value == "Apple Inc."
