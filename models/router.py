"""
models/router.py - Valuation Model Router
Selects and runs applicable models based on business classification.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from config import get_logger
from data.models import CompanyProfile, FinancialData
from models.base import ValuationModel, ValuationResult
from models.bank import BankDDMModel, BankRIMModel
from models.dcf import DCFModel
from models.nav import REITNAVModel
from models.replacement_nav import ReplacementNAVModel
from models.multiples import (
    EVEBITDAModel,
    EVSalesModel,
    FCFYieldModel,
    PBModel,
    PEModel,
)
from models.reverse_dcf import ReverseDCFModel
from models.sotp import SOTPModel
from models.unit_economics import UnitEconomicsSalesModel

log = get_logger("models.router")


NAME_TO_MODEL: Dict[str, ValuationModel] = {
    "DCF": DCFModel(),
    "ReverseDCF": ReverseDCFModel(),
    "P/E": PEModel(),
    "EV/EBITDA": EVEBITDAModel(),
    "EV/Sales": EVSalesModel(),
    "P/B": PBModel(),
    "FCF Yield": FCFYieldModel(),
    "Historical Multiples": PEModel(),
    "SOTP": SOTPModel(),
    "REIT NAV": REITNAVModel(),
    "Replacement NAV": ReplacementNAVModel(),
    "EV/Sales (Unit Econ)": UnitEconomicsSalesModel(),
    "Bank DDM": BankDDMModel(),
    "Bank RIM": BankRIMModel(),
}


class ModelRouter:
    """Runs all applicable models and collects results."""

    def __init__(self) -> None:
        self._models = dict(NAME_TO_MODEL)

    def run_all(
        self,
        data: FinancialData,
        profile: CompanyProfile,
        model_names: Optional[List[str]] = None,
        *,
        valuation_cutoff: Any = None,
        qualification_context: Any = None,
        qualified_snapshot: Any = None,
        sec_evidence: Any = None,
        sec_request_context: Any = None,
        allow_test_capability: bool = False,
    ) -> Dict[str, ValuationResult]:
        results: Dict[str, ValuationResult] = {}
        names = model_names or profile.applicable_models
        for name in names:
            mdl = self._models.get(name)
            if mdl is None:
                log.info(f"Skipping {name}: model not yet implemented")
                continue
            try:
                # T18-A08: one task cutoff, shared by every model in the run.
                model_kwargs: Dict[str, Any] = {"valuation_cutoff": valuation_cutoff}
                if name == "ReverseDCF":
                    if qualification_context is not None:
                        model_kwargs["qualification_context"] = qualification_context
                    if qualified_snapshot is not None:
                        model_kwargs["qualified_snapshot"] = qualified_snapshot
                    if sec_evidence is not None:
                        model_kwargs["sec_evidence"] = sec_evidence
                        model_kwargs["sec_request_context"] = sec_request_context
                        model_kwargs["allow_test_capability"] = allow_test_capability
                r = mdl.run(data, profile, **model_kwargs)
                results[name] = r
            except Exception as e:
                log.exception(f"Model {name} failed: {e}")
                from config import SolverStatus
                results[name] = ValuationResult(
                    model_name=name,
                    status=SolverStatus.INFEASIBLE,
                    notes=[f"Unhandled exception: {e}"],
                )
        return results

    def run_single(
        self, data: FinancialData, profile: CompanyProfile, model_name: str,
        *, sec_evidence: Any = None,
    ) -> Optional[ValuationResult]:
        r = self.run_all(data, profile, model_names=[model_name], sec_evidence=sec_evidence)
        return r.get(model_name)


__all__ = ["ModelRouter"]
