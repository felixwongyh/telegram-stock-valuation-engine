"""SOTP valuation model for diversified businesses.

Evidence contract (P1-SOTP)
---------------------------
A sum-of-the-parts valuation is only meaningful when every part is valued on
its OWN evidence. The original fallback derived each "segment" by taking the
company's *own* enterprise value (``market_cap + net_debt``) and splitting it by
ML exposure weights — every segment then re-states the market price, so the
"parts" carry no independent information (circular valuation). The model now
classifies what evidence actually backs each segment and reports one of three
states:

    SOLVED            每一分部都有独立证据（外部传入的分部 EV / 独立同行倍数）
    APPROXIMATE       部分分部有真实财务数据（如 FMP/SEC 分部收入），其余为估算
    INSUFFICIENT_DATA 仅由 ML 暴露度按公司自身 EV 拆分（循环）→ 只展示，不参与共识

The value is still computed and rendered in the INSUFFICIENT_DATA case so the
reader can see it, but ``breakdown["display_only"]`` marks it as non-evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Union

from analysis.segment_provenance import (
    MULTIPLE_EVIDENCE_METRIC,
    _assess_with_verifier,
    _attested_metrics_of,
    segment_evidence_fingerprint,
)
from config import ModelName, SolverStatus, get_logger
from data.models import FinancialData
from models.base import (
    ShareCountBasis,
    ValuationAssumption,
    ValuationModel,
    ValuationResult,
    make_comparability,
    make_share_count,
)
from valuation.equity_bridge import enterprise_to_equity, equity_to_enterprise

log = get_logger("models.sotp")


# ---- SOTP evidence states (the user-requested three-state contract, P1) ----
SOTP_SOLVED = "SOLVED"
SOTP_APPROXIMATE = "APPROXIMATE"
SOTP_INSUFFICIENT = "INSUFFICIENT_DATA"

_STATE_TO_STATUS = {
    SOTP_SOLVED: SolverStatus.SOLVED,
    SOTP_APPROXIMATE: SolverStatus.APPROXIMATE,
    SOTP_INSUFFICIENT: SolverStatus.INSUFFICIENT_DATA,
}

# Revenue provenance labels.
_REV_REPORTED = "reported"    # 来自 FMP / SEC 分部的真实分部收入
_REV_ALLOCATED = "allocated"  # 由 ML 权重（或单一营业整体）分摊的公司营收
_REV_NONE = "none"            # 无营收明细（外部仅提供 EV）


def _uniform_business_multiple(business: List["SOTPSegment"]) -> bool:
    """True when every business line is scaled by the *same* multiple.

    With one shared multiple ``m`` the part values are ``revenue_i × m``, so the
    sum is ``m × Σrevenue_i`` — a function of total revenue only. The segment mix
    then has no effect on the answer, which means the calculation is not a
    sum-of-parts at all: it cannot express "segment A is worth more per dollar
    than segment B", the one thing SOTP exists to do.

    Requires at least two business lines, each with a known multiple, and no
    adjustment lines counted. Segments carrying distinct multiples are genuine
    multi-multiple evidence and are unaffected.
    """
    multiples = [
        float(s.applied_multiple)
        for s in business
        if s.applied_multiple is not None
    ]
    if len(multiples) < 2 or len(multiples) != len(business):
        return False
    return max(multiples) - min(multiples) <= 1e-9


@dataclass
class SOTPSegment:
    """One business line of the SOTP with its evidence provenance (P1-SOTP).

    ``independent`` is True only when the segment EV comes from the segment's
    OWN valuation basis (an externally supplied segment value, or an
    independently sourced peer multiple). A segment that merely inherits the
    company's own EV/Revenue is circular and must never be presented as
    independent evidence for a business line.
    """
    label: str
    segment_ev: float
    revenue: Optional[float] = None
    ebit: Optional[float] = None
    ebitda: Optional[float] = None
    applied_multiple: Optional[float] = None
    multiple_basis: str = ""
    source: str = ""
    revenue_source: str = _REV_NONE
    confidence: float = 0.0
    as_of: Optional[str] = None
    independent: bool = False
    is_adjustment: bool = False  # cash / debt bridge line (not a business part)
    #: What the segment actually does. Required by the provenance contract: a
    #: label is not an economic-activity description, and without one two
    #: relabelled copies of the same business cannot be told apart.
    activity: str = ""

    def is_independent_evidence(self) -> bool:
        """True when this business line is valued on its own evidence."""
        return bool(self.independent) and not self.is_adjustment

    @classmethod
    def from_verified_fact(
        cls,
        fact: Any,
        *,
        segment_ev: float,
        applied_multiple: Optional[float] = None,
        multiple_basis: str = "",
        activity: str = "",
        confidence: float = 0.0,
    ) -> "SOTPSegment":
        """Build a segment whose revenue *is* the filing's stated value.

        This is the safe construction path: the amount valued cannot drift from
        the amount verified because it is copied from the fact, not supplied
        alongside it. ``segment_ev`` is passed separately because the enterprise
        value comes from the multiple, not from the filing.
        """
        return cls(
            label=str(getattr(fact, "segment_label", "") or ""),
            segment_ev=float(segment_ev),
            revenue=float(getattr(fact, "value")),
            applied_multiple=applied_multiple,
            multiple_basis=multiple_basis,
            source=f"SEC {getattr(fact, 'accession_number', '')}",
            revenue_source=_REV_REPORTED,
            confidence=confidence,
            as_of=getattr(fact, "fiscal_period", None),
            independent=True,
            activity=activity,
        )

    def as_dict(self) -> Dict[str, Any]:
        # No rounding here. ``breakdown["segments_detail"]`` is what
        # ``matches_segment_payload`` re-derives the evidence fingerprint from,
        # and ``segment_evidence_fingerprint`` is computed from the live object
        # at validation time. Rounding the payload made the two disagree for any
        # value that does not survive 2dp/3dp exactly, which refused valid
        # results (T12.1.1R Finding 1). Precision is carried in full and the
        # fingerprint canonicalises it identically on both sides.
        return {
            "label": self.label,
            "segment_ev": float(self.segment_ev),
            "revenue": float(self.revenue) if self.revenue is not None else None,
            "ebit": float(self.ebit) if self.ebit is not None else None,
            "ebitda": float(self.ebitda) if self.ebitda is not None else None,
            "applied_multiple": (
                float(self.applied_multiple)
                if self.applied_multiple is not None else None
            ),
            "multiple_basis": self.multiple_basis,
            "source": self.source,
            "revenue_source": self.revenue_source,
            "confidence": round(float(self.confidence), 3),
            "as_of": self.as_of,
            "independent": self.independent,
            "activity": self.activity,
        }


class SOTPModel(ValuationModel):
    NAME = ModelName.SOTP

    def __init__(self, conglomerate_discount: float = 0.10) -> None:
        super().__init__()
        self.conglomerate_discount = conglomerate_discount
        #: Trusted source resolver, created by the composition root in
        #: :mod:`analysis.verified_fact`. It is the SEC-XBRL verifier, so an
        #: external segment can now actually be verified against the filing that
        #: states its revenue.
        #:
        #: Not reachable from any supported interface. A verifier decides whether
        #: a segment's evidence is real, so a caller able to supply one could
        #: verify its own claim. Exposing it on the constructor only moved that
        #: hole from ``calculate(**kwargs)`` to instantiation, so no parameter
        #: and no classmethod here accepts one.
        #:
        #: It is never ``None``: a missing verifier would silently degrade to the
        #: weaker registry default inside the assessment. When the SEC
        #: source cannot be built the root returns a fail-closed stub instead.
        #:
        #: Test infrastructure injects through this attribute directly (see
        #: ``tests/conftest.py``). Writing it is ordinary in-process attribute
        #: assignment — equivalent to monkeypatching, and outside any library's
        #: trust boundary. The guarantee is that no *supported* interface accepts
        #: a verifier.
        from analysis.verified_fact import build_production_verifier

        self._source_verifier = build_production_verifier()

    def applicability_check(self, data: FinancialData, profile: Any) -> Tuple[bool, List[str]]:
        reasons: List[str] = []
        bt = getattr(profile, "business_type", None) if profile else None
        conf = float(getattr(profile, "classification_confidence", 0.0) or 0.0)
        is_hybrid = bool(getattr(profile, "is_hybrid_classification", False))
        # ---- Permissive set: SOTP is computable (as Approximate) for ----
        # Conglomerate / Diversified / Unknown / hybrid classifications.
        # Also applicable for companies with significant multi-sector exposure
        # (top-2 exposure weight >= 10%).
        allowed_set = {"Conglomerate", "Diversified", "Unknown"}
        if profile is None:
            reasons.append("No company profile available")
            return False, reasons

        # Check if the company has significant multi-sector exposure
        exposures = getattr(profile, "business_exposures", [])
        has_significant_secondary = False
        second_weight = 0.0
        if len(exposures) >= 2:
            second_weight = float(getattr(exposures[1], "weight", 0.0))
            if second_weight >= 0.10:
                has_significant_secondary = True

        if bt not in allowed_set and not is_hybrid and not has_significant_secondary:
            reasons.append("SOTP is intended for conglomerates/diversified groups")
            return False, reasons

        # Informational warnings (do NOT block calculation — status downgraded in calculate())
        if bt == "Unknown" or is_hybrid:
            reasons.append(
                "SOTP ran for Unknown/hybrid-classified company — conglomerate discount NOT "
                "validated; treat as Approximate result."
            )
        if has_significant_secondary and bt not in allowed_set:
            reasons.append(
                f"SOTP triggered by significant secondary exposure "
                f"(weight={second_weight:.0%}) — business lines differ materially."
            )
        # ADR-023: classification/classifier.py caps classification_confidence to
        # *exactly* 0.55 when sector/industry is missing (min(confidence, 0.55)).
        # A strict `< 0.55` would miss that capped value, silently treating a
        # knowingly-degraded classification as high-confidence → use a closed interval.
        if conf <= 0.55 and bt in {"Conglomerate", "Diversified"}:
            reasons.append(
                "Classification confidence low — conglomerate discount applied without strong signal"
            )
        if data.ttm is None:
            reasons.append("TTM financials required")
            return False, reasons
        return True, reasons

    def calculate(self, data: FinancialData, profile: Any, **kwargs) -> ValuationResult:
        bt = getattr(profile, "business_type", None) if profile else None
        conf = float(getattr(profile, "classification_confidence", 0.0) or 0.0)
        unknown_classification = bt == "Unknown"
        low_confidence = conf <= 0.55  # ADR-023: closed interval (cap lands exactly on 0.55)
        hybrid_or_unknown = bool(getattr(profile, "is_hybrid_classification", False)) or unknown_classification

        supplied = kwargs.get("segments")
        externally_supplied = bool(supplied)
        if externally_supplied:
            segments: List[SOTPSegment] = self._normalize_external_segments(supplied)
        else:
            segments = self._derive_segments_from_profile(data, profile)

        business = [s for s in segments if not s.is_adjustment]
        adjustments = [s for s in segments if s.is_adjustment]
        # Only business parts contribute enterprise value. An adjustment line is
        # a cash/debt bridge item, and the EV→Equity bridge below already carries
        # cash, debt, minority interest and preferred from the authoritative
        # market record. Summing an externally supplied adjustment would both
        # double-count it and — because it is not a business part — skip the
        # provenance gate entirely while still inflating the total. The derived
        # path never emits an adjustment, so this only ever refuses caller input.
        #
        # ``total_ev`` is re-summed after validation (see below) so a segment
        # mutated between the gate and aggregation cannot leak into the total.
        external_adjustments_refused = externally_supplied and bool(adjustments)

        # ---- Provenance contract (external input only) ----------------------
        # The derived path builds its own segments from first-party data and is
        # judged by the evidence rules below; it cannot claim independence
        # because it sets ``independent=False`` on everything it emits. The
        # external path is where a caller can assert evidence it does not have,
        # so the decomposed contract runs there and can only ever withhold.
        #
        # The verifier is read from ``self``, never from ``kwargs``. Accepting it
        # as valuation input would let a caller supply both the claim and its
        # verdict. The base-class guard (``models.base``) rejects
        # ``segment_verifier`` and every other security-shaped keyword before
        # this method is entered, so a caller relying on one fails loudly at the
        # boundary instead of believing their resolver took effect.
        provenance = None
        if externally_supplied:
            consolidated_revenue = (
                float(data.ttm.revenue) if getattr(data, "ttm", None) and data.ttm.revenue
                else None
            )
            provenance = _assess_with_verifier(
                business,
                consolidated_revenue=consolidated_revenue,
                ticker=getattr(data, "ticker", None),
                verifier=self._source_verifier,
                reporting_currency=getattr(data.market, "currency", None),
            )

        # ---- Mutation integrity (T12) ---------------------------------------
        # ``SOTPSegment`` is a mutable dataclass, and the EV above was summed
        # before the gate ran. A caller holding a reference to one of the
        # objects could therefore mutate it after validation and have the new
        # value flow into the total while the stale "validated" verdict stands.
        # Recompute each segment's evidence fingerprint immediately before
        # aggregation and record whether it differs from the fingerprint the gate
        # captured. This is a value-and-evidence check, not a stored boolean:
        # changing revenue, EV, multiple, basis, source, period, currency,
        # identity or activity all invalidate it. Applied as a hard downgrade
        # *after* the state machine below so nothing can re-upgrade it.
        mutated_labels: List[str] = []
        if provenance is not None:
            mutated_labels = [
                prov.label
                for seg, prov in zip(business, provenance.segments)
                if segment_evidence_fingerprint(seg) != prov.evidence_fingerprint
            ]

        # ---- Three-state evidence classification (P1-SOTP) ------------------
        n_independent = sum(1 for s in business if s.is_independent_evidence())
        n_reported = sum(1 for s in business if s.revenue_source == _REV_REPORTED)
        # A sum-of-parts is only informative when the parts are valued
        # *differently*. If every business line is scaled by the same multiple m,
        # then Σ(revenue_i × m) = m × Σrevenue_i, so the answer is a function of
        # total revenue alone and is **invariant to how revenue is split**. Such
        # a "SOTP" restates one company-wide multiple; it is not a valuation of
        # separately valued parts. Reported segment revenue does not rescue it:
        # a real revenue mix multiplied by one uniform multiple still collapses
        # to the whole, which is exactly how V (4 revenue lines, one 10× cap)
        # published $200.10 for a $401.87 stock.
        uniform_multiple = _uniform_business_multiple(business)
        # Order matters: the uniform-multiple test is a property of the
        # *arithmetic*, not of where the segments came from. Checking SOLVED
        # first let caller-supplied segments (force-marked independent) skip the
        # invariant and publish a mix-invariant number as a solved SOTP, with
        # breakdown contradicting itself (uniform_multiple=True, display_only=False).
        #
        # The provenance verdict is applied *last*, after the arithmetic and
        # independence tests, so it can only ever downgrade. An external set
        # that fails the contract cannot be SOLVED or APPROXIMATE no matter what
        # ``independent`` flags its caller set, because those flags are not
        # evidence (see analysis/segment_provenance.py).
        if uniform_multiple:
            evidence_state = SOTP_INSUFFICIENT
        elif business and n_independent == len(business):
            evidence_state = SOTP_SOLVED
        elif n_independent > 0 or n_reported > 0:
            evidence_state = SOTP_APPROXIMATE
        else:
            evidence_state = SOTP_INSUFFICIENT

        # ---- Fail-closed multiple policy (T12) ------------------------------
        # Revenue evidence, EV arithmetic and *multiple evidence* are separate
        # dimensions. An external segment can pass the first two while its
        # applied multiple is a fabricated but self-consistent number (180×,
        # 999×). No source in this repository can independently attest a
        # comparable-company multiple (T11 audit), so an external set that
        # reconciles arithmetically but lacks multiple evidence must never be
        # formal evidence.
        #
        # ``validated`` (and so ``all_validated``) keeps its T5–T10 meaning —
        # revenue and EV evidence complete — precisely so existing guarantees are
        # not redefined. Formal SOLVED is gated on the *stricter*
        # ``all_formally_eligible``, which additionally requires independent
        # multiple evidence and is therefore unreachable for external input
        # today.
        #
        # Two outcomes for an external set whose multiples are unverified, both
        # excluded from every formal output:
        #   * reconciles in every dimension except multiple evidence →
        #     APPROXIMATE / display_only (a coherent diagnostic valuation);
        #   * anything else already incoherent → INSUFFICIENT.
        multiple_evidence_missing = bool(
            provenance is not None and provenance.any_multiple_unverified
        )
        # Nothing in this repository attests a comparable-company multiple, for
        # external *or* derived segments. Report that honestly rather than
        # implying the derived path's multiples are verified.
        multiples_attested = bool(
            provenance is not None and provenance.formal_eligibility()
        )
        # R-2 (T12.1.4): state the capability boundary in structured form. A
        # verifier that cannot attest a multiple makes formal eligibility
        # unreachable, so the figure is diagnostic by construction — not by an
        # accident of the input.
        capability = self._capability_report(provenance)
        if multiple_evidence_missing:
            # Only a set the *earlier* rules were willing to call solved or
            # approximate can be downgraded to a coherent diagnostic. A set
            # already refused for another reason (uniform multiple, incoherent
            # arithmetic, unreconciled segments) keeps that stronger refusal —
            # T12 must never re-upgrade it.
            if (
                evidence_state in (SOTP_SOLVED, SOTP_APPROXIMATE)
                and provenance is not None
                and provenance.only_multiple_unverified
            ):
                evidence_state = SOTP_APPROXIMATE
            else:
                evidence_state = SOTP_INSUFFICIENT
        elif provenance is not None and not provenance.all_validated:
            evidence_state = SOTP_INSUFFICIENT

        # An externally supplied adjustment line has no provenance path (the gate
        # only sees business parts) and no place in a sum-of-parts total. Refuse
        # the set outright rather than silently dropping the amount, so a caller
        # relying on it fails loudly instead of getting a quietly different number.
        if external_adjustments_refused:
            evidence_state = SOTP_INSUFFICIENT

        # Mutation is a hard refusal: a segment that changed after validation has
        # no trustworthy value, so the set is refused outright regardless of what
        # the arithmetic now says. Applied last so nothing re-upgrades it.
        if mutated_labels:
            evidence_state = SOTP_INSUFFICIENT

        # Aggregate only after validation, from the same objects the fingerprints
        # were just taken over, so the summed EV is the EV that was validated.
        total_ev = sum(float(s.segment_ev) for s in business)

        debt = float(data.market.total_debt or 0.0)
        cash = float(data.market.cash_and_equivalents or 0.0)
        # Business parts only ⇒ bridge ONCE here. (The old fallback put cash/+debt
        # inside ``segments`` AND bridged again, subtracting net debt twice.) The
        # EV → Equity bridge also carries minority interests, preferred equity,
        # leases and non-operating assets so a Tencent/Alibaba-style structure is
        # not collapsed into a single "net debt" line.
        bridge = enterprise_to_equity(total_ev, data.market)
        equity_value = bridge.equity_value
        shares = data.market.shares_outstanding or (data.ttm.shares_outstanding if data.ttm else None)
        if data.market.shares_outstanding:
            _share_count = make_share_count(
                data.market.shares_outstanding, "MarketData 流通股数", ShareCountBasis.MARKET
            )
        elif data.ttm is not None and data.ttm.shares_outstanding:
            _share_count = make_share_count(
                data.ttm.shares_outstanding, "TTM 财务报表股数", ShareCountBasis.TTM,
                data.ttm.period_end,
            )
        else:
            _share_count = make_share_count(None, "Unknown", ShareCountBasis.UNKNOWN)
        if shares is None or shares <= 0:
            return ValuationResult(
                model_name=self.model_name,
                status=SolverStatus.INSUFFICIENT_DATA,
                notes=["Shares outstanding missing"],
                data_quality_score=data.quality.data_quality_score,
            )
        if equity_value is None:
            # P0-1: a missing EV never bridges to a fabricated equity value.
            return ValuationResult(
                model_name=self.model_name,
                status=SolverStatus.INSUFFICIENT_DATA,
                notes=["EV→Equity bridge 不可用（企业价值缺失）"] + bridge.notes,
                data_quality_score=data.quality.data_quality_score,
            )

        base_discount = float(kwargs.get("conglomerate_discount", self.conglomerate_discount))
        # Classification uncertainty → discount unvalidated, downgrade to Approximate.
        if hybrid_or_unknown or (low_confidence and bt in {"Conglomerate", "Diversified"}):
            discount = base_discount
            discount_validated = False
            if evidence_state == SOTP_SOLVED:
                evidence_state = SOTP_APPROXIMATE
        else:
            discount = base_discount
            discount_validated = True
        status = _STATE_TO_STATUS[evidence_state]
        # ``display_only`` normally means INSUFFICIENT. T12 extends it: an
        # external set that reconciles but lacks multiple evidence is
        # APPROXIMATE *and* display-only, so it keeps a reference number while
        # being excluded from every formal output. This is what makes the
        # fabricated 180× multiple a diagnostic figure instead of a published
        # target — ModelAgreement checks ``display_only`` before status.
        # ``formal_evidence`` answers one question: does this result have formal
        # standing? It is true only for a genuinely SOLVED set whose multiples
        # are attested — never for a diagnostic, a refusal or a mutated set.
        formal_evidence = bool(
            evidence_state == SOTP_SOLVED
            and not multiple_evidence_missing
            and not mutated_labels
            # R-2: formal standing is impossible without an attesting verifier.
            and capability["formal_eligibility_supported"]
        )
        display_only = (evidence_state == SOTP_INSUFFICIENT) or (
            multiple_evidence_missing and externally_supplied
        )
        # R-2: a verifier that cannot attest a multiple makes formal eligibility
        # unreachable, so no SOTP figure computed with it may be formal. This is
        # the enforcement half of the capability report — without it the report
        # would be a label rather than a rule. Only downgrades; it never
        # re-upgrades a refusal.
        if not capability["formal_eligibility_supported"]:
            display_only = True
        value_per_share = (equity_value * (1 - discount)) / shares

        assumptions = [
            ValuationAssumption("Segments", round(total_ev, 2), "USD", "Sum of segment values"),
            ValuationAssumption("Debt", round(debt, 2), "USD", "Net debt adjustment"),
            ValuationAssumption("Cash", round(cash, 2), "USD", "Cash adjustment"),
            ValuationAssumption(
                "Conglomerate Discount", round(discount, 4), "%",
                "Portfolio discount" + (" (NOT VALIDATED — classification uncertain)"
                                        if not discount_validated else ""),
            ),
        ]
        notes = [
            f"SOTP 股权价值 = 分部 EV 合计 − 净债务等索偿 = ${equity_value:,.2f}",
            f"EV→Equity 桥接: {bridge.itemized_note()}",
            f"After {discount:.1%} conglomerate discount, implied value is ${value_per_share:,.2f}/share",
        ]
        notes.extend(bridge.notes)
        if evidence_state == SOTP_INSUFFICIENT:
            if mutated_labels:
                notes.append(
                    "⚠️ 外部传入分部在校验后被修改（INSUFFICIENT_DATA）："
                    f"以下分部的证据指纹与校验时不一致：{', '.join(mutated_labels)}。"
                    "分部对象在校验后被改动会使其证据失效，故整组拒绝，"
                    "结果仅作展示参考，不计入共识中位数。"
                )
            elif external_adjustments_refused:
                notes.append(
                    "⚠️ 外部传入的调整项（现金/债务桥接行）不予采信（INSUFFICIENT_DATA）："
                    "SOTP 的企业价值仅由业务分部构成，现金/债务/少数股东权益等已由 EV→Equity "
                    "桥接从权威市场记录中统一处理。外部调整项既不在证据契约的校验范围内，"
                    "又会与桥接重复计入，故整组拒绝。结果仅作展示参考，不计入共识中位数。"
                )
            elif uniform_multiple:
                notes.append(
                    "⚠️ 不构成分部估值（INSUFFICIENT_DATA）：所有业务线使用同一倍数 "
                    f"（{business[0].applied_multiple:.2f}×），Σ(收入ᵢ×m) ≡ m×Σ收入ᵢ，"
                    "结果只取决于公司总营收、与分部拆分无关 —— 等价于用公司自身倍数重述整体，"
                    "不是分部分别定价。结果仅作展示参考，不计入共识中位数。"
                )
            elif provenance is not None and not provenance.all_validated:
                if provenance.any_pending_validation:
                    notes.append(
                        "⚠️ 外部传入分部来源待验证（PENDING_VALIDATION / INSUFFICIENT_DATA）："
                        "引用格式合规不等于文件真实存在，更不等于该文件披露了所声称的分部数据。"
                        "本引擎会解析所引用的 SEC 申报文件，并只在"
                        "「文件确为该发行人该期申报、披露了该分部、且所乘的收入数值与文件自报数值一致」"
                        "时才采信；任一环节不成立即不予采信。"
                        "结果仅作展示参考，不计入共识中位数。"
                    )
                else:
                    detail = "；".join(
                        list(provenance.reasons[:3])
                        + [r for s in provenance.segments[:2] for r in s.reasons[:2]]
                    )
                    notes.append(
                        "⚠️ 外部传入分部未通过证据契约（INSUFFICIENT_DATA）："
                        "分部身份/数据来源/报告期/估值方法/集团层面勾稽须逐项验证，"
                        "仅提供标签、不同倍数或自称 independent 均不构成独立证据。"
                        + (f" 未通过原因：{detail}。" if detail else "")
                        + "结果仅作展示参考，不计入共识中位数。"
                    )
            else:
                notes.append(
                    "⚠️ 分部证据不足（INSUFFICIENT_DATA）：各分部由 ML 业务暴露度按公司自身 "
                    "EV/Revenue 拆分 → 循环估值，既非独立分部财务数据、亦非独立同行倍数。"
                    "结果仅作展示参考，不计入共识中位数。"
                )
        elif evidence_state == SOTP_APPROXIMATE:
            if multiple_evidence_missing:
                notes.append(
                    "⚠️ 外部传入分部的适用倍数缺乏独立证据（APPROXIMATE / 仅展示）："
                    "分部收入已由申报文件证实、企业价值也满足 EV = 收入 × 倍数的算术一致性，"
                    "但倍数本身（同行可比公司倍数）在本仓库中没有任何独立验证来源。"
                    "算术自洽不等于倍数可信 —— 180× 或 999× 的伪造倍数同样自洽。"
                    "因此该结果不计入共识中位数、不构成正式每股目标、peer_valid=False。"
                    "（1000× 上限仅为异常量级防护，并非倍数来源验证。）"
                )
            else:
                notes.append(
                    f"分部证据部分可得（APPROXIMATE）：{n_reported}/{len(business)} 个分部有真实收入，"
                    "但适用倍数为公司自身口径，未使用独立同行倍数。"
                )
        # R-2: state the capability limitation once, unconditionally. Emitted
        # for every state — including a would-be SOLVED set — because the
        # limitation belongs to the verifier, not to the input.
        if not capability["formal_eligibility_supported"]:
            notes.append(
                "⚠️ 正式证据资格在生产配置下不可达（仅展示）："
                f"{capability['unsupported_reason']}。"
                "因此本结果不计入共识中位数、不构成正式每股目标、peer_valid=False。"
                "这是能力边界而非输入缺陷 —— 增加分部、提高倍数精度或标注 independent "
                "都不会改变这一结论。"
            )
        if not discount_validated:
            notes.append(
                "⚠️ Conglomerate discount NOT VALIDATED: classification uncertain (Unknown or Low "
                "confidence). SOTP result should be treated as a reference, not a precise number."
            )
            if bt == "Unknown":
                notes.append(
                    f"Classification: Unknown (p≈{getattr(profile, 'ml_raw_confidence', conf)*100:.0f}% "
                    "from ML); SOTP confidence = Low."
                )
        if data.market.current_price:
            spread = (value_per_share - data.market.current_price) / data.market.current_price
            notes.append(f"Price spread vs market: {spread:+.1%}")

        breakdown = {
            "segments": {s.label: float(s.segment_ev) for s in segments},
            "segments_detail": [s.as_dict() for s in segments],
            "sotp_state": evidence_state,
            "display_only": display_only,
            "formal_evidence": formal_evidence,
            "multiple_evidence_verified": multiples_attested,
            # R-2: structured statement that formal eligibility is out of reach
            # in production, with the reason. Reporting data only — the
            # eligibility verdict still comes from ``evidence_authority``.
            "formal_eligibility_capability": capability,
            "uniform_multiple": uniform_multiple,
            "n_business_segments": len(business),
            "n_independent_segments": n_independent,
            "n_reported_revenue_segments": n_reported,
            "n_adjustment_segments": len(adjustments),
            # Reporting payload: stays a plain dict so the breakdown remains
            # JSON-serializable. It is deliberately NOT the eligibility
            # authority — a dict is mutable, so a caller could rewrite it.
            "segment_provenance": provenance.as_dict() if provenance is not None else None,
            "total_segment_ev": total_ev,
            "debt": debt,
            "cash": cash,
            "equity_bridge": bridge.adjustments,
            "equity_value": equity_value,
            "conglomerate_discount": discount,
            "discount_validated": discount_validated,
            "value_per_share": value_per_share,
            "shares_outstanding": shares,
            "share_count": _share_count.as_dict(),
            "classification_confidence": conf,
        }

        return ValuationResult(
            model_name=self.model_name,
            status=status,
            value_per_share=value_per_share,
            enterprise_value=total_ev,
            equity_value=equity_value,
            assumptions=assumptions,
            notes=notes,
            breakdown=breakdown,
            data_quality_score=data.quality.data_quality_score,
            share_count=_share_count,
            # T12.1.2: the immutable, verifier-issued assessment lives on the
            # result, not in the JSON-safe ``breakdown``. Only an assessment
            # carrying a real issuance receipt can grant formal standing.
            evidence_authority=provenance,
            # P1-8: only an SOTP whose parts rest on INDEPENDENT evidence is a
            # comparable anchor. When the parts are the company's own EV/Revenue
            # split by ML weights (APPROXIMATE / INSUFFICIENT) the peer basis is
            # the subject itself — peer_valid=False so the gate can keep it out
            # of the consensus median. T12: an external set without independent
            # multiple evidence can never be SOLVED, so it is never peer_valid.
            comparability=make_comparability(
                currency=getattr(data.market, "currency", None),
                financial_period="TTM",
                valuation_date=getattr(data.market, "as_of", None),
                value_basis="equity_per_share",
                peer_valid=formal_evidence,
            ),
        )

    # ------------------------------------------------------------------
    # Segment construction
    # ------------------------------------------------------------------
    def _normalize_external_segments(
        self, supplied: Union[Dict[str, float], List[Any], Tuple[Any, ...]]
    ) -> List[SOTPSegment]:
        """Turn caller-supplied segments into :class:`SOTPSegment` records.

        Supplying segments does **not** make them evidence. The
        ``independent`` flag set below only records that the caller *claims*
        these are standalone parts; whether the claim holds is decided by
        :func:`analysis.segment_provenance.assess_segment_set`, which validates
        source verification, period, activity, valuation basis and
        reconciliation separately.

        A well-formed citation is not a verified filing. Because this repository
        has no resolver that ties an external segment's numbers to a filing, the
        default verifier cannot set ``segment_associated``, so external segments
        land in ``PENDING_VALIDATION`` and are downgraded to INSUFFICIENT_DATA.

        No supported interface accepts a source verifier: not ``calculate``
        kwargs, not the constructor. See :meth:`__init__`.
        """
        out: List[SOTPSegment] = []
        items = supplied.items() if isinstance(supplied, dict) else enumerate(supplied)
        for key, raw in items:
            if isinstance(raw, SOTPSegment):
                raw.independent = True
                out.append(raw)
                continue
            if isinstance(raw, dict):
                out.append(SOTPSegment(
                    label=str(raw.get("label", key)),
                    segment_ev=float(raw.get("segment_ev", raw.get("value", 0.0)) or 0.0),
                    revenue=_opt_float(raw.get("revenue")),
                    ebit=_opt_float(raw.get("ebit")),
                    ebitda=_opt_float(raw.get("ebitda")),
                    applied_multiple=_opt_float(raw.get("applied_multiple")),
                    multiple_basis=str(raw.get("multiple_basis", "")),
                    source=str(raw.get("source", "外部输入分部")),
                    revenue_source=str(raw.get("revenue_source", _REV_REPORTED)),
                    confidence=float(raw.get("confidence", 1.0) or 1.0),
                    as_of=raw.get("as_of"),
                    independent=True,
                    is_adjustment=bool(raw.get("is_adjustment", False)),
                    activity=str(raw.get("activity", "") or ""),
                ))
                continue
            # Plain float value ⇒ an externally supplied segment EV.
            out.append(SOTPSegment(
                label=str(key),
                segment_ev=float(raw or 0.0),
                source="外部传入分部 EV",
                confidence=1.0,
                independent=True,
            ))
        return out

    # ------------------------------------------------------------------
    # Production capability boundary (T12.1.4 / R-2)
    # ------------------------------------------------------------------
    def _capability_report(self, provenance: Any = None) -> Dict[str, Any]:
        """State, structurally, whether formal SOTP eligibility is reachable.

        This is the honest half of R-2. The mission's directive is that
        production SOTP stays diagnostic-only *until an independently verifiable
        peer-multiple pipeline exists*, and that no shortcut (the company's own
        ``market.ev_to_ebitda``, a static sector table, a target-company
        multiple, or a synthetic verifier) may be used to reach formal
        eligibility. Rather than leave that as a comment, the result carries the
        reason in machine-readable form.

        Reachability is derived, never hardcoded, from the verifier's declared
        capability (:attr:`verifiable_metrics`). Declaration is the *only*
        input: a verifier that attested a multiple on one run without declaring
        that it can is reporting an accident, not a capability, and an
        undeclared capability is not a capability (the same rule
        :func:`analysis.segment_provenance._attested_metrics_of` applies). So a
        future composition root that installs a real peer-multiple verifier
        declares ``"multiple"`` and flips this to reachable, while the
        production SEC verifier — which reads revenue only — reports the
        limitation honestly.

        The keys are deliberately blunt so a consumer cannot mistake a
        diagnostic figure for a target:

        * ``formal_eligibility_supported`` — may a run ever reach formal
          standing *with this verifier*?
        * ``blocking_dimension`` — which evidence dimension is unreachable.
        * ``unsupported_reason`` — a human sentence for the report.
        * ``verifier_authority`` / ``verifier_metrics`` — what the verifier is
          and what it can attest, so the claim is auditable.
        """
        verifier = getattr(self, "_source_verifier", None)
        attested = _attested_metrics_of(verifier)
        supported = MULTIPLE_EVIDENCE_METRIC in attested
        return {
            "formal_eligibility_supported": supported,
            "blocking_dimension": None if supported else "multiple_evidence",
            "unsupported_reason": (
                None
                if supported
                else (
                    "no independently verifiable peer-multiple evidence pipeline "
                    "exists: the installed verifier attests "
                    f"{sorted(attested) or 'nothing'} but not "
                    f"{MULTIPLE_EVIDENCE_METRIC!r}, so formal SOTP eligibility is "
                    "unreachable and any SOTP figure is diagnostic only"
                )
            ),
            "verifier_authority": getattr(verifier, "authority", "none"),
            "verifier_metrics": sorted(attested),
        }

    def _derive_segments_from_profile(
        self, data: FinancialData, profile: Any
    ) -> List[SOTPSegment]:
        """Derive business parts from the best available evidence.

        Priority:
          1. Reported segment revenue (``data.revenue_composition`` from FMP /
             SEC) — real revenue split, but the multiple is the company's own
             ⇒ APPROXIMATE (partial evidence).
          2. ML ``business_exposures`` — weights only, no independent segment
             financials ⇒ INSUFFICIENT_DATA (circular; display-only).
          3. Single operating block as a last resort ⇒ INSUFFICIENT_DATA.
        """
        ttm = data.ttm
        revenue = float(ttm.revenue) if ttm and ttm.revenue else 0.0
        mkt = data.market

        # Company's own EV/Revenue (only used as a *scaling* multiple when no
        # independent segment multiple exists — it is circular by construction).
        ev_rev_mult = 2.0
        ev = 0.0
        if revenue > 0:
            if mkt.market_cap is not None and mkt.net_debt_or_zero() is not None:
                # Equity → EV on the same claim basis the bridge uses (adds
                # minority interest / preferred / leases, removes non-op assets).
                ev = equity_to_enterprise(mkt.market_cap, mkt)
            elif mkt.enterprise_value is not None:
                ev = float(mkt.enterprise_value)
            if ev is not None and ev > 0:
                ev_rev_mult = max(0.5, min(10.0, ev / revenue))

        segments: List[SOTPSegment] = []

        # ---- 1. Reported segment revenue (FMP / SEC) ------------------------
        rc = getattr(data, "revenue_composition", None)
        rc_segments = getattr(rc, "segments", None) if rc is not None else None
        if getattr(rc, "available", False) and rc_segments and len(rc_segments) >= 2 and revenue > 0:
            rc_source = getattr(rc, "source", "segment") or "segment"
            for seg in rc_segments:
                pct = float(getattr(seg, "pct", 0.0) or 0.0)
                if pct <= 0:
                    continue
                seg_rev = revenue * pct
                segments.append(SOTPSegment(
                    label=str(getattr(seg, "label", "Segment")),
                    segment_ev=seg_rev * ev_rev_mult,
                    revenue=seg_rev,
                    applied_multiple=ev_rev_mult,
                    multiple_basis="EV/Revenue（公司自身）",
                    source=f"分部收入（{rc_source}）",
                    revenue_source=_REV_REPORTED,
                    confidence=0.5,
                    as_of=getattr(seg, "as_of", None) or getattr(rc, "as_of", None),
                    independent=False,
                ))
            if segments:
                return segments

        # ---- 2. ML business exposures (circular) ----------------------------
        exposures = getattr(profile, "business_exposures", []) if profile else []
        if exposures and len(exposures) >= 2:
            conf = float(getattr(profile, "classification_confidence", 0.0) or 0.0)
            for exp in exposures:
                label = getattr(exp, "label", "Other")
                weight = float(getattr(exp, "weight", 0.0))
                if weight < 0.03:  # ignore immaterial exposures
                    continue
                seg_rev = revenue * weight if revenue > 0 else None
                segments.append(SOTPSegment(
                    label=str(label),
                    segment_ev=revenue * ev_rev_mult * weight if revenue > 0 else 0.0,
                    revenue=seg_rev,
                    applied_multiple=ev_rev_mult,
                    multiple_basis="EV/Revenue（公司自身）",
                    source="ML business_exposure（无独立分部财务数据）",
                    revenue_source=_REV_ALLOCATED,
                    confidence=conf,
                    independent=False,
                ))
            if segments:
                return segments

        # ---- 3. Last resort: one operating block ---------------------------
        segments.append(SOTPSegment(
            label="Operating Business",
            segment_ev=revenue * ev_rev_mult if revenue > 0 else 1000.0,
            revenue=revenue if revenue > 0 else None,
            applied_multiple=ev_rev_mult,
            multiple_basis="EV/Revenue（公司自身）",
            source="单一营业整体回退（无分部数据）",
            revenue_source=_REV_ALLOCATED if revenue > 0 else _REV_NONE,
            confidence=float(getattr(profile, "classification_confidence", 0.0) or 0.0),
            independent=False,
        ))
        return segments


def _opt_float(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


__all__ = ["SOTPModel", "SOTPSegment", "SOTP_SOLVED", "SOTP_APPROXIMATE", "SOTP_INSUFFICIENT"]
