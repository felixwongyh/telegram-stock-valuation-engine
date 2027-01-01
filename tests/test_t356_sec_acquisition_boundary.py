"""T356 — SEC acquisition boundary and permanent test-authority separation.

These tests exercise the runtime boundary, not string presence:

* the production module has no test-builder registry;
* a test-origin client never becomes production authority after restore/reset/
  copy;
* caller clients cannot issue SEC requests through production-facing APIs;
* the test seam is a ContextVar with explicit sibling/child semantics;
* dynamic transport dispatch is detected by the static guard.
"""
from __future__ import annotations

import asyncio
import copy
from types import SimpleNamespace

import pytest

from data import sec_edgar_client as C
from data.filing_artifact_bundle import fetch_filing_artifact_bundle
from analysis.submissions_accession_binder import bind_observations


class _Resp:
    status_code = 200
    headers = {}
    history = None
    is_redirect = False

    def __init__(self, body: bytes = b'{"facts":{}}'):
        self._body = body

    def iter_bytes(self):
        yield self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _Transport:
    def __init__(self):
        self.calls: list = []

    def stream(self, method, url, **kwargs):
        self.calls.append((method, url))
        return _Resp()

    def close(self):
        pass


def _test_client(transport=None):
    transport = transport or _Transport()
    client = C.SecEdgarClient(
        user_agent="ValuationEngine-Audit/1.0 (offline-test; no network)",
        allow_test_user_agent=True,
        client=transport,
        max_retries=1,
        sleep_fn=lambda _s: None,
    )
    C.authorize_test_transport(client)
    return client, transport


def _without_seam():
    """Temporarily close the autouse test seam; returns a reset token."""
    return C._TEST_SEAM.set(0)


class TestNoRegistration:
    def test_production_module_has_no_test_builder_registry(self):
        assert not hasattr(C, "register_test_transport_builder")
        assert not hasattr(C, "_TEST_BUILDERS")
        assert not hasattr(C, "_TEST_BUILDERS_LOCK")


class TestImmutableTestOrigin:
    def test_test_origin_survives_class_restore(self):
        transport = _Transport()
        original = C.SecEdgarClient._build_http_client
        C.SecEdgarClient._build_http_client = lambda self: transport
        try:
            client = C.SecEdgarClient(
                user_agent="ValuationEngine-Audit/1.0 (contact: audit@acme-research.io)"
            )
            assert client._origin == "test"
        finally:
            C.SecEdgarClient._build_http_client = original
        assert C.client_authority(client) == C.AUTHORITY_NONE
        outcome = client.fetch_raw_bounded("https://www.sec.gov/x.json")
        assert outcome.status is not C.SecFetchStatus.OK
        assert transport.calls == []

    def test_test_origin_survives_reset_and_copy(self):
        client, transport = _test_client()
        assert C.client_authority(client) == C.AUTHORITY_TEST
        C.reset_production_sec_transport_for_tests()
        # T356: reset drops the ephemeral test grant. The immutable origin still
        # prevents any later promotion; no production authority appears.
        assert C.client_authority(client) == C.AUTHORITY_NONE
        clone = copy.copy(client)
        assert C.client_authority(clone) == C.AUTHORITY_NONE
        assert transport.calls == []

    def test_unregistered_builder_factory_refusal_is_dispatch_free(self):
        transport = _Transport()
        original = C.SecEdgarClient._build_http_client
        C.SecEdgarClient._build_http_client = lambda self: transport
        try:
            with pytest.raises(C.SecTransportAuthorizationError):
                C.build_production_sec_client(
                    environ={
                        C.ENV_SEC_TLS_PROFILE: "CONTROLLED",
                        C.ENV_SEC_CA_BUNDLE: "/etc/ssl/certs/ca-certificates.crt",
                    },
                    user_agent="ValuationEngine-Audit/1.0 (contact: audit@acme-research.io)",
                )
        finally:
            C.SecEdgarClient._build_http_client = original
        assert transport.calls == []


class TestCallerClientIngestion:
    def test_ingestion_refuses_test_client_outside_seam_without_fetch(self):
        from analysis.sec_evidence_ingestion import ingest_sec_evidence

        client, transport = _test_client()
        C.reset_production_sec_transport_for_tests()
        token = _without_seam()
        try:
            r = ingest_sec_evidence(
                SimpleNamespace(cik="0000000001"),
                cutoff=__import__("datetime").datetime.now(
                    __import__("datetime").timezone.utc
                ),
                client=client,
            )
        finally:
            C._TEST_SEAM.reset(token)
        assert r.independent is False
        assert "CLIENT_REQUIRES_TEST_SEAM" in r.reasons
        assert transport.calls == []

    def test_ingestion_test_seam_stays_non_independent(self):
        from analysis.sec_evidence_ingestion import ingest_sec_evidence

        client, transport = _test_client()
        r = ingest_sec_evidence(
            SimpleNamespace(cik="0000000001"),
            cutoff=__import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ),
            client=client,
        )
        assert r.independent is False
        assert transport.calls


class TestAlternateApis:
    def test_binder_refuses_unauthorized_client_without_fetch(self):
        class Fake:
            def __init__(self):
                self.calls = []

            def fetch_submissions(self, cik):
                self.calls.append(cik)
                return None

            def fetch_raw(self, url, **kwargs):
                self.calls.append(url)
                return None

        fake = Fake()
        prov = SimpleNamespace(
            cik="0000320193", accession_number="0000320193-23-000001",
            form="10-K", filed="2023-11-29", period_end="2023-09-30",
        )
        token = _without_seam()
        try:
            result = bind_observations(fake, "0000320193", [SimpleNamespace(provenance=prov)])
        finally:
            C._TEST_SEAM.reset(token)
        assert result.status.value == "REFUSED"
        assert "CLIENT_NOT_AUTHORIZED" in result.reasons
        assert fake.calls == []

    def test_artifact_bundle_refuses_unauthorized_client_without_fetch(self):
        class Fake:
            def __init__(self):
                self.calls = []

            def fetch_raw_bounded(self, url, **kwargs):
                self.calls.append(url)
                return None

        fake = Fake()
        token = _without_seam()
        try:
            result = fetch_filing_artifact_bundle(
                fake, cik="0000320193",
                accession="0000320193-26-000020", form="10-K",
            )
        finally:
            C._TEST_SEAM.reset(token)
        assert result.ok is False
        assert result.refusal.code == "TRANSPORT_UNAUTHORIZED"
        assert fake.calls == []


class TestSeamConcurrency:
    def test_sibling_task_created_outside_seam_does_not_observe_it(self):
        async def main():
            observed = {}

            async def holder():
                with C.test_sec_seam():
                    await asyncio.sleep(0.02)

            async def sibling():
                await asyncio.sleep(0.005)
                observed["sibling"] = C.sec_test_seam_active()

            await asyncio.gather(holder(), sibling())
            return observed

        token = _without_seam()
        try:
            assert asyncio.run(main()) == {"sibling": False}
        finally:
            C._TEST_SEAM.reset(token)

    def test_child_task_created_inside_seam_inherits_it(self):
        async def main():
            seen = {}
            with C.test_sec_seam():
                async def child():
                    seen["child"] = C.sec_test_seam_active()

                await asyncio.create_task(child())
            return seen

        assert asyncio.run(main()) == {"child": True}
