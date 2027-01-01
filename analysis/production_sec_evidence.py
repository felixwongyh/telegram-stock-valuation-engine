"""T275 — production SEC evidence policy and requirement construction.

This module is the production bridge between the existing SEC fact/TTM helpers
and the T274 Reverse DCF gate. It does not introduce a second HTTP client:
Company Facts is fetched with ``SecEdgarClient.fetch_companyfacts`` and the
controlled evidence acquirer fetches through ``SecEdgarClient.fetch_raw``.

The policy is intentionally fail-closed. Production enforcement defaults to
``REQUIRED``. The explicitly labelled legacy path requires **both**
``UVE_SEC_EVIDENCE_ENFORCEMENT=DISABLED`` and
``UVE_ALLOW_LEGACY_SEC_EVIDENCE=1``. Missing, malformed, unknown or contradictory
values raise ``ProductionSecEvidenceConfigError`` and must be reported as a
refusal — a configuration error never silently disables enforcement.

There is no trustworthy in-repository production-runtime detector. The second
opt-in is therefore an explicit operator assertion, not proof that the process
is non-production. A production deployment must never set both values.

Trust limitations are unchanged: this path is process-local, does not
authenticate SEC origin, and does not authenticate Company Facts values.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Mapping, Optional, Sequence

from analysis.metric_reconciliation import ALLOWED_SEC_CONCEPTS, CanonicalMetric
from analysis.sec_evidence_acquisition import SecEvidenceAcquirer
from analysis.sec_evidence_gate import SecEvidencePolicy, SecEvidenceRequirement
from analysis.sec_trust import (
    SecTrustConfigError,
    SecTrustPolicy,
    resolve_sec_trust_policy,
)
from analysis.sec_ttm_integration import TtmIntegrationMode, select_triple_and_compose
from analysis.ttm_production_identity import (
    ProductionIssuanceContext,
    trust_bundle_from_evidence,
    ProductionRequestIdentity,
    _acquirer_state,
    _issue_test_capability,
    _payload,
)
from data.filing_facts import FilingAvailabilityPolicy, FilingFactObservation, extract_facts

ENV_SEC_EVIDENCE_ENFORCEMENT = "UVE_SEC_EVIDENCE_ENFORCEMENT"
ENV_ALLOW_LEGACY_SEC_EVIDENCE = "UVE_ALLOW_LEGACY_SEC_EVIDENCE"


class ProductionSecEvidencePolicy(str, Enum):
    REQUIRED = "REQUIRED"
    DISABLED = "DISABLED"


class ProductionSecEvidenceConfigError(RuntimeError):
    """Production SEC policy is missing, malformed or contradictory."""


class ProductionSecEvidenceUnavailable(RuntimeError):
    """The production SEC evidence chain could not build a requirement."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class ProductionSecEvidenceConfig:
    mode: ProductionSecEvidencePolicy
    raw_value: str
    legacy_allowed: bool = False
    #: T339 scaffolding: OFF or SHADOW only. REQUIRED is unreachable.
    trust_policy: SecTrustPolicy = SecTrustPolicy.OFF

    @property
    def enforced(self) -> bool:
        return self.mode is ProductionSecEvidencePolicy.REQUIRED


@dataclass(frozen=True)
class ProductionSecEvidenceBuild:
    requirement: SecEvidenceRequirement
    cik: str
    concept: str
    unit: str
    composition: Any
    fiscal_progression_ok: bool
    request_identity: ProductionRequestIdentity
    notes: tuple[str, ...] = ()
    #: Canonical trust-bundle digest bound into a production (v4) capability.
    #: Empty on the test-only issuance path, which never authorizes production.
    trust_bundle_sha256: str = ""
    #: M-1: canonical transport-policy digest used to acquire the artifacts.
    transport_policy_sha256: str = ""


#: Existing canonical revenue concept precedence (mirrors the M3 composer).
_REVENUE_CONCEPT_PRIORITY: tuple[str, ...] = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
    "SalesRevenueServicesNet",
)

_TRUTHY = {"1", "true", "yes", "on", "required", "enabled"}
_FALSY = {"0", "false", "no", "off", "disabled", "legacy"}


