"""T214 — isolated XBRL instance fact parser (parser-only).

Synthetic XML fixtures only. No network. Asserts exact Decimal semantics, that
Inline XBRL scale/sign are never applied to instance facts, dimensional facts are
preserved (not promoted/dropped), and every ambiguity fails closed with an
explicit issue.
"""

from __future__ import annotations

import pytest

from datetime import date
from decimal import Decimal

from data.filing_instance_facts import QName, _is_ncname, parse_consolidated_facts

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


# ===========================================================================
# T215 hardening
# ===========================================================================
def _rev(lexical, *, ctx="c1", unit="usd", attrs=""):
    return f'<us-gaap:Revenues contextRef="{ctx}" unitRef="{unit}"{attrs}>{lexical}</us-gaap:Revenues>'


# --- Fix 1: namespace-scoped QName resolution -----------------------------
def test_prefix_rebinding_resolves_per_scope():
    body = (
        '<xbrli:context id="cA"><xbrli:entity>'
        '<xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier>'
        "</xbrli:entity><xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        '<xbrli:segment><xbrldi:explicitMember dimension="p:AxisA">p:MemberA</xbrldi:explicitMember></xbrli:segment>'
        "</xbrli:context>"
        '<xbrli:context id="cB"><xbrli:entity>'
        '<xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier>'
        "</xbrli:entity><xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        '<xbrli:segment xmlns:p="urn:B"><xbrldi:explicitMember dimension="p:AxisB">p:MemberB</xbrldi:explicitMember></xbrli:segment>'
        "</xbrli:context>"
        + UNIT_USD
        + _rev("1", ctx="cA")
        + _rev("2", ctx="cB")
    )
    r = parse_consolidated_facts(_wrap(body, extra_ns='xmlns:p="urn:A"'))
    assert r.ok, r.issues
    by_ctx = {f.context_id: f for f in r.facts}
    (dimA,) = by_ctx["cA"].context.dimensions
    (dimB,) = by_ctx["cB"].context.dimensions
    assert dimA.axis == QName("urn:A", "AxisA")
    assert dimA.member == QName("urn:A", "MemberA")
    assert dimB.axis == QName("urn:B", "AxisB")
    assert dimB.member == QName("urn:B", "MemberB")


def test_unprefixed_qname_uses_default_namespace():
    unit = '<xbrli:unit id="u"><xbrli:measure xmlns="urn:def">Foo</xbrli:measure></xbrli:unit>'
    body = CTX_INSTANT + unit + '<us-gaap:Revenues contextRef="c1" unitRef="u">7</us-gaap:Revenues>'
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    u = r.facts[0].unit
    assert u is not None
    assert u.numerator == (QName("urn:def", "Foo"),)


def test_unresolved_prefix_produces_issue_and_rejects_fact():
    ctx = (
        '<xbrli:context id="c1"><xbrli:entity>'
        '<xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier>'
        "</xbrli:entity><xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        '<xbrli:segment><xbrldi:explicitMember dimension="nosuch:Axis">nosuch:Member</xbrldi:explicitMember></xbrli:segment>'
        "</xbrli:context>"
    )
    body = ctx + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert "UNRESOLVED_QNAME_PREFIX" in _codes(r)
    assert "INVALID_CONTEXT_REFERENCE" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


def test_same_local_name_two_namespaces_distinct():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="usd">111</us-gaap:Revenues>'
        '<custom:Revenues contextRef="c1" unitRef="usd">222</custom:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    concepts = {f.concept for f in r.facts}
    assert QName(US_GAAP, "Revenues") in concepts
    assert QName(CUSTOM, "Revenues") in concepts
    assert QName(US_GAAP, "Revenues") != QName(CUSTOM, "Revenues")


# --- Fix 2: strict XML Schema decimal lexical validation -------------------
@pytest.mark.parametrize(
    "lex", ["0", "+5", "-0", ".5", "5.", "00012", "3.14", "-0.00", "123456789012345678901234567890"]
)
def test_valid_decimal_lexical_forms(lex):
    r = parse_consolidated_facts(_wrap(CTX_INSTANT + UNIT_USD + _rev(lex)))
    assert r.ok, r.issues
    (f,) = r.facts
    assert f.value == Decimal(lex)
    assert f.lexical_value == lex


