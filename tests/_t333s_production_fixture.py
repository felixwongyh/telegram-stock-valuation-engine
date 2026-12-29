"""Shared production-shaped SEC requirement fixture for T333/T335-migrated suites.

After T333 the production Gate boundary requires FY/CUR/PY selection records and a
MAC-bound capability; a selection-less / date-less legacy composition is refused.
Downstream result-integrity / suppression / mutation suites therefore build their
baseline from a genuine production-shaped requirement (exact-calendar composition +
production capability + real acquirer) instead of the old bare ``SimpleNamespace``
composition.

T335 additions
--------------
``failing_acquisition_requirement`` mutates the *same* production acquirer object so
that every acquisition is refused **without** changing the keys/identity the
capability is bound to. This drives a genuine acquisition failure through the real
``require_capability=True`` Gate (refusal ``SEC_EVIDENCE_REJECTED``) rather than an
earlier ``TTM_ACQUIRER_MISMATCH`` caused by swapping the acquirer without re-signing.

Coverage boundary (A4 — no live SEC network in tests)
-----------------------------------------------------
Deterministically covered here / in the migrated suites:
  * capability signing payload (``_payload``) and MAC verification;
  * composition/source re-derivation and constituent-identity binding;
  * fiscal-progression proof reconstruction from source observations;
  * Gate acceptance (exact-calendar + 52/53-week) and every refusal code;
  * acquisition refusal at the Gate (via the bound failing acquirer).

Established by **code inspection only** (not exercised end-to-end here):
  * ``build_production_sec_evidence_requirement(client=None)`` constructing a real
    ``SecEdgarClient`` and performing live SEC HTTP acquisition. Tests inject a
    fake client, which makes the builder issue a *test-only* capability; the
    production signing branch is mirrored by the fixtures, not driven by network I/O.
"""

from __future__ import annotations

import dataclasses

import tests.test_t310_issuance_boundary as T310


def production_requirement(data):
    """Real exact-calendar production requirement that qualifies (T310 fixture)."""
    return T310._requirement(data)


def context(req):
    return getattr(req, "_test_context", None)


def replace(req, **changes):
    """``dataclasses.replace`` that preserves the fixture's request context."""
    new = dataclasses.replace(req, **changes)
    ctx = getattr(req, "_test_context", None)
    if ctx is not None:
        object.__setattr__(new, "_test_context", ctx)
    return new


def failing_acquisition_requirement(data):
    """Production requirement whose *bound* acquirer refuses every acquisition.

    The capability is left untouched: the acquirer object identity (bound via the
    MAC ``acquirer_id``) and its ``acquirer_state`` (derived from evidence keys)
    are unchanged, so verification succeeds and the failure is a genuine
    acquisition refusal at the Gate (``SEC_EVIDENCE_REJECTED``), not a binding
    mismatch.
    """
    from analysis.sec_evidence_acquisition import (
        AcquiredSecEvidence,
        AcquisitionRefusal,
        AcquisitionStatus,
    )

    req = production_requirement(data)
    acquirer = req.acquirer
    evidence = getattr(acquirer, "_evidence", None)
    assert evidence is not None, "expected a map-backed production acquirer"
    for (cik, accession) in list(evidence.keys()):
        evidence[(cik, accession)] = AcquiredSecEvidence(
            status=AcquisitionStatus.REFUSED,
            cik=cik,
            accession=accession,
            refusal_code=AcquisitionRefusal.PRIMARY_DOCUMENT_UNAVAILABLE,
            reason="t335 bound acquisition failure",
        )
    return req


def acquirer_replaced_requirement(data):
    """Production requirement whose acquirer is swapped **without** re-signing.

    This is an *acquirer-binding* mismatch (``TTM_ACQUIRER_MISMATCH``), kept as a
    separate explicit property from genuine acquisition failure.
    """
    from analysis.sec_evidence_acquisition import SecEvidenceAcquirer

    req = production_requirement(data)
    return replace(req, acquirer=SecEvidenceAcquirer(lambda url: (_ for _ in ()).throw(RuntimeError("no"))))

