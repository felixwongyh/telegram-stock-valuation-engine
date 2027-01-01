"""Synthetic XBRL instance + FilingArtifactBundle fixtures for T225 (offline).

These build *real* instance bytes and a bundle-like object carrying
``xbrl_instance.body`` + ``xbrl_instance.identity`` so the artifact-binding helper
can recompute the digest and parse the exact bytes. No network, no production code.
"""
from __future__ import annotations

import hashlib

from data.filing_artifact_bundle import ArtifactRole

XBRLI = "http://www.xbrl.org/2003/instance"
XBRLDI = "http://xbrl.org/2006/xbrldi"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
ISO4217 = "http://www.xbrl.org/2003/iso4217"
US_GAAP = "http://fasb.org/us-gaap/2023"
DEI = "http://xbrl.sec.gov/dei/2023"
CUSTOM = "http://example.com/custom/2023"
CIK_SCHEME = "http://www.sec.gov/CIK"
CIK = "0000320193"
ACC = "0000320193-23-000106"

_UNSET = object()


def build_instance_xml(
    *,
    concept_prefix="us-gaap",
    concept_local="Revenues",
    unit_prefix="iso4217",
    unit_local="USD",
    value="1000",
    decimals="-6",
    entity=CIK,
    scheme=CIK_SCHEME,
    period=("duration", "2022-10-01", "2023-09-30"),
    dimensions=(),
    extra_facts=(),
) -> bytes:
    """Build a minimal, well-formed XBRL instance as bytes.

    ``extra_facts`` (T348) adds further facts to the *same* instance, each in its
    own context. One SEC filing legitimately reports several periods — the
    current YTD plus its prior-year comparative — so a single instance must be
    able to carry more than one fact.
    """

    def _period_xml(_period):
        if _period[0] == "instant":
            return f"<xbrli:instant>{_period[1]}</xbrli:instant>"
        return (
            f"<xbrli:startDate>{_period[1]}</xbrli:startDate>"
            f"<xbrli:endDate>{_period[2]}</xbrli:endDate>"
        )

    def _segment_xml(_dimensions):
        if not _dimensions:
            return ""
        members = "".join(
            f'<xbrldi:explicitMember dimension="{axis}">{member}</xbrldi:explicitMember>'
            for axis, member in _dimensions
        )
        return f"<xbrli:segment>{members}</xbrli:segment>"

    def _context_xml(_id, _period, _dimensions):
        return (
            f'<xbrli:context id="{_id}"><xbrli:entity>'
            f'<xbrli:identifier scheme="{scheme}">{entity}</xbrli:identifier>'
            f"</xbrli:entity><xbrli:period>{_period_xml(_period)}</xbrli:period>"
            f"{_segment_xml(_dimensions)}</xbrli:context>"
        )

    def _fact_xml(_ref, _prefix, _local, _value):
        return (
            f'<{_prefix}:{_local} contextRef="{_ref}" unitRef="u" decimals="{decimals}">'
            f"{_value}</{_prefix}:{_local}>"
        )

    contexts = [_context_xml("c1", period, dimensions)]
    facts = [_fact_xml("c1", concept_prefix, concept_local, value)]
    for _idx, _fact in enumerate(extra_facts, start=2):
        _ref = f"c{_idx}"
        contexts.append(
            _context_xml(_ref, _fact.get("period", period), _fact.get("dimensions", ()))
        )
        facts.append(
            _fact_xml(
                _ref,
                _fact.get("concept_prefix", concept_prefix),
                _fact.get("concept_local", concept_local),
                _fact.get("value", value),
            )
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<xbrli:xbrl xmlns:xbrli="{XBRLI}" xmlns:xbrldi="{XBRLDI}" xmlns:xsi="{XSI}" '
        f'xmlns:iso4217="{ISO4217}" xmlns:us-gaap="{US_GAAP}" xmlns:dei="{DEI}" '
        f'xmlns:custom="{CUSTOM}">'
        f"{''.join(contexts)}"
        f'<xbrli:unit id="u"><xbrli:measure>{unit_prefix}:{unit_local}</xbrli:measure></xbrli:unit>'
        f"{''.join(facts)}"
        "</xbrli:xbrl>"
    )
    return xml.encode()


class _Identity:
    def __init__(self, *, cik, accession, role, sha256, byte_length):
        self.cik = cik
        self.accession = accession
        self.role = role
        self.sha256 = sha256
        self.byte_length = byte_length
        self.url = "https://www.sec.gov/Archives/edgar/data/320193/000032019323000106/inst.xml"


class _Artifact:
    def __init__(self, identity, body):
        self.identity = identity
        self.body = body


class _Bundle:
    def __init__(
        self,
        *,
        body,
        cik=CIK,
        accession=ACC,
        form="10-K",
        role=ArtifactRole.XBRL_INSTANCE,
        sha256=None,
        byte_length=None,
        identity_cik=None,
        identity_accession=None,
        identity=_UNSET,
    ):
        self.cik = cik
        self.accession = accession
        self.form = form
        if identity is _UNSET:
            digest = sha256 if sha256 is not None else hashlib.sha256(body).hexdigest()
            length = byte_length if byte_length is not None else len(body)
            identity = _Identity(
                cik=identity_cik if identity_cik is not None else cik,
                accession=identity_accession if identity_accession is not None else accession,
                role=role,
                sha256=digest,
                byte_length=length,
            )
        self.xbrl_instance = _Artifact(identity, body)


def make_bundle(body, **kwargs):
    return _Bundle(body=body, **kwargs)
