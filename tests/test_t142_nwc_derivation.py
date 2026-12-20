"""T142 — isolated Operating NWC / ΔNWC derivation tests (synthetic instant facts only)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from analysis.nwc_derivation import derive_delta_nwc
from data.filing_facts import FilingFactObservation, SecProvenance

_UTC = timezone.utc
_CUR_END = date(2024, 9, 28)
_PREV_END = date(2024, 6, 29)
_AS_OF = datetime(2024, 11, 1, tzinfo=_UTC)


def _inst(concept, value, period_end, *, cik="320193", unit="USD", form="10-Q",
          acc=None, avail=None, taxonomy="us-gaap", dimensions=(), period_start=None):
    acc = acc or f"acc-{concept}-{period_end.isoformat()}"
    prov = SecProvenance(
        cik=cik, accession_number=acc, form=form, filed=period_end, period_end=period_end,
        concept=concept, unit=unit, source_evidence_id="synthetic", source_sha256="0" * 64,
        taxonomy=taxonomy, period_start=period_start, dimensions=dimensions,
    )
    a = avail or datetime(period_end.year, period_end.month, period_end.day, tzinfo=_UTC)
    return FilingFactObservation(provenance=prov, value=value, availability=a)


def _snapshot(period_end, *, ar=1000.0, inv=500.0, ap=300.0, accrued=100.0):
    return [
        _inst("AccountsReceivableNetCurrent", ar, period_end),
        _inst("InventoryNet", inv, period_end),
        _inst("AccountsPayableCurrent", ap, period_end),
        _inst("AccruedLiabilitiesCurrent", accrued, period_end),
    ]


def _derive(cur, prev, **kw):
    kw.setdefault("target_cik", "320193")
    kw.setdefault("target_currency", "USD")
    kw.setdefault("as_of", _AS_OF)
    return derive_delta_nwc(cur, prev, **kw)


class TestPositive:
    def test_valid_nwc_and_delta(self):
        cur = _snapshot(_CUR_END)            # (1000+500)-(300+100)=1100
        prev = _snapshot(_PREV_END, ar=900.0, inv=450.0, ap=280.0, accrued=90.0)  # 980
        r = _derive(cur, prev)
        assert r.ok is True and r.reasons == ()
        assert r.current_nwc == 1100.0 and r.previous_nwc == 980.0 and r.delta_nwc == 120.0
        assert r.current_period_end == _CUR_END and r.previous_period_end == _PREV_END
        assert r.derived is True and r.calculation_method == "operating_nwc_current_minus_previous"

    def test_delta_sign_negative_when_nwc_falls(self):
        cur = _snapshot(_CUR_END, ar=800.0, inv=400.0, ap=300.0, accrued=100.0)   # 800
        prev = _snapshot(_PREV_END)                                              # 1100
        r = _derive(cur, prev)
        assert r.ok is True and r.delta_nwc == -300.0

    def test_negative_values_preserve_signs(self):
        cur = [_inst("AccountsReceivableNetCurrent", -100.0, _CUR_END),
               _inst("InventoryNet", 500.0, _CUR_END),
               _inst("AccountsPayableCurrent", 300.0, _CUR_END)]  # (-100+500)-300 = 100
        prev = [_inst("AccountsReceivableNetCurrent", 0.0, _PREV_END),
                _inst("InventoryNet", 0.0, _PREV_END),
                _inst("AccountsPayableCurrent", 0.0, _PREV_END)]
        r = _derive(cur, prev)
        assert r.ok is True and r.current_nwc == 100.0

    def test_excluded_items_not_counted(self):
        cur = _snapshot(_CUR_END) + [
            _inst("CashAndCashEquivalentsAtCarryingValue", 9999.0, _CUR_END),
            _inst("ShortTermInvestments", 9999.0, _CUR_END),
            _inst("DebtCurrent", 9999.0, _CUR_END),
            _inst("LongTermDebtCurrent", 9999.0, _CUR_END),
        ]
        prev = _snapshot(_PREV_END)
        r = _derive(cur, prev)
        assert r.ok is True and r.current_nwc == 1100.0
        assert ("us-gaap", "CashAndCashEquivalentsAtCarryingValue") in r.excluded_concepts

    def test_lineage_and_availability(self):
        cur = _snapshot(_CUR_END)
        cur[0] = _inst("AccountsReceivableNetCurrent", 1000.0, _CUR_END,
                       avail=datetime(2024, 10, 20, tzinfo=_UTC))
        prev = _snapshot(_PREV_END)
        r = _derive(cur, prev)
        assert r.ok is True
        assert r.availability == datetime(2024, 10, 20, tzinfo=_UTC)
        assert r.source_accessions and len(set(r.source_accessions)) == len(r.source_accessions)

    def test_duplicate_identical_deduped(self):
        cur = _snapshot(_CUR_END) + [_inst("InventoryNet", 500.0, _CUR_END, acc="dup-inv")]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is True and r.current_nwc == 1100.0

    def test_no_trust_minted(self):
        r = _derive(_snapshot(_CUR_END), _snapshot(_PREV_END))
        assert not hasattr(r, "attestation") and not hasattr(r, "signature")


class TestRefusals:
    def _both(self, cur_extra=None, cur_missing=(), prev_missing=()):
        cur = [f for f in _snapshot(_CUR_END) if f.provenance.concept not in cur_missing]
        prev = [f for f in _snapshot(_PREV_END) if f.provenance.concept not in prev_missing]
        return cur, prev

    def test_missing_ar(self):
        cur = [f for f in _snapshot(_CUR_END) if f.provenance.concept != "AccountsReceivableNetCurrent"]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and r.reasons == ("MISSING_AR",)

    def test_missing_ap(self):
        cur = [f for f in _snapshot(_CUR_END) if f.provenance.concept != "AccountsPayableCurrent"]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and r.reasons == ("MISSING_AP",)

    def test_unknown_custom_extension(self):
        cur = _snapshot(_CUR_END) + [_inst("AcmeCustomCurrentAsset", 5.0, _CUR_END)]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("UNKNOWN_COMPONENT" in x for x in r.reasons)

    def test_broad_assets_current_refused(self):
        cur = _snapshot(_CUR_END) + [_inst("AssetsCurrent", 5000.0, _CUR_END)]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("BROAD_AGGREGATE_REFUSED" in x for x in r.reasons)

    def test_broad_liabilities_current_refused(self):
        cur = _snapshot(_CUR_END) + [_inst("LiabilitiesCurrent", 5000.0, _CUR_END)]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("BROAD_AGGREGATE_REFUSED" in x for x in r.reasons)

    def test_conflicting_duplicate(self):
        cur = _snapshot(_CUR_END) + [_inst("InventoryNet", 777.0, _CUR_END, acc="conflict")]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("AMBIGUOUS_AMENDMENT" in x for x in r.reasons)

    def test_amended_preferred(self):
        cur = [f for f in _snapshot(_CUR_END) if f.provenance.concept != "InventoryNet"]
        cur.append(_inst("InventoryNet", 500.0, _CUR_END, acc="orig"))
        cur.append(_inst("InventoryNet", 600.0, _CUR_END, form="10-Q/A", acc="amend",
                         avail=datetime(2024, 10, 15, tzinfo=_UTC)))
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is True and r.current_nwc == 1200.0  # (1000+600)-(300+100)

    def test_cik_mismatch(self):
        cur = _snapshot(_CUR_END)
        cur[0] = _inst("AccountsReceivableNetCurrent", 1000.0, _CUR_END, cik="999")
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and r.reasons == ("CIK_MISMATCH",)

    def test_currency_mismatch(self):
        cur = _snapshot(_CUR_END)
        cur[0] = _inst("AccountsReceivableNetCurrent", 1000.0, _CUR_END, unit="EUR")
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("UNIT_MISMATCH" in x for x in r.reasons)

    def test_future_availability(self):
        cur = _snapshot(_CUR_END)
        cur[0] = _inst("AccountsReceivableNetCurrent", 1000.0, _CUR_END,
                       avail=datetime(2024, 12, 15, tzinfo=_UTC))
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("FUTURE_AVAILABILITY" in x for x in r.reasons)

    def test_period_end_inconsistent(self):
        cur = _snapshot(_CUR_END) + [_inst("InventoryNet", 500.0, date(2024, 6, 29), acc="other-period")]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and r.reasons == ("PERIOD_END_INCONSISTENT",)

    def test_duration_fact_refused(self):
        cur = _snapshot(_CUR_END) + [
            _inst("IncreaseDecreaseInWorkingCapital", 10.0, _CUR_END,
                  period_start=date(2024, 6, 30))
        ]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("DURATION_FACT_REFUSED" in x for x in r.reasons)

    def test_dimension_incompatible(self):
        cur = _snapshot(_CUR_END)
        cur[0] = _inst("AccountsReceivableNetCurrent", 1000.0, _CUR_END,
                       dimensions=(("us-gaap:StatementBusinessSegmentsAxis", "us-gaap:CloudMember"),))
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("DIMENSION_INCOMPATIBLE" in x for x in r.reasons)

    def test_same_period_end(self):
        r = _derive(_snapshot(_CUR_END), _snapshot(_CUR_END))
        assert r.ok is False and r.reasons == ("SAME_PERIOD_END",)

    def test_missing_target_cik(self):
        r = _derive(_snapshot(_CUR_END), _snapshot(_PREV_END), target_cik="")
        assert r.ok is False and r.reasons == ("TARGET_CIK_REQUIRED",)


class TestT143Hardening:
    """T143 — gross/net AR, OtherCurrent, and cross-component overlap safety."""

    def test_gross_ar_alone(self):
        cur = [f for f in _snapshot(_CUR_END) if f.provenance.concept != "AccountsReceivableNetCurrent"]
        cur.append(_inst("AccountsReceivableGrossCurrent", 1000.0, _CUR_END))
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is True and r.current_nwc == 1100.0

    def test_net_ar_alone(self):
        r = _derive(_snapshot(_CUR_END), _snapshot(_PREV_END))
        assert r.ok is True and r.current_nwc == 1100.0

    def test_gross_and_net_ar_together_refused(self):
        cur = _snapshot(_CUR_END) + [_inst("AccountsReceivableGrossCurrent", 1200.0, _CUR_END)]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("AMBIGUOUS_AR" in x for x in r.reasons)

    def test_net_and_receivables_overlap_refused(self):
        cur = _snapshot(_CUR_END) + [_inst("ReceivablesNetCurrent", 1100.0, _CUR_END)]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("AMBIGUOUS_AR" in x for x in r.reasons)

    def test_other_assets_current_unclassified(self):
        cur = _snapshot(_CUR_END) + [_inst("OtherAssetsCurrent", 50.0, _CUR_END)]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("UNCLASSIFIED_COMPONENT" in x for x in r.reasons)

    def test_other_liabilities_current_unclassified(self):
        cur = _snapshot(_CUR_END) + [_inst("OtherLiabilitiesCurrent", 50.0, _CUR_END)]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("UNCLASSIFIED_COMPONENT" in x for x in r.reasons)

    def test_ap_overlap_refused(self):
        cur = _snapshot(_CUR_END) + [_inst("AccountsPayableTradeCurrent", 200.0, _CUR_END)]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("AMBIGUOUS_AP" in x for x in r.reasons)

    def test_contract_liability_overlap_refused(self):
        cur = _snapshot(_CUR_END) + [
            _inst("DeferredRevenueCurrent", 40.0, _CUR_END),
            _inst("ContractWithCustomerLiabilityCurrent", 40.0, _CUR_END),
        ]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is False and any("AMBIGUOUS_CONTRACT_LIABILITY" in x for x in r.reasons)

    def test_duplicate_source_deterministic(self):
        cur = _snapshot(_CUR_END) + [_inst("InventoryNet", 500.0, _CUR_END, acc="dup")]
        r = _derive(cur, _snapshot(_PREV_END))
        assert r.ok is True and r.current_nwc == 1100.0
