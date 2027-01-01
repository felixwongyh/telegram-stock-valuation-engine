"""
config.py
Universal Valuation Engine - Global Configuration, Constants, Logging
"""
from __future__ import annotations

import io as _io
import logging
import os
import sys as _sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Dict, Optional as _Opt, Tuple

ROOT_DIR: Path = Path(__file__).parent.resolve()

def _load_env_manually(env_path: Path) -> bool:
    if not env_path.exists():
        return False
    try:
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if value.startswith('"') and value.endswith('"'):
                    value = value[1:-1]
                elif value.startswith("'") and value.endswith("'"):
                    value = value[1:-1]
                os.environ.setdefault(key, value)
        return True
    except Exception:
        return False

_env_loaded = False
try:
    from dotenv import load_dotenv
    env_path = ROOT_DIR / ".env"
    if env_path.exists():
        _env_loaded = load_dotenv(dotenv_path=env_path, override=True)
except Exception:
    _env_loaded = False

if not _env_loaded:
    _env_loaded = _load_env_manually(ROOT_DIR / ".env")

DATA_DIR: Path = ROOT_DIR / "data"
CLASSIFICATION_DIR: Path = ROOT_DIR / "classification"
FORECASTS_DIR: Path = ROOT_DIR / "forecasts"
MODELS_DIR: Path = ROOT_DIR / "models"
ANALYSIS_DIR: Path = ROOT_DIR / "analysis"
SIMULATION_DIR: Path = ROOT_DIR / "simulation"
REPORTING_DIR: Path = ROOT_DIR / "reporting"
TELEGRAM_BOT_DIR: Path = ROOT_DIR / "telegram_bot"
TESTS_DIR: Path = ROOT_DIR / "tests"
LOG_DIR: Path = ROOT_DIR / "logs"

for p in [DATA_DIR, CLASSIFICATION_DIR, FORECASTS_DIR, MODELS_DIR,
           ANALYSIS_DIR, SIMULATION_DIR, REPORTING_DIR, TELEGRAM_BOT_DIR,
           TESTS_DIR, LOG_DIR]:
    p.mkdir(parents=True, exist_ok=True)
    init_file = p / "__init__.py"
    if not init_file.exists() and p != LOG_DIR:
        init_file.touch()


LOG_LEVEL_STR = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_LEVEL = getattr(logging, LOG_LEVEL_STR, logging.INFO)

_log_format = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
_datefmt = "%Y-%m-%d %H:%M:%S"

_log_handlers = []
_stream_handler = logging.StreamHandler()
if _sys.platform == "win32":
    try:
        _stream_handler.setStream(_io.TextIOWrapper(_sys.stderr.buffer, encoding="utf-8", errors="replace"))
    except Exception:
        pass

class _SafeFormatter(logging.Formatter):
    def format(self, record):
        msg = super().format(record)
        try:
            _sys.stderr.buffer.write((msg + "\n").encode("utf-8"))
        except Exception:
            pass
        return msg

_stream_handler.setFormatter(logging.Formatter(_log_format, datefmt=_datefmt))
_log_handlers.append(_stream_handler)

logging.basicConfig(level=LOG_LEVEL, format=_log_format, datefmt=_datefmt, handlers=_log_handlers, force=True)
logger = logging.getLogger("uve")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"uve.{name}")


# -----------------------------
# Telegram Bot
# -----------------------------
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name, "")
    if not raw:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# When False (default), Yahoo failures do NOT silently substitute SYNTHETIC_DATA.
YAHOO_ALLOW_SYNTHETIC_FALLBACK: bool = _env_bool("YAHOO_ALLOW_SYNTHETIC_FALLBACK", False)


# -----------------------------
# Forecast Defaults
# -----------------------------
DEFAULT_FORECAST_HORIZON_YEARS: int = 5


@dataclass
class ForecastHistoryDefaults:
    """Fallback assumptions when annual history is missing or ratios invalid."""

    rev_cagr: float = 0.05
    gross_margin: float = 0.40
    operating_margin: float = 0.15
    da_to_revenue: float = 0.05
    capex_to_revenue: float = 0.05
    marginal_nwc_ratio: float = 0.02


DEFAULT_FORECAST_HISTORY = ForecastHistoryDefaults()


@dataclass
class NwcConfig:
    """Net working capital defaults (marginal ΔNWC / ΔRevenue)."""

    default_marginal_ratio: float = 0.02
    default_level_ratio: float = 0.02
    marginal_clamp_min: float = -0.50
    marginal_clamp_max: float = 0.50
    industry_blend_historical: float = 0.70
    industry_blend_benchmark: float = 0.30
    benchmark_saas: float = -0.05
    benchmark_mature_tech: float = 0.02
    benchmark_reit: float = 0.03
    benchmark_industrial: float = 0.12


DEFAULT_NWC_CONFIG = NwcConfig()


# Used when DCF base run fails inside sensitivity grids (hidden unless documented).
SENSITIVITY_FALLBACK_WACC: float = 0.10
SENSITIVITY_FALLBACK_TERMINAL_GROWTH: float = 0.025

# -----------------------------
# DCF Defaults
# -----------------------------
@dataclass
class DCFConfig:
    risk_free_rate: float = 0.045
    equity_risk_premium: float = 0.055
    default_unlevered_beta: float = 1.1
    default_terminal_growth: float = 0.025
    min_wacc: float = 0.06
    max_wacc: float = 0.25   # raised from 0.20 to allow high-beta growth stocks
    max_terminal_growth: float = 0.045
    tax_rate: float = 0.21


