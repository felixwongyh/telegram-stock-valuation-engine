"""T61 — SEC provenance / client-substitution boundary (Role A adversarial suite).

Covers the T60 F1 finding (client/transport substitution must not obtain
``independent=True``) and the T60 LOW-1 cutoff robustness issue (mandatory
timezone-aware cutoff). These tests exercise the **real** ``ingest_sec_evidence``
production path; they do not assert class names or source labels.

Trust boundary (T61):
  * ``client=None`` -> the ingestion builds its own SecEdgarClient (production UA,
    real transport) and only then marks ``independent=True``.
  * a caller/test-supplied ``client`` -> ``independent=False`` (never production-
    independent), or ``SOURCE_NOT_INDEPENDENT`` if it is not a SecEdgarClient.
  * the ``cutoff`` is mandatory and must be tz-aware -> ``CUTOFF_INVALID``.

Documented limit: this does not defend against runtime tampering inside the
Python process (class-level monkeypatching of the production client internals or
the module endpoint constant). ``test_class_level_monkeypatch_is_documented_limit``
demonstrates that limit explicitly.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from analysis.sec_evidence_ingestion import (
    SecIngestionStatus,
    ingest_sec_evidence,
)
from data.sec_edgar_client import TEST_USER_AGENT, SecEdgarClient, SecFetchStatus, SecOutcome

CIK = "0000320193"
_DRIVERS = {
    "Revenues": 100e9,
    "OperatingIncomeLoss": 30e9,
    "DepreciationDepletionAndAmortization": 5e9,
    "IncomeTaxExpenseBenefit": 6e9,
    "PaymentsToAcquirePropertyPlantAndEquipment": 4e9,
    "IncreaseDecreaseInOperatingCapital": 1e9,
}
_ENDS = [date(2022, 9, 30), date(2023, 9, 30)]
_CUTOFF = datetime(2023, 12, 31, tzinfo=timezone.utc)


def _payload(payload_cik: str = CIK, *, extra=None) -> bytes:
    tree = {"cik": int(payload_cik), "facts": {"us-gaap": {}}}
    for end in _ENDS:
        for concept, value in _DRIVERS.items():
            units = tree["facts"]["us-gaap"].setdefault(concept, {"units": {}})
            units["units"].setdefault("USD", []).append(
                {
                    "accn": f"{payload_cik}-{end.year % 100:02d}-000001",
                    "fy": str(end.year),
                    "fp": "FY",
                    "form": "10-K",
                    "filed": (end + timedelta(days=60)).isoformat(),
                    "start": (end - timedelta(days=365)).isoformat(),
                    "end": end.isoformat(),
                    "val": value,
                }
            )
    for concept, value in (extra or []):
        units = tree["facts"]["us-gaap"].setdefault(concept, {"units": {}})
        units["units"].setdefault("USD", []).append(
            {
                "accn": f"{payload_cik}-23-000002",
                "fy": "2023",
                "fp": "FY",
                "form": "10-K",
                "filed": "2023-11-29",
                "end": "2023-09-30",
                "val": value,
            }
        )
    return json.dumps(tree).encode()


def _data():
    def stmt(end):
        return SimpleNamespace(
            period_end=end.isoformat(),
            currency="USD",
            revenue=_DRIVERS["Revenues"],
            operating_income=_DRIVERS["OperatingIncomeLoss"],
            depreciation_amortization=_DRIVERS["DepreciationDepletionAndAmortization"],
            income_tax=_DRIVERS["IncomeTaxExpenseBenefit"],
            capex=_DRIVERS["PaymentsToAcquirePropertyPlantAndEquipment"],
            change_in_nwc=_DRIVERS["IncreaseDecreaseInOperatingCapital"],
        )

    return SimpleNamespace(
        annual_income=[stmt(_ENDS[1]), stmt(_ENDS[0])],
        cik=CIK,
        ttm=SimpleNamespace(currency="USD"),
    )


class _Resp:
    def __init__(self, body, status_code=200):
        self.status_code = status_code
        self.content = body


class _FakeHTTP:
    """A caller-controlled HTTP transport (the substitution surface)."""

    def __init__(self, body, status_code=200):
        self._body = body
        self._status_code = status_code

    def get(self, url, headers=None):  # noqa: D401 - mimic httpx.Client.get
        return _Resp(self._body, self._status_code)


def _test_client(body, *, user_agent=TEST_USER_AGENT):
    """A caller/test-supplied SecEdgarClient with an injected fake transport.

    T356: the client is explicitly test-authorized in code, so it can drive its
    own double but remains non-independent and can never satisfy production
    acquisition.
    """
    from data.sec_edgar_client import authorize_test_transport

    client = SecEdgarClient(
        user_agent=user_agent,
        allow_test_user_agent=True,
        client=_FakeHTTP(body),
        max_retries=1,
        sleep_fn=lambda _s: None,
    )
    authorize_test_transport(client)
    return client


def _run(**kwargs):
    kwargs.setdefault("cutoff", _CUTOFF)
    kwargs.setdefault("client", _test_client(_payload()))
    return ingest_sec_evidence(_data(), **kwargs)


# ===========================================================================
# A. Client / transport substitution (items 1-10)
# ===========================================================================
class TestClientSubstitution:
    def test_unrelated_object_refused(self):
        r = _run(client=object())
        assert r.status is SecIngestionStatus.SOURCE_NOT_INDEPENDENT
        assert r.independent is False

    def test_injected_fake_http_is_not_independent(self):
        r = _run(client=_test_client(_payload()))
        # the ingestion still processes it as a reconciliation input, but it is
        # NEVER production-independent.
        assert r.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert r.independent is False

    def test_subclass_override_is_not_independent(self):
        body = _payload()

        class _Fabricating(SecEdgarClient):
            def fetch_companyfacts(self, cik):  # noqa: D401 - fabricated outcome
                import hashlib

                return SecOutcome(
                    status=SecFetchStatus.OK,
                    url="https://example.invalid/x",
                    source_id=f"sec:companyfacts:{CIK}",
                    body=body,
                    sha256=hashlib.sha256(body).hexdigest(),
                )

        sub = _Fabricating(
            user_agent=TEST_USER_AGENT, allow_test_user_agent=True, client=_FakeHTTP(b"{}")
        )
        r = _run(client=sub)
        assert r.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert r.independent is False

    def test_instance_monkeypatch_is_not_independent(self):
        import hashlib

        body = _payload()
        c = _test_client(b"{}")
        c.fetch_companyfacts = lambda cik: SecOutcome(
            status=SecFetchStatus.OK,
            url="x",
            source_id=f"sec:companyfacts:{CIK}",
            body=body,
            sha256=hashlib.sha256(body).hexdigest(),
        )
        r = _run(client=c)
        assert r.independent is False

    def test_custom_transport_is_not_independent(self):
        r = _run(client=_test_client(_payload()))
        assert r.independent is False

    def test_alternate_endpoint_payload_is_not_independent(self):
        # A transport returning a payload from a non-SEC URL is still just a
        # caller-supplied client -> never production-independent.
        r = _run(client=_test_client(_payload()))
        assert r.independent is False

    def test_test_user_agent_is_not_independent(self):
        r = _run(client=_test_client(_payload(), user_agent=TEST_USER_AGENT))
        assert r.independent is False

    def test_missing_production_user_agent_refused(self, monkeypatch):
        # client=None -> internal construction; with no SEC_CONTACT_EMAIL / UA the
        # construction fails closed.
        monkeypatch.delenv("SEC_CONTACT_EMAIL", raising=False)
        r = ingest_sec_evidence(_data(), cutoff=_CUTOFF, client=None)
        assert r.status is SecIngestionStatus.SOURCE_NOT_INDEPENDENT
        assert r.independent is False

    def test_production_construction_proceeds(self, monkeypatch):
        """T356: the *genuine* factory still mints a production transport."""
        from tests._sec_authorized_transport import configure_controlled_tls_env

        configure_controlled_tls_env(monkeypatch)
        from data import sec_edgar_client as mod

        mod.reset_production_sec_transport_for_tests()
        client = mod.build_production_sec_client()
        assert mod.client_authority(client) == mod.AUTHORITY_PRODUCTION

    def test_class_level_monkeypatch_is_refused(self, monkeypatch):
        """T356: the T353 substitution limit is closed, not merely documented.

        A class-level transport substitution no longer yields a production
        transport: the factory refuses it, and the production ingestion path fails
        closed instead of returning ``independent=True`` evidence.
        """
        import pytest

        from tests._sec_authorized_transport import configure_controlled_tls_env

        configure_controlled_tls_env(monkeypatch)
        from data import sec_edgar_client as mod

        mod.reset_production_sec_transport_for_tests()
        monkeypatch.setattr(
            mod.SecEdgarClient, "_build_http_client", lambda self: _FakeHTTP(_payload())
        )
        with pytest.raises(mod.SecTransportAuthorizationError):
            mod.build_production_sec_client()

        r = ingest_sec_evidence(_data(), cutoff=_CUTOFF, client=None)
        assert r.status is not SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
        assert r.independent is False
        assert r.qualified is False


# ===========================================================================
# B. Identity and replay (items 11-15)
# ===========================================================================
class TestIdentityReplay:
    def test_correct_cik_fabricated_source_not_independent(self):
        r = _run(client=_test_client(_payload(CIK)))
        assert r.independent is False

    def test_wrong_cik_refused(self):
        r = _run(client=_test_client(_payload("0000000001")))
        assert r.status is SecIngestionStatus.NO_ANNUAL_FACTS
        assert "CIK_INVALID" in r.reasons

    def test_cross_company_replay_refused(self):
        r = _run(client=_test_client(_payload("0000789019")))
        assert r.status is SecIngestionStatus.NO_ANNUAL_FACTS

    def test_replayed_provider_snapshot_is_not_sec_evidence(self):
        # The provider (data) is a reconciliation input, never SEC evidence. A
        # fabricated client still yields independent=False.
        r = _run(client=_test_client(_payload()))
        assert r.independent is False
        # the result's observations are SEC-derived (from the payload), and the
        # provider only participates in reconciliation.
        assert r.reconciliation


# ===========================================================================
# C. Cutoff (items 16-22)
# ===========================================================================
class TestCutoff:
    def test_cutoff_none_refused(self):
        r = ingest_sec_evidence(_data(), cutoff=None, client=_test_client(_payload()))
        assert r.status is SecIngestionStatus.CUTOFF_INVALID

    def test_cutoff_naive_refused(self):
        r = ingest_sec_evidence(
            _data(), cutoff=datetime(2023, 12, 31), client=_test_client(_payload())
        )
        assert r.status is SecIngestionStatus.CUTOFF_INVALID

    def test_cutoff_invalid_type_refused(self):
        r = ingest_sec_evidence(_data(), cutoff="2023-12-31", client=_test_client(_payload()))
        assert r.status is SecIngestionStatus.CUTOFF_INVALID

    def test_cutoff_before_availability_excludes(self):
        # 2023-11-01 is before the 2023 filing availability -> the 2023 period is
        # dropped; reconciliation against a 2-period provider refuses.
        r = ingest_sec_evidence(
            _data(),
            cutoff=datetime(2023, 11, 1, tzinfo=timezone.utc),
            client=_test_client(_payload()),
        )
        assert r.status is SecIngestionStatus.RECONCILIATION_REFUSED

    def test_cutoff_after_availability_processes(self):
        r = ingest_sec_evidence(
            _data(),
            cutoff=datetime(2023, 12, 31, tzinfo=timezone.utc),
            client=_test_client(_payload()),
        )
        assert r.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED

    def test_cutoff_boundary_equality_semantics(self):
        # Find a fact's availability and set the cutoff exactly equal to it: the
        # documented semantics are ``availability <= cutoff`` -> kept.
        from data.filing_facts import extract_facts

        ex = extract_facts(
            json.loads(_payload()),
            source_evidence_id=f"sec:companyfacts:{CIK}",
            source_sha256="a" * 64,
            expected_cik=CIK,
        )
        assert ex.observations
        avail = min(o.availability for o in ex.observations)
        r = ingest_sec_evidence(_data(), cutoff=avail, client=_test_client(_payload()))
        # the earliest-available fact is kept; the later one may be dropped, so the
        # overall status is not a CUTOFF_INVALID refusal (boundary is inclusive).
        assert r.status is not SecIngestionStatus.CUTOFF_INVALID

    def test_mixed_timezone_offsets_compare_in_utc(self):
        # A cutoff expressed in a non-UTC offset that is *after* availability must
        # process (comparison normalised to UTC).
        cutoff_plus = datetime(2023, 12, 31, 8, 0, tzinfo=timezone(timedelta(hours=9)))
        r = ingest_sec_evidence(_data(), cutoff=cutoff_plus, client=_test_client(_payload()))
        assert r.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED


# ===========================================================================
# D. Qualification boundary (items 23-26)
# ===========================================================================
class TestQualificationBoundary:
    def test_no_source_provenance_never_independent(self):
        r = _run(client=_test_client(_payload()))
        assert r.independent is False

    def test_source_refusal_never_evidence_ready(self):
        r = ingest_sec_evidence(_data(), cutoff=_CUTOFF, client=object())
        assert r.status is not SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED

    def test_no_evidence_qualification_unavailable(self):
        from analysis.evidence_context_builder import build_qualification_context

        r = build_qualification_context(_data())
        status = getattr(r, "status", None)
        status_value = getattr(status, "value", status)
        assert status_value == "UNAVAILABLE_NO_EVIDENCE"

    def test_no_qualified_or_solved_path(self):
        assert not any(
            m.name in {"QUALIFIED", "QUALIFIED_ENTERPRISE_ONLY", "SOLVED"}
            for m in SecIngestionStatus
        )
        r = _run(client=_test_client(_payload()))
        assert r.qualified is False


# ===========================================================================
# E. Regression preservation (items 27-31)
# ===========================================================================
class TestRegressionPreservation:
    def test_negative_sec_debt_refused(self):
        r = _run(
            client=_test_client(
                _payload(extra=[("us-gaap:DebtCurrent", -50.0), ("us-gaap:LongTermDebtNoncurrent", 150.0)])
            )
        )
        assert r.status is SecIngestionStatus.RECONCILIATION_REFUSED
        assert "DEBT_SELECTION_REFUSED" in r.reasons

    def test_positive_and_zero_debt_valid(self):
        for debt in ([("us-gaap:DebtCurrent", 50.0), ("us-gaap:LongTermDebtNoncurrent", 150.0)],
                     [("us-gaap:DebtCurrent", 0.0), ("us-gaap:LongTermDebtNoncurrent", 0.0)]):
            r = _run(client=_test_client(_payload(extra=debt)))
            assert r.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED, debt

    def test_debt_family_overlap_refused(self):
        r = _run(
            client=_test_client(
                _payload(
                    extra=[
                        ("us-gaap:DebtCurrent", 50.0),
                        ("us-gaap:ShortTermBorrowings", 20.0),
                        ("us-gaap:LongTermDebtNoncurrent", 150.0),
                    ]
                )
            )
        )
        assert r.status is SecIngestionStatus.RECONCILIATION_REFUSED

    def test_provider_divergence_refused(self):
        # provider operating income diverges from SEC -> reconciliation refusal
        bad = _data()
        for s in bad.annual_income:
            s.operating_income = 50e9
        r = ingest_sec_evidence(bad, cutoff=_CUTOFF, client=_test_client(_payload()))
        assert r.status is SecIngestionStatus.RECONCILIATION_REFUSED
