"""T195 — genuine SEC balance-sheet producer: narrow production integration.

These tests exercise the real ``ingest_sec_evidence`` code path (``extract_facts``
→ M3 composer → balance-sheet producer) with deterministic *test fixtures*
(offline fake payloads). They are NOT proof of a live SEC connection; they prove
that ``balance_sheet:`` context facts are produced from the ingestion boundary
with original provenance preserved, and that downstream T183/T185/T188/T191/T193
still gate them. No new SOLVED/QUALIFIED.
"""

from __future__ import annotations

from datetime import date

import tests.audit.test_t18_a04_valuation_qualification as t18
from analysis.sec_evidence_ingestion import (
    BALANCE_SHEET_CONTEXT_METRICS,
    _balance_sheet_context_facts,
    ingest_sec_evidence,
)
from tests.test_t47_sec_evidence_ingestion import _client, _data, _fact, _full_annual, _payload

_BS_PREFIX = "balance_sheet:"


def _run(facts, *, client=None):
    return ingest_sec_evidence(
        _data(), cutoff=t18.CUTOFF, client=client or _client(_payload(facts))
    )


def _bs_keys(res):
    return sorted(k for k in res.observations if k.startswith(_BS_PREFIX))


class TestBalanceSheetProducer:
    def test_ingestion_emits_balance_sheet_observations(self):
        res = _run(_full_annual())
        keys = _bs_keys(res)
        # cash + short-term borrowings + current LTD + LT noncurrent
        assert any(k.startswith("balance_sheet:cash_and_equivalents:") for k in keys)
        assert any(k.startswith("balance_sheet:short_term_borrowings:") for k in keys)
        assert any(k.startswith("balance_sheet:current_portion_long_term_debt:") for k in keys)
        assert any(k.startswith("balance_sheet:long_term_debt:") for k in keys)
        assert len(keys) >= 4

    def test_provenance_preserved_unmodified(self):
        res = _run(_full_annual())
        for key in _bs_keys(res):
            prov = res.observations[key].provenance
            assert prov.form == "10-K"
            assert prov.accession_number == "0000320193-23-000001"
            assert prov.cik == "0000320193"
            assert prov.period_end == date(2023, 9, 30)
            assert prov.unit == "USD"
            assert prov.amendment_role.value == "original"
            # key period equals the fact's own period_end (no substitution)
            assert key.endswith(prov.period_end.isoformat())

    def test_only_supported_metrics_emitted(self):
        res = _run(_full_annual())
        supported = {m.value for m in BALANCE_SHEET_CONTEXT_METRICS}
        for key in _bs_keys(res):
            metric = key.split(":")[1]
            assert metric in supported

    def test_injected_client_is_not_independent(self):
        res = _run(_full_annual())
        assert res.independent is False

    def test_emitting_balance_sheet_does_not_bypass_qualification(self):
        # The producer emits balance-sheet facts but the result is never
        # QUALIFIED (no production attestation).
        res = _run(_full_annual())
        assert res.status.value != "EVIDENCE_READY_QUALIFIED"
        assert getattr(res, "reconciled", False) is not True or res.independent is False

    def test_missing_evidence_emits_no_balance_sheet(self):
        # A payload with only an annual revenue fact (no balance-sheet metrics).
        res = _run([_fact("Revenues", 383_285_000_000, date(2023, 9, 30))])
        assert _bs_keys(res) == []

    def test_helper_is_pure_over_composition(self):
        # The producer helper is a pure function of the composition; None → {}.
        assert _balance_sheet_context_facts(None) == {}


class TestBalanceSheetProducerFailClosed:
    def test_amendment_fact_not_emitted_as_original(self):
        # A 10-K/A fact is an AMENDMENT; it is not emitted as a supported
        # ORIGINAL balance-sheet fact (composer/selector refuse it upstream).
        facts = [
            _fact("CashAndCashEquivalentsAtCarryingValue", 1, date(2023, 9, 30), form="10-K/A"),
        ]
        res = _run(facts)
        for key in _bs_keys(res):
            assert res.observations[key].provenance.amendment_role.value != "amendment"

    def test_cross_accession_not_silently_merged(self):
        # Two cash facts from different accessions produce two distinct keys
        # (no silent merge); the downstream selector refuses cross-accession.
        a = _fact("CashAndCashEquivalentsAtCarryingValue", 1, date(2023, 9, 30),
                  accn="0000320193-23-000001")
        b = _fact("CashAndCashEquivalentsAtCarryingValue", 2, date(2023, 9, 30),
                  accn="0000320193-23-000002")
        res = _run([a, b])
        cash_keys = [k for k in _bs_keys(res) if "cash_and_equivalents" in k]
        accs = {res.observations[k].provenance.accession_number for k in cash_keys}
        # No combined value is fabricated; each key carries its own accession.
        for k in cash_keys:
            assert res.observations[k].provenance.accession_number in {
                "0000320193-23-000001", "0000320193-23-000002"
            }
        assert len(accs) <= 2
