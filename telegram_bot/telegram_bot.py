"""
telegram_bot/telegram_bot.py - Telegram Bot Integration
Commands: /start, /val <ticker>, /help, /about
"""
from __future__ import annotations

import copy
import math

import asyncio
from typing import Any, Optional

from config import (
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_MAX_MESSAGE_LENGTH,
    YAHOO_ALLOW_SYNTHETIC_FALLBACK,
    DataSource,
    get_logger,
)
from data.errors import YahooFinanceUnavailableError

log = get_logger("telegram_bot")


class ValuationPipeline:
    """Runs the full end-to-end valuation for a given ticker and produces a text report."""

    # Instrument types that have no operating cash flows to discount. Keyed by
    # Yahoo's ``instrumentType`` plus a few synonyms seen across providers.
    _NON_COMPANY_INSTRUMENTS = {
        "ETF": "ETF / 交易所交易基金",
        "MUTUALFUND": "共同基金",
        "MONEYMARKET": "货币市场基金",
        "CRYPTOCURRENCY": "加密货币",
        "INDEX": "市场指数",
        "FUTURE": "期货合约",
        "CURRENCY": "外汇",
    }

    @staticmethod
    def _non_company_reason(data: Any) -> Optional[str]:
        """Return why ``data`` is not an operating business, or ``None``.

        Detection is deliberately conservative: the provider's own
        ``instrumentType`` wins, with symbol-shape fallbacks (``^`` = index,
        ``XXX-USD`` = crypto pair) so a cache hit that predates the field — or a
        provider that omits it — still routes correctly. Absence of revenue is
        NOT a signal: a pre-revenue operating company is still a company.
        """
        itype = (getattr(getattr(data, "market", None), "instrument_type", None) or "").upper()
        if itype in ValuationPipeline._NON_COMPANY_INSTRUMENTS:
            return ValuationPipeline._NON_COMPANY_INSTRUMENTS[itype]
        ticker = str(getattr(data, "ticker", "") or "").upper()
        if ticker.startswith("^"):
            return ValuationPipeline._NON_COMPANY_INSTRUMENTS["INDEX"]
        if ticker.endswith(("-USD", "-USDT", "-USDC", "=F", "=X")):
            kind = "FUTURE" if ticker.endswith("=F") else (
                "CURRENCY" if ticker.endswith("=X") else "CRYPTOCURRENCY"
            )
            return ValuationPipeline._NON_COMPANY_INSTRUMENTS[kind]
        return None

    @staticmethod
    def _non_company_report(data: Any, reason: str) -> str:
        mkt = getattr(data, "market", None)
        name = (getattr(mkt, "company_name", None) or "") if mkt else ""
        price = getattr(mkt, "current_price", None) if mkt else None
        currency = (getattr(mkt, "currency", None) or "USD") if mkt else "USD"
        div_yield = getattr(mkt, "dividend_yield", None) if mkt else None
        itype = (getattr(mkt, "instrument_type", None) or "") if mkt else ""

        lines = [
            f"📊 **估值引擎 — {data.ticker}** — {name}",
            f"生成时间：{data.fetched_at.strftime('%Y-%m-%d %H:%M UTC')}",
            f"**数据来源:** {data.source.value if hasattr(data.source, 'value') else data.source}",
            "",
            f"ℹ️ **{data.ticker} 不是经营性企业（{reason}），本引擎不适用。**",
            "",
            "本引擎用 DCF / 反向 DCF / 倍数模型，从**企业自身现金流**推导内在价值。"
            f"该标的类型（{itype or reason}）没有营业收入、营业利润率与再投资，"
            "因此这些模型在数学上无定义 —— 这不是数据缺失，而是模型前提不成立。",
            "",
            "**当前可得信息：**",
        ]
        # ``is not None`` does not exclude NaN, which would print "nan" to the
        # user as if it were a quote (Session #52).
        if price is not None and math.isfinite(price):
            lines.append(f"• 最新价格：{price:,.2f} {currency}")
        if div_yield is not None and math.isfinite(div_yield) and div_yield > 0:
            lines.append(f"• 股息率：{div_yield:.2%}")
        if itype:
            lines.append(f"• 标的类型（数据源）：{itype}")

        lines += [
            "",
            "**可替代的评估思路：**",
            "• ETF / 基金：看跟踪指数估值（成分股 PE/PB）、费率、跟踪误差、折溢价",
            "• 指数：看成分股加权 PE/PB、股息率、盈利增速",
            "• 加密货币：无现金流，估值依赖网络效应 / 存量-流量 / 采用率等非 DCF 框架",
            "",
            "_未生成 DCF 估值报告 —— 对一个非企业标的强行套用现金流模型只会产出误导性数字。_",
        ]
        return "\n".join(lines)

    @staticmethod
    def _sec_evidence_refusal_report(
        ticker: str, *, code: str, detail: str
    ) -> str:
        return "\n".join([
            f"⛔ **SEC EVIDENCE REFUSAL (SEC 证据强制校验拒绝) — {ticker}**",
            "",
            "**未生成估值报告；未返回任何每股估值。**",
            "",
            f"• 原因代码：`{code}`",
            f"• 诊断：{detail}",
            "",
            "这是 **SEC 证据拒绝**，不是普通的「财务数据不足」。",
            "生产模式默认要求 SEC 证据；不会回退到旧版（legacy）数值路径。",
            "",
            "信任限制：process_local_attestation=N/A（本次拒绝，未建立进程内证据绑定）；"
            "sec_origin_authenticated=False；companyfacts_authenticated=False。",
            "本系统不把 SEC-origin 或 Company Facts 认证声称为已完成。",
        ])

    @staticmethod
    def _same_number(a: Any, b: Any, *, rel_tol: float = 1e-9) -> bool:
        if a is None or b is None:
            return False
        try:
            af = float(a)
            bf = float(b)
        except (TypeError, ValueError):
            return False
        if not (math.isfinite(af) and math.isfinite(bf)):
            return False
        return abs(af - bf) <= rel_tol * max(1.0, abs(af), abs(bf))

    @staticmethod
    def _normalise_identity_label(value: Any) -> str:
        return "".join(ch for ch in str(value or "").casefold() if ch.isalnum())

    @staticmethod
    def _result_identity_state(name: Any, result: Any) -> str:
        """Classify a router entry without trusting the dictionary key alone."""
        from config import ModelName

        try:
            identity = getattr(result, "_identity", None)
            trusted = bool(getattr(identity, "is_trusted", False))
            canonical = str(getattr(identity, "canonical", "") or "")
        except Exception:  # noqa: BLE001 - an unreadable identity is untrusted
            trusted, canonical = False, ""
        try:
            model_name = getattr(result, "model_name", "")
        except Exception:  # noqa: BLE001
            model_name = ""

        rd_label = ValuationPipeline._normalise_identity_label(
            ModelName.REVERSE_DCF.value
        )
        key_label = ValuationPipeline._normalise_identity_label(name)
        name_label = ValuationPipeline._normalise_identity_label(model_name)
        key_claims = key_label == rd_label or key_label.startswith(rd_label)
        name_claims = name_label == rd_label or name_label.startswith(rd_label)

        if trusted and canonical == ModelName.REVERSE_DCF.value:
            return "reverse_dcf"
        if key_claims or name_claims:
            return "ambiguous"
        if not trusted:
            known = {m.value for m in ModelName}
            if str(name) not in known:
                return "ambiguous"
        return "other"

    @staticmethod
    def _collect_reverse_dcf_result(
        model_results: Any,
    ) -> tuple[Any, str, str]:
        """Return exactly one canonical, trusted Reverse DCF result or refuse."""
        if type(model_results) is not dict:
            return None, "SEC_RESULT_MAP_INVALID", "model results are not an exact dict"
        reverse = []
        for name, result in model_results.items():
            state = ValuationPipeline._result_identity_state(name, result)
            if state == "ambiguous":
                # A canonical-key entry may still be a forged/unauthorized
                # ReverseDCF. Let the verifier apply its gate/input checks and
                # then reject the missing trusted identity. An alias cannot be
                # verified and is refused here.
                if str(name) == "ReverseDCF":
                    reverse.append((str(name), result))
                    continue
                return None, "SEC_RESULT_IDENTITY_AMBIGUOUS", (
                    f"ambiguous Reverse DCF identity at model key {name!r}"
                )
            if state == "reverse_dcf":
                reverse.append((str(name), result))
        if len(reverse) > 1:
            return None, "SEC_REVERSE_DCF_DUPLICATE", (
                "multiple Reverse DCF results: " + ", ".join(n for n, _ in reverse)
            )
        if not reverse:
            return None, "", ""
        name, result = reverse[0]
        if name != "ReverseDCF":
            return None, "SEC_REVERSE_DCF_ALIAS", (
                f"Reverse DCF result is under non-canonical key {name!r}"
            )
        return result, "", ""

    @staticmethod
    def _snapshot_model_results(model_results: Any) -> Any:
        """Copy results without losing the trusted model identity token.

        ``copy.deepcopy(ValuationResult)`` deliberately creates a new unissued
        identity, so the verifier would no longer be able to prove that the
        canonical entry was produced by ReverseDCF. ``copy.copy`` uses the
        model's own clone contract: it shares the immutable identity token but
        deep-copies the mutable payload containers. That is the snapshot the
        report boundary needs.
        """
        if type(model_results) is not dict:
            return None
        from models.base import ValuationResult

        out = {}
        for name, result in model_results.items():
            if type(result) is ValuationResult:
                out[name] = copy.copy(result)
            else:
                out[name] = copy.deepcopy(result)
        return out

    @staticmethod
    def _stable_state(value: Any, depth: int = 0) -> Any:
        """Canonical, deepcopy-comparable state for requirement evidence.

        Object ids are deliberately excluded except for callables, where the
        function object is the acquisition source and is shared (not cloned) by
        a deep copy.  Dataclasses, enums, dates, containers and ordinary
        ``__dict__`` objects are represented by value so a legitimate deepcopy
        has the same state as the original.
        """
        import dataclasses
        from datetime import date, datetime
        from enum import Enum

        if depth > 12:
            return ("depth-limit",)
        if value is None:
            return ("none",)
        if isinstance(value, Enum):
            return ("enum", type(value).__module__, type(value).__qualname__,
                    str(value.value))
        if isinstance(value, bool):
            return ("bool", value)
        if isinstance(value, int):
            return ("int", value)
        if isinstance(value, float):
            return ("float", repr(value))
        if isinstance(value, str):
            return ("str", value)
        if isinstance(value, bytes):
            return ("bytes", value.hex())
        if isinstance(value, (datetime, date)):
            return ("date", type(value).__name__, value.isoformat())
        if isinstance(value, dict):
            items = [
                (ValuationPipeline._stable_state(k, depth + 1),
                 ValuationPipeline._stable_state(v, depth + 1))
                for k, v in value.items()
            ]
            return ("dict", tuple(sorted(items, key=repr)))
        if isinstance(value, (list, tuple)):
            return ("sequence", tuple(
                ValuationPipeline._stable_state(v, depth + 1) for v in value
            ))
        if isinstance(value, (set, frozenset)):
            items = [ValuationPipeline._stable_state(v, depth + 1) for v in value]
            return ("set", tuple(sorted(items, key=repr)))
        if callable(value):
            return ("callable", getattr(value, "__module__", ""),
                    getattr(value, "__qualname__", ""), id(value))
        if dataclasses.is_dataclass(value):
            fields = []
            for f in dataclasses.fields(value):
                try:
                    fields.append((f.name, ValuationPipeline._stable_state(
                        getattr(value, f.name), depth + 1
                    )))
                except Exception:  # noqa: BLE001 - unreadable field is not equal
                    fields.append((f.name, ("unreadable",)))
            return ("dataclass", type(value).__module__,
                    type(value).__qualname__, tuple(fields))
        if hasattr(value, "__dict__"):
            return ("object", type(value).__module__, type(value).__qualname__,
                    ValuationPipeline._stable_state(vars(value), depth + 1))
        return ("type", type(value).__module__, type(value).__qualname__)

    @staticmethod
    def _policy_state(policy: Any) -> Any:
        if policy is None:
            return ("none",)
        value = getattr(policy, "value", policy)
        return ("policy", type(policy).__module__, type(policy).__qualname__,
                ValuationPipeline._stable_state(value))

    @staticmethod
    def _acquirer_state(acquirer: Any, depth: int = 0) -> Any:
        if acquirer is None:
            return ("none",)
        if depth > 12:
            return ("depth-limit",)
        return (
            "acquirer",
            type(acquirer).__module__,
            type(acquirer).__qualname__,
            ValuationPipeline._stable_state(getattr(acquirer, "_fetch", None)),
            ValuationPipeline._acquirer_state(
                getattr(acquirer, "_base", None), depth + 1
            ),
            ValuationPipeline._stable_state(getattr(acquirer, "_expected", None)),
            ValuationPipeline._stable_state(getattr(acquirer, "_cache", None)),
        )

    @staticmethod
    def _requirement_state(requirement: Any) -> Any:
        if requirement is None:
            return ("none",)
        comp_outer = getattr(requirement, "composition_with_selection", None)
        comp_mid = getattr(comp_outer, "composition", None)
        comp = getattr(comp_mid, "composition", None)
        return (
            ValuationPipeline._policy_state(getattr(requirement, "policy", None)),
            ValuationPipeline._stable_state(comp_outer),
            ValuationPipeline._stable_state(comp),
            bool(getattr(requirement, "fiscal_progression_ok", False)),
            ValuationPipeline._acquirer_state(getattr(requirement, "acquirer", None)),
            ValuationPipeline._stable_state(getattr(requirement, "fact_source_sha256", None)),
            ValuationPipeline._stable_state(getattr(requirement, "capability", None)),
        )

    @staticmethod
    def _profile_applicability_state(profile: Any) -> tuple[Any, ...]:
        try:
            models = tuple(getattr(profile, "applicable_models", None) or ())
        except Exception:  # noqa: BLE001
            models = ()
        return (
            getattr(profile, "business_type", None),
            models,
            bool(getattr(profile, "is_financial_institution", False)),
            bool(getattr(profile, "is_reit", False)),
        )

    @staticmethod
    def _verify_reverse_dcf_result(
        data: Any, result: Any, requirement: Any, *,
        expected_status: Any = None,
        expected_request_identity: Any = None,
        request_context: Any = None,
        allow_test_capability: bool = False,
    ) -> tuple[Any, str, str]:
        """Independently re-run the T274 gate; never trust model booleans."""
        from analysis.sec_evidence_gate import enforce_production_sec_evidence
        from models.base import ValuationResult
        from valuation.equity_bridge import equity_to_enterprise

        from config import ModelName, SolverStatus

        if type(result) is not ValuationResult:
            return None, "SEC_RESULT_TYPE_INVALID", "Reverse DCF result is not an exact ValuationResult"
        status = getattr(result, "status", None)
        accepted_statuses = {
            SolverStatus.SOLVED,
            SolverStatus.APPROXIMATE,
            SolverStatus.FCF_RECONCILIATION_UNCERTAINTY,
            SolverStatus.NEGATIVE_BASE_FCF_CAPEX_CYCLE,
            SolverStatus.HISTORICAL_INPUT_UNVERIFIED,
        }
        if type(status) is not SolverStatus or status not in accepted_statuses:
            return None, "SEC_RESULT_STATUS_UNSUPPORTED", (
                "Reverse DCF numeric result has an unsupported solver status"
            )
        if expected_status is not None and status is not expected_status:
            return None, "SEC_RESULT_STATUS_MUTATED", (
                "Reverse DCF solver status changed after validation"
            )
        expected_success = status in (SolverStatus.SOLVED, SolverStatus.APPROXIMATE)
        if bool(result.is_success()) is not expected_success:
            return None, "SEC_RESULT_STATUS_INCONSISTENT", (
                "Reverse DCF status and is_success() disagree"
            )
        ttm = getattr(data, "ttm", None)
        revenue = getattr(ttm, "revenue", None)
        decision = enforce_production_sec_evidence(
            requirement, expected_ttm_value=revenue,
            expected_request_identity=expected_request_identity,
            request_context=request_context,
            allow_test_capability=allow_test_capability,
        )
        if not decision.enforced or not decision.qualified:
            return decision, decision.refusal or "SEC_EVIDENCE_REJECTED", (
                f"independent SEC gate refused: {decision.status}"
            )
        if revenue is None or decision.ttm_value is None or not ValuationPipeline._same_number(
            decision.ttm_value, revenue
        ):
            return decision, "SEC_EVIDENCE_TTM_MISMATCH", (
                "independently qualified TTM does not equal the production input revenue"
            )

        bd = getattr(result, "breakdown", None)
        if not isinstance(bd, dict):
            return decision, "SEC_RESULT_BREAKDOWN_INVALID", "Reverse DCF breakdown is missing or malformed"
        reported = bd.get("sec_evidence")
        if not isinstance(reported, dict):
            return decision, "SEC_MODEL_DECISION_MISSING", "Reverse DCF result has no SEC gate decision"
        expected = decision.as_dict()
        for key in (
            "sec_enforced", "status", "qualified", "refusal",
            "process_local_attestation", "sec_origin_authenticated",
            "companyfacts_authenticated",
        ):
            if reported.get(key) != expected.get(key):
                return decision, "SEC_MODEL_DECISION_DISAGREEMENT", (
                    f"model-reported SEC decision disagrees on {key}"
                )

        price = getattr(getattr(data, "market", None), "current_price", None)
        shares = getattr(ttm, "shares_outstanding", None)
        if not (
            ValuationPipeline._same_number(result.value_per_share, price)
            and price is not None and shares is not None
        ):
            return decision, "SEC_RESULT_INPUT_MISMATCH", (
                "Reverse DCF per-share result is not the verified current-price input"
            )
        target_equity = float(price) * float(shares)
        target_ev = equity_to_enterprise(target_equity, data.market)
        if target_ev is None or not ValuationPipeline._same_number(
            bd.get("target_equity_value"), target_equity
        ) or not ValuationPipeline._same_number(
            bd.get("target_enterprise_value"), target_ev
        ):
            return decision, "SEC_RESULT_INPUT_MISMATCH", (
                "Reverse DCF target equity/enterprise value does not match the production input"
            )
        try:
            identity = getattr(result, "_identity", None)
            trusted_identity = bool(getattr(identity, "is_trusted", False))
            canonical = str(getattr(identity, "canonical", "") or "")
        except Exception:  # noqa: BLE001
            trusted_identity, canonical = False, ""
        if not (trusted_identity and canonical == ModelName.REVERSE_DCF.value):
            return decision, "SEC_RESULT_IDENTITY_INVALID", (
                "Reverse DCF result does not carry a trusted ReverseDCF model identity"
            )
        return decision, "", ""

    @staticmethod
    async def run(ticker: str, skip_monte_carlo: bool = False,
                  allow_test_capability: bool = False) -> str:
        from analysis.expectation import ExpectationAnalyzer
        from analysis.model_agreement import ModelAgreementAnalyzer
        from analysis.risk import RiskAnalyzer
        from analysis.scenario import ScenarioAnalyzer
        from analysis.sensitivity import SensitivityAnalyzer
        from analysis.price_basis_qualification import live_valuation_cutoff
        from classification.ml_classifier import MLHybridClassifier
        from data import DataValidator, FinancialNormalizer, YahooFinanceProvider
        from models.router import ModelRouter
        from reporting.dashboard import ValuationReportBuilder
        from simulation.monte_carlo import MonteCarloSimulator

        ticker = ticker.strip().upper()
        if not ticker:
            return "❌ 请输入证券代码。用法：/val AAPL"

        yf = YahooFinanceProvider()

        try:
            data = await yf.get_financial_data(ticker)
        except YahooFinanceUnavailableError as e:
            log.warning("Yahoo unavailable for %s: %s", ticker, e)
            hint = (
                "请稍后重试，或设置环境变量 `YAHOO_ALLOW_SYNTHETIC_FALLBACK=1` "
                "以允许回退至**已知**演示代码（AAPL/MSFT 等，非任意 ticker）。"
                if not YAHOO_ALLOW_SYNTHETIC_FALLBACK
                else "Yahoo 与演示库均无该代码可用。"
            )
            return (
                f"❌ **无法获取 {ticker} 的真实 Yahoo 数据**\n\n"
                f"{e}\n\n{hint}\n\n"
                "_未生成估值报告，避免使用错误数据。_"
            )

        data = FinancialNormalizer.normalize_all(data)
        data = DataValidator.validate(data)

        # A cash-flow valuation only means something for an operating business.
        # ETFs / funds / crypto / indexes carry no revenue, margin or
        # reinvestment, so every model would fail for the *right* reason — say
        # that once, clearly, instead of rendering an empty report whose only
        # content is a list of "Insufficient Data" rows.
        non_company = ValuationPipeline._non_company_reason(data)
        if non_company is not None:
            return ValuationPipeline._non_company_report(data, non_company)

        classifier = MLHybridClassifier()
        profile = classifier.classify(data)

        # T18-A08: capture the valuation cutoff ONCE for the whole task. Every
        # downstream consumer (models, scenarios, sensitivity, MC, agreement,
        # verdict card, report) is judged against this single instant, so no two
        # surfaces can straddle a staleness/future edge and disagree.
        valuation_cutoff = live_valuation_cutoff()

        # T275: production SEC evidence policy. REQUIRED is the fail-closed
        # default; only an explicit DISABLED value selects the labelled legacy
        # path. Malformed values never silently disable enforcement.
        from analysis.production_sec_evidence import (
            ProductionSecEvidenceConfigError,
            ProductionSecEvidenceUnavailable,
            SnapshotSecEvidenceAcquirer,
            build_production_sec_evidence_requirement,
            load_production_sec_evidence_config,
        )
        from analysis.sec_evidence_gate import SecEvidencePolicy, SecEvidenceRequirement
        from analysis.ttm_production_identity import new_production_issuance_context

        try:
            _sec_cfg = load_production_sec_evidence_config()
        except ProductionSecEvidenceConfigError as e:
            return ValuationPipeline._sec_evidence_refusal_report(
                ticker, code="SEC_POLICY_INVALID", detail=str(e)
            )

        _reverse_dcf_applicable = "ReverseDCF" in (getattr(profile, "applicable_models", None) or [])
        _profile_state = ValuationPipeline._profile_applicability_state(profile)
        _sec_requirement = None
        _sec_gate_line = None
        _sec_request_identity = None
        _sec_issuance_context = None
        if _sec_cfg.enforced and _reverse_dcf_applicable:
            try:
                _sec_issuance_context = new_production_issuance_context(
                    ticker=ticker, cutoff=valuation_cutoff
                )
                _sec_request_identity = _sec_issuance_context.request_identity
                _sec_build = build_production_sec_evidence_requirement(
                    data, ticker=ticker, cutoff=valuation_cutoff,
                    issuance_context=_sec_issuance_context,
                )
                _built_request_identity = getattr(
                    _sec_build, "request_identity", None
                )
                if (_built_request_identity is not None
                        and _built_request_identity != _sec_request_identity):
                    raise ProductionSecEvidenceUnavailable(
                        "SEC_REQUEST_IDENTITY_MISMATCH",
                        "production evidence builder returned a different request identity",
                    )
                _sec_requirement = getattr(_sec_build, "requirement", _sec_build)
                if _sec_requirement is None:
                    raise ProductionSecEvidenceUnavailable(
                        "SEC_EVIDENCE_REQUIREMENT_MISSING",
                        "production SEC evidence builder returned no requirement",
                    )
                _sec_gate_line = (
                    "🛡️ SEC 证据强制校验：已启用（Reverse DCF 已绑定实际公司事实与申报）；"
                    "（process-local attestation；SEC-origin 未认证；Company Facts 未认证）"
                )
            except ProductionSecEvidenceUnavailable as e:
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code=e.code, detail=e.detail
                )
            except Exception as e:  # noqa: BLE001 - never fall through to legacy
                log.warning("SEC evidence build failed closed: %s", type(e).__name__)
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_EVIDENCE_BUILD_ERROR",
                    detail=f"production SEC evidence build failed ({type(e).__name__})",
                )
        elif _sec_cfg.enforced:
            _sec_gate_line = "ℹ️ SEC 证据强制校验：不适用（本标的未路由 Reverse DCF）"
        else:
            _sec_requirement = SecEvidenceRequirement(policy=SecEvidencePolicy.DISABLED)
            _sec_gate_line = (
                "⚠️ SEC 证据强制校验：已显式禁用（LEGACY_SEC_NOT_ENFORCED；"
                "legacy / 非生产）；Reverse DCF 数值未获 SEC 证据资格认证。"
            )

        if (
            _sec_requirement is not None
            and type(_sec_requirement) is SecEvidenceRequirement
            and _sec_requirement.acquirer is not None
        ):
            _sec_requirement = SecEvidenceRequirement(
                policy=_sec_requirement.policy,
                composition_with_selection=_sec_requirement.composition_with_selection,
                acquirer=SnapshotSecEvidenceAcquirer(_sec_requirement.acquirer),
                fiscal_progression_ok=_sec_requirement.fiscal_progression_ok,
                fact_source_sha256=_sec_requirement.fact_source_sha256,
                capability=_sec_requirement.capability,
            )

        _sec_verifier_requirement = None
        _data_snapshot = None
        _data_fingerprint = None
        if _sec_cfg.enforced and _reverse_dcf_applicable:
            try:
                _data_snapshot = copy.deepcopy(data)
                from analysis.valuation_input_identity import valuation_data_fingerprint
                _data_fingerprint = valuation_data_fingerprint(
                    data, valuation_cutoff=valuation_cutoff
                )
            except Exception as e:  # noqa: BLE001 - no safe snapshot means refusal
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_INPUT_SNAPSHOT_FAILED",
                    detail=f"cannot snapshot valuation inputs ({type(e).__name__})",
                )
            try:
                from analysis.sec_evidence_gate import (
                    enforce_production_sec_evidence,
                )
                _pre_decision = enforce_production_sec_evidence(
                    _sec_requirement,
                    expected_ttm_value=getattr(
                        getattr(_data_snapshot, "ttm", None), "revenue", None
                    ),
                    expected_request_identity=_sec_request_identity,
                    request_context=_sec_issuance_context,
                    allow_test_capability=allow_test_capability,
                )
            except Exception as e:  # noqa: BLE001 - pre-verification is fail-closed
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_EVIDENCE_PREVERIFY_ERROR",
                    detail=f"pre-model SEC verification failed ({type(e).__name__})",
                )
            if not _pre_decision.enforced or not _pre_decision.qualified:
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker,
                    code=str(_pre_decision.refusal or "SEC_EVIDENCE_REJECTED"),
                    detail=f"pre-model SEC evidence refusal: {_pre_decision.status}",
                )
            try:
                _sec_verifier_requirement = copy.deepcopy(_sec_requirement)
            except Exception as e:  # noqa: BLE001 - verifier cannot reuse mutable req
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_EVIDENCE_SNAPSHOT_FAILED",
                    detail=f"cannot snapshot SEC requirement ({type(e).__name__})",
                )
            try:
                _sec_requirement_state = ValuationPipeline._requirement_state(
                    _sec_verifier_requirement
                )
                _verifier_requirement_state = _sec_requirement_state
            except Exception as e:  # noqa: BLE001 - uncomputable state is refusal
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_EVIDENCE_REQUIREMENT_STATE_ERROR",
                    detail=f"cannot compute SEC requirement state ({type(e).__name__})",
                )
        else:
            _sec_requirement_state = None
            _verifier_requirement_state = None

        # T25 P0-3 / T169: use the single evidence-context builder. When the
        # one-ticker annual SEC pilot (UVE_SEC_EVIDENCE_PILOT) is enabled, the
        # controlled annual SEC ingestion is wired in for the pilot ticker; the
        # result is still UNQUALIFIED (no production signer). For every other
        # ticker the builder returns an explicit unqualified result rather than
        # inventing context.
        from analysis.sec_evidence_pilot import (
            error_status_line,
            run_sec_evidence_pilot,
            status_line,
        )

        _sec_pilot = None
        _sec_pilot_error = None
        try:
            _sec_pilot = run_sec_evidence_pilot(
                data, ticker=ticker, cutoff=valuation_cutoff
            )
            _evidence = _sec_pilot.evidence
        except Exception as e:  # noqa: BLE001 - never let evidence wiring break the report
            log.warning("SEC evidence pilot failed (fail-closed): %s", e)
            from analysis.evidence_context_builder import build_qualification_context

            # Non-sensitive diagnostic (class name only) so a failed pilot stays
            # observable without exposing message/transport detail.
            _sec_pilot_error = type(e).__name__
            _evidence = build_qualification_context(
                data, ticker=ticker, cutoff=valuation_cutoff
            )
        router = ModelRouter()
        _router_kwargs = {
            "valuation_cutoff": valuation_cutoff,
            "qualification_context": _evidence.context,
            "qualified_snapshot": _evidence.snapshot,
        }
        if _sec_requirement is not None:
            _router_kwargs["sec_evidence"] = _sec_requirement
            _router_kwargs["sec_request_context"] = _sec_issuance_context
            _router_kwargs["allow_test_capability"] = allow_test_capability
        model_results = router.run_all(data, profile, **_router_kwargs)

        if _sec_requirement_state is not None:
            try:
                _model_visible_state = ValuationPipeline._requirement_state(
                    _sec_requirement
                )
                _verifier_state_now = ValuationPipeline._requirement_state(
                    _sec_verifier_requirement
                )
            except Exception as e:  # noqa: BLE001 - cannot compare reliably
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_EVIDENCE_REQUIREMENT_STATE_ERROR",
                    detail=f"cannot compare SEC requirement state ({type(e).__name__})",
                )
            if (
                _model_visible_state != _sec_requirement_state
                or _verifier_state_now != _verifier_requirement_state
            ):
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_EVIDENCE_REQUIREMENT_MUTATED",
                    detail="model execution mutated the SEC evidence requirement",
                )
        if _data_fingerprint is not None:
            try:
                from analysis.valuation_input_identity import valuation_data_fingerprint
                _after_fingerprint = valuation_data_fingerprint(
                    data, valuation_cutoff=valuation_cutoff
                )
            except Exception as e:  # noqa: BLE001 - cannot prove inputs are unchanged
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_INPUT_VALIDATION_FAILED",
                    detail=f"cannot validate valuation inputs ({type(e).__name__})",
                )
            if _after_fingerprint != _data_fingerprint:
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_INPUT_MUTATED",
                    detail="model execution mutated authoritative valuation inputs",
                )
        if _profile_state != ValuationPipeline._profile_applicability_state(profile):
            return ValuationPipeline._sec_evidence_refusal_report(
                ticker, code="SEC_PROFILE_MUTATED",
                detail="model execution mutated the applicability profile",
            )

        _reverse_dcf_numeric = False
        _reverse_dcf_status = None
        _verified_decision = None
        _rd_result, _code, _detail = ValuationPipeline._collect_reverse_dcf_result(
            model_results
        )
        if _code:
            return ValuationPipeline._sec_evidence_refusal_report(
                ticker, code=_code, detail=_detail
            )
        if _rd_result is not None and not _reverse_dcf_applicable:
            return ValuationPipeline._sec_evidence_refusal_report(
                ticker, code="SEC_REVERSE_DCF_NOT_APPLICABLE",
                detail="router returned a Reverse DCF result for a profile that does not declare it applicable",
            )
        if _rd_result is not None:
            _reverse_dcf_numeric = (
                getattr(_rd_result, "value_per_share", None) is not None
            )
            _reverse_dcf_status = getattr(_rd_result, "status", None)
            if _reverse_dcf_numeric and _sec_cfg.enforced:
                if _sec_verifier_requirement is None:
                    return ValuationPipeline._sec_evidence_refusal_report(
                        ticker, code="SEC_EVIDENCE_REQUIREMENT_MISSING",
                        detail="no verifier-owned SEC requirement is available",
                    )
                _verified_decision, _code, _detail = (
                    ValuationPipeline._verify_reverse_dcf_result(
                        _data_snapshot, _rd_result, _sec_verifier_requirement,
                        expected_request_identity=_sec_request_identity,
                        request_context=_sec_issuance_context,
                        allow_test_capability=allow_test_capability,
                    )
                )
                if _code:
                    return ValuationPipeline._sec_evidence_refusal_report(
                        ticker, code=_code, detail=_detail
                    )
                _sec_gate_line = (
                    "🛡️ SEC 证据强制校验：已通过（SEC_EVIDENCE_QUALIFIED；"
                    "Reverse DCF 数值已绑定实际申报证据）；"
                    "（process-local attestation；SEC-origin 未认证；Company Facts 未认证）"
                )

        if _reverse_dcf_numeric and _sec_cfg.enforced:
            try:
                model_results = ValuationPipeline._snapshot_model_results(model_results)
                if model_results is None:
                    raise ValueError("model results snapshot failed")
            except Exception as e:  # noqa: BLE001 - snapshot failure is a refusal
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_RESULT_SNAPSHOT_FAILED",
                    detail=f"cannot snapshot verified result ({type(e).__name__})",
                )
            _rd_snapshot, _code, _detail = (
                ValuationPipeline._collect_reverse_dcf_result(model_results)
            )
            if _code or _rd_snapshot is None:
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code=_code or "SEC_RESULT_MISSING",
                    detail=_detail or "verified Reverse DCF result disappeared from snapshot",
                )
            _verified_decision, _code, _detail = (
                ValuationPipeline._verify_reverse_dcf_result(
                    _data_snapshot, _rd_snapshot, _sec_verifier_requirement,
                    expected_status=_reverse_dcf_status,
                    expected_request_identity=_sec_request_identity,
                    request_context=_sec_issuance_context,
                    allow_test_capability=allow_test_capability,
                )
            )
            if _code:
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code=_code, detail=_detail
                )

        scenario_analyzer = ScenarioAnalyzer()
        scenarios = {}
        for s, sv in scenario_analyzer.run_all(
            data, profile, valuation_cutoff=valuation_cutoff
        ).items():
            scenarios[s] = sv
        # Operating scenarios (revenue / margin / CapEx → FCF) are a separate
        # family from the discount-rate band above; the report shows them apart.
        operating_scenarios = scenario_analyzer.run_operating(
            data, profile, valuation_cutoff=valuation_cutoff
        )

        # ---- P0-3: Scenario description must match the actual variable ----
        # Split into Cost of Equity Sensitivity, Operating Performance
        # Sensitivity, and Combined Scenario. Each varies exactly what its
        # label says — no mixed-variable band disguised as a single dimension.
        coe_sensitivity = scenario_analyzer.run_cost_of_equity_sensitivity(
            data, profile, valuation_cutoff=valuation_cutoff
        )
        op_sensitivity = scenario_analyzer.run_operating_sensitivity(
            data, profile, valuation_cutoff=valuation_cutoff
        )
        combined_scenario = scenario_analyzer.run_combined_scenario(
            data, profile, valuation_cutoff=valuation_cutoff
        )

        dcf_breakdown = None
        if "DCF" in model_results and model_results["DCF"].is_success():
            dcf_breakdown = model_results["DCF"].breakdown

        risk_analyzer = RiskAnalyzer()
        risk_report = risk_analyzer.analyze(data, dcf_breakdown, profile)

        expectation_analyzer = ExpectationAnalyzer()
        # T284: hand the expectation analyzer the verifier-owned pre-model
        # requirement and TTM, so its SEC status is independently re-derived
        # rather than read from model-reported breakdown flags.
        _authoritative_sec = (
            _sec_verifier_requirement if _sec_verifier_requirement is not None
            else _sec_requirement
        )
        _authoritative_ttm = (
            getattr(getattr(_data_snapshot, "ttm", None), "revenue", None)
            if _data_snapshot is not None else None
        )
        implied, gap = expectation_analyzer.gap_analysis(
            data, profile, valuation_cutoff=valuation_cutoff,
            sec_evidence=_authoritative_sec, expected_ttm_value=_authoritative_ttm,
            sec_request_context=_sec_issuance_context,
            allow_test_capability=allow_test_capability,
        )

        sensitivity_analyzer = SensitivityAnalyzer()
        try:
            sens = sensitivity_analyzer.wacc_vs_terminal_growth(
                data, profile, valuation_cutoff=valuation_cutoff
            )
        except Exception as e:
            log.exception(f"Sensitivity failed: {e}")
            sens = None

        agreement_analyzer = ModelAgreementAnalyzer()
        agreement = agreement_analyzer.analyze(
            model_results, data.market.current_price, data=data, profile=profile,
            valuation_cutoff=valuation_cutoff,
        )

        # ---- Attach intuitive plain-language verdict cards to profile ----
        from reporting.verdict_intuition import build_growth_verdict, build_valuation_verdict
        profile.growth_verdict = build_growth_verdict(gap)
        profile.valuation_verdict = build_valuation_verdict(
            agreement=agreement,
            scenarios=scenarios,
            model_results=model_results,
            data=data,
            profile=profile,
            implied=implied,
            valuation_cutoff=valuation_cutoff,
        )

        mc_result = None
        if not skip_monte_carlo:
            try:
                mc = MonteCarloSimulator()
                # P0-1: Financial institutions must NOT use the ordinary DCF
                # Monte Carlo (revenue CAGR / operating margin / WACC / terminal
                # growth are undefined for a borrowing business). Route banks /
                # insurers to the dedicated Bank RIM MC instead.
                is_fin = bool(getattr(profile, "is_financial_institution", False))
                if is_fin:
                    mc_result = mc.run_bank(
                        data, profile, valuation_cutoff=valuation_cutoff
                    )
                else:
                    dcf_value = None
                    if "DCF" in model_results and model_results["DCF"].is_success():
                        dcf_value = model_results["DCF"].value_per_share
                    mc_result = mc.run(
                        data, profile, dcf_value=dcf_value,
                        valuation_cutoff=valuation_cutoff,
                    )
            except Exception as e:
                log.exception(f"Monte Carlo failed: {e}")

        _report_results = model_results
        if _reverse_dcf_numeric and _sec_cfg.enforced:
            try:
                _report_results = ValuationPipeline._snapshot_model_results(model_results)
                if _report_results is None:
                    raise ValueError("report result snapshot failed")
            except Exception as e:  # noqa: BLE001 - final snapshot failure is a refusal
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_RESULT_SNAPSHOT_FAILED",
                    detail=f"cannot snapshot report result ({type(e).__name__})",
                )
            _rd_final, _code, _detail = (
                ValuationPipeline._collect_reverse_dcf_result(_report_results)
            )
            if _code or _rd_final is None:
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code=_code or "SEC_RESULT_MISSING",
                    detail=_detail or "verified Reverse DCF result disappeared before report",
                )
            _final_numeric = getattr(_rd_final, "value_per_share", None) is not None
            if not _final_numeric:
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code="SEC_RESULT_NUMERIC_MUTATED",
                    detail="verified numeric Reverse DCF result was removed before report",
                )
            _verified_decision, _code, _detail = (
                ValuationPipeline._verify_reverse_dcf_result(
                    _data_snapshot, _rd_final, _sec_verifier_requirement,
                    expected_status=_reverse_dcf_status,
                    expected_request_identity=_sec_request_identity,
                    request_context=_sec_issuance_context,
                    allow_test_capability=allow_test_capability,
                )
            )
            if _code:
                return ValuationPipeline._sec_evidence_refusal_report(
                    ticker, code=_code, detail=_detail
                )

        report = ValuationReportBuilder.build_report(
            data, profile, _report_results, scenarios, implied, gap, sens, agreement,
            risk_report, mc_result, operating_scenarios,
            coe_sensitivity, op_sensitivity, combined_scenario,
            valuation_cutoff=valuation_cutoff,
        )

        src = data.source.value if hasattr(data.source, "value") else str(data.source)
        header = f"📊 **估值引擎 — {data.ticker}** — {data.market.company_name or ''}\n"
        header += f"生成时间：{data.fetched_at.strftime('%Y-%m-%d %H:%M UTC')}\n"
        header += f"**数据来源:** {src}\n"
        if data.source == DataSource.SYNTHETIC:
            header += (
                "🚨 **警告：当前为 SYNTHETIC 演示数据，非 live 市场数据。**\n"
            )
        _sec_status = status_line(_sec_pilot) or error_status_line(_sec_pilot_error)
        if _sec_status:
            header += _sec_status + "\n"
        if _sec_gate_line:
            header += _sec_gate_line + "\n"
        header += "\n"
        return header + report


