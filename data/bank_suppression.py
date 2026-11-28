"""Bank field suppression, shared by every code path that can produce a TTM.

A bank holding company has no operating-income line: what the vendor reports as
"operating income" is pre-tax income plus interest expense, which is not an
operating profit. EBITDA is then EBIT + D&A, so it inherits the same defect.

This rule used to live only in ``data.providers``, applied when a live fetch was
built and again when a cached snapshot was deserialized. That left a hole: a TTM
*recomputed* after deserialization was never suppressed, so a bank could carry an
``operating_income`` again. Keeping the rule in one place closes it - whichever
path builds a statement, it calls :func:`suppress_bank_fields`.
"""

from __future__ import annotations

from typing import Any, Dict

from data.bank_registry import BANK_HOLDING_COMPANIES

_SUPPRESSED_FIELDS = ("operating_income", "ebit", "ebitda")


def _record_suppressed_ebitda(stmt, audit: Dict[str, Any]) -> None:
    """Record a bank's ``ebitda`` before discarding it.

    For JPM the value was exactly a synthesized EBIT plus D&A, derived from a
    field that does not exist for a bank. Deleting the number without noting
    that turns an auditable defect into a silent one, so the value and its
    inputs are kept as an audit record - never as a valuation input.
    """
    if getattr(stmt, "ebitda", None) is None:
        return
    audit["ebitda"] = {
        "availability": "NOT_APPLICABLE",
        "origin_type": "DERIVED",
        "derivation_status": "INVALID_INPUT",
        "reason": "EBITDA derived from invalid bank EBIT",
        "input_fields": ["ebit", "depreciation_amortization"],
        "suppressed_value": float(stmt.ebitda),
    }


def _stamp_bank_suppression(stmt) -> None:
    """Mark the suppressed fields ``NOT_APPLICABLE`` / ``INVALID`` in provenance."""
    from data.provenance import DataAvailability, FieldProvenance

    prov_map = getattr(stmt, "field_provenance", None)
    if prov_map is None:
        prov_map = {}
        stmt.field_provenance = prov_map

    for name in ("operating_income", "ebit"):
        prov_map[name] = FieldProvenance(
            availability=DataAvailability.NOT_APPLICABLE,
            origin_type=None,
            source_provider="yahoo",
            source_field=name,
        )
    prov_map["ebitda"] = FieldProvenance(
        availability=DataAvailability.INVALID,
        origin_type=None,
        source_provider="yahoo",
        source_field="ebitda",
        derivation_method="EBIT_PLUS_DA",
        input_fields=["ebit", "depreciation_amortization"],
    )


def is_bank(ticker: str) -> bool:
    return bool(ticker) and ticker.upper() in BANK_HOLDING_COMPANIES


def suppress_bank_fields(stmt) -> bool:
    """Suppress the three bank-inapplicable fields on one statement.

    Returns ``True`` if any field actually carried a value, so a caller can tell
    "nothing to do" from "suppressed something".
    """
    if stmt is None:
        return False
    had_value = any(getattr(stmt, f, None) is not None for f in _SUPPRESSED_FIELDS)
    audit = getattr(stmt, "suppression_audit", None)
    if audit is None:
        audit = {}
        stmt.suppression_audit = audit
    _record_suppressed_ebitda(stmt, audit)
    stmt.operating_income = None
    stmt.ebit = None
    stmt.ebitda = None
    _stamp_bank_suppression(stmt)
    return had_value


def apply_to_financial_data(data) -> bool:
    """Suppress across TTM and every annual/quarterly statement. Bank-only."""
    if data is None or not is_bank(getattr(data, "ticker", "")):
        return False
    changed = False
    for stmt in [getattr(data, "ttm", None),
                 *(getattr(data, "annual_income", None) or []),
                 *(getattr(data, "quarterly_income", None) or [])]:
        if suppress_bank_fields(stmt):
            changed = True
    return changed
