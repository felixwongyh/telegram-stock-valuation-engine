"""T97 — R-B1: dimensions trust gate accepts only explicitly trusted dimensions.

``_dimensions_trust_ok`` now returns ``DimensionInfo.is_trusted`` — True only for
STRUCTURED / EMPTY_STRUCTURED; MISSING / LEGACY_OPAQUE / INVALID fail closed.
Classification alone is not provenance authentication.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from analysis.share_count_evidence import (
    ShareBasis,
    ShareScope,
    _dimensions_trust_ok,
    _fact_digest,
    build_share_count_evidence,
)
from analysis.sec_evidence_ingestion import _composition_digest
from data.share_count_engine import ShareFact, canonical_dimensions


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
# 1–2. Accepted kinds
# ---------------------------------------------------------------------------
class TestGateAccepted:
    def test_structured_accepted(self):
        assert _dimensions_trust_ok(_fact(canonical_dimensions({"A": "M"}))) is True

    def test_empty_structured_accepted(self):
        assert _dimensions_trust_ok(_fact(canonical_dimensions({}))) is True


# ---------------------------------------------------------------------------
# 3–5. Rejected kinds
# ---------------------------------------------------------------------------
class TestGateRejected:
    def test_missing_rejected(self):
        assert _dimensions_trust_ok(_fact(None)) is False

    def test_legacy_opaque_rejected(self):
        assert _dimensions_trust_ok(_fact(canonical_dimensions("ClassA"))) is False

    def test_untagged_legacy_rejected(self):
        assert _dimensions_trust_ok(_fact('[["A","M"]]')) is False

    def test_invalid_rejected(self):
        assert _dimensions_trust_ok(_fact("xbrl-dims/v1:garbage")) is False


# ---------------------------------------------------------------------------
# 6. Unexpected types / malformed values fail closed
# ---------------------------------------------------------------------------
class TestFailClosedUnexpected:
    @pytest.mark.parametrize("bad", [
        42, [], {"a": "b"}, b"x",
        "xbrl-dims/v1:[[1,2]]",           # non-string member
        "xbrl-dims/v1:{}",                # not a list
        'xbrl-dims/v1:[["b","Y"],["a","X"]]',  # unsorted (non-canonical)
    ])
    def test_unexpected_or_malformed_rejected(self, bad):
        assert _dimensions_trust_ok(_fact(bad)) is False


# ---------------------------------------------------------------------------
# 7–8. Classification is not authentication
# ---------------------------------------------------------------------------
class TestClassificationIsNotAuthentication:
    def test_missing_fact_cannot_become_trusted(self):
        ev = build_share_count_evidence(
            _fact(None), basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.ISSUER_WIDE, cik="320193", target_ticker="AAPL",
            target_share_class="Common",
        )
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons

    def test_crafted_v1_classification_is_not_authentication(self):
        # A crafted canonical string classifies as trusted STRUCTURED ...
        f = _fact('xbrl-dims/v1:[["us-gaap:StatementClassOfStockAxis","ClassA"]]')
        assert _dimensions_trust_ok(f) is True
        # ... but classification alone does NOT confer provenance.
        ev = build_share_count_evidence(
            f, basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
            scope=ShareScope.CLASS_SPECIFIC, cik="320193", target_ticker="AAPL",
            target_share_class="ClassA",
        )
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons


# ---------------------------------------------------------------------------
# 9. T88/T90 invariants preserved
# ---------------------------------------------------------------------------
class TestT88T90Invariants:
    def test_fact_digest_changes_with_dimensions(self):
        kw = dict(basis=ShareBasis.POINT_IN_TIME_OUTSTANDING,
                  scope=ShareScope.CLASS_SPECIFIC, cik="320193", availability=None,
                  target_ticker="AAPL", target_share_class="ClassA")
        d1 = _fact_digest(_fact(canonical_dimensions({"A": "M"})), **kw)
        d2 = _fact_digest(_fact(canonical_dimensions({"A": "N"})), **kw)
        assert d1 is not None and d2 is not None and d1 != d2

    def test_decision_fingerprint_bound_in_composition_digest(self):
        def comp(fp):
            obs = SimpleNamespace(
                metric=SimpleNamespace(value="revenue"), concept="c", unit="USD",
                period_end=date(2025, 9, 30), accession_number="A1", cik="1",
                fact=SimpleNamespace(value=1.0,
                                     provenance=SimpleNamespace(as_dict=lambda: {"s": "1"})),
                decision=SimpleNamespace(fingerprint=lambda: fp),
                availability=None, caliber=None, scope=None, target_ticker=None,
                target_share_class=None,
            )
            return SimpleNamespace(accepted=(obs,), annual={}, refusals=(), debt_selection_ok=None)
        assert _composition_digest(comp("fp1")) != _composition_digest(comp("fp2"))