DEFAULT_DCF_CONFIG = DCFConfig()

LONG_TERM_NOMINAL_GDP: float = 0.045  # 2% real + 2.5% inflation (US 10y consensus)


# -----------------------------
# Currency-aware macro anchors (Phase 1 — Valuation Integrity)
# -----------------------------
# A discount rate is only meaningful against the *currency of the cash flows*.
# Injecting a USD 10Y Treasury yield to discount HKD / CNY / MYR cash flows
# breaks the internal consistency CAPM depends on (and with it the
# terminal-growth ↔ inflation coupling). These tables give each currency a
# **static, documented** long-run 10Y sovereign anchor + nominal-GDP growth
# ceiling. They are *fallbacks* used when the live/injected rate's currency does
# not match the company's reporting currency — never a silent substitution:
# WACC records the substitution and flags the mismatch.
CURRENCY_RISK_FREE_RATES: Dict[str, float] = {
    "USD": 0.045,   # US 10Y Treasury
    "HKD": 0.045,   # HK 10Y (USD-pegged; tracks USD closely)
    "CNY": 0.023,   # China 10Y government bond
    "MYR": 0.039,   # Malaysia 10Y MGS
    "EUR": 0.030,   # Germany 10Y Bund (EUR benchmark)
    "GBP": 0.045,   # UK 10Y Gilt
    "JPY": 0.012,   # Japan 10Y JGB
    "SGD": 0.030,   # Singapore 10Y SGS
}

CURRENCY_NOMINAL_GDP: Dict[str, float] = {
    "USD": 0.045,
    "HKD": 0.040,
    "CNY": 0.055,
    "MYR": 0.055,
    "EUR": 0.035,
    "GBP": 0.040,
    "JPY": 0.015,
    "SGD": 0.040,
}

# Default macro anchor when a currency is unknown (fall back to the USD band).
DEFAULT_MACRO_CURRENCY: str = "USD"


# -----------------------------
# Reverse DCF Defaults
# -----------------------------
@dataclass
class ReverseDCFConfig:
    min_implied_cagr: float = -0.10
    max_implied_cagr: float = 0.80
    newton_max_iter: int = 100
    #: Root-finder abscissa tolerance. Was 1e-4, which let a root through whose
    #: *price* residual (1.2e-4 relative) exceeded the acceptance bar: brentq
    #: stops on the x-interval, not on |f(x)|, so a loose xtol is not a residual
    #: guarantee. 1e-10 makes the returned root accurate to ~1e-9 relative.
    newton_tol: float = 1e-10
    #: Largest relative price residual (|projected EV - target EV| / target EV)
    #: that may still be reported as SOLVED. Above this the result degrades to
    #: APPROXIMATE rather than silently claiming a solution (Master Validation
    #: §6.1: "所有超出门槛的结果必须标记，不允许静默通过").
    price_residual_tol: float = 1e-4
    #: Largest projection-vs-reported FCF relative gap that may still be
    #: reported as SOLVED. A larger gap means the solved growth inverts a cash
    #: flow definition that is not comparable to the reported FCF; the result is
    #: demoted rather than disclosed while retaining SOLVED.
    solved_fcf_reconciliation_tol: float = 0.50
    bisection_steps: int = 60
    # ---- Phase 2: constraint-based implied solver (Session #17) ----
    # Search bounds + feasibility constraints for the one-at-a-time implied
    # solves (operating margin / FCF margin / WACC / terminal growth). Every
    # bound is a hard constraint: a solution outside it is reported as
    # NO_SOLUTION_IN_RANGE rather than clamped to the edge.
    implied_margin_lo: float = -1.00
    implied_margin_hi: float = 1.00
    implied_fcf_margin_lo: float = -1.00
    implied_fcf_margin_hi: float = 1.00
    implied_wacc_lo: float = 0.02
    implied_wacc_hi: float = 0.40
    implied_tg_lo: float = -0.02
    implied_tg_hi: float = 0.05
    implied_residual_tol: float = 1e-3
    # Number of interval samples used to *validate* the declared monotonicity of
    # the implied objective before solving (Session #18). Endpoint-only checks
    # cannot prove monotonicity, so the solver samples the interval; a violation
    # is reported as NON_MONOTONIC / MULTIPLE_ROOTS instead of trusting one root.
    implied_monotonic_samples: int = 21
    # ---- Phase 3: NWC sensitivity (Session #49 续 3) ----
    # The marginal ΔNWC ratio is inferred as a residual (NOPAT + D&A − capex −
    # FCF), so it absorbs one-off working-capital swings and is the least
    # reliable projection input. On the 50-ticker benchmark the EV-vs-growth
    # direction flips at a plausible ratio for 13 of 41 tickers (NEE: 14%
    # per-year marginal vs 25% aggregate slope). A direction that is not stable
    # across these candidates must be reported as undetermined rather than
    # asserted as an economic mechanism.
    nwc_sensitivity_ratios: tuple = (-0.10, 0.0, 0.05, 0.10, 0.15, 0.20, 0.30)


DEFAULT_REVERSE_DCF_CONFIG = ReverseDCFConfig()


