"""data/sec_segment_xbrl.py — filing-level SEC XBRL segment evidence reader.

Why this module exists
----------------------
``analysis/segment_provenance.py`` (commit ``b379e28``) can prove that an SEC
accession exists and that its period matches. It deliberately cannot prove the
weaker-looking but much harder claim that the *filing actually reports the
claimed financial facts for the claimed segment* — so ``segment_associated`` is
always ``False`` and externally supplied segments stay ``PENDING_VALIDATION``.

This module closes that gap with real filing evidence:

    Issuer -> Filing -> XBRL Instance -> Context -> Dimension Axis
           -> Segment Member -> Financial Facts -> SOTPSegment

The central rule, inherited from the provenance work:

    A valid SEC accession proves that a filing exists. It does not prove that a
    particular segment or financial figure appears in that filing.

Everything here is evidence *gathering* plus explicit refusals. Nothing in this
module grants a model SOLVED status, and nothing here decides economic
independence — that is a separate contract (see ``analysis/segment_provenance``).

Why the SEC company-facts APIs are not used
-------------------------------------------
``data.sec.gov/api/xbrl/companyfacts`` and ``companyconcept`` return
**consolidated, un-dimensioned** facts for the filing entity. They carry no
segment axis, so they can never establish that a segment figure was disclosed.
Only the filing's own XBRL *instance document* carries dimensional facts, so
that is what this reader parses. (The repository already relies on this
distinction for share classes — see ``data/filing_share_extractor.py``.)

Axis semantics are derived from taxonomy relationships, never from the axis name
-------------------------------------------------------------------------------
``FinancingReceivablePortfolioSegmentAxis`` contains the substring "Segment" and
is **not** a business-segment axis; ``srt_StatementGeographicalAxis`` is a
geography breakdown, not an operating segment. The only trustworthy signal is
the definition linkbase: ``axis --dimension-domain--> domain`` plus
``domain --domain-member--> members``. This module classifies axes from that
graph and returns ``PENDING_VALIDATION`` when the graph does not resolve.

Design notes
------------
* Parsing uses :mod:`xml.etree.ElementTree`. No regex-based XBRL parsing: the
  structures (contexts, units, linkbases) are properly nested XML.
* Every network read is cached on disk keyed by CIK + accession + artifact name
  + parser version, with the artifact SHA-256 recorded. Offline replay reads
  only those cached artifacts and never opens a socket.
* A failure is always represented as a failure. No code path turns an
  exception, a 403, or a truncated file into ``VERIFIED``.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from config import get_logger

log = get_logger("data.sec_segment_xbrl")

#: Bumped whenever parsing or matching changes in a way that invalidates a
#: previously derived verdict. Part of every cache key.
PARSER_VERSION = "1"

#: Schema version of :class:`SegmentXbrlEvidence`. Part of every cache key.
EVIDENCE_SCHEMA_VERSION = "1"

#: Descriptive User-Agent required by SEC fair-access policy.
SEC_USER_AGENT = "ValuationEngine-Audit/1.0 (research; contact@example.com)"

_SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik}.json"
_SEC_FILING_INDEX = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/index.json"
_SEC_ARCHIVE_FILE = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{name}"

_XLINK = "{http://www.w3.org/1999/xlink}"

#: Filing forms that carry audited annual segment disclosures.
ANNUAL_FORMS = frozenset({"10-K", "20-F", "40-F"})

#: Helpers inside a filing directory that are never the instance document.
_NON_INSTANCE_XML = re.compile(
    r"^(r\d+|filingsummary|.*_(cal|def|lab|pre|ref))\.xml$", re.IGNORECASE
)


# ---------------------------------------------------------------------------
# Status vocabulary
# ---------------------------------------------------------------------------
#
# These are *evidence* statuses, not model statuses. They map onto the existing
# SolverStatus vocabulary at the SOTP boundary (see
# :func:`analysis.segment_provenance`); nothing here invents a new model state.

VERIFIED = "VERIFIED"
PENDING_VALIDATION = "PENDING_VALIDATION"
INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
SOURCE_NOT_FOUND = "SOURCE_NOT_FOUND"
PERIOD_MISMATCH = "PERIOD_MISMATCH"
FACT_NOT_FOUND = "FACT_NOT_FOUND"
SEGMENT_MEMBER_NOT_FOUND = "SEGMENT_MEMBER_NOT_FOUND"
DIMENSION_AMBIGUOUS = "DIMENSION_AMBIGUOUS"
UNIT_MISMATCH = "UNIT_MISMATCH"
VALUE_MISMATCH = "VALUE_MISMATCH"
UNSUPPORTED_TAXONOMY = "UNSUPPORTED_TAXONOMY"

#: Statuses that may still be resolved later (filing exists, evidence missing).
_PENDING_STATUSES = frozenset(
    {PENDING_VALIDATION, INSUFFICIENT_DATA, FACT_NOT_FOUND,
     SEGMENT_MEMBER_NOT_FOUND, DIMENSION_AMBIGUOUS, UNSUPPORTED_TAXONOMY}
)


# ---------------------------------------------------------------------------
# Axis semantics
# ---------------------------------------------------------------------------
#
# Derived from the definition linkbase's domain, not from the axis name.

#: Domains whose members are operating/reportable business segments.
BUSINESS_SEGMENT_DOMAINS = frozenset({
    "us-gaap_SegmentDomain",
    "ifrs-full_SegmentDomain",
})

#: Domain prefixes that describe something *other* than an operating segment.
#: A member of one of these may never authorise an SOTP business segment.
NON_OPERATING_DOMAIN_MARKERS = (
    "Geograph", "ProductsAndServices", "ProductOrService", "ClassOfStock",
    "FinancingReceivablePortfolioSegment", "ReceivableType", "EquityComponent",
    "PropertyPlantAndEquipment", "InvestmentType", "BalanceSheetLocation",
    "BusinessAcquisition", "Restatement", "Subsegments", "AwardType",
    "DebtInstrument", "ConcentrationRisk", "Customer",
)

#: Axis local names that are well known to be operating-segment axes. Used only
#: as a corroborating signal *after* the domain check agrees.
_KNOWN_BUSINESS_SEGMENT_AXES = frozenset({
    "StatementBusinessSegmentsAxis",
    "SegmentsAxis",
})


#: Axes that merely *label* a fact as belonging to the reported operating
#: segments rather than subdividing it further. ``srt:ConsolidationItemsAxis =
#: us-gaap:OperatingSegmentsMember`` is the standard way of saying "this is the
#: operating-segment view", not "this is a narrower slice". Facts carrying only
#: these axes alongside the segment axis are still the segment's own facts.
NON_SUBDIVIDING_AXES = frozenset({
    "srt_ConsolidationItemsAxis",
    "us-gaap_ConsolidationItemsAxis",
})

#: Members of :data:`NON_SUBDIVIDING_AXES` that mean "the operating segments".
NON_SUBDIVIDING_MEMBERS = frozenset({
    "us-gaap_OperatingSegmentsMember",
    "OperatingSegmentsMember",
})


@dataclass(frozen=True)
class AxisSemantics:
    """What a dimensional axis means, established from taxonomy relationships."""

    axis_qname: str
    domain_qname: Optional[str] = None
    member_qnames: Tuple[str, ...] = ()
    #: ``operating_segment`` | ``geography`` | ``product`` | ``legal_entity``
    #: | ``other_dimension`` | ``unknown``
    classification: str = "unknown"
    evidence: str = ""
    reasons: Tuple[str, ...] = ()

    @property
    def is_operating_segment(self) -> bool:
        return self.classification == "operating_segment"

    def as_dict(self) -> Dict[str, Any]:
        return {
            "axis_qname": self.axis_qname,
            "domain_qname": self.domain_qname,
            "member_qnames": list(self.member_qnames),
            "classification": self.classification,
            "evidence": self.evidence,
            "reasons": list(self.reasons),
        }


def classify_domain(domain_qname: Optional[str], axis_qname: str) -> Tuple[str, str]:
    """Classify an axis from its domain QName. Returns ``(class, evidence)``.

    The domain is authoritative: the XBRL Dimensions specification requires the
    domain to enumerate the axis's legal members, so the domain's own taxonomy
    name is the closest thing to a machine-readable definition of meaning.
    """
    dom = canonical_qname(domain_qname)

    if dom and dom in {canonical_qname(d) for d in BUSINESS_SEGMENT_DOMAINS}:
        return (
            "operating_segment",
            f"domain {domain_qname} is a declared business-segment domain",
        )

    if not dom:
        # No domain arc at all: the axis is not dimensionally defined in this
        # filing's own linkbases. Do not guess from the name.
        return (
            "unknown",
            "axis has no dimension-domain arc in the filing's definition linkbase",
        )

    if "Geograph" in dom:
        return "geography", f"domain {domain_qname} is a geographical domain"
    if "Product" in dom or "Service" in dom:
        return "product", f"domain {domain_qname} is a product/service domain"
    if "ClassOfStock" in dom or "LegalEntit" in dom or "Subsidiar" in dom:
        return "legal_entity", f"domain {domain_qname} is a legal-entity/class domain"
    if any(m in dom for m in NON_OPERATING_DOMAIN_MARKERS):
        return "other_dimension", f"domain {domain_qname} is not a segment domain"

    # A domain we cannot classify. The axis name is *not* evidence.
    return (
        "unknown",
        f"domain {domain_qname} does not match any known segment or "
        f"non-segment taxonomy pattern",
    )


# ---------------------------------------------------------------------------
# Parsed filing model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class XbrlFact:
    """One numeric fact from a filing instance, with its full context."""

    concept: str  #: local name, e.g. ``Revenues``
    concept_qname: str  #: ``us-gaap:Revenues`` when the prefix is resolvable
    namespace: str
    value: float
    decimals: Optional[int]
    unit_ref: str
    unit_measures: Tuple[str, ...]
    context_id: str
    period_start: Optional[str]
    period_end: Optional[str]
    period_type: str  #: ``duration`` | ``instant``
    dimensions: Tuple[Tuple[str, str], ...]  #: ((axis, member), ...) — FULL set

    @property
    def dimension_map(self) -> Dict[str, str]:
        return dict(self.dimensions)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "concept": self.concept,
            "concept_qname": self.concept_qname,
            "namespace": self.namespace,
            "value": self.value,
            "decimals": self.decimals,
            "unit_ref": self.unit_ref,
            "unit_measures": list(self.unit_measures),
            "context_id": self.context_id,
            "period_start": self.period_start,
            "period_end": self.period_end,
            "period_type": self.period_type,
            "dimensions": {k: v for k, v in self.dimensions},
        }


@dataclass
class FilingTaxonomy:
    """Definition/label relationships gathered from a filing's linkbases."""

    #: axis qname -> domain qname
    axis_to_domain: Dict[str, str] = field(default_factory=dict)
    #: domain qname -> member qnames (ordered, de-duplicated)
    domain_to_members: Dict[str, List[str]] = field(default_factory=dict)
    #: member qname -> label
    member_labels: Dict[str, str] = field(default_factory=dict)
    #: concept qname -> documentation
    concept_documentation: Dict[str, str] = field(default_factory=dict)
    #: presentation roles seen, for provenance reporting
    roles: List[str] = field(default_factory=list)
    #: artifacts consumed, with their sha256
    sources: Dict[str, str] = field(default_factory=dict)

    def semantics_for(self, axis_qname: str) -> AxisSemantics:
        dom = self.axis_to_domain.get(axis_qname)
        members = tuple(self.domain_to_members.get(dom or "", ()))
        classification, evidence = classify_domain(dom, axis_qname)
        return AxisSemantics(
            axis_qname=axis_qname,
            domain_qname=dom,
            member_qnames=members,
            classification=classification,
            evidence=evidence,
        )

    def operating_segment_axes(self) -> List[str]:
        return sorted(
            a for a in self.axis_to_domain
            if self.semantics_for(a).is_operating_segment
        )