def load_production_sec_evidence_config(
    environ: Optional[Mapping[str, str]] = None,
) -> ProductionSecEvidenceConfig:
    """Load the explicit production policy.

    Default: ``REQUIRED``. Unknown or conflicting values raise; they never
    become the legacy path.

    A malformed or reserved trust policy (``SecTrustConfigError``) is surfaced as
    the same :class:`ProductionSecEvidenceConfigError` the Pipeline already
    refuses on, so no configuration error can escape the production pipeline as
    an unhandled exception. ``REQUIRED`` remains unreachable.
    """
    env = os.environ if environ is None else environ
    try:
        trust_policy = resolve_sec_trust_policy(env).policy
    except SecTrustConfigError as exc:
        raise ProductionSecEvidenceConfigError(
            f"SEC trust policy configuration is invalid: {exc}"
        ) from exc
    raw = str(env.get(ENV_SEC_EVIDENCE_ENFORCEMENT, "") or "").strip()
    allow_raw = str(env.get(ENV_ALLOW_LEGACY_SEC_EVIDENCE, "") or "").strip()
    allow = False
    if allow_raw:
        allow_value = allow_raw.lower()
        if allow_value in _TRUTHY:
            allow = True
        elif allow_value not in _FALSY:
            raise ProductionSecEvidenceConfigError(
                f"{ENV_ALLOW_LEGACY_SEC_EVIDENCE}={allow_raw!r} is not a boolean"
            )

    if not raw:
        if allow:
            raise ProductionSecEvidenceConfigError(
                f"{ENV_ALLOW_LEGACY_SEC_EVIDENCE} is only valid with "
                f"{ENV_SEC_EVIDENCE_ENFORCEMENT}=DISABLED"
            )
        return ProductionSecEvidenceConfig(
            ProductionSecEvidencePolicy.REQUIRED, raw, trust_policy=trust_policy
        )
    value = raw.lower()
    if value in _TRUTHY:
        if allow:
            raise ProductionSecEvidenceConfigError(
                f"{ENV_ALLOW_LEGACY_SEC_EVIDENCE} contradicts REQUIRED SEC enforcement"
            )
        return ProductionSecEvidenceConfig(
            ProductionSecEvidencePolicy.REQUIRED, raw, trust_policy=trust_policy
        )
    if value in _FALSY:
        if not allow:
            raise ProductionSecEvidenceConfigError(
                "DISABLED SEC enforcement requires the explicit non-production "
                f"opt-in {ENV_ALLOW_LEGACY_SEC_EVIDENCE}=1"
            )
        return ProductionSecEvidenceConfig(
            ProductionSecEvidencePolicy.DISABLED, raw, legacy_allowed=True,
            trust_policy=trust_policy,
        )
    raise ProductionSecEvidenceConfigError(
        f"{ENV_SEC_EVIDENCE_ENFORCEMENT}={raw!r} is not a recognised policy; "
        "use REQUIRED or DISABLED"
    )


def _resolve_cik(
    data: Any,
    *,
    ticker: str,
    cik_resolver: Optional[Callable[[str], Optional[str]]],
) -> str:
    direct = getattr(data, "cik", None)
    if direct:
        return str(direct).zfill(10)
    if cik_resolver is None:
        from data.identity_resolver import IdentityResolver

        def cik_resolver(t: str) -> Optional[str]:
            resolved = IdentityResolver().resolve(t)
            return getattr(resolved, "cik", None)

    try:
        resolved = cik_resolver(ticker)
    except Exception as exc:  # noqa: BLE001 - unresolved identity is a refusal
        raise ProductionSecEvidenceUnavailable(
            "CIK_UNRESOLVED", f"issuer CIK could not be resolved: {type(exc).__name__}"
        ) from exc
    if not resolved:
        raise ProductionSecEvidenceUnavailable("CIK_UNRESOLVED", "issuer CIK could not be resolved")
    return str(resolved).zfill(10)


def _select_revenue_concept(
    observations: Sequence[FilingFactObservation], *, currency: str
) -> tuple[str, str]:
    allowed = ALLOWED_SEC_CONCEPTS.get(CanonicalMetric.REVENUE) or frozenset()
    unit = str(currency or "USD").strip() or "USD"
    for concept in _REVENUE_CONCEPT_PRIORITY:
        if concept not in allowed:
            continue
        if any(
            str(getattr(o.provenance, "unit", "")) == unit
            and str(getattr(o.provenance, "concept", "")).split(":")[-1] == concept
            for o in observations
        ):
            return concept, unit
    raise ProductionSecEvidenceUnavailable(
        "REVENUE_CONCEPT_UNAVAILABLE",
        f"no admissible revenue concept with unit {unit!r} in SEC Company Facts",
    )


