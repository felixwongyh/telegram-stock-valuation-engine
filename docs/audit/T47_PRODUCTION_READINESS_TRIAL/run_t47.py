"""T47 frozen 50-stock Reverse DCF trial (snapshot 20261212, cutoff 2026-12-12).

Regression-consistency harness only. T47 added no production-path change: the
independent SEC ingestion module is not wired into the production valuation path
(no production signer is provisioned), and the verifier trust-anchor change is a
no-op without a production key. This harness re-runs the unchanged frozen trial
and diffs every solver status against the T45 baseline. It does NOT prove
production qualification — the production path still builds no evidence context.

Audit harness only: no production source, tests or data are modified, and the
T45 baseline is read, never rewritten.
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
    os.path.dirname(OUT_DIR), "T45_SIGNED_DEBT_TRIAL", "t45_trial.json"
)


async def _one(ticker: str) -> dict:
    try:
        f = await collect(ticker, valuation_cutoff=CUTOFF)
    except Exception as exc:  # noqa: BLE001 - a fetch failure is a result
        return {"ticker": ticker, "error": f"{type(exc).__name__}: {exc}"}
    return {
        "ticker": ticker,
        "rd_status": getattr(f, "rd_status", None),
        "rd_cagr": getattr(f, "rd_implied_revenue_cagr", None),
        "rd_wacc": getattr(f, "rd_wacc", None),
        "final_qualified": False,
    }


async def main() -> None:
    rows = []
    for t in tickers():
        rows.append(await _one(t))
    json.dump(rows, open(os.path.join(OUT_DIR, "t47_trial.json"), "w"), indent=2, default=str)

    status = Counter((r.get("rd_status") or "None") for r in rows)
    print(f"TICKERS {len(rows)}")
    for label, n in sorted(status.items(), key=lambda x: -x[1]):
        print(f"  {n:2d}  {label}")
    print("errors:", sum(1 for r in rows if r.get("error")))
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
        print(f"STATUS DIFFS vs T45: {len(diffs)}")
        for d in diffs:
            print("  ", d)
    else:
        print("baseline T45 trial not found; cannot diff")


if __name__ == "__main__":
    asyncio.run(main())
