"""T225 — parsed-fact ↔ artifact binding tests (offline, synthetic XBRL)."""
from __future__ import annotations

import hashlib
import types
from dataclasses import replace
from datetime import date

import pytest

from analysis.tier2_fact_matcher import (
    ArtifactBoundInstance,
    MatchResult,
    MatchStatus,
    bind_artifact_instance,
    match_observation_to_fact,
    verify_observation,
)
from data.filing_artifact_bundle import ArtifactRole
from data.filing_facts import FilingFactObservation, SecProvenance, availability_for
from data.filing_instance_facts import parse_consolidated_facts
from tests._t225_artifact_fixtures import (
    ACC,
    CIK,
    CIK_SCHEME,
    ISO4217,
    US_GAAP,
    XBRLI,
    XSI,
    build_instance_xml,
    make_bundle,
)

PERIOD_START = date(2023, 1, 1)
PERIOD_END = date(2023, 9, 30)
FILED = date(2023, 11, 3)


def _obs(
    *,
    concept="Revenues",
    taxonomy="us-gaap",
    unit="USD",
    value=1000.0,
    period_start=PERIOD_START,
    period_end=PERIOD_END,
    dimensions=(),
    form="10-K",
    cik=CIK,
    accession=ACC,
) -> FilingFactObservation:
    prov = SecProvenance(
        cik=cik,
        accession_number=accession,
        form=form,
        filed=FILED,
        period_end=period_end,
        concept=concept,
        unit=unit,
        source_evidence_id="https://www.sec.gov/Archives/edgar/data/320193/000032019323000106/inst.xml",
        source_sha256="a" * 64,
        taxonomy=taxonomy,
        period_start=period_start,
        dimensions=tuple(dimensions),
    )
    return FilingFactObservation(provenance=prov, value=value, availability=availability_for(FILED))


def _duration_body(**kw):
    return build_instance_xml(
        period=("duration", PERIOD_START.isoformat(), PERIOD_END.isoformat()), **kw
    )


# ---------------------------------------------------------------------------
# Binding — exact bytes, digest, role, CIK/accession, body/identity presence
# ---------------------------------------------------------------------------
def test_bind_exact_bytes_ok():
    body = _duration_body()
    bundle = make_bundle(body)
    res = bind_artifact_instance(bundle)
    assert res.ok and res.bound is not None
    assert res.bound.sha256 == hashlib.sha256(body).hexdigest()
    assert res.bound.byte_length == len(body)
    assert res.bound.identity is bundle.xbrl_instance.identity
    assert len(res.bound.facts) == 1


def test_bind_digest_mismatch_refused():
    res = bind_artifact_instance(make_bundle(_duration_body(), sha256="0" * 64))
    assert not res.ok
    assert res.refusal_code == "digest_mismatch"


def test_bind_malformed_digest_refused():
    res = bind_artifact_instance(make_bundle(_duration_body(), sha256="not-a-digest"))
    assert not res.ok
    assert res.refusal_code == "identity_digest_missing_or_malformed"


def test_bind_wrong_role_refused():
    res = bind_artifact_instance(make_bundle(_duration_body(), role=ArtifactRole.INDEX))
    assert not res.ok
    assert res.refusal_code == "wrong_artifact_role"


def test_bind_wrong_cik_refused():
    res = bind_artifact_instance(make_bundle(_duration_body(), identity_cik="0000320194"))
    assert not res.ok
    assert res.refusal_code == "cik_mismatch"


def test_bind_wrong_accession_refused():
    res = bind_artifact_instance(
        make_bundle(_duration_body(), identity_accession="0000320193-24-000999")
    )
    assert not res.ok
    assert res.refusal_code == "accession_mismatch"


def test_bind_byte_length_mismatch_refused():
    res = bind_artifact_instance(make_bundle(_duration_body(), byte_length=1))
    assert not res.ok
    assert res.refusal_code == "byte_length_mismatch"


