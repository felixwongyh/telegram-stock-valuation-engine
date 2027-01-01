"""T47 — independent SEC evidence ingestion (RA-2) tests.

Exercises the *real* fetch/extract path: a genuine ``SecEdgarClient`` with an
injected offline HTTP transport, then ``data.filing_facts.extract_facts`` and the
production concept→metric table. Reconciliation is the existing T37/T39/T41 code.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace


from analysis.sec_evidence_ingestion import (
    SecIngestionStatus,
    ingest_sec_evidence,
)
from tests._sec_test_transport import sec_test_client
from data.sec_edgar_client import TEST_USER_AGENT
from tests.audit import test_t18_a04_valuation_qualification as t18

CIK = "0000320193"


class _Resp:
    def __init__(self, status_code: int, body: bytes):
        self.status_code = status_code
        self.content = body


class _FakeHTTP:
    def __init__(self, payload, status_code: int = 200):
        self._payload = payload
        self._status = status_code
        self.calls = []

    def get(self, url, headers=None):
        self.calls.append(url)
        if self._status != 200:
            return _Resp(self._status, b"")
        return _Resp(200, json.dumps(self._payload).encode("utf-8"))


def _client(payload, status_code: int = 200):
    return sec_test_client(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=_FakeHTTP(payload, status_code),
        max_retries=1,
        sleep_fn=lambda _s: None,
    )


def _fact(concept, value, end, *, form="10-K", fp="FY", accn=None, unit="USD", days=365):
    start = (end - timedelta(days=days)).isoformat()
    return {
        "concept": concept,
        "value": value,
        "start": start,
        "end": end.isoformat(),
        "form": form,
        "fp": fp,
        "filed": (end + timedelta(days=60)).isoformat(),
        "accn": accn or f"{CIK}-{end.year % 100:02d}-000001",
        "unit": unit,
    }


def _payload(facts, cik=CIK):
    tree = {"cik": int(cik), "facts": {"us-gaap": {}}}
    for f in facts:
        units = tree["facts"]["us-gaap"].setdefault(f["concept"], {"units": {}})
        units["units"].setdefault(f["unit"], []).append({
            "accn": f["accn"], "fy": f["end"][:4], "fp": f["fp"], "form": f["form"],
            "filed": f["filed"], "start": f["start"], "end": f["end"], "val": f["value"],
        })
    return tree


def _full_annual(end=None):
    end = end or date(2023, 9, 30)
    return [
        _fact("Revenues", 383_285_000_000, end),
        _fact("OperatingIncomeLoss", 114_301_000_000, end),
        _fact("DepreciationDepletionAndAmortization", 11_519_000_000, end),
        _fact("IncomeTaxExpenseBenefit", 16_741_000_000, end),
        _fact("PaymentsToAcquirePropertyPlantAndEquipment", 10_959_000_000, end),
        _fact("CashAndCashEquivalentsAtCarryingValue", 29_965_000_000, end, form="10-K"),
        _fact("ShortTermBorrowings", 5_000_000_000, end),
        _fact("LongTermDebtCurrent", 9_000_000_000, end),
        _fact("LongTermDebtNoncurrent", 95_000_000_000, end),
    ]


def _data():
    data = t18._model_data()
    data.cik = CIK
    return data


class TestIdentityAndIndependence:
    def test_non_sec_client_is_not_independent(self):
        result = ingest_sec_evidence(
            _data(), cutoff=t18.CUTOFF, client=object()
        )
        assert result.status is SecIngestionStatus.SOURCE_NOT_INDEPENDENT
        assert result.independent is False

    def test_cik_unresolved(self):
        data = _data()
        data.cik = None
        result = ingest_sec_evidence(data, cutoff=t18.CUTOFF, client=_client(_payload(_full_annual())))
        assert result.status is SecIngestionStatus.CIK_UNRESOLVED

    def test_cik_mismatch_refused(self):
        result = ingest_sec_evidence(
            _data(), cutoff=t18.CUTOFF, cik="0000000001",
            client=_client(_payload(_full_annual())),
        )
        assert result.status is SecIngestionStatus.CIK_MISMATCH

    def test_provider_mutation_does_not_change_evidence(self):
        payload = _payload(_full_annual())
        data = _data()
        first = ingest_sec_evidence(data, cutoff=t18.CUTOFF, client=_client(payload))
        data.ttm.operating_income = 1.0  # provider tampering
        data.market.total_debt = 1.0
        second = ingest_sec_evidence(data, cutoff=t18.CUTOFF, client=_client(payload))
        assert first.payload_sha256 == second.payload_sha256
        assert {k: v.value for k, v in first.observations.items()} == {
            k: v.value for k, v in second.observations.items()
        }


class TestFetchAndSelection:
    def test_fetch_failure(self):
        result = ingest_sec_evidence(
            _data(), cutoff=t18.CUTOFF, client=_client({}, status_code=404)
        )
        assert result.status is SecIngestionStatus.SEC_FETCH_FAILED

    def test_no_annual_facts(self):
        quarterly = [_fact("Revenues", 1.0, date(2023, 6, 30), form="10-Q", fp="Q2", days=90)]
        result = ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=_client(_payload(quarterly)))
        assert result.status is SecIngestionStatus.NO_ANNUAL_FACTS

    def test_missing_material_metric_incomplete(self):
        facts = [f for f in _full_annual() if f["concept"] != "OperatingIncomeLoss"]
        result = ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=_client(_payload(facts)))
        assert result.status is SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS
        assert any("operating_income" in r for r in result.reasons)

    def test_pretax_cannot_masquerade_as_operating_income(self):
        facts = [
            f for f in _full_annual() if f["concept"] != "OperatingIncomeLoss"
        ] + [
            _fact(
                "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                131_042_000_000,
                date(2023, 9, 30),
            )
        ]
        result = ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=_client(_payload(facts)))
        # Pretax income maps to PRETAX_INCOME, so operating_income is still absent.
        assert result.status is SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS
        assert "operating_income" not in result.observations

    def test_selects_latest_annual(self):
        end_old = date(2022, 9, 30)
        end_new = date(2023, 9, 30)
        facts = _full_annual(end_old) + _full_annual(end_new)
        result = ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=_client(_payload(facts)))
        assert result.observations["revenue"].provenance.period_end == end_new
        assert len(result.annual_observations["revenue"]) == 2


class TestReconciliationStatus:
    def test_positive_path_is_ready_but_never_qualified(self, monkeypatch):
        import analysis.evidence_context_builder as ecb

        monkeypatch.setattr(ecb, "reconcile_annual_history_for_context", lambda d, c: SimpleNamespace(ok=True))
        result = ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=_client(_payload(_full_annual())))
        assert result.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert result.qualified is False
        assert result.signer_status == "UNAVAILABLE_NO_KEY"
        assert "AWAITING_PRODUCTION_SIGNER" in result.reasons

    def test_reconciliation_refusal(self, monkeypatch):
        import analysis.evidence_context_builder as ecb

        monkeypatch.setattr(ecb, "reconcile_annual_history_for_context", lambda d, c: SimpleNamespace(ok=False))
        result = ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=_client(_payload(_full_annual())))
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert result.qualified is False

    def test_reconciler_exception_is_refusal(self, monkeypatch):
        import analysis.evidence_context_builder as ecb

        def boom(d, c):
            raise RuntimeError("boom")

        monkeypatch.setattr(ecb, "reconcile_annual_history_for_context", boom)
        result = ingest_sec_evidence(_data(), cutoff=t18.CUTOFF, client=_client(_payload(_full_annual())))
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert any("ANNUAL_ERROR" in r for r in result.reasons)


_ALIGNED_ENDS = (date(2022, 9, 30), date(2023, 9, 30))
# Realistic magnitudes: the reconciler ignores differences below a $1M
# materiality floor, so toy dollar values would mask a divergence.
_ALIGNED_VALUES = {
    "Revenues": 100_000_000_000.0,
    "OperatingIncomeLoss": 30_000_000_000.0,
    "DepreciationDepletionAndAmortization": 5_000_000_000.0,
    "IncomeTaxExpenseBenefit": 6_000_000_000.0,
    "PaymentsToAcquirePropertyPlantAndEquipment": 4_000_000_000.0,
    "IncreaseDecreaseInOperatingCapital": 1_000_000_000.0,
}


def _aligned_data(*, operating_income=None):
    """A provider whose annual history matches the payload period-by-period."""
    oi = _ALIGNED_VALUES["OperatingIncomeLoss"] if operating_income is None else operating_income

    def stmt(end):
        return SimpleNamespace(
            period_end=end.isoformat(),
            currency="USD",
            revenue=_ALIGNED_VALUES["Revenues"],
            operating_income=oi,
            depreciation_amortization=_ALIGNED_VALUES["DepreciationDepletionAndAmortization"],
            income_tax=_ALIGNED_VALUES["IncomeTaxExpenseBenefit"],
            capex=_ALIGNED_VALUES["PaymentsToAcquirePropertyPlantAndEquipment"],
            change_in_nwc=_ALIGNED_VALUES["IncreaseDecreaseInOperatingCapital"],
        )

    return SimpleNamespace(
        annual_income=[stmt(_ALIGNED_ENDS[1]), stmt(_ALIGNED_ENDS[0])],
        cik=CIK,
        ttm=SimpleNamespace(currency="USD"),
    )


def _aligned_payload():
    facts = [
        _fact(concept, value, end)
        for end in _ALIGNED_ENDS
        for concept, value in _ALIGNED_VALUES.items()
    ]
    return _payload(facts)


class TestRealAnnualReconciliation:
    """Real ``reconcile_annual_history_for_context`` on independently extracted facts."""

    def test_aligned_provider_reconciles(self):
        result = ingest_sec_evidence(
            _aligned_data(), cutoff=t18.CUTOFF, client=_client(_aligned_payload())
        )
        assert result.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert result.reconciliation["annual"]["ok"] is True

    def test_provider_operating_income_divergence_is_refused(self):
        # Provider operating income is really pretax income (50B vs SEC 30B): the
        # annual reconciler must refuse — a pretax figure cannot pass as verified
        # operating income.
        result = ingest_sec_evidence(
            _aligned_data(operating_income=50_000_000_000.0),
            cutoff=t18.CUTOFF,
            client=_client(_aligned_payload()),
        )
        assert result.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert result.reconciliation["annual"]["ok"] is False
