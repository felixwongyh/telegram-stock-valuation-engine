"""T95 — R-A1 legacy dimensions ambiguity fix.

`canonical_dimensions` now tags structured (`xbrl-dims/v1:`) vs legacy
(`xbrl-dims/legacy:`) so a legacy string can never collide with the canonical
JSON representation of structured dimensions. Legacy/opaque or invalid dimensions
never qualify a ShareFact (fail closed).

No SEC positive path is fabricated here.
"""

from __future__ import annotations

import pytest

from analysis.share_count_evidence import (
    ShareBasis,
    ShareScope,
    _dimensions_trust_ok,
    _fact_digest,
    build_share_count_evidence,
)
from data.share_count_engine import (
    DimensionKind,
    ShareFact,
    _DIMENSIONS_INVALID,
    canonical_dimensions,
    parse_dimensions,
)


def _fact(dimensions, **over) -> ShareFact:
    base = dict(
        value=100.0, unit="shares",
        concept="dei:EntityCommonStockSharesOutstanding", caliber="period_end",
        period_end="2025-09-30", period_start=None, period_type="instant",
        filing_date="2025-10-30", form_type="10-K", accession_number="A1",
        source="filing_xbrl", dimensions=dimensions,
    )
    base.update(over)
    return ShareFact(**base)


# ---------------------------------------------------------------------------
# Collision prevention
# ---------------------------------------------------------------------------
class TestCollisionPrevention:
    def test_structured_vs_identical_legacy_json(self):
        structured = canonical_dimensions({"Axis": "Member"})
        legacy = canonical_dimensions('[["Axis","Member"]]')
        assert structured != legacy
        assert structured == 'xbrl-dims/v1:[["Axis","Member"]]'
        assert legacy == 'xbrl-dims/legacy:[["Axis","Member"]]'

    def test_structured_vs_legacy_python_dict_repr(self):
        structured = canonical_dimensions({"Axis": "Member"})
        legacy = canonical_dimensions("{'Axis': 'Member'}")
        assert structured != legacy
        assert parse_dimensions(structured).kind is DimensionKind.STRUCTURED
        assert parse_dimensions(legacy).kind is DimensionKind.LEGACY_OPAQUE

    def test_two_legacy_strings_differ(self):
        assert canonical_dimensions("ClassA") != canonical_dimensions("ClassB")

    def test_missing_vs_empty_structured(self):
        assert canonical_dimensions(None) is None
        assert canonical_dimensions({}) == "xbrl-dims/v1:[]"
        assert parse_dimensions(None).kind is DimensionKind.MISSING
        assert parse_dimensions(canonical_dimensions({})).kind is DimensionKind.EMPTY_STRUCTURED

    def test_empty_vs_nonempty_structured(self):
        assert canonical_dimensions({}) != canonical_dimensions({"A": "M"})


# ---------------------------------------------------------------------------
# Fail-closed behaviour
# ---------------------------------------------------------------------------
class TestFailClosed:
    def test_legacy_tagged_is_opaque(self):
        assert parse_dimensions(canonical_dimensions("ClassA")).kind is DimensionKind.LEGACY_OPAQUE

    def test_untagged_string_is_opaque(self):
        assert parse_dimensions('[["A","M"]]').kind is DimensionKind.LEGACY_OPAQUE

    def test_no_silent_upgrade_of_legacy_json(self):
        # A legacy string that LOOKS like canonical JSON must NOT be upgraded.
        s = canonical_dimensions('[["A","M"]]')
        info = parse_dimensions(s)
        assert info.kind is DimensionKind.LEGACY_OPAQUE
        assert info.pairs == ()

    @pytest.mark.parametrize("bad", [
        "xbrl-dims/v1:not-json",
        "xbrl-dims/v1:[[1,2]]",              # non-string member
        "xbrl-dims/v1:[[\"a\",\"X\",\"z\"]]",  # wrong arity
        'xbrl-dims/v1:[["b","Y"],["a","X"]]',  # unsorted (not canonical)
        'xbrl-dims/v1:[["a","X"]] ',          # trailing space (not canonical)
        "xbrl-dims/v1:{}",                   # not a list
    ])
    def test_malformed_structured_is_invalid(self, bad):
        assert parse_dimensions(bad).kind is DimensionKind.INVALID

    def test_unsupported_type_is_invalid(self):
        assert parse_dimensions(42).kind is DimensionKind.INVALID
        assert canonical_dimensions(42) is _DIMENSIONS_INVALID

    def test_trust_gate(self):
        assert _dimensions_trust_ok(_fact(canonical_dimensions({"A": "M"}))) is True
        assert _dimensions_trust_ok(_fact(canonical_dimensions({}))) is True   # issuer-wide
        assert _dimensions_trust_ok(_fact(None)) is False                       # R-B1: MISSING rejected
        assert _dimensions_trust_ok(_fact(canonical_dimensions("ClassA"))) is False
        assert _dimensions_trust_ok(_fact('[["A","M"]]')) is False
        assert _dimensions_trust_ok(_fact("xbrl-dims/v1:garbage")) is False


# ---------------------------------------------------------------------------
# Canonical stability
# ---------------------------------------------------------------------------
class TestCanonicalStability:
    def test_insertion_order_identical(self):
        assert canonical_dimensions({"b": "Y", "a": "X"}) == \
            canonical_dimensions({"a": "X", "b": "Y"})

    def test_pairs_association_preserved(self):
        info = parse_dimensions(canonical_dimensions({"b": "Y", "a": "X"}))
        assert info.pairs == (("a", "X"), ("b", "Y"))

    def test_case_distinct(self):
        assert canonical_dimensions({"a": "X"}) != canonical_dimensions({"a": "x"})
        assert parse_dimensions(canonical_dimensions({"a": "X"})).pairs == (("a", "X"),)

    def test_whitespace_significant(self):
        assert canonical_dimensions({"a": "X"}) != canonical_dimensions({"a": " X"})
        assert canonical_dimensions({"a": "X"}) != canonical_dimensions({"a": "X "})

    def test_fact_digest_changes_with_representation(self):
        kw = dict(basis=ShareBasis.POINT_IN_TIME_OUTSTANDING, scope=ShareScope.CLASS_SPECIFIC,
                  cik="320193", availability=None, target_ticker="AAPL",
                  target_share_class="ClassA")
        structured = _fact_digest(_fact(canonical_dimensions({"A": "M"})), **kw)
        legacy = _fact_digest(_fact(canonical_dimensions('[["A","M"]]')), **kw)
        assert structured is not None and legacy is not None
        assert structured != legacy


# ---------------------------------------------------------------------------
# Regression: caller facts remain UNTRUSTED_PROVENANCE
# ---------------------------------------------------------------------------
class TestRegressionUntrusted:
    @pytest.mark.parametrize("dims,scope", [
        (canonical_dimensions({}), ShareScope.ISSUER_WIDE),          # empty structured
        (None, ShareScope.ISSUER_WIDE),                              # missing
        (canonical_dimensions({"A": "M"}), ShareScope.CLASS_SPECIFIC),  # structured
        (canonical_dimensions("ClassA"), ShareScope.CLASS_SPECIFIC),    # legacy
    ])
    def test_caller_fact_always_untrusted(self, dims, scope):
        ev = build_share_count_evidence(
            _fact(dims), basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=scope, cik="320193", target_ticker="AAPL",
            target_share_class="Common",
        )
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons
