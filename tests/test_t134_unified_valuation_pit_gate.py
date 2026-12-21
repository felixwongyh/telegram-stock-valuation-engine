"""T134 — unified valuation PIT gate tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from analysis.valuation_pit_gate import check_valuation_pit_availability

_UTC = timezone.utc


def _dt(h, m=0, tz=_UTC):
    return datetime(2025, 10, 31, h, m, tzinfo=tz)


def _inputs(**over):
    base = {"shares_outstanding": _dt(0), "revenue": _dt(4), "free_cash_flow": _dt(3)}
    base.update(over)
    return base


_ALL = ["shares_outstanding", "revenue", "free_cash_flow"]


class TestMaxAvailability:
    def test_effective_is_latest(self):
        r = check_valuation_pit_availability(_inputs(), _dt(4))
        assert r.ok is True and r.reasons == ("AVAILABLE",)
        assert r.effective_availability == _dt(4)  # revenue 04:00 is latest

    def test_later_input_determines_effective(self):
        r = check_valuation_pit_availability(_inputs(free_cash_flow=_dt(5)), _dt(5))
        assert r.ok is True and r.effective_availability == _dt(5)

    @pytest.mark.parametrize("h,m,ok", [(3, 59, False), (4, 0, True), (4, 30, True)])
    def test_inclusive_cutoff(self, h, m, ok):
        r = check_valuation_pit_availability(_inputs(), _dt(h, m))
        assert r.ok is ok
        if not ok:
            assert r.reasons == ("CUTOFF_BEFORE_EFFECTIVE_AVAILABILITY",)

    def test_earlier_cutoff_never_passes_on_another_input(self):
        # share available at 00:00 and fcf at 03:00, but revenue (04:00) is not → refuse.
        r = check_valuation_pit_availability(_inputs(), _dt(3, 0))
        assert r.ok is False and r.reasons == ("CUTOFF_BEFORE_EFFECTIVE_AVAILABILITY",)
        assert r.effective_availability == _dt(4)

    def test_same_instant_different_tz_consistent(self):
        # 04:00 UTC == 00:00-04:00 == 05:00+01:00
        inputs = {"a": _dt(4), "b": datetime(2025, 10, 31, 0, 0, tzinfo=timezone(timedelta(hours=-4))),
                  "c": datetime(2025, 10, 31, 5, 0, tzinfo=timezone(timedelta(hours=1)))}
        r = check_valuation_pit_availability(inputs, _dt(4))
        assert r.ok is True and r.effective_availability == _dt(4)


class TestPreservation:
    def test_timestamps_and_objects_unchanged(self):
        share = _dt(0)
        inputs = {"shares_outstanding": share, "revenue": _dt(4), "free_cash_flow": _dt(3)}
        snapshot = dict(inputs)
        check_valuation_pit_availability(inputs, _dt(5))
        assert inputs == snapshot                       # dict unchanged
        assert inputs["shares_outstanding"] is share    # same object
        assert share == _dt(0)                          # never rewritten to 04:00
        assert inputs["revenue"] == _dt(4)


class TestCompleteness:
    @pytest.mark.parametrize("missing", _ALL)
    def test_missing_key_refused(self, missing):
        d = _inputs()
        del d[missing]
        r = check_valuation_pit_availability(d, _dt(5), expected_inputs=_ALL)
        assert r.ok is False and r.reasons == (f"MISSING_REQUIRED_INPUT:{missing}",)

    def test_unexpected_key_refused(self):
        r = check_valuation_pit_availability(_inputs(extra=_dt(1)), _dt(5), expected_inputs=_ALL)
        assert r.ok is False and r.reasons == ("UNEXPECTED_INPUT:extra",)

    def test_empty_refused(self):
        r = check_valuation_pit_availability({}, _dt(5))
        assert r.ok is False and r.reasons == ("NO_REQUIRED_INPUTS",)

    def test_none_inputs_refused(self):
        assert check_valuation_pit_availability(None, _dt(5)).reasons == ("NO_REQUIRED_INPUTS",)

    def test_non_mapping_refused(self):
        assert check_valuation_pit_availability(42, _dt(5)).reasons == ("REQUIRED_INPUTS_INVALID",)

    def test_duplicate_identifier_refused(self):
        pairs = [("revenue", _dt(4)), ("revenue", _dt(4))]
        r = check_valuation_pit_availability(pairs, _dt(5))
        assert r.ok is False and r.reasons == ("DUPLICATE_INPUT:revenue",)


class TestTimestampValidity:
    def test_missing_timestamp_refused(self):
        r = check_valuation_pit_availability(_inputs(revenue=None), _dt(5))
        assert r.ok is False and r.reasons == ("AVAILABILITY_MISSING:revenue",)

    def test_naive_timestamp_refused(self):
        r = check_valuation_pit_availability(_inputs(revenue=datetime(2025, 10, 31, 4, 0)), _dt(5))
        assert r.ok is False and r.reasons == ("AVAILABILITY_NAIVE:revenue",)

    def test_invalid_timestamp_type_refused(self):
        r = check_valuation_pit_availability(_inputs(revenue="2025-10-31T04:00Z"), _dt(5))
        assert r.ok is False and r.reasons == ("AVAILABILITY_INVALID_TYPE:revenue",)

    def test_naive_cutoff_refused(self):
        r = check_valuation_pit_availability(_inputs(), datetime(2025, 10, 31, 4, 0))
        assert r.ok is False and r.reasons == ("CUTOFF_NAIVE",)

    def test_missing_cutoff_refused(self):
        assert check_valuation_pit_availability(_inputs(), None).reasons == ("CUTOFF_MISSING",)

    def test_mixed_naive_and_aware_refused(self):
        # Incompatible timezone handling: one naive input poisons the set.
        r = check_valuation_pit_availability(
            _inputs(free_cash_flow=datetime(2025, 10, 31, 3, 0)), _dt(5))
        assert r.ok is False and r.reasons == ("AVAILABILITY_NAIVE:free_cash_flow",)


class TestMutationOriented:
    def _assert_max(self):
        assert check_valuation_pit_availability(_inputs(), _dt(4)).effective_availability == _dt(4)

    def test_max_instead_of_min(self, monkeypatch):
        import analysis.valuation_pit_gate as mod
        from analysis.share_mapping_verifier import CombinedAvailability
        self._assert_max()
        monkeypatch.setattr(mod, "combined_effective_availability",
                            lambda *a: CombinedAvailability(True, effective=min(x.astimezone(_UTC) for x in a)))
        # With min, the effective would be 00:00 (wrong) → the assertion would fail.
        assert check_valuation_pit_availability(_inputs(), _dt(4)).effective_availability != _dt(4)

    def test_any_instead_of_all(self, monkeypatch):
        import analysis.valuation_pit_gate as mod
        # Baseline: cutoff 03:00 refused.
        assert check_valuation_pit_availability(_inputs(), _dt(3)).ok is False
        monkeypatch.setattr(mod, "is_combined_available", lambda cutoff, *a: True)
        # Mutation: any-input availability → 03:00 now passes (wrong).
        assert check_valuation_pit_availability(_inputs(), _dt(3)).ok is True

    def test_inclusive_to_exclusive(self, monkeypatch):
        import analysis.valuation_pit_gate as mod
        assert check_valuation_pit_availability(_inputs(), _dt(4)).ok is True
        monkeypatch.setattr(mod, "is_combined_available",
                            lambda cutoff, *a: cutoff.astimezone(_UTC) > max(x.astimezone(_UTC) for x in a))
        # Mutation: exclusive → cutoff == effective refused (wrong).
        assert check_valuation_pit_availability(_inputs(), _dt(4)).ok is False