def test_bind_missing_body_refused():
    res = bind_artifact_instance(make_bundle(b""))
    assert not res.ok
    assert res.refusal_code == "instance_body_missing"


def test_bind_missing_identity_refused():
    res = bind_artifact_instance(make_bundle(_duration_body(), identity=None))
    assert not res.ok
    assert res.refusal_code == "instance_identity_missing"


def test_bind_missing_bundle_refused():
    res = bind_artifact_instance(None)
    assert not res.ok
    assert res.refusal_code == "filing_bundle_missing"


def test_bound_instance_cannot_be_constructed_directly():
    parsed = parse_consolidated_facts(_duration_body())
    with pytest.raises(ValueError):
        ArtifactBoundInstance(
            identity=object(),
            instance_result=parsed,
            cik=CIK,
            accession=ACC,
            form="10-K",
            sha256="0" * 64,
            byte_length=1,
        )


# ---------------------------------------------------------------------------
# Bound matching — a valid artifact-bound fact still MATCHES
# ---------------------------------------------------------------------------
def test_valid_bound_fact_matches():
    bundle = make_bundle(_duration_body())
    bound = bind_artifact_instance(bundle).bound
    fact = bound.facts[0]
    res = match_observation_to_fact(_obs(), fact, bound=bound)
    assert res.status is MatchStatus.MATCHED
    assert res.matched_fact is fact
    assert res.matched_artifact is bundle.xbrl_instance.identity
    assert any("artifact_sha256" in d for d in res.diagnostics)


def test_verify_observation_with_bound_instance_matches():
    bound = bind_artifact_instance(make_bundle(_duration_body())).bound
    res = verify_observation(_obs(), bound)
    assert res.status is MatchStatus.MATCHED


def test_bound_dimension_match():
    body = build_instance_xml(
        period=("instant", PERIOD_END.isoformat()),
        dimensions=[("us-gaap:StatementBusinessSegmentsAxis", "us-gaap:CloudMember")],
    )
    bound = bind_artifact_instance(make_bundle(body)).bound
    fact = bound.facts[0]
    axis = "{" + US_GAAP + "}StatementBusinessSegmentsAxis"
    member = "{" + US_GAAP + "}CloudMember"
    obs = _obs(period_start=None, period_end=PERIOD_END, dimensions=((axis, member),))
    res = match_observation_to_fact(obs, fact, bound=bound)
    assert res.status is MatchStatus.MATCHED


# ---------------------------------------------------------------------------
# Cross-artifact relabelling and caller-created results are refused
# ---------------------------------------------------------------------------
def test_fact_from_artifact_a_cannot_be_relabelled_as_b():
    bound_a = bind_artifact_instance(make_bundle(_duration_body(value="1000"))).bound
    bound_b = bind_artifact_instance(make_bundle(_duration_body(value="2000"))).bound
    fact_a = bound_a.facts[0]
    res = match_observation_to_fact(_obs(value=1000.0), fact_a, bound=bound_b)
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "fact_not_from_artifact"


def test_caller_created_instance_result_cannot_match():
    body = _duration_body()
    bundle = make_bundle(body)
    raw = parse_consolidated_facts(body)  # caller-created FilingInstanceResult
    res = verify_observation(_obs(), raw, filing_bundle=bundle)
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "unbound_fact"


def test_instance_result_not_from_bound_parse_refused():
    bound = bind_artifact_instance(make_bundle(_duration_body())).bound
    raw = parse_consolidated_facts(_duration_body())  # distinct object
    res = verify_observation(_obs(), raw, bound=bound)
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "instance_result_not_from_artifact"


def test_t224_flaw_regression_unbound_fact_with_unrelated_bundle():
    # A same-value fact from artifact A + a *different* bundle must never MATCH.
    bound_a = bind_artifact_instance(make_bundle(_duration_body())).bound
    manual_fact = bound_a.facts[0]
    other_bundle = make_bundle(_duration_body())  # different bytes -> different digest
    res = match_observation_to_fact(_obs(), manual_fact, filing_bundle=other_bundle)
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "unbound_fact"