class TelegramBotRunner:
    """Manages the Telegram bot lifecycle (python-telegram-bot v20 async)."""

    def __init__(self, token: Optional[str] = None) -> None:
        self.token = token or TELEGRAM_BOT_TOKEN
        self._app = None

    def _build_app(self):
        try:
            from telegram import Update
            from telegram.ext import (
                ApplicationBuilder,
                CommandHandler,
                ContextTypes,
            )
        except ImportError:
            raise RuntimeError("python-telegram-bot not installed. Run: pip install python-telegram-bot")

        from reporting.dashboard import DashboardReport

        application = ApplicationBuilder().token(self.token).build()

        async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            message = update.effective_message
            if message is None:
                return
            user = update.effective_user
            msg = (
                f"👋 你好 {user.first_name if user else '朋友'}！我是 **Universal Valuation Engine Bot**。\n\n"
                f"**可用命令：**\n"
                f"• `/val <代码>` — 完整估值报告（例如 /val AAPL）\n"
                f"• `/val_fast <代码>` — 快速估值（跳过蒙特卡洛）\n"
                f"• `/help` — 查看全部命令\n"
                f"• `/about` — 关于这个机器人\n\n"
                f"💡 示例：`/val AAPL`"
            )
            await message.reply_markdown(msg, disable_web_page_preview=True)

        async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            message = update.effective_message
            if message is None:
                return
            help_text = (
                "**🤖 机器人命令：**\n\n"
                "`/val <代码>`\n"
                "完整估值：数据 → 分类 → 预测 → DCF + 倍数法 + 反向 DCF → 情景分析 → 敏感性 → 风险 → 蒙特卡洛 → 报告\n\n"
                "`/val_fast <代码>`\n"
                "与 /val 相同，但跳过蒙特卡洛模拟（约快 2 倍）\n\n"
                "`/start` 欢迎页\n"
                "`/help` 查看帮助\n"
                "`/about` 关于机器人\n\n"
                "🔒 所有假设都会透明披露。\n"
                "⚠️ 本信息仅供参考，不构成投资建议。"
            )
            await message.reply_markdown(help_text, disable_web_page_preview=True)

        async def about_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            message = update.effective_message
            if message is None:
                return
            about = (
                "**Universal Valuation Engine Bot**\n\n"
                "一个模块化、可审计、面向业务的股票估值引擎。\n\n"
                "**功能：**\n"
                "• DCF、反向 DCF、5 种倍数法\n"
                "• 熊市 / 基本面 / 乐观情景\n"
                "• WACC 与终值增长率敏感性矩阵\n"
                "• 市场隐含预期与预期差距分析\n"
                "• 9 维风险引擎与可解释规则\n"
                "• 模型一致性与估值离散度\n"
                "• 蒙特卡洛模拟（默认 N=2000）\n"
                "• 数据来源：Yahoo Finance（默认；失败时不静默替换演示数据）\n"
                "• 数据质量评分\n"
                "• 10 类业务类型分类器\n\n"
                "⚠️ 仅供信息参考，不构成投资建议。"
            )
            await message.reply_markdown(about, disable_web_page_preview=True)

        async def _send_chunks(update: Update, text: str) -> None:
            message = update.effective_message
            if message is None:
                return
            max_len = max(200, TELEGRAM_MAX_MESSAGE_LENGTH - 50)
            chunks = DashboardReport.split_for_telegram(text, max_len=max_len)
            for i, chunk in enumerate(chunks):
                if i > 0:
                    chunk = f"(cont'd {i+1}/{len(chunks)})\n\n" + chunk
                try:
                    await message.reply_markdown(chunk, disable_web_page_preview=True)
                except Exception:
                    await message.reply_text(chunk[:TELEGRAM_MAX_MESSAGE_LENGTH], disable_web_page_preview=True)
                await asyncio.sleep(0.3)

        async def val_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            message = update.effective_message
            if message is None:
                return
            args = context.args or []
            ticker = (args[0] if args else "").strip()
            if not ticker:
                await message.reply_text("❌ 用法：/val AAPL")
                return
            await message.reply_text(f"⏳ 正在分析 {ticker.upper()} — 请稍候（10-30秒）...")
            try:
                report = await ValuationPipeline.run(ticker, skip_monte_carlo=False)
            except Exception as e:
                log.exception(f"/val {ticker} failed")
                await message.reply_text(f"❌ 分析 {ticker} 时出错：{e}")
                return
            await _send_chunks(update, report)

        async def val_fast_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            message = update.effective_message
            if message is None:
                return
            args = context.args or []
            ticker = (args[0] if args else "").strip()
            if not ticker:
                await message.reply_text("❌ 用法：/val_fast MSFT")
                return
            await message.reply_text(f"⚡ 正在快速分析 {ticker.upper()}...")
            try:
                report = await ValuationPipeline.run(ticker, skip_monte_carlo=True)
            except Exception as e:
                log.exception(f"/val_fast {ticker} failed")
                await message.reply_text(f"❌ 分析 {ticker} 时出错：{e}")
                return
            await _send_chunks(update, report)

        application.add_handler(CommandHandler("start", start))
        application.add_handler(CommandHandler("help", help_cmd))
        application.add_handler(CommandHandler("about", about_cmd))
        application.add_handler(CommandHandler("val", val_cmd))
        application.add_handler(CommandHandler("val_fast", val_fast_cmd))
        self._app = application
        return application

    def run_polling(self) -> None:
        if not self.token or self.token == "your_telegram_bot_token_here":
            raise RuntimeError(
                "TELEGRAM_BOT_TOKEN not set. Copy .env.example to .env and set your bot token."
            )
        app = self._build_app()
        log.info("Starting Telegram Bot (polling mode)...")
        app.run_polling()


__all__ = ["ValuationPipeline", "TelegramBotRunner"]