@pytest.mark.parametrize(
    "lex",
    ["1E3", "1e3", "1_000", "NaN", "INF", "-Infinity", "", "+", "-", ".", "1.2.3",
     "0x10", "1,000", "1 2", "--5", "+-5"],
)
def test_invalid_decimal_lexical_forms(lex):
    r = parse_consolidated_facts(_wrap(CTX_INSTANT + UNIT_USD + _rev(lex)))
    assert "MALFORMED_NUMERIC_VALUE" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


# --- Fix 3: strict duplicate-fact equivalence ------------------------------
def test_conflict_on_decimals_difference():
    body = CTX_INSTANT + UNIT_USD + (
        _rev("100", attrs=' decimals="-6"') + _rev("100", attrs=' decimals="-3"')
    )
    r = parse_consolidated_facts(_wrap(body))
    assert "CONFLICTING_DUPLICATE_FACT" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


def test_conflict_on_lexical_difference_same_decimal():
    body = CTX_INSTANT + UNIT_USD + _rev("1.0") + _rev("1.00")
    r = parse_consolidated_facts(_wrap(body))
    assert Decimal("1.0") == Decimal("1.00")
    assert "CONFLICTING_DUPLICATE_FACT" in _codes(r)
    assert r.facts == ()


def test_conflict_nil_vs_numeric():
    body = CTX_INSTANT + UNIT_USD + (
        '<us-gaap:Revenues contextRef="c1" unitRef="usd" xsi:nil="true"/>' + _rev("100")
    )
    r = parse_consolidated_facts(_wrap(body))
    assert "CONFLICTING_DUPLICATE_FACT" in _codes(r)
    assert r.facts == ()


# --- Fix 4: context / entity / period structural validation ----------------
def _ctx(inner, cid="c1"):
    return f'<xbrli:context id="{cid}">{inner}</xbrli:context>'


_ENTITY_OK = (
    '<xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier></xbrli:entity>'
)
_PERIOD_INSTANT = "<xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"


def _ctx_case(code, inner):
    body = _ctx(inner) + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert code in _codes(r), (code, _codes(r))
    assert "INVALID_CONTEXT_REFERENCE" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


def test_context_missing_entity():
    _ctx_case("CONTEXT_MISSING_ENTITY", _PERIOD_INSTANT)


def test_context_missing_identifier():
    _ctx_case("CONTEXT_MISSING_IDENTIFIER", "<xbrli:entity></xbrli:entity>" + _PERIOD_INSTANT)


def test_context_blank_scheme():
    ent = '<xbrli:entity><xbrli:identifier scheme="">0000320193</xbrli:identifier></xbrli:entity>'
    _ctx_case("CONTEXT_INVALID_IDENTIFIER", ent + _PERIOD_INSTANT)


def test_context_blank_identifier_value():
    ent = '<xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">   </xbrli:identifier></xbrli:entity>'
    _ctx_case("CONTEXT_INVALID_IDENTIFIER", ent + _PERIOD_INSTANT)


def test_context_missing_period():
    _ctx_case("CONTEXT_MISSING_PERIOD", _ENTITY_OK)


def test_context_invalid_date():
    _ctx_case("MALFORMED_PERIOD", _ENTITY_OK + "<xbrli:period><xbrli:instant>2023-13-40</xbrli:instant></xbrli:period>")


def test_context_instant_and_duration_mixed():
    period = (
        "<xbrli:period><xbrli:instant>2023-09-30</xbrli:instant>"
        "<xbrli:startDate>2022-10-01</xbrli:startDate><xbrli:endDate>2023-09-30</xbrli:endDate></xbrli:period>"
    )
    _ctx_case("MALFORMED_PERIOD", _ENTITY_OK + period)


def test_context_duration_missing_end():
    _ctx_case("MALFORMED_PERIOD", _ENTITY_OK + "<xbrli:period><xbrli:startDate>2022-10-01</xbrli:startDate></xbrli:period>")


def test_context_duration_invalid_order():
    period = "<xbrli:period><xbrli:startDate>2023-09-30</xbrli:startDate><xbrli:endDate>2022-10-01</xbrli:endDate></xbrli:period>"
    _ctx_case("MALFORMED_PERIOD", _ENTITY_OK + period)


def test_context_multiple_period_declarations():
    period = "<xbrli:period><xbrli:instant>2023-09-30</xbrli:instant><xbrli:instant>2023-06-30</xbrli:instant></xbrli:period>"
    _ctx_case("MALFORMED_PERIOD", _ENTITY_OK + period)


