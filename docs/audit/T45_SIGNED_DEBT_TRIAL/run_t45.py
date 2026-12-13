"""T45 frozen 50-stock Reverse DCF trial (snapshot 20261212, cutoff 2026-12-12).

Re-runs the unchanged T41/T39/T38 frozen trial after the T43 debt-concept
overlap fix and compares the solver statuses to the T41 baseline. The production
path builds no evidence context, so the balance-sheet gate is not reached and
debt/cash remain source-unverified (final SOLVED = 0). This harness cannot by
itself validate the debt gate; the gate is proven by the T43 test suite.

Audit harness only: no production source, tests or data are modified.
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
BASELINE = os.path.join(
    os.path.dirname(OUT_DIR), "T43_DEBT_OVERLAP_TRIAL", "t43_trial.json"
)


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
        "rd_implied_revenue_cagr": getattr(f, "rd_implied_revenue_cagr", None),
        "total_debt": debt,
        "cash": cash,
        "net_debt": net,
        "debt_cash_source": "UNVERIFIED_NO_EVIDENCE",
        "final_qualified": False,
    }


async def main() -> None:
    rows = []
    for t in tickers():
        rows.append(await _one(t))
    json.dump(rows, open(os.path.join(OUT_DIR, "t45_trial.json"), "w"), indent=2, default=str)

    status = Counter((r.get("rd_status") or "None") for r in rows)
    print(f"TICKERS {len(rows)}")
    for label, n in sorted(status.items(), key=lambda x: -x[1]):
        print(f"  {n:2d}  {label}")
    print("total_debt missing:", sum(1 for r in rows if r.get("total_debt") is None))
    print("cash missing:", sum(1 for r in rows if r.get("cash") is None))
    print("final qualified:", sum(1 for r in rows if r.get("final_qualified")))

    if os.path.exists(BASELINE):
        base = {r["ticker"]: r for r in json.load(open(BASELINE))}
        diffs = []
        for r in rows:
            b = base.get(r["ticker"])
            if b is None:
                diffs.append((r["ticker"], "MISSING_BASELINE", None, None))
                continue
            if (r.get("rd_status") or "None") != (b.get("rd_status") or "None"):
                diffs.append((r["ticker"], "STATUS", b.get("rd_status"), r.get("rd_status")))
        print(f"STATUS DIFFS vs T43: {len(diffs)}")
        for d in diffs:
            print("  ", d)
    else:
        print("baseline T43 trial not found; cannot diff")


if __name__ == "__main__":
    asyncio.run(main())
