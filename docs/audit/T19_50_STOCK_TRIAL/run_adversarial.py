"""T19 controlled adversarial mutations against the production Reverse DCF.

Loads the frozen MSFT snapshot through the production provider/normalizer/
validator/classifier, then applies exactly one mutation to a deep copy and runs
the production ReverseDCFModel public API with a fixed point-in-time cutoff.

This script does not modify production source or tests.
"""
from __future__ import annotations

import asyncio
import copy
import csv
import json
import os
import sys
from datetime import date, datetime, timezone, tzinfo

REPO = os.environ.get("T19_REPO", "/tmp/t19_merged")
OUT = os.environ.get("T19_OUT", os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")
os.environ.setdefault("UVE_FREEZE_CACHE", "1")

from analysis.price_basis_qualification import CutoffError  # noqa: E402
from classification.ml_classifier import MLHybridClassifier  # noqa: E402
from data import DataValidator, FinancialNormalizer, YahooFinanceProvider  # noqa: E402
from models.reverse_dcf import ReverseDCFModel  # noqa: E402

CUTOFF = datetime(2026, 11, 24, 0, 0, tzinfo=timezone.utc)


class HostileTZ(tzinfo):
    def utcoffset(self, dt):  # noqa: D401
        raise RuntimeError("hostile utcoffset")

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "hostile"


def _result_view(result) -> dict:
    if result is None:
        return {"status": None, "value_per_share": None}
    bd = getattr(result, "breakdown", None) or {}
    return {
        "status": getattr(getattr(result, "status", None), "value", None),
        "value_per_share": getattr(result, "value_per_share", None),
        "price_basis": getattr(result, "price_basis", None),
        "solved_eligibility": bd.get("solved_eligibility"),
        "fcf_base_quality": bd.get("fcf_base_quality"),
        "growth_band_verdict": bd.get("growth_band_verdict"),
        "projection_fcf_caliber_mismatch": bd.get("projection_fcf_caliber_mismatch"),
        "evidence_qualification": bd.get("evidence_qualification"),
        "notes": list(getattr(result, "notes", None) or []),
    }


async def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    data = await YahooFinanceProvider().get_financial_data("MSFT")
    data = FinancialNormalizer.normalize_all(data)
    data = DataValidator.validate(data)
    profile = MLHybridClassifier().classify(data)
    base = ReverseDCFModel().run(data, profile, valuation_cutoff=CUTOFF)
    base_view = _result_view(base)
    print("baseline", base_view["status"], base_view["value_per_share"])

    cases = []

    def run_case(name, mutate, expected, *, validate=False, cutoff=CUTOFF):
        work = copy.deepcopy(data)
        mutate(work)
        if validate:
            work = DataValidator.validate(work)
        try:
            result = ReverseDCFModel().run(work, profile, valuation_cutoff=cutoff)
            view = _result_view(result)
            error = None
        except Exception as exc:  # noqa: BLE001 - a refusal is a result
            view = {"status": None, "value_per_share": None}
            error = f"{type(exc).__name__}: {exc}"
        status = view["status"]
        false_solved = status in ("Solved", "SOLVED") and expected in (
            "not_solved", "blocked", "quality_demoted", "evidence_blocked"
        )
        row = {
            "case": name,
            "expected": expected,
            "status": status,
            "value_per_share": view["value_per_share"],
            "error": error,
            "false_solved": false_solved,
            "price_basis": json.dumps(view.get("price_basis"), default=str),
            "solved_eligibility": json.dumps(view.get("solved_eligibility"), default=str),
            "fcf_base_quality": json.dumps(view.get("fcf_base_quality"), default=str),
            "growth_band_verdict": view.get("growth_band_verdict"),
            "projection_fcf_caliber_mismatch": view.get("projection_fcf_caliber_mismatch"),
            "evidence_qualification": json.dumps(view.get("evidence_qualification"), default=str),
            "notes": json.dumps(view.get("notes"), default=str),
        }
        cases.append(row)
        print(f"{name:28s} expected={expected:18s} status={status!s:22s} "
              f"pps={view['value_per_share']} false_solved={false_solved} error={error}")

    # Control.
    run_case("baseline", lambda d: None, "solved_ok")
    # Missing / zero core inputs.
    run_case("missing_ttm", lambda d: setattr(d, "ttm", None), "not_solved")
    run_case("missing_market", lambda d: setattr(d, "market", None), "not_solved")
    run_case("missing_price", lambda d: setattr(d.market, "current_price", None), "not_solved")
    run_case("zero_shares", lambda d: setattr(d.market, "shares_outstanding", 0), "not_solved")
    run_case("zero_revenue", lambda d: setattr(d.ttm, "revenue", 0.0), "not_solved")
    # Data-quality mutations.
    run_case(
        "negative_fcf",
        lambda d: setattr(d.ttm, "free_cash_flow", -abs(d.ttm.free_cash_flow or 1.0)),
        "not_solved",
    )
    run_case(
        "heavy_capex",
        lambda d: setattr(d.ttm, "capital_expenditure",
                          -0.90 * abs(d.ttm.operating_cash_flow or 1.0)),
        "not_solved",
    )
    # Price-basis temporal mutations.
    run_case(
        "stale_price",
        lambda d: setattr(d.market, "price_timestamp", datetime(2025, 1, 1, tzinfo=timezone.utc)),
        "blocked",
    )
    run_case(
        "future_price",
        lambda d: setattr(d.market, "price_timestamp", datetime(2026, 12, 1, tzinfo=timezone.utc)),
        "blocked",
    )
    run_case(
        "hostile_price_tz",
        lambda d: setattr(d.market, "price_timestamp",
                          datetime(2026, 11, 23, 10, 0, tzinfo=HostileTZ())),
        "blocked",
    )
    # Invalid cutoff (naive) must be refused.
    run_case(
        "invalid_cutoff",
        lambda d: None,
        "blocked",
        cutoff=datetime(2026, 11, 24),
    )
    # Currency mismatch (price vs statements).
    def _currency(d):
        d.market.currency = "EUR"
        d.ttm.currency = "USD"
    run_case("currency_mismatch", _currency, "quality_demoted", validate=True)
    # Missing historical evidence.
    def _missing_history(d):
        d.annual_income = []
        d.annual_cashflow = []
        d.annual_balance_sheet = []
    run_case("missing_history", _missing_history, "not_solved")
    # Unsupported / abnormal operating inputs.
    run_case("missing_operating_income",
             lambda d: setattr(d.ttm, "operating_income", None), "not_solved")
    run_case("abnormal_margin",
             lambda d: setattr(d.ttm, "operating_income", 5.0 * (d.ttm.revenue or 1.0)),
             "not_solved")
    # Provenance is not consumed by the production Reverse DCF; this mutation is a
    # no-op at the model boundary and demonstrates the missing evidence gate.
    def _provenance(d):
        if isinstance(getattr(d.ttm, "raw_fields", None), dict):
            d.ttm.raw_fields["source_sha256"] = "b" * 64
            d.ttm.raw_fields["source_evidence_id"] = "tampered"
    run_case("provenance_mutation", _provenance, "evidence_blocked")

    # Hostile serialization seam (A13 collector helpers).
    from benchmark.collector import _capture_price_timestamp, _serialize_price_timestamp

    class HostileIso:
        def isoformat(self):
            raise RuntimeError("hostile isoformat")

    class HostileMarket:
        @property
        def price_timestamp(self):
            raise RuntimeError("hostile property")

    hostile_iso = _serialize_price_timestamp(HostileIso())
    hostile_market = _capture_price_timestamp(HostileMarket())

    # Re-run the baseline from the pristine data to prove no state contamination.
    after = ReverseDCFModel().run(data, profile, valuation_cutoff=CUTOFF)
    after_view = _result_view(after)
    no_contamination = (
        after_view["status"] == base_view["status"]
        and after_view["value_per_share"] == base_view["value_per_share"]
    )

    out = {
        "baseline": base_view,
        "baseline_after": after_view,
        "no_state_contamination": no_contamination,
        "hostile_serialization": {
            "serialize_hostile_isoformat": list(hostile_iso),
            "capture_hostile_property": list(hostile_market),
        },
        "cases": cases,
        "repo_head": __import__("subprocess").check_output(
            ["git", "-C", REPO, "rev-parse", "HEAD"], text=True
        ).strip(),
        "cutoff": CUTOFF.isoformat(),
    }
    with open(os.path.join(OUT, "T19_ADVERSARIAL_RESULTS.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, default=str, sort_keys=True)
    with open(os.path.join(OUT, "T19_ADVERSARIAL_RESULTS.csv"), "w", newline="",
              encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(cases[0].keys()))
        writer.writeheader()
        writer.writerows(cases)
    print("no_state_contamination", no_contamination)
    print("hostile_serialization", out["hostile_serialization"])
    print("wrote", OUT)


if __name__ == "__main__":
    asyncio.run(main())