# --- Fix 5: strict xsi:nil boolean lexical validation ----------------------
@pytest.mark.parametrize("lex,expect_nil", [("true", True), ("1", True), ("false", False), ("0", False)])
def test_valid_nil_lexicals(lex, expect_nil):
    text = "" if expect_nil else "100"
    body = CTX_INSTANT + UNIT_USD + (
        f'<us-gaap:Revenues contextRef="c1" unitRef="usd" xsi:nil="{lex}">{text}</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (f,) = r.facts
    assert f.is_nil is expect_nil
    if expect_nil:
        assert f.value is None
    else:
        assert f.value == Decimal("100")


@pytest.mark.parametrize("lex", ["yes", "TRUE", "True", "2", "-1", "t", "f", ""])
def test_invalid_nil_lexicals_are_refused(lex):
    body = CTX_INSTANT + UNIT_USD + (
        f'<us-gaap:Revenues contextRef="c1" unitRef="usd" xsi:nil="{lex}">100</us-gaap:Revenues>'
    )
    r = parse_consolidated_facts(_wrap(body))
    assert "INVALID_XSI_NIL" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


# ===========================================================================
# T216 lexical validation (date + QName)
# ===========================================================================
def _ctx_instant(value):
    return _ctx(_ENTITY_OK + f"<xbrli:period><xbrli:instant>{value}</xbrli:instant></xbrli:period>")


def _ctx_duration(start, end):
    return _ctx(
        _ENTITY_OK
        + f"<xbrli:period><xbrli:startDate>{start}</xbrli:startDate>"
        f"<xbrli:endDate>{end}</xbrli:endDate></xbrli:period>"
    )


# --- Fix 1: strict XML Schema date lexical validation ----------------------
def test_valid_xsd_date_preserved_exactly():
    body = _ctx_instant("2023-09-30") + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (f,) = r.facts
    assert f.context.period.period_type == "instant"
    assert f.context.period.instant == date(2023, 9, 30)


@pytest.mark.parametrize(
    "bad",
    [
        "20230930",       # basic ISO (Python accepts it; XSD instance date does not)
        "2023-W01-1",     # week date
        "2023-02-30",     # impossible calendar date
        "2023-13-01",     # impossible month
        "2023/09/30",     # wrong separators
        "2023-9-30",      # single-digit month
        "2023-09",        # missing day
        "23-09-30",       # 2-digit year
        "2023-09-30T00:00:00",  # datetime, not date
        "abc",
        "",
    ],
)
def test_invalid_xsd_date_lexicals_rejected(bad):
    _ctx_case("MALFORMED_PERIOD", _ENTITY_OK + f"<xbrli:period><xbrli:instant>{bad}</xbrli:instant></xbrli:period>")


def test_invalid_duration_date_rejected():
    body = _ctx_duration("2022-10-01", "20230930") + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert "MALFORMED_PERIOD" in _codes(r)
    assert "INVALID_CONTEXT_REFERENCE" in _codes(r)
    assert r.facts == ()


@pytest.mark.parametrize("tz", ["2023-09-30Z", "2023-09-30+05:00", "2023-09-30-08:00"])
def test_timezone_bearing_date_explicitly_refused(tz):
    body = _ctx_instant(tz) + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert "DATE_TIMEZONE_UNSUPPORTED" in _codes(r)
    assert "INVALID_CONTEXT_REFERENCE" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


# --- Fix 2: QName lexical validation ---------------------------------------
def test_valid_prefixed_qname():
    ctx = _ctx(
        _ENTITY_OK
        + "<xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        + '<xbrli:segment><xbrldi:explicitMember dimension="us-gaap:Axis">custom:Member</xbrldi:explicitMember></xbrli:segment>'
    )
    body = ctx + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (dim,) = r.facts[0].context.dimensions
    assert dim.axis == QName(US_GAAP, "Axis")
    assert dim.member == QName(CUSTOM, "Member")


def test_valid_unprefixed_qname_uses_default_namespace():
    ctx = (
        '<xbrli:context id="c1" xmlns="urn:def">'
        + _ENTITY_OK
        + "<xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        + '<xbrli:segment><xbrldi:explicitMember dimension="AxisLocal">MemberLocal</xbrldi:explicitMember></xbrli:segment>'
        + "</xbrli:context>"
    )
    body = ctx + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (dim,) = r.facts[0].context.dimensions
    assert dim.axis == QName("urn:def", "AxisLocal")
    assert dim.member == QName("urn:def", "MemberLocal")


def test_valid_qname_with_hyphen_dot_underscore():
    ctx = _ctx(
        _ENTITY_OK
        + "<xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        + '<xbrli:segment><xbrldi:explicitMember dimension="us-gaap:Statement-Business.Segments_Axis">custom:Member_1</xbrldi:explicitMember></xbrli:segment>'
    )
    body = ctx + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (dim,) = r.facts[0].context.dimensions
    assert dim.axis == QName(US_GAAP, "Statement-Business.Segments_Axis")
    assert dim.member == QName(CUSTOM, "Member_1")


def test_rebinding_compatible_with_strict_qname_validation():
    body = (
        '<xbrli:context id="cA"><xbrli:entity>'
        '<xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier>'
        "</xbrli:entity><xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        '<xbrli:segment><xbrldi:explicitMember dimension="p:Axis-A">p:Member-A</xbrldi:explicitMember></xbrli:segment>'
        "</xbrli:context>"
        '<xbrli:context id="cB"><xbrli:entity>'
        '<xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier>'
        "</xbrli:entity><xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        '<xbrli:segment xmlns:p="urn:B"><xbrldi:explicitMember dimension="p:Axis-B">p:Member-B</xbrldi:explicitMember></xbrli:segment>'
        "</xbrli:context>"
        + UNIT_USD
        + _rev("1", ctx="cA")
        + _rev("2", ctx="cB")
    )
    r = parse_consolidated_facts(_wrap(body, extra_ns='xmlns:p="urn:A"'))
    assert r.ok, r.issues
    by_ctx = {f.context_id: f for f in r.facts}
    (dimA,) = by_ctx["cA"].context.dimensions
    (dimB,) = by_ctx["cB"].context.dimensions
    assert dimA.axis == QName("urn:A", "Axis-A") and dimA.member == QName("urn:A", "Member-A")
    assert dimB.axis == QName("urn:B", "Axis-B") and dimB.member == QName("urn:B", "Member-B")


@pytest.mark.parametrize(
    "bad", ["p:", ":Member", "a:b:c", "p:1a", "p:a b", "p:a/b", "1p:x", "p:a:b"]
)
def test_malformed_qname_dimension_rejected(bad):
    ctx = _ctx(
        _ENTITY_OK
        + "<xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        + f'<xbrli:segment><xbrldi:explicitMember dimension="{bad}">custom:Member</xbrldi:explicitMember></xbrli:segment>'
    )
    body = ctx + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert "MALFORMED_QNAME" in _codes(r)
    assert "INVALID_CONTEXT_REFERENCE" in _codes(r)
    assert r.facts == ()
    assert r.ok is False


def test_malformed_qname_member_text_rejected():
    ctx = _ctx(
        _ENTITY_OK
        + "<xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        + '<xbrli:segment><xbrldi:explicitMember dimension="us-gaap:Axis">p:</xbrldi:explicitMember></xbrli:segment>'
    )
    body = ctx + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert "MALFORMED_QNAME" in _codes(r)
    assert r.facts == ()


def test_malformed_measure_qname_rejected():
    unit = '<xbrli:unit id="usd"><xbrli:measure>iso4217:</xbrli:measure></xbrli:unit>'
    body = CTX_INSTANT + unit + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert "MALFORMED_QNAME" in _codes(r)
    assert "EMPTY_UNIT" in _codes(r)
    assert "MISSING_UNIT" in _codes(r)
    assert r.facts == ()


def test_unresolved_prefix_still_distinct_from_malformed():
    # Well-formed but unknown prefix -> UNRESOLVED_QNAME_PREFIX (not MALFORMED_QNAME).
    ctx = _ctx(
        _ENTITY_OK
        + "<xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        + '<xbrli:segment><xbrldi:explicitMember dimension="nosuch:Axis">custom:Member</xbrldi:explicitMember></xbrli:segment>'
    )
    body = ctx + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    codes = _codes(r)
    assert "UNRESOLVED_QNAME_PREFIX" in codes
    assert "MALFORMED_QNAME" not in codes
    assert r.facts == ()


# ===========================================================================
# T217 exact XML 1.0 NCName character validation
# ===========================================================================
_NCNAME_VALID = [
    "A", "_x", "a", "abc-DEF.ghi_123",
    "\u00C0x", "x\u00C0", "\u00F8",            # Latin-1 letters (start/char)
    "a\u0301", "a\u00B7b", "a\u203Fb", "a\u200Cb",  # combining / middle dot / undertie / ZWNJ
    "\u4E00", "\U00010000",                    # CJK / astral
    "\u0370", "\u037F", "\u2070", "\u2C00", "\u3001", "\uF900", "\uFDF0", "\uFFFD",
]

_NCNAME_INVALID = [
    "", "1abc", "a:b", "a b", "a/b", "-a", ".a",
    "a\u00B2", "\u00B2a", "\u00B3", "\u00B9",   # superscript/subscript numerals (Python isalnum, not XML NameChar)
    "\u0301a",                                  # combining mark at start (NameChar only)
    "\u037E", "\u2190", "\u2FF0", "\u3000",     # range gaps / ideographic space
    "\uD800", "a\uD800b",                       # surrogates
    "\uFFFE", "\U000F0000",                     # noncharacter / beyond #xEFFFF
]


@pytest.mark.parametrize("name", _NCNAME_VALID)
def test_ncname_valid(name):
    assert _is_ncname(name) is True


@pytest.mark.parametrize("name", _NCNAME_INVALID)
def test_ncname_invalid(name):
    assert _is_ncname(name) is False


@pytest.mark.parametrize(
    "cp,valid_start",
    [
        (0x2FF, True), (0x300, False), (0x36F, False), (0x370, True), (0x37D, True),
        (0x37E, False), (0x37F, True), (0x1FFF, True), (0x2000, False),
        (0x200C, True), (0x200D, True), (0x200E, False),
        (0x2070, True), (0x218F, True), (0x2190, False),
        (0x2C00, True), (0x2FEF, True), (0x2FF0, False),
        (0x3000, False), (0x3001, True), (0xD7FF, True), (0xD800, False),
        (0xF8FF, False), (0xF900, True), (0xFDCF, True), (0xFDD0, False),
        (0xFDF0, True), (0xFFFD, True), (0xFFFE, False),
        (0x10000, True), (0xEFFFF, True), (0xF0000, False),
    ],
)
def test_ncname_start_boundaries(cp, valid_start):
    assert _is_ncname(chr(cp)) is valid_start


@pytest.mark.parametrize("cp", [0x2D, 0x2E, 0x30, 0x39, 0xB7, 0x300, 0x36F, 0x203F, 0x2040])
def test_ncname_namechar_subsequent_valid(cp):
    assert _is_ncname("a" + chr(cp)) is True


@pytest.mark.parametrize("cp", [0x2B, 0x2F, 0x3A, 0xB8, 0x2041])
def test_ncname_namechar_subsequent_invalid(cp):
    assert _is_ncname("a" + chr(cp)) is False


def _dim_ctx(dimension_value, member="custom:Member"):
    return _ctx(
        _ENTITY_OK
        + "<xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period>"
        + f'<xbrli:segment><xbrldi:explicitMember dimension="{dimension_value}">{member}</xbrldi:explicitMember></xbrli:segment>'
    )


def test_end_to_end_unicode_ncname_valid():
    body = _dim_ctx("us-gaap:Caf\u00E9") + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (dim,) = r.facts[0].context.dimensions
    assert dim.axis == QName(US_GAAP, "Caf\u00E9")


def test_end_to_end_combining_mark_subsequent_valid():
    local = "Cafe\u0301"
    body = _dim_ctx("us-gaap:" + local) + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert r.ok, r.issues
    (dim,) = r.facts[0].context.dimensions
    assert dim.axis.local_name == local


def test_end_to_end_superscript_local_rejected():
    body = _dim_ctx("us-gaap:A\u00B2") + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert "MALFORMED_QNAME" in _codes(r)
    assert "INVALID_CONTEXT_REFERENCE" in _codes(r)
    assert r.facts == ()


def test_end_to_end_combining_mark_at_start_rejected():
    body = _dim_ctx("us-gaap:\u0301A") + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert "MALFORMED_QNAME" in _codes(r)
    assert r.facts == ()


def test_end_to_end_superscript_prefix_rejected():
    body = _dim_ctx("A\u00B2:X") + UNIT_USD + _rev("1")
    r = parse_consolidated_facts(_wrap(body))
    assert "MALFORMED_QNAME" in _codes(r)
    assert r.facts == ()