# ---------------------------------------------------------------------------
# Small XML helpers
# ---------------------------------------------------------------------------


def _local(tag: str) -> str:
    """Strip any ``{namespace}`` or ``prefix:`` decoration from a name."""
    if "}" in tag:
        tag = tag.split("}", 1)[1]
    if ":" in tag:
        tag = tag.split(":", 1)[1]
    return tag


def _namespace_of(tag: str) -> str:
    if tag.startswith("{"):
        return tag[1:].split("}", 1)[0]
    return ""


def _href_local(href: str) -> str:
    """``https://.../us-gaap-2025.xsd#us-gaap_Revenues`` -> ``us-gaap_Revenues``."""
    return href.rsplit("#", 1)[-1]


def canonical_qname(name: Optional[str]) -> str:
    """Normalise a QName so instance and linkbase spellings compare equal.

    The same concept is written ``us-gaap:StatementBusinessSegmentsAxis`` in an
    instance's ``dimension`` attribute but ``us-gaap_StatementBusinessSegmentsAxis``
    in a linkbase ``href`` fragment. Both denote one thing, so both are folded to
    the underscore form before any comparison.
    """
    if not name:
        return ""
    n = _href_local(str(name)).strip()
    if ":" in n:
        prefix, local = n.split(":", 1)
        n = f"{prefix}_{local}"
    return n


def _to_float(text: Optional[str]) -> Optional[float]:
    if text is None:
        return None
    t = text.strip().replace(",", "")
    if not t or t in {"-", "—"}:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def _to_int(text: Optional[str]) -> Optional[int]:
    if text is None:
        return None
    try:
        return int(text.strip())
    except (ValueError, AttributeError):
        return None


# ---------------------------------------------------------------------------
# Instance document parsing
# ---------------------------------------------------------------------------


def parse_instance(
    xml_text: str,
    *,
    namespace_prefixes: Optional[Dict[str, str]] = None,
) -> Tuple[List[XbrlFact], Dict[str, Tuple[str, ...]], Dict[str, Dict[str, Any]]]:
    """Parse facts, units and contexts from an XBRL instance document.

    Returns ``(facts, units, contexts)``. Facts whose context is missing are
    dropped: a fact with no context has no issuer, period or dimension, so it
    cannot be evidence for anything.
    """
    if not xml_text:
        return [], {}, {}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        log.debug(f"instance parse error: {exc}")
        return [], {}, {}

    prefixes = dict(namespace_prefixes or {})

    # ---- contexts ------------------------------------------------------
    contexts: Dict[str, Dict[str, Any]] = {}
    for el in root.iter():
        if _local(el.tag) != "context":
            continue
        cid = el.get("id")
        if not cid:
            continue
        ctx: Dict[str, Any] = {
            "period_start": None,
            "period_end": None,
            "period_type": None,
            "dimensions": [],
            "entity_identifier": None,
            "typed_dimensions": [],
        }
        for sub in el.iter():
            name = _local(sub.tag)
            text = (sub.text or "").strip()
            if name == "instant" and text:
                ctx["period_end"] = text
                ctx["period_type"] = "instant"
            elif name == "startDate" and text:
                ctx["period_start"] = text
                if ctx["period_type"] is None:
                    ctx["period_type"] = "duration"
            elif name == "endDate" and text and not ctx["period_end"]:
                ctx["period_end"] = text
                ctx["period_type"] = "duration"
            elif name == "identifier" and text:
                ctx["entity_identifier"] = text
            elif name == "explicitMember" and text:
                axis = _href_local(sub.get("dimension") or "")
                member = _href_local(text)
                if axis and member:
                    ctx["dimensions"].append((axis, member))
            elif name == "typedMember":
                # Preserved, never interpreted as a business segment.
                axis = _href_local(sub.get("dimension") or "")
                inner = "".join(sub.itertext()).strip()
                if axis:
                    ctx["typed_dimensions"].append((axis, inner))
        contexts[cid] = ctx

    # ---- units ---------------------------------------------------------
    units: Dict[str, Tuple[str, ...]] = {}
    for el in root.iter():
        if _local(el.tag) != "unit":
            continue
        uid = el.get("id")
        if not uid:
            continue
        # The currency code is the measure element's *text* (``iso4217:USD``),
        # not its tag name.
        measures = tuple(
            canonical_qname((m.text or "").strip())
            for m in el.iter()
            if _local(m.tag) == "measure" and (m.text or "").strip()
        )
        units[uid] = measures

    # ---- facts ---------------------------------------------------------
    facts: List[XbrlFact] = []
    for el in root.iter():
        cref = el.get("contextRef")
        if not cref or el.text is None:
            continue
        value = _to_float(el.text)
        if value is None:
            continue
        ctx = contexts.get(cref)
        if ctx is None:
            continue

        ns = _namespace_of(el.tag)
        local_name = _local(el.tag)
        prefix = prefixes.get(ns)
        qname = f"{prefix}:{local_name}" if prefix else local_name
        unit_ref = el.get("unitRef") or ""

        facts.append(
            XbrlFact(
                concept=local_name,
                concept_qname=qname,
                namespace=ns,
                value=value,
                decimals=_to_int(el.get("decimals")),
                unit_ref=unit_ref,
                unit_measures=units.get(unit_ref, ()),
                context_id=cref,
                period_start=ctx["period_start"],
                period_end=ctx["period_end"],
                period_type=ctx["period_type"] or "",
                dimensions=tuple(ctx["dimensions"]),
            )
        )

    return facts, units, contexts


