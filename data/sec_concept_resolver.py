"""data/sec_concept_resolver.py — T18-A03-M3 SEC concept resolver (fail-closed).

Why this module exists
----------------------
M1 (``data/sec_edgar_client.py``) fetches SEC evidence faithfully. M2
(``data/filing_facts.py``) turns that evidence into filing-dated, availability-
bearing facts, each keyed by its *raw* XBRL concept. M3 answers the next
question: *does this raw concept mean the same economic thing as a concept the
valuation engine already knows, and can that be proven from evidence?*

The single failure this layer exists to prevent is a **false concept identity**:
quietly treating two different economic quantities as the same because their
names look alike, their values are close, or their labels match. A wrong identity
silently corrupts every downstream number, so this module refuses far more than
it accepts. The governing rule is the project's: 宁可少一只 SOLVED，也不能多一只
错误的 SOLVED.

What M3 is *not* allowed to do
------------------------------
* It does not decide point-in-time eligibility. A successful mapping says only
  that two concepts share an economic identity; it never asserts the fact was
  public at some cutoff. M2's availability/eligibility gate stays authoritative
  and is never re-derived here.
* It does not re-derive a filing date from a period end, weaken M2's availability
  checks, merge amendments with originals, or assume a fact is public.
* It never lets name / label similarity, value equality, "industry convention", a
  single sample, or a guessed synonym establish a mapping.

Design discipline (mirrors M2)
------------------------------
* **Fail-closed** — a mapping is only ``EXACT`` or ``ACCEPTED`` when the full
  structural evidence agrees; anything missing, conflicting or unprovable is
  ``AMBIGUOUS`` or ``REFUSED`` with a stable reason code, never a success.
* **Evidence-bearing** — every decision records the source identity, the source
  and target definitions' actual attribute values, the exact rule, the reason
  codes, and a stable fingerprint. A bare normalised string is never the output.
* **Deterministic** — results depend only on the content of the inputs, never on
  dict/set iteration order or on the order candidates happen to be supplied.
* **Offline & dependency-free** — standard library only. No network, no
  valuation imports.

FIX1 (integrity remediation) additions, marked inline:
* **FIX-A** — the supplied source definition must be *proven* to describe the
  source identity (QName, namespace, taxonomy, version) before it is used.
* **FIX-B** — every structural field has an explicit status (required / optional
  / not-applicable / invalid); missing evidence is never treated as compatibility.
* **FIX-C** — strict URI/hostname/taxonomy namespace validation replaces substring
  matching; lookalike/hostile domains are refused.
* **FIX-D** — ``MappingRule.taxonomy_version`` participates in authorization.
* **FIX-E** — the M2 bridge validates real runtime types (no duck typing, no
  ``bool()`` coercion) and preserves M2's complete ``.issues()`` gate.
* **FIX-F** — ``MappingDecision`` carries full audit evidence with a stable,
  deterministic fingerprint.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

# ---------------------------------------------------------------------------
# Reason codes — stable, machine-readable refusals
# ---------------------------------------------------------------------------
class ConceptReasonCode(str, Enum):
    """Why a concept mapping was refused or flagged.

    Each code names a *distinct* risk. There is deliberately no catch-all
    ``UNKNOWN``; collapsing different failure modes into one would hide which
    evidence was missing.
    """

    # --- identity / namespace --------------------------------------------
    UNKNOWN_CONCEPT = "UNKNOWN_CONCEPT"
    TAXONOMY_IDENTITY_MISSING = "TAXONOMY_IDENTITY_MISSING"
    NAMESPACE_INVALID = "NAMESPACE_INVALID"
    CONCEPT_QNAME_MALFORMED = "CONCEPT_QNAME_MALFORMED"

    # --- FIX-A: source identity <-> definition binding -------------------
    IDENTITY_DEFINITION_QNAME_MISMATCH = "IDENTITY_DEFINITION_QNAME_MISMATCH"
    IDENTITY_DEFINITION_NAMESPACE_MISMATCH = "IDENTITY_DEFINITION_NAMESPACE_MISMATCH"
    IDENTITY_DEFINITION_TAXONOMY_MISMATCH = "IDENTITY_DEFINITION_TAXONOMY_MISMATCH"
    IDENTITY_DEFINITION_VERSION_MISMATCH = "IDENTITY_DEFINITION_VERSION_MISMATCH"
    QNAME_TAXONOMY_INCONSISTENT = "QNAME_TAXONOMY_INCONSISTENT"

    # --- FIX-C: strict namespace / taxonomy validation -------------------
    NAMESPACE_SCHEME_INVALID = "NAMESPACE_SCHEME_INVALID"
    NAMESPACE_HOST_INVALID = "NAMESPACE_HOST_INVALID"
    NAMESPACE_TAXONOMY_MISMATCH = "NAMESPACE_TAXONOMY_MISMATCH"
    NAMESPACE_VERSION_MISMATCH = "NAMESPACE_VERSION_MISMATCH"
    TAXONOMY_UNKNOWN = "TAXONOMY_UNKNOWN"
    QNAME_NAMESPACE_MISMATCH = "QNAME_NAMESPACE_MISMATCH"

    # --- definition / structure ------------------------------------------
    CONCEPT_DEFINITION_MISSING = "CONCEPT_DEFINITION_MISSING"
    CONCEPT_DEFINITION_INVALID = "CONCEPT_DEFINITION_INVALID"
    PERIOD_TYPE_MISSING = "PERIOD_TYPE_MISSING"
    PERIOD_TYPE_MISMATCH = "PERIOD_TYPE_MISMATCH"
    UNIT_MISSING = "UNIT_MISSING"
    UNIT_INVALID = "UNIT_INVALID"
    UNIT_INCOMPATIBLE = "UNIT_INCOMPATIBLE"
    BALANCE_MISSING = "BALANCE_MISSING"
    BALANCE_INVALID = "BALANCE_INVALID"
    BALANCE_ATTRIBUTE_CONFLICT = "BALANCE_ATTRIBUTE_CONFLICT"
    DATA_TYPE_MISSING = "DATA_TYPE_MISSING"
    DATA_TYPE_INVALID = "DATA_TYPE_INVALID"
    DATA_TYPE_INCOMPATIBLE = "DATA_TYPE_INCOMPATIBLE"
    DIMENSION_MISSING = "DIMENSION_MISSING"
    DIMENSION_MISMATCH = "DIMENSION_MISMATCH"
    TAXONOMY_VERSION_MISSING = "TAXONOMY_VERSION_MISSING"
    TAXONOMY_VERSION_MISMATCH = "TAXONOMY_VERSION_MISMATCH"

    # --- extension handling ----------------------------------------------
    EXTENSION_MAPPING_UNSUPPORTED = "EXTENSION_MAPPING_UNSUPPORTED"
    EXTENSION_TO_STANDARD_UNPROVEN = "EXTENSION_TO_STANDARD_UNPROVEN"

    # --- ambiguity / conflicts -------------------------------------------
    AMBIGUOUS_MAPPING = "AMBIGUOUS_MAPPING"
    CONFLICTING_MAPPING_EVIDENCE = "CONFLICTING_MAPPING_EVIDENCE"
    MULTIPLE_CANDIDATES = "MULTIPLE_CANDIDATES"

    # --- rule / provenance -----------------------------------------------
    MAPPING_RULE_INVALID = "MAPPING_RULE_INVALID"
    MAPPING_RULE_VERSION_MISSING = "MAPPING_RULE_VERSION_MISSING"
    MAPPING_RULE_TAXONOMY_MISMATCH = "MAPPING_RULE_TAXONOMY_MISMATCH"
    MAPPING_RULE_VERSION_MISMATCH = "MAPPING_RULE_VERSION_MISMATCH"
    MAPPING_PROVENANCE_INVALID = "MAPPING_PROVENANCE_INVALID"
    EVIDENCE_EMPTY = "EVIDENCE_EMPTY"


class MappingStatus(str, Enum):
    """Final disposition of one mapping attempt.

    Only ``EXACT`` and ``ACCEPTED`` are usable. ``AMBIGUOUS`` and ``REFUSED`` are
    never to be treated as a successful mapping.
    """

    EXACT = "exact"
    ACCEPTED = "accepted"
    AMBIGUOUS = "ambiguous"
    REFUSED = "refused"


class PeriodType(str, Enum):
    INSTANT = "instant"
    DURATION = "duration"


class FieldStatus(str, Enum):
    """Explicit applicability status for a structural field (FIX-B).

    ``MISSING`` and ``INVALID`` are always refusals. ``NOT_APPLICABLE`` is only
    honoured when the caller has stated it explicitly and a documented exception
    permits it; it is never inferred from absence.
    """

    REQUIRED_PRESENT = "required_present"
    NOT_APPLICABLE = "not_applicable"
    MISSING = "missing"
    INVALID = "invalid"


# ---------------------------------------------------------------------------
# Small validators (local, so M3 does not depend on M2 internals)
# ---------------------------------------------------------------------------
def _blank(x: Any) -> bool:
    return x is None or (isinstance(x, str) and not x.strip())


def _is_str(x: Any) -> bool:
    return isinstance(x, str)


def _canonical_hash(obj: Any) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def _is_sha256(x: Any) -> bool:
    if not _is_str(x) or len(x) != 64:
        return False
    return all(c in "0123456789abcdef" for c in x)


def _split_qname(qname: Any) -> Optional[Tuple[str, str]]:
    """Split ``prefix:LocalName`` or ``{ns}LocalName`` into ``(prefix_or_ns, local)``.

    Returns ``None`` for anything that is not a well-formed two-part QName.
    """
    if not _is_str(qname):
        return None
    s = qname.strip()
    if not s:
        return None
    if s.startswith("{"):
        if "}" not in s:
            return None
        ns, _, local = s[1:].partition("}")
        if not ns or not local or ":" in local:
            return None
        return ns, local
    if ":" not in s:
        return None
    prefix, _, local = s.partition(":")
    if not prefix or not local or ":" in local:
        return None
    return prefix, local


# ---------------------------------------------------------------------------
# FIX-C: strict namespace / taxonomy validation
# ---------------------------------------------------------------------------
#: Authoritative mapping from a taxonomy id to its permitted (scheme, host,
#: path-prefix) identity. A namespace is only recognised as standard when it
#: parses to exactly one of these. This is deliberately narrow: an unknown
#: taxonomy is REFUSED, never assumed standard.
_STANDARD_TAXONOMIES: Dict[str, Dict[str, str]] = {
    "us-gaap": {"scheme": "http", "host": "fasb.org", "path_prefix": "/us-gaap/"},
    "srt": {"scheme": "http", "host": "fasb.org", "path_prefix": "/srt/"},
    "dei": {"scheme": "http", "host": "xbrl.sec.gov", "path_prefix": "/dei/"},
}


@dataclass(frozen=True)
class ParsedNamespace:
    """The validated structure of a taxonomy namespace URI (FIX-C)."""

    scheme: str
    host: str
    path: str
    version: Optional[str]

    def as_dict(self) -> Dict[str, Any]:
        return {"scheme": self.scheme, "host": self.host, "path": self.path, "version": self.version}


def _parse_namespace(ns: Any) -> Optional[ParsedNamespace]:
    """Strictly parse a namespace URI, or ``None`` if malformed.

    Requires an ``http``/``https`` scheme, a non-empty host, and no userinfo,
    port, query or fragment. A bare prefix (``us-gaap``) or a scheme-less string
    is refused — treating a prefix as a namespace is how taxonomies get conflated.
    """
    if not _is_str(ns):
        return None
    s = ns.strip()
    if not s:
        return None
    try:
        parts = urlsplit(s)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    if not parts.netloc or "@" in parts.netloc or ":" in parts.netloc:
        return None
    host = parts.hostname
    if not host:
        return None
    if parts.query or parts.fragment:
        return None
    # Version is the last path segment when it is a 4-digit year.
    version: Optional[str] = None
    segs = [seg for seg in parts.path.split("/") if seg]
    if segs and len(segs[-1]) == 4 and segs[-1].isdigit():
        version = segs[-1]
    return ParsedNamespace(scheme=parts.scheme, host=host, path=parts.path, version=version)


def _norm_namespace(ns: Any) -> Optional[str]:
    """Return the canonical namespace string if it is a well-formed URI, else None."""
    parsed = _parse_namespace(ns)
    return ns.strip() if parsed is not None else None


def _taxonomy_for_namespace(parsed: ParsedNamespace) -> Optional[str]:
    """Return the taxonomy id a namespace URI authoritatively identifies, else None.

    Matching is strict: exact scheme + exact host, and the path must be exactly
    ``<path_prefix><taxonomy>`` optionally followed by a single clean 4-digit year
    segment. A lookalike host (``fasb.org.evil.example``), a marker merely
    appearing in the path/host, a trailing junk segment
    (``/us-gaap/2023.evil.example``) or extra segments never match.
    """
    for taxonomy, spec in _STANDARD_TAXONOMIES.items():
        if parsed.scheme != spec["scheme"]:
            continue
        if parsed.host != spec["host"]:
            continue
        base = spec["path_prefix"].rstrip("/")  # e.g. "/us-gaap"
        path = parsed.path.rstrip("/")
        if path == base:
            return taxonomy
        if path.startswith(base + "/"):
            remainder = path[len(base) + 1:]
            # The only permitted trailing segment is a clean 4-digit year.
            if remainder.isdigit() and len(remainder) == 4:
                return taxonomy
    return None


def _is_standard_namespace(ns: Any, taxonomy: Optional[str] = None) -> bool:
    """True only for a namespace that strictly parses to a recognised taxonomy.

    When ``taxonomy`` is supplied, the namespace must identify *that* taxonomy.
    """
    parsed = _parse_namespace(ns)
    if parsed is None:
        return False
    resolved = _taxonomy_for_namespace(parsed)
    if resolved is None:
        return False
    if taxonomy is not None and resolved != taxonomy:
        return False
    return True


# ---------------------------------------------------------------------------
# Concept identity — the raw concept as it appears in the filing
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ConceptIdentity:
    """The raw concept being mapped, with its taxonomy identity preserved.

    ``qname`` is the concept QName (``us-gaap:Revenues``). ``namespace`` is the
    namespace URI. ``taxonomy`` is the taxonomy id. ``taxonomy_version`` is
    required for standard taxonomies (a version-specific definition cannot be
    authorised without it) and validated against the namespace where present.
    """

    qname: str
    namespace: str
    taxonomy: str
    is_extension: bool = False
    taxonomy_version: Optional[str] = None
    source_evidence_id: Optional[str] = None
    source_sha256: Optional[str] = None

    def issues(self) -> Tuple[ConceptReasonCode, ...]:
        out: List[ConceptReasonCode] = []
        if not _is_str(self.qname):
            out.append(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)
        else:
            parts = _split_qname(self.qname)
            if parts is None:
                out.append(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)
            else:
                prefix, _ = parts
                # A braced QName carries a full namespace; a prefixed one carries a
                # prefix that must match the taxonomy id.
                if not prefix.startswith("{") and prefix != self.taxonomy:
                    out.append(ConceptReasonCode.QNAME_TAXONOMY_INCONSISTENT)

        # FIX-C: strict namespace validation + taxonomy binding.
        parsed = _parse_namespace(self.namespace)
        if parsed is None:
            out.append(ConceptReasonCode.NAMESPACE_INVALID)
        else:
            if parsed.scheme not in ("http", "https"):
                out.append(ConceptReasonCode.NAMESPACE_SCHEME_INVALID)
            if not parsed.host:
                out.append(ConceptReasonCode.NAMESPACE_HOST_INVALID)

        if not _is_str(self.taxonomy) or _blank(self.taxonomy):
            out.append(ConceptReasonCode.TAXONOMY_IDENTITY_MISSING)
        elif parsed is not None:
            # If the namespace resolves to a known taxonomy, it must be THIS one.
            resolved = _taxonomy_for_namespace(parsed)
            if resolved is not None and resolved != self.taxonomy:
                out.append(ConceptReasonCode.NAMESPACE_TAXONOMY_MISMATCH)
            # A standard taxonomy namespace must be recognised; unknown -> refuse.
            if not self.is_extension:
                if resolved is None:
                    out.append(ConceptReasonCode.TAXONOMY_UNKNOWN)
                elif self.taxonomy in _STANDARD_TAXONOMIES:
                    # Version binding: namespace year must match declared version.
                    if parsed.version is not None and self.taxonomy_version is not None:
                        if parsed.version != str(self.taxonomy_version).strip():
                            out.append(ConceptReasonCode.NAMESPACE_VERSION_MISMATCH)
                    # A standard taxonomy requires a version to authorise.
                    if _blank(self.taxonomy_version):
                        out.append(ConceptReasonCode.TAXONOMY_VERSION_MISSING)

        if not isinstance(self.is_extension, bool):
            out.append(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)
        if not _is_str(self.source_evidence_id) or _blank(self.source_evidence_id):
            out.append(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)
        elif not _is_str(self.source_sha256) or not _is_sha256(self.source_sha256):
            out.append(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)
        return tuple(dict.fromkeys(out))

    @property
    def local_name(self) -> Optional[str]:
        parts = _split_qname(self.qname)
        return parts[1] if parts else None

    @property
    def prefix(self) -> Optional[str]:
        parts = _split_qname(self.qname)
        return parts[0] if parts else None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "qname": self.qname,
            "namespace": self.namespace,
            "taxonomy": self.taxonomy,
            "is_extension": self.is_extension,
            "taxonomy_version": self.taxonomy_version,
            "source_evidence_id": self.source_evidence_id,
            "source_sha256": self.source_sha256,
        }


# ---------------------------------------------------------------------------
# FIX-B: explicit structural field status
# ---------------------------------------------------------------------------
def _field_status(value: Any, *, allow_not_applicable: bool = False) -> FieldStatus:
    """Classify one structural field value.

    A missing value is ``MISSING`` (never "compatible"). ``None`` is never
    ``NOT_APPLICABLE`` unless the caller states applicability explicitly via a
    dedicated sentinel (see :data:`NOT_APPLICABLE`).
    """
    if value is NOT_APPLICABLE:
        return FieldStatus.NOT_APPLICABLE if allow_not_applicable else FieldStatus.INVALID
    if value is None:
        return FieldStatus.MISSING
    if not _is_str(value):
        return FieldStatus.INVALID
    if not value.strip():
        return FieldStatus.MISSING
    return FieldStatus.REQUIRED_PRESENT


class _NotApplicable:
    """Sentinel meaning "explicitly not applicable", distinct from missing."""

    _instance: Optional["_NotApplicable"] = None

    def __new__(cls) -> "_NotApplicable":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "NOT_APPLICABLE"

    def __bool__(self) -> bool:  # pragma: no cover - defensive
        return False


NOT_APPLICABLE = _NotApplicable()


# ---------------------------------------------------------------------------
# Concept definition — taxonomy definition and structural attributes
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ConceptDefinition:
    """The structural meaning of a concept, as declared by its taxonomy.

    Field applicability (FIX-B):

    * ``period_type`` — REQUIRED. Missing/invalid → refuse.
    * ``unit`` — REQUIRED. Missing/invalid → refuse.
    * ``dimensions`` — REQUIRED (a tuple; ``()`` is a valid consolidated
      signature). Malformed → refuse.
    * ``data_type`` — REQUIRED. Missing/invalid → refuse (no exception is
      currently documented).
    * ``balance`` — OPTIONAL, but must be declared. ``NOT_APPLICABLE`` is the
      explicit value for concepts with no XBRL balance (e.g. per-share amounts);
      plain ``None`` is MISSING → refuse. When present it must be a valid XBRL
      balance and agree with the other side.
    * ``taxonomy_version`` — REQUIRED for standard taxonomies.
    * ``namespace`` — REQUIRED, strictly validated, must identify the taxonomy.
    """

    qname: str
    namespace: str
    taxonomy_version: Optional[str] = None
    period_type: Any = None
    balance: Any = None
    data_type: Any = None
    unit: Any = None
    dimensions: Tuple[Tuple[str, str], ...] = ()
    documentation: Optional[str] = None
    #: Taxonomy id this definition belongs to (needed to bind it to an identity).
    taxonomy: Optional[str] = None

    def issues(self) -> Tuple[ConceptReasonCode, ...]:
        out: List[ConceptReasonCode] = []
        if not _is_str(self.qname) or _split_qname(self.qname) is None:
            out.append(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)
        if not _is_str(self.namespace) or _parse_namespace(self.namespace) is None:
            out.append(ConceptReasonCode.NAMESPACE_INVALID)

        # period_type
        st = _field_status(self.period_type)
        if st is FieldStatus.MISSING:
            out.append(ConceptReasonCode.PERIOD_TYPE_MISSING)
        elif st is FieldStatus.INVALID or self.period_type not in (
                PeriodType.INSTANT.value, PeriodType.DURATION.value):
            out.append(ConceptReasonCode.CONCEPT_DEFINITION_INVALID)

        # unit
        st = _field_status(self.unit)
        if st is FieldStatus.MISSING:
            out.append(ConceptReasonCode.UNIT_MISSING)
        elif st is FieldStatus.INVALID:
            out.append(ConceptReasonCode.UNIT_INVALID)

        # data_type
        st = _field_status(self.data_type)
        if st is FieldStatus.MISSING:
            out.append(ConceptReasonCode.DATA_TYPE_MISSING)
        elif st is FieldStatus.INVALID:
            out.append(ConceptReasonCode.DATA_TYPE_INVALID)

        # balance — explicit NOT_APPLICABLE allowed; None is MISSING.
        st = _field_status(self.balance, allow_not_applicable=True)
        if st is FieldStatus.MISSING:
            out.append(ConceptReasonCode.BALANCE_MISSING)
        elif st is FieldStatus.INVALID:
            out.append(ConceptReasonCode.BALANCE_INVALID)
        elif st is FieldStatus.REQUIRED_PRESENT and self.balance not in ("debit", "credit"):
            out.append(ConceptReasonCode.BALANCE_INVALID)

        # dimensions
        if not isinstance(self.dimensions, tuple):
            out.append(ConceptReasonCode.DIMENSION_MISMATCH)
        else:
            for pair in self.dimensions:
                if (not isinstance(pair, tuple) or len(pair) != 2
                        or not _is_str(pair[0]) or not _is_str(pair[1])
                        or not pair[0].strip() or not pair[1].strip()):
                    out.append(ConceptReasonCode.DIMENSION_MISMATCH)
                    break

        # taxonomy_version required for a standard taxonomy
        if _is_str(self.taxonomy) and self.taxonomy in _STANDARD_TAXONOMIES:
            if _blank(self.taxonomy_version):
                out.append(ConceptReasonCode.TAXONOMY_VERSION_MISSING)
        return tuple(dict.fromkeys(out))

    @property
    def dimension_signature(self) -> Tuple[Tuple[str, str], ...]:
        if not isinstance(self.dimensions, tuple):
            return ()
        return tuple(sorted((str(a), str(m)) for a, m in self.dimensions))

    def as_dict(self) -> Dict[str, Any]:
        return {
            "qname": self.qname,
            "namespace": self.namespace,
            "taxonomy": self.taxonomy,
            "taxonomy_version": self.taxonomy_version,
            "period_type": self.period_type if _is_str(self.period_type) else None,
            "balance": (self.balance if _is_str(self.balance)
                        else (None if self.balance is None else repr(self.balance))),
            "data_type": self.data_type if _is_str(self.data_type) else None,
            "unit": self.unit if _is_str(self.unit) else None,
            "dimensions": [list(p) for p in self.dimension_signature],
            "documentation": self.documentation,
        }


# ---------------------------------------------------------------------------
# Mapping rule — an explicit, versioned rule
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MappingRule:
    """A named, versioned rule that licenses one concept→concept mapping.

    A rule is the only thing that may *propose* a target concept. Name similarity
    and label equality are never rules. ``taxonomy`` and ``taxonomy_version``
    participate in authorization (FIX-D): a rule must be authored against the
    same taxonomy and version as the source identity.
    """

    rule_id: str
    version: str
    source_qname: str
    target_qname: str
    taxonomy: str
    taxonomy_version: Optional[str] = None
    rationale: str = ""

    def issues(self) -> Tuple[ConceptReasonCode, ...]:
        out: List[ConceptReasonCode] = []
        if not _is_str(self.rule_id) or _blank(self.rule_id):
            out.append(ConceptReasonCode.MAPPING_RULE_INVALID)
        if not _is_str(self.taxonomy) or _blank(self.taxonomy):
            out.append(ConceptReasonCode.MAPPING_RULE_INVALID)
        if (not _is_str(self.source_qname) or _split_qname(self.source_qname) is None
                or not _is_str(self.target_qname) or _split_qname(self.target_qname) is None):
            out.append(ConceptReasonCode.MAPPING_RULE_INVALID)
        if not _is_str(self.version) or _blank(self.version):
            out.append(ConceptReasonCode.MAPPING_RULE_VERSION_MISSING)
        return tuple(dict.fromkeys(out))

    def as_dict(self) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "version": self.version,
            "source_qname": self.source_qname,
            "target_qname": self.target_qname,
            "taxonomy": self.taxonomy,
            "taxonomy_version": self.taxonomy_version,
            "rationale": self.rationale,
        }


# ---------------------------------------------------------------------------
# Mapping evidence — what supports or contradicts a mapping
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MappingEvidence:
    """The evidence a mapping decision is built from."""

    source_identity: ConceptIdentity
    source_definition: Optional[ConceptDefinition] = None
    target_candidates: Tuple[ConceptDefinition, ...] = ()
    rules: Tuple[MappingRule, ...] = ()
    label_hints: Tuple[str, ...] = ()

    def issues(self) -> Tuple[ConceptReasonCode, ...]:
        out: List[ConceptReasonCode] = []
        if not isinstance(self.source_identity, ConceptIdentity):
            return (ConceptReasonCode.MAPPING_PROVENANCE_INVALID,)
        out.extend(self.source_identity.issues())
        if self.source_definition is not None and not isinstance(self.source_definition, ConceptDefinition):
            out.append(ConceptReasonCode.CONCEPT_DEFINITION_INVALID)
        elif self.source_definition is None:
            out.append(ConceptReasonCode.CONCEPT_DEFINITION_MISSING)
        else:
            out.extend(self.source_definition.issues())
        if not isinstance(self.target_candidates, tuple) or not all(
                isinstance(c, ConceptDefinition) for c in self.target_candidates):
            out.append(ConceptReasonCode.CONCEPT_DEFINITION_INVALID)
        if not isinstance(self.rules, tuple) or not all(
                isinstance(r, MappingRule) for r in self.rules):
            out.append(ConceptReasonCode.MAPPING_RULE_INVALID)
        if not self.rules and not self.target_candidates:
            out.append(ConceptReasonCode.EVIDENCE_EMPTY)
        if isinstance(self.rules, tuple):
            for rule in self.rules:
                if isinstance(rule, MappingRule):
                    out.extend(rule.issues())
        if isinstance(self.target_candidates, tuple):
            for cand in self.target_candidates:
                if isinstance(cand, ConceptDefinition):
                    out.extend(cand.issues())
        return tuple(dict.fromkeys(out))


# ---------------------------------------------------------------------------
# FIX-F: Mapping decision — the final, auditable result
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MappingDecision:
    """The outcome of resolving one concept, with full audit evidence.

    Records the source identity, the *actual attribute values* of the source and
    target definitions that were compared, the exact rule (id, version,
    taxonomy, taxonomy version, rationale), per-field status, reason codes and a
    stable fingerprint. Serialization is deterministic and contains no
    unserializable runtime objects.
    """

    source: ConceptIdentity
    status: MappingStatus
    target_qname: Optional[str] = None
    source_definition: Optional[Dict[str, Any]] = None
    target_definition: Optional[Dict[str, Any]] = None
    rule: Optional[Dict[str, Any]] = None
    field_status: Tuple[Tuple[str, str], ...] = ()
    checked_attributes: Tuple[str, ...] = ()
    missing_attributes: Tuple[str, ...] = ()
    not_applicable_attributes: Tuple[str, ...] = ()
    reason_codes: Tuple[ConceptReasonCode, ...] = ()
    detail: str = ""

    @property
    def accepted(self) -> bool:
        return self.status in (MappingStatus.EXACT, MappingStatus.ACCEPTED)

    @property
    def refused(self) -> bool:
        return self.status in (MappingStatus.AMBIGUOUS, MappingStatus.REFUSED)

    @property
    def rule_id(self) -> Optional[str]:
        return self.rule.get("rule_id") if self.rule else None

    @property
    def rule_version(self) -> Optional[str]:
        return self.rule.get("version") if self.rule else None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source.as_dict(),
            "status": self.status.value,
            "target_qname": self.target_qname,
            "source_definition": self.source_definition,
            "target_definition": self.target_definition,
            "rule": self.rule,
            "field_status": [list(p) for p in sorted(self.field_status)],
            "checked_attributes": sorted(set(self.checked_attributes)),
            "missing_attributes": sorted(set(self.missing_attributes)),
            "not_applicable_attributes": sorted(set(self.not_applicable_attributes)),
            "reason_codes": sorted({c.value for c in self.reason_codes}),
            "detail": self.detail,
        }

    def canonical_hash(self) -> str:
        return _canonical_hash(self.as_dict())

    def fingerprint(self) -> str:
        """Stable evidence fingerprint over the auditable content."""
        return self.canonical_hash()


# ---------------------------------------------------------------------------
# The resolver
# ---------------------------------------------------------------------------
def _def_snapshot(d: Optional[ConceptDefinition]) -> Optional[Dict[str, Any]]:
    return d.as_dict() if d is not None else None


def _refuse(
    source: ConceptIdentity,
    codes: List[ConceptReasonCode] | Tuple[ConceptReasonCode, ...],
    *,
    detail: str = "",
    checked: Tuple[str, ...] = (),
    missing: Tuple[str, ...] = (),
    not_applicable: Tuple[str, ...] = (),
    field_status: Tuple[Tuple[str, str], ...] = (),
    source_definition: Optional[ConceptDefinition] = None,
    target_definition: Optional[ConceptDefinition] = None,
    rule: Optional[MappingRule] = None,
) -> MappingDecision:
    return MappingDecision(
        source=source,
        status=MappingStatus.REFUSED,
        source_definition=_def_snapshot(source_definition),
        target_definition=_def_snapshot(target_definition),
        rule=rule.as_dict() if rule is not None else None,
        field_status=field_status,
        checked_attributes=checked,
        missing_attributes=missing,
        not_applicable_attributes=not_applicable,
        reason_codes=tuple(dict.fromkeys(codes)),
        detail=detail,
    )


def _ambiguous(
    source: ConceptIdentity,
    codes: List[ConceptReasonCode] | Tuple[ConceptReasonCode, ...],
    *,
    detail: str = "",
    field_status: Tuple[Tuple[str, str], ...] = (),
    source_definition: Optional[ConceptDefinition] = None,
) -> MappingDecision:
    return MappingDecision(
        source=source,
        status=MappingStatus.AMBIGUOUS,
        source_definition=_def_snapshot(source_definition),
        field_status=field_status,
        reason_codes=tuple(dict.fromkeys(codes)),
        detail=detail,
    )


# FIX-A: prove the source definition belongs to the source identity.
def _bind_source_identity(
    src_id: ConceptIdentity, src_def: ConceptDefinition
) -> Tuple[Tuple[ConceptReasonCode, ...], Tuple[str, ...]]:
    """Prove ``src_def`` describes ``src_id``. Returns ``(codes, checked)``.

    This runs *before* any source/target comparison: the source definition is
    only trustworthy as evidence once it is bound to the source identity.
    """
    codes: List[ConceptReasonCode] = []
    checked: List[str] = ["qname", "namespace"]

    # QName must match exactly.
    if src_id.qname != src_def.qname:
        codes.append(ConceptReasonCode.IDENTITY_DEFINITION_QNAME_MISMATCH)

    # Namespace must match exactly.
    if src_id.namespace != src_def.namespace:
        codes.append(ConceptReasonCode.IDENTITY_DEFINITION_NAMESPACE_MISMATCH)

    # Taxonomy identity must match, and the definition must declare one.
    checked.append("taxonomy")
    if _is_str(src_def.taxonomy):
        if src_def.taxonomy != src_id.taxonomy:
            codes.append(ConceptReasonCode.IDENTITY_DEFINITION_TAXONOMY_MISMATCH)
    else:
        codes.append(ConceptReasonCode.IDENTITY_DEFINITION_TAXONOMY_MISMATCH)

    # Taxonomy version: both sides must agree. If the identity carries a version
    # the definition must match it (a version-specific definition cannot be
    # silently reused across versions).
    checked.append("taxonomy_version")
    if src_id.taxonomy_version is not None or src_def.taxonomy_version is not None:
        if str(src_id.taxonomy_version) != str(src_def.taxonomy_version):
            codes.append(ConceptReasonCode.IDENTITY_DEFINITION_VERSION_MISMATCH)

    # QName prefix must be consistent with the taxonomy (both sides).
    for obj in (src_id, src_def):
        parts = _split_qname(obj.qname)
        if parts is not None:
            prefix = parts[0]
            if not prefix.startswith("{") and prefix != obj.taxonomy:
                codes.append(ConceptReasonCode.QNAME_TAXONOMY_INCONSISTENT)

    return tuple(dict.fromkeys(codes)), tuple(checked)


# FIX-B: per-field comparison with explicit applicability.
def _compare_fields(
    src: ConceptDefinition, tgt: ConceptDefinition, *, require_version: bool = True
) -> Tuple[Tuple[ConceptReasonCode, ...], Dict[str, str], Tuple[str, ...], Tuple[str, ...]]:
    """Compare structural fields with explicit status.

    ``require_version`` is False for issuer-extension sources, which legitimately
    carry no taxonomy version (version-specific evidence applies to standard
    taxonomies only). Returns ``(codes, field_status_map, checked, not_applicable)``.
    """
    codes: List[ConceptReasonCode] = []
    status: Dict[str, str] = {}
    checked: List[str] = []
    not_applicable: List[str] = []

    # period_type — required both sides; mismatch fatal.
    s, t = _field_status(src.period_type), _field_status(tgt.period_type)
    status["period_type"] = "src=%s,tgt=%s" % (s.value, t.value)
    checked.append("period_type")
    if s is FieldStatus.MISSING or t is FieldStatus.MISSING:
        codes.append(ConceptReasonCode.PERIOD_TYPE_MISSING)
    elif s is FieldStatus.INVALID or t is FieldStatus.INVALID:
        codes.append(ConceptReasonCode.CONCEPT_DEFINITION_INVALID)
    elif src.period_type != tgt.period_type:
        codes.append(ConceptReasonCode.PERIOD_TYPE_MISMATCH)

    # unit — required both sides; exact match.
    s, t = _field_status(src.unit), _field_status(tgt.unit)
    status["unit"] = "src=%s,tgt=%s" % (s.value, t.value)
    checked.append("unit")
    if s is FieldStatus.MISSING or t is FieldStatus.MISSING:
        codes.append(ConceptReasonCode.UNIT_MISSING)
    elif s is FieldStatus.INVALID or t is FieldStatus.INVALID:
        codes.append(ConceptReasonCode.UNIT_INVALID)
    elif src.unit != tgt.unit:
        codes.append(ConceptReasonCode.UNIT_INCOMPATIBLE)

    # data_type — required both sides; exact match.
    s, t = _field_status(src.data_type), _field_status(tgt.data_type)
    status["data_type"] = "src=%s,tgt=%s" % (s.value, t.value)
    checked.append("data_type")
    if s is FieldStatus.MISSING or t is FieldStatus.MISSING:
        codes.append(ConceptReasonCode.DATA_TYPE_MISSING)
    elif s is FieldStatus.INVALID or t is FieldStatus.INVALID:
        codes.append(ConceptReasonCode.DATA_TYPE_INVALID)
    elif src.data_type != tgt.data_type:
        codes.append(ConceptReasonCode.DATA_TYPE_INCOMPATIBLE)

    # balance — optional but must be explicitly declared; NOT_APPLICABLE allowed.
    s, t = _field_status(src.balance, allow_not_applicable=True), _field_status(tgt.balance, allow_not_applicable=True)
    status["balance"] = "src=%s,tgt=%s" % (s.value, t.value)
    checked.append("balance")
    if s is FieldStatus.NOT_APPLICABLE and t is FieldStatus.NOT_APPLICABLE:
        not_applicable.append("balance")
    elif s is FieldStatus.MISSING or t is FieldStatus.MISSING:
        codes.append(ConceptReasonCode.BALANCE_MISSING)
    elif s is FieldStatus.INVALID or t is FieldStatus.INVALID:
        codes.append(ConceptReasonCode.BALANCE_INVALID)
    elif s is FieldStatus.NOT_APPLICABLE or t is FieldStatus.NOT_APPLICABLE:
        # One side says inapplicable, the other declares a balance -> conflict.
        codes.append(ConceptReasonCode.BALANCE_ATTRIBUTE_CONFLICT)
    elif src.balance != tgt.balance:
        codes.append(ConceptReasonCode.BALANCE_ATTRIBUTE_CONFLICT)

    # dimensions — required (a tuple; () is a valid consolidated signature).
    if not isinstance(src.dimensions, tuple) or not isinstance(tgt.dimensions, tuple):
        status["dimensions"] = "invalid"
        checked.append("dimensions")
        codes.append(ConceptReasonCode.DIMENSION_MISMATCH)
    else:
        status["dimensions"] = "src=%d,tgt=%d" % (len(src.dimensions), len(tgt.dimensions))
        checked.append("dimensions")
        if src.dimension_signature != tgt.dimension_signature:
            codes.append(ConceptReasonCode.DIMENSION_MISMATCH)

    # taxonomy_version — required both sides for standard taxonomies; mismatch fatal.
    status["taxonomy_version"] = "src=%s,tgt=%s" % (
        "present" if not _blank(src.taxonomy_version) else "missing",
        "present" if not _blank(tgt.taxonomy_version) else "missing",
    )
    checked.append("taxonomy_version")
    if require_version:
        if _blank(src.taxonomy_version) or _blank(tgt.taxonomy_version):
            codes.append(ConceptReasonCode.TAXONOMY_VERSION_MISSING)
        elif str(src.taxonomy_version) != str(tgt.taxonomy_version):
            codes.append(ConceptReasonCode.TAXONOMY_VERSION_MISMATCH)

    # namespace — required both sides, strictly valid, taxonomy-consistent.
    status["namespace"] = "checked"
    checked.append("namespace")
    if _parse_namespace(src.namespace) is None or _parse_namespace(tgt.namespace) is None:
        codes.append(ConceptReasonCode.NAMESPACE_INVALID)

    return (tuple(dict.fromkeys(codes)), status, tuple(checked), tuple(not_applicable))


def _rule_version_binding(
    matched_rules: List[MappingRule], src_id: ConceptIdentity
) -> List[ConceptReasonCode]:
    """FIX-D: prove each matched rule's taxonomy + version match the source identity.

    A rule authored for a different taxonomy, or for a different (or missing)
    taxonomy version, cannot authorise the mapping.
    """
    codes: List[ConceptReasonCode] = []
    for r in matched_rules:
        if r.taxonomy != src_id.taxonomy:
            codes.append(ConceptReasonCode.MAPPING_RULE_TAXONOMY_MISMATCH)
        if src_id.taxonomy_version is not None:
            if _blank(r.taxonomy_version):
                codes.append(ConceptReasonCode.TAXONOMY_VERSION_MISSING)
            elif str(r.taxonomy_version) != str(src_id.taxonomy_version):
                codes.append(ConceptReasonCode.MAPPING_RULE_VERSION_MISMATCH)
    return list(dict.fromkeys(codes))


def resolve_concept(evidence: MappingEvidence) -> MappingDecision:
    """Resolve one concept to a standard concept, or refuse — never guess.

    Decision procedure (all steps fail-closed):

    1. Validate the evidence itself (identity, definition, rules).
    2. Prove the source definition belongs to the source identity (FIX-A).
    3. Extension concepts never auto-promote without an explicit rule.
    4. Collect rules licensed for this QName + taxonomy; bind rule taxonomy
       version (FIX-D).
    5. Refuse conflicting rule versions / conflicting duplicate definitions.
    6. Refuse multiple distinct licensed targets (never first-pick).
    7. Refuse same-QName/different-namespace; require a strict standard target
       namespace (FIX-C).
    8. Compare structural fields with explicit applicability (FIX-B); any
       missing/invalid/mismatch refuses.
    9. Only then ACCEPTED (EXACT when QNames identical).
    """
    src_id = evidence.source_identity

    # Step 1 — evidence integrity.
    ev_issues = evidence.issues()
    if ev_issues:
        return _refuse(src_id, ev_issues, detail="mapping evidence failed validation")

    src_def = evidence.source_definition
    assert src_def is not None

    # Step 2 — FIX-A: bind source identity to source definition.
    bind_codes, bind_checked = _bind_source_identity(src_id, src_def)
    if bind_codes:
        return _refuse(
            src_id,
            bind_codes,
            detail="source definition does not describe the source identity",
            checked=bind_checked,
            source_definition=src_def,
        )

    # Step 3 — extension concepts need an explicit extension rule.
    if src_id.is_extension:
        ext_rules = [r for r in evidence.rules if r.source_qname == src_id.qname]
        if not ext_rules:
            return _refuse(
                src_id,
                [ConceptReasonCode.EXTENSION_MAPPING_UNSUPPORTED],
                detail="issuer extension concept has no explicit mapping rule",
                source_definition=src_def,
            )

    # Step 4 — rules licensed for this exact source QName and taxonomy.
    # FIX-D: a rule that names this source QName but a *different* taxonomy is a
    # taxonomy-binding failure, not a generic unknown concept.
    qname_rules = [r for r in evidence.rules if r.source_qname == src_id.qname]
    taxonomy_mismatched = [r for r in qname_rules if r.taxonomy != src_id.taxonomy]
    matched_rules = [
        r for r in qname_rules if r.taxonomy == src_id.taxonomy
    ]
    if not matched_rules:
        if taxonomy_mismatched:
            return _refuse(
                src_id,
                [ConceptReasonCode.MAPPING_RULE_TAXONOMY_MISMATCH],
                detail="rule names this concept but was authored for a different taxonomy",
                source_definition=src_def,
            )
        if evidence.rules:
            return _refuse(
                src_id,
                [ConceptReasonCode.UNKNOWN_CONCEPT],
                detail="no rule licenses this concept (rules exist for other concepts)",
                source_definition=src_def,
            )
        return _refuse(
            src_id,
            [ConceptReasonCode.MAPPING_RULE_INVALID],
            detail="candidate concepts supplied without a licensing rule",
            source_definition=src_def,
        )

    # Step 4a — FIX-D: bind rule taxonomy version to the source identity version.
    version_codes = _rule_version_binding(matched_rules, src_id)
    if version_codes:
        return _refuse(
            src_id,
            version_codes,
            detail="mapping rule taxonomy/version not compatible with source identity",
            source_definition=src_def,
        )

    # Step 4b — a rule_id may not carry conflicting versions/targets.
    by_rule_id: Dict[str, List[MappingRule]] = {}
    for r in matched_rules:
        by_rule_id.setdefault(r.rule_id, []).append(r)
    for rid, group in by_rule_id.items():
        signatures = {(g.version, g.target_qname, g.taxonomy_version) for g in group}
        if len(signatures) > 1:
            return _refuse(
                src_id,
                [ConceptReasonCode.CONFLICTING_MAPPING_EVIDENCE,
                 ConceptReasonCode.MAPPING_RULE_INVALID],
                detail=f"rule {rid!r} has conflicting versions/targets",
                source_definition=src_def,
            )

    # Step 4c — a candidate qname may not be defined twice with different structure.
    defs_by_qname: Dict[str, ConceptDefinition] = {}
    for d in evidence.target_candidates:
        prior = defs_by_qname.get(d.qname)
        if prior is not None and prior.as_dict() != d.as_dict():
            return _refuse(
                src_id,
                [ConceptReasonCode.CONFLICTING_MAPPING_EVIDENCE],
                detail=f"candidate {d.qname!r} supplied with conflicting definitions",
                source_definition=src_def,
            )
        defs_by_qname[d.qname] = d

    licensed_targets = sorted({r.target_qname for r in matched_rules})

    undefined = [t for t in licensed_targets if t not in defs_by_qname]
    if undefined:
        return _refuse(
            src_id,
            [ConceptReasonCode.CONCEPT_DEFINITION_MISSING],
            detail=f"licensed target(s) lack a definition: {sorted(undefined)}",
            missing=("target_definition",),
            source_definition=src_def,
        )

    # Step 5 — more than one distinct target is ambiguous; never pick one.
    if len(licensed_targets) > 1:
        return _ambiguous(
            src_id,
            [ConceptReasonCode.MULTIPLE_CANDIDATES, ConceptReasonCode.AMBIGUOUS_MAPPING],
            detail=f"rule(s) license {len(licensed_targets)} distinct targets: {licensed_targets}",
            source_definition=src_def,
        )

    target_qname = licensed_targets[0]
    tgt_def = defs_by_qname[target_qname]

    # Step 6a — same QName but a different namespace is a DIFFERENT concept.
    if src_id.qname == target_qname and src_id.namespace != tgt_def.namespace:
        return _refuse(
            src_id,
            [ConceptReasonCode.NAMESPACE_INVALID],
            detail="source and target share a QName but differ in namespace",
            source_definition=src_def,
            target_definition=tgt_def,
        )

    # Step 6b — FIX-C: the target must strictly parse to a standard taxonomy.
    if not _is_standard_namespace(tgt_def.namespace):
        return _refuse(
            src_id,
            [ConceptReasonCode.EXTENSION_TO_STANDARD_UNPROVEN],
            detail=f"target namespace {tgt_def.namespace!r} is not a recognised standard taxonomy",
            source_definition=src_def,
            target_definition=tgt_def,
        )
    # The target namespace must identify the target's declared taxonomy, and the
    # target definition's taxonomy must be a recognised standard taxonomy.
    parsed_tgt = _parse_namespace(tgt_def.namespace)
    resolved_tgt = _taxonomy_for_namespace(parsed_tgt) if parsed_tgt else None
    if resolved_tgt is None:
        return _refuse(
            src_id,
            [ConceptReasonCode.TAXONOMY_UNKNOWN],
            detail="target namespace does not resolve to a known taxonomy",
            source_definition=src_def,
            target_definition=tgt_def,
        )
    if _is_str(tgt_def.taxonomy) and tgt_def.taxonomy != resolved_tgt:
        return _refuse(
            src_id,
            [ConceptReasonCode.NAMESPACE_TAXONOMY_MISMATCH],
            detail="target taxonomy disagrees with its namespace",
            source_definition=src_def,
            target_definition=tgt_def,
        )
    # FIX-D: target definition version must match the source identity version.
    if src_id.taxonomy_version is not None:
        if _blank(tgt_def.taxonomy_version):
            return _refuse(
                src_id,
                [ConceptReasonCode.TAXONOMY_VERSION_MISSING],
                detail="target definition lacks a taxonomy version",
                source_definition=src_def,
                target_definition=tgt_def,
            )
        if str(tgt_def.taxonomy_version) != str(src_id.taxonomy_version):
            return _refuse(
                src_id,
                [ConceptReasonCode.TAXONOMY_VERSION_MISMATCH],
                detail="target definition taxonomy version differs from source identity",
                source_definition=src_def,
                target_definition=tgt_def,
            )

    # Step 7 — FIX-B: explicit structural comparison.
    codes, status_map, checked, not_applicable = _compare_fields(
        src_def, tgt_def, require_version=not src_id.is_extension)
    field_status = tuple(sorted(status_map.items()))
    if codes:
        return _refuse(
            src_id,
            list(codes),
            detail="structural attributes missing, invalid or disagree",
            checked=checked,
            field_status=field_status,
            not_applicable=not_applicable,
            source_definition=src_def,
            target_definition=tgt_def,
        )

    # Step 8 — accept. Deterministic rule selection.
    licensing = sorted(
        (r for r in matched_rules if r.target_qname == target_qname),
        key=lambda r: (r.rule_id, r.version),
    )[0]

    if src_id.is_extension and _blank(licensing.rationale):
        return _refuse(
            src_id,
            [ConceptReasonCode.EXTENSION_TO_STANDARD_UNPROVEN],
            detail="extension rule lacks an auditable rationale",
            checked=checked,
            field_status=field_status,
            not_applicable=not_applicable,
            source_definition=src_def,
            target_definition=tgt_def,
            rule=licensing,
        )

    status = MappingStatus.EXACT if src_id.qname == target_qname else MappingStatus.ACCEPTED
    return MappingDecision(
        source=src_id,
        status=status,
        target_qname=target_qname,
        source_definition=_def_snapshot(src_def),
        target_definition=_def_snapshot(tgt_def),
        rule=licensing.as_dict(),
        field_status=field_status,
        checked_attributes=checked,
        not_applicable_attributes=not_applicable,
        detail="all structural attributes agree",
    )


# ---------------------------------------------------------------------------
# FIX-E: M2 bridge — strict runtime-type validation, no coercion
# ---------------------------------------------------------------------------
def _m2_runtime_types_ok(observation: Any) -> bool:
    """FIX-E: True only for a genuine M2 observation with genuine provenance.

    No duck typing: an object that merely *looks* like an observation (has
    ``issues``/``provenance``) is rejected. ``data.filing_facts`` is imported here
    so the check references the real classes.
    """
    from data import filing_facts as _ff

    if not isinstance(observation, _ff.FilingFactObservation):
        return False
    if not isinstance(observation.provenance, _ff.SecProvenance):
        return False
    return True


def concept_identity_from_observation(
    observation: Any,
    *,
    taxonomy: str,
    namespace: str,
    is_extension: bool = False,
    taxonomy_version: Optional[str] = None,
) -> Tuple[Optional[ConceptIdentity], Tuple[str, ...]]:
    """Build a :class:`ConceptIdentity` from an M2 ``FilingFactObservation``.

    FIX-E: this refuses to operate on anything but a real
    :class:`data.filing_facts.FilingFactObservation` with a real
    :class:`data.filing_facts.SecProvenance`. It does not duck-type, and it does
    not coerce ``is_extension`` with ``bool()``. M2's complete ``.issues()`` gate
    (availability + provenance + amendment) stays authoritative: if M2 reports any
    issue, or raises, or returns something other than a tuple of
    ``FilingFactIssue``, the bridge refuses.

    M2's provenance does not carry the namespace URI or taxonomy version; the
    caller supplies them from the taxonomy layer, and they are validated here.

    Returns ``(identity_or_None, refusal_codes)``.
    """
    # Import lazily so the resolver stays importable without M2 and so the
    # runtime-type checks reference the genuine classes.
    from data import filing_facts as _ff

    def _fail(*codes: ConceptReasonCode) -> Tuple[None, Tuple[str, ...]]:
        return None, tuple(sorted({c.value for c in codes}))

    # Real runtime types only — no duck typing.
    if not _m2_runtime_types_ok(observation):
        return _fail(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)

    # is_extension must be a real bool, not "false"/1/None.
    if not isinstance(is_extension, bool):
        return _fail(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)

    # Caller-supplied taxonomy and namespace must be valid.
    if not _is_str(taxonomy) or _blank(taxonomy):
        return _fail(ConceptReasonCode.TAXONOMY_IDENTITY_MISSING)
    if _parse_namespace(namespace) is None:
        return _fail(ConceptReasonCode.NAMESPACE_INVALID)
    # The namespace must identify the supplied taxonomy (standard) or be an
    # extension namespace consistent with the declared taxonomy.
    resolved = _taxonomy_for_namespace(_parse_namespace(namespace))
    if not is_extension:
        if resolved is None:
            return _fail(ConceptReasonCode.TAXONOMY_UNKNOWN)
        if resolved != taxonomy:
            return _fail(ConceptReasonCode.NAMESPACE_TAXONOMY_MISMATCH)

    # Preserve M2's complete gate. If M2 raises or returns a malformed shape, refuse.
    try:
        issues = observation.issues()
    except Exception:  # noqa: BLE001 - any M2 failure is untrustworthy
        return _fail(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)
    if not isinstance(issues, tuple) or not all(isinstance(i, _ff.FilingFactIssue) for i in issues):
        return _fail(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)
    if issues:
        codes = set()
        for i in issues:
            code = getattr(i, "code", None)
            codes.add(code.value if code is not None else "M2_INVALID")
        return None, tuple(sorted(codes))

    prov = observation.provenance
    concept = prov.concept
    if not _is_str(concept) or _blank(concept) or " " in concept.strip():
        return _fail(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)

    qname = concept if ":" in concept else f"{taxonomy}:{concept}"
    if _split_qname(qname) is None:
        return _fail(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)

    identity = ConceptIdentity(
        qname=qname,
        namespace=namespace,
        taxonomy=taxonomy,
        is_extension=is_extension,
        taxonomy_version=taxonomy_version,
        source_evidence_id=prov.source_evidence_id,
        source_sha256=prov.source_sha256,
    )
    if identity.issues():
        return None, tuple(sorted({c.value for c in identity.issues()}))
    return identity, ()


__all__ = [
    "ConceptDefinition",
    "ConceptIdentity",
    "ConceptReasonCode",
    "FieldStatus",
    "MappingDecision",
    "MappingEvidence",
    "MappingRule",
    "MappingStatus",
    "NOT_APPLICABLE",
    "PeriodType",
    "concept_identity_from_observation",
    "resolve_concept",
]