# ---------------------------------------------------------------------------
# Existing T224 rules remain unchanged under binding
# ---------------------------------------------------------------------------
def test_existing_rules_unchanged_under_binding():
    bound = bind_artifact_instance(make_bundle(_duration_body())).bound
    fact = bound.facts[0]
    assert match_observation_to_fact(_obs(unit="EUR"), fact, bound=bound).status is MatchStatus.NO_MATCH
    assert match_observation_to_fact(
        _obs(period_start=date(2021, 10, 1), period_end=date(2022, 9, 30)), fact, bound=bound
    ).status is MatchStatus.NO_MATCH
    assert match_observation_to_fact(_obs(value=-1000.0), fact, bound=bound).status is MatchStatus.NO_MATCH
    assert match_observation_to_fact(
        _obs(concept="SalesRevenueNet"), fact, bound=bound
    ).status is MatchStatus.NO_MATCH


# ---------------------------------------------------------------------------
# Determinism / malformed bytes
# ---------------------------------------------------------------------------
def test_deterministic_repeated_binding():
    body = _duration_body()
    b1 = bind_artifact_instance(make_bundle(body)).bound
    b2 = bind_artifact_instance(make_bundle(body)).bound
    assert b1.sha256 == b2.sha256
    assert len(b1.facts) == len(b2.facts)
    r1 = verify_observation(_obs(), b1)
    r2 = verify_observation(_obs(), b2)
    assert (r1.status, r1.reason, r1.matched_fact.context_id) == (
        r2.status, r2.reason, r2.matched_fact.context_id
    )
    assert r1.status is MatchStatus.MATCHED


def test_malformed_bytes_bind_then_no_match():
    body = b"<xbrli:xbrl><unclosed>"
    res = bind_artifact_instance(make_bundle(body))
    assert res.ok  # bytes + digest are valid; parsing records issues
    assert res.bound.facts == ()
    assert verify_observation(_obs(), res.bound).status is MatchStatus.NO_MATCH


# ---------------------------------------------------------------------------
# T226 — runtime type enforcement at both public matcher boundaries
# ---------------------------------------------------------------------------
def _matching_bound():
    bound = bind_artifact_instance(make_bundle(_duration_body())).bound
    return bound, bound.facts[0]


def _duck_bound_like(bound):
    """A fully plausible duck-typed imitation of ArtifactBoundInstance (bypass attempt).

    It carries every attribute the matcher reads (identity/instance_result/facts/
    sha256/cik/accession/form) *and* a bundle-like ``xbrl_instance`` surface so
    ``_filing_ref`` would otherwise accept it as an ordinary bundle. Only the
    runtime type differs.
    """
    return types.SimpleNamespace(
        cik=bound.cik,
        accession=bound.accession,
        form=bound.form,
        identity=bound.identity,
        instance_result=bound.instance_result,
        facts=bound.facts,
        sha256=bound.sha256,
        byte_length=bound.byte_length,
        xbrl_instance=types.SimpleNamespace(identity=bound.identity),
    )


def test_duck_typed_bound_cannot_match_via_match_observation_to_fact():
    bound, fact = _matching_bound()
    duck = _duck_bound_like(bound)
    res = match_observation_to_fact(_obs(), fact, bound=duck)
    assert isinstance(res, MatchResult)
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "bound_instance_type_invalid"


def test_duck_typed_bound_cannot_match_via_verify_observation():
    bound, _fact = _matching_bound()
    duck = _duck_bound_like(bound)
    res = verify_observation(_obs(), bound.instance_result, bound=duck)
    assert isinstance(res, MatchResult)
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "bound_instance_type_invalid"