def namespace_prefixes_from_root(xml_text: str) -> Dict[str, str]:
    """Best-effort namespace -> prefix map for building readable QNames."""
    out: Dict[str, str] = {}
    try:
        for _event, (prefix, uri) in ET.iterparse(
            _string_stream(xml_text), events=("start-ns",)
        ):
            if uri and prefix and uri not in out:
                out[uri] = prefix
    except Exception:
        return {}
    return out


class _StringStream:
    """Minimal file-like wrapper so ``iterparse`` can read an in-memory string."""

    def __init__(self, data: str) -> None:
        import io

        self._buf = io.BytesIO(data.encode("utf-8"))

    def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)


def _string_stream(data: str) -> "_StringStream":
    return _StringStream(data)


# ---------------------------------------------------------------------------
# Linkbase parsing
# ---------------------------------------------------------------------------


def _iter_linkbase_docs(xml_texts: Sequence[str]) -> Iterable[ET.Element]:
    for text in xml_texts:
        if not text:
            continue
        try:
            yield ET.fromstring(text)
        except ET.ParseError as exc:
            log.debug(f"linkbase parse error: {exc}")
            continue


def build_taxonomy(xml_texts: Sequence[str]) -> FilingTaxonomy:
    """Collect dimension/label relationships from schema and linkbase documents.

    Handles both layouts seen in real filings:

    * separate ``*_def.xml`` / ``*_lab.xml`` files (CAT, JPM), and
    * linkbases embedded directly inside the ``.xsd`` (BRK-B).
    """
    tax = FilingTaxonomy()
    roles: List[str] = []

    for root in _iter_linkbase_docs(xml_texts):
        loc: Dict[str, str] = {}
        for el in root.iter():
            if _local(el.tag) == "loc":
                label = el.get(_XLINK + "label")
                href = el.get(_XLINK + "href") or ""
                if label:
                    loc[label] = _href_local(href)

        for el in root.iter():
            tag = _local(el.tag)

            if tag in ("definitionLink", "labelLink", "presentationLink"):
                role = el.get(_XLINK + "role")
                if role and role not in roles:
                    roles.append(role)
                continue

            if tag == "definitionArc":
                role = el.get(_XLINK + "arcrole") or ""
                frm = loc.get(el.get(_XLINK + "from") or "", "")
                to = loc.get(el.get(_XLINK + "to") or "", "")
                if not frm or not to:
                    continue
                if role.endswith("dimension-domain"):
                    tax.axis_to_domain[frm] = to
                elif role.endswith("domain-member"):
                    bucket = tax.domain_to_members.setdefault(frm, [])
                    if to not in bucket:
                        bucket.append(to)
                continue

            if tag == "label":
                role = (el.get(_XLINK + "role") or "").rsplit("/", 1)[-1]
                frm = loc.get(el.get(_XLINK + "from") or "", "")
                text = "".join(el.itertext()).strip()
                if not frm or not text:
                    continue
                if role in ("label", "terseLabel"):
                    tax.member_labels.setdefault(frm, text)
                elif role == "documentation":
                    tax.concept_documentation.setdefault(frm, text)

    tax.roles = roles
    return tax


# ---------------------------------------------------------------------------
# Filing artifact retrieval (cached, offline-replayable)
# ---------------------------------------------------------------------------

_DEFAULT_CACHE_DIR = (
    Path(__file__).resolve().parent.parent / ".cache" / "sec_segment_xbrl"
)


@dataclass(frozen=True)
class ArtifactRef:
    """A retrieved (or cache-hit) filing artifact."""

    name: str
    url: str
    sha256: str
    size: int
    retrieved_at: str
    from_cache: bool
    path: Optional[Path] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "url": self.url,
            "sha256": self.sha256,
            "size": self.size,
            "retrieved_at": self.retrieved_at,
            "from_cache": self.from_cache,
        }


class FilingArtifactStore:
    """Fetch and cache SEC filing artifacts, with strict offline behaviour.

    Cache layout::

        <root>/<cik>/<accession>/v<parser>/<artifact-name>
        <root>/<cik>/<accession>/v<parser>/<artifact-name>.meta.json

    Including CIK *and* accession *and* the parser version in the path makes a
    cross-company or cross-period collision impossible, and makes a parser
    upgrade start from a clean namespace rather than reusing a stale verdict.
    """

    def __init__(
        self,
        root: Optional[Path] = None,
        *,
        offline: bool = False,
        client: Any = None,
        user_agent: str = SEC_USER_AGENT,
        max_retries: int = 3,
        backoff_seconds: float = 1.5,
        timeout_seconds: float = 60.0,
        parser_version: str = PARSER_VERSION,
    ) -> None:
        # T354/T356: reject an arbitrary caller client before it can issue a
        # request; the client's own fetch is also guarded.
        from data.sec_edgar_client import require_evidence_client

        require_evidence_client(client, what="FilingArtifactStore")
        self._root = Path(root) if root else _DEFAULT_CACHE_DIR
        self._offline = offline
        self._client = client
        self._ua = user_agent
        self._max_retries = max(1, int(max_retries))
        self._backoff = float(backoff_seconds)
        self._timeout = float(timeout_seconds)
        self._parser_version = parser_version

    # -- paths -----------------------------------------------------------
    def _dir_for(self, cik: str, accession: str) -> Path:
        acc_nodash = (accession or "").replace("-", "")
        return self._root / str(cik).lstrip("0") / acc_nodash / f"v{self._parser_version}"

    def _path_for(self, cik: str, accession: str, name: str) -> Path:
        return self._dir_for(cik, accession) / name

    # -- http ------------------------------------------------------------
    def _http_get(self, url: str) -> Optional[Any]:
        if self._offline:
            return None
        client = self._client
        if client is None:
            from data.sec_edgar_client import fetch_sec_bounded

            # Production: the authorized bounded transport. No client argument —
            # the transport is resolved and re-authorized inside the bridge.
            return fetch_sec_bounded(url)
        # Test-only seam. Production never reaches this branch: ``client`` can
        # only be set when an explicit test context was active at construction.

        # T354: an injected client is a read-only evidence source; it confers
        # no transport authority (guarded at the client itself).
        for attempt in range(self._max_retries):
            try:
                resp = client.get(url, headers={"User-Agent": self._ua})
            except Exception as exc:
                log.debug(f"fetch failed ({attempt + 1}/{self._max_retries}) {url}: {exc}")
                if attempt == self._max_retries - 1:
                    return None
                time.sleep(self._backoff * (2 ** attempt))
                continue

            status = getattr(resp, "status_code", 0)
            if status == 200:
                return resp
            # 429 / 5xx are retryable; 403 / 404 are terminal.
            if status in (429, 500, 502, 503, 504):
                log.debug(f"retryable status {status} for {url}")
                if attempt == self._max_retries - 1:
                    return resp
                time.sleep(self._backoff * (2 ** attempt))
                continue
            return resp
        return None

    # -- public API ------------------------------------------------------
    def fetch(self, cik: str, accession: str, name: str) -> Optional[ArtifactRef]:
        """Return an artifact, from cache when present. Never fabricates."""
        path = self._path_for(cik, accession, name)
        meta_path = path.with_suffix(path.suffix + ".meta.json")

        if path.exists() and meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                data = path.read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                if digest == meta.get("sha256"):
                    return ArtifactRef(
                        name=name,
                        url=meta.get("url", ""),
                        sha256=digest,
                        size=len(data),
                        retrieved_at=meta.get("retrieved_at", ""),
                        from_cache=True,
                        path=path,
                    )
                log.debug(f"cache digest mismatch for {name}; refetching")
            except Exception as exc:
                log.debug(f"cache read failed for {name}: {exc}")

        if self._offline:
            return None

        acc_nodash = (accession or "").replace("-", "")
        url = _SEC_ARCHIVE_FILE.format(cik=str(cik).lstrip("0"), accession=acc_nodash, name=name)
        resp = self._http_get(url)
        if resp is None or getattr(resp, "status_code", 0) != 200:
            return None
        body = getattr(resp, "content", None)
        if not body:
            return None

        digest = hashlib.sha256(body).hexdigest()
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            meta_path.write_text(
                json.dumps(
                    {
                        "url": url,
                        "sha256": digest,
                        "size": len(body),
                        "retrieved_at": stamp,
                        "parser_version": self._parser_version,
                    },
                    indent=1,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
        except Exception as exc:
            log.debug(f"cache write failed for {name}: {exc}")

        return ArtifactRef(
            name=name,
            url=url,
            sha256=digest,
            size=len(body),
            retrieved_at=stamp,
            from_cache=False,
            path=path,
        )

    def fetch_json(self, url: str, *, cik: str, accession: str, name: str) -> Optional[dict]:
        """Fetch a small JSON index (submissions / directory listing), cached."""
        path = self._path_for(cik, accession, name)
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
        if self._offline:
            return None
        resp = self._http_get(url)
        if resp is None or getattr(resp, "status_code", 0) != 200:
            return None
        try:
            body = resp.json()
        except Exception:
            return None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body), encoding="utf-8")
        except Exception:
            pass
        return body

    def read_text(self, ref: ArtifactRef) -> Optional[str]:
        if ref.path is None or not ref.path.exists():
            return None
        try:
            return ref.path.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            log.debug(f"artifact read failed for {ref.name}: {exc}")
            return None


