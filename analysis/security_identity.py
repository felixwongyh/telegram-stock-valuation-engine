"""T82 — explicit, validated security identity contract.

A ticker string is **not** independent proof of a security's identity: the same
issuer can list several share classes, and the same ticker text can mean
different securities across venues. This module makes the *level* of identity
verification explicit so a downstream gate can fail closed instead of treating a
bare ticker as a verified security.

Levels (``SecurityIdentityStatus``):
- ``VERIFIED``    — ticker **and** issuer CIK **and** share class, each sourced.
- ``ISSUER_ONLY`` — issuer CIK but no share class. CIK identifies the *issuer*,
                    not a share class, so it is not a security identity.
- ``TICKER_ONLY`` — only a provider ticker. Not independent proof.
- ``AMBIGUOUS``   — conflicting evidence (ticker/CIK disagree).
- ``ABSENT``      — nothing usable supplied.

Nothing here invents a CIK/CUSIP/ISIN/FIGI or maps share classes. Tickers are
normalized upper/strip only — suffixes (``0700.HK``) and leading zeros
(``00700``) are preserved and never coerced to integers.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional, Tuple


class SecurityIdentityStatus(str, Enum):
    VERIFIED = "verified"
    ISSUER_ONLY = "issuer_only"
    TICKER_ONLY = "ticker_only"
    AMBIGUOUS = "ambiguous"
    ABSENT = "absent"


def normalize_ticker(value: Any) -> str:
    """Upper/strip only. Preserves suffix + leading zeros; never int-coerces."""
    return str(value or "").strip().upper()


def looks_like_ticker(raw: str) -> bool:
    text = normalize_ticker(raw)
    if not (1 <= len(text) <= 12):
        return False
    return all(ch.isalnum() or ch in ".-" for ch in text)


@dataclass(frozen=True)
class SecurityIdentity:
    """An auditable security-identity record (never a bare ticker)."""

    identifier_type: str
    original_ticker: str
    normalized_ticker: str
    issuer_cik: Optional[str]
    share_class: Optional[str]
    source: str
    provenance: Dict[str, Any]
    validation_status: SecurityIdentityStatus
    reasons: Tuple[str, ...] = ()

    def is_verified(self) -> bool:
        return self.validation_status is SecurityIdentityStatus.VERIFIED

    def as_dict(self) -> Dict[str, Any]:
        return {
            "identifier_type": self.identifier_type,
            "original_ticker": self.original_ticker,
            "normalized_ticker": self.normalized_ticker,
            "issuer_cik": self.issuer_cik,
            "share_class": self.share_class,
            "source": self.source,
            "provenance": dict(self.provenance),
            "validation_status": self.validation_status.value,
            "reasons": list(self.reasons),
        }


def build_security_identity(
    *,
    original_ticker: Any,
    normalized_ticker: Any = None,
    issuer_cik: Any = None,
    share_class: Any = None,
    source: str = "",
    provenance: Optional[Dict[str, Any]] = None,
    conflicting_ticker: Any = None,
    conflicting_cik: Any = None,
) -> SecurityIdentity:
    """Build the identity record at the highest level the evidence supports.

    ``VERIFIED`` requires ticker + issuer CIK + share class. CIK alone yields
    ``ISSUER_ONLY``; a bare ticker yields ``TICKER_ONLY``; disagreeing
    ticker/CIK evidence yields ``AMBIGUOUS``. All non-``VERIFIED`` results are
    meant to fail closed downstream.
    """
    nt = normalize_ticker(normalized_ticker if normalized_ticker is not None else original_ticker)
    cik = str(issuer_cik).strip() if issuer_cik not in (None, "") else None
    cls = str(share_class).strip() if share_class not in (None, "") else None
    prov = dict(provenance or {})
    ot = normalize_ticker(original_ticker)

    if not nt or not looks_like_ticker(nt):
        return SecurityIdentity(
            "ticker", ot, nt, cik, cls, source, prov,
            SecurityIdentityStatus.ABSENT, ("TICKER_INVALID",),
        )

    reasons = []
    if conflicting_ticker is not None and normalize_ticker(conflicting_ticker) != nt:
        reasons.append("TICKER_CONFLICT")
    if (
        conflicting_cik is not None
        and cik is not None
        and str(conflicting_cik).strip() != cik
    ):
        reasons.append("CIK_CONFLICT")
    if reasons:
        return SecurityIdentity(
            "ticker", ot, nt, cik, cls, source, prov,
            SecurityIdentityStatus.AMBIGUOUS, tuple(reasons),
        )

    if cik and cls:
        return SecurityIdentity(
            "ticker+cik+class", ot, nt, cik, cls, source, prov,
            SecurityIdentityStatus.VERIFIED,
        )
    if cik and not cls:
        return SecurityIdentity(
            "cik", ot, nt, cik, None, source, prov,
            SecurityIdentityStatus.ISSUER_ONLY, ("CIK_NOT_SHARE_CLASS",),
        )
    return SecurityIdentity(
        "ticker", ot, nt, None, None, source, prov,
        SecurityIdentityStatus.TICKER_ONLY, ("TICKER_NOT_INDEPENDENT_PROOF",),
    )


def _valid_cik(value: Any) -> bool:
    text = str(value).strip() if value not in (None, "") else ""
    return bool(text) and text.isdigit()


def _valid_share_class(value: Any) -> bool:
    return value not in (None, "") and bool(str(value).strip())


def verified_identifier(identity: Optional[SecurityIdentity]) -> Optional[str]:
    """The canonical identifier string, or ``None`` unless fully VERIFIED.

    Independently re-validates every field rather than trusting
    ``validation_status``: a directly constructed record claiming ``VERIFIED``
    with a missing/invalid issuer CIK, a blank share class, or an internally
    inconsistent ticker yields ``None``. Only a fully verified identity yields a
    non-None value, so an unverified identity can never masquerade as verified in
    ``MarketData``.
    """
    if not isinstance(identity, SecurityIdentity):
        return None
    if identity.validation_status is not SecurityIdentityStatus.VERIFIED:
        return None
    nt = identity.normalized_ticker
    if not nt or not looks_like_ticker(nt) or normalize_ticker(nt) != nt:
        return None
    if normalize_ticker(identity.original_ticker) != nt:
        return None
    if not _valid_cik(identity.issuer_cik):
        return None
    if not _valid_share_class(identity.share_class):
        return None
    return nt


__all__ = [
    "SecurityIdentity",
    "SecurityIdentityStatus",
    "build_security_identity",
    "verified_identifier",
    "normalize_ticker",
    "looks_like_ticker",
]
