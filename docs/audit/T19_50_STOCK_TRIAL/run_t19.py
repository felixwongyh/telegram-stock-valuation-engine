"""T19 50-stock Reverse DCF production-readiness trial.

Runs the repository's authoritative benchmark collector (which mirrors the
production ValuationPipeline: provider -> normalizer -> validator -> classifier
-> ModelRouter -> ReverseDCF) against the frozen 20261123 snapshot.

This is an audit harness. It does not modify production source, tests, or data.
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone

REPO = os.environ.get("T19_REPO", "/tmp/t19_merged")
OUT = os.environ.get("T19_OUT", os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

# Frozen point-in-time snapshot. The snapshot was saved 2026-11-23T10:48:17Z;
# the TTM period ends 2026-09-30. The cutoff is after both and within the
# 7-day price freshness window, so no future information is admitted.
os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")
os.environ.setdefault("UVE_FREEZE_CACHE", "1")

from benchmark.collector import TickerFacts, collect  # noqa: E402
from benchmark.registry import BY_TICKER, tickers  # noqa: E402

CUTOFF = datetime(2026, 11, 24, 0, 0, tzinfo=timezone.utc)

CSV_FIELDS = [
    "ticker", "company", "sector", "expected_route", "expect_applicable",
    "fetch_ok", "fetch_error", "failure_kind",
    "price", "price_timestamp", "price_qualification", "market_cap", "currency",
    "data_sector", "data_industry", "business_type", "is_financial_institution",
    "is_reit", "classification_confidence", "applicable_models",
    "not_applicable_models", "rd_routed_out", "rd_routed_out_reason",
    "rd_status", "rd_direct_status", "rd_value_per_share", "rd_enterprise_value",
    "rd_implied_revenue_cagr", "rd_implied_cagr_bound", "rd_growth_band_verdict",
    "rd_wacc", "rd_wacc_raw", "rd_wacc_clamped", "rd_terminal_growth",
    "rd_horizon", "rd_tv_share", "rd_base_fcf", "rd_base_revenue",
    "rd_fcf_source", "rd_fcf_base_quality", "rd_projection_vs_reported_fcf",
    "rd_solver_meta", "data_quality_score", "currency_mismatch",
    "reconciliation_mismatches", "validation_warnings", "notes",
]


def _json(value) -> str:
    return json.dumps(value, default=str, sort_keys=True)


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git(rev: str) -> str:
    return subprocess.check_output(
        ["git", "-C", REPO, "rev-parse", rev], text=True
    ).strip()


async def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    rows: dict[str, dict] = {}
    names = tickers()
    for i, ticker in enumerate(names, 1):
        try:
            facts = await asyncio.wait_for(
                collect(ticker, valuation_cutoff=CUTOFF), timeout=240
            )
        except asyncio.TimeoutError:
            facts = TickerFacts(ticker=ticker, fetch_error="timeout 240s")
        except Exception as exc:  # noqa: BLE001 - a per-ticker failure is a result
            facts = TickerFacts(
                ticker=ticker, fetch_error=f"{type(exc).__name__}: {exc}"
            )
        row = facts.to_dict()
        entry = BY_TICKER[ticker]
        row["registry"] = {
            "company": entry.company,
            "sector": entry.sector,
            "focus": entry.focus,
            "expect_applicable": entry.expect_applicable,
            "expected_route": entry.expected_route,
            "accept_statuses": list(entry.accept_statuses),
            "forbidden_statuses": list(entry.forbidden_statuses),
            "note": entry.note,
        }
        rows[ticker] = row
        print(
            f"[{i:2d}/{len(names)}] {ticker:6s} fetch={facts.fetch_ok} "
            f"rd={facts.rd_status!r} routed_out={facts.rd_routed_out} "
            f"price_q={facts.price_qualification!r}",
            flush=True,
        )

    finished = datetime.now(timezone.utc).isoformat()
    with open(os.path.join(OUT, "raw_facts.json"), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1, default=str, sort_keys=True)
    with open(
        os.path.join(OUT, "T19_EXECUTION_RESULTS.csv"), "w", newline="",
        encoding="utf-8",
    ) as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for ticker in names:
            row = rows[ticker]
            reg = row["registry"]
            out = {
                "ticker": ticker,
                "company": reg["company"],
                "sector": reg["sector"],
                "expected_route": reg["expected_route"],
                "expect_applicable": reg["expect_applicable"],
                "price": row.get("price"),
                "price_timestamp": row.get("price_timestamp"),
                "price_qualification": row.get("price_qualification"),
                "market_cap": row.get("market_cap"),
                "currency": row.get("currency"),
                "data_sector": row.get("sector"),
                "data_industry": row.get("industry"),
                "business_type": row.get("business_type"),
                "is_financial_institution": row.get("is_financial_institution"),
                "is_reit": row.get("is_reit"),
                "classification_confidence": row.get("classification_confidence"),
                "applicable_models": _json(row.get("applicable_models") or []),
                "not_applicable_models": _json(row.get("not_applicable_models") or []),
                "rd_routed_out": row.get("rd_routed_out"),
                "rd_routed_out_reason": row.get("rd_routed_out_reason"),
                "rd_status": row.get("rd_status"),
                "rd_direct_status": row.get("rd_direct_status"),
                "rd_value_per_share": row.get("rd_value_per_share"),
                "rd_enterprise_value": row.get("rd_enterprise_value"),
                "rd_implied_revenue_cagr": row.get("rd_implied_revenue_cagr"),
                "rd_implied_cagr_bound": _json(row.get("rd_implied_cagr_bound")),
                "rd_growth_band_verdict": row.get("rd_growth_band_verdict"),
                "rd_wacc": row.get("rd_wacc"),
                "rd_wacc_raw": row.get("rd_wacc_raw"),
                "rd_wacc_clamped": row.get("rd_wacc_clamped"),
                "rd_terminal_growth": row.get("rd_terminal_growth"),
                "rd_horizon": row.get("rd_horizon"),
                "rd_tv_share": row.get("rd_tv_share"),
                "rd_base_fcf": row.get("rd_base_fcf"),
                "rd_base_revenue": row.get("rd_base_revenue"),
                "rd_fcf_source": row.get("rd_fcf_source"),
                "rd_fcf_base_quality": _json(row.get("rd_fcf_base_quality")),
                "rd_projection_vs_reported_fcf": _json(row.get("rd_projection_vs_reported_fcf")),
                "rd_solver_meta": _json(row.get("rd_solver_meta")),
                "data_quality_score": row.get("data_quality_score"),
                "currency_mismatch": _json(row.get("currency_mismatch") or []),
                "reconciliation_mismatches": _json(row.get("reconciliation_mismatches") or []),
                "validation_warnings": _json(row.get("validation_warnings") or []),
                "notes": _json(row.get("notes") or []),
            }
            out["fetch_ok"] = row.get("fetch_ok")
            out["fetch_error"] = row.get("fetch_error")
            out["failure_kind"] = row.get("failure_kind")
            writer.writerow(out)

    manifest = {
        "task": "T19 50-stock Reverse DCF production-readiness trial",
        "repo": REPO,
        "repo_head": _git("HEAD"),
        "repo_branch": subprocess.check_output(
            ["git", "-C", REPO, "rev-parse", "--abbrev-ref", "HEAD"], text=True
        ).strip(),
        "registry_sha256": _sha256_file(os.path.join(REPO, "benchmark", "registry.py")),
        "collector_sha256": _sha256_file(os.path.join(REPO, "benchmark", "collector.py")),
        "reverse_dcf_sha256": _sha256_file(os.path.join(REPO, "models", "reverse_dcf.py")),
        "snapshot_id": os.environ.get("UVE_SNAPSHOT_ID"),
        "freeze_cache": os.environ.get("UVE_FREEZE_CACHE"),
        "valuation_cutoff": CUTOFF.isoformat(),
        "execution_started_utc": started,
        "execution_finished_utc": finished,
        "command": "python docs/audit/T19_50_STOCK_TRIAL/run_t19.py",
        "ticker_count": len(names),
        "tickers": names,
        "python": sys.version,
        "platform": platform.platform(),
    }
    with open(os.path.join(OUT, "T19_EXECUTION_MANIFEST.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1, sort_keys=True)
    print("wrote", OUT, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
