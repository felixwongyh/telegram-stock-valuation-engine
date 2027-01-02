"""T23 — authoritative final qualification for valuation outputs.

The solver's ``Solved`` status is a mathematical result, not production
authorization. This module is the single decision point that combines every
mandatory gate:

* industry/model eligibility;
* numerical solver validity;
* economic SOLVED gate (base FCF, FCF caliber, growth band);
* financial qualification (currency, FCF base quality);
* M1–M5 evidence qualification;
* price-basis qualification for per-share output.

Every reporting, benchmark, cached and serialized path must call
``evaluate_final_qualification``. Missing evidence never implies success.
Legacy records are requalified from complete serialized fields when possible;
otherwise they are explicitly ``LEGACY_UNQUALIFIED``.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
import weakref
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from config import DEFAULT_REVERSE_DCF_CONFIG, GrowthBandVerdict, SolverStatus
from models.solved_eligibility import AUTHENTICITY_CLAUSES
from analysis.valuation_input_identity import (
    IdentityError,
    canonical_json,
    fingerprint as _identity_fingerprint,
)

#: Bump only with a migration. A record carrying an older schema is legacy and
#: cannot become final SOLVED without requalification under this version.
PRODUCTION_QUALIFICATION_READINESS = "BLOCKED"
PRODUCTION_QUALIFICATION_READINESS_REASON = (
    "no production M1-M5 evidence ingestion; test contexts use synthetic provenance"
)

FINAL_QUALIFICATION_SCHEMA = "t25-trusted-final-qualification-v1"

#: Process-local key. It is deliberately not persisted: a serialized record can
#: carry a diagnostic status but cannot carry the authority to mint SOLVED.
_TRUST_KEY = secrets.token_bytes(32)

#: FCF-quality reasons the financial gate knows how to evaluate. An unknown
#: reason is a refusal, not an implicit pass.
_KNOWN_FCF_QUALITY = frozenset({None, "negative_base_fcf", "heavy_capex"})


def _canonical_json(value: Any) -> str:
    """Strict canonical JSON: unsupported values fail closed, never str()."""
    return canonical_json(value)


def qualification_input_fingerprint(facts: Any) -> str:
    """Fingerprint every serialized decision fact, not a selected subset."""
    return _identity_fingerprint(facts)


def _gate_payload(gates: Mapping[str, "GateResult"]) -> Dict[str, Any]:
    return {name: gate.as_dict() for name, gate in sorted(gates.items())}


def _trusted_payload(
    gates: Mapping[str, "GateResult"],
    facts_fingerprint: str,
    identity_fingerprint: str,
) -> str:
    return _canonical_json(
        {
            "gates": _gate_payload(gates),
            "facts_fingerprint": facts_fingerprint,
            "identity_fingerprint": identity_fingerprint,
        }
    )


class TrustedQualification:
    """Process-local execution record for one controlled model execution.

    Created only by :func:`_execute_and_issue`, which runs the six gates itself.
    There is no public ``_issue`` accepting caller-created ``GateResult`` objects.
    The HMAC is an integrity check, not protection from arbitrary code already
    executing in the same interpreter.
    """

    __slots__ = (
        "_gates",
        "_facts",
        "_facts_object",
        "_facts_fingerprint",
        "_identity",
        "_identity_object",
        "_identity_fingerprint",
        "_mac",
        "_result_ref",
        "_used",
        "_execution_id",
        "_provenance",
        "__weakref__",
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError("TrustedQualification is only constructible by controlled execution")

    @property
    def gates(self) -> Dict[str, "GateResult"]:
        return dict(self._gates)

    @property
    def facts(self) -> Dict[str, Any]:
        return dict(self._facts)

    @property
    def identity(self) -> Dict[str, Any]:
        return dict(self._identity)

    @property
    def facts_fingerprint(self) -> str:
        return self._facts_fingerprint

    @property
    def identity_fingerprint(self) -> str:
        return self._identity_fingerprint

    @property
    def input_fingerprint(self) -> str:
        return self._identity_fingerprint

    def __copy__(self) -> "TrustedQualification":
        raise TypeError("a trusted execution record cannot be copied")

    def __deepcopy__(self, memo: Any) -> "TrustedQualification":
        raise TypeError("a trusted execution record cannot be copied")

    def verify(self) -> bool:
        try:
            expected = hmac.new(
                _TRUST_KEY,
                _trusted_payload(
                    self._gates, self._facts_fingerprint, self._identity_fingerprint
                ).encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            return hmac.compare_digest(expected, self._mac)
        except Exception:  # noqa: BLE001 - malformed proof is never trusted
            return False


def _execute_and_issue(
    facts: Mapping[str, Any],
    identity: Mapping[str, Any],
    result: Any,
    execution: Optional["TrustedQualification"] = None,
) -> TrustedQualification:
    """Execute the six gates against the actual facts and issue one record.

    There is no gate-accepting constructor: the gate results are produced here
    by ``_execute_trusted_gates`` and never supplied by a caller.
    """
    if execution is None or type(execution) is not TrustedQualification:
        raise PermissionError("no controlled model execution record")
    if execution._result_ref() is not result:
        raise PermissionError("execution record is not bound to this result")
    if execution._used:
        raise PermissionError("execution record has already been used")
    provenance = getattr(result, "_execution_provenance", None)
    if provenance is None or execution._provenance is not provenance:
        raise PermissionError("execution record has no live run provenance")
    facts_copy = dict(facts)
    identity_copy = dict(identity)
    gates = _execute_trusted_gates(facts_copy)
    if set(gates) != {
        "eligibility", "numerical", "economic", "financial", "evidence", "price_basis"
    }:
        raise ValueError("trusted qualification requires all six mandatory gates")
    for name, gate in gates.items():
        if not isinstance(gate, GateResult):
            raise TypeError(f"gate {name} is not a GateResult")
        if gate.name != name:
            raise ValueError(f"gate name mismatch for {name}")
        if gate.executed is not True or gate.owner != "model-execution":
            raise ValueError(f"gate {name} was not executed by model-execution")
    obj = execution
    object.__setattr__(obj, "_gates", dict(gates))
    object.__setattr__(obj, "_facts", facts_copy)
    object.__setattr__(obj, "_facts_object", facts)
    object.__setattr__(obj, "_facts_fingerprint", _identity_fingerprint(facts_copy))
    object.__setattr__(obj, "_identity", identity_copy)
    object.__setattr__(obj, "_identity_object", identity)
    object.__setattr__(obj, "_identity_fingerprint", _identity_fingerprint(identity_copy))
    object.__setattr__(
        obj,
        "_mac",
        hmac.new(
            _TRUST_KEY,
            _trusted_payload(
                gates, obj._facts_fingerprint, obj._identity_fingerprint
            ).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest(),
    )
    _activate_execution(obj)
    return obj


# Process-local execution records. There is deliberately no public register
# function: a record is created by ``_new_execution_record`` inside the
# controlled model execution path and bound to the exact result object.
_ACTIVE_EXECUTIONS: "Dict[int, weakref.ReferenceType]" = {}


class _ExecutionLease:
    """One-shot lease for the exact live result produced by ``run``.

    The lease is created by ``models.base.run`` immediately before finalization.
    It is keyed by the result object identity, so a shallow/deep copy has no
    lease and cannot obtain a new execution record even if it carries a copied
    token. The token itself is an opaque object; it is never a public API.
    """

    __slots__ = ("result_ref", "token", "used", "provenance")

    def __init__(self, result: Any, provenance: Any) -> None:
        self.result_ref = weakref.ref(result)
        self.token = object()
        self.used = False
        self.provenance = provenance


_ACTIVE_LEASES: "Dict[int, _ExecutionLease]" = {}
# Run provenance is issued by the production run path and registered here.
# A caller can attach an arbitrary attribute to a result, but it cannot make
# that object equal to the registered capability for this result.
_ACTIVE_PROVENANCE: "Dict[int, object]" = {}


def _issue_execution_provenance(result: Any) -> object:
    if result is None:
        raise TypeError("execution provenance requires a result")
    token = object()
    key = id(result)
    _ACTIVE_PROVENANCE[key] = token
    weakref.finalize(result, _ACTIVE_PROVENANCE.pop, key, None)
    return token


def _begin_result_execution(result: Any, provenance: Any = None) -> object:
    if result is None:
        raise TypeError("execution lease requires a result")
    # T35: only a result created by the supported ``models.base.run`` execution
    # carries run provenance.  A deep copy, a fabricated result, or a result
    # produced by a bare ``calculate`` call has no provenance and cannot be
    # registered for authority.
    actual_provenance = getattr(result, "_execution_provenance", None)
    if actual_provenance is None:
        raise PermissionError("result was not produced by the supported run path")
    if _ACTIVE_PROVENANCE.get(id(result)) is not actual_provenance:
        raise PermissionError("execution provenance is not the live run capability")
    if provenance is not None and provenance is not actual_provenance:
        raise PermissionError("execution provenance does not match this result")
    lease = _ExecutionLease(result, actual_provenance)
    key = id(result)
    _ACTIVE_LEASES[key] = lease
    object.__setattr__(result, "_execution_lease_token", lease.token)
    weakref.finalize(result, _ACTIVE_LEASES.pop, key, None)
    return lease.token


def _end_result_execution(result: Any, token: Any) -> None:
    lease = _ACTIVE_LEASES.get(id(result))
    if lease is None or lease.token is not token:
        return
    _ACTIVE_LEASES.pop(id(result), None)
    _ACTIVE_PROVENANCE.pop(id(result), None)
    try:
        object.__setattr__(result, "_execution_lease_token", None)
        # A run may authorize exactly once.  The provenance is consumed with
        # the lease so a caller cannot replay the same result through a fresh
        # importable lease.
        object.__setattr__(result, "_execution_provenance", None)
    except Exception:  # noqa: BLE001 - best effort cleanup
        pass


def _consume_result_execution(result: Any, token: Any) -> None:
    lease = _ACTIVE_LEASES.get(id(result))
    if lease is None or lease.token is not token or lease.used:
        raise PermissionError("execution lease is not active for this result")
    if lease.result_ref() is not result:
        raise PermissionError("execution lease belongs to a different result")
    lease.used = True
    # Keep the lease registered until ``_end_result_execution`` so the run
    # frame can clear the provenance token even after a finalization error.
    try:
        object.__setattr__(result, "_execution_lease_token", None)
    except Exception:  # noqa: BLE001
        pass


def _new_execution_record(result: Any) -> "TrustedQualification":
    """Create a record bound to one exact model result (private execution path)."""
    if result is None:
        raise TypeError("execution record requires a result")
    provenance = getattr(result, "_execution_provenance", None)
    if provenance is None:
        raise PermissionError("result was not produced by the supported run path")
    if _ACTIVE_PROVENANCE.get(id(result)) is not provenance:
        raise PermissionError("execution provenance is not the live run capability")
    obj = object.__new__(TrustedQualification)
    object.__setattr__(obj, "_result_ref", weakref.ref(result))
    object.__setattr__(obj, "_used", False)
    object.__setattr__(obj, "_execution_id", secrets.token_hex(16))
    object.__setattr__(obj, "_provenance", provenance)
    object.__setattr__(obj, "_gates", {})
    object.__setattr__(obj, "_facts", {})
    object.__setattr__(obj, "_facts_object", None)
    object.__setattr__(obj, "_facts_fingerprint", "")
    object.__setattr__(obj, "_identity", {})
    object.__setattr__(obj, "_identity_object", None)
    object.__setattr__(obj, "_identity_fingerprint", "")
    object.__setattr__(obj, "_mac", "")
    return obj


def _activate_execution(record: "TrustedQualification") -> None:
    key = id(record)
    _ACTIVE_EXECUTIONS[key] = weakref.ref(record)
    weakref.finalize(record, _ACTIVE_EXECUTIONS.pop, key, None)


def _is_active_execution(record: Any) -> bool:
    if type(record) is not TrustedQualification:
        return False
    ref = _ACTIVE_EXECUTIONS.get(id(record))
    if ref is None or ref() is not record or not record._execution_id:
        return False
    try:
        return record._result_ref() is not None
    except Exception:  # noqa: BLE001 - a broken weakref is not active
        return False


def _deactivate_execution(record: Any) -> None:
    if type(record) is not TrustedQualification:
        return
    object.__setattr__(record, "_execution_id", "")
    _ACTIVE_EXECUTIONS.pop(id(record), None)


def verify_final_qualification_for_facts(payload: Any, facts: Any) -> bool:
    """Verify a sealed proof *and* bind it to these exact material facts.

    The proof is minted only by the trusted model-execution path. It is not a
    caller-created hash; a copied proof cannot authorize a different price,
    share count, revenue, cutoff, evidence or gate payload.
    """
    if not verify_final_qualification_dict(payload):
        return False
    try:
        return hmac.compare_digest(
            str(payload.get("input_fingerprint") or ""),
            qualification_input_fingerprint(facts),
        )
    except Exception:  # noqa: BLE001
        return False


def _sealed_gates(payload: Mapping[str, Any]) -> Optional[Dict[str, "GateResult"]]:
    gates = payload.get("gates")
    if not isinstance(gates, Mapping):
        return None
    out: Dict[str, GateResult] = {}
    for name, raw in gates.items():
        if not isinstance(raw, Mapping):
            return None
        out[str(name)] = GateResult(
            name=str(raw.get("name") or name),
            passed=raw.get("passed") is True,
            reason_code=str(raw.get("reason_code") or ""),
            detail=str(raw.get("detail") or ""),
            evidence=dict(raw.get("evidence") or {}),
            owner=str(raw.get("owner") or "unknown"),
            executed=raw.get("executed") is True,
        )
    return out


def _final_payload(qualification: "FinalQualification") -> Dict[str, Any]:
    return {
        "schema_version": qualification.schema_version,
        "solver_status": qualification.solver_status,
        "final_status": qualification.final_status,
        "legacy": qualification.legacy,
        "blocking_reasons": list(qualification.blocking_reasons),
        "gates": _gate_payload(qualification.gates),
        "diagnostics": dict(qualification.diagnostics),
        "trusted": qualification.trusted,
        "input_fingerprint": qualification.input_fingerprint,
    }


def _final_mac(qualification: "FinalQualification") -> str:
    return hmac.new(
        _TRUST_KEY,
        _canonical_json(_final_payload(qualification)).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_final_qualification_dict(payload: Any) -> bool:
    """True only for an in-process sealed qualification with a valid proof."""
    if not isinstance(payload, Mapping):
        return False
    try:
        proof = payload.get("proof")
        if not isinstance(proof, str) or not proof:
            return False
        gates = payload.get("gates")
        if not isinstance(gates, Mapping) or set(gates) != {
            "eligibility", "numerical", "economic", "financial", "evidence", "price_basis"
        }:
            return False
        rebuilt = FinalQualification(
            schema_version=str(payload.get("schema_version") or ""),
            solver_status=payload.get("solver_status"),
            final_status=str(payload.get("final_status") or ""),
            gates={
                str(name): GateResult(
                    name=str((gate or {}).get("name") or name),
                    passed=(gate or {}).get("passed") is True,
                    reason_code=str((gate or {}).get("reason_code") or ""),
                    detail=str((gate or {}).get("detail") or ""),
                    evidence=dict((gate or {}).get("evidence") or {}),
                    owner=str((gate or {}).get("owner") or "unknown"),
                    executed=(gate or {}).get("executed") is True,
                )
                for name, gate in gates.items()
            },
            blocking_reasons=tuple(str(x) for x in (payload.get("blocking_reasons") or ())),
            legacy=payload.get("legacy") is True,
            diagnostics=dict(payload.get("diagnostics") or {}),
            trusted=payload.get("trusted") is True,
            input_fingerprint=payload.get("input_fingerprint"),
        )
        return (
            rebuilt.trusted is True
            and rebuilt.final_status == FinalStatus.SOLVED.value
            and hmac.compare_digest(_final_mac(rebuilt), proof)
        )
    except Exception:  # noqa: BLE001 - malformed proof is never trusted
        return False


class FinalStatus(str, Enum):
    SOLVED = "SOLVED"
    UNQUALIFIED = "UNQUALIFIED"
    LEGACY_UNQUALIFIED = "LEGACY_UNQUALIFIED"
    MODEL_NOT_APPLICABLE = "MODEL_NOT_APPLICABLE"
    NO_SOLUTION = "NO_SOLUTION_MATHEMATICAL"
    DATA_ERROR = "DATA_ERROR"
    OUT_OF_BAND = "SOLVED_OUTSIDE_ECONOMIC_BAND"
    DATA_QUALITY_WARNING = "DATA_QUALITY_WARNING"
    APPROXIMATE = "APPROXIMATE"
    MULTIPLE_ROOTS = "MULTIPLE_ROOTS"
    NON_CONVERGENT = "NON_CONVERGENT"
    SHARE_BASIS_BLOCKED = "SHARE_BASIS_BLOCKED"


#: Only these exact final statuses may leave the engine. Unknown stored strings
#: are never propagated.
_VALID_FINAL_STATUSES = frozenset(status.value for status in FinalStatus)

#: Solver statuses that already carry a non-solving final disposition.
_DATA_ERROR_SOLVER_STATUSES = frozenset({
    "Data Inconsistent (FCF Caliber)",
    "Data Quality Error (Non-Finite Projection)",
    "Insufficient Data",
    "Infeasible Assumptions",
    # T37 R-3: split refusal taxonomy — all remain non-SOLVED data failures.
    "FCF Reconciliation Uncertainty (Projection vs Reported)",
    "Negative Base FCF (CapEx/Investment Cycle)",
    "Historical Input Unverified (Unreconciled or Missing)",
    "Non-Finite Projection (Numerical Domain)",
    # T39 A-2 / T41 RA-3: bound evidence no longer matches the data
    # (digest / attestation / source identity / bound input). Evidence-integrity
    # failure, not a numerical projection failure.
    "Evidence Mismatch (Digest/Attestation/Identity)",
    # T41 RA-1: debt/cash consumed by the EV->equity bridge are not backed by
    # independently reconciled SEC balance-sheet facts. A data failure.
    "Debt/Cash Source Unverified (No Reconciled SEC Balance Sheet)",
})
_NON_CONVERGENT_SOLVER_STATUSES = frozenset({
    "Non-Monotonic Objective",
    "Flat Objective (No Sensitivity)",
})
_MODEL_NOT_APPLICABLE_STATUSES = frozenset({
    "Model Not Applicable (Eligibility)",
})
_OUTSIDE_BANDS = frozenset({
    GrowthBandVerdict.OUTSIDE_BASE_BAND.value,
    GrowthBandVerdict.EXTREME_GROWTH.value,
})
_SOLVING_BANDS = frozenset({
    GrowthBandVerdict.WITHIN_BASE_BAND.value,
    GrowthBandVerdict.OUTSIDE_BASE_BAND.value,
    GrowthBandVerdict.EXTREME_GROWTH.value,
    GrowthBandVerdict.DATA_QUALITY_WARNING.value,
})
_BLOCKING_FCF_QUALITY = frozenset({"negative_base_fcf", "heavy_capex"})


@dataclass(frozen=True)
class GateResult:
    """One mandatory gate's verdict. ``passed`` is the only success value.

    ``owner`` and ``executed`` distinguish a real gate execution from a
    serialized claim. A serialized claim may be diagnostic, never authority.
    """

    name: str
    passed: bool
    reason_code: str
    detail: str = ""
    evidence: Dict[str, Any] = field(default_factory=dict)
    owner: str = "untrusted-serialized"
    executed: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "reason_code": self.reason_code,
            "detail": self.detail,
            "evidence": dict(self.evidence),
            "owner": self.owner,
            "executed": self.executed,
        }


@dataclass(frozen=True)
class FinalQualification:
    """Immutable final decision plus every gate that produced it."""

    schema_version: str
    solver_status: Optional[str]
    final_status: str
    gates: Dict[str, GateResult]
    blocking_reasons: Tuple[str, ...] = ()
    legacy: bool = False
    diagnostics: Dict[str, Any] = field(default_factory=dict)
    trusted: bool = False
    input_fingerprint: Optional[str] = None
    proof: str = ""

    def is_trusted(self) -> bool:
        return (
            self.trusted is True
            and self.final_status == FinalStatus.SOLVED.value
            and bool(self.proof)
            and hmac.compare_digest(_final_mac(self), self.proof)
        )

    def reason_text(self) -> str:
        if self.blocking_reasons:
            text = "; ".join(self.blocking_reasons)
            if "PRICE_BASIS_BLOCKED" in text:
                text = text.replace(
                    "PRICE_BASIS_BLOCKED",
                    "PRICE_BASIS_BLOCKED: price basis is blocked",
                    1,
                )
            return text
        if self.final_status == FinalStatus.SOLVED.value:
            return "all mandatory qualification gates passed"
        return f"final status {self.final_status}"

    def as_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "solver_status": self.solver_status,
            "final_status": self.final_status,
            "legacy": self.legacy,
            "blocking_reasons": list(self.blocking_reasons),
            "reason": self.reason_text(),
            "gates": {name: gate.as_dict() for name, gate in sorted(self.gates.items())},
            "diagnostics": dict(self.diagnostics),
            "trusted": self.trusted,
            "input_fingerprint": self.input_fingerprint,
            "proof": self.proof,
        }


def _get(facts: Any, name: str, default: Any = None) -> Any:
    if isinstance(facts, Mapping):
        return facts.get(name, default)
    return getattr(facts, name, default)


def _finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _mapping(value: Any) -> Optional[Mapping[str, Any]]:
    return value if isinstance(value, Mapping) else None


def _gate(
    name: str,
    passed: bool,
    reason_code: str,
    detail: str = "",
    evidence: Optional[Dict[str, Any]] = None,
) -> GateResult:
    return GateResult(
        name=name,
        passed=bool(passed),
        reason_code=reason_code,
        detail=detail,
        evidence=evidence or {},
    )


def _economic_gate(facts: Any) -> GateResult:
    # A serialized ``passed=True`` is a claim, not proof. Recompute from the
    # underlying base FCF and FCF reconciliation gap. A serialized
    # ``passed=False`` is retained as a refusal and can never be upgraded.
    raw = _mapping(_get(facts, "rd_economic_validity")) or _mapping(
        _get(facts, "economic_validity")
    )
    raw_failed = list((raw or {}).get("failed") or [])
    if raw is not None and raw.get("passed") is False:
        return _gate(
            "economic",
            False,
            "ECONOMIC_GATE_FAILED",
            detail="; ".join(str(x) for x in raw_failed) or "serialized economic gate failed",
            evidence={"source": "serialized_refusal", "failed": raw_failed},
        )

    base = _get(facts, "rd_base_fcf")
    gap = (_mapping(_get(facts, "rd_projection_vs_reported_fcf")) or {}).get(
        "relative_gap"
    )
    if _finite_number(base) and _finite_number(gap):
        failed: list[str] = list(raw_failed)
        if float(base) <= 0:
            failed.append("positive_base_fcf")
        if float(gap) > DEFAULT_REVERSE_DCF_CONFIG.solved_fcf_reconciliation_tol:
            failed.append("fcf_caliber_mismatch")
        band = _get(facts, "rd_growth_band_verdict")
        if band == GrowthBandVerdict.EXTREME_GROWTH.value:
            failed.append("extreme_implied_growth")
        return _gate(
            "economic",
            not failed,
            "ECONOMIC_GATE_PASSED" if not failed else "ECONOMIC_GATE_FAILED",
            detail="; ".join(dict.fromkeys(failed)),
            evidence={
                "source": "recomputed_from_base_fcf_and_gap",
                "base_fcf": base,
                "fcf_reconciliation_gap": gap,
                "failed": list(dict.fromkeys(failed)),
            },
        )
    return _gate(
        "economic",
        False,
        "ECONOMIC_EVIDENCE_MISSING",
        detail="no finite base FCF / FCF reconciliation gap; serialized pass is not evidence",
    )


#: Relative tolerance for re-deriving a serialized TTM sum and share count.
_EVIDENCE_REL_TOL = 1e-3


def _numbers(values: Any) -> Optional[list]:
    """Coerce a sequence to floats, or ``None`` if any entry is not numeric."""
    if not isinstance(values, (list, tuple)) or not values:
        return None
    out = []
    for value in values:
        if not _finite_number(value):
            return None
        out.append(float(value))
    return out


def _facts_binding_problem(
    bound_facts: Mapping[str, Any],
    recompute: Mapping[str, Any],
    share: Mapping[str, Any],
) -> Optional[Tuple[str, str]]:
    """Compare the evidence's own facts with the acquisition-sealed projection.

    The projection was produced from the statements at seal time (the same
    ``verify_ttm_against_quarters`` helper the model uses). The TTM rows, the
    consumed figures and the share count in the evidence therefore have to be the
    same numbers; anything else means the record and the evidence describe
    different datasets (T368 / T367-5).
    """
    from analysis.valuation_input_identity import IdentityError, canonical_json

    def _same(left: Any, right: Any) -> bool:
        if left is None and right is None:
            return True
        try:
            return canonical_json(left) == canonical_json(right)
        except IdentityError:
            return False

    if not _same(bound_facts.get("quarters"), recompute.get("rows")):
        return (
            "ACQUISITION_FACTS_MISMATCH",
            "the TTM source rows in the evidence are not the rows the "
            "acquisition record was sealed to",
        )
    if not _same(bound_facts.get("ttm"), recompute.get("reported")):
        return (
            "ACQUISITION_FACTS_MISMATCH",
            "the consumed TTM figures in the evidence are not the ones the "
            "acquisition record was sealed to",
        )
    bound_shares = bound_facts.get("shares")
    consumed = share.get("consumed")
    if bound_shares is None or consumed is None:
        return (
            "ACQUISITION_FACTS_MISMATCH",
            "the acquisition record and the evidence do not both carry a share "
            f"count (bound={bound_shares!r}, evidence={consumed!r})",
        )
    if not (_finite_number(bound_shares) and _finite_number(consumed)):
        return (
            "ACQUISITION_FACTS_MISMATCH",
            "the bound or the evidenced share count is not a finite number",
        )
    scale = max(abs(float(bound_shares)), abs(float(consumed)), 1e-9)
    if abs(float(bound_shares) - float(consumed)) / scale > _EVIDENCE_REL_TOL:
        return (
            "ACQUISITION_FACTS_MISMATCH",
            f"the evidence prices {consumed!r} shares but the acquisition record "
            f"was sealed to {bound_shares!r}",
        )
    return None


def _recompute_evidence_problem(
    recompute: Mapping[str, Any], facts: Any = None
) -> Optional[Tuple[str, str]]:
    """Recompute the four-quarter sum from the evidence's own rows (T364 / C).

    ``matches is True`` is a boolean a forged record can write down. The rows it
    claims to have summed are also in the record, so the sum is calculated here
    instead of being taken on trust: a flag with no rows, or with rows that do
    not add up to the figure the record says it consumed, is refused. At least
    one field must be checkable - "no field could be recomputed" is the absence
    of evidence, not a pass.
    """
    fields = recompute.get("fields")
    fields = [str(f) for f in fields] if isinstance(fields, (list, tuple)) else []
    if not fields:
        return (
            "TTM_RECOMPUTE_UNVERIFIABLE",
            "the recomputation evidence does not say which fields were summed",
        )
    rows = recompute.get("rows")
    if not isinstance(rows, (list, tuple)) or len(rows) != 4:
        return (
            "TTM_RECOMPUTE_UNVERIFIABLE",
            "the recomputation evidence does not carry its four source rows "
            f"(rows={None if not isinstance(rows, (list, tuple)) else len(rows)})",
        )
    reported = _mapping(recompute.get("reported"))
    if reported is None:
        return (
            "TTM_RECOMPUTE_UNVERIFIABLE",
            "the recomputation evidence does not say what figure was consumed",
        )
    compared = 0
    for field_name in fields:
        consumed = reported.get(field_name)
        if consumed is None:
            continue
        values = []
        for row in rows:
            row_map = _mapping(row)
            values_map = _mapping(row_map.get("values")) if row_map else None
            if values_map is None:
                return (
                    "TTM_RECOMPUTE_UNVERIFIABLE",
                    "a source row carries no values block",
                )
            values.append(values_map.get(field_name))
        if any(v is None for v in values):
            continue
        numbers = _numbers(values)
        if numbers is None or not _finite_number(consumed):
            return (
                "TTM_RECOMPUTE_UNVERIFIABLE",
                f"{field_name}: rows or consumed figure are not finite numbers",
            )
        total = sum(numbers)
        scale = max(abs(float(consumed)), abs(total), 1e-9)
        if abs(float(consumed) - total) / scale > _EVIDENCE_REL_TOL:
            return (
                "TTM_RECOMPUTE_CONTRADICTED",
                f"{field_name}: the four rows sum to {total!r} but the record "
                f"says it consumed {consumed!r}",
            )
        compared += 1
        # The figure the gate itself prices from must be the figure the rows
        # support. The two can only disagree on a record whose facts were
        # rewritten after the model ran.
        if facts is not None and field_name in ("revenue", "shares_ttm"):
            priced = _get(facts, field_name)
            if _finite_number(priced):
                priced_scale = max(abs(float(priced)), abs(float(consumed)), 1e-9)
                if abs(float(priced) - float(consumed)) / priced_scale > _EVIDENCE_REL_TOL:
                    return (
                        "TTM_RECOMPUTE_CONTRADICTED",
                        f"{field_name}: facts carry {priced!r} but the evidence "
                        f"reports a consumed figure of {consumed!r}",
                    )
    if not compared:
        return (
            "TTM_RECOMPUTE_UNVERIFIABLE",
            "no field could be recomputed from the rows; the evidence proves "
            "nothing",
        )
    return None


def _window_rows_evidence_problem(
    window: Mapping[str, Any],
) -> Optional[Tuple[str, str]]:
    """Re-derive the positive quarterly requirement from the window rows (T364).

    ``blocking_codes == []`` is a serialized list a record can empty. The rows
    the window consumed travel with it, so their labels are classified here: if
    any consumed row is not positively quarterly, the window is not four
    quarters whatever the (possibly forged) audit said.
    """
    from data.ttm_integrity import classify_period_type

    non_quarterly = list(window.get("non_quarterly_window_rows") or [])
    if non_quarterly:
        return (
            "TTM_WINDOW_PERIOD_TYPE_NOT_QUARTERLY",
            f"the window audit records non-quarterly consumed rows "
            f"{[r.get('period_type') if isinstance(r, dict) else r for r in non_quarterly]!r}",
        )
    rows = window.get("window_rows")
    if not isinstance(rows, (list, tuple)) or len(rows) != 4:
        return (
            "TTM_WINDOW_PERIOD_TYPE_UNVERIFIED",
            "the window audit does not carry the four consumed rows, so the "
            "quarterly requirement cannot be re-derived",
        )
    bad = []
    for row in rows:
        row_map = _mapping(row)
        if row_map is None:
            return (
                "TTM_WINDOW_PERIOD_TYPE_UNVERIFIED",
                "a window row is not a mapping",
            )
        period_type = row_map.get("period_type")
        if classify_period_type(period_type) != "quarterly":
            bad.append({"period_end": row_map.get("period_end"),
                        "period_type": period_type})
    if bad:
        return (
            "TTM_WINDOW_PERIOD_TYPE_NOT_QUARTERLY",
            f"consumed rows without a quarterly period type: {bad!r}",
        )
    return None


def _share_count_evidence_problem(
    share: Mapping[str, Any], facts: Any = None
) -> Optional[Tuple[str, str]]:
    """Re-derive the share-count check from its candidates (T364 / C).

    ``verified is True`` is a boolean. The audit also carries the consumed value
    and the authoritative candidates it was compared against, so the comparison
    is repeated here: a record that claims verification without a matching
    source value is refused, and the denominator the gate prices from must be
    the one the sources support.
    """
    consumed = share.get("consumed")
    if not _finite_number(consumed) or float(consumed) <= 0:
        return (
            "SHARE_COUNT_EVIDENCE_CONTRADICTED",
            f"the audit records no usable consumed share count ({consumed!r})",
        )
    candidates = share.get("candidates")
    if not isinstance(candidates, (list, tuple)):
        return (
            "SHARE_COUNT_EVIDENCE_MISSING",
            "the audit carries no candidate sources, so verification cannot be "
            "re-derived",
        )
    tolerance = share.get("tolerance")
    tolerance = float(tolerance) if _finite_number(tolerance) else 0.01
    matched = []
    for candidate in candidates:
        candidate_map = _mapping(candidate)
        if candidate_map is None or candidate_map.get("authoritative") is not True:
            continue
        value = candidate_map.get("value")
        if not _finite_number(value) or float(value) <= 0:
            continue
        if abs(float(value) - float(consumed)) / float(value) <= tolerance:
            matched.append(candidate_map)
    if not matched:
        return (
            "SHARE_COUNT_EVIDENCE_CONTRADICTED",
            "no authoritative source statement carries the consumed share count "
            f"{consumed!r} (candidates="
            f"{[c.get('value') for c in candidates if isinstance(c, dict) and c.get('authoritative')]!r})",
        )
    if facts is not None:
        priced = _get(facts, "shares_ttm")
        if _finite_number(priced):
            scale = max(abs(float(priced)), float(consumed), 1e-9)
            if abs(float(priced) - float(consumed)) / scale > max(tolerance, _EVIDENCE_REL_TOL):
                return (
                    "SHARE_COUNT_EVIDENCE_CONTRADICTED",
                    f"facts price {priced!r} shares but the audit verified "
                    f"{consumed!r}",
                )
    return None


def _authenticity_evidence_problem(
    raw: Mapping[str, Any], facts: Any = None
) -> Optional[Tuple[str, str]]:
    """Validate the evidence behind the authenticity booleans (T360 / F-4).

    The authenticity clauses are only as good as the data they summarise. A
    serialized record can carry ``{"ttm_construction_genuine": true}`` while its
    own provenance block says the TTM was copied from an annual statement - or
    carry no provenance at all. Neither may reach SOLVED, so the evidence is
    re-read here instead of being trusted through the booleans.

    The gate re-derives the verdict from evidence, never from a flag (T362 /
    F-4):

    * a demo/synthetic input is refused outright - it is display data, not a
      production observation, whatever source string the record carries;
    * a four-quarter construction must show its arithmetic (a successful
      recomputation), no annual evidence, no imputed consumed field, and a
      window with no blocking finding;
    * an annual fallback is refused unconditionally;
    * an unknown construction is refused: there is no serialized boolean that
      can turn "nothing says how this figure was built" into evidence.

    Returns ``(code, detail)`` for the first contradiction, or ``None``.
    """
    # Imported here, not at module scope: ``data.ttm_integrity`` pulls in
    # ``data.provenance``, and importing it while this module is still
    # initialising perturbs the evidence-context builder's import order.
    from data.ttm_integrity import (
        TTM_PROVENANCE_ANNUAL_FALLBACK,
        TTM_PROVENANCE_QUARTERLY_SUM,
    )

    evidence = _mapping(raw.get("evidence"))
    if evidence is None:
        return (
            "TTM_EVIDENCE_MISSING",
            "serialized eligibility carries no authenticity evidence block; "
            "the booleans cannot be verified",
        )
    if evidence.get("demo_input") is True:
        # Defense in depth behind the model's own cap: a demo/synthetic record
        # is not a production observation, so no serialized source string can
        # qualify it (T362 / F-4).
        return (
            "DEMO_INPUT_NOT_QUALIFIABLE",
            "the serialized evidence marks this input as demo/synthetic; it "
            "cannot support a production SOLVED claim",
        )

    provenance = _mapping(evidence.get("ttm_provenance"))
    if provenance is None:
        return ("TTM_EVIDENCE_MISSING", "no serialized TTM construction provenance")
    kind = provenance.get("kind")
    if kind == TTM_PROVENANCE_ANNUAL_FALLBACK:
        return (
            "TTM_EVIDENCE_CONTRADICTED",
            "ttm_construction_genuine claims true but the provenance records an "
            "annual fallback",
        )
    annual_evidence = list(provenance.get("annual_evidence") or [])
    if annual_evidence:
        # Annual evidence contradicts a four-quarter claim whatever ``kind``
        # says; it is the record admitting the figure came from a full year.
        return (
            "TTM_EVIDENCE_CONTRADICTED",
            f"provenance carries annual evidence {sorted(annual_evidence)}",
        )

    # T364 / F-4: production authority is acquisition, not a label. The model
    # records what the provider boundary registered for the object it valued;
    # anything that is not a live acquisition (synthetic fixture, caller-built
    # record, copy, relabelled object) is refused here even when every other
    # clause is satisfied by the (rewritten) data.
    acquisition = _mapping(evidence.get("acquisition"))
    if acquisition is None:
        return (
            "ACQUISITION_EVIDENCE_MISSING",
            "serialized evidence carries no acquisition record; production "
            "authority cannot be established",
        )
    # T366 / F-4.3: ``kind == "provider"`` is a string anyone can write. The
    # record must be one this process's provider boundary issued (MAC over
    # kind/provider/detail/fingerprint) and it must be sealed to the exact data
    # it was bound to - not merely claim to be.
    from data.acquisition import facts_fingerprint, verify_serialized

    acquisition_problem = verify_serialized(acquisition)
    if acquisition_problem is not None:
        return acquisition_problem
    # T368 / T367-5: a valid MAC proves *this process* issued a record; it does
    # not prove the record was issued for *this* evidence. The record carries a
    # MAC'd fingerprint of the qualification facts it was sealed to, and the
    # evidence carries the projection. Recomputed here, so a record issued for
    # dataset A cannot authorise evidence about dataset B, and a replayed record
    # or a caller-written acquisition dict fails closed.
    bound_facts = _mapping(evidence.get("qualification_facts"))
    if bound_facts is None:
        return (
            "ACQUISITION_FACTS_MISSING",
            "the evidence carries no qualification-facts projection, so the "
            "acquisition record cannot be tied to it",
        )
    recomputed = facts_fingerprint(bound_facts)
    bound = acquisition.get("facts_fingerprint")
    if not recomputed or not isinstance(bound, str) or not hmac.compare_digest(
        recomputed, bound
    ):
        return (
            "ACQUISITION_FACTS_MISMATCH",
            "the qualification facts in the evidence are not the ones the "
            "acquisition record was sealed to",
        )

    share = _mapping(evidence.get("share_count"))
    if share is None:
        return (
            "SHARE_COUNT_EVIDENCE_MISSING",
            "no serialized share-count verification",
        )
    if share.get("verified") is not True:
        return (
            "SHARE_COUNT_EVIDENCE_CONTRADICTED",
            "share_count_value_verified claims true but the audit verdict is "
            f"{share.get('verified')!r}",
        )
    if kind != TTM_PROVENANCE_QUARTERLY_SUM:
        # No serialized flag can rescue an unproven construction (T362 / F-4).
        return (
            "TTM_EVIDENCE_CONTRADICTED",
            "ttm_construction_genuine claims true but the provenance kind is "
            f"{kind!r}, not {TTM_PROVENANCE_QUARTERLY_SUM!r}",
        )

    if provenance.get("verified_against_quarters") is not True:
        return (
            "TTM_EVIDENCE_CONTRADICTED",
            "provenance claims four-quarter construction without a successful "
            "recomputation (verified_against_quarters="
            f"{provenance.get('verified_against_quarters')!r})",
        )
    recompute = _mapping(evidence.get("ttm_recompute"))
    if recompute is None or recompute.get("matches") is not True:
        return (
            "TTM_EVIDENCE_CONTRADICTED",
            "recomputation of the four quarters does not confirm the figure "
            f"(matches={None if recompute is None else recompute.get('matches')!r})",
        )
    # T364 / C: ``matches is True`` is a serialized boolean. Recompute the sum
    # from the rows the evidence carries and compare it with the figure the
    # record says was consumed. A forged flag now has to forge arithmetic too.
    recompute_problem = _recompute_evidence_problem(recompute, facts)
    if recompute_problem is not None:
        return recompute_problem
    window = _mapping(evidence.get("ttm_window"))
    if window is None:
        return (
            "TTM_EVIDENCE_MISSING",
            "no serialized TTM window audit",
        )
    window_problem = _window_rows_evidence_problem(window)
    if window_problem is not None:
        return window_problem
    blocking = list(window.get("blocking_codes") or [])
    if blocking:
        return (
            "TTM_WINDOW_BLOCKING",
            f"window audit carries blocking findings {blocking}",
        )
    if window.get("label_contradicts_window") is True:
        return (
            "TTM_PERIOD_LABEL_CONTRADICTS_WINDOW",
            "the TTM period label claims a later period than the audited "
            f"window ({window.get('ttm_period_end')!r} vs "
            f"{window.get('audited_window_end')!r})",
        )
    ambiguous_rows = list(window.get("ambiguous_period_rows") or [])
    if ambiguous_rows:
        return (
            "TTM_PERIOD_METADATA_AMBIGUOUS",
            f"newer rows carry consumed values with an unreadable period type: "
            f"{ambiguous_rows}",
        )
    omitted = list(window.get("omitted_quarters") or [])
    if omitted:
        return (
            "TTM_WINDOW_STALE",
            f"window omits newer available quarters {omitted}",
        )
    if int(window.get("quarters_available") or 0) < 4:
        return (
            "TTM_EVIDENCE_CONTRADICTED",
            "four-quarter construction claimed with "
            f"{window.get('quarters_available')!r} quarters available",
        )
    window_end = window.get("window_end")
    provenance_end = provenance.get("window_end")
    if (
        window_end is not None
        and provenance_end is not None
        and window_end != provenance_end
    ):
        return (
            "TTM_EVIDENCE_CONTRADICTED",
            f"window end {window_end!r} disagrees with provenance window end "
            f"{provenance_end!r}",
        )
    # T368 / T367-5: the facts block hashed correctly, but the *evidence* must
    # also describe those facts. Comparing the window rows and the consumed
    # figures against the sealed projection is what stops a genuine record for
    # dataset A travelling with self-consistent fabricated rows from dataset B.
    facts_problem = _facts_binding_problem(bound_facts, recompute, share)
    if facts_problem is not None:
        return facts_problem
    # T364 / C: last, so the clause that first contradicts a record keeps its
    # code. The comparison itself is re-derived from the candidates rather than
    # read from ``verified``.
    share_problem = _share_count_evidence_problem(share, facts)
    if share_problem is not None:
        return share_problem
    return None


def _numerical_gate(facts: Any) -> GateResult:
    raw = _mapping(_get(facts, "rd_solved_eligibility")) or _mapping(
        _get(facts, "solved_eligibility")
    )
    if raw is None:
        return _gate(
            "numerical",
            False,
            "SOLVED_ELIGIBILITY_MISSING",
            detail="no serialized SOLVED eligibility result",
        )
    passed = raw.get("passed")
    checks = _mapping(raw.get("checks")) or {}
    cagr = _get(facts, "rd_implied_revenue_cagr")
    if not _finite_number(cagr):
        return _gate(
            "numerical",
            False,
            "IMPLIED_CAGR_NON_FINITE",
            detail=f"implied_revenue_cagr={cagr!r}",
        )
    # The serialized eligibility result is diagnostic, but a contradictory
    # solver meta block is also a refusal. This is defence in depth, not a
    # replacement for the ten-clause result.
    meta = _mapping(_get(facts, "rd_solver_meta")) or {}
    if not meta:
        return _gate(
            "numerical",
            False,
            "SOLVER_META_MISSING",
            detail="no serialized solver metadata",
        )
    if meta:
        if meta.get("converged") is not True:
            return _gate(
                "numerical",
                False,
                "SOLVER_NOT_CONVERGED",
                detail="serialized solver meta does not record convergence",
            )
        if meta.get("multiple_roots") is True:
            return _gate(
                "numerical",
                False,
                "MULTIPLE_ROOTS",
                detail="serialized solver meta records multiple roots",
            )
        residual = meta.get("relative_residual")
        if not _finite_number(residual):
            return _gate(
                "numerical",
                False,
                "RESIDUAL_NON_FINITE",
                detail=f"relative_residual={residual!r}",
            )
        if float(residual) > 1e-4:
            return _gate(
                "numerical",
                False,
                "RESIDUAL_OUT_OF_TOLERANCE",
                detail=f"relative_residual={residual!r}",
            )
    # Recompute the material numerical inputs from the current facts. A
    # serialized eligibility map is diagnostic; it cannot stand in for missing
    # price/shares/revenue/solver state.
    for input_name in ("price", "shares_ttm", "revenue"):
        value = _get(facts, input_name)
        if not _finite_number(value) or float(value) <= 0:
            return _gate(
                "numerical",
                False,
                f"NUMERICAL_INPUT_MISSING:{input_name}",
                detail=f"{input_name}={value!r}",
            )
    band = _get(facts, "rd_growth_band_verdict")
    if band not in {
        GrowthBandVerdict.WITHIN_BASE_BAND.value,
        GrowthBandVerdict.OUTSIDE_BASE_BAND.value,
        GrowthBandVerdict.EXTREME_GROWTH.value,
    }:
        return _gate(
            "numerical",
            False,
            "GROWTH_BAND_NOT_SOLVING",
            detail=f"rd_growth_band_verdict={band!r}",
        )
    base_fcf = _get(facts, "rd_base_fcf")
    gap = (_mapping(_get(facts, "rd_projection_vs_reported_fcf")) or {}).get("relative_gap")
    if not _finite_number(base_fcf) or float(base_fcf) <= 0 or not _finite_number(gap):
        return _gate(
            "numerical",
            False,
            "NUMERICAL_ECONOMIC_INPUT_MISSING",
            detail=f"base_fcf={base_fcf!r} gap={gap!r}",
        )
    required = (
        "finite_price_and_shares",
        "finite_target_wacc_tg",
        "projection_inputs_ok",
        "model_applicable",
        "no_blocking_data_quality",
        "solver_converged",
        "residual_within_tolerance",
        "outputs_finite",
        "band_and_root_recorded",
        "root_independently_recomputed",
    ) + AUTHENTICITY_CLAUSES
    # T358 / B3: a record whose ten arithmetic clauses are true is not thereby
    # authentic. The data-authenticity clauses must be present *and* true: an
    # absent key is refused rather than skipped, so a record serialized before
    # these clauses existed cannot pass on the strength of the older ten.
    missing = [k for k in required if checks.get(k) is not True]
    if passed is True and not missing:
        # T360 / F-4: the booleans are a claim; the evidence behind them is
        # what the claim rests on. Re-read the serialized provenance and window
        # audit and require them to agree with the booleans. A record whose
        # authenticity flags are all True while its own evidence says "annual
        # fallback" (or carries a blocking window finding, or omits the
        # provenance altogether) is a forged record, not a solved one.
        evidence_problem = _authenticity_evidence_problem(raw, facts)
        if evidence_problem is not None:
            code, detail = evidence_problem
            return _gate("numerical", False, code, detail=detail)
        return _gate(
            "numerical",
            True,
            "NUMERICAL_GATE_PASSED",
            evidence={
                "source": "recomputed_inputs_plus_serialized_checks",
                "checks": dict(checks),
                "price": _get(facts, "price"),
                "shares_ttm": _get(facts, "shares_ttm"),
                "revenue": _get(facts, "revenue"),
            },
        )
    # T364: an authenticity clause missing from the record is a data-
    # authenticity failure, not a convergence failure. Reporting it as
    # NON_CONVERGENT would blame the solver for the input.
    code = (
        "SOLVED_ELIGIBILITY_AUTHENTICITY_FAILED"
        if missing and all(k in AUTHENTICITY_CLAUSES for k in missing)
        else "SOLVED_ELIGIBILITY_FAILED"
    )
    return _gate(
        "numerical",
        False,
        code,
        detail="; ".join(missing) or "eligibility did not pass",
        evidence={"source": "serialized", "passed": passed, "missing": missing},
    )


def _financial_gate(facts: Any, economic: GateResult) -> GateResult:
    if not economic.passed:
        return _gate(
            "financial",
            False,
            "FINANCIAL_GATE_BLOCKED_BY_ECONOMIC",
            detail=economic.detail,
        )

    raw = _mapping(_get(facts, "rd_financial_qualification"))
    if raw:
        passed = raw.get("passed")
        if passed is False:
            return _gate(
                "financial",
                False,
                "FINANCIAL_QUALIFICATION_FAILED",
                detail=str(raw.get("reason") or "financial qualification failed"),
                evidence={"source": "serialized_refusal", "passed": False},
            )
        if passed is not True:
            return _gate(
                "financial",
                False,
                "FINANCIAL_QUALIFICATION_UNKNOWN",
                detail="financial qualification is present but not an explicit pass",
                evidence={"source": "serialized", "passed": passed},
            )

    currency_verified = _get(facts, "currency_verified")
    if currency_verified is not None and currency_verified is not True:
        return _gate(
            "financial",
            False,
            "CURRENCY_MISMATCH",
            detail="currency consistency was not verified from normalized inputs",
            evidence={
                "currency": _get(facts, "currency"),
                "statement_currencies": _get(facts, "statement_currencies"),
                "evidence_currency": _get(facts, "evidence_currency"),
            },
        )
    currency = _get(facts, "currency_mismatch") or []
    if isinstance(currency, (list, tuple, set)) and currency:
        return _gate(
            "financial",
            False,
            "CURRENCY_MISMATCH",
            detail=f"mixed currencies: {sorted(map(str, currency))}",
        )
    quality = _mapping(_get(facts, "rd_fcf_base_quality")) or {}
    reason = quality.get("reason")
    if reason not in _KNOWN_FCF_QUALITY:
        return _gate(
            "financial",
            False,
            "UNKNOWN_FCF_BASE_QUALITY",
            detail=f"unrecognised FCF base quality reason {reason!r}",
            evidence={"fcf_base_quality": dict(quality)},
        )
    if reason in _BLOCKING_FCF_QUALITY:
        return _gate(
            "financial",
            False,
            "FCF_BASE_QUALITY_BLOCKING",
            detail=f"FCF base quality: {reason}",
            evidence={"fcf_base_quality": dict(quality)},
        )
    return _gate("financial", True, "FINANCIAL_GATE_PASSED")


def _evidence_gate(facts: Any) -> GateResult:
    raw = _get(facts, "rd_evidence_qualification")
    if raw is None:
        raw = _get(facts, "evidence_qualification")
    if raw is None:
        return _gate(
            "evidence",
            False,
            "EVIDENCE_MISSING",
            detail="no M1–M5 evidence qualification was serialized",
        )
    if not isinstance(raw, Mapping):
        return _gate(
            "evidence",
            False,
            "EVIDENCE_MALFORMED",
            detail=f"evidence qualification is {type(raw).__name__}, not a mapping",
        )
    status = raw.get("status")
    ok = raw.get("ok")
    status_text = str(status).strip().lower() if status is not None else ""
    if status_text in ("qualified", "qualified_evidence") and ok is True:
        return _gate(
            "evidence",
            True,
            "EVIDENCE_QUALIFIED",
            evidence={"source": raw.get("source"), "status": status},
        )
    if ok is True and status_text in ("", "ok", "passed"):
        # The M1–M4 QualifiedInputs payload carries ``ok`` without a status.
        return _gate(
            "evidence",
            True,
            "EVIDENCE_QUALIFIED",
            evidence={"source": raw.get("source"), "status": "ok"},
        )
    if status_text in ("unavailable_no_evidence", "missing_evidence", "missing"):
        return _gate(
            "evidence",
            False,
            "EVIDENCE_UNAVAILABLE",
            detail=str(raw.get("note") or status or "no evidence context"),
        )
    if status_text in ("rejected", "unresolved", "failed"):
        return _gate(
            "evidence",
            False,
            "EVIDENCE_REJECTED",
            detail=str(raw.get("note") or status),
        )
    return _gate(
        "evidence",
        False,
        "EVIDENCE_UNKNOWN_STATUS",
        detail=f"unrecognised evidence status {status!r}",
    )


def _price_gate(facts: Any) -> GateResult:
    raw = _get(facts, "price_qualification")
    status = str(raw).strip().lower() if raw is not None else ""
    basis = str(_get(facts, "valuation_basis") or "per_share").strip().lower()
    if status in ("qualified", "consistent"):
        return _gate("price_basis", True, "PRICE_BASIS_QUALIFIED")
    if status == "not_applicable":
        if basis == "enterprise":
            return _gate(
                "price_basis",
                True,
                "PRICE_BASIS_NOT_APPLICABLE_ENTERPRISE",
            )
        return _gate(
            "price_basis",
            False,
            "PRICE_BASIS_NOT_APPLICABLE",
            detail="per-share output has no applicable price basis",
        )
    if status == "unverifiable":
        return _gate(
            "price_basis",
            False,
            "PRICE_BASIS_UNVERIFIABLE",
            detail="per-share output cannot be qualified without a verified quote basis",
        )
    if status in ("blocked", "price_future", "price_stale", "share_future",
                  "evidence_untrusted"):
        return _gate(
            "price_basis",
            False,
            "PRICE_BASIS_BLOCKED",
            detail=f"price basis is {status}",
        )
    return _gate(
        "price_basis",
        False,
        "PRICE_BASIS_MISSING",
        detail="no price-basis qualification was serialized",
    )


def _eligibility_gate(facts: Any) -> GateResult:
    if bool(_get(facts, "rd_routed_out")):
        return _gate(
            "eligibility",
            False,
            "MODEL_NOT_APPLICABLE",
            detail=str(_get(facts, "rd_routed_out_reason") or "routed out"),
        )
    status = _get(facts, "rd_status")
    if status in _MODEL_NOT_APPLICABLE_STATUSES:
        return _gate(
            "eligibility",
            False,
            "MODEL_NOT_APPLICABLE",
            detail=str(status),
        )
    if status is None:
        return _gate(
            "eligibility",
            False,
            "NO_SOLVER_STATUS",
            detail="no reverse-DCF status and no routing reason",
        )
    return _gate("eligibility", True, "MODEL_ELIGIBLE")


def _stored_qualification(facts: Any) -> Optional[Mapping[str, Any]]:
    raw = _get(facts, "final_qualification")
    if raw is None:
        return None
    return raw if isinstance(raw, Mapping) else None


def evaluate_final_qualification(
    facts: Any,
    *,
    require_evidence: bool = True,
    require_price_basis: bool = True,
    trusted: Optional["TrustedQualification"] = None,
    current_identity: Optional[Mapping[str, Any]] = None,
    current_result: Any = None,
) -> FinalQualification:
    """Return the authoritative final decision for one observation.

    A serialized facts row can produce diagnostic statuses, but **never**
    ``SOLVED``. ``SOLVED`` requires a process-local ``TrustedQualification``
    issued after every gate actually executed against the model's real inputs.
    The proof is bound to a canonical fingerprint of the material inputs; a
    mutated, reused or cross-ticker payload cannot inherit it.
    """
    stored = _stored_qualification(facts)
    stored_status = None
    stored_unknown = False
    stored_malformed = False
    if _get(facts, "final_qualification") is not None and stored is None:
        stored_malformed = True
    if stored is not None:
        candidate = stored.get("final_status")
        if isinstance(candidate, str):
            if candidate in _VALID_FINAL_STATUSES:
                stored_status = candidate
            else:
                stored_unknown = True

    schema = _get(facts, "qualification_contract_version")
    if schema is None and stored is not None:
        schema = stored.get("schema_version")
    legacy = schema != FINAL_QUALIFICATION_SCHEMA

    trusted_valid = False
    trusted_error = ""
    if trusted is not None:
        try:
            if (
                type(trusted) is not TrustedQualification
                or not _is_active_execution(trusted)
            ):
                raise ValueError("trusted execution record is not active")
            if current_result is None or trusted._result_ref() is not current_result:
                raise ValueError("trusted execution record is not bound to this live result")
            if facts is not trusted._facts_object:
                raise ValueError("trusted execution requires the exact executed facts object")
            facts_fingerprint = _identity_fingerprint(facts)
            identity = current_identity
            if identity is None:
                raise ValueError("current valuation input identity is required")
            if identity is not trusted._identity_object:
                raise ValueError("trusted execution requires the exact executed identity object")
            gates = trusted.gates
            trusted_valid = (
                trusted.verify()
                and trusted.facts_fingerprint == facts_fingerprint
                and trusted.identity_fingerprint == _identity_fingerprint(identity)
                and set(gates) == {
                    "eligibility", "numerical", "economic", "financial", "evidence", "price_basis"
                }
                and all(
                    g.executed is True and g.owner == "model-execution"
                    for g in gates.values()
                )
            )
            if trusted_valid:
                # Use the exact facts that were executed, not a caller-mutated copy.
                facts = trusted.facts
            else:
                trusted_error = "TRUSTED_QUALIFICATION_PROOF_INVALID"
        except Exception as exc:  # noqa: BLE001 - hostile proof is a refusal
            trusted_error = f"TRUSTED_QUALIFICATION_PROOF_INVALID: {type(exc).__name__}"
    # A serialized/sealed payload is deliberately NOT accepted as authority.
    # Only the in-process ``TrustedQualification`` capability can authorize
    # SOLVED; a cached record is always recomputed (and therefore unqualified
    # unless a live trusted proof is supplied by the model-execution path).

    if not trusted_valid:
        economic = _economic_gate(facts)
        numerical = _numerical_gate(facts)
        financial = _financial_gate(facts, economic)
        evidence = _evidence_gate(facts)
        price = _price_gate(facts)
        eligibility = _eligibility_gate(facts)
        gates = {
            "eligibility": eligibility,
            "numerical": numerical,
            "economic": economic,
            "financial": financial,
            "evidence": evidence,
            "price_basis": price,
        }

    status = _get(facts, "rd_status")
    if hasattr(status, "value"):
        status = status.value
    fetch_error = _get(facts, "fetch_error")
    blockers: list[str] = []

    if fetch_error:
        final = FinalStatus.DATA_ERROR.value
        blockers.append("FETCH_ERROR")
    elif bool(_get(facts, "rd_routed_out")) or status in _MODEL_NOT_APPLICABLE_STATUSES:
        final = FinalStatus.MODEL_NOT_APPLICABLE.value
        routed_reason = _get(facts, "rd_routed_out_reason") or status or "routed out"
        blockers.append(f"MODEL_NOT_APPLICABLE: {routed_reason}")
    elif status is None:
        final = FinalStatus.DATA_ERROR.value
        blockers.append("NO_SOLVER_STATUS")
    elif (_get(facts, "currency_mismatch") or []):
        final = FinalStatus.DATA_ERROR.value
        blockers.append("CURRENCY_MISMATCH")
    elif status == "No Solution In Range":
        final = FinalStatus.NO_SOLUTION.value
        blockers.append("NO_SOLUTION")
    elif status == "Multiple Roots In Range":
        final = FinalStatus.MULTIPLE_ROOTS.value
        blockers.append("MULTIPLE_ROOTS")
    elif status in _NON_CONVERGENT_SOLVER_STATUSES:
        final = FinalStatus.NON_CONVERGENT.value
        blockers.append("NON_CONVERGENT")
    elif status == "Approximate":
        final = FinalStatus.APPROXIMATE.value
        blockers.append("APPROXIMATE")
    elif status in ("Share Basis Unverified", "Price Basis Unverified"):
        final = FinalStatus.SHARE_BASIS_BLOCKED.value
        blockers.append(f"SHARE_BASIS_BLOCKED({status})")
    elif status == SolverStatus.DATA_AUTHENTICITY_UNVERIFIED.value:
        # T357 / T358: the statements, the share count, the bridge, or the TTM
        # they were summed into cannot support the solve. A data failure with a
        # name - never an unknown status.
        final = FinalStatus.DATA_ERROR.value
        blockers.append("DATA_AUTHENTICITY_UNVERIFIED")
    elif status in _DATA_ERROR_SOLVER_STATUSES:
        final = FinalStatus.DATA_ERROR.value
        blockers.append(f"SOLVER_DATA_ERROR({status})")
    elif status == "Solved":
        band = _get(facts, "rd_growth_band_verdict")
        if hasattr(band, "value"):
            band = band.value
        if band in _OUTSIDE_BANDS:
            final = FinalStatus.OUT_OF_BAND.value
            blockers.append("OUTSIDE_ECONOMIC_BAND")
        elif band == GrowthBandVerdict.DATA_QUALITY_WARNING.value:
            final = FinalStatus.DATA_QUALITY_WARNING.value
            blockers.append("DATA_QUALITY_WARNING")
        elif band not in _SOLVING_BANDS:
            final = FinalStatus.DATA_ERROR.value
            blockers.append("NON_SOLVING_GROWTH_BAND")
        elif gates["price_basis"].reason_code == "PRICE_BASIS_BLOCKED":
            final = FinalStatus.DATA_ERROR.value
            blockers.append(f"{gates['price_basis'].reason_code}: price basis is blocked")
        elif not gates["numerical"].passed:
            if (
                gates["numerical"].reason_code == "SOLVED_ELIGIBILITY_MISSING"
                and not gates["economic"].passed
            ):
                final = FinalStatus.DATA_ERROR.value
                blockers.append(gates["economic"].reason_code)
            elif legacy and gates["numerical"].reason_code in (
                "SOLVED_ELIGIBILITY_MISSING",
                "SOLVER_META_MISSING",
            ):
                final = FinalStatus.LEGACY_UNQUALIFIED.value
            elif gates["numerical"].reason_code == "MULTIPLE_ROOTS":
                final = FinalStatus.MULTIPLE_ROOTS.value
            elif gates["numerical"].reason_code.startswith("NUMERICAL_INPUT_MISSING") or gates["numerical"].reason_code in (
                "NUMERICAL_ECONOMIC_INPUT_MISSING",
                "GROWTH_BAND_NOT_SOLVING",
            ):
                final = FinalStatus.UNQUALIFIED.value
            elif gates["numerical"].reason_code == (
                "SOLVED_ELIGIBILITY_AUTHENTICITY_FAILED"
            ):
                final = FinalStatus.DATA_ERROR.value
            elif gates["numerical"].reason_code in (
                "SOLVER_NOT_CONVERGED",
                "RESIDUAL_OUT_OF_TOLERANCE",
                "SOLVED_ELIGIBILITY_FAILED",
                "SOLVER_META_MISSING",
            ):
                final = FinalStatus.NON_CONVERGENT.value
            else:
                final = FinalStatus.DATA_ERROR.value
            blockers.append(gates["numerical"].reason_code)
        elif not gates["economic"].passed:
            final = (
                FinalStatus.UNQUALIFIED.value
                if gates["economic"].reason_code == "ECONOMIC_EVIDENCE_MISSING"
                else FinalStatus.DATA_ERROR.value
            )
            blockers.append(gates["economic"].reason_code)
        elif not gates["financial"].passed:
            final = FinalStatus.DATA_ERROR.value
            blockers.append(gates["financial"].reason_code)
        elif require_evidence and not gates["evidence"].passed:
            final = (
                FinalStatus.LEGACY_UNQUALIFIED.value
                if legacy
                else FinalStatus.UNQUALIFIED.value
            )
            blockers.append(gates["evidence"].reason_code)
        elif require_price_basis and not gates["price_basis"].passed:
            final = (
                FinalStatus.LEGACY_UNQUALIFIED.value
                if legacy
                else FinalStatus.UNQUALIFIED.value
            )
            blockers.append(gates["price_basis"].reason_code)
        elif legacy:
            final = FinalStatus.LEGACY_UNQUALIFIED.value
            blockers.append("LEGACY_SCHEMA")
        else:
            final = FinalStatus.SOLVED.value
    else:
        final = FinalStatus.DATA_ERROR.value
        blockers.append("UNKNOWN_SOLVER_STATUS")

    if final == FinalStatus.SOLVED.value and not trusted_valid:
        final = FinalStatus.UNQUALIFIED.value
        blockers.append(trusted_error or "UNTRUSTED_SERIALIZED_QUALIFICATION")
    if stored_malformed:
        blockers.append("STORED_QUALIFICATION_MALFORMED")
        if final == FinalStatus.SOLVED.value:
            final = FinalStatus.UNQUALIFIED.value
    if stored_unknown:
        blockers.append("STORED_FINAL_STATUS_UNKNOWN")
        if final == FinalStatus.SOLVED.value:
            final = FinalStatus.UNQUALIFIED.value
    if stored_status is not None:
        if stored_status != FinalStatus.SOLVED.value and final == FinalStatus.SOLVED.value:
            blockers.append("STORED_FINAL_STATUS_BLOCK")
            final = stored_status
        elif stored_status == FinalStatus.SOLVED.value and final != FinalStatus.SOLVED.value:
            blockers.append("STORED_FINAL_STATUS_CONFLICT")
        elif stored_status != final:
            blockers.append("STORED_FINAL_STATUS_MISMATCH")
            if stored_status != FinalStatus.UNQUALIFIED.value:
                # A cached blocking verdict is never upgraded by a later
                # diagnostic pass. (An UNQUALIFIED cache does not override a
                # more specific current refusal.)
                blockers.append("STORED_FINAL_STATUS_BLOCK")
                final = stored_status

    for gate in gates.values():
        if not gate.passed and gate.reason_code not in blockers:
            if final != FinalStatus.SOLVED.value:
                blockers.append(gate.reason_code)

    try:
        fingerprint = qualification_input_fingerprint(facts)
    except IdentityError:
        # A non-finite or unsupported material input cannot be represented,
        # so it cannot be qualified. Fail closed rather than raising out of the
        # report/status layer.
        fingerprint = None
        blockers.append("MATERIAL_INPUT_UNREPRESENTABLE")
        if final == FinalStatus.SOLVED.value:
            final = FinalStatus.DATA_ERROR.value
    qualification = FinalQualification(
        schema_version=FINAL_QUALIFICATION_SCHEMA,
        solver_status=status if isinstance(status, str) else None,
        final_status=final,
        gates=gates,
        blocking_reasons=tuple(dict.fromkeys(blockers)),
        legacy=legacy,
        diagnostics={
            "stored_final_status": stored_status,
            "stored_final_status_unknown": stored_unknown,
            "stored_qualification_present": stored is not None,
            "require_evidence": require_evidence,
            "require_price_basis": require_price_basis,
            "trusted_proof": trusted_valid,
            "trusted_error": trusted_error,
        },
        trusted=bool(trusted_valid and final == FinalStatus.SOLVED.value),
        input_fingerprint=fingerprint,
    )
    if qualification.trusted:
        object.__setattr__(qualification, "proof", _final_mac(qualification))
    return qualification


def evidence_qualification_from_context(context: Any) -> Dict[str, Any]:
    """Convert the M1–M4 ``ValuationEvidenceContext`` into a gate payload."""
    try:
        from analysis.valuation_qualification import qualify_valuation_inputs

        qualified = qualify_valuation_inputs(context)
        return {
            "status": "QUALIFIED" if qualified.ok else "REJECTED",
            "ok": bool(qualified.ok),
            "source": "M1-M4",
            "currency": getattr(context, "currency", None),
            "inputs": qualified.as_dict(),
        }
    except Exception as exc:  # noqa: BLE001 - evidence failure is a refusal
        return {
            "status": "REJECTED",
            "ok": False,
            "source": "M1-M4",
            "note": f"evidence qualification failed: {type(exc).__name__}: {exc}",
        }


def evidence_qualification_from_snapshot(
    snapshot: Any,
    *,
    ticker: Any,
    required: Sequence[str] = ("revenue", "shares_outstanding", "free_cash_flow"),
) -> Dict[str, Any]:
    """Convert an M5 ``QualifiedSnapshot`` capability into a gate payload.

    ``ticker`` is the independently supplied current valuation target (never
    derived from the snapshot). It is forwarded to ``require_qualified`` so this
    function enforces the security-identity boundary even when called directly,
    without the builder running first.
    """
    try:
        from analysis.historical_evidence_snapshot import require_qualified

        payload = getattr(snapshot, "payload", None)
        if payload is None:
            raise TypeError("not a QualifiedSnapshot")
        _target_ticker = str(ticker or "").strip().upper()
        if not _target_ticker:
            # Never silently skip identity: a missing/invalid current target
            # ticker fails closed for ticker-specific qualification.
            raise ValueError("target ticker required")
        facts = require_qualified(
            snapshot,
            cutoff=payload.cutoff,
            entity_cik=payload.entity_cik,
            ticker=_target_ticker,
        )
        by_name = {fact.name: fact for fact in facts}
        missing = [name for name in required if name not in by_name]
        if missing:
            return {
                "status": "MISSING_EVIDENCE",
                "ok": False,
                "source": "M5",
                "missing": missing,
            }
        return {
            "status": "QUALIFIED",
            "ok": True,
            "source": "M5",
            "fingerprint": payload.fingerprint(),
            "inputs": {name: by_name[name].as_dict() for name in required},
        }
    except Exception as exc:  # noqa: BLE001 - a capability failure is a refusal
        return {
            "status": "REJECTED",
            "ok": False,
            "source": "M5",
            "note": f"qualified snapshot rejected: {type(exc).__name__}: {exc}",
        }


def _execute_trusted_gates(facts: Dict[str, Any]) -> Dict[str, GateResult]:
    """Execute the mandatory gates against model-produced facts.

    This function is called only by ``attach_result_final_qualification`` after
    it has checked that ``result`` carries a trusted model identity. The returned
    GateResults are marked as executed by the model-execution owner; a caller
    cannot turn a serialized mapping into this shape.
    """
    economic = _economic_gate(facts)
    numerical = _numerical_gate(facts)
    financial = _financial_gate(facts, economic)
    evidence = _evidence_gate(facts)
    price = _price_gate(facts)
    eligibility = _eligibility_gate(facts)
    raw = {
        "eligibility": eligibility,
        "numerical": numerical,
        "economic": economic,
        "financial": financial,
        "evidence": evidence,
        "price_basis": price,
    }
    return {
        name: GateResult(
            name=gate.name,
            passed=gate.passed,
            reason_code=gate.reason_code,
            detail=gate.detail,
            evidence=dict(gate.evidence),
            owner="model-execution",
            executed=True,
        )
        for name, gate in raw.items()
    }


def _config_diagnostic_version() -> str:
    """Human-readable digest of the actual reverse-DCF configuration.

    The identity fingerprint already binds the full config; this field is the
    diagnostic label. It must not be a hardcoded literal.
    """
    try:
        from analysis.valuation_input_identity import _configuration_identity

        config = _configuration_identity()
        return "cfg-" + _identity_fingerprint(config)[:12]
    except Exception:  # noqa: BLE001 - an unavailable config is not a pass
        return "CONFIG_IDENTITY_UNAVAILABLE"


def _attach_result_final_qualification(
    result: Any,
    data: Any,
    *,
    valuation_cutoff: Any = None,
    qualification_context: Any = None,
    qualified_snapshot: Any = None,
    _execution: Optional["TrustedQualification"] = None,
) -> Optional[FinalQualification]:
    """Attach the final decision to a Reverse DCF result's public breakdown.

    The model's ``status`` remains the mathematical solver status. The
    authoritative production status is ``breakdown["final_qualification"]`` and
    ``breakdown["final_status"]``.
    """
    breakdown = getattr(result, "breakdown", None)
    if not isinstance(breakdown, dict):
        return None
    previous_execution = getattr(result, "_qualification_execution", None)
    if previous_execution is not None and previous_execution is not _execution:
        _deactivate_execution(previous_execution)
    # T27: evidence is not accepted merely because revenue/shares/FCF match.
    # The builder binds the context/snapshot to the caller's target CIK and
    # cutoff before the evidence gate can see it.
    try:
        from analysis.evidence_context_builder import build_qualification_context

        built = build_qualification_context(
            data,
            cutoff=valuation_cutoff,
            qualification_context=qualification_context,
            qualified_snapshot=qualified_snapshot,
            target_cik=getattr(data, "cik", None),
            target_ticker=(
                getattr(data, "ticker", None)
                or getattr(getattr(data, "market", None), "ticker", None)
            ),
            target_share_basis=getattr(
                getattr(result, "share_count", None), "basis", None
            ),
        )
    except Exception as exc:  # noqa: BLE001 - builder failure is a refusal
        built = None
        evidence = {
            "status": "REJECTED",
            "ok": False,
            "source": "builder",
            "note": f"evidence builder failed: {type(exc).__name__}: {exc}",
        }
    if built is not None:
        if built.context is not None:
            evidence = evidence_qualification_from_context(built.context)
        elif built.snapshot is not None:
            evidence = evidence_qualification_from_snapshot(
                built.snapshot,
                ticker=(
                    getattr(data, "ticker", None)
                    or getattr(getattr(data, "market", None), "ticker", None)
                ),
            )
        elif built.status == "QUALIFIED":
            evidence = {"status": "QUALIFIED", "ok": True, "source": "builder"}
        else:
            evidence = {
                "status": (
                    "UNAVAILABLE_NO_EVIDENCE"
                    if built.status == "UNAVAILABLE_NO_EVIDENCE"
                    else "REJECTED"
                ),
                "ok": False,
                "source": "builder",
                "note": "; ".join(built.reasons) or built.status,
            }
    breakdown["evidence_qualification"] = evidence

    try:
        from analysis.price_basis_qualification import output_qualification

        price = output_qualification(
            data, valuation_cutoff=valuation_cutoff
        ).value
    except Exception:  # noqa: BLE001 - an uncomputable basis is unqualified
        price = None

    status = getattr(getattr(result, "status", None), "value", None)
    market = getattr(data, "market", None)
    ttm = getattr(data, "ttm", None)
    try:
        from analysis.evidence_context_builder import currency_consistency

        currency_check = currency_consistency(data, qualification_context)
    except Exception as exc:  # noqa: BLE001 - currency failure is a refusal
        currency_check = {
            "ok": False,
            "market_currency": None,
            "statement_currencies": [],
            "evidence_currency": None,
            "errors": [f"CURRENCY_CHECK_ERROR:{type(exc).__name__}"],
        }
    facts = {
        "ticker": getattr(market, "ticker", None) or getattr(data, "ticker", None),
        "rd_status": status,
        "rd_routed_out": False,
        "rd_growth_band_verdict": breakdown.get("growth_band_verdict"),
        "rd_solver_meta": breakdown.get("solver_meta") or {},
        "rd_implied_revenue_cagr": breakdown.get("implied_revenue_cagr"),
        "rd_base_fcf": breakdown.get("base_fcf"),
        "rd_projection_vs_reported_fcf": breakdown.get("projection_vs_reported_fcf") or {},
        "rd_economic_validity": breakdown.get("economic_validity") or {},
        "rd_solved_eligibility": breakdown.get("solved_eligibility") or {},
        "rd_evidence_qualification": evidence,
        "rd_financial_qualification": breakdown.get("financial_qualification") or {},
        "rd_fcf_base_quality": breakdown.get("fcf_base_quality") or {},
        "price_qualification": price,
        "price": getattr(market, "current_price", None),
        "shares_ttm": getattr(ttm, "shares_outstanding", None),
        "revenue": getattr(ttm, "revenue", None),
        "currency": currency_check.get("market_currency"),
        "statement_currencies": list(currency_check.get("statement_currencies") or []),
        "evidence_currency": currency_check.get("evidence_currency"),
        "currency_verified": bool(currency_check.get("ok")),
        "currency_mismatch": list(currency_check.get("errors") or []),
        "valuation_cutoff": str(valuation_cutoff) if valuation_cutoff is not None else None,
        "model_version": getattr(result, "model_name", None),
        "config_version": _config_diagnostic_version(),
        "evidence_fingerprint": (
            evidence.get("fingerprint") if isinstance(evidence, Mapping) else None
        ),
        "qualification_contract_version": FINAL_QUALIFICATION_SCHEMA,
    }
    # T27: the proof commits to the complete normalized input identity, not a
    # selected post-solve field list.
    try:
        from analysis.valuation_input_identity import build_valuation_input_identity

        valuation_identity = build_valuation_input_identity(
            data,
            result,
            valuation_cutoff=valuation_cutoff,
            qualification_context=qualification_context,
            qualified_snapshot=qualified_snapshot,
            evidence_qualification=evidence,
            contract_version=FINAL_QUALIFICATION_SCHEMA,
        )
        facts["valuation_input_identity"] = valuation_identity
    except Exception:
        # Unrepresentable inputs cannot be qualified; leave no identity.
        valuation_identity = None

    # Only the exact result object registered by the controlled ``run`` path
    # may mint authority. A copied ModelIdentity, a SimpleNamespace, or a
    # shallow/deep copy is not registered.
    trusted = None
    execution = _execution
    if (
        valuation_identity is not None
        and type(execution) is TrustedQualification
        and execution._result_ref() is result
        and execution._used is False
    ):
        try:
            trusted = _execute_and_issue(
                facts, valuation_identity, result, execution=execution
            )
        except Exception:  # noqa: BLE001 - no trusted proof -> no SOLVED
            trusted = None
    try:
        qualification = evaluate_final_qualification(
            facts,
            trusted=trusted,
            current_identity=valuation_identity,
            current_result=result,
        )
    except Exception:
        if trusted is not None:
            object.__setattr__(execution, "_used", True)
            _deactivate_execution(execution)
        raise
    if trusted is not None:
        object.__setattr__(execution, "_used", True)
    previous_execution = getattr(result, "_qualification_execution", None)
    if previous_execution is not None and previous_execution is not execution:
        _deactivate_execution(previous_execution)
    object.__setattr__(result, "_qualification_context", qualification_context)
    object.__setattr__(result, "_qualified_snapshot", qualified_snapshot)
    object.__setattr__(result, "_qualification_cutoff", valuation_cutoff)
    object.__setattr__(result, "_qualification_evidence", evidence)
    breakdown["final_qualification"] = qualification.as_dict()
    breakdown["final_status"] = qualification.final_status
    breakdown["qualification_input_fingerprint"] = qualification.input_fingerprint
    breakdown["qualification_input_identity"] = dict(facts)
    object.__setattr__(result, "_qualification_authority", trusted)
    object.__setattr__(result, "_qualification_execution", execution if trusted is not None else None)
    object.__setattr__(result, "_final_qualification", qualification)
    return qualification


def attach_result_final_qualification(
    result: Any,
    data: Any,
    *,
    valuation_cutoff: Any = None,
    qualification_context: Any = None,
    qualified_snapshot: Any = None,
) -> Optional[FinalQualification]:
    """Public diagnostic attachment. It can never authorize SOLVED.

    Only ``_finalize_result`` (the controlled model-execution finalizer) can
    supply the private execution record.
    """
    return _attach_result_final_qualification(
        result,
        data,
        valuation_cutoff=valuation_cutoff,
        qualification_context=qualification_context,
        qualified_snapshot=qualified_snapshot,
        _execution=None,
    )


def _finalize_result(
    result: Any,
    data: Any,
    *,
    valuation_cutoff: Any = None,
    qualification_context: Any = None,
    qualified_snapshot: Any = None,
    _execution_token: Any = None,
) -> Optional[FinalQualification]:
    """Controlled model-execution finalizer: consumes one live result lease."""
    _consume_result_execution(result, _execution_token)
    return _attach_result_final_qualification(
        result,
        data,
        valuation_cutoff=valuation_cutoff,
        qualification_context=qualification_context,
        qualified_snapshot=qualified_snapshot,
        _execution=_new_execution_record(result),
    )


def _demote_serialized_result(result: Any, qualification: "FinalQualification") -> "FinalQualification":
    """Make the display snapshot agree with the authoritative decision.

    ``breakdown["final_status"]`` is a convenience snapshot, not authority. When
    the live revalidation refuses a formerly-SOLVED result, the snapshot must not
    keep advertising SOLVED to serialized consumers.
    """
    if qualification.final_status != FinalStatus.SOLVED.value:
        breakdown = getattr(result, "breakdown", None)
        if isinstance(breakdown, dict):
            if breakdown.get("final_status") == FinalStatus.SOLVED.value:
                breakdown["final_status"] = "UNQUALIFIED"
            breakdown["final_status_authoritative"] = False
    return qualification


def validate_current_result_qualification(
    result: Any,
    data: Any,
    *,
    valuation_cutoff: Any = None,
) -> "FinalQualification":
    """Revalidate a result's SOLVED claim against the *current* inputs.

    A valid HMAC proves the historical execution; it does not prove that the
    caller has not changed price, shares, statements, currency, cutoff, result
    payload or evidence since. This rebuilds the current identity and requires
    it to match the executed record exactly.
    """
    breakdown = getattr(result, "breakdown", None)
    facts = (
        breakdown.get("qualification_input_identity")
        if isinstance(breakdown, dict)
        else None
    )
    if not isinstance(facts, Mapping):
        return _demote_serialized_result(result, evaluate_final_qualification({}))
    authority = getattr(result, "_qualification_authority", None)
    stored = getattr(result, "_final_qualification", None)
    try:
        active = (
            type(authority) is TrustedQualification
            and _is_active_execution(authority)
            and authority._used
            and authority._result_ref() is result
            and authority.verify()
            and authority.facts_fingerprint == _identity_fingerprint(facts)
        )
    except Exception:  # noqa: BLE001
        active = False
    if not active or stored is None or getattr(stored, "final_status", None) != FinalStatus.SOLVED.value:
        return _demote_serialized_result(result, evaluate_final_qualification(facts))
    try:
        from analysis.valuation_input_identity import build_valuation_input_identity

        cutoff = getattr(result, "_qualification_cutoff", valuation_cutoff)
        current_identity = build_valuation_input_identity(
            data,
            result,
            valuation_cutoff=cutoff,
            qualification_context=getattr(result, "_qualification_context", None),
            qualified_snapshot=getattr(result, "_qualified_snapshot", None),
            evidence_qualification=facts.get("rd_evidence_qualification"),
            contract_version=FINAL_QUALIFICATION_SCHEMA,
        )
        if authority.identity_fingerprint == _identity_fingerprint(current_identity):
            # The record was executed against these exact facts and this exact
            # current identity; the stored gates are the executed gates.
            return _demote_serialized_result(result, stored)
    except Exception:  # noqa: BLE001 - a revalidation failure is a refusal
        pass
    return _demote_serialized_result(result, evaluate_final_qualification(facts))


__all__ = [
    "FINAL_QUALIFICATION_SCHEMA",
    "FinalStatus",
    "GateResult",
    "FinalQualification",
    "evaluate_final_qualification",
    "verify_final_qualification_dict",
    "verify_final_qualification_for_facts",
    "evidence_qualification_from_context",
    "evidence_qualification_from_snapshot",
    "attach_result_final_qualification",
    "validate_current_result_qualification",
]
