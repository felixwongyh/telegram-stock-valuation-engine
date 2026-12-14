"""T41 frozen 50-stock Reverse DCF trial (snapshot 20261212).

Re-runs the same frozen snapshot/cutoff as T38/T39 and records, per ticker, the
solver status, the debt/cash values and net debt, and the implied CAGR. The
debt/cash *source* qualification is reported by the production path: with no
evidence context there is no reconciled SEC balance sheet, so debt/cash are
source-unverified and the final qualification is never SOLVED.

This is an audit harness only. It does not modify production source, tests or
data.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)

os.environ["UVE_SNAPSHOT_ID"] = "20261212"
os.environ["UVE_FREEZE_CACHE"] = "1"

from benchmark.collector import collect  # noqa: E402
from benchmark.registry import tickers  # noqa: E402

CUTOFF = datetime(2026, 12, 12, 23, 59, 59, tzinfo=timezone.utc)
OUT_DIR = os.path.dirname(os.path.abspath(__file__))


async def _one(ticker: str) -> dict:
    try:
        f = await collect(ticker, valuation_cutoff=CUTOFF)
    except Exception as exc:  # noqa: BLE001 - a fetch failure is a result
        return {"ticker": ticker, "error": f"{type(exc).__name__}: {exc}"}
    debt = getattr(f, "total_debt", None)
    cash = getattr(f, "cash", None)
    net = (debt - cash) if isinstance(debt, (int, float)) and isinstance(cash, (int, float)) else None
    return {
        "ticker": ticker,
        "fetch_ok": f.fetch_ok,
        "business_type": getattr(f, "business_type", None),
        "rd_status": getattr(f, "rd_status", None),
        "rd_direct_status": getattr(f, "rd_direct_status", None),
        "rd_value_per_share": getattr(f, "rd_value_per_share", None),
        "rd_implied_revenue_cagr": getattr(f, "rd_implied_revenue_cagr", None),
        "rd_implied_cagr_bound": getattr(f, "rd_implied_cagr_bound", None),
        "total_debt": debt,
        "cash": cash,
        "net_debt": net,
        # Production collection builds no evidence context, so the balance-sheet
        # source is never reconciled and the result is never finally SOLVED.
        "debt_cash_source": "UNVERIFIED_NO_EVIDENCE",
        "final_qualified": False,
        "rd_notes": list(getattr(f, "rd_notes", None) or [])[:2],
    }


async def main() -> None:
    rows = []
    for t in tickers():
        rows.append(await _one(t))
    json.dump(rows, open(os.path.join(OUT_DIR, "t41_trial.json"), "w"), indent=2, default=str)

    status = Counter((r.get("rd_status") or "None") for r in rows)
    print(f"TICKERS {len(rows)}")
    for label, n in sorted(status.items(), key=lambda x: -x[1]):
        print(f"  {n:2d}  {label}")
    print("total_debt missing:", sum(1 for r in rows if r.get("total_debt") is None))
    print("cash missing:", sum(1 for r in rows if r.get("cash") is None))
    print("net_debt negative (net cash):", sum(1 for r in rows if isinstance(r.get("net_debt"), (int, float)) and r["net_debt"] < 0))


if __name__ == "__main__":
    asyncio.run(main())