def test_duck_typed_bound_ignored_even_with_matching_facts():
    # Otherwise-matching fact; only the wrapper is fake -> never MATCHED.
    bound, fact = _matching_bound()
    duck = _duck_bound_like(bound)
    assert match_observation_to_fact(_obs(), fact, bound=duck).status is not MatchStatus.MATCHED


def test_raw_instance_result_as_bound_refused():
    body = _duration_body()
    raw = parse_consolidated_facts(body)
    r1 = match_observation_to_fact(_obs(), raw.facts[0], bound=raw)
    r2 = verify_observation(_obs(), raw, bound=raw)
    for r in (r1, r2):
        assert isinstance(r, MatchResult)
        assert r.status is MatchStatus.UNSUPPORTED
        assert r.reason == "bound_instance_type_invalid"


def test_ordinary_bundle_as_bound_refused():
    body = _duration_body()
    bundle = make_bundle(body)
    fact = parse_consolidated_facts(body).facts[0]
    r1 = match_observation_to_fact(_obs(), fact, bound=bundle)
    r2 = verify_observation(_obs(), parse_consolidated_facts(body), bound=bundle)
    for r in (r1, r2):
        assert isinstance(r, MatchResult)
        assert r.status is MatchStatus.UNSUPPORTED
        assert r.reason == "bound_instance_type_invalid"


@pytest.mark.parametrize("bad", [object(), 123, "bound", [], {}])
def test_invalid_bound_types_refused_without_raising(bad):
    fact = parse_consolidated_facts(_duration_body()).facts[0]
    r1 = match_observation_to_fact(_obs(), fact, bound=bad)
    r2 = verify_observation(_obs(), parse_consolidated_facts(_duration_body()), bound=bad)
    for r in (r1, r2):
        assert isinstance(r, MatchResult)
        assert r.status is MatchStatus.UNSUPPORTED
        assert r.reason == "bound_instance_type_invalid"


def test_partial_duck_bound_refused_without_attribute_error():
    fact = parse_consolidated_facts(_duration_body()).facts[0]
    partial = types.SimpleNamespace(cik=CIK, accession=ACC, form="10-K")
    res = match_observation_to_fact(_obs(), fact, bound=partial)
    assert isinstance(res, MatchResult)
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "bound_instance_type_invalid"


def test_valid_bound_instance_still_matches_both_paths():
    bound, fact = _matching_bound()
    assert match_observation_to_fact(_obs(), fact, bound=bound).status is MatchStatus.MATCHED
    assert verify_observation(_obs(), bound).status is MatchStatus.MATCHED
    # both instance_result and bound= supplied, instance_result is the bound parse
    assert verify_observation(_obs(), bound.instance_result, bound=bound).status is MatchStatus.MATCHED


# ---------------------------------------------------------------------------
# T228 — dataclass authority replay + subclass forgery (both must fail closed)
# ---------------------------------------------------------------------------
def _two_context_equivalent_body():
    """Two structurally-identical contexts + equal facts (parser keeps both)."""
    ctx = (
        f'<xbrli:context id="{{cid}}"><xbrli:entity>'
        f'<xbrli:identifier scheme="{CIK_SCHEME}">{CIK}</xbrli:identifier></xbrli:entity>'
        f'<xbrli:period><xbrli:startDate>{PERIOD_START.isoformat()}</xbrli:startDate>'
        f'<xbrli:endDate>{PERIOD_END.isoformat()}</xbrli:endDate></xbrli:period></xbrli:context>'
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<xbrli:xbrl xmlns:xbrli="{XBRLI}" xmlns:xsi="{XSI}" '
        f'xmlns:iso4217="{ISO4217}" xmlns:us-gaap="{US_GAAP}">'
        + ctx.format(cid="c1") + ctx.format(cid="c2")
        + '<xbrli:unit id="u"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>'
        + '<us-gaap:Revenues contextRef="c1" unitRef="u" decimals="-6">1000</us-gaap:Revenues>'
        + '<us-gaap:Revenues contextRef="c2" unitRef="u" decimals="-6">1000</us-gaap:Revenues>'
        + '</xbrli:xbrl>'
    ).encode()


