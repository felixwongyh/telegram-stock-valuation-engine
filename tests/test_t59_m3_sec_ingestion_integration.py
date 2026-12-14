"""T59 — M3 SEC concept-mapping composer wired into the real annual ingestion.

The production annual path must be::

    real SEC client -> fetched companyfacts -> extract_facts (M2, CIK-checked)
    -> M3 composer (compose_metric_observations) -> annual reconciliation
    -> EVIDENCE_READY_UNQUALIFIED (never qualified)

Fixtures here are deterministic *test fixtures* (offline HTTP transport, fake
payloads). They exercise the real ``SecEdgarClient`` + ``extract_facts`` +
composer code paths; they are NOT proof of a live SEC production connection.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from analysis.evidence_context_builder import build_qualification_context
from analysis.sec_concept_mapping_composer import (
    CompositionStatus,
    compose_metric_observations,
    compose_observation,
)
from analysis.sec_evidence_ingestion import (
    SecIngestionStatus,
    ingest_sec_evidence,
)
from tests.audit import test_t18_a04_valuation_qualification as t18
from tests.test_t47_sec_evidence_ingestion import (
    _ALIGNED_ENDS,
    _ALIGNED_VALUES,
    _aligned_data,
    _aligned_payload,
    _client,
    _data,
    _fact,
    _full_annual,
    _payload,
)
from tests.test_t55_sec_concept_mapping_composer import _fact as _obs_fact

_SIX_DRIVERS = (
    "revenue",
    "operating_income",
    "depreciation_amortization",
    "income_tax",
    "capex",
    "change_in_nwc",
)


def _run(facts, *, data=None, cik_payload=None, cutoff=None, client=None):
    data = _data() if data is None else data
    payload = _payload(facts, cik=cik_payload) if cik_payload is not None else _payload(facts)
    return ingest_sec_evidence(
        data,
        cutoff=t18.CUTOFF if cutoff is None else cutoff,
        client=client or _client(payload),
    )


def _aligned_with_debt(*, short_term=5_000_000_000.0, current_ltd=9_000_000_000.0,
                       lt_noncurrent=95_000_000_000.0, extra=()):
    end = date(2023, 9, 30)
    facts = [
        _fact(c, v, e)
        for e in _ALIGNED_ENDS
        for c, v in _ALIGNED_VALUES.items()
    ]
    facts += [
        _fact("ShortTermBorrowings", short_term, end),
        _fact("LongTermDebtCurrent", current_ltd, end),
        _fact("LongTermDebtNoncurrent", lt_noncurrent, end),
    ]
    facts += list(extra)
    return facts


class _FakeSecLikeClient:
    """Duck-typed client that is NOT a ``SecEdgarClient`` (cannot be independent)."""

    def __init__(self, payload):
        self._payload = payload
        self.calls = []

    def fetch_companyfacts(self, cik):
        self.calls.append(cik)
        return SimpleNamespace(
            ok=True, json=lambda: self._payload, sha256="fake", source_id="fake"
        )


# ===========================================================================
# A. Positive integration
# ===========================================================================
class TestPositiveIntegration:
    def test_companyfacts_pass_through_m3_to_reconciliation(self):
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        assert result.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert result.reconciliation["annual"]["ok"] is True
        assert "M3_MAPPING_COMPOSED" in result.reasons
        assert result.debt_selection_ok is None  # no debt facts present
        assert result.composition_refusals == ()
        assert result.qualified is False

    def test_all_six_drivers_reach_reconciliation(self):
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        for metric in _SIX_DRIVERS:
            assert metric in result.annual_observations
            assert len(result.annual_observations[metric]) == len(_ALIGNED_ENDS)

    def test_filing_identity_and_provenance_intact(self):
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        # T61: a caller/test-supplied client is never production-independent.
        assert result.independent is False
        assert result.cik == "320193"
        assert result.accession
        assert result.payload_sha256
        obs = result.observations["revenue"]
        assert obs.provenance.cik.lstrip("0") == result.cik
        assert obs.provenance.accession_number == result.accession

    def test_multiple_supported_concepts_resolve_deterministically(self):
        # Two revenue concepts carrying the SAME value must resolve to one
        # deterministic observation (no ambiguity), not a refusal.
        facts = [
            _fact(c, v, e)
            for e in _ALIGNED_ENDS
            for c, v in _ALIGNED_VALUES.items()
            if c != "Revenues"
        ]
        for e in _ALIGNED_ENDS:
            facts.append(_fact("Revenues", _ALIGNED_VALUES["Revenues"], e))
            facts.append(
                _fact(
                    "RevenueFromContractWithCustomerExcludingAssessedTax",
                    _ALIGNED_VALUES["Revenues"],
                    e,
                )
            )
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_payload(facts))
        )
        assert result.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert len(result.annual_observations["revenue"]) == len(_ALIGNED_ENDS)
        assert not any("AMBIGUOUS" in r for r in result.composition_refusals)

    def test_valid_debt_selection_preserves_t57(self):
        result = ingest_sec_evidence(
            _aligned_data(),
            cutoff=t18.CUTOFF,
            client=_client(_payload(_aligned_with_debt())),
        )
        assert result.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert result.debt_selection_ok is True
        assert result.composition_refusals == ()

    def test_final_result_never_qualified(self):
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        assert result.qualified is False
        assert result.as_dict()["qualified"] is False
        assert result.status.value not in {
            "QUALIFIED",
            "QUALIFIED_ENTERPRISE_ONLY",
            "SOLVED",
        }


# ===========================================================================
# B. Negative integration
# ===========================================================================
class TestNegativeIntegration:
    def test_unknown_concept_material_driver_incomplete(self):
        end = date(2023, 9, 30)
        facts = [f for f in _full_annual() if f["concept"] != "OperatingIncomeLoss"]
        facts.append(_fact("WeirdOperatingIncome", 114_301_000_000, end))
        result = _run(facts)
        assert result.status is SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS
        assert any("operating_income" in r for r in result.reasons)
        assert any("UNKNOWN_CONCEPT" in r for r in result.composition_refusals)

    def test_wrong_cik_payload_refused(self):
        result = _run(_full_annual(), cik_payload="0000999999")
        assert result.status is SecIngestionStatus.NO_ANNUAL_FACTS
        assert any("CIK_INVALID" in r for r in result.reasons)

    def test_wrong_accession_material_driver_incomplete(self):
        end = date(2023, 9, 30)
        facts = [f for f in _full_annual() if f["concept"] != "OperatingIncomeLoss"]
        facts.append(_fact("OperatingIncomeLoss", 114_301_000_000, end, accn="not-an-accession"))
        result = _run(facts)
        assert result.status is SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS
        assert any("operating_income" in r for r in result.reasons)

    @pytest.mark.parametrize("bad_unit", ["EUR", "shares"])
    def test_currency_or_unit_mismatch_refused(self, bad_unit):
        end = date(2023, 9, 30)
        facts = [f for f in _full_annual() if f["concept"] != "OperatingIncomeLoss"]
        facts.append(_fact("OperatingIncomeLoss", 114_301_000_000, end, unit=bad_unit))
        result = _run(facts)
        assert result.status is SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS
        assert any("UNIT" in r for r in result.composition_refusals)

    def test_non_annual_observation_refused(self):
        end = date(2023, 9, 30)
        facts = [f for f in _full_annual() if f["concept"] != "OperatingIncomeLoss"]
        facts.append(_fact("OperatingIncomeLoss", 114_301_000_000, end, form="10-Q", days=90))
        result = _run(facts)
        assert result.status is SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS
        assert any("NON_ANNUAL" in r for r in result.composition_refusals)

    def test_conflicting_annual_observations_refused(self):
        end = date(2023, 9, 30)
        facts = [f for f in _full_annual() if f["concept"] != "Revenues"]
        facts.append(_fact("Revenues", 383_285_000_000, end))
        facts.append(_fact("Revenues", 400_000_000_000, end))  # distinct value, same period
        result = _run(facts)
        assert result.status is SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS
        assert any("AMBIGUOUS" in r for r in result.composition_refusals)

    def test_duplicate_debt_facts_refused(self):
        end = date(2023, 9, 30)
        extra = [_fact("LongTermDebtNoncurrent", 95_000_000_000, end)]  # duplicate
        result = ingest_sec_evidence(
            _aligned_data(),
            cutoff=t18.CUTOFF,
            client=_client(_payload(_aligned_with_debt(extra=extra))),
        )
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert result.debt_selection_ok is False
        assert "DEBT_SELECTION_REFUSED" in result.reasons

    def test_missing_annual_driver_incomplete(self):
        facts = [f for f in _full_annual() if f["concept"] != "PaymentsToAcquirePropertyPlantAndEquipment"]
        result = _run(facts)
        assert result.status is SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS
        assert any("MISSING_MATERIAL:capex" in r for r in result.reasons)

    def test_non_finite_provider_value_refused(self):
        data = _aligned_data()
        for stmt in data.annual_income:
            stmt.revenue = float("nan")
        result = ingest_sec_evidence(
            data, cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert result.qualified is False

    def test_negative_sec_debt_component_refused(self):
        result = ingest_sec_evidence(
            _aligned_data(),
            cutoff=t18.CUTOFF,
            client=_client(_payload(_aligned_with_debt(short_term=-5_000_000_000.0))),
        )
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert result.debt_selection_ok is False
        assert "DEBT_SELECTION_REFUSED" in result.reasons
        assert any("IMPLAUSIBLE_VALUE" in r for r in result.composition_refusals)

    def test_debt_family_overlap_refused(self):
        end = date(2023, 9, 30)
        extra = [_fact("DebtCurrent", 50_000_000_000, end)]  # adds CURRENT_TOTAL family
        result = ingest_sec_evidence(
            _aligned_data(),
            cutoff=t18.CUTOFF,
            client=_client(_payload(_aligned_with_debt(extra=extra))),
        )
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert result.debt_selection_ok is False
        assert "DEBT_SELECTION_REFUSED" in result.reasons

    def test_invalid_cutoff_drops_all_facts(self):
        early = datetime(2020, 1, 1, tzinfo=timezone.utc)  # before every filing
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=early, client=_client(_aligned_payload())
        )
        assert result.status is SecIngestionStatus.NO_ANNUAL_FACTS
        assert "NO_AVAILABLE_FACTS_AT_CUTOFF" in result.reasons

    def test_provider_value_cannot_replace_missing_sec_evidence(self):
        # Provider has operating_income; the SEC payload does not. The provider
        # value is NOT promoted to SEC evidence: operating_income stays absent.
        facts = [f for f in _full_annual() if f["concept"] != "OperatingIncomeLoss"]
        result = _run(facts)
        assert result.status is SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS
        assert "operating_income" not in result.annual_observations
        assert "operating_income" not in result.observations


class TestComposerLevelNegative:
    def test_unsupported_dimensions_refused(self):
        obs = _obs_fact("us-gaap:OperatingIncomeLoss", frame="CY2023Q4I-Segment")
        result = compose_observation(obs)
        assert result.status is CompositionStatus.DIMENSIONAL_CONTEXT_UNSUPPORTED

    def test_ambiguous_concept_refused(self):
        obs = (
            _obs_fact("us-gaap:Revenues", 100.0),
            _obs_fact("us-gaap:Revenues", 200.0),
        )
        result = compose_metric_observations(obs)
        assert any(
            r.status is CompositionStatus.AMBIGUOUS_SELECTION for r in result.refusals
        )
        assert not result.annual.get("revenue")


# ===========================================================================
# C. Provenance adversarial
# ===========================================================================
class TestProvenanceAdversarial:
    def test_fake_client_is_source_not_independent(self):
        client = _FakeSecLikeClient(_payload(_full_annual()))
        result = ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=client)
        assert result.status is SecIngestionStatus.SOURCE_NOT_INDEPENDENT
        assert result.independent is False
        assert result.qualified is False

    def test_forged_observation_composes_but_grants_no_independence(self):
        # A directly-constructed observation composes at the pure mapping layer,
        # but the composer exposes NO independence / qualification concept.
        obs = _obs_fact("us-gaap:Revenues", 1_000_000_000.0)
        result = compose_metric_observations((obs,))
        assert result.annual.get("revenue")
        assert not hasattr(result, "independent")
        assert not hasattr(result, "qualified")

    def test_forced_independent_attr_is_ignored_by_composer(self):
        obs = _obs_fact("us-gaap:Revenues", 1_000_000_000.0)
        object.__setattr__(obs, "independent", True)  # caller-forged flag
        result = compose_metric_observations((obs,))
        assert result.annual.get("revenue")  # composes...
        assert not hasattr(result, "independent")  # ...but no independence leaks
        # And the ingestion boundary still refuses a non-real client outright.
        client = _FakeSecLikeClient(_payload(_full_annual()))
        ing = ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=client)
        assert ing.status is SecIngestionStatus.SOURCE_NOT_INDEPENDENT

    def test_other_issuer_observation_grants_no_production_result(self):
        # Composer does not bind an issuer to a valuation; a forged observation
        # from another issuer composes but yields no production result/independence.
        obs = _obs_fact("us-gaap:Revenues", 1_000_000_000.0, cik="0000999999")
        result = compose_metric_observations((obs,))
        assert result.annual.get("revenue")
        assert not hasattr(result, "independent")
        # At the ingestion boundary a mismatched payload CIK is refused.
        ing = _run(_full_annual(), cik_payload="0000999999")
        assert ing.status is SecIngestionStatus.NO_ANNUAL_FACTS
        # T61: the test-seam client is never production-independent.
        assert ing.independent is False
        assert ing.qualified is False


# ===========================================================================
# D. End-to-end qualification controls
# ===========================================================================
class TestQualificationBoundary:
    def test_real_ingestion_success_still_unqualified(self):
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        assert result.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert result.reconciled is True
        assert result.qualified is False

    def test_mapping_success_reconciliation_refusal_unqualified(self, monkeypatch):
        import analysis.evidence_context_builder as ecb

        monkeypatch.setattr(
            ecb,
            "reconcile_annual_history_for_context",
            lambda d, c: SimpleNamespace(ok=False),
        )
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert result.qualified is False

    def test_build_qualification_context_without_evidence_fail_closed(self):
        built = build_qualification_context(
            t18._model_data(), ticker="AAPL", cutoff=t18.CUTOFF
        )
        assert built.status == "UNAVAILABLE_NO_EVIDENCE"
        assert built.status != "QUALIFIED"

    def test_serialization_no_qualification_upgrade(self):
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        d = result.as_dict()
        assert d["qualified"] is False
        assert d["status"] not in {"QUALIFIED", "QUALIFIED_ENTERPRISE_ONLY", "SOLVED"}
        assert d["debt_selection_ok"] is None
        assert d["composition_refusals"] == []

    def test_missing_signer_blocks_qualified(self):
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        assert result.signer_status == "UNAVAILABLE_NO_KEY"
        assert result.qualified is False
