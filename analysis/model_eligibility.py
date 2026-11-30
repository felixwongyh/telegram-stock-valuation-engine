"""Execution-boundary model eligibility contract.

Why this module exists
----------------------
``applicable_models`` is computed once by ``BusinessClassifier._model_applicability``
and obeyed by :class:`models.router.ModelRouter`. The *other* execution surfaces —
:class:`analysis.scenario.ScenarioAnalyzer` and
:class:`simulation.monte_carlo.MonteCarloSimulator` — did not consult it. They
branched on ``profile.is_financial_institution`` instead, which is an *archetype*
flag, not an eligibility decision. Chubb (CB) is a P&C insurer whose eligible
models are P/E and P/B, yet its report carried three Bank RIM scenario values and
a 2,000-draw Bank RIM Monte Carlo: the flag was true (it is a financial
institution) and the model was never applicable.

The rule this module enforces:

    A model may execute only when its eligibility is explicitly established.

Missing evidence must never *expand* eligibility. Concretely:

* ``applicable_models`` is authoritative. An entry there is the only thing that
  authorizes execution.
* ``is_financial_institution`` never authorizes a bank model by itself.
* A blocked outcome is a *data/eligibility* verdict, kept distinct from a
  mathematical no-solution state, so a report can say "not applicable" instead
  of "no solution in range".

Kept additive: nothing here upgrades a status or grants a model.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional

from config import SolverStatus

#: Statuses used for a refusal. Both are data/identity verdicts, never math ones.
ELIGIBILITY_BLOCK_STATUS = SolverStatus.MODEL_INELIGIBLE
IDENTITY_BLOCK_STATUS = SolverStatus.CLASSIFICATION_UNVERIFIED


@dataclass(frozen=True)
class EligibilityVerdict:
    """The one authoritative answer to "may this model run?".

    ``eligible`` is the only field a caller may branch on to authorize a
    calculation. ``reason`` is populated for both outcomes so a report can state
    *why* a model was refused instead of degrading anonymously.
    """

    model: str
    eligible: bool
    reason: str = ""
    #: The status to report when ``eligible`` is False.
    status: SolverStatus = ELIGIBILITY_BLOCK_STATUS

    def note(self) -> str:
        return f"{self.model}: {self.reason}" if self.reason else f"{self.model}: ineligible"


def _applicable(profile: Any) -> Optional[List[str]]:
    models = getattr(profile, "applicable_models", None)
    if models is None:
        return None
    return list(models)


def participates_in_routing_contract(profile: Any) -> bool:
    """True when ``profile`` carries an eligibility decision at all.

    ``CompanyProfile.applicable_models`` is a required field, so every profile
    produced by the classifier participates. A duck-typed stub that only sets
    ``business_type`` never went through routing, so there is no eligibility
    claim to contradict — enforcing one there would invent a contract the caller
    never entered into. An *empty* list is different: routing evaluated the
    business and authorized nothing, which is enforced in full.
    """
    return getattr(profile, "applicable_models", None) is not None


def check_model_eligibility(profile: Any, model: str) -> EligibilityVerdict:
    """Return the eligibility verdict for ``model`` on ``profile``.

    This is the single decision point. ``ModelRouter``, ``ScenarioAnalyzer`` and
    ``MonteCarloSimulator`` all call it (directly or through
    :func:`block_reason_for`), so there is never a second, divergent copy of the
    rule.

    A profile that carries no ``applicable_models`` list at all is treated as
    "eligibility not established" for every model. That is the fail-closed
    direction the policy requires: absence of an eligibility decision is not
    permission. Call sites that accept pre-routing profiles use
    :func:`participates_in_routing_contract` to state that exemption explicitly
    instead of relying on this default.
    """
    applicable = _applicable(profile)
    if applicable is None:
        return EligibilityVerdict(
            model=model,
            eligible=False,
            reason="eligibility not established (profile has no applicable_models)",
        )
    if model in applicable:
        return EligibilityVerdict(model=model, eligible=True)
    reasons = getattr(profile, "not_applicable_reasons", None) or {}
    detail = reasons.get(model) if isinstance(reasons, dict) else None
    return EligibilityVerdict(
        model=model,
        eligible=False,
        reason=detail or f"not in applicable_models for business type {getattr(profile, 'business_type', '?')}",
    )


def classification_unverified(profile: Any) -> bool:
    """True when the business identity is not established well enough to route.

    A profile whose classification is ``PENDING_VALIDATION`` must not authorize
    any model. This is what stops "no sector/industry" from silently becoming a
    Conglomerate with industrial DCF.
    """
    from classification.classifier import CLASSIFICATION_STATUS_PENDING

    return getattr(profile, "classification_status", "") == CLASSIFICATION_STATUS_PENDING


def block_reason_for(profile: Any, model: str) -> Optional[str]:
    """Return a refusal note when ``model`` must not run, else ``None``.

    ``None`` means "may run": either routing authorized the model, or the caller
    supplied a pre-routing profile that carries no eligibility decision (see
    :func:`participates_in_routing_contract`). An unverified business identity
    always blocks, because that is a statement about the company rather than
    about which profile shape the caller used.
    """
    if classification_unverified(profile):
        return (
            "业务身份证据不足（PENDING_VALIDATION）：未建立可执行的模型资格，"
            f"拒绝执行 {model}"
        )
    if not participates_in_routing_contract(profile):
        return None
    verdict = check_model_eligibility(profile, model)
    if not verdict.eligible:
        return f"模型不适用（{model}）：{verdict.reason}"
    return None


__all__ = [
    "EligibilityVerdict",
    "ELIGIBILITY_BLOCK_STATUS",
    "IDENTITY_BLOCK_STATUS",
    "check_model_eligibility",
    "classification_unverified",
    "block_reason_for",
    "participates_in_routing_contract",
]