# ---------------------------------------------------------------------------
# Reverse DCF parameters differentiated by BusinessType
# (min_implied_cagr, max_implied_cagr, terminal_growth_override, horizon_override)
# terminal_growth_override=None means "use the dynamic TG calculator"
# horizon_override=None means "use DEFAULT_FORECAST_HORIZON_YEARS"
# ---------------------------------------------------------------------------
REVERSE_DCF_BY_TYPE: Dict[str, Dict[str, _Opt[float]]] = {
    # ---- High-growth Technology ----
    "SaaS": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.80,
        "terminal_growth": 0.030,
        "horizon": 7,
    },
    "Semiconductor": {
        "min_implied_cagr": -0.10,
        "max_implied_cagr": 0.60,
        "terminal_growth": 0.025,
        "horizon": 5,
    },
    "MatureTech": {
        "min_implied_cagr": -0.08,
        "max_implied_cagr": 0.35,
        "terminal_growth": 0.025,
        "horizon": 5,
    },
    # ---- Consumer ----
    "ConsumerCyclical": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.30,
        "terminal_growth": 0.020,
        "horizon": 5,
    },
    "ConsumerStaples": {
        "min_implied_cagr": -0.03,
        "max_implied_cagr": 0.15,
        "terminal_growth": 0.020,
        "horizon": 7,
    },
    # ---- Financial (Reverse DCF typically disabled, but if forced) ----
    "Bank": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.20,
        "terminal_growth": 0.015,
        "horizon": 7,
    },
    "Insurance": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.20,
        "terminal_growth": 0.015,
        "horizon": 7,
    },
    "FinTech": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.70,
        "terminal_growth": 0.025,
        "horizon": 7,
    },
    "Neobank": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.60,
        "terminal_growth": 0.020,
        "horizon": 7,
    },
    "REIT": {
        "min_implied_cagr": -0.02,
        "max_implied_cagr": 0.12,
        "terminal_growth": 0.020,
        "horizon": 10,
    },
    # ---- Real Economy (slower growth, longer horizons) ----
    "Commodity": {
        "min_implied_cagr": -0.15,
        "max_implied_cagr": 0.25,
        "terminal_growth": 0.015,
        "horizon": 5,
    },
    "Utilities": {
        "min_implied_cagr": -0.02,
        "max_implied_cagr": 0.10,
        "terminal_growth": 0.015,
        "horizon": 10,
    },
    "Energy": {
        "min_implied_cagr": -0.10,
        "max_implied_cagr": 0.25,
        "terminal_growth": 0.010,
        "horizon": 5,
    },
    "Industrial": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.25,
        "terminal_growth": 0.020,
        "horizon": 7,
    },
    "Healthcare": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.35,
        "terminal_growth": 0.020,
        "horizon": 7,
    },
    "Telecom": {
        "min_implied_cagr": -0.03,
        "max_implied_cagr": 0.10,
        "terminal_growth": 0.010,
        "horizon": 10,
    },
    "Media": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.40,
        "terminal_growth": 0.020,
        "horizon": 5,
    },
    "Conglomerate": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.20,
        "terminal_growth": 0.020,
        "horizon": 7,
    },
    # ---- Unknown: use global defaults ----
    "Unknown": {
        "min_implied_cagr": -0.10,
        "max_implied_cagr": 0.80,
        "terminal_growth": None,  # use dynamic
        "horizon": None,  # use default
    },
}


def get_reverse_dcf_config(business_type: str) -> Dict[str, _Opt[float]]:
    """Get reverse DCF parameters for a given business type.

    Returns a dict with keys: min_implied_cagr, max_implied_cagr,
    terminal_growth (may be None for dynamic), horizon (may be None for default).
    """
    return REVERSE_DCF_BY_TYPE.get(business_type, REVERSE_DCF_BY_TYPE["Unknown"])


# Taxonomy-node overrides for the implied-growth search band.
#
# The BusinessType band is too coarse for nodes whose growth economics differ
# from their parent: a merchant IPP grows with contracted capacity additions and
# power prices, not with a regulated rate base, so capping its implied growth at
# the regulated-utility 10% manufactures a "No Solution In Range" verdict that
# says nothing about the price. Mirrors CANONICAL_KEY_WACC_RANGES, which already
# splits util.ipp from the regulated nodes.
REVERSE_DCF_BY_NODE: Dict[str, Dict[str, _Opt[float]]] = {
    "util.ipp": {
        "min_implied_cagr": -0.05,
        "max_implied_cagr": 0.30,
    },
}


def get_reverse_dcf_config_for(
    business_type: str, taxonomy_key: _Opt[str] = None
) -> Dict[str, _Opt[float]]:
    """BusinessType reverse-DCF params with any taxonomy-node override applied.

    Node keys are more specific than BusinessType, so they win where they exist;
    keys the node table omits fall back to the BusinessType value.
    """
    base = dict(get_reverse_dcf_config(business_type))
    override = REVERSE_DCF_BY_NODE.get(taxonomy_key or "")
    if override:
        base.update({k: v for k, v in override.items() if v is not None})
    return base


# ---------------------------------------------------------------------------
# Two-layer growth bands (Session #48)
#
# `min/max_implied_cagr` above are the ECONOMIC PLAUSIBILITY band: the range in
# which a growth rate is defensible for that business type. They are a
# *reporting* judgement, not a solver limit.
#
# The solver, by contrast, must be allowed to search well outside that band —
# otherwise "the price needs 17% growth but our staples band stops at 15%"
# is misreported as "the price cannot be explained", when in fact the market is
# simply pricing a growth rate we consider implausible. That distinction is the
# whole point: a root outside the plausibility band is a finding, not a failure.
#
# Expanding the search range does NOT move an already-converged root: the solve
# is a bracketed Brent root-find, not a fixed-density grid (verified — XOM
# 0.04539→0.04541, MCD 0.22329→0.22330, NVDA 0.19227→0.19226 across a
# −30%…+90% search). So widening the *search* is safe; widening the *economic
# band* would not be, and is deliberately not done here.
REVERSE_DCF_SEARCH_LO: float = -0.50
REVERSE_DCF_SEARCH_HI: float = 1.50