def _fiscal_progression_ok(composition: Any) -> bool:
    """True only for a structural exact-calendar or canonical signed proof.

    Thin boolean view over :func:`analysis.sec_ttm_composition.fiscal_progression_state`
    so there is a single derivation implementation.
    """
    from analysis.sec_ttm_composition import fiscal_progression_state
    return fiscal_progression_state(composition) is True


class _AcquisitionFlight:
    """One in-flight acquisition, awaited by same-key concurrent callers."""

    __slots__ = ("event", "result", "error")

    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: Any = None
        self.error: Optional[BaseException] = None


class SnapshotSecEvidenceAcquirer:
    """Memoize acquisitions for one requirement (no retry, no TOCTOU drift).

    Concurrency is per-key single-flight: exactly one thread performs the
    underlying acquisition for a key while same-key callers wait on that flight
    and receive its result (or its exception). The lock guards only bookkeeping
    and is never held across the underlying acquisition, so different keys
    acquire concurrently. Results are published atomically after success; a
    failure publishes nothing and releases waiters, so a later call may retry.
    """

    def __init__(self, base: Any) -> None:
        self._base = base
        self._cache: dict[tuple[Any, ...], Any] = {}
        self._lock = threading.Lock()
        self._inflight: dict[tuple[Any, ...], _AcquisitionFlight] = {}

    def __deepcopy__(self, memo: Any) -> "SnapshotSecEvidenceAcquirer":
        """Deepcopy-safe: the lock/events are not security state; the base
        acquirer is shared and only the memoized results are copied."""
        clone = type(self)(self._base)
        clone._cache = copy.deepcopy(self._cache, memo)
        return clone

    def __copy__(self) -> "SnapshotSecEvidenceAcquirer":
        clone = type(self)(self._base)
        clone._cache = dict(self._cache)
        return clone

    def acquire(self, cik: str, accession: str, **kwargs: Any) -> Any:
        key = (
            str(cik).zfill(10), str(accession),
            kwargs.get("expected_form"), kwargs.get("expected_filing_date"),
            kwargs.get("expected_primary_document"),
        )
        with self._lock:
            if key in self._cache:
                return self._cache[key]
            flight = self._inflight.get(key)
            owner = flight is None
            if owner:
                flight = _AcquisitionFlight()
                self._inflight[key] = flight
        if not owner:
            assert flight is not None
            flight.event.wait()
            if flight.error is not None:
                raise flight.error
            return flight.result
        assert flight is not None
        try:
            result = self._base.acquire(cik, accession, **kwargs)
        except BaseException as exc:  # noqa: BLE001 - propagate to all waiters
            with self._lock:
                self._inflight.pop(key, None)
            flight.error = exc
            flight.event.set()
            raise
        with self._lock:
            self._cache[key] = result
            self._inflight.pop(key, None)
        flight.result = result
        flight.event.set()
        return result


class _ConstituentBoundAcquirer:
    """Bind acquisition to the exact form/filing date in the composition."""

    def __init__(self, base: Any, composition: Any) -> None:
        self._base = base
        self._expected: dict[tuple[str, str], tuple[str, str]] = {}
        comp = getattr(getattr(composition, "composition", None), "composition", None)
        for constituent in getattr(comp, "constituents", ()) or ():
            cik = str(getattr(constituent, "cik", "")).zfill(10)
            accession = str(getattr(constituent, "accession_number", ""))
            filed = getattr(constituent, "filed", None)
            if not cik or not accession or filed is None:
                continue
            identity = (
                str(getattr(constituent, "form", "") or ""),
                str(filed),
            )
            previous = self._expected.get((cik, accession))
            if previous is not None and previous != identity:
                raise ProductionSecEvidenceUnavailable(
                    "CONFLICTING_CONSTITUENT_IDENTITY",
                    f"conflicting form/date metadata for {cik}/{accession}: "
                    f"{previous!r} vs {identity!r}",
                )
            self._expected[(cik, accession)] = identity

    def acquire(self, cik: str, accession: str, **kwargs: Any) -> Any:
        key = (str(cik).zfill(10), str(accession))
        expected = self._expected.get(key)
        if expected is None:
            return self._base.acquire(cik, accession, **kwargs)
        form, filed = expected
        if form:
            kwargs.setdefault("expected_form", form)
        if filed:
            kwargs.setdefault("expected_filing_date", filed)
        return self._base.acquire(cik, accession, **kwargs)