# ---------------------------------------------------------------------------
# Evidence contract
# ---------------------------------------------------------------------------


@dataclass
class SegmentXbrlEvidence:
    """The complete, serializable evidence chain for one claimed segment.

    Field naming follows the sprint contract. Every field that could not be
    established stays ``None`` / empty — a missing field is never filled with a
    plausible-looking substitute.
    """

    issuer_cik: Optional[str] = None
    accession_number: Optional[str] = None
    form_type: Optional[str] = None
    filing_date: Optional[str] = None
    reporting_period: Optional[str] = None

    instance_document: Optional[str] = None
    instance_sha256: Optional[str] = None
    taxonomy_entrypoints: List[str] = field(default_factory=list)

    axis_qname: Optional[str] = None
    member_qname: Optional[str] = None
    member_label: Optional[str] = None
    dimension_role: Optional[str] = None

    context_ids: List[str] = field(default_factory=list)
    matched_concepts: List[str] = field(default_factory=list)
    matched_fact_values: Dict[str, float] = field(default_factory=dict)
    matched_units: Dict[str, str] = field(default_factory=dict)
    matched_periods: Dict[str, str] = field(default_factory=dict)
    fact_decimals: Dict[str, Optional[int]] = field(default_factory=dict)
    #: When a metric is stated more than once with different values, the
    #: precedence rule picks one and this records every candidate by context id.
    alternative_values: Dict[str, Dict[str, float]] = field(default_factory=dict)

    #: Verdict dimensions. Each is decided independently; none is inferred from
    #: another. In particular ``segment_associated`` never implies the last
    #: three — association is one evidence component, not a promotion.
    segment_associated: bool = False
    source_authoritatively_verified: bool = False
    period_validated: bool = False
    economic_activity_validated: bool = False
    valuation_basis_validated: bool = False
    reconciliation_validated: bool = False

    validation_status: str = PENDING_VALIDATION
    reason_codes: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)

    retrieved_at: Optional[str] = None
    parser_version: str = PARSER_VERSION
    evidence_schema_version: str = EVIDENCE_SCHEMA_VERSION
    artifacts: List[Dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "issuer_cik": self.issuer_cik,
            "accession_number": self.accession_number,
            "form_type": self.form_type,
            "filing_date": self.filing_date,
            "reporting_period": self.reporting_period,
            "instance_document": self.instance_document,
            "instance_sha256": self.instance_sha256,
            "taxonomy_entrypoints": list(self.taxonomy_entrypoints),
            "axis_qname": self.axis_qname,
            "member_qname": self.member_qname,
            "member_label": self.member_label,
            "dimension_role": self.dimension_role,
            "context_ids": list(self.context_ids),
            "matched_concepts": list(self.matched_concepts),
            "matched_fact_values": dict(self.matched_fact_values),
            "matched_units": dict(self.matched_units),
            "matched_periods": dict(self.matched_periods),
            "fact_decimals": dict(self.fact_decimals),
            "alternative_values": {
                k: dict(v) for k, v in self.alternative_values.items()
            },
            "segment_associated": self.segment_associated,
            "source_authoritatively_verified": self.source_authoritatively_verified,
            "period_validated": self.period_validated,
            "economic_activity_validated": self.economic_activity_validated,
            "valuation_basis_validated": self.valuation_basis_validated,
            "reconciliation_validated": self.reconciliation_validated,
            "validation_status": self.validation_status,
            "reason_codes": list(self.reason_codes),
            "reasons": list(self.reasons),
            "retrieved_at": self.retrieved_at,
            "parser_version": self.parser_version,
            "evidence_schema_version": self.evidence_schema_version,
            "artifacts": list(self.artifacts),
        }

    def fail(self, status: str, code: str, reason: str) -> "SegmentXbrlEvidence":
        """Record a terminal failure. Never promotes any verdict flag."""
        self.validation_status = status
        self.reason_codes.append(code)
        self.reasons.append(reason)
        self.segment_associated = False
        return self


# ---------------------------------------------------------------------------
# Financial concept matching
# ---------------------------------------------------------------------------

#: Candidate revenue concepts, in preference order. Bank revenue is *not*
#: ``Revenues`` — JPM reports ``RevenuesNetOfInterestExpense`` — so the concept
#: is resolved from the filing, never assumed from the sector.
REVENUE_CONCEPTS: Tuple[str, ...] = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "RevenuesNetOfInterestExpense",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
    "SalesRevenueServicesNet",
    "RevenueFromContractsWithCustomers",
    "InterestAndDividendIncomeOperating",
)

OPERATING_INCOME_CONCEPTS: Tuple[str, ...] = (
    "OperatingIncomeLoss",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "ProfitLossFromOperatingActivities",
)

METRIC_CONCEPTS: Dict[str, Tuple[str, ...]] = {
    "revenue": REVENUE_CONCEPTS,
    "ebit": OPERATING_INCOME_CONCEPTS,
}


def tolerance_for_decimals(decimals: Optional[int], value: float) -> float:
    """Half a unit in the last reported digit, per the XBRL ``decimals`` rule.

    ``decimals=-6`` on ``30,145,000,000`` means the figure is accurate to the
    nearest million, so the tolerance is 500,000. When ``decimals`` is absent we
    fall back to a *tight* relative tolerance: a generous default is exactly how
    unrelated figures start looking equal.
    """
    if decimals is None:
        return abs(value) * 1e-9 + 1e-6
    return 0.5 * (10 ** (-decimals))


def values_match(claimed: float, reported: float, decimals: Optional[int]) -> bool:
    """True when ``claimed`` equals ``reported`` within the reported precision."""
    return abs(float(claimed) - float(reported)) <= tolerance_for_decimals(decimals, reported)


# ---------------------------------------------------------------------------
# Resolver
# ---------------------------------------------------------------------------