# Growth beyond the plausibility band but inside this multiple of it is reported
# as "outside base band"; beyond that it is "extreme".
REVERSE_DCF_EXTREME_MULTIPLE: float = 2.0


def reverse_dcf_search_bounds(
    plaus_lo: float, plaus_hi: float
) -> Tuple[float, float]:
    """Search bounds for the root finder, always a superset of the band.

    Never narrower than the plausibility band (a node override could in
    principle sit outside the global search window), never so wide that the
    projection overflows. The returned interval is what the solver may explore;
    the plausibility band is applied afterwards to *label* the root.
    """
    lo = min(float(REVERSE_DCF_SEARCH_LO), float(plaus_lo))
    hi = max(float(REVERSE_DCF_SEARCH_HI), float(plaus_hi))
    return lo, hi


class GrowthBandVerdict(str, Enum):
    """How an implied growth rate relates to the economic plausibility band.

    Distinguishes "we solved it" from "we solved it and we don't believe it",
    which the old binary solved/no-solution reporting conflated.
    """

    WITHIN_BASE_BAND = "SOLVED_WITHIN_BASE_BAND"
    OUTSIDE_BASE_BAND = "SOLVED_OUTSIDE_BASE_BAND"
    EXTREME_GROWTH = "SOLVED_EXTREME_GROWTH"
    NO_ROOT_IN_EXPANDED_RANGE = "NO_ROOT_IN_EXPANDED_RANGE"
    DATA_QUALITY_WARNING = "DATA_QUALITY_WARNING"
    #: The base FCF is negative *and* no valid root exists. Distinct from
    #: DATA_QUALITY_WARNING (which still reports a number the reader could
    #: misinterpret as growth) and from NO_ROOT_IN_EXPANDED_RANGE (which implies
    #: a healthy cash-flow base that simply cannot reach the price). Here the
    #: reverse-DCF premise itself fails: you cannot invert a perpetuity on a
    #: negative cash flow. Reporting "growth above the search ceiling" would be
    #: a category error, so this gets its own verdict.
    NEGATIVE_BASE_FCF_NO_VALID_ROOT = "NEGATIVE_BASE_FCF_NO_VALID_ROOT"


def classify_growth_band(
    implied_cagr: _Opt[float],
    plaus_lo: float,
    plaus_hi: float,
) -> GrowthBandVerdict:
    """Label an implied growth rate against the plausibility band."""
    if implied_cagr is None:
        return GrowthBandVerdict.NO_ROOT_IN_EXPANDED_RANGE
    g = float(implied_cagr)
    if plaus_lo <= g <= plaus_hi:
        return GrowthBandVerdict.WITHIN_BASE_BAND
    # How far outside, expressed as a multiple of the band's own width so the
    # label means the same thing for a 10% utilities band and a 60% SaaS band.
    width = max(float(plaus_hi) - float(plaus_lo), 0.01)
    distance = (plaus_lo - g) if g < plaus_lo else (g - plaus_hi)
    if distance <= width * (REVERSE_DCF_EXTREME_MULTIPLE - 1.0):
        return GrowthBandVerdict.OUTSIDE_BASE_BAND
    return GrowthBandVerdict.EXTREME_GROWTH


def resolve_forecast_horizon(business_type: _Opt[str]) -> int:
    """Single source of truth for the explicit-forecast horizon (years).

    Every FCF-based consumer (DCF, Reverse DCF, Scenario, Sensitivity, Monte
    Carlo, Expectation) MUST resolve its projection window through this
    function so that (a) all models share one horizon per business type and
    (b) the horizon is *derived from the current profile* rather than read from
    a possibly-mutated shared model instance.

    Before Session #16 ``ReverseDCFModel.calculate`` did ``self.horizon = ...``
    on a singleton held in ``NAME_TO_MODEL``; an "Unknown" ticker then silently
    inherited the previous ticker's horizon (state pollution).
    """
    key = business_type if business_type is not None else "Unknown"
    cfg = REVERSE_DCF_BY_TYPE.get(key, REVERSE_DCF_BY_TYPE["Unknown"])
    h = cfg.get("horizon")
    return int(h) if h is not None else DEFAULT_FORECAST_HORIZON_YEARS


# -----------------------------
# Scenario Defaults
# -----------------------------
@dataclass
class ScenarioConfig:
    bear_revenue_mult: float = 0.7
    bear_margin_mult: float = 0.7
    bear_wacc_add: float = 0.02
    bear_tv_add: float = -0.01
    base_revenue_mult: float = 1.0
    base_margin_mult: float = 1.0
    bull_revenue_mult: float = 1.15
    bull_margin_mult: float = 1.1
    bull_wacc_add: float = -0.005
    bull_tv_add: float = 0.01


DEFAULT_SCENARIO_CONFIG = ScenarioConfig()