def _raw_fetch(client: Any) -> Callable[[str], bytes]:
    def fetch(url: str) -> bytes:
        bounded = getattr(client, "fetch_raw_bounded", None)
        if callable(bounded):
            from data.sec_edgar_client import DEFAULT_MAX_RAW_BYTES

            outcome = bounded(url, max_bytes=DEFAULT_MAX_RAW_BYTES)
        else:
            # Injected test doubles may predate the bounded API. The production
            # SecEdgarClient always takes the bounded branch above.
            outcome = client.fetch_raw(url)
        if not getattr(outcome, "ok", False) or getattr(outcome, "body", None) is None:
            status = getattr(getattr(outcome, "status", None), "value", "UNKNOWN")
            raise ProductionSecEvidenceUnavailable(
                "SEC_ACQUISITION_FAILED", f"SEC raw fetch failed: {status}"
            )
        return bytes(outcome.body)

    return fetch


def build_production_sec_evidence_requirement(
    data: Any,
    *,
    ticker: str,
    cutoff: datetime,
    cik_resolver: Optional[Callable[[str], Optional[str]]] = None,
    client: Any = None,
    mode: TtmIntegrationMode = TtmIntegrationMode.CURRENT,
    issuance_context: Any = None,
) -> ProductionSecEvidenceBuild:
    """Build an ENABLED requirement from actual Company Facts + filings.

    ``client`` is an injectable test seam only when the caller supplies it; the
    production call site passes ``None`` and constructs the existing
    ``SecEdgarClient``. No numeric result is returned here.
    """
    cik = _resolve_cik(data, ticker=ticker, cik_resolver=cik_resolver)
    client_was_supplied = client is not None
    if issuance_context is None:
        from analysis.ttm_production_identity import new_production_issuance_context
        issuance_context = new_production_issuance_context(
            ticker=ticker, cutoff=cutoff, metric=CanonicalMetric.REVENUE,
        )
    if type(issuance_context) is not ProductionIssuanceContext:
        raise ProductionSecEvidenceUnavailable(
            "SEC_ISSUANCE_CONTEXT_INVALID", "issuance context is not exact"
        )
    request_identity = issuance_context.request_identity
    if client is None:
        try:
            from data.sec_edgar_client import build_production_sec_client

            client = build_production_sec_client()
        except Exception as exc:  # noqa: BLE001 - no client is a refusal
            raise ProductionSecEvidenceUnavailable(
                "SEC_CLIENT_UNAVAILABLE", f"SEC client unavailable: {type(exc).__name__}"
            ) from exc
        # T356: the factory is the only production authority source. A
        # monkeypatched/duck-typed factory result must not mint a production
        # capability.
        from data.sec_edgar_client import AUTHORITY_PRODUCTION, client_authority

        if client_authority(client) != AUTHORITY_PRODUCTION:
            raise ProductionSecEvidenceUnavailable(
                "SEC_CLIENT_UNAUTHORIZED",
                "production SEC client factory returned a non-production client",
            )
    else:
        # T356: an injected client is an explicit test-only path. It must be
        # inside the seam and it always mints a test-only capability.
        from data.sec_edgar_client import (
            AUTHORITY_PRODUCTION,
            AUTHORITY_TEST,
            client_authority,
            sec_test_seam_active,
        )

        if (
            client_authority(client) not in (AUTHORITY_PRODUCTION, AUTHORITY_TEST)
            and not sec_test_seam_active()
        ):
            raise ProductionSecEvidenceUnavailable(
                "SEC_CLIENT_UNAUTHORIZED",
                "caller-supplied SEC client requires the explicit test seam",
            )

    outcome = client.fetch_companyfacts(cik)
    if not getattr(outcome, "ok", False):
        status = getattr(getattr(outcome, "status", None), "value", "UNKNOWN")
        raise ProductionSecEvidenceUnavailable(
            "SEC_COMPANYFACTS_FAILED", f"Company Facts fetch failed: {status}"
        )
    source_sha256 = str(getattr(outcome, "sha256", "") or "")
    if not source_sha256:
        raise ProductionSecEvidenceUnavailable(
            "SEC_SOURCE_DIGEST_MISSING",
            "Company Facts acquisition outcome carries no source digest",
        )
    if re.fullmatch(r"[0-9a-f]{64}", source_sha256) is None:
        raise ProductionSecEvidenceUnavailable(
            "SEC_SOURCE_DIGEST_INVALID",
            "Company Facts source digest is not 64 lowercase hex characters",
        )
    source_bytes = getattr(outcome, "body", None)
    if not isinstance(source_bytes, (bytes, bytearray)) or not source_bytes:
        raise ProductionSecEvidenceUnavailable(
            "SEC_SOURCE_BYTES_MISSING",
            "Company Facts acquisition outcome carries no exact raw bytes",
        )
    source_bytes = bytes(source_bytes)
    if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
        raise ProductionSecEvidenceUnavailable(
            "SEC_SOURCE_DIGEST_MISMATCH",
            "Company Facts source digest does not match the exact raw bytes",
        )
    try:
        payload = json.loads(source_bytes.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - malformed payload is a refusal
        raise ProductionSecEvidenceUnavailable(
            "SEC_COMPANYFACTS_INVALID", f"Company Facts payload invalid: {type(exc).__name__}"
        ) from exc

    extraction = extract_facts(
        payload,
        source_evidence_id=str(getattr(outcome, "source_id", "") or ""),
        source_sha256=source_sha256,
        expected_cik=cik,
        policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )
    observations = tuple(extraction.observations or ())
    if not observations:
        raise ProductionSecEvidenceUnavailable(
            "SEC_FACTS_UNAVAILABLE",
            "Company Facts yielded no admissible observations"
            + (f": {','.join(extraction.refused_codes())}" if extraction.refused_codes() else ""),
        )

    currency = (
        getattr(getattr(data, "ttm", None), "currency", None)
        or getattr(getattr(data, "market", None), "currency", None)
        or "USD"
    )
    concept, unit = _select_revenue_concept(observations, currency=str(currency))
    composition = select_triple_and_compose(
        observations,
        metric=CanonicalMetric.REVENUE,
        concept=concept,
        unit=unit,
        cutoff=cutoff,
        mode=mode,
    )
    if composition.composition is None:
        raise ProductionSecEvidenceUnavailable(
            "SEC_TTM_REFUSED",
            f"TTM selection/composition refused: {composition.refusal_code} "
            f"{composition.refusal_reason or ''}".strip(),
        )

    _fiscal_comp = composition.composition.composition
    fiscal_ok = _fiscal_progression_ok(_fiscal_comp)
    if not fiscal_ok:
        raise ProductionSecEvidenceUnavailable(
            "FISCAL_PROGRESSION_UNPROVEN",
            "TTM composition completed without an exact-calendar or own-filing "
            "fiscal-progression proof",
        )

    transport_policy_sha256 = ""
    if not client_was_supplied:
        transport_policy_sha256 = str(
            getattr(client, "transport_policy_sha256", "") or ""
        )
        if re.fullmatch(r"[0-9a-f]{64}", transport_policy_sha256) is None:
            raise ProductionSecEvidenceUnavailable(
                "SEC_TRANSPORT_POLICY_UNAVAILABLE",
                "production SEC client has no valid transport-policy digest",
            )
    acquirer = _ConstituentBoundAcquirer(
        SnapshotSecEvidenceAcquirer(SecEvidenceAcquirer(
            _raw_fetch(client),
            transport_policy_sha256=transport_policy_sha256,
        )),
        composition,
    )
    from analysis.sec_ttm_composition import fiscal_proof_digest
    _proof_digest = fiscal_proof_digest(
        getattr(_fiscal_comp, "fiscal_progression_proof", None)
    )
    # Production issuance binds a trust bundle over the artifacts the Gate will
    # independently re-derive. The acquisition goes through the same memoizing
    # acquirer the Gate uses, so both sides observe one acquisition (no TOCTOU)
    # while each computes the digest itself. A failure here is a refusal: a
    # capability is never minted over a partial artifact set.
    bundle_digest = ""
    if not client_was_supplied:
        evidences = []
        for constituent in tuple(getattr(_fiscal_comp, "constituents", ()) or ()):
            evidence = acquirer.acquire(
                constituent.cik, constituent.accession_number,
            )
            if not getattr(evidence, "ok", False):
                raise ProductionSecEvidenceUnavailable(
                    "SEC_TRUST_BUNDLE_UNAVAILABLE",
                    "SEC artifact acquisition failed for the trust bundle: "
                    f"{getattr(getattr(evidence, 'refusal_code', None), 'value', 'UNKNOWN')}",
                )
            evidences.append(evidence)
        try:
            bundle_digest = trust_bundle_from_evidence(
                source_sha256, evidences,
                transport_policy_sha256=transport_policy_sha256,
            )
        except Exception as exc:  # noqa: BLE001 - no complete bundle is a refusal
            raise ProductionSecEvidenceUnavailable(
                "SEC_TRUST_BUNDLE_UNAVAILABLE",
                f"trust bundle cannot be derived: {type(exc).__name__}: {exc}",
            ) from exc

    acquirer_state = _acquirer_state(acquirer)
    issuance_context.acquirer_id = id(acquirer)
    acquirer_token_hash = hashlib.sha256(
        issuance_context.acquirer_token.encode("utf-8")
    ).hexdigest()
    if client_was_supplied:
        capability = _issue_test_capability(
            composition,
            request_identity=request_identity,
            source_bytes=source_bytes,
            source_sha256=source_sha256,
            acquirer_state=acquirer_state,
            context_nonce=issuance_context.nonce,
            acquirer_token_hash=acquirer_token_hash,
            acquirer_id=issuance_context.acquirer_id,
            fiscal_proof_digest=_proof_digest,
        )
    else:
        from analysis.ttm_production_identity import ProductionTtmCapability
        from analysis.sec_artifact_signer import _sign
        mac, epoch = _sign(_payload(
            composition, request_identity, source_bytes, source_sha256,
            acquirer_state, issuance_context.nonce, acquirer_token_hash,
            issuance_context.acquirer_id, fiscal_proof_digest=_proof_digest,
            trust_bundle_sha256=bundle_digest,
        ))
        capability = ProductionTtmCapability(
            mac=mac, epoch=epoch, request_identity=request_identity,
            source_bytes=source_bytes, source_sha256=source_sha256,
            acquirer_state=acquirer_state,
            acquirer_token_hash=acquirer_token_hash, test_only=False,
            fiscal_proof_digest=_proof_digest,
            trust_bundle_sha256=bundle_digest,
            transport_policy_sha256=transport_policy_sha256,
        )
    requirement = SecEvidenceRequirement(
        policy=SecEvidencePolicy.ENABLED,
        composition_with_selection=composition,
        acquirer=acquirer,
        # Declaration derived from the validated composition/proof state; the
        # Gate re-derives it and can only refuse, never be authorized by it.
        fiscal_progression_ok=fiscal_ok,
        fact_source_sha256=source_sha256,
        capability=capability,
        transport_policy_sha256=transport_policy_sha256,
    )
    return ProductionSecEvidenceBuild(
        requirement=requirement,
        cik=cik,
        concept=concept,
        unit=unit,
        composition=composition,
        fiscal_progression_ok=fiscal_ok,
        request_identity=request_identity,
        trust_bundle_sha256=bundle_digest,
        transport_policy_sha256=transport_policy_sha256,
        notes=(
            "SEC evidence requirement ENABLED from actual Company Facts",
            "process-local attestation only; SEC origin not authenticated",
            "companyfacts values not authenticated",
        ),
    )


__all__ = [
    "ENV_ALLOW_LEGACY_SEC_EVIDENCE",
    "ENV_SEC_EVIDENCE_ENFORCEMENT",
    "ProductionSecEvidenceBuild",
    "ProductionSecEvidenceConfig",
    "ProductionSecEvidenceConfigError",
    "ProductionSecEvidencePolicy",
    "ProductionSecEvidenceUnavailable",
    "SnapshotSecEvidenceAcquirer",
    "build_production_sec_evidence_requirement",
    "load_production_sec_evidence_config",
]
