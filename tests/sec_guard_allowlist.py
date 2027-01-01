"""Reviewed exceptions for the production SEC/HTTP transport guard (T347/T356).

Every entry is line-pinned. A free-form ``sec-guard-allow:`` comment is not an
authorization. Runtime authorization remains mandatory for every allowlisted
production acquisition.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class AllowEntry:
    path: str
    call: str
    line: int
    reason: str
    owner: str
    test_only: bool
    regression: str


ALLOWLIST: Tuple[AllowEntry, ...] = (
    AllowEntry(
        path='analysis/production_sec_evidence.py',
        call='bounded(<dynamic-fetch_raw_bounded>)',
        line=366,
        reason='T356 reviewed dynamic/dispatch call site; runtime authorization is enforced by the acquisition API.',
        owner='T356',
        test_only=False,
        regression='tests/test_t356_sec_acquisition_boundary.py::test_production_module_has_no_test_builder_registry',
    ),
    AllowEntry(
        path='analysis/production_sec_evidence.py',
        call='client.fetch_companyfacts',
        line=447,
        reason='T356 reviewed dynamic/dispatch call site; runtime authorization is enforced by the acquisition API.',
        owner='T356',
        test_only=False,
        regression='tests/test_t356_sec_acquisition_boundary.py::test_production_module_has_no_test_builder_registry',
    ),
    AllowEntry(
        path='analysis/production_sec_evidence.py',
        call='client.fetch_raw',
        line=370,
        reason="Secure-boundary acquisition harness. The call is made on the factory-authorized client and is re-authorized inside the client's own acquisition layer (_transport_denial).",
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_unauthorized_client_cannot_fetch_through_any_method',
    ),
    AllowEntry(
        path='analysis/sec_evidence_ingestion.py',
        call='client.fetch_companyfacts',
        line=635,
        reason='T356 reviewed dynamic/dispatch call site; runtime authorization is enforced by the acquisition API.',
        owner='T356',
        test_only=False,
        regression='tests/test_t356_sec_acquisition_boundary.py::test_production_module_has_no_test_builder_registry',
    ),
    AllowEntry(
        path='analysis/share_fact_producer.py',
        call='FilingShareExtractor(<client>)',
        line=400,
        reason='ingest_share_facts() is the explicit test injection entry point; the production share-count path constructs FilingShareExtractor() without a client.',
        owner='T347',
        test_only=True,
        regression='tests/test_t347_transport_authorization_remediation.py::test_alternate_production_apis_refuse_arbitrary_sec_clients',
    ),
    AllowEntry(
        path='analysis/submissions_accession_binder.py',
        call='self._client.fetch_raw',
        line=287,
        reason='Historical submissions shard fetch on the same authorized client; re-authorized inside the client acquisition layer.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_unauthorized_client_cannot_fetch_through_any_method',
    ),
    AllowEntry(
        path='analysis/submissions_accession_binder.py',
        call='self._client.fetch_submissions',
        line=190,
        reason='T356 reviewed dynamic/dispatch call site; runtime authorization is enforced by the acquisition API.',
        owner='T356',
        test_only=False,
        regression='tests/test_t356_sec_acquisition_boundary.py::test_production_module_has_no_test_builder_registry',
    ),
    AllowEntry(
        path='analysis/verified_fact.py',
        call='SecSegmentXbrlResolver(<client>)',
        line=205,
        reason='VerifiedFactSource accepts a caller resolver/client only for test injection; its production constructor uses no caller transport.',
        owner='T347',
        test_only=True,
        regression='tests/test_t347_transport_authorization_remediation.py::test_alternate_production_apis_refuse_arbitrary_sec_clients',
    ),
    AllowEntry(
        path='data/filing_artifact_bundle.py',
        call='bounded(<dynamic-fetch_raw_bounded>)',
        line=467,
        reason='T356 reviewed dynamic/dispatch call site; runtime authorization is enforced by the acquisition API.',
        owner='T356',
        test_only=False,
        regression='tests/test_t356_sec_acquisition_boundary.py::test_production_module_has_no_test_builder_registry',
    ),
    AllowEntry(
        path='data/filing_evidence.py',
        call='FilingBusinessExtractor(<client>)',
        line=502,
        reason='Module-level compatibility helper forwards the client only inside an explicit test_sec_seam() context; production uses fetch_sec_bounded.',
        owner='T347',
        test_only=True,
        regression='tests/test_t347_transport_authorization_remediation.py::test_alternate_production_apis_refuse_arbitrary_sec_clients',
    ),
    AllowEntry(
        path='data/filing_evidence.py',
        call='client.get',
        line=264,
        reason='Test-only seam: only reachable when sec_test_seam_active() is true (explicit test marker); production uses fetch_sec_bounded.',
        owner='T347',
        test_only=True,
        regression='tests/test_t347_transport_boundary.py::test_filing_evidence_client_seam_is_test_only',
    ),
    AllowEntry(
        path='data/filing_share_extractor.py',
        call='bounded(<dynamic-fetch_raw_bounded>)',
        line=433,
        reason='T356 reviewed dynamic/dispatch call site; runtime authorization is enforced by the acquisition API.',
        owner='T356',
        test_only=False,
        regression='tests/test_t356_sec_acquisition_boundary.py::test_production_module_has_no_test_builder_registry',
    ),
    AllowEntry(
        path='data/identity_resolver.py',
        call='client.post',
        line=152,
        reason='OpenFIGI mapping endpoint. Non-SEC by construction (the URL is a module constant), and the client is the validated external wrapper.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_external_wrapper_refuses_sec_targets',
    ),
    AllowEntry(
        path='data/industry_resolver.py',
        call='client.get',
        line=463,
        reason='Injected provider client for NON-SEC hosts only (Yahoo/FMP). SEC hosts are routed to fetch_sec_bounded before this branch, and the branch re-asserts the host is non-SEC immediately before dispatch.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_industry_resolver_provider_client_never_receives_sec',
    ),
    AllowEntry(
        path='data/providers.py',
        call='client.get',
        line=536,
        reason='Yahoo Finance / U.S. Treasury non-SEC endpoints only. The client is the validated external wrapper, which refuses any SEC-looking URL.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_external_wrapper_refuses_sec_targets',
    ),
    AllowEntry(
        path='data/providers.py',
        call='client.get',
        line=552,
        reason='Yahoo Finance / U.S. Treasury non-SEC endpoints only. The client is the validated external wrapper, which refuses any SEC-looking URL.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_external_wrapper_refuses_sec_targets',
    ),
    AllowEntry(
        path='data/providers.py',
        call='client.get',
        line=1730,
        reason='Yahoo Finance / U.S. Treasury non-SEC endpoints only. The client is the validated external wrapper, which refuses any SEC-looking URL.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_external_wrapper_refuses_sec_targets',
    ),
    AllowEntry(
        path='data/providers.py',
        call='client.get',
        line=1756,
        reason='Yahoo Finance / U.S. Treasury non-SEC endpoints only. The client is the validated external wrapper, which refuses any SEC-looking URL.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_external_wrapper_refuses_sec_targets',
    ),
    AllowEntry(
        path='data/providers.py',
        call='client.get',
        line=1829,
        reason='Yahoo Finance / U.S. Treasury non-SEC endpoints only. The client is the validated external wrapper, which refuses any SEC-looking URL.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_external_wrapper_refuses_sec_targets',
    ),
    AllowEntry(
        path='data/providers.py',
        call='client.get',
        line=1999,
        reason='Yahoo Finance / U.S. Treasury non-SEC endpoints only. The client is the validated external wrapper, which refuses any SEC-looking URL.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_external_wrapper_refuses_sec_targets',
    ),
    AllowEntry(
        path='data/providers.py',
        call='client.get',
        line=2122,
        reason='Yahoo Finance / U.S. Treasury non-SEC endpoints only. The client is the validated external wrapper, which refuses any SEC-looking URL.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_external_wrapper_refuses_sec_targets',
    ),
    AllowEntry(
        path='data/sec_segment_xbrl.py',
        call='FilingArtifactStore(<client>)',
        line=1020,
        reason='Store constructor accepts the evidence-injection seam only under explicit test_sec_seam(); production acquisition uses fetch_sec_bounded.',
        owner='T347',
        test_only=True,
        regression='tests/test_t347_transport_authorization_remediation.py::test_alternate_production_apis_refuse_arbitrary_sec_clients',
    ),
    AllowEntry(
        path='data/sec_segment_xbrl.py',
        call='SecSegmentXbrlResolver(<client>)',
        line=1838,
        reason='Resolver forwards the store client only for the explicit test seam; no production caller supplies an arbitrary SEC transport.',
        owner='T347',
        test_only=True,
        regression='tests/test_t347_transport_authorization_remediation.py::test_alternate_production_apis_refuse_arbitrary_sec_clients',
    ),
    AllowEntry(
        path='data/sec_segment_xbrl.py',
        call='client.get',
        line=705,
        reason='Test-only seam: only reachable when sec_test_seam_active() is true; production uses fetch_sec_bounded.',
        owner='T347',
        test_only=True,
        regression='tests/test_t347_transport_boundary.py::test_sec_segment_xbrl_client_seam_is_test_only',
    ),
    AllowEntry(
        path='data/secondary_profile.py',
        call='client.get',
        line=189,
        reason='Yahoo non-SEC profile endpoint; validated external wrapper only.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_external_wrapper_refuses_sec_targets',
    ),
    AllowEntry(
        path='data/segment_revenue.py',
        call='FilingBusinessExtractor(<client>)',
        line=426,
        reason="SEC fallback receives the caller's client only after the explicit test_sec_seam() gate; production calls resolve_segments() with no client.",
        owner='T347',
        test_only=True,
        regression='tests/test_t347_transport_authorization_remediation.py::test_alternate_production_apis_refuse_arbitrary_sec_clients',
    ),
    AllowEntry(
        path='data/segment_revenue.py',
        call='client.get',
        line=192,
        reason='FMP non-SEC segmentation endpoint; validated external wrapper only.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_external_wrapper_refuses_sec_targets',
    ),
    AllowEntry(
        path='data/shadow_snapshot.py',
        call='fetch_artifact(<sec-url>)',
        line=503,
        reason='SEC URL is passed to fetch_artifact only so the function can REFUSE it. Benchmark-only module; the call yields no evidence by design.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_shadow_snapshot_refuses_sec_and_sec_redirects',
    ),
    AllowEntry(
        path='data/shadow_snapshot.py',
        call='session.get',
        line=297,
        reason='Benchmark-only module (no production importer). SEC URLs are refused and every redirect target is re-validated as non-SEC before it is followed.',
        owner='T347',
        test_only=False,
        regression='tests/test_t347_transport_boundary.py::test_shadow_snapshot_refuses_sec_and_sec_redirects',
    ),
)


__all__ = ["ALLOWLIST", "AllowEntry"]
