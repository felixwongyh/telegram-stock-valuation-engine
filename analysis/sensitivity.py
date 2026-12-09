"""
analysis/sensitivity.py - Sensitivity Matrix Analysis
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np

from config import (
    SENSITIVITY_DEFAULT_STEPS,
    SENSITIVITY_FALLBACK_TERMINAL_GROWTH,
    SENSITIVITY_FALLBACK_WACC,
    SENSITIVITY_TVG_MAX,
    SENSITIVITY_TVG_MIN,
    SENSITIVITY_WACC_MAX,
    SENSITIVITY_WACC_MIN,
    get_logger,
    resolve_forecast_horizon,
)
from data.models import FinancialData
from models.dcf import DCFModel

log = get_logger("analysis.sensitivity")


@dataclass
class SensitivityMatrix:
    title: str
    rows: List[float]
    cols: List[float]
    row_label: str
    col_label: str
    values: List[List[Optional[float]]]
    base_row_idx: int = 0
    base_col_idx: int = 0
    #: Set when the matrix was withheld because the share basis is unsound.
    #: Every cell divides an equity value by ``shares_outstanding``, so a
    #: dual-class unit error scales the whole grid by a constant factor.
    blocked_reason: Optional[str] = None

    def _fmt_cell(self, v: Optional[float], is_base: bool = False) -> str:
        if v is None:
            return "     -   "
        s = f"${v:>6.2f}"
        return f"*{s}*" if is_base else f" {s} "

    def formatted_markdown_table(self,
                                 row_unit: str = "%",
                                 col_unit: str = "%",
                                 row_decimals: int = 1,
                                 col_decimals: int = 2,
                                 max_rows: Optional[int] = None,
                                 max_cols: Optional[int] = None,
                                 row_title: Optional[str] = None,
                                 col_title: Optional[str] = None) -> str:
        """生成符合规范的 Markdown 敏感性矩阵表格：
        | WACC \\ g | 2.0% | 2.33% | 2.5% | 3.0% |
        |----------|------|-------|------|------|
        | 7%       |      |       |      |      |
        | 8%       |      | $3.67 |      |      |
        | 9%       |      |       |      |      |
        """
        n_rows = len(self.rows) if max_rows is None else min(max_rows, len(self.rows))
        n_cols = len(self.cols) if max_cols is None else min(max_cols, len(self.cols))
        r_label = row_title if row_title is not None else self.row_label
        c_label = col_title if col_title is not None else self.col_label
        row_header = f"{r_label} \\ {c_label}"

        # Build column headers
        col_headers = [f"{c * 100:.{col_decimals}f}{col_unit}" for c in self.cols[:n_cols]]
        header_line = f"| {row_header:<12} | " + " | ".join(f"{h:>9}" for h in col_headers) + " |"
        sep_line = f"|{'-' * 14}|" + "|".join(f"{'-' * 11}" for _ in col_headers) + "|"
        lines = [self.title, "", header_line, sep_line]

        # Build each row
        for i in range(n_rows):
            row_str = f"{self.rows[i] * 100:.{row_decimals}f}{row_unit}"
            cells = []
            for j in range(n_cols):
                v = self.values[i][j] if i < len(self.values) and j < len(self.values[i]) else None
                is_base = (i == self.base_row_idx and j == self.base_col_idx)
                cells.append(self._fmt_cell(v, is_base=is_base))
            lines.append(f"| {row_str:<12} | " + " | ".join(cells) + " |")

        # Base cell note
        try:
            bv = self.values[self.base_row_idx][self.base_col_idx]
            br = self.rows[self.base_row_idx] * 100
            bc = self.cols[self.base_col_idx] * 100
            lines.append("")
            lines.append(
                f"_Base cell (row={br:.1f}{row_unit}, col={bc:.2f}{col_unit}) = "
                f"${bv:.2f} (matches DCF base valuation)_"
            )
        except Exception:
            pass
        return "\n".join(lines)

    def formatted_code_table(
        self,
        *,
        row_title: str = "WACC",
        col_title: str = "g",
        row_decimals: int = 1,
        col_decimals: int = 1,
        max_rows: Optional[int] = None,
        max_cols: Optional[int] = None,
        value_decimals: int = 1,
    ) -> str:
        """
        Fixed-width table in a fenced code block (Telegram / mobile friendly).
        Row & column headers are fractions stored in ``rows`` / ``cols`` → shown as %.
        """
        n_rows = len(self.rows) if max_rows is None else min(max_rows, len(self.rows))
        n_cols = len(self.cols) if max_cols is None else min(max_cols, len(self.cols))
        label_w = max(8, len(f"{row_title}\\{col_title}") + 1)
        col_w = max(7, col_decimals + 4)
        # Room for the ``*...*`` base marker plus at least one space of gutter,
        # otherwise the marked cell abuts its neighbour and looks like two
        # marked cells (VST: ``$29.4*$31.6*``).
        cell_w = max(9, value_decimals + 5)

        def _col_hdr(c: float) -> str:
            return f"{c * 100:.{col_decimals}f}%".rjust(col_w)

        def _row_lbl(r: float) -> str:
            return f"{r * 100:.{row_decimals}f}%".rjust(label_w)

        corner = f"{row_title}\\{col_title}".ljust(label_w)
        header = corner + "".join(_col_hdr(c) for c in self.cols[:n_cols])
        sep = " " * label_w + "-" * (col_w * n_cols)
        body: List[str] = [header, sep]
        for i in range(n_rows):
            line = _row_lbl(self.rows[i])
            for j in range(n_cols):
                v = (
                    self.values[i][j]
                    if i < len(self.values) and j < len(self.values[i])
                    else None
                )
                is_base = i == self.base_row_idx and j == self.base_col_idx
                if v is None:
                    cell = "-".rjust(cell_w)
                else:
                    s = f"${v:.{value_decimals}f}"
                    # The base marker must keep the same cell width as a plain
                    # value, otherwise ``*$31.6*`` sits flush against the
                    # neighbouring ``$29.4`` and reads as two marked cells.
                    cell = f"*{s}*".center(cell_w) if is_base else s.rjust(cell_w)
                line += cell
            body.append(line)
        return "```\n" + "\n".join(body) + "\n```"

    def stability_stats(self) -> Dict[str, Any]:
        """分析矩阵的稳定性：检查估值结果对参数的敏感程度，输出极差、CV等。"""
        all_vals: List[float] = [
            v for row in self.values for v in row if isinstance(v, (int, float))
        ]
        if not all_vals:
            return {"n_valid_cells": 0}
        import numpy as np
        arr = np.array(all_vals, dtype=float)
        try:
            base_val = self.values[self.base_row_idx][self.base_col_idx]
        except Exception:
            base_val = float(np.median(arr))
        if base_val is None:
            base_val = float(np.median(arr))
        pct_from_base = [
            ((v - base_val) / abs(base_val) * 100) if base_val else 0.0
            for v in all_vals
        ]
        return {
            "n_valid_cells": len(arr),
            "min": float(np.min(arr)),
            "max": float(np.max(arr)),
            "range": float(np.max(arr) - np.min(arr)),
            "range_pct_vs_base": float((np.max(arr) - np.min(arr)) / max(1e-6, abs(base_val)) * 100),
            "mean": float(np.mean(arr)),
            "median": float(np.median(arr)),
            "std": float(np.std(arr)),
            "cv_pct": float(np.std(arr) / max(1e-6, np.mean(arr)) * 100) if np.mean(arr) else 0.0,
            "base_value": base_val,
            "pct_deviation_vs_base": {
                "min": float(min(pct_from_base)),
                "max": float(max(pct_from_base)),
                "avg_abs": float(sum(abs(x) for x in pct_from_base) / len(pct_from_base)),
            },
        }


def _unique_tvg_grid(
    low: float,
    base: float,
    high: float,
    n: int,
    g_min: float,
    g_max: float,
    step: float = 0.0025,
) -> List[float]:
    """Build n strictly unique g points, always including low/base/high."""
    n = max(3, int(n))
    anchors = [low, base, high]
    vals = list(anchors)
    k = 1
    while len(vals) < n and k < 40:
        vals.append(low - k * step)
        if len(vals) >= n:
            break
        vals.append(high + k * step)
        k += 1
    cleaned: List[float] = []
    seen = set()
    for t in sorted(vals):
        t = min(max(g_min, t), g_max)
        key = round(t, 6)
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(float(key))
    # If clamping collapsed points, extend the side with room.
    k = 1
    while len(cleaned) < n and k < 40:
        for candidate in (min(cleaned) - k * step, max(cleaned) + k * step):
            t = min(max(g_min, candidate), g_max)
            key = round(t, 6)
            if key not in seen:
                seen.add(key)
                cleaned.append(float(key))
            if len(cleaned) >= n:
                break
        k += 1
        cleaned.sort()
    cleaned.sort()
    # Re-insert anchors if they survived the cap (they should).
    return cleaned[:n]


class SensitivityAnalyzer:
    """Generates sensitivity matrices for key DCF inputs."""

    def __init__(
        self,
        steps: int = SENSITIVITY_DEFAULT_STEPS,
        horizon: Optional[int] = None,
    ) -> None:
        self.steps = steps
        # Resolved per call from the profile (Session #16) so the matrix shares
        # the DCF / Reverse DCF window. Pass an int to force an explicit override.
        self._horizon_override = horizon

    def _resolve_horizon(self, profile: Any) -> int:
        if self._horizon_override is not None:
            return int(self._horizon_override)
        from forecasts.nwc_utils import business_type_from_profile

        return resolve_forecast_horizon(business_type_from_profile(profile))

    def _blocked_matrix(
        self, data: FinancialData, title: str, profile: Any = None,
        *, valuation_cutoff: Any = None,
    ) -> Optional[SensitivityMatrix]:
        """Return a withheld matrix when the grid must not be published.

        Two independent refusals, in order of how fundamental they are:

        1. **Share basis** — every cell divides an equity value by
           ``shares_outstanding``, so a dual-class unit error scales the entire
           grid by a constant factor.
        2. **Model eligibility** — both matrices are DCF wrappers. When routing
           did not authorize DCF for this business, the grid is a DCF valuation
           by another name and must be withheld like one. ``profile`` is optional
           so pre-routing callers keep their existing share-basis-only behaviour.

        A third refusal (T18-A05) withholds the grid when the market snapshot's
        *temporal* basis is invalid (a stale/future quote or a future share count):
        the grid is a per-share valuation, and comparing it to a price from the
        wrong instant is exactly the look-ahead the price-basis gate forbids.
        """
        from models.base import price_basis_gate, share_basis_gate

        assessment = share_basis_gate(data)
        reason = assessment.note() if assessment.blocks_per_share else None
        if reason is None:
            # T18-A08: judge the grid against the parent valuation's cutoff.
            price = price_basis_gate(data, valuation_cutoff=valuation_cutoff)
            reason = price.note() if price.blocks_per_share else None
        if reason is None and profile is not None:
            from analysis.model_eligibility import block_reason_for

            reason = block_reason_for(profile, "DCF")
        if reason is None:
            return None
        return SensitivityMatrix(
            title=title,
            rows=[], cols=[], row_label="WACC", col_label="Terminal g",
            values=[],
            blocked_reason=reason,
        )

    def wacc_vs_terminal_growth(
        self,
        data: FinancialData,
        profile: Any,
        wacc_min: Optional[float] = None,
        wacc_max: Optional[float] = None,
        tvg_min: Optional[float] = None,
        tvg_max: Optional[float] = None,
        *,
        valuation_cutoff: Any = None,
    ) -> SensitivityMatrix:
        from forecasts.forecast import ForecastEngine
        from config import ScenarioType

        blocked = self._blocked_matrix(
            data,
            "WACC vs Terminal Growth — Value per Share ($) (centered on actual base)",
            profile,
            valuation_cutoff=valuation_cutoff,
        )
        if blocked is not None:
            return blocked

        horizon = self._resolve_horizon(profile)

        # 1. Compute base scenario to anchor matrix center
        base = DCFModel(forecast_horizon=horizon)
        base_res = base.calculate(data, profile)
        base_wacc = base_res.breakdown.get("wacc") if base_res.is_success() else None
        base_tg = base_res.breakdown.get("terminal_growth") if base_res.is_success() else None
        base_tg_low = base_res.breakdown.get("terminal_growth_low")
        base_tg_high = base_res.breakdown.get("terminal_growth_high")

        # 2. Build rows = WACC values: centered at base_wacc, spanning enough
        #    range to include bear and bull scenario WACC values.
        #    This ensures scenario WACC values fall exactly on a grid row,
        #    so scenario results are reproducible in the matrix.
        from config import DEFAULT_SCENARIO_CONFIG
        # WACC step: use the smaller of bear/bull WACC adjustments as step,
        # so that both adjustments are integer multiples of the step.
        wacc_step = min(
            DEFAULT_SCENARIO_CONFIG.bear_wacc_add,
            abs(DEFAULT_SCENARIO_CONFIG.bull_wacc_add),
        )
        # Ensure step is at least 0.0025 (25 bps) and at most 0.01 (100 bps)
        wacc_step = max(0.0025, min(0.01, wacc_step))
        if base_wacc is not None:
            # Build grid centered on base_wacc with enough rows to cover
            # bear (base + bear_wacc_add) and bull (base + bull_wacc_add)
            # WACC values. We need at least |bear_add/step| rows on each side.
            from config import ScenarioType
            # How many steps from base to bear and bull?
            n_bear = int(round(abs(DEFAULT_SCENARIO_CONFIG.bear_wacc_add) / wacc_step))
            n_bull = int(round(abs(DEFAULT_SCENARIO_CONFIG.bull_wacc_add) / wacc_step))
            half = max(n_bear, n_bull, self.steps // 2)
            # Generate symmetric grid, then extend if needed
            n = half * 2 + 1
            waccs = [base_wacc + (i - half) * wacc_step for i in range(n)]
            # Clamp to sane range
            waccs = [max(0.02, min(0.30, w)) for w in waccs]
        else:
            waccs = list(np.linspace(wacc_min or SENSITIVITY_WACC_MIN,
                                      wacc_max or SENSITIVITY_WACC_MAX, self.steps))
        # Ensure WACC stays within sane positive bounds
        waccs = [max(0.02, min(0.30, w)) for w in waccs]

        # 3. Unique TVG columns around [low, base, high] (0.25% steps). Never
        #    clamp several points onto the same 1.00% label.
        if base_tg is not None and base_tg_low is not None and base_tg_high is not None:
            any_valid_wacc = min(waccs)
            g_cap = max(0.0, any_valid_wacc - 0.001)
            tvgs = _unique_tvg_grid(
                low=float(base_tg_low),
                base=float(base_tg),
                high=float(base_tg_high),
                n=self.steps,
                g_min=0.0,
                g_max=g_cap,
            )
        else:
            tvgs = list(np.linspace(tvg_min or SENSITIVITY_TVG_MIN,
                                     tvg_max or SENSITIVITY_TVG_MAX, self.steps))

        from forecasts.nwc_utils import business_type_from_profile

        # Use the same DCF model instance that scenario analysis uses, so that
        # the PV calculation logic is identical (_pv_calculations is called
        # by both scenario.py and here).
        dcf_model = DCFModel(forecast_horizon=horizon)

        forecast_engine = ForecastEngine(
            horizon_years=horizon,
            business_type=business_type_from_profile(profile),
        )
        base_forecasts = forecast_engine.build_all(data).get(ScenarioType.BASE, [])
        if not base_forecasts:
            base_forecasts = forecast_engine._build_scenario(data, ScenarioType.BASE) or []

        matrix: List[List[Optional[float]]] = []
        for w in waccs:
            row: List[Optional[float]] = []
            for tg in tvgs:
                try:
                    if not base_forecasts:
                        row.append(None)
                        continue
                    # Use the SAME _pv_calculations method as DCFModel and
                    # ScenarioAnalyzer to guarantee consistency.
                    tg_clamped = min(max(0.0, tg), w - 0.001)
                    pv_explicit, tv, pv_tv, fcf_list, tv_pct = dcf_model._pv_calculations(
                        base_forecasts, w, tg_clamped
                    )
                    ev = pv_explicit + pv_tv
                    net_debt = data.market.net_debt_or_zero()
                    eq = ev - net_debt
                    shares = base_forecasts[-1].shares_outstanding or (
                        data.ttm.shares_outstanding if data.ttm else None
                    )
                    if shares and shares > 0 and eq is not None:
                        pps = eq / shares
                        # Floor negative equity to 0 (insolvency / equity wipeout),
                        # consistent with scenario analysis — avoids an all-empty
                        # matrix when the company has negative explicit-period FCF.
                        if pps < 0:
                            pps = 0.0
                        row.append(round(pps, 2) if 0 <= pps <= 1e6 else None)
                    else:
                        row.append(None)
                except Exception:
                    row.append(None)
            matrix.append(row)

        br = min(range(len(waccs)), key=lambda i: abs(waccs[i] - (base_wacc or waccs[len(waccs)//2])))
        bc = min(range(len(tvgs)), key=lambda i: abs(tvgs[i] - (base_tg or tvgs[len(tvgs)//2])))
        return SensitivityMatrix(
            title="WACC vs Terminal Growth — Value per Share ($) (centered on actual base)",
            rows=[round(w, 6) for w in waccs],
            cols=[round(t, 6) for t in tvgs],
            row_label="WACC",
            col_label="Terminal g",
            values=matrix,
            base_row_idx=br,
            base_col_idx=bc,
        )

    def growth_vs_margin(
        self, data: FinancialData, profile: Any
    ) -> SensitivityMatrix:
        blocked = self._blocked_matrix(
            data, "Revenue CAGR vs Op Margin — Value per Share ($)", profile
        )
        if blocked is not None:
            return blocked

        steps = self.steps
        horizon = self._resolve_horizon(profile)
        grs = np.linspace(-0.10, 0.40, steps)
        oms = np.linspace(0.05, 0.40, steps)
        matrix: List[List[Optional[float]]] = []
        base = DCFModel(forecast_horizon=horizon)
        base_res = base.calculate(data, profile)
        if base_res.is_success():
            breakdown = base_res.breakdown or {}
            wacc_value = breakdown.get("wacc")
            tg_value = breakdown.get("terminal_growth")
            if not isinstance(wacc_value, (int, float)) or not isinstance(tg_value, (int, float)):
                raise ValueError("Successful DCF result is missing numeric sensitivity assumptions")
            wacc, tg = float(wacc_value), float(tg_value)
        else:
            wacc = SENSITIVITY_FALLBACK_WACC
            tg = SENSITIVITY_FALLBACK_TERMINAL_GROWTH

        for om in oms:
            row: List[Optional[float]] = []
            for gr in grs:
                try:
                    pps = self._project_value(data, gr, om, wacc, tg, profile, horizon)
                    row.append(round(pps, 2) if pps else None)
                except Exception:
                    row.append(None)
            matrix.append(row)

        return SensitivityMatrix(
            title="Revenue CAGR vs Op Margin — Value per Share ($)",
            rows=[round(o * 100, 1) for o in oms],
            cols=[round(g * 100, 1) for g in grs],
            row_label="Op Margin (%)",
            col_label="Revenue CAGR (%)",
            values=matrix,
            base_row_idx=steps // 2,
            base_col_idx=steps // 2,
        )

    def _project_value(
        self,
        data: FinancialData,
        cagr: float,
        om: float,
        wacc: float,
        tg: float,
        profile: Any = None,
        horizon: Optional[int] = None,
    ) -> Optional[float]:
        from forecasts.fcf_projection import equity_value_per_share

        h = horizon if horizon is not None else self._resolve_horizon(profile)
        return equity_value_per_share(
            data, profile, cagr, om, wacc, tg, h
        )


__all__ = ["SensitivityAnalyzer", "SensitivityMatrix"]