# -----------------------------
# Sensitivity Defaults
# -----------------------------
SENSITIVITY_DEFAULT_STEPS: int = 7
SENSITIVITY_WACC_MIN: float = 0.07
SENSITIVITY_WACC_MAX: float = 0.13
SENSITIVITY_TVG_MIN: float = 0.015
SENSITIVITY_TVG_MAX: float = 0.040


# -----------------------------
# Monte Carlo Defaults
# -----------------------------
@dataclass
class MonteCarloConfig:
    n_simulations: int = 2000
    random_seed: int = 42
    wacc_std: float = 0.015
    tg_std: float = 0.008
    # wacc_mean / tg_mean: taken from WaccCalculator + TerminalGrowthCalculator per ticker.
    #
    # ---- Configurable business bounds (Phase 2) ---------------------------
    # These are the *feasible windows* a perturbed driver may occupy. They are
    # business bounds, NOT an opinion on the central tendency: a loss-making,
    # cash-burning company keeps a negative operating-margin mean so the model
    # can honestly represent distress. The previous hard-coded `max(0.02, ...)`
    # floor on the margin mean silently turned every loss-maker into a
    # profitable one — that artificial floor has been removed.
    revenue_cagr_lower: float = -0.20
    revenue_cagr_upper: float = 0.60
    op_margin_lower: float = -0.50
    op_margin_upper: float = 0.70
    wacc_lower: float = 0.05
    wacc_upper: float = 0.25
    tg_lower: float = 0.0
    tg_upper: float = 0.05
    # Default simulation mode: "base_case" perturbs the deterministic DCF's own
    # base-case assumptions (so the distribution reconciles with the DCF anchor);
    # "historical" perturbs the raw historical statistics instead.
    mode: str = "base_case"


DEFAULT_MC_CONFIG = MonteCarloConfig()


# -----------------------------
# Enums
# -----------------------------
class BusinessType(str, Enum):
    # --- Technology ---
    MATURE_TECH = "MatureTech"
    SAAS = "SaaS"
    SEMICONDUCTOR = "Semiconductor"
    # --- Consumer ---
    CONSUMER_CYCLICAL = "ConsumerCyclical"
    CONSUMER_STAPLES = "ConsumerStaples"       # Food, Beverage, Tobacco, Household, Grocery
    # --- Financial ---
    REIT = "REIT"
    BANK = "Bank"
    INSURANCE = "Insurance"
    FINTECH = "FinTech"
    NEOBANK = "Neobank"
    # --- Real Economy ---
    COMMODITY = "Commodity"                     # Mining, Oil&Gas, Metals, Chemicals, Materials
    UTILITIES = "Utilities"                     # Electric, Water, Gas utilities (regulated)
    ENERGY = "Energy"                            # Oil&Gas E&P, Midstream, Pipeline, Refining
    INDUSTRIAL = "Industrial"                    # Aerospace, Defense, Construction, Machinery, Logistics
    HEALTHCARE = "Healthcare"                    # Pharma, Biotech, Medical Devices, Hospitals
    TELECOM = "Telecom"                          # Telecom, Wireless, Cable, Communications
    MEDIA = "Media"                              # Entertainment, Streaming, Publishing, Gaming
    CONGLOMERATE = "Conglomerate"
    UNKNOWN = "Unknown"


class FinancialBusinessModel(str, Enum):
    """What a financial company *does*, as distinct from its sector label.

    This is deliberately a separate axis from :class:`BusinessType`. A provider
    sector of "Financial Services" says nothing about whether the balance sheet
    funds a loan book, and valuation routing must key on this axis rather than
    on the label (Visa and JPMorgan share the same GICS sector but are opposite
    businesses).
    """

    BANK = "Bank"
    """Deposit-funded lending / underwriting. Bank DDM/RIM apply."""

    PAYMENT_NETWORK = "PaymentNetwork"
    """Fee-based toll booth (V, MA). Revenue is volume-linked fees; the balance
    sheet is not a loan book, so FCFF-style models remain meaningful."""

    FINTECH_LENDER = "FintechLender"
    """Loan book + funding + credit risk (SOFI, AXP, COF). Needs its own
    applicability judgement; never auto-routed to Bank RIM on the label alone,
    and not pushed into FCFF either -- funding cost is core to its economics,
    so FCFF applicability must be proven, not assumed."""

    ASSET_MANAGER = "AssetManager"
    """Fee-on-AUM manager (BLK, BX, TROW). Assets are held for clients, not on
    its own balance sheet as a loan book. Bank RIM does not apply."""

    BROKER_DEALER = "BrokerDealer"
    """Client facilitation, margin lending and trading inventory (SCHW, MS, IBKR).
    May carry a bank subsidiary, so the judgement must follow the observed
    business mix rather than the corporate label. Not auto-routed to Bank RIM."""

    EXCHANGE = "Exchange"
    """Market operator earning transaction/listing/data fees (CME, ICE, NDAQ).
    Not a loan book. Not auto-routed to Bank RIM."""

    INSURANCE = "Insurance"
    """Underwriting (P&C, life, reinsurance). Float is not deposits. Bank RIM
    does not apply."""

    FINANCIAL_CONGLOMERATE = "FinancialConglomerate"
    """A holding company whose subsidiaries span several financial businesses at
    once -- banking, payments, lending, brokerage (NU).

    Deliberately a *top-level* classification only: the sub-businesses coexist
    and are recorded on ``financial_subsegments``. A conglomerate is not a bank
    just because one subsidiary holds a bank charter; group-level Bank RIM has
    to be validated against the consolidated parent's own balance sheet and
    equity, so it starts as PENDING_VALIDATION and grants no bank models."""

    OTHER_FINANCIAL = "OtherFinancial"
    """Financial business whose structure could not be established from the
    available evidence. Explicitly *not* a licence to fall back to Bank RIM."""

    NOT_FINANCIAL = "NotFinancial"
    """Non-financial company."""


