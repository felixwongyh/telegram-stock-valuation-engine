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
) -> bytes:
    """Build a minimal, well-formed XBRL instance as bytes."""
    if period[0] == "instant":
        period_xml = f"<xbrli:instant>{period[1]}</xbrli:instant>"
    else:
        period_xml = (
            f"<xbrli:startDate>{period[1]}</xbrli:startDate>"
            f"<xbrli:endDate>{period[2]}</xbrli:endDate>"
        )
    segment = ""
    if dimensions:
        members = "".join(
            f'<xbrldi:explicitMember dimension="{axis}">{member}</xbrldi:explicitMember>'
            for axis, member in dimensions
        )
        segment = f"<xbrli:segment>{members}</xbrli:segment>"
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<xbrli:xbrl xmlns:xbrli="{XBRLI}" xmlns:xbrldi="{XBRLDI}" xmlns:xsi="{XSI}" '
        f'xmlns:iso4217="{ISO4217}" xmlns:us-gaap="{US_GAAP}" xmlns:dei="{DEI}" '
        f'xmlns:custom="{CUSTOM}">'
        f'<xbrli:context id="c1"><xbrli:entity>'
        f'<xbrli:identifier scheme="{scheme}">{entity}</xbrli:identifier>'
        f"</xbrli:entity><xbrli:period>{period_xml}</xbrli:period>{segment}</xbrli:context>"
        f'<xbrli:unit id="u"><xbrli:measure>{unit_prefix}:{unit_local}</xbrli:measure></xbrli:unit>'
        f'<{concept_prefix}:{concept_local} contextRef="c1" unitRef="u" decimals="{decimals}">'
        f"{value}</{concept_prefix}:{concept_local}>"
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
