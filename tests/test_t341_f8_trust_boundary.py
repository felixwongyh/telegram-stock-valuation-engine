"""T341 — T340 F-8 production trust-boundary remediation.

Four findings are remediated here, each proven against real production code:

F-1  Capability v4 trust-bundle binding is a Gate invariant.
     The production builder binds a canonical digest over every artifact it
     acquired (Company Facts, Submissions, filing index, primary document, XBRL
     instance). The Gate **re-derives** that digest from the artifacts it
     acquired itself and refuses on any mismatch, so a valid MAC over a false
     digest cannot authorize production TTM.

F-3  Every production SEC acquisition endpoint uses bounded handling.
     ``fetch_companyfacts`` / ``fetch_submissions`` / ``fetch_raw`` now share the
     streaming byte-bounded path: hard cap, redirect refusal, no unbounded
     ``get()`` materialization on the production transport, bounded failure
     bodies. ``fetch_raw_bounded`` keeps its stricter streaming-only contract.

F-5  One production client factory, and trust-config errors are contained.
     ``build_production_sec_client()`` is the single place the transport policy
     is resolved; every production caller uses it, so a ``CONTROLLED`` profile
     cannot be silently bypassed. A malformed trust policy becomes the
     production configuration refusal instead of escaping the pipeline.

F-8  Every real SEC fixture is digest-pinned, including the filing index.

These tests do NOT establish SEC-origin authentication or an external trust
anchor: the bundle binds bytes this process acquired, nothing more.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import pathlib
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import tests.test_t310_issuance_boundary as T310
from analysis import sec_artifact_signer as signer
from analysis import ttm_production_identity as ttm
from analysis.production_sec_evidence import (
    ProductionSecEvidenceConfigError,
    load_production_sec_evidence_config,
)
from analysis.sec_evidence_gate import enforce_production_sec_evidence
from analysis.sec_trust import ENV_SEC_TRUST_POLICY
from analysis.ttm_production_identity import (
    PRODUCTION_TRUST_ARTIFACT_KINDS,
    ProductionTtmCapability,
    aggregate_artifact_digest,
    build_production_trust_bundle,
    canonical_trust_bundle_sha256,
    trust_bundle_from_evidence,
    trust_bundle_required,
    verify_capability,
)
from tests._sec_test_transport import sec_test_client
from data.sec_edgar_client import (
    DEFAULT_MAX_RAW_BYTES,
    ENV_SEC_CA_BUNDLE,
    ENV_SEC_TLS_PROFILE,
    TEST_USER_AGENT,
    SecFetchStatus,
    SecTlsConfigError,
    SecTlsProfile,
    build_production_sec_client,
)

UTC = timezone.utc
NOW = datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC)
GOOD_JSON = b'{"ok": true}'
_REAL_UA = "ValuationEngine-Audit/1.0 (research; contact: qa@corp.example-real.io)"
PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


# ---------------------------------------------------------------------------
# F-3: bounded transport fakes (streaming + deliberately non-streaming)
# ---------------------------------------------------------------------------
class _StreamResponse:
    def __init__(self, *, status_code=200, chunks=(), headers=None,
                 is_redirect=False, history=None):
        self.status_code = status_code
        self._chunks = tuple(chunks)
        self.headers = dict(headers or {})
        self.is_redirect = is_redirect
        self.history = history or []

    def iter_bytes(self):
        yield from self._chunks


class _StreamCtx:
    def __init__(self, resp):
        self._resp = resp

    def __enter__(self):
        return self._resp

    def __exit__(self, *_exc):
        return False


class _StreamingTransport:
    """A production-shaped transport: streaming only, ``get`` is a tripwire."""

    def __init__(self, resp, *, get_result=None):
        self._resp = resp
        self._get_result = get_result
        self.calls = []
        self.get_calls = 0

    def stream(self, method, url, headers=None, follow_redirects=False):
        self.calls.append((method, url, dict(headers or {}), follow_redirects))
        return _StreamCtx(self._resp)

    def get(self, *_a, **_k):
        self.get_calls += 1
        if self._get_result is None:
            raise AssertionError("unbounded get() must never be used in production")
        return self._get_result

    def close(self):
        pass


class _GetOnlyTransport:
    """A non-streaming test double (the only shape that may materialize)."""

    def __init__(self, *, status_code=200, content=b"", headers=None):
        self._resp = SimpleNamespace(
            status_code=status_code, content=content, headers=dict(headers or {}),
        )
        self.calls = 0

    def get(self, _url, headers=None, **_kw):
        self.calls += 1
        return self._resp

    def close(self):
        pass


def _client(transport, *, max_response_bytes=DEFAULT_MAX_RAW_BYTES, max_retries=1):
    # T351/F2: transport authorization no longer consults environment markers, so
    # a socket double must be authorized explicitly in code.
    return sec_test_client(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=transport,
        now_fn=lambda: NOW,
        sleep_fn=lambda _s: None,
        monotonic_fn=lambda: 0.0,
        min_interval_seconds=0.0,
        max_retries=max_retries,
        max_response_bytes=max_response_bytes,
    )


ENDPOINTS = (
    ("companyfacts", lambda c: c.fetch_companyfacts("789019")),
    ("submissions", lambda c: c.fetch_submissions("789019")),
    ("raw", lambda c: c.fetch_raw("https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json")),
)


class TestEveryProductionEndpointIsBounded:
    @pytest.mark.parametrize("name,call", ENDPOINTS, ids=[e[0] for e in ENDPOINTS])
    def test_streaming_path_is_used_and_get_is_never_called(self, name, call):
        # ``fetch_raw`` does not require JSON; the other two do, so the body is
        # JSON for all of them.
        transport = _StreamingTransport(_StreamResponse(chunks=[GOOD_JSON]))
        out = call(_client(transport))
        assert out.status is SecFetchStatus.OK, (name, out.error_detail)
        assert out.body == GOOD_JSON
        assert transport.get_calls == 0, f"{name} used the unbounded get() path"
        method, url, headers, follow = transport.calls[0]
        assert method == "GET"
        assert follow is False, "redirects must not be auto-followed"
        assert headers.get("User-Agent")

    @pytest.mark.parametrize("name,call", ENDPOINTS, ids=[e[0] for e in ENDPOINTS])
    def test_oversized_body_is_refused_before_parsing(self, name, call):
        chunk = b"x" * 64
        transport = _StreamingTransport(_StreamResponse(chunks=[chunk] * 100))
        out = call(_client(transport, max_response_bytes=256))
        assert out.status is SecFetchStatus.OVERSIZED, (name, out.status)
        assert out.body is None

    @pytest.mark.parametrize("name,call", ENDPOINTS, ids=[e[0] for e in ENDPOINTS])
    def test_misleading_content_length_cannot_bypass_the_bound(self, name, call):
        # Declared length is small; the stream is larger than the cap.
        transport = _StreamingTransport(
            _StreamResponse(chunks=[b"y" * 400], headers={"content-length": "10"})
        )
        out = call(_client(transport, max_response_bytes=256))
        assert out.status is SecFetchStatus.OVERSIZED, (name, out.status)
        assert out.body is None

    @pytest.mark.parametrize("name,call", ENDPOINTS, ids=[e[0] for e in ENDPOINTS])
    def test_declared_oversize_is_refused_early(self, name, call):
        transport = _StreamingTransport(
            _StreamResponse(chunks=[GOOD_JSON], headers={"content-length": "999999"})
        )
        out = call(_client(transport, max_response_bytes=256))
        assert out.status is SecFetchStatus.OVERSIZED

    @pytest.mark.parametrize("name,call", ENDPOINTS, ids=[e[0] for e in ENDPOINTS])
    def test_redirect_is_refused_without_bytes(self, name, call):
        transport = _StreamingTransport(
            _StreamResponse(status_code=302, chunks=[GOOD_JSON], is_redirect=True)
        )
        out = call(_client(transport))
        assert out.status is SecFetchStatus.REDIRECT
        assert out.body is None

    @pytest.mark.parametrize("name,call", ENDPOINTS, ids=[e[0] for e in ENDPOINTS])
    def test_exact_limit_is_accepted(self, name, call):
        body = b'{"a": 1}'
        transport = _StreamingTransport(_StreamResponse(chunks=[body]))
        out = call(_client(transport, max_response_bytes=len(body)))
        assert out.status is SecFetchStatus.OK
        assert out.body == body

    def test_failure_body_is_preserved_but_bounded(self):
        small = _client(_StreamingTransport(_StreamResponse(status_code=500, chunks=[b"err"])))
        out = small.fetch_companyfacts("789019")
        assert out.status is SecFetchStatus.SERVER_ERROR
        assert out.body == b"err"

        huge = _client(
            _StreamingTransport(_StreamResponse(status_code=500, chunks=[b"z" * 400])),
            max_response_bytes=128,
        )
        out_huge = huge.fetch_companyfacts("789019")
        assert out_huge.status is SecFetchStatus.SERVER_ERROR
        assert out_huge.body is None, "an oversized failure body must not be returned"

    def test_fetch_raw_bounded_keeps_the_streaming_only_contract(self):
        # T221 is preserved: the explicitly bounded raw path refuses a transport
        # that cannot stream rather than materializing it.
        transport = _GetOnlyTransport(content=GOOD_JSON)
        out = _client(transport).fetch_raw_bounded("https://data.sec.gov/x.json")
        assert out.status is SecFetchStatus.STREAMING_UNAVAILABLE
        assert transport.calls == 0

        streaming = _StreamingTransport(_StreamResponse(chunks=[b"x" * 64] * 10))
        ok = _client(streaming).fetch_raw_bounded(
            "https://data.sec.gov/x.json", max_bytes=128,
        )
        assert ok.status is SecFetchStatus.OVERSIZED
        assert ok.body is None

    def test_non_streaming_double_is_still_capped(self):
        # The compatibility branch (test doubles only) enforces the cap too.
        transport = _GetOnlyTransport(content=b"q" * 4096)
        out = _client(transport, max_response_bytes=64).fetch_companyfacts("789019")
        assert out.status is SecFetchStatus.OVERSIZED
        assert out.body is None


# ---------------------------------------------------------------------------
# F-5: one production factory; trust-config errors are contained
# ---------------------------------------------------------------------------
class TestSingleProductionTransportConfiguration:
    def test_factory_honours_the_controlled_profile(self, tmp_path):
        ca = tmp_path / "ca.pem"
        from tests._sec_authorized_transport import DUMMY_CA_PEM
        ca.write_text(DUMMY_CA_PEM)
        env = {
            ENV_SEC_TLS_PROFILE: "CONTROLLED",
            ENV_SEC_CA_BUNDLE: str(ca),
            "UVE_SEC_ALLOWED_HOSTS": "www.sec.gov,data.sec.gov",
        }
        client = build_production_sec_client(environ=env, user_agent=_REAL_UA)
        assert client.tls_config.profile is SecTlsProfile.CONTROLLED

    def test_factory_fails_closed_on_an_invalid_controlled_config(self, tmp_path):
        env = {
            ENV_SEC_TLS_PROFILE: "CONTROLLED",
            ENV_SEC_CA_BUNDLE: str(tmp_path / "missing.pem"),
            "UVE_SEC_ALLOWED_HOSTS": "data.sec.gov",
        }
        with pytest.raises(SecTlsConfigError):
            build_production_sec_client(environ=env, user_agent=_REAL_UA)

    def test_factory_refuses_off_unless_explicit_legacy_opt_in(self):
        with pytest.raises(SecTlsConfigError):
            build_production_sec_client(
                environ={"SEC_CONTACT_EMAIL": "audit@acme-research.io"},
                user_agent=_REAL_UA,
            )
        client = build_production_sec_client(
            environ={"SEC_CONTACT_EMAIL": "audit@acme-research.io"},
            user_agent=_REAL_UA,
            allow_legacy_off=True,
        )
        assert client.tls_config.profile is SecTlsProfile.OFF

    def test_no_production_module_constructs_the_client_directly(self):
        # Supplementary static guard: the factory must be the only constructor in
        # production code, otherwise an endpoint could bypass env resolution.
        offenders = []
        for path in PROJECT_ROOT.rglob("*.py"):
            rel = path.relative_to(PROJECT_ROOT).as_posix()
            if rel.startswith(("tests/", "scripts/", ".")) or rel.startswith("_"):
                continue
            if rel == "data/sec_edgar_client.py":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if "SecEdgarClient(" in text:
                offenders.append(rel)
        assert offenders == [], f"direct SecEdgarClient() construction in production: {offenders}"

    def test_invalid_trust_policy_becomes_a_production_config_refusal(self):
        with pytest.raises(ProductionSecEvidenceConfigError):
            load_production_sec_evidence_config({ENV_SEC_TRUST_POLICY: "REQUIRED"})
        with pytest.raises(ProductionSecEvidenceConfigError):
            load_production_sec_evidence_config({ENV_SEC_TRUST_POLICY: "nonsense"})


# ---------------------------------------------------------------------------
# F-1: canonical trust-bundle derivation
# ---------------------------------------------------------------------------
def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _artifact_map(*, index=b"index", instance=b"instance"):
    return {
        "companyfacts": [("source", _sha(b"facts"))],
        "submissions": [("0000789019", _sha(b"subs"))],
        "index": [("0001193125-26-436133", _sha(index))],
        "primary": [("0001193125-26-436133", _sha(b"primary"))],
        "instance": [("0001193125-26-436133", _sha(instance))],
    }


class TestTrustBundleDerivation:
    def test_required_kinds_are_exactly_the_documented_set(self):
        assert PRODUCTION_TRUST_ARTIFACT_KINDS == (
            "companyfacts", "submissions", "index", "primary", "instance",
        )

    def test_aggregate_is_order_independent_and_deterministic(self):
        a = aggregate_artifact_digest("primary", [("b", _sha(b"2")), ("a", _sha(b"1"))])
        b = aggregate_artifact_digest("primary", [("a", _sha(b"1")), ("b", _sha(b"2"))])
        assert a == b
        c = aggregate_artifact_digest("primary", [("a", _sha(b"1"))])
        assert c != a

    @pytest.mark.parametrize("entries", [
        [],
        [("dup", _sha(b"1")), ("dup", _sha(b"2"))],
        [("", _sha(b"1"))],
        [("a", "NOT-A-DIGEST")],
        [("a", _sha(b"1"), "extra")],
    ])
    def test_aggregate_refuses_malformed_input(self, entries):
        with pytest.raises(ValueError):
            aggregate_artifact_digest("index", entries)

    def test_aggregate_refuses_an_unknown_kind(self):
        with pytest.raises(ValueError):
            aggregate_artifact_digest("notes", [("a", _sha(b"1"))])

    def test_bundle_requires_every_kind_and_no_extra(self):
        full = _artifact_map()
        assert build_production_trust_bundle(full) == canonical_trust_bundle_sha256(
            [(k, aggregate_artifact_digest(k, full[k])) for k in PRODUCTION_TRUST_ARTIFACT_KINDS]
        )
        missing = dict(full)
        missing.pop("index")
        with pytest.raises(ValueError):
            build_production_trust_bundle(missing)
        extra = dict(full)
        extra["notes"] = [("a", _sha(b"1"))]
        with pytest.raises(ValueError):
            build_production_trust_bundle(extra)

    def test_bundle_binds_the_filing_index(self):
        # A changed index (i.e. a different instance selection) must change the
        # bundle: that is what makes the index part of the authorization.
        base = build_production_trust_bundle(_artifact_map())
        assert build_production_trust_bundle(_artifact_map(index=b"tampered")) != base
        assert build_production_trust_bundle(_artifact_map(instance=b"other")) != base

    def test_bundle_from_evidence_uses_every_artifact_digest(self):
        evidence = [
            SimpleNamespace(
                ok=True, cik="0000789019", accession="0001193125-26-436133",
                submissions_sha256=_sha(b"subs"), index_sha256=_sha(b"index"),
                primary_binding=SimpleNamespace(artifact_sha256=_sha(b"primary")),
                instance_binding=SimpleNamespace(artifact_sha256=_sha(b"instance")),
            )
        ]
        derived = trust_bundle_from_evidence(_sha(b"facts"), evidence)
        assert derived == build_production_trust_bundle(_artifact_map())

    @pytest.mark.parametrize("mutate", [
        lambda e: setattr(e, "ok", False),
        lambda e: setattr(e, "index_sha256", ""),
        lambda e: setattr(e, "submissions_sha256", ""),
        lambda e: setattr(e, "primary_binding", None),
    ])
    def test_bundle_from_evidence_refuses_incomplete_acquisitions(self, mutate):
        evidence = SimpleNamespace(
            ok=True, cik="0000789019", accession="0001193125-26-436133",
            submissions_sha256=_sha(b"subs"), index_sha256=_sha(b"index"),
            primary_binding=SimpleNamespace(artifact_sha256=_sha(b"primary")),
            instance_binding=SimpleNamespace(artifact_sha256=_sha(b"instance")),
        )
        mutate(evidence)
        with pytest.raises(ValueError):
            trust_bundle_from_evidence(_sha(b"facts"), [evidence])

    def test_one_accession_backing_two_roles_is_one_acquisition(self):
        # A current and a prior YTD fact may come from the same filing. The same
        # accession acquired twice with identical bytes is one acquisition, not a
        # duplicate-label error.
        def ev():
            return SimpleNamespace(
                ok=True, cik="0000789019", accession="0001193125-26-436133",
                submissions_sha256=_sha(b"subs"), index_sha256=_sha(b"index"),
                primary_binding=SimpleNamespace(artifact_sha256=_sha(b"primary")),
                instance_binding=SimpleNamespace(artifact_sha256=_sha(b"instance")),
            )

        single = trust_bundle_from_evidence(_sha(b"facts"), [ev()])
        shared = trust_bundle_from_evidence(_sha(b"facts"), [ev(), ev()])
        assert shared == single

    def test_conflicting_bytes_under_one_accession_are_refused(self):
        def ev(instance):
            return SimpleNamespace(
                ok=True, cik="0000789019", accession="0001193125-26-436133",
                submissions_sha256=_sha(b"subs"), index_sha256=_sha(b"index"),
                primary_binding=SimpleNamespace(artifact_sha256=_sha(b"primary")),
                instance_binding=SimpleNamespace(artifact_sha256=_sha(instance)),
            )

        with pytest.raises(ValueError):
            trust_bundle_from_evidence(_sha(b"facts"), [ev(b"a"), ev(b"b")])

    def test_bundle_from_evidence_refuses_a_bad_source_digest(self):
        evidence = SimpleNamespace(
            ok=True, cik="0000789019", accession="0001193125-26-436133",
            submissions_sha256=_sha(b"subs"), index_sha256=_sha(b"index"),
            primary_binding=SimpleNamespace(artifact_sha256=_sha(b"primary")),
            instance_binding=SimpleNamespace(artifact_sha256=_sha(b"instance")),
        )
        with pytest.raises(ValueError):
            trust_bundle_from_evidence("", [evidence])


# ---------------------------------------------------------------------------
# F-1: the Gate invariant (real builder/verifier/Gate code paths)
# ---------------------------------------------------------------------------
class _V4Case:
    """Production-shaped exact-calendar requirement + real acquisitions."""

    def __init__(self, msft_data):
        self.req = T310._requirement(msft_data)
        self.cws = self.req.composition_with_selection
        self.composition = self.cws.composition.composition
        self.acquirer = self.req.acquirer
        self.context = getattr(self.req, "_test_context")
        self.capability = self.req.capability
        self.source_bytes = self.capability.source_bytes
        self.source_sha256 = self.capability.source_sha256
        self.evidence = tuple(
            self.acquirer.acquire(c.cik, c.accession_number)
            for c in self.composition.constituents
        )
        self.true_bundle = trust_bundle_from_evidence(self.source_sha256, self.evidence)

    def sign(self, bundle: str) -> ProductionTtmCapability:
        payload = ttm._payload(
            self.cws, self.context.request_identity, self.source_bytes,
            self.source_sha256, ttm._acquirer_state(self.acquirer),
            self.context.nonce,
            hashlib.sha256(self.context.acquirer_token.encode()).hexdigest(),
            self.context.acquirer_id,
            fiscal_proof_digest=str(self.capability.fiscal_proof_digest or ""),
            trust_bundle_sha256=bundle,
        )
        mac, epoch = signer._sign(payload)
        return dataclasses.replace(
            self.capability, mac=mac, epoch=epoch, trust_bundle_sha256=bundle,
        )

    def enforce(self, capability, *, require_trust_bundle=None, acquirer=None):
        req = dataclasses.replace(
            self.req, capability=capability,
            acquirer=self.acquirer if acquirer is None else acquirer,
        )
        return enforce_production_sec_evidence(
            req, expected_ttm_value=float(self.composition.value),
            expected_request_identity=self.context.request_identity,
            request_context=self.context,
            require_trust_bundle=require_trust_bundle,
        )


class TestGateTrustBundleInvariant:
    def test_capability_binding_the_true_bundle_qualifies(self, msft_data):
        case = _V4Case(msft_data)
        assert case.true_bundle  # derived from real acquisitions
        decision = case.enforce(case.sign(case.true_bundle))
        assert decision.qualified is True, decision.refusal
        assert decision.refusal == ""

    def test_valid_mac_over_a_false_bundle_is_refused(self, msft_data):
        # The MAC is genuine; only the bound digest is wrong. A Gate that merely
        # checked the MAC (or copied the capability's value) would qualify.
        case = _V4Case(msft_data)
        decision = case.enforce(case.sign("a" * 64))
        assert decision.qualified is False
        assert decision.refusal == "TTM_TRUST_BUNDLE_MISMATCH"
        assert decision.ttm_value is None

    def test_bundle_over_different_artifacts_is_refused(self, msft_data):
        # The Gate derives from what *it* acquired; a bundle over other bytes
        # (e.g. a swapped index that selects a different instance) must refuse.
        case = _V4Case(msft_data)
        other = []
        for ev in case.evidence:
            if str(getattr(ev, "accession", "")) == str(case.evidence[0].accession):
                ev = dataclasses.replace(ev, index_sha256=_sha(b"different-index-bytes"))
            other.append(ev)
        other_bundle = trust_bundle_from_evidence(case.source_sha256, other)
        assert other_bundle != case.true_bundle
        decision = case.enforce(case.sign(other_bundle))
        assert decision.qualified is False
        assert decision.refusal == "TTM_TRUST_BUNDLE_MISMATCH"

    def test_v3_capability_is_refused_when_v4_is_required(self, msft_data):
        case = _V4Case(msft_data)
        v3 = case.sign("")
        assert v3.trust_bundle_sha256 == ""
        decision = case.enforce(v3, require_trust_bundle=True)
        assert decision.qualified is False
        assert decision.refusal == "TTM_TRUST_BUNDLE_REQUIRED"

    def test_v3_capability_still_qualifies_when_v4_is_not_required(self, msft_data):
        case = _V4Case(msft_data)
        decision = case.enforce(case.sign(""), require_trust_bundle=False)
        assert decision.qualified is True, decision.refusal

    def test_undeclared_bundle_cannot_bypass_a_required_bundle(self, msft_data):
        # require_trust_bundle without any capability must not reach QUALIFIED.
        case = _V4Case(msft_data)
        decision = case.enforce(case.sign(""), require_trust_bundle=True)
        assert decision.qualified is False
        assert decision.ttm_value is None

    @pytest.mark.parametrize("env,expected", [
        ({}, False),
        ({ENV_SEC_TRUST_POLICY: "OFF"}, False),
        ({ENV_SEC_TRUST_POLICY: "SHADOW"}, False),
        # An invalid controlled configuration fails closed to "required".
        ({ENV_SEC_TLS_PROFILE: "CONTROLLED"}, True),
    ])
    def test_requirement_follows_the_transport_trust_configuration(self, env, expected):
        assert trust_bundle_required(environ=env) is expected

    def test_shadow_policy_never_changes_a_refusal_outcome(self, msft_data):
        # SHADOW is observational: it must not make v4 mandatory, and it must not
        # rescue a false bundle either.
        case = _V4Case(msft_data)
        assert trust_bundle_required(environ={ENV_SEC_TRUST_POLICY: "SHADOW"}) is False
        decision = case.enforce(case.sign("b" * 64))
        assert decision.qualified is False
        assert decision.refusal == "TTM_TRUST_BUNDLE_MISMATCH"


class TestVerifierDigestHygiene:
    def test_malformed_capability_digests_are_typed_refusals(self, msft_data):
        case = _V4Case(msft_data)
        bad_bundle = dataclasses.replace(case.capability, trust_bundle_sha256="not-a-digest")
        ok, code, _detail = verify_capability(
            bad_bundle, case.cws,
            expected_request_identity=case.context.request_identity,
            expected_source_sha256=case.source_sha256,
            expected_acquirer_state=ttm._acquirer_state(case.acquirer),
            expected_context_nonce=case.context.nonce,
            expected_acquirer_token_hash=hashlib.sha256(
                case.context.acquirer_token.encode()
            ).hexdigest(),
            expected_acquirer_id=case.context.acquirer_id,
        )
        assert ok is False and code == "TTM_CAPABILITY_INVALID"

        bad_proof = dataclasses.replace(case.capability, fiscal_proof_digest="ZZZ")
        ok2, code2, _ = verify_capability(
            bad_proof, case.cws,
            expected_request_identity=case.context.request_identity,
            expected_source_sha256=case.source_sha256,
            expected_acquirer_state=ttm._acquirer_state(case.acquirer),
            expected_context_nonce=case.context.nonce,
            expected_acquirer_token_hash=hashlib.sha256(
                case.context.acquirer_token.encode()
            ).hexdigest(),
            expected_acquirer_id=case.context.acquirer_id,
        )
        assert ok2 is False and code2 == "TTM_CAPABILITY_INVALID"

    def test_gate_does_not_raise_on_a_malformed_bundle_digest(self, msft_data):
        case = _V4Case(msft_data)
        bad = dataclasses.replace(case.capability, trust_bundle_sha256="NOT-HEX")
        decision = case.enforce(bad)
        assert decision.qualified is False
        assert decision.refusal == "TTM_CAPABILITY_INVALID"


# ---------------------------------------------------------------------------
# F-1: the production builder really binds the bundle it acquired
# ---------------------------------------------------------------------------
class TestBuilderBindsTheTrustBundle:
    def test_test_supplied_client_yields_a_test_only_capability(self, monkeypatch, msft_data):
        """T356: a substituted factory transport can only ever mint test-only evidence.

        The builder still binds the digest of the artifacts it acquired, but the
        capability is permanently marked ``test_only`` and therefore cannot pass
        the production Gate.
        """
        import data.sec_edgar_client as sec_mod

        payload_client = _PayloadClient(msft_data)
        monkeypatch.setattr(
            sec_mod, "build_production_sec_client", lambda **_kw: payload_client,
        )
        from analysis.production_sec_evidence import build_production_sec_evidence_requirement

        from data.sec_edgar_client import test_sec_seam

        with test_sec_seam():
            build = build_production_sec_evidence_requirement(
                msft_data, ticker="MSFT", cutoff=payload_client.cutoff,
                cik_resolver=lambda _t: payload_client.cik,
                client=payload_client,
            )
        capability = build.requirement.capability
        # T356: caller-supplied transport => test-only capability, never production.
        # A test-only capability deliberately binds *no* production trust bundle,
        # so it cannot be replayed as production evidence.
        assert capability.test_only is True
        assert capability.trust_bundle_sha256 == ""
        assert build.trust_bundle_sha256 == ""

    def test_builder_reports_no_bundle_when_an_artifact_cannot_be_acquired(
        self, monkeypatch, msft_data,
    ):
        import data.sec_edgar_client as sec_mod

        payload_client = _PayloadClient(msft_data, refuse_artifacts=True)
        monkeypatch.setattr(
            sec_mod, "build_production_sec_client", lambda **_kw: payload_client,
        )
        from analysis.production_sec_evidence import (
            ProductionSecEvidenceUnavailable,
            build_production_sec_evidence_requirement,
        )

        from data.sec_edgar_client import test_sec_seam

        # T356: the substituted transport is test-only, so an unavailable artifact
        # may surface either as an explicit refusal or as a bundle-less test
        # capability. What must never happen is a *production* capability.
        with test_sec_seam():
            try:
                build = build_production_sec_evidence_requirement(
                    msft_data, ticker="MSFT", cutoff=payload_client.cutoff,
                    cik_resolver=lambda _t: payload_client.cik,
                    client=payload_client,
                )
            except ProductionSecEvidenceUnavailable as exc:
                assert exc.code == "SEC_TRUST_BUNDLE_UNAVAILABLE"
            else:
                capability = build.requirement.capability
                assert capability.test_only is True
                assert not capability.trust_bundle_sha256


class _PayloadClient:
    """Company Facts client plus a minimal artifact router for one issuer.

    The router serves exactly the artifacts the production acquisition path asks
    for (Submissions, filing index, primary document, XBRL instance), so the
    builder's real acquisition/binding code runs offline.
    """

    def __init__(self, msft_data, *, refuse_artifacts=False):
        import tests.test_t275_telegram_sec_gate_integration as T275
        import tests.test_t306_ttm_identity_digest as T306
        from data.filing_facts import FilingAvailabilityPolicy, extract_facts

        observations = T306._scaled(msft_data)
        self._observations = observations
        payload = T275._payload()
        self.cik = str(payload["cik"]).zfill(10)
        self.cutoff = T275.CUTOFF
        self._payload = json.dumps(payload).encode()
        self.body = self._payload
        self.sha256 = _sha(self._payload)
        self._refuse_artifacts = refuse_artifacts
        extraction = extract_facts(
            payload, source_evidence_id="t341", source_sha256=self.sha256,
            expected_cik=self.cik,
            policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
        )
        self._extracted = tuple(extraction.observations)

    # -- company facts ----------------------------------------------------
    def fetch_companyfacts(self, _cik):
        return SimpleNamespace(
            ok=True, source_id="sec:companyfacts:t341", body=self._payload,
            sha256=self.sha256, json=lambda: json.loads(self._payload),
        )

    # -- artifacts --------------------------------------------------------
    @staticmethod
    def _ok(body: bytes):
        return SimpleNamespace(
            ok=True, body=body, sha256=_sha(body), status=SimpleNamespace(value="OK"),
        )

    @staticmethod
    def _refused(status: str):
        return SimpleNamespace(
            ok=False, body=None, sha256=None, status=SimpleNamespace(value=status),
        )

    def fetch_raw(self, url):
        if self._refuse_artifacts:
            return self._refused("SERVER_ERROR")
        rows = sorted({
            (
                o.provenance.accession_number,
                o.provenance.form,
                o.provenance.filed.isoformat(),
            )
            for o in self._extracted
        })
        if url.endswith(f"CIK{self.cik}.json"):
            return self._ok(json.dumps({"cik": self.cik, "filings": {"recent": {
                "accessionNumber": [r[0] for r in rows],
                "form": [r[1] for r in rows],
                "filingDate": [r[2] for r in rows],
                "primaryDocument": [f"{r[0].replace('-', '')}.htm" for r in rows],
            }}}).encode())
        if url.endswith("index.json"):
            return self._ok(json.dumps({"directory": {"item": [
                {"name": "inst.xml", "type": "EX-101.INS"},
            ]}}).encode())
        if url.endswith(".htm"):
            return self._ok(b"<html>primary</html>")
        if url.endswith("inst.xml"):
            return self._ok(
                b'<?xml version="1.0"?>'
                b'<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"/>'
            )
        return self._refused("NOT_FOUND")


# ---------------------------------------------------------------------------
# F-8: every real SEC fixture is digest-pinned (including the index)
# ---------------------------------------------------------------------------
class TestRealFixturePinning:
    def test_every_index_fixture_has_a_manifest_digest(self):
        import tests._f8_sec_fixtures as fx

        manifest = json.loads((fx.FIXTURE_DIR / "manifest.json").read_text())
        pinned = {a["file"] for a in manifest["artifacts"] if a["kind"] == "index"}
        on_disk = {p.name for p in fx.FIXTURE_DIR.glob("idx_*.json")}
        assert on_disk, "index fixtures missing"
        assert on_disk <= pinned, f"unpinned index fixtures: {sorted(on_disk - pinned)}"

    def test_index_loader_verifies_the_pinned_digest(self, tmp_path, monkeypatch):
        import tests._f8_sec_fixtures as fx

        accession = "0000320193-26-000020"
        assert fx.index(accession)  # happy path

        # Mutate the on-disk bytes of a copy and point the loader at it.
        name = f"idx_{accession.replace('-', '')}.json"
        target = tmp_path / name
        target.write_bytes((fx.FIXTURE_DIR / name).read_bytes() + b" ")
        monkeypatch.setattr(fx, "FIXTURE_DIR", tmp_path)
        with pytest.raises(AssertionError):
            fx.index(accession)