class GroupBankRimEligibility(str, Enum):
    """Whether group-level Bank RIM may be used for a conglomerate's parent.

    Produced by the routing layer from the classification verdict -- never
    supplied *to* the classifier. A bank charter inside a subsidiary is not
    enough: Bank RIM values the consolidated parent's equity, so eligibility
    requires the parent's consolidated balance sheet, equity and regulatory
    capital to be validated. Until then the answer is PENDING_VALIDATION and no
    bank models are granted.

    The routing layer asserts this stays consistent with ``applicable_models``:
    ELIGIBLE iff "Bank RIM" is applicable, INELIGIBLE iff it is excluded, and
    PENDING_VALIDATION iff it is excluded *for want of evidence* rather than
    because the business model rules it out.
    """

    ELIGIBLE = "ELIGIBLE"
    """Validated: consolidated parent supports Bank RIM."""

    INELIGIBLE = "INELIGIBLE"
    """Business model rules Bank RIM out (payment network, exchange, ...)."""

    PENDING_VALIDATION = "PENDING_VALIDATION"
    """Structure permits it but the evidence has not been assembled yet."""


class ModelName(str, Enum):
    DCF = "DCF"
    REVERSE_DCF = "ReverseDCF"
    PE = "P/E"
    EV_EBITDA = "EV/EBITDA"
    EV_SALES = "EV/Sales"
    PB = "P/B"
    FCF_YIELD = "FCF Yield"
    HISTORICAL_MULTIPLES = "Historical Multiples"
    SOTP = "SOTP"
    REIT_NAV = "REIT NAV"
    REPLACEMENT_NAV = "Replacement NAV"
    UNIT_ECON_SALES = "EV/Sales (Unit Econ)"
    BANK_DDM = "Bank DDM"
    BANK_RIM = "Bank RIM"