@dataclass
class FilingEvidenceBundle:
    """Everything loaded for one filing, before any segment is considered."""

    cik: str
    accession: str
    form: str
    filing_date: str
    reporting_period: str
    instance_name: str
    instance: ArtifactRef
    facts: List[XbrlFact]
    taxonomy: FilingTaxonomy
    taxonomy_entrypoints: List[str]
    artifacts: List[ArtifactRef]


class SecSegmentXbrlResolver:
    """Resolve a claimed SOTP segment against a specific SEC filing's XBRL.

    This is the trusted side of the boundary: it takes a citation and a claim,
    and returns evidence. It never accepts a caller-supplied verdict.
    """

    def __init__(
        self,
        *,
        store: Optional[FilingArtifactStore] = None,
        cache_root: Optional[Path] = None,
        offline: bool = False,
        client: Any = None,
    ) -> None:
        self._store = store or FilingArtifactStore(
            cache_root, offline=offline, client=client
        )
        self._filing_cache: Dict[Tuple[str, str], Optional[FilingEvidenceBundle]] = {}

    # -- filing identity -------------------------------------------------
    def load_filing(
        self,
        cik: str,
        accession: str,
        *,
        expected_form: Optional[str] = None,
        expected_period: Optional[str] = None,
    ) -> Tuple[Optional[FilingEvidenceBundle], SegmentXbrlEvidence]:
        """Load one exact filing by accession. Never substitutes another filing."""
        ev = SegmentXbrlEvidence(
            issuer_cik=cik,
            accession_number=accession,
            form_type=expected_form,
            reporting_period=expected_period,
        )

        key = (str(cik), str(accession))
        if key in self._filing_cache:
            cached = self._filing_cache[key]
            if cached is None:
                return None, ev.fail(
                    SOURCE_NOT_FOUND,
                    "FILING_UNAVAILABLE",
                    f"filing {accession} for CIK {cik} could not be loaded",
                )
            return cached, ev

        acc_nodash = str(accession).replace("-", "")
        index = self._store.fetch_json(
            _SEC_FILING_INDEX.format(cik=str(cik).lstrip("0"), accession=acc_nodash),
            cik=str(cik),
            accession=str(accession),
            name="_index.json",
        )
        if not index:
            self._filing_cache[key] = None
            return None, ev.fail(
                SOURCE_NOT_FOUND,
                "FILING_INDEX_UNAVAILABLE",
                f"filing directory index for accession {accession} could not be "
                "retrieved; the exact filing is required and no substitute is used",
            )

        names = [
            str(it.get("name"))
            for it in ((index.get("directory") or {}).get("item") or [])
            if isinstance(it, dict) and it.get("name")
        ]
        if not names:
            self._filing_cache[key] = None
            return None, ev.fail(
                SOURCE_NOT_FOUND,
                "FILING_DIRECTORY_EMPTY",
                f"filing directory for accession {accession} listed no artifacts",
            )

        instance_name = _pick_instance(names)
        if not instance_name:
            self._filing_cache[key] = None
            return None, ev.fail(
                SOURCE_NOT_FOUND,
                "INSTANCE_NOT_FOUND",
                f"accession {accession} contains no XBRL instance document",
            )

        instance_ref = self._store.fetch(str(cik), str(accession), instance_name)
        if instance_ref is None:
            self._filing_cache[key] = None
            return None, ev.fail(
                SOURCE_NOT_FOUND,
                "INSTANCE_UNAVAILABLE",
                f"XBRL instance {instance_name} for accession {accession} could "
                "not be retrieved from cache or network",
            )
        instance_text = self._store.read_text(instance_ref)
        if not instance_text:
            self._filing_cache[key] = None
            return None, ev.fail(
                SOURCE_NOT_FOUND,
                "INSTANCE_EMPTY",
                f"XBRL instance {instance_name} is empty or unreadable",
            )

        prefixes = namespace_prefixes_from_root(instance_text)
        facts, _units, _contexts = parse_instance(
            instance_text, namespace_prefixes=prefixes
        )
        if not facts:
            self._filing_cache[key] = None
            return None, ev.fail(
                UNSUPPORTED_TAXONOMY,
                "NO_FACTS_PARSED",
                f"instance {instance_name} yielded no parseable numeric facts",
            )

        # ---- taxonomy resources ---------------------------------------
        linkbase_texts: List[str] = []
        entrypoints: List[str] = []
        artifacts: List[ArtifactRef] = [instance_ref]
        for name in names:
            low = name.lower()
            if low.endswith((".xsd", "_def.xml", "_lab.xml", "_pre.xml")):
                ref = self._store.fetch(str(cik), str(accession), name)
                if ref is None:
                    continue
                text = self._store.read_text(ref)
                if not text:
                    continue
                linkbase_texts.append(text)
                artifacts.append(ref)
                entrypoints.append(name)

        taxonomy = build_taxonomy(linkbase_texts)

        form, filing_date, reporting_period, filed_by_issuer = self._filing_metadata(
            str(cik), str(accession), facts, expected_form, expected_period
        )
        if not filed_by_issuer:
            # EDGAR serves a filing directory under any CIK in the URL, so a
            # real accession can be fetched through the wrong issuer's path.
            # Attribution therefore has to come from the issuer's own
            # submissions index, not from the URL that happened to work.
            self._filing_cache[key] = None
            return None, ev.fail(
                SOURCE_NOT_FOUND,
                "ACCESSION_NOT_FILED_BY_ISSUER",
                f"accession {accession} does not appear in the submissions index "
                f"for CIK {cik}; it cannot be attributed to this issuer",
            )

        loaded = FilingEvidenceBundle(
            cik=str(cik),
            accession=str(accession),
            form=form,
            filing_date=filing_date,
            reporting_period=reporting_period,
            instance_name=instance_name,
            instance=instance_ref,
            facts=facts,
            taxonomy=taxonomy,
            taxonomy_entrypoints=entrypoints,
            artifacts=artifacts,
        )
        self._filing_cache[key] = loaded

        ev.form_type = form
        ev.filing_date = filing_date
        ev.reporting_period = reporting_period
        ev.instance_document = instance_name
        ev.instance_sha256 = instance_ref.sha256
        ev.taxonomy_entrypoints = entrypoints
        ev.retrieved_at = _stamp_of(artifacts)
        ev.artifacts = [a.as_dict() for a in artifacts]

        if expected_form and form and form != expected_form:
            return None, ev.fail(
                SOURCE_NOT_FOUND,
                "FORM_MISMATCH",
                f"accession {accession} is a {form}, not the expected {expected_form}",
            )
        if expected_period and reporting_period:
            from analysis.segment_provenance import periods_match

            if not periods_match(expected_period, reporting_period):
                return None, ev.fail(
                    PERIOD_MISMATCH,
                    "FILING_PERIOD_MISMATCH",
                    f"claimed period {expected_period} does not match the filing's "
                    f"period {reporting_period}",
                )

        return loaded, ev

    def _filing_metadata(
        self,
        cik: str,
        accession: str,
        facts: Sequence[XbrlFact],
        expected_form: Optional[str],
        expected_period: Optional[str],
    ) -> Tuple[str, str, str, bool]:
        """Determine form / filing date / period from the submissions index.

        The fourth element reports whether the accession was found in *this*
        issuer's index. EDGAR will serve a filing directory under any CIK, so
        this flag is the only trustworthy statement of attribution.
        """
        acc_nodash = accession.replace("-", "")
        subs = self._store.fetch_json(
            _SEC_SUBMISSIONS.format(cik=str(cik).lstrip("0").zfill(10)),
            cik=str(cik),
            accession=accession,
            name="_submissions.json",
        )
        if subs:
            recent = ((subs.get("filings") or {}).get("recent")) or {}
            accs = recent.get("accessionNumber") or []
            for i, acc in enumerate(accs):
                if str(acc).replace("-", "") != acc_nodash:
                    continue
                form = _at(recent.get("form"), i) or (expected_form or "")
                fdate = _at(recent.get("filingDate"), i) or ""
                period = _at(recent.get("reportDate"), i) or expected_period or ""
                return form, fdate, period, True

        # Not in this issuer's index: report the period but never imply
        # attribution.
        period = expected_period or _dominant_duration_end(facts) or ""
        return expected_form or "", "", period, False

    # -- segment resolution ---------------------------------------------
    def resolve_segment(
        self,
        filing: FilingEvidenceBundle,
        *,
        label: str,
        activity: str = "",
        claimed: Optional[Dict[str, float]] = None,
        claimed_period: Optional[str] = None,
        member_qname: Optional[str] = None,
        authoritative_read: bool = False,
    ) -> SegmentXbrlEvidence:
        """Associate one claimed segment with facts in ``filing``.

        ``claimed`` maps metric name (``revenue`` / ``ebit``) to the asserted
        value. Association requires the filing to disclose those metrics for the
        matched member; a label alone is never sufficient.

        ``authoritative_read`` inverts the direction of trust: instead of
        checking a caller-supplied number against the filing, it reports the
        number the filing itself states. Use it to *construct* a verified fact
        (see :mod:`analysis.verified_fact`); it never accepts caller values, so
        it cannot be used to launder a claim. Only one metric may be read at a
        time — a fact binds exactly one concept.
        """
        ev = SegmentXbrlEvidence(
            issuer_cik=filing.cik,
            accession_number=filing.accession,
            form_type=filing.form,
            filing_date=filing.filing_date,
            reporting_period=filing.reporting_period,
            instance_document=filing.instance_name,
            instance_sha256=filing.instance.sha256,
            taxonomy_entrypoints=list(filing.taxonomy_entrypoints),
            retrieved_at=_stamp_of(filing.artifacts),
            artifacts=[a.as_dict() for a in filing.artifacts],
        )

        segment_axes = filing.taxonomy.operating_segment_axes()
        if not segment_axes:
            return ev.fail(
                SEGMENT_MEMBER_NOT_FOUND,
                "NO_OPERATING_SEGMENT_AXIS",
                "the filing's definition linkbase defines no business-segment "
                "axis; a segment-like dimension (geography, product, legal "
                "entity, financing-receivable portfolio) is not an operating "
                "segment",
            )

        match = self._match_member(
            filing, segment_axes, label=label, member_qname=member_qname
        )
        if match is None:
            return ev.fail(
                SEGMENT_MEMBER_NOT_FOUND,
                "SEGMENT_MEMBER_NOT_FOUND",
                f"no unambiguous operating-segment member in accession "
                f"{filing.accession} matches {label!r}",
            )
        axis_qname, member, member_label, match_basis = match

        semantics = filing.taxonomy.semantics_for(axis_qname)
        ev.axis_qname = axis_qname
        ev.member_qname = member
        ev.member_label = member_label
        ev.dimension_role = semantics.classification
        ev.source_authoritatively_verified = True
        ev.reason_codes.append(f"MEMBER_MATCHED_BY_{match_basis}")

        period = claimed_period or filing.reporting_period
        fact_result = self._match_facts(
            filing,
            axis_qname=axis_qname,
            member=member,
            claimed=claimed or {},
            period=period,
            authoritative_metric=(
                next(iter(claimed), None) if authoritative_read and claimed else None
            ),
        )

        ev.context_ids = sorted({f.context_id for f in fact_result["facts"]})
        ev.matched_concepts = sorted({f.concept_qname for f in fact_result["facts"]})
        ev.matched_fact_values = fact_result["values"]
        ev.matched_units = fact_result["units"]
        ev.matched_periods = fact_result["periods"]
        ev.fact_decimals = fact_result["decimals"]
        ev.alternative_values = fact_result.get("alternatives", {})

        if fact_result["status"] != VERIFIED:
            ev.validation_status = fact_result["status"]
            ev.reason_codes.extend(fact_result["codes"])
            ev.reasons.extend(fact_result["reasons"])
            # Associated dimensionally, but not evidenced by facts: exactly the
            # "label exists, numbers do not" case.
            ev.segment_associated = False
            return ev

        ev.period_validated = True
        ev.segment_associated = True
        ev.validation_status = VERIFIED
        ev.reasons.append(
            f"segment {member!r} is disclosed in accession {filing.accession} "
            f"under {axis_qname} for period {period}"
        )
        # Deliberately NOT set: economic_activity_validated,
        # valuation_basis_validated, reconciliation_validated. Association is
        # one evidence component, not a promotion to SOLVED.
        return ev

    # -- member matching -------------------------------------------------
    def _match_member(
        self,
        filing: FilingEvidenceBundle,
        segment_axes: Sequence[str],
        *,
        label: str,
        member_qname: Optional[str],
    ) -> Optional[Tuple[str, str, Optional[str], str]]:
        """Return ``(axis, member, label, basis)`` or ``None`` when ambiguous.

        Order: explicit QName, exact member QName, exact normalised taxonomy
        label. Fuzzy similarity never decides alone; several plausible members
        yield ``None`` rather than a silent first-match.
        """
        tax = filing.taxonomy
        norm_label = _normalize_label(label)

        if member_qname:
            target = canonical_qname(member_qname)
            for axis in segment_axes:
                for m in tax.semantics_for(axis).member_qnames:
                    if canonical_qname(m) == target:
                        return axis, m, tax.member_labels.get(m), "EXPLICIT_QNAME"

        candidates: List[Tuple[str, str]] = []
        for axis in segment_axes:
            for m in tax.semantics_for(axis).member_qnames:
                if _normalize_label(_member_to_words(m)) == norm_label:
                    candidates.append((axis, m))
        if len(candidates) == 1:
            axis, m = candidates[0]
            return axis, m, tax.member_labels.get(m), "EXACT_QNAME"
        if len(candidates) > 1:
            return None

        label_hits: List[Tuple[str, str]] = []
        for axis in segment_axes:
            for m in tax.semantics_for(axis).member_qnames:
                ml = tax.member_labels.get(m)
                if ml and _normalize_label(ml) == norm_label:
                    label_hits.append((axis, m))
        if len(label_hits) == 1:
            axis, m = label_hits[0]
            return axis, m, tax.member_labels.get(m), "EXACT_TAXONOMY_LABEL"
        if len(label_hits) > 1:
            return None

        return None

    # -- fact matching ---------------------------------------------------
    def _match_facts(
        self,
        filing: FilingEvidenceBundle,
        *,
        axis_qname: str,
        member: str,
        claimed: Dict[str, float],
        period: Optional[str],
        authoritative_metric: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Find and validate the segment's financial facts.

        Enforces exact axis+member (no borrowed facts carrying extra
        dimensions), duration semantics, period equality, currency unit, and
        value equality within the reported ``decimals`` precision.

        ``authoritative_metric`` switches to read mode: the filing's own value
        for that single metric is returned and no caller-supplied number is
        consulted. Every structural check (member, period, unit, ambiguity)
        still applies, so read mode is strictly harder to satisfy than write
        mode, not a bypass of it.
        """
        from analysis.segment_provenance import normalize_period

        out: Dict[str, Any] = {
            "status": VERIFIED, "codes": [], "reasons": [], "facts": [],
            "values": {}, "units": {}, "periods": {}, "decimals": {},
            "alternatives": {},
        }

        target_period = normalize_period(period) if period else None
        if target_period is None:
            out["status"] = PERIOD_MISMATCH
            out["codes"].append("NO_CLAIMED_PERIOD")
            out["reasons"].append("no reporting period to match against")
            return out

        member_local = canonical_qname(member)
        axis_local = canonical_qname(axis_qname)

        # A fact belongs to the segment when the segment axis is present with
        # this exact member, and *every other* dimension is non-subdividing.
        # Real filings do not always emit the bare axis alone: JPM tags segment
        # revenue with ``srt:ConsolidationItemsAxis = OperatingSegmentsMember``
        # and CAT adds further statement-structure axes. Those describe how the
        # fact is presented, not a narrower slice of the business. A dimension
        # that genuinely subdivides (geography, product, class) disqualifies the
        # fact, because then it is not the segment total.
        scoped = [
            f for f in filing.facts
            if f.period_type == "duration"
            and _segment_member_of(f) == (axis_local, member_local)
            and _extra_dimensions_are_non_subdividing(f, axis_local)
        ]
        if not scoped:
            out["status"] = FACT_NOT_FOUND
            out["codes"].append("NO_DIMENSIONAL_FACTS")
            out["reasons"].append(
                f"no duration facts carry exactly {axis_local}={member_local}"
            )
            return out

        period_facts = [
            f for f in scoped if _period_matches(target_period, f.period_end)
        ]
        if not period_facts:
            out["status"] = PERIOD_MISMATCH
            out["codes"].append("FACT_PERIOD_MISMATCH")
            available = sorted({f.period_end or "" for f in scoped})
            out["reasons"].append(
                f"facts for {member_local} exist for periods {available} but none "
                f"match the claimed period {target_period}"
            )
            return out

        if authoritative_metric is not None:
            return self._read_authoritative_metric(
                period_facts, member_local, authoritative_metric, target_period, out
            )

        if not claimed:
            out["status"] = INSUFFICIENT_DATA
            out["codes"].append("NO_CLAIMED_VALUES")
            out["reasons"].append(
                f"member {member_local} is disclosed for {target_period}, but the "
                "segment asserted no financial values to verify"
            )
            return out

        used: List[XbrlFact] = []
        for metric, value in claimed.items():
            if value is None:
                continue
            concepts = METRIC_CONCEPTS.get(metric)
            if not concepts:
                out["codes"].append("UNKNOWN_METRIC")
                out["reasons"].append(f"no concept mapping for metric {metric!r}")
                continue

            hit, unit_label, problem = self._pick_fact(period_facts, concepts)
            if problem == "AMBIGUOUS":
                out["status"] = DIMENSION_AMBIGUOUS
                out["codes"].append(f"{metric.upper()}_AMBIGUOUS")
                dup = sorted({
                    f.value for f in period_facts
                    if f.concept in concepts
                })
                out["reasons"].append(
                    f"{member_local} discloses {metric} more than once for "
                    f"{target_period} with different values {dup}; the filing is "
                    "internally ambiguous and no value is chosen"
                )
                return out
            if hit is None:
                out["status"] = FACT_NOT_FOUND
                out["codes"].append(f"{metric.upper()}_NOT_DISCLOSED")
                out["reasons"].append(
                    f"{member_local} does not disclose a {metric} concept for "
                    f"{target_period} (tried {', '.join(concepts[:4])})"
                )
                return out

            fact = hit
            candidates = {
                f.context_id: f.value
                for f in period_facts
                if f.concept in concepts
            }
            if len({round(v, 6) for v in candidates.values()}) > 1:
                # Several statements of this metric exist; the precedence rule
                # picked one. Keep the alternatives so the choice is auditable.
                out.setdefault("alternatives", {})[metric] = candidates
            if not _unit_is_currency(fact.unit_measures):
                out["status"] = UNIT_MISMATCH
                out["codes"].append("NON_MONETARY_UNIT")
                out["reasons"].append(
                    f"{metric} fact for {member_local} is reported in "
                    f"{fact.unit_measures}, not a currency"
                )
                return out

            if not values_match(value, fact.value, fact.decimals):
                out["status"] = VALUE_MISMATCH
                out["codes"].append(f"{metric.upper()}_VALUE_MISMATCH")
                out["reasons"].append(
                    f"{metric}: claimed {value:,.0f} vs disclosed "
                    f"{fact.value:,.0f} (tolerance "
                    f"{tolerance_for_decimals(fact.decimals, fact.value):,.0f} "
                    f"from decimals={fact.decimals})"
                )
                return out

            used.append(fact)
            out["values"][metric] = fact.value
            out["units"][metric] = unit_label
            out["periods"][metric] = fact.period_end or ""
            out["decimals"][metric] = fact.decimals

        out["facts"] = used
        if not used:
            out["status"] = INSUFFICIENT_DATA
            out["codes"].append("NOTHING_VERIFIED")
            out["reasons"].append("no claimed metric could be verified")
        return out

    @staticmethod
    def _pick_fact(
        facts: Sequence[XbrlFact], concepts: Sequence[str]
    ) -> Tuple[Optional[XbrlFact], str, Optional[str]]:
        """Pick the single fact for a metric from candidate concepts.

        Returns ``(fact, unit, problem)``. ``problem`` is ``None`` on success,
        otherwise a short code explaining the refusal:

        * ``ABSENT`` — no candidate concept is disclosed for this member/period.
        * ``AMBIGUOUS`` — the concept is disclosed more than once with
          *different* values and the precedence rule below cannot separate them.

        Real filings sometimes state the same segment+concept+period twice with
        different values. BRK-B reports ``Revenues`` for Manufacturing at
        78,390M under the bare segment axis and 78,487M when the same fact also
        carries ``ConsolidationItemsAxis = OperatingSegmentsMember``.

        The documented tie-break is *fewest dimensions wins*: the fact carrying
        only the segment axis is the direct segment-table disclosure, while an
        extra presentation axis marks a restated view. This is a stated
        precedence, not a guess — the chosen context id and the alternative
        values are both recorded in the evidence so the decision is auditable.
        If the minimal shape is still duplicated with differing values, the
        filing is genuinely ambiguous and nothing is chosen.
        """
        for concept in concepts:
            hits = [f for f in facts if f.concept == concept]
            if not hits:
                continue
            values = {round(h.value, 6) for h in hits}
            if len(values) > 1:
                fewest = min(len(h.dimensions) for h in hits)
                minimal = [h for h in hits if len(h.dimensions) == fewest]
                if len({round(h.value, 6) for h in minimal}) > 1:
                    return None, "", "AMBIGUOUS"
                hits = minimal
            fact = hits[0]
            unit = "/".join(fact.unit_measures) if fact.unit_measures else fact.unit_ref
            return fact, unit, None
        return None, "", "ABSENT"

    def _read_authoritative_metric(
        self,
        period_facts: Sequence[XbrlFact],
        member_local: str,
        metric: str,
        target_period: Optional[str],
        out: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Read one metric's value from the filing, without any caller input.

        Shares the ambiguity and unit rules with write mode so the two cannot
        disagree about what the filing says. A metric the filing does not state
        is a refusal, never a zero.
        """
        concepts = METRIC_CONCEPTS.get(metric)
        if not concepts:
            out["status"] = INSUFFICIENT_DATA
            out["codes"].append("UNKNOWN_METRIC")
            out["reasons"].append(f"no concept mapping for metric {metric!r}")
            return out

        hit, unit_label, problem = self._pick_fact(period_facts, concepts)
        if problem == "AMBIGUOUS":
            out["status"] = DIMENSION_AMBIGUOUS
            out["codes"].append(f"{metric.upper()}_AMBIGUOUS")
            dup = sorted({f.value for f in period_facts if f.concept in concepts})
            out["reasons"].append(
                f"{member_local} discloses {metric} more than once for "
                f"{target_period} with different values {dup}; the filing is "
                "internally ambiguous and no value is chosen"
            )
            return out
        if hit is None:
            out["status"] = FACT_NOT_FOUND
            out["codes"].append(f"{metric.upper()}_NOT_DISCLOSED")
            out["reasons"].append(
                f"{member_local} does not disclose a {metric} concept for "
                f"{target_period} (tried {', '.join(concepts[:4])})"
            )
            return out

        if not _unit_is_currency(hit.unit_measures):
            out["status"] = UNIT_MISMATCH
            out["codes"].append("NON_MONETARY_UNIT")
            out["reasons"].append(
                f"{metric} fact for {member_local} is reported in "
                f"{hit.unit_measures}, not a currency"
            )
            return out

        candidates = {
            f.context_id: f.value for f in period_facts if f.concept in concepts
        }
        if len({round(v, 6) for v in candidates.values()}) > 1:
            out.setdefault("alternatives", {})[metric] = candidates

        out["facts"] = [hit]
        out["values"][metric] = hit.value
        out["units"][metric] = unit_label
        out["periods"][metric] = hit.period_end or ""
        out["decimals"][metric] = hit.decimals
        out["codes"].append("AUTHORITATIVE_READ")
        out["reasons"].append(
            f"{metric} read from the filing's own fact: {hit.value:,.0f} "
            f"({unit_label}, context {hit.context_id})"
        )
        return out


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------


def _at(seq: Any, i: int) -> Optional[str]:
    try:
        v = seq[i]
    except (IndexError, TypeError):
        return None
    return str(v) if v is not None else None


def _stamp_of(artifacts: Sequence[ArtifactRef]) -> Optional[str]:
    stamps = [a.retrieved_at for a in artifacts if a.retrieved_at]
    return max(stamps) if stamps else None


def _pick_instance(names: Sequence[str]) -> Optional[str]:
    """Choose the XBRL instance document from a filing directory listing."""
    for n in names:
        if n.lower().endswith("_htm.xml"):
            return n
    for n in names:
        low = n.lower()
        if low.endswith(".xml") and not _NON_INSTANCE_XML.match(n):
            return n
    return None


def _member_to_words(member_local: str) -> str:
    """``BurlingtonNorthernSantaFeCorporationMember`` -> words."""
    name = re.sub(r"Member$", "", canonical_qname(member_local)) or member_local
    name = re.sub(r"^[A-Za-z0-9\-]+_", "", name)
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    name = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", name)
    return name.strip()


def _normalize_label(text: Optional[str]) -> str:
    """Casefold, strip punctuation, collapse whitespace for exact matching."""
    if not text:
        return ""
    t = canonical_qname(str(text))
    t = re.sub(r"Member$", "", t)
    t = re.sub(r"^[A-Za-z0-9\-]+_", "", t)
    t = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", t)
    t = re.sub(r"[^0-9a-zA-Z]+", " ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def _period_matches(target: Optional[str], fact_end: Optional[str]) -> bool:
    if not target or not fact_end:
        return False
    from analysis.segment_provenance import periods_match

    return periods_match(target, fact_end)


def _segment_member_of(fact: "XbrlFact") -> Optional[Tuple[str, str]]:
    """Return ``(axis, member)`` for the segment axis carried by ``fact``.

    Returns ``None`` when the fact carries no segment axis, or when it carries
    more than one (which would make the fact's ownership ambiguous).
    """
    hits = [
        (canonical_qname(ax), canonical_qname(mem))
        for ax, mem in fact.dimensions
        if "StatementBusinessSegmentsAxis" in canonical_qname(ax)
        or canonical_qname(ax).endswith("_SegmentsAxis")
    ]
    if len(hits) != 1:
        return None
    return hits[0]


def _extra_dimensions_are_non_subdividing(fact: "XbrlFact", segment_axis: str) -> bool:
    """True when every dimension other than the segment axis merely labels it.

    Two shapes are accepted:

    * no other dimensions at all, or
    * every other dimension is in :data:`NON_SUBDIVIDING_AXES` and its member
      is an "operating segments" marker.

    Anything else — geography, product, class of stock, legal entity — is a real
    subdivision, so the fact is a slice rather than the segment total and is
    rejected.
    """
    for ax, mem in fact.dimensions:
        cax = canonical_qname(ax)
        if cax == segment_axis:
            continue
        if cax not in NON_SUBDIVIDING_AXES:
            return False
        if canonical_qname(mem) not in NON_SUBDIVIDING_MEMBERS:
            return False
    return True


#: ISO-4217 codes accepted as monetary units. ``iso4217_USD`` is the canonical
#: form produced by :func:`canonical_qname`; the bare code is accepted too.
_CURRENCY_CODES = frozenset({
    "USD", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF", "CNY", "HKD", "INR",
    "BRL", "MXN", "KRW", "SEK", "NOK", "DKK", "SGD", "TWD", "ZAR",
})


def _unit_is_currency(measures: Sequence[str]) -> bool:
    """True when every measure is an ISO-4217 currency code."""
    if not measures:
        return False
    for m in measures:
        code = m.split("_")[-1] if "_" in m else m
        if code not in _CURRENCY_CODES:
            return False
    return True


def _dominant_duration_end(facts: Sequence[XbrlFact]) -> Optional[str]:
    """Most common duration end date; metadata fallback only."""
    counts: Dict[str, int] = {}
    for f in facts:
        if f.period_type == "duration" and f.period_end:
            counts[f.period_end] = counts.get(f.period_end, 0) + 1
    if not counts:
        return None
    return max(counts.items(), key=lambda kv: kv[1])[0]


# ---------------------------------------------------------------------------
# SourceVerifier adapter
# ---------------------------------------------------------------------------


class SecXbrlSegmentVerifier:
    """Adapt :class:`SecSegmentXbrlResolver` to the ``SourceVerifier`` protocol.

    The protocol is defined in :mod:`analysis.segment_provenance`. This adapter
    is the *only* supported way for an external SOTP segment to become
    ``segment_associated``, and it enforces the properties that make the answer
    trustworthy:

    * the CIK is resolved from the ticker by :mod:`data.identity_resolver`, not
      taken from the caller — otherwise a caller could point a real accession at
      the wrong issuer;
    * the accession must appear in that issuer's own submissions index, so a
      fabricated accession cannot be paired with a real CIK;
    * ``segment_associated`` is set only from filing facts that the resolver
      matched, and only for the metrics the caller actually asserted.

    The claimed financial values come from ``claimed_values`` keyed by segment
    label, because the protocol's ``verify()`` signature carries no numbers.
    """

    def __init__(
        self,
        *,
        resolver: Optional[SecSegmentXbrlResolver] = None,
        claimed_values: Optional[Dict[str, Dict[str, float]]] = None,
        identity_resolver: Any = None,
        offline: bool = False,
        cache_root: Optional[Path] = None,
        client: Any = None,
    ) -> None:
        self._resolver = resolver or SecSegmentXbrlResolver(
            cache_root=cache_root, offline=offline, client=client
        )
        self._claimed = {
            str(k).strip().lower(): dict(v)
            for k, v in (claimed_values or {}).items()
        }
        self._identity = identity_resolver

    def _cik_for(self, ticker: Optional[str]) -> Optional[str]:
        if not ticker:
            return None
        if self._identity is not None:
            try:
                return getattr(self._identity.resolve(ticker), "cik", None)
            except Exception as exc:
                log.debug(f"identity resolve failed for {ticker}: {exc}")
                return None
        try:
            from data.identity_resolver import IdentityResolver

            return getattr(IdentityResolver().resolve(ticker), "cik", None)
        except Exception as exc:
            log.debug(f"identity resolve failed for {ticker}: {exc}")
            return None

    def verify(
        self,
        *,
        reference: Optional[str],
        ticker: Optional[str],
        claimed_period: Optional[str],
        label: Optional[str] = None,
    ):
        from analysis.segment_provenance import (
            SourceVerification,
            extract_accession,
            periods_match,
        )

        accession = extract_accession(reference)
        if accession is None:
            return SourceVerification(
                reference_kind="absent",
                authority="sec_xbrl_segment",
                reasons=["reference carries no SEC accession number"],
            )

        cik = self._cik_for(ticker)
        if not cik:
            return SourceVerification(
                reference_kind="sec_accession",
                resolved_accession=accession,
                authority="sec_xbrl_segment",
                reasons=[
                    f"CIK for {ticker!r} could not be resolved, so accession "
                    f"{accession} cannot be attributed to an issuer"
                ],
            )

        filing, load_ev = self._resolver.load_filing(
            cik, accession, expected_period=claimed_period
        )
        if filing is None:
            return SourceVerification(
                reference_kind="sec_accession",
                resolved_accession=accession,
                authority="sec_xbrl_segment",
                reasons=list(load_ev.reasons) or [f"filing {accession} not usable"],
            )

        claimed = self._claimed.get(str(label or "").strip().lower(), {})
        seg_ev = self._resolver.resolve_segment(
            filing,
            label=str(label or ""),
            claimed=claimed,
            claimed_period=claimed_period,
        )

        reasons = list(seg_ev.reasons)
        if claimed:
            reasons.append(
                f"asserted values {claimed} were matched against the filing's own "
                "facts"
            )
        else:
            reasons.append(
                "no asserted financial values were supplied for this segment, so "
                "its numbers were not checked against the filing"
            )

        resolved_period = filing.reporting_period
        period_ok = bool(
            resolved_period
            and claimed_period
            and periods_match(claimed_period, resolved_period)
        ) or not claimed_period

        return SourceVerification(
            verified=period_ok,
            reference_kind="sec_accession",
            resolved_accession=filing.accession,
            resolved_period=resolved_period,
            resolved_form=filing.form,
            segment_associated=bool(seg_ev.segment_associated),
            authority="sec_xbrl_segment",
            reasons=reasons,
        )
