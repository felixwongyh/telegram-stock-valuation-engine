"""Cross-company TTM validation over the whole 50-ticker benchmark.

Run:
    UVE_FREEZE_CACHE=1 UVE_SNAPSHOT_ID=20261123 \
        python -m benchmark.validate_ttm_integrity
    python -m benchmark.validate_ttm_integrity --json out.json

What it proves, and what it does not
------------------------------------
It proves that for each ticker and each balance/flow field, the quarters used to
build a TTM are (a) typed correctly, (b) contiguous, (c) free of duplicates, and
(d) not cumulative YTD rows passed off as quarters.

It does **not** prove the vendor's numbers are right. That is a separate
question answered by SEC corroboration in the shadow snapshot. Conflating the
two is how "the arithmetic is consistent" gets reported as "the data is true".

A ticker with no frozen snapshot is reported as absent. It is never substituted
with another date's data, because a TTM built from the wrong date and labelled
with the frozen one is the provenance fraud this codebase forbids.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from data.field_classification import (
    TemporalType,
    classification_table,
    classify,
    ttm_method,
)
from data.ttm_integrity import check_window, summarise

log = logging.getLogger("benchmark.validate_ttm_integrity")

OUT = Path(__file__).resolve().parent.parent / "docs" / "audit"

#: The fields the phase asks about, in the order the report should present them.
REPORT_FIELDS = [
    "revenue", "ebitda", "ebit", "net_income", "free_cash_flow",
    "cash", "total_debt", "stockholders_equity", "shares_outstanding",
]

#: Statement attribute -> the quarterly list it comes from is not needed: the
#: cached FinancialData carries normalised quarterly statements already.
_STMT_FIELDS = REPORT_FIELDS


def _load(ticker: str):
    """Return FinancialData from the frozen cache, or None if absent.

    Explicitly returns None rather than letting the provider fall back to a live
    fetch: a live fetch would stamp today's numbers with the frozen snapshot id.
    """
    from data.normalizer import FinancialNormalizer
    from data.providers import YahooFinanceProvider

    try:
        data = asyncio.run(YahooFinanceProvider().get_financial_data(ticker))
    except Exception as e:  # noqa: BLE001 - absence is data, not a crash
        return None, type(e).__name__
    try:
        data = FinancialNormalizer.normalize_all(data)
    except Exception as e:  # noqa: BLE001
        return None, f"normalize:{type(e).__name__}"
    return data, None


def _rows_for(data, field: str) -> List[Dict[str, Any]]:
    """Collect (period_end, value) rows for ``field`` from quarterly statements."""
    rows = []
    for s in (getattr(data, "quarterly_income", None) or []):
        v = getattr(s, field, None)
        if v is None:
            continue
        rows.append({"period_end": s.period_end, "value": v,
                     "period_type": s.period_type})
    return rows


def validate_ticker(ticker: str) -> Dict[str, Any]:
    data, err = _load(ticker)
    if data is None:
        return {
            "ticker": ticker,
            "available": False,
            "reason": err or "no frozen snapshot",
            "fields": {},
            "note": ("No baseline. Reporting absent is correct; substituting "
                     "another date's data would relabel it as this date."),
        }

    fields: Dict[str, Any] = {}
    for f in _STMT_FIELDS:
        rows = _rows_for(data, f)
        ttype = classify(f).value
        method = ttm_method(f)
        if not rows:
            fields[f] = {
                "classification": ttype,
                "ttm_method": method,
                "quarter_count": 0,
                "status": "ABSENT",
                "reason": "no quarterly rows carried this field",
            }
            continue
        rep = check_window(f, rows)
        fields[f] = {
            "classification": ttype,
            "ttm_method": method,
            "quarter_count": len(rows),
            "window": rep.quarters,
            "span_days": rep.span_days,
            "missing_quarters": [
                f_.as_dict() for f_ in rep.findings
                if f_.code in ("MISSING_QUARTER", "INSUFFICIENT_QUARTERS")
            ],
            "duplicate_periods": [
                f_.as_dict() for f_ in rep.findings if f_.code == "DUPLICATE_PERIOD"
            ],
            "status": "OK" if rep.usable else "BLOCKED",
            "findings": [f_.as_dict() for f_ in rep.findings],
        }

    ttm = getattr(data, "ttm", None)
    ttm_period = getattr(ttm, "period_end", None) if ttm else None
    # ``stamp`` keeps only a hash of the input values, so ``missing_quarters``
    # is not readable back from provenance. IMPUTED is the surviving signal that
    # a sum skipped a quarter (see normalizer._stamp_ttm_sums).
    from data.provenance import DataOriginType

    incomplete = []
    for f in _STMT_FIELDS:
        prov = (getattr(ttm, "field_provenance", None) or {}).get(f) if ttm else None
        if prov is not None and prov.origin_type is DataOriginType.IMPUTED:
            incomplete.append(f)

    # How the TTM was obtained decides how much it can be trusted, so it is
    # recorded per ticker rather than left to be inferred from the label. The
    # annual fallback is a relabelled fiscal year, not a trailing twelve months,
    # and a report that does not say which tickers took that path invites the
    # reader to assume all of them are true TTM.
    if ttm is None:
        construction = "NONE"
    elif "approx" in str(ttm_period):
        construction = "ANNUAL_FALLBACK"
    elif str(ttm_period).startswith("TTM("):
        construction = "SUM_4Q"
    else:
        construction = "OTHER"

    # Fields the classifier gives no TTM method for, and fields whose class
    # forbids summing at all. Both are properties of the field, not of this
    # company, but a reader auditing one ticker cannot see that from a single
    # row, so the counts are carried through.
    flow_fields = [f for f in _STMT_FIELDS if classify(f).value == "FLOW"]
    stock_fields = [f for f in _STMT_FIELDS if classify(f).value == "STOCK"]

    return {
        "ticker": ticker,
        "available": True,
        "ttm_period": str(ttm_period) if ttm_period else None,
        "ttm_construction": construction,
        "fields": fields,
        "ttm_incomplete_fields": sorted(incomplete),
        "field_classes": {
            "FLOW": len(flow_fields),
            "STOCK": len(stock_fields),
            "by_field": {f: classify(f).value for f in _STMT_FIELDS},
        },
        "summary": summarise([]),           # placeholder; filled by caller
    }


def run(tickers: List[str]) -> Dict[str, Any]:
    results = []
    for t in tickers:
        try:
            results.append(validate_ticker(t))
        except Exception as e:  # noqa: BLE001
            results.append({"ticker": t, "available": False,
                            "reason": f"{type(e).__name__}: {e}", "fields": {}})
    return {
        "generated": datetime.now(timezone.utc).isoformat(),
        "snapshot_id": __import__("os").environ.get("UVE_SNAPSHOT_ID"),
        "n_tickers": len(results),
        "n_available": sum(1 for r in results if r.get("available")),
        "classification_registry": classification_table(),
        "results": results,
    }


def _reason_cell(d: Dict[str, Any]) -> str:
    """One-line reason for a field's verdict, taken from its findings.

    The JSON already carries the full findings; this makes the markdown say *why*
    rather than leaving a bare BLOCKED that a reader must cross-reference.
    """
    status = d.get("status")
    if status == "ABSENT":
        return d.get("reason") or "no quarterly rows"
    findings = d.get("findings") or []
    errors = [f for f in findings if f.get("severity") == "error"]
    chosen = errors or findings
    if not chosen:
        return "—"
    # Keep the table readable: first error plus a count of the rest.
    first = str(chosen[0].get("message") or chosen[0].get("code") or "")
    first = first.replace("|", "\\|")
    if len(chosen) > 1:
        return f"{first} (+{len(chosen) - 1} more)"
    return first


def _md_table(report: Dict[str, Any]) -> str:
    lines = [
        "# Cross-Company TTM Validation",
        "",
        f"Generated: {report['generated']}  ",
        f"Frozen snapshot: `{report['snapshot_id']}`  ",
        f"Tickers requested: **{report['n_tickers']}**, "
        f"with a frozen baseline: **{report['n_available']}**",
        "",
        "## What this validates",
        "",
        "Per ticker and per field: the temporal classification, the TTM method it "
        "implies, how many quarters were present, the window actually used, and "
        "whether any integrity check failed (duplicate period, missing quarter, "
        "non-contiguous window, suspected cumulative YTD).",
        "",
        "**It does not validate the vendor's numbers.** That is what SEC "
        "corroboration in the shadow snapshot is for. Arithmetic consistency and "
        "data truth are different claims and are reported separately.",
        "",
        "## Field verdicts",
        "",
        "| Ticker | Field | Class | TTM method | Qtrs | Window | Status | Reason |",
        "|---|---|---|---|---|---|---|---|",
    ]
    blocked = 0
    absent = 0
    for r in report["results"]:
        if not r.get("available"):
            lines.append(f"| {r['ticker']} | — | — | — | — | — | **ABSENT** "
                         f"({r.get('reason', '')}) | — |")
            continue
        for f, d in r["fields"].items():
            if d["status"] == "BLOCKED":
                blocked += 1
            if d["status"] == "ABSENT":
                absent += 1
            window = "..".join([d["window"][0], d["window"][-1]]) \
                if d.get("window") else "—"
            lines.append(
                f"| {r['ticker']} | {f} | {d['classification']} "
                f"| {d['ttm_method'] or 'refused'} | {d['quarter_count']} "
                f"| {window} | {d['status']} "
                f"| {_reason_cell(d)} |"
            )

    lines += [
        "",
        "## How each TTM was built",
        "",
        "A trailing-twelve-month figure can be summed from four quarters or "
        "approximated by relabelling one fiscal year. Only the first is a true "
        "TTM, so the construction is reported rather than left to be inferred "
        "from the period label.",
        "",
    ]
    by_construction: Dict[str, List[str]] = {}
    for r in report["results"]:
        key = r.get("ttm_construction") or "UNAVAILABLE"
        by_construction.setdefault(key, []).append(r["ticker"])
    lines += ["| Construction | Tickers | Count |", "|---|---|---|"]
    for key in ("SUM_4Q", "ANNUAL_FALLBACK", "OTHER", "NONE", "UNAVAILABLE"):
        names = by_construction.get(key)
        if not names:
            continue
        lines.append(f"| {key} | {', '.join(sorted(names))} | {len(names)} |")
    for key in sorted(by_construction):
        if key not in ("SUM_4Q", "ANNUAL_FALLBACK", "OTHER", "NONE",
                       "UNAVAILABLE"):
            lines.append(f"| {key} | {', '.join(sorted(by_construction[key]))} "
                         f"| {len(by_construction[key])} |")

    fallback = by_construction.get("ANNUAL_FALLBACK") or []
    lines += [
        "",
        f"**Annual fallback used by {len(fallback)} ticker(s).** "
        + ("A ticker on that path has no contiguous four-quarter window, so its "
           "\"TTM\" is a fiscal year wearing a twelve-month label. Its valuation "
           "cover is a whole fiscal year off the current date."
           if fallback else
           "No ticker needed it: every available company supplied four "
           "contiguous quarters, so each TTM covers the twelve months it claims."),
        "",
    ]

    imputed = [(r["ticker"], r["ttm_incomplete_fields"])
               for r in report["results"] if r.get("ttm_incomplete_fields")]
    lines += [
        "## Fields summed over fewer than four quarters",
        "",
        "A quarter with no value is skipped by the sum, so that field becomes a "
        "partial total that still carries a twelve-month label. Provenance stamps "
        "such a field IMPUTED; these are the fields that carry it.",
        "",
    ]
    if imputed:
        lines += ["| Ticker | Understated fields |", "|---|---|"]
        for t, fs in imputed:
            lines.append(f"| {t} | {', '.join(fs)} |")
    else:
        lines.append(f"No field in any available ticker was short-summed "
                     f"(0 of {report['n_available']} tickers).")
    lines.append("")

    lines += [
        "## Field classification",
        "",
        "A STOCK field is a balance at one instant and must never be summed over "
        "four quarters; a FLOW field is a quantity over a period and must be. "
        "The registry below is the rule the per-field verdicts are checked "
        "against, so a misclassification is visible rather than silent.",
        "",
        "| Field | Class | TTM method |",
        "|---|---|---|",
    ]
    registry = report.get("classification_registry") or {}
    for f in REPORT_FIELDS:
        cls = registry.get(f) or "—"
        lines.append(f"| {f} | {cls} | {ttm_method(f) or 'refused'} |")

    lines += [
        "",
        "## Totals",
        "",
        f"- Fields blocked by an integrity error: **{blocked}**",
        f"- Fields absent from the quarterly data: **{absent}**",
        f"- Tickers whose TTM is a relabelled fiscal year: **{len(fallback)}**",
        f"- Tickers with a short-summed field: **{len(imputed)}**",
        "",
    ]

    absent_tickers = [r["ticker"] for r in report["results"]
                      if not r.get("available")]
    if absent_tickers:
        lines += [
            "## Tickers with no frozen baseline",
            "",
            ", ".join(f"`{t}`" for t in absent_tickers),
            "",
            "These are reported absent, not filled. A TTM built from another "
            "date's data and labelled with the frozen date is exactly the "
            "relabelling this project forbids.",
            "",
        ]
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None, help="also write raw JSON here")
    ap.add_argument("--tickers", nargs="*", default=None)
    args = ap.parse_args(argv)

    from benchmark.registry import tickers as registry

    tickers = args.tickers or registry()
    report = run(list(tickers))

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "CROSS_COMPANY_VALIDATION.md").write_text(_md_table(report) + "\n")
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2, default=str))
    print(f"validated {report['n_tickers']} tickers, "
          f"{report['n_available']} with a baseline")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