class SolverStatus(str, Enum):
    SOLVED = "Solved"
    APPROXIMATE = "Approximate"
    NO_SOLUTION_IN_RANGE = "No Solution In Range"
    INSUFFICIENT_DATA = "Insufficient Data"
    INFEASIBLE = "Infeasible Assumptions"
    # The share-count basis cannot be shown to match the quoted price (or is
    # known to differ): a per-share figure is withheld. This is a *data-identity*
    # block, not a math result — the solver may well have converged. Kept
    # separate from INFEASIBLE so no consumer can report it as "no root in
    # range" (benchmark), "constraint interval empty" (dashboard) or a fetch
    # failure (INSUFFICIENT_DATA).
    SHARE_BASIS_UNVERIFIED = "Share Basis Unverified"
    # The market snapshot cannot support a per-share figure: the quote is dated
    # after the valuation cutoff (look-ahead), is older than the freshness window
    # (stale), or the share count's effective date is after the cutoff (future
    # shares). A *data-identity* block on the price basis, distinct from
    # SHARE_BASIS_UNVERIFIED (share class/unit) so a consumer never reports a
    # temporal defect as a class mismatch or vice versa. (T18-A05)
    PRICE_BASIS_UNVERIFIED = "Price Basis Unverified"
    # The model is not applicable to this business (routing said so, or the
    # business identity is too weak to establish applicability). A *data/
    # eligibility* verdict, not a math result: the solver was never entitled to
    # run, so nothing about its convergence is being reported. Kept separate
    # from INSUFFICIENT_DATA (an input was missing) and from INFEASIBLE (the
    # maths found the assumptions contradictory).
    MODEL_INELIGIBLE = "Model Not Applicable (Eligibility)"
    # Business identity could not be established well enough to route at all
    # (e.g. provider omitted both sector and industry, or two candidates tied and
    # no independent evidence resolved it). Distinct from MODEL_INELIGIBLE: here
    # no model set was ever authorized, rather than a specific model being
    # refused by an established route.
    CLASSIFICATION_UNVERIFIED = "Business Identity Unverified"
    # ---- Phase 2 diagnostics (Session #18): constraint-based implied solver ----
    NON_MONOTONIC = "Non-Monotonic Objective"
    MULTIPLE_ROOTS = "Multiple Roots In Range"
    FLAT_OBJECTIVE = "Flat Objective (No Sensitivity)"
    # Inputs were finite but the projection overflowed to inf/nan, so no
    # economically meaningful EV exists to invert. Distinct from
    # NO_SOLUTION_IN_RANGE (the maths ran fine and found no root) and from
    # INSUFFICIENT_DATA (an input was missing): this is a numerical-domain
    # failure and must never be reported as a solved or unsolved valuation.
    # Retained for backward compatibility; genuine non-finite projections now
    # emit NON_FINITE_PROJECTION below, and evidence/digest mismatches emit
    # EVIDENCE_MISMATCH — neither should be labelled "Non-Finite Projection".
    DATA_QUALITY_ERROR = "Data Quality Error (Non-Finite Projection)"
    # The bound evidence context no longer matches the data the model is about to
    # value: the valuation-input digest, an attested value, the provenance
    # digest, the attestation, or a bound input changed. This is an
    # *evidence-integrity* failure, not a non-finite projection and not a math
    # result. (T39 A-2; label neutralised in T41 RA-3 so it also covers an
    # invalid/missing attestation and a source-identity mismatch, where nothing
    # "changed". The specific sub-reason is surfaced as
    # ``breakdown["evidence_mismatch_kind"]``.)
    EVIDENCE_MISMATCH = "Evidence Mismatch (Digest/Attestation/Identity)"
    #: The EV→equity bridge consumes ``total_debt`` and ``cash_and_equivalents``,
    #: but they are not backed by independently reconciled SEC balance-sheet
    #: facts (missing, unreconciled, or only digest-bound). Debt/cash are
    #: integrity-bound but not source-qualified, so a consistently-wrong
    #: provider value would shift the implied CAGR. Fail closed: never a SOLVED
    #: result until genuine source evidence exists. (T41 RA-1)
    DEBT_CASH_SOURCE_UNVERIFIED = (
        "Debt/Cash Source Unverified (No Reconciled SEC Balance Sheet)"
    )
    #: The inputs are finite, but their financial definitions do not reconcile:
    #: the projection's FCF caliber differs materially from the reported FCF, or
    #: the base FCF cannot support a growth interpretation. A mathematical root
    #: exists, but it is not a defensible SOLVED result.
    DATA_INCONSISTENT = "Data Inconsistent (FCF Caliber)"
    # ---- T37 R-3: split the conflated refusal taxonomy --------------------
    # The refusal behaviour is unchanged; these make the *cause* explicit so a
    # legitimate capex/investment cycle or an SBC caliber difference is not
    # reported as corrupted data. Every one of these is a non-SOLVED refusal.
    #
    #: Projection FCF and reported FCF do not reconcile (caliber / SBC / capex
    #: intensity), so an implied growth solved on it is not a defensible result.
    FCF_RECONCILIATION_UNCERTAINTY = (
        "FCF Reconciliation Uncertainty (Projection vs Reported)"
    )
    #: Base FCF is negative because of a legitimate investment/capex cycle (e.g.
    #: utility build-out). A real economic state, not corrupted data.
    NEGATIVE_BASE_FCF_CAPEX_CYCLE = "Negative Base FCF (CapEx/Investment Cycle)"
    #: A material historical input is missing, unsupported or not reconciled to
    #: an SEC fact (e.g. missing/underivable D&A, or an annual driver that does
    #: not reconcile to its 10-K fact), so the projection rests on unverified
    #: history. Not a solve.
    HISTORICAL_INPUT_UNVERIFIED = "Historical Input Unverified (Unreconciled or Missing)"
    #: The projection overflowed to inf/nan. A numerical-domain failure, distinct
    #: from a missing input or a genuine no-root.
    NON_FINITE_PROJECTION = "Non-Finite Projection (Numerical Domain)"
    #: The financial statements and the market quote do not describe the same
    #: company instant: the newest financial period is older than the allowed
    #: reporting lag (delinquent filer, dead cache, or an annual fallback
    #: masquerading as TTM), or the share count the solve consumes is not the
    #: count the market capitalisation is built from. A root may exist, but it
    #: answers a question about a different company, so this is a refusal rather
    #: than an approximate solve. (T357)
    DATA_AUTHENTICITY_UNVERIFIED = (
        "Data Authenticity Unverified (Financials, Share Caliber, Net Debt or TTM Construction)"
    )


class RiskSeverity(str, Enum):
    NONE = "None"
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"


class RiskType(str, Enum):
    GROWTH = "Growth Risk"
    MARGIN = "Margin Risk"
    WACC = "WACC Risk"
    TERMINAL_VALUE = "Terminal Value Risk"
    LEVERAGE = "Leverage Risk"
    CONCENTRATION = "Business Concentration Risk"
    COMPETITIVE = "Competitive Risk"
    DATA_QUALITY = "Data Quality Risk"
    FORECAST = "Forecast Risk"


class ScenarioType(str, Enum):
    BEAR = "Bear"
    BASE = "Base"
    BULL = "Bull"


class DataSource(str, Enum):
    YAHOO_FINANCE = "Yahoo Finance (Real)"
    SYNTHETIC = "Synthetic Demo Data"
    USER_PROVIDED = "User Provided"
    UNKNOWN = "Unknown"