def test_t228_replace_cannot_replay_artifact_bound_authority():
    bound_a = bind_artifact_instance(make_bundle(_duration_body(value="1000"))).bound
    bound_b = bind_artifact_instance(make_bundle(_duration_body(value="2000"))).bound
    with pytest.raises(ValueError):
        replace(bound_a, instance_result=bound_b.instance_result)
    # both originals remain valid for their own facts
    assert match_observation_to_fact(_obs(value=1000.0), bound_a.facts[0], bound=bound_a).status is MatchStatus.MATCHED
    assert match_observation_to_fact(_obs(value=2000.0), bound_b.facts[0], bound=bound_b).status is MatchStatus.MATCHED


def test_t228_reconstructed_bound_like_object_rejected_by_both_matchers():
    bound = bind_artifact_instance(make_bundle(_duration_body())).bound
    forged = types.SimpleNamespace(
        cik=bound.cik, accession=bound.accession, form=bound.form,
        identity=bound.identity, instance_result=bound.instance_result,
        facts=bound.facts, sha256=bound.sha256, byte_length=bound.byte_length,
        _authority=object(),
    )
    assert match_observation_to_fact(_obs(), bound.facts[0], bound=forged).status is not MatchStatus.MATCHED
    assert verify_observation(_obs(), forged).status is not MatchStatus.MATCHED


def test_t228_artifact_bound_subclass_cannot_be_accepted():
    bound = bind_artifact_instance(make_bundle(_duration_body())).bound

    class _Sub(ArtifactBoundInstance):
        def __post_init__(self):  # noqa: D401 - deliberately bypasses the guard
            pass

    forged = _Sub(
        identity=bound.identity, instance_result=bound.instance_result,
        cik=bound.cik, accession=bound.accession, form=bound.form,
        sha256=bound.sha256, byte_length=bound.byte_length,
    )
    assert match_observation_to_fact(_obs(), bound.facts[0], bound=forged).status is not MatchStatus.MATCHED
    assert verify_observation(_obs(), forged).status is not MatchStatus.MATCHED


def _matched_result():
    bound = bind_artifact_instance(make_bundle(_duration_body())).bound
    res = verify_observation(_obs(), bound)
    assert res.status is MatchStatus.MATCHED and res.ok
    return bound, res


def test_t228_replace_cannot_substitute_matched_fact():
    bound_a, matched = _matched_result()
    bound_b = bind_artifact_instance(make_bundle(_duration_body(value="2000"))).bound
    with pytest.raises(ValueError):
        replace(matched, matched_fact=bound_b.facts[0])
    with pytest.raises(ValueError):
        replace(matched, matched_artifact=bound_b.identity)
    with pytest.raises(ValueError):
        replace(matched, status=MatchStatus.NO_MATCH)
    assert matched.ok  # original remains authoritative


def test_t228_match_result_subclass_cannot_be_authoritative():
    bound, matched = _matched_result()

    class _MSub(MatchResult):
        def __post_init__(self):  # noqa: D401 - deliberately bypasses the guard
            pass

    forged = _MSub(
        status=MatchStatus.MATCHED, reason="exact_correspondence",
        matched_fact=matched.matched_fact, matched_artifact=bound.identity,
    )
    assert forged.ok is False
    # ordinary non-MATCHED base results behave normally
    plain = MatchResult(status=MatchStatus.NO_MATCH, reason="x")
    assert plain.ok is False


def test_t228_duplicate_equivalent_path_keeps_authority_but_not_replayable():
    bound = bind_artifact_instance(make_bundle(_two_context_equivalent_body())).bound
    res = verify_observation(_obs(), bound)
    assert res.status is MatchStatus.MATCHED and res.ok
    assert res.candidate_count == 2
    assert "duplicate_equivalent_facts" in res.diagnostics
    with pytest.raises(ValueError):
        replace(res, candidate_count=99)

