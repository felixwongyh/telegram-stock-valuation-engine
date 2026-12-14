"""T57 — SEC debt component value validation at the composer boundary (T56 F2).

The composer debt path (``compose_metric_observations`` -> ``_select_debt`` ->
``select_mutually_exclusive_debt``) handled concept-family overlap but did not
validate component *values*, so a finite **negative** debt component was accepted
(``debt_selection_ok=True``). These tests pin the fail-closed validation added in
``_debt_component_defect`` / ``_select_debt``.

They exercise the real composer path (not a standalone helper); a separate block
also unit-tests the helper for the invalid-value matrix.

Governing rule: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from analysis.sec_concept_mapping_composer import (
    _debt_component_defect,
    compose_metric_observations,
)
from tests.test_t55_sec_concept_mapping_composer import _fact

# Instant balance-sheet facts: an instant frame and no period_start.
_I = dict(frame="CY2023Q4I", period_start=None)


def _codes(result):
    return {code for r in result.refusals for code in (r.reason_codes or ())}


def _compose(facts):
    return compose_metric_observations(facts)


# ===========================================================================
# Negative values — must refuse (end-to-end via the composer debt path)
# ===========================================================================
class TestNegativeComponentsRefused:
    @pytest.mark.parametrize(
        "concept, metric_family_facts",
        [
            # Representation A = CURRENT_TOTAL + LT_NONCURRENT
            (
                "us-gaap:DebtCurrent",
                [
                    ("us-gaap:DebtCurrent", -50.0),
                    ("us-gaap:LongTermDebtNoncurrent", 150.0),
                ],
            ),
            (
                "us-gaap:LongTermDebtNoncurrent",
                [
                    ("us-gaap:DebtCurrent", 50.0),
                    ("us-gaap:LongTermDebtNoncurrent", -150.0),
                ],
            ),
            # Representation B = SHORT_TERM + CURRENT_LTD + LT_NONCURRENT
            (
                "us-gaap:ShortTermBorrowings",
                [
                    ("us-gaap:ShortTermBorrowings", -20.0),
                    ("us-gaap:LongTermDebtCurrent", 30.0),
                    ("us-gaap:LongTermDebtNoncurrent", 150.0),
                ],
            ),
            (
                "us-gaap:LongTermDebtCurrent",
                [
                    ("us-gaap:ShortTermBorrowings", 20.0),
                    ("us-gaap:LongTermDebtCurrent", -30.0),
                    ("us-gaap:LongTermDebtNoncurrent", 150.0),
                ],
            ),
        ],
        ids=["current_total", "lt_noncurrent", "short_term", "current_ltd"],
    )
    def test_negative_component_refused(self, concept, metric_family_facts):
        res = _compose([_fact(c, value=v, **_I) for c, v in metric_family_facts])
        assert res.debt_selection_ok is False
        assert "IMPLAUSIBLE_VALUE" in _codes(res)
        assert any(
            r.metric is not None and "IMPLAUSIBLE_VALUE" in (r.reason_codes or ())
            for r in res.refusals
        )

    def test_negative_offset_by_positive_refused(self):
        # A negative component must not be masked by a large positive sibling.
        res = _compose(
            [
                _fact("us-gaap:DebtCurrent", value=-50.0, **_I),
                _fact("us-gaap:LongTermDebtNoncurrent", value=500.0, **_I),
            ]
        )
        assert res.debt_selection_ok is False
        assert "IMPLAUSIBLE_VALUE" in _codes(res)

    def test_negative_total_long_term_also_refused(self):
        res = _compose(
            [
                _fact("us-gaap:LongTermDebt", value=-200.0, **_I),
                _fact("us-gaap:DebtCurrent", value=50.0, **_I),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, **_I),
            ]
        )
        assert res.debt_selection_ok is False


# ===========================================================================
# Invalid values — must refuse
# ===========================================================================
class TestInvalidValuesRefused:
    @pytest.mark.parametrize(
        "bad",
        [float("nan"), float("inf"), float("-inf"), "not-a-number", None],
        ids=["nan", "pos_inf", "neg_inf", "malformed", "missing"],
    )
    def test_invalid_debt_current_refused(self, bad):
        res = _compose(
            [
                _fact("us-gaap:DebtCurrent", value=bad, **_I),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, **_I),
            ]
        )
        assert res.debt_selection_ok is False
        assert res.refusals, "an invalid debt component must produce a refusal"

    def test_missing_required_component_not_zeroed(self):
        # Only the noncurrent family is present: no valid representation exists.
        # The missing current component must never be silently treated as zero.
        res = _compose(
            [_fact("us-gaap:LongTermDebtNoncurrent", value=150.0, **_I)]
        )
        assert res.debt_selection_ok is False


# ===========================================================================
# Helper unit tests — the invalid-value matrix at the composer boundary
# ===========================================================================
class TestComponentDefectHelper:
    @pytest.mark.parametrize(
        "value",
        [None, True, "abc", float("nan"), float("inf"), float("-inf"), -1.0],
        ids=["none", "bool", "malformed", "nan", "pos_inf", "neg_inf", "negative"],
    )
    def test_defect_detected(self, value):
        obs = SimpleNamespace(fact=SimpleNamespace(value=value))
        assert _debt_component_defect(obs) is not None

    @pytest.mark.parametrize("value", [0, 0.0, 1.0, 150_000_000.0])
    def test_valid_value_accepted(self, value):
        obs = SimpleNamespace(fact=SimpleNamespace(value=value))
        assert _debt_component_defect(obs) is None


# ===========================================================================
# Valid controls — must still be accepted (no over-rejection)
# ===========================================================================
class TestValidControls:
    def test_zero_component_accepted(self):
        res = _compose(
            [
                _fact("us-gaap:DebtCurrent", value=0.0, **_I),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, **_I),
            ]
        )
        assert res.debt_selection_ok is True

    def test_positive_components_accepted(self):
        res = _compose(
            [
                _fact("us-gaap:DebtCurrent", value=50.0, **_I),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, **_I),
            ]
        )
        assert res.debt_selection_ok is True

    def test_family_a_accepted(self):
        res = _compose(
            [
                _fact("us-gaap:DebtCurrent", value=50.0, **_I),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, **_I),
            ]
        )
        assert res.debt_selection_ok is True

    def test_family_b_accepted(self):
        res = _compose(
            [
                _fact("us-gaap:ShortTermBorrowings", value=20.0, **_I),
                _fact("us-gaap:LongTermDebtCurrent", value=30.0, **_I),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, **_I),
            ]
        )
        assert res.debt_selection_ok is True


# ===========================================================================
# Finance lease — not a debt-family component on this path (documented)
# ===========================================================================
class TestFinanceLeaseNotApplicable:
    def test_finance_lease_is_not_a_debt_family_component(self):
        # ``FinanceLeaseLiability`` maps to FINANCE_LEASE_LIABILITY, which is not
        # one of DEBT_FAMILY_METRIC's values, so it never enters ``_select_debt``.
        # F2 (negative debt-family component) therefore does not apply to it; its
        # value cannot change ``debt_selection_ok``. Recorded here so the boundary
        # is explicit rather than assumed.
        res = _compose(
            [
                _fact("us-gaap:DebtCurrent", value=50.0, **_I),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, **_I),
                _fact("us-gaap:FinanceLeaseLiability", value=-9.0, **_I),
            ]
        )
        assert res.debt_selection_ok is True


# ===========================================================================
# Fail-closed end-to-end — refusal cannot become qualified evidence / SOLVED
# ===========================================================================
class TestFailClosed:
    def test_negative_component_serializes_as_refused(self):
        res = _compose(
            [
                _fact("us-gaap:DebtCurrent", value=-50.0, **_I),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, **_I),
            ]
        )
        payload = res.as_dict()
        assert payload["debt_selection_ok"] is False
        assert payload["refusals"], "serialized result must carry the refusal"
        # The composer emits no qualification; nothing here can be promoted to
        # qualified evidence or a SOLVED result.
        assert "qualified" not in payload

    def test_no_valid_debt_result_after_negative(self):
        # With one negative component the whole period is refused, so there is no
        # valid selection for that period even though the sibling is positive.
        res = _compose(
            [
                _fact("us-gaap:ShortTermBorrowings", value=-20.0, **_I),
                _fact("us-gaap:LongTermDebtCurrent", value=30.0, **_I),
                _fact("us-gaap:LongTermDebtNoncurrent", value=150.0, **_I),
            ]
        )
        assert res.debt_selection_ok is False
        assert "IMPLAUSIBLE_VALUE" in _codes(res)
