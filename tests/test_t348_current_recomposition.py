"""T348 — CURRENT filing-availability recomposition repair.

T331-R2 could not execute its behavioural proofs: every CURRENT-mode capability
failed with ``TTM_SOURCE_OBSERVATION_MISMATCH`` ("source facts cannot recompose
the TTM").  T348 reproduces that, establishes the actual divergence, and pins
the repaired semantics with runtime tests.

Root cause (see report): the production builder
(``analysis.production_sec_evidence`` → ``select_triple_and_compose``) composes
CURRENT TTMs only from a *coherent* 10-Q, i.e. the prior-year comparative must
belong to the same accession as the current YTD.  The canonical fixture carried
the comparative under the *prior-year* 10-Q accession, a shape the builder can
never emit, so the verifier's independent recomposition refused it.  The
fixture is now production-shaped; the verifier, the builder, and the selector
all agree.

These tests exercise real production functions (selector, verifier, Gate) — no
source-string searches.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_evidence_gate import enforce_production_sec_evidence
from analysis.sec_ttm_integration import (
    TtmIntegrationMode,
    TtmIntegrationStatus,
    select_triple_and_compose,
)
from analysis.ttm_production_identity import (
    _constituent_identity,
    _rederive_source_observations,
)
import tests.test_sec_ttm_composition as C
import tests.test_t304_ttm_fact_verification as T304
import tests.test_t310_issuance_boundary as T310

CUTOFF = C.CUTOFF


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _decide(req, data):
    return enforce_production_sec_evidence(
        req,
        expected_ttm_value=float(data.ttm.revenue),
        expected_request_identity=getattr(req.capability, "request_identity", None),
        request_context=getattr(req, "_test_context", None),
    )


def _builder_observations(req):
    return [sel.selected for sel in req.composition_with_selection.selections]


def _recompose_from_source(req, mode):
    """Independently re-derive the selection from the retained source bytes."""
    cap = req.capability
    parsed = json.loads(bytes(cap.source_bytes).decode())
    sha = hashlib.sha256(bytes(cap.source_bytes)).hexdigest()
    extraction, _ = _rederive_source_observations(
        parsed, sha, req.composition_with_selection
    )
    inner = req.composition_with_selection.composition.composition
    return select_triple_and_compose(
        extraction.observations,
        metric=inner.metric,
        concept=str(inner.concept or ""),
        unit=str(inner.unit or ""),
        cutoff=inner.cutoff,
        mode=mode,
    )


def _scaled(triple, data):
    factor = float(data.ttm.revenue) / 1100.0
    for obs in triple:
        object.__setattr__(obs, "value", float(obs.value) * factor)
    return triple


def _backtest_wrapper(data):
    """A *legitimately* BACKTEST-shaped triple: comparative in its own 10-Q."""
    fy = C._obs(start=C.date(2022, 1, 1), end=C.date(2022, 12, 31), value=1000,
                form="10-K", filed=C.date(2023, 2, 15), acc="0000320193-23-000010")
    cy = C._obs(start=C.date(2023, 1, 1), end=C.date(2023, 9, 30), value=800,
                filed=C.date(2023, 10, 20), acc="0000320193-23-000020")
    py = C._obs(start=C.date(2022, 1, 1), end=C.date(2022, 9, 30), value=700,
                filed=C.date(2022, 10, 20), acc="0000320193-22-000030")
    triple = _scaled((fy, cy, py), data)
    result = select_triple_and_compose(
        triple, metric=CanonicalMetric.REVENUE, concept="us-gaap:Revenues",
        unit="USD", cutoff=CUTOFF, mode=TtmIntegrationMode.BACKTEST,
    )
    assert result.status is TtmIntegrationStatus.COMPOSED
    # ``T304._req`` expects the wrapper's ``.composition`` to be the composition
    # result whose own ``.composition`` is the composed TTM (same shape as the
    # CURRENT fixture wrapper).
    return SimpleNamespace(composition=result.composition,
                           selections=tuple(result.selections),
                           mode="BACKTEST"), triple


# ---------------------------------------------------------------------------
# A. CURRENT positive control — builder and verifier agree
# ---------------------------------------------------------------------------
class TestCurrentPositiveControl:
    def test_current_positive_control_qualifies(self, msft_data):
        req = T310._requirement(msft_data)
        decision = _decide(req, msft_data)
        assert decision.qualified is True
        assert decision.ttm_value == pytest.approx(float(msft_data.ttm.revenue))

    def test_verifier_rederives_the_same_constituents(self, msft_data):
        req = T310._requirement(msft_data)
        builder_inner = req.composition_with_selection.composition.composition
        recomposed = _recompose_from_source(req, TtmIntegrationMode.CURRENT)
        assert recomposed.status is TtmIntegrationStatus.COMPOSED
        inner = recomposed.composition.composition
        assert float(inner.value) == pytest.approx(float(builder_inner.value))
        assert tuple(_constituent_identity(c) for c in inner.constituents) == tuple(
            _constituent_identity(c) for c in builder_inner.constituents
        )

    def test_comparative_is_reported_in_the_current_tenq(self, msft_data):
        """The repaired fixture models a real filing: one accession, two periods."""
        req = T310._requirement(msft_data)
        obs = _builder_observations(req)
        by_end = {str(o.provenance.period_end): o for o in obs}
        cur = by_end["2023-09-30"]
        py = by_end["2022-09-30"]
        assert cur.provenance.accession_number == py.provenance.accession_number
        assert cur.provenance.filed == py.provenance.filed


# ---------------------------------------------------------------------------
# B. BACKTEST positive control — semantics stay distinct
# ---------------------------------------------------------------------------
class TestBacktestPositiveControl:
    def test_backtest_capability_verifies(self, msft_data):
        wrapper, triple = _backtest_wrapper(msft_data)
        req = T304._req(wrapper, T304._evidence_map(triple))
        context = SimpleNamespace(
            request_identity=req.capability.request_identity,
            nonce="test-nonce", acquirer_token="test-token", acquirer_id=id(req.acquirer),
        )
        source = T304._source_from_observations(triple)
        req = dataclasses.replace(
            req,
            fact_source_sha256=hashlib.sha256(source).hexdigest(),
            capability=T310._production_capability(req, context, source=source),
        )
        object.__setattr__(req, "_test_context", context)
        decision = _decide(req, msft_data)
        assert decision.qualified is True
        assert decision.ttm_value == pytest.approx(float(msft_data.ttm.revenue))

    def test_backtest_facts_are_not_a_current_coherent_sequence(self, msft_data):
        """Same facts, CURRENT mode: the comparative is in another filing."""
        _, triple = _backtest_wrapper(msft_data)
        current = select_triple_and_compose(
            triple, metric=CanonicalMetric.REVENUE, concept="us-gaap:Revenues",
            unit="USD", cutoff=CUTOFF, mode=TtmIntegrationMode.CURRENT,
        )
        assert current.status is TtmIntegrationStatus.REFUSED
        assert current.composition is None


# ---------------------------------------------------------------------------
# C. Mode divergence — a capability signed for one mode cannot verify as another
# ---------------------------------------------------------------------------
class TestModeDivergence:
    def test_current_capability_cannot_be_verified_as_backtest(self, msft_data):
        req = T310._requirement(msft_data)
        swapped = SimpleNamespace(
            composition=req.composition_with_selection.composition,
            selections=req.composition_with_selection.selections,
            mode="BACKTEST",
        )
        tampered = dataclasses.replace(req, composition_with_selection=swapped)
        object.__setattr__(tampered, "_test_context", req._test_context)
        decision = _decide(tampered, msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None

    def test_missing_mode_is_refused(self, msft_data):
        req = T310._requirement(msft_data)
        swapped = SimpleNamespace(
            composition=req.composition_with_selection.composition,
            selections=req.composition_with_selection.selections,
            mode=None,
        )
        tampered = dataclasses.replace(req, composition_with_selection=swapped)
        object.__setattr__(tampered, "_test_context", req._test_context)
        decision = _decide(tampered, msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None


# ---------------------------------------------------------------------------
# D/E. Availability evidence — mutation and absence fail closed
# ---------------------------------------------------------------------------
class TestAvailabilityEvidence:
    def test_availability_after_cutoff_breaks_the_selection(self, msft_data):
        req = T310._requirement(msft_data)
        obs = _builder_observations(req)
        py = next(o for o in obs if str(o.provenance.period_end) == "2022-09-30")
        mutated = dataclasses.replace(py, availability=CUTOFF + timedelta(days=1))
        observations = [mutated if o is py else o for o in obs]
        result = select_triple_and_compose(
            observations, metric=CanonicalMetric.REVENUE, concept="us-gaap:Revenues",
            unit="USD", cutoff=CUTOFF, mode=TtmIntegrationMode.CURRENT,
        )
        assert result.status is TtmIntegrationStatus.REFUSED
        assert result.composition is None

    def test_missing_availability_fails_closed_without_falling_back(self, msft_data):
        req = T310._requirement(msft_data)
        obs = _builder_observations(req)
        py = next(o for o in obs if str(o.provenance.period_end) == "2022-09-30")
        mutated = dataclasses.replace(py, availability=None)
        observations = [mutated if o is py else o for o in obs]
        result = select_triple_and_compose(
            observations, metric=CanonicalMetric.REVENUE, concept="us-gaap:Revenues",
            unit="USD", cutoff=CUTOFF, mode=TtmIntegrationMode.CURRENT,
        )
        assert result.status is TtmIntegrationStatus.REFUSED
        assert result.composition is None
        # The refusal is a CURRENT refusal, not a silent BACKTEST success.
        assert result.mode is TtmIntegrationMode.CURRENT

    def test_mutated_source_bytes_are_refused(self, msft_data):
        req = T310._requirement(msft_data)
        payload = json.loads(bytes(req.capability.source_bytes).decode())
        # Move a fact's filing date so availability no longer supports the
        # original selection, then re-sign over the *mutated* bytes.
        for rows in payload["facts"]["us-gaap"]["Revenues"]["units"]["USD"]:
            if rows["end"] == "2022-09-30":
                rows["filed"] = "2026-06-01"
        mutated = json.dumps(payload).encode()
        tampered = dataclasses.replace(req, fact_source_sha256=hashlib.sha256(mutated).hexdigest())
        object.__setattr__(tampered, "_test_context", req._test_context)
        decision = _decide(tampered, msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None


# ---------------------------------------------------------------------------
# F. Fiscal proof / G. F-3 anchors (full matrix lives in T331-R2)
# ---------------------------------------------------------------------------
class TestPreservedInvariants:
    def test_declared_false_still_vetoes(self, msft_data):
        req = T310._requirement(msft_data)
        tampered = dataclasses.replace(req, fiscal_progression_ok=False)
        object.__setattr__(tampered, "_test_context", req._test_context)
        decision = _decide(tampered, msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None

    def test_declared_true_cannot_authorize_invalid_evidence(self, msft_data):
        req = T310._requirement(msft_data)
        obs = _builder_observations(req)
        cur = next(o for o in obs if str(o.provenance.period_end) == "2023-09-30")
        object.__setattr__(cur, "value", float(cur.value) + 1.0)
        tampered = dataclasses.replace(req, fiscal_progression_ok=True)
        object.__setattr__(tampered, "_test_context", req._test_context)
        decision = _decide(tampered, msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None

    def test_constituent_identity_mutation_yields_no_numeric_ttm(self, msft_data):
        req = T310._requirement(msft_data)
        inner = req.composition_with_selection.composition.composition
        object.__setattr__(inner.constituents[0], "accession_number", "0000000000-99-000999")
        decision = _decide(req, msft_data)
        assert decision.qualified is False
        assert decision.ttm_value is None