# -----------------------------
# Risk Thresholds (可解释规则)
# -----------------------------
RISK_THRESHOLDS: Dict[RiskType, Dict] = {
    RiskType.LEVERAGE: {
        "de_ratio_medium": 2.0,
        "de_ratio_high": 4.0,
        "int_cov_medium": 3.0,
        "int_cov_high": 1.5,
    },
    RiskType.TERMINAL_VALUE: {
        "tv_pct_medium": 0.65,
        "tv_pct_high": 0.80,
    },
    RiskType.GROWTH: {
        # Growth Risk measures *downside* revenue dispersion: how far, and how
        # often, revenue contracts year over year (semi-deviation of negative
        # growth w.r.t. zero). Total dispersion σ and CV = σ/|μ| both misfire:
        #   * CV explodes as the trend μ → 0 (a regulated utility SO:
        #     μ≈0.9%, σ≈10.5pp → CV≈11.9 reads "High" purely from the tiny
        #     denominator);
        #   * σ counts upward dispersion — a monotone acquisition ramp
        #     (PLD: 6.0→8.0→8.2→8.8bn, VICI: 2.6→3.6→3.8→4.0bn) is *growth*,
        #     not risk, yet σ≈14–16pp flagged it "High" (Session #33).
        # Downside deviation keeps the economically meaningful part and drops
        # both artifacts.
        "growth_dd_medium": 0.05,
        "growth_dd_high": 0.10,
    },
    RiskType.MARGIN: {
        "margin_vol_medium": 0.50,  # std / mean
        "margin_vol_high": 1.0,
        "negative_fcf_years": 2,
    },
    RiskType.DATA_QUALITY: {
        "score_medium": 70,
        "score_high": 50,
    },
    RiskType.FORECAST: {
        "horizon_gt": 10,
        # FCF-yield reference level — a *generic* anchor for a mature
        # cash-generative business. It is NOT an all-industry risk standard:
        # an asset-light compounder and a capital-heavy utility legitimately
        # sit at different yields. Only a *shortfall* below it is a valuation
        # observation; a yield ABOVE it is never risk (P0-4).
        "fcf_yield_reference": 0.04,
        # Gap magnitude = |yield − reference| / reference. Used to decide
        # whether a shortfall is material enough to surface at all.
        "positive_fcf_gap_medium": 0.10,
        "positive_fcf_gap_high": 0.25,
        # Cumulative FCF decline (latest vs oldest of the window) that marks a
        # deteriorating cash-flow trend, and the consecutive-decline count that
        # confirms persistence (P0-4).
        "fcf_decline_medium": 0.30,
        "fcf_decline_high": 0.60,
        "fcf_decline_consecutive": 2,
    },
}

# ---------------------------------------------------------------------------
# Per-share denominator comparability (P0-3)
#
# Models divide equity value by *different* share counts (forecast/TTM shares,
# market shares, EPS/BVPS denominators). A consensus median computed over mixed
# denominators compares different units. When a model's denominator deviates
# from the reference (market_cap ÷ price) by more than this relative tolerance,
# its per-share value is NOT comparable and must stay out of the consensus.
# EV / Equity Value remain available as a denominator-independent cross-check.
SHARE_COUNT_COMPARABLE_TOL: float = 0.10


# -----------------------------
# Telegram / Reporting
# -----------------------------
TELEGRAM_MAX_MESSAGE_LENGTH: int = 4000

REPORT_SECTION_TITLES: Dict[str, str] = {
    "provenance": "⚠️ 数据溯源",
    "business": "🏢 业务",
    "market": "📊 市场",
    "share_basis": "🧾 股数口径核查（Share Basis Gate）",
    "valuation": "💰 基本面估值",
    "scenarios": "🎭 折现率情景（Discount Rate Scenarios）",
    "operating_scenarios": "🏭 经营性情景（Operating Scenarios）",
    # ---- P0-3: Scenario description must match the actual variable ----
    "coe_sensitivity": "📉 Cost of Equity Sensitivity（权益成本敏感性）",
    "op_sensitivity": "⚙️ Operating Performance Sensitivity（经营绩效敏感性）",
    "combined_scenario": "🔀 Combined Scenario（联合情景）",
    "implied": "🔮 市场隐含预期",
    "gap": "📉 预期差距",
    "sensitivity": "🔥 敏感性",
    "models": "🤝 模型比较",
    "risk": "⚠️ 风险分析",
    "ml_prob": "🧠 ML 概率分布",
    "data": "🔍 数据质量与局限",
}


__all__ = [
    "ROOT_DIR", "DATA_DIR", "CLASSIFICATION_DIR", "FORECASTS_DIR",
    "MODELS_DIR", "ANALYSIS_DIR", "SIMULATION_DIR", "REPORTING_DIR",
    "TELEGRAM_BOT_DIR", "TESTS_DIR", "LOG_DIR",
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "YAHOO_ALLOW_SYNTHETIC_FALLBACK",
    "get_logger",
    "DEFAULT_FORECAST_HORIZON_YEARS",
    "ForecastHistoryDefaults", "DEFAULT_FORECAST_HISTORY",
    "NwcConfig", "DEFAULT_NWC_CONFIG",
    "SENSITIVITY_FALLBACK_WACC", "SENSITIVITY_FALLBACK_TERMINAL_GROWTH",
    "DCFConfig", "DEFAULT_DCF_CONFIG",
    "ReverseDCFConfig", "DEFAULT_REVERSE_DCF_CONFIG", "resolve_forecast_horizon",
    "ScenarioConfig", "DEFAULT_SCENARIO_CONFIG",
    "SENSITIVITY_DEFAULT_STEPS", "SENSITIVITY_WACC_MIN", "SENSITIVITY_WACC_MAX",
    "SENSITIVITY_TVG_MIN", "SENSITIVITY_TVG_MAX", "LONG_TERM_NOMINAL_GDP",
    "CURRENCY_RISK_FREE_RATES", "CURRENCY_NOMINAL_GDP", "DEFAULT_MACRO_CURRENCY",
    "MonteCarloConfig", "DEFAULT_MC_CONFIG",
    "BusinessType", "ModelName", "SolverStatus", "RiskSeverity", "RiskType",
    "ScenarioType", "DataSource",
    "RISK_THRESHOLDS",
    "SHARE_COUNT_COMPARABLE_TOL",
    "TELEGRAM_MAX_MESSAGE_LENGTH", "REPORT_SECTION_TITLES",
    "REVERSE_DCF_BY_TYPE", "get_reverse_dcf_config",
    "REVERSE_DCF_BY_NODE", "get_reverse_dcf_config_for",
]
