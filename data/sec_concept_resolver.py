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

FIX2 (taxonomy and evidence integrity) additions, marked inline:
* **FIX-G** — the target definition's taxonomy identity is mandatory and must
  agree with its namespace and QName prefix; no conditional skip when it is None.
* **FIX-H** — a namespace's embedded year is bound to the declared taxonomy
  version (both source and target); a year-bearing namespace may not disagree.
* **FIX-I** — the M2 bridge binds provenance taxonomy to the caller's taxonomy;
  conflicting or malformed provenance taxonomy refuses.
* **FIX-J** — an extension→standard rule must explicitly license the *target*
  taxonomy version (``target_taxonomy_version``); a generic rule cannot silently
  authorise an arbitrary target version.
* **FIX-K** — an ``AMBIGUOUS`` decision retains every candidate, its definition
  and every licensing rule; ordering never changes the decision or fingerprint.
* **FIX-L** — nested audit evidence is deep-frozen; ``as_dict()`` returns an
  independent copy and the fingerprint is stable for the decision's lifetime.

FIX3 (QName namespace binding and extension source scope) additions, marked inline:
* **FIX-M** — every accepted QName is proven to belong to its declared namespace.
  An expanded QName's embedded URI must parse and equal the namespace exactly;
  a prefix QName is bound deterministically (the standard-taxonomy registry, or an
  explicit ``prefix_bindings`` mapping for extension/unknown taxonomies). A hostile
  or forged expanded QName is never trusted, and no branch skips namespace
  validation merely because the QName uses braces.
* **FIX-N** — an extension source rule must explicitly license the *source* scope:
  the exact source namespace, and either the source taxonomy version or an explicit
  ``source_version_independent`` declaration. A generic rule with no source scope
  may not silently authorise every version. Source and target versions are bound
  independently (they may differ across taxonomies).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Any, Dict, List, Mapping, Optional, Tuple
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

    # --- FIX-G: target taxonomy identity ---------------------------------
    TARGET_TAXONOMY_MISSING = "TARGET_TAXONOMY_MISSING"
    TARGET_TAXONOMY_MISMATCH = "TARGET_TAXONOMY_MISMATCH"

    # --- FIX-H: namespace <-> definition version binding -----------------
    NAMESPACE_VERSION_AMBIGUOUS = "NAMESPACE_VERSION_AMBIGUOUS"

    # --- FIX-I: M2 provenance taxonomy binding ---------------------------
    PROVENANCE_TAXONOMY_MISMATCH = "PROVENANCE_TAXONOMY_MISMATCH"

    # --- FIX-J: extension target-version licensing -----------------------
    RULE_TARGET_VERSION_UNSCOPED = "RULE_TARGET_VERSION_UNSCOPED"

    # --- FIX-M: QName <-> namespace URI binding --------------------------
    QNAME_NAMESPACE_INVALID = "QNAME_NAMESPACE_INVALID"
    PREFIX_BINDING_MISSING = "PREFIX_BINDING_MISSING"
    PREFIX_BINDING_CONFLICT = "PREFIX_BINDING_CONFLICT"
    #: FIX-O: the supplied ``prefix_bindings`` container is not a mapping, or a
    #: bound value is not a string — a malformed binding fails closed.
    PREFIX_BINDING_INVALID = "PREFIX_BINDING_INVALID"

    # --- FIX-N: extension source rule scope ------------------------------
    RULE_SOURCE_SCOPE_MISSING = "RULE_SOURCE_SCOPE_MISSING"
    RULE_SOURCE_NAMESPACE_MISMATCH = "RULE_SOURCE_NAMESPACE_MISMATCH"
    RULE_SOURCE_VERSION_MISMATCH = "RULE_SOURCE_VERSION_MISMATCH"
    #: FIX-P: a rule declares itself version-independent *and* pins a specific
    #: source version — contradictory scope metadata is refused, not resolved.
    RULE_SOURCE_SCOPE_CONTRADICTORY = "RULE_SOURCE_SCOPE_CONTRADICTORY"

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


def _qname_form(qname: Any) -> Optional[str]:
    """FIX-M: classify a QName's syntactic form.

    Returns ``"expanded"`` for ``{namespace-uri}LocalName``, ``"prefix"`` for
    ``prefix:LocalName``, or ``None`` if the QName is malformed. This looks at the
    *raw* string (``_split_qname`` strips braces), so callers can distinguish an
    expanded QName — whose embedded URI must equal the declared namespace — from a
    prefix QName — whose prefix needs an explicit binding.
    """
    if _split_qname(qname) is None:
        return None
    s = qname.strip()
    return "expanded" if s.startswith("{") else "prefix"


def _expanded_qname_namespace(qname: Any) -> Optional[str]:
    """FIX-M: the namespace URI embedded in an expanded QName, or ``None``.

    Returns ``None`` for a prefix QName or a malformed QName.
    """
    if _qname_form(qname) != "expanded":
        return None
    parts = _split_qname(qname)
    return parts[0] if parts else None


def _prefix_binding_codes(
    qname: Any,
    taxonomy: Any,
    namespace: Any,
    bindings: Optional[Mapping[str, str]],
) -> List[ConceptReasonCode]:
    """FIX-M / FIX-O: bind a *prefix* QName to a namespace, deterministically.

    An expanded QName carries its own URI and is validated against ``namespace``
    elsewhere. A prefix QName is just text, so it must be tied to the declared
    namespace by an explicit, deterministic binding — never assumed from the
    prefix text alone:

    * **Standard taxonomy** — the :data:`_STANDARD_TAXONOMIES` registry *is* the
      deterministic binding: the prefix must equal the taxonomy id and the
      namespace must resolve to that same taxonomy (enforced by the caller). No
      per-instance mapping is needed; a conflicting explicit binding is refused.
    * **Extension / unknown taxonomy** (FIX-O) — there is no registry entry, so an
      explicit ``prefix → namespace`` binding is *required*: absent →
      ``PREFIX_BINDING_MISSING``; present but a different URI →
      ``PREFIX_BINDING_CONFLICT``; a malformed container or non-string value →
      ``PREFIX_BINDING_INVALID``. The prefix text alone never proves the namespace.

    Returns the reason codes for a failure; empty when the binding is proven.
    """
    if _qname_form(qname) != "prefix":
        return []
    parts = _split_qname(qname)
    if parts is None:
        return []
    prefix = parts[0]
    ns = namespace.strip() if _is_str(namespace) else namespace
    codes: List[ConceptReasonCode] = []

    if bindings is not None and not isinstance(bindings, Mapping):
        codes.append(ConceptReasonCode.PREFIX_BINDING_INVALID)
        return codes
    bound = bindings.get(prefix) if isinstance(bindings, Mapping) else None
    if bound is not None and not _is_str(bound):
        codes.append(ConceptReasonCode.PREFIX_BINDING_INVALID)
        return codes

    if not _is_str(taxonomy) or _blank(taxonomy):
        # A missing taxonomy identity is a separate refusal (TAXONOMY_IDENTITY_MISSING
        # / TARGET_TAXONOMY_MISSING); do not mask it with a prefix-binding code.
        return codes

    if taxonomy in _STANDARD_TAXONOMIES:
        # Registry binding: prefix text must name the standard taxonomy.
        if prefix != taxonomy:
            codes.append(ConceptReasonCode.QNAME_TAXONOMY_INCONSISTENT)
        # An explicit binding, if supplied, must not contradict the registry.
        if bound is not None and bound != ns:
            codes.append(ConceptReasonCode.PREFIX_BINDING_CONFLICT)
        return codes

    # FIX-O: extension / unknown taxonomy — an explicit binding is mandatory and
    # must equal the declared namespace exactly. The prefix text is never trusted
    # on its own; a non-standard *target* is separately refused by
    # EXTENSION_TO_STANDARD_UNPROVEN, and an extension *source* is authorised by
    # FIX-N.
    if bound is None:
        codes.append(ConceptReasonCode.PREFIX_BINDING_MISSING)
    elif bound != ns:
        codes.append(ConceptReasonCode.PREFIX_BINDING_CONFLICT)
    return codes


def _qname_namespace_codes(qname: Any, namespace: Any) -> List[ConceptReasonCode]:
    """FIX-M: prove a QName belongs to the declared namespace.

    * **Expanded QName** — the embedded URI must parse and equal ``namespace``
      exactly. A hostile URI in the braces is never trusted. (Taxonomy binding of
      that URI to the declared taxonomy is enforced separately by FIX-C.)
    * **Prefix QName** — no URI is embedded to compare; the prefix binding is
      validated by :func:`_prefix_binding_codes`.

    Returns the reason codes for a mismatch; empty when consistent.
    """
    form = _qname_form(qname)
    if form is None:
        return [ConceptReasonCode.CONCEPT_QNAME_MALFORMED]
    if form == "expanded":
        uri = _expanded_qname_namespace(qname)
        parsed_uri = _parse_namespace(uri)
        if parsed_uri is None:
            return [ConceptReasonCode.QNAME_NAMESPACE_INVALID]
        if not _is_str(namespace) or uri != namespace.strip():
            return [ConceptReasonCode.QNAME_NAMESPACE_MISMATCH]
    return []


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


def _namespace_version_binding(
    namespace: Any, declared_version: Any, *, require_declared: bool = False,
    malformed_code: ConceptReasonCode = ConceptReasonCode.TAXONOMY_VERSION_MISMATCH,
) -> List[ConceptReasonCode]:
    """FIX-H: bind a standard namespace's embedded year to a declared version.

    Explicit policy (standard taxonomy namespaces only — an issuer extension
    namespace's year is part of the issuer URI, not a taxonomy version, and is
    not version-constrained here):

    * **Namespace carries a year** (``.../us-gaap/2023``): the declared version
      MUST be present and equal that year. A missing or different declared
      version refuses — a year-bearing namespace cannot silently disagree with
      the definition's version.
    * **Namespace carries no year**: the namespace asserts nothing about the
      version, so a declared version is accepted as the sole version evidence.
      When ``require_declared`` is set (standard taxonomies), a missing declared
      version refuses.

    Version compatibility is never inferred merely because two version strings
    happen to match; it is proven against the namespace identity here.

    FIX-T: ``declared_version`` must be ``None`` or a plain ``str`` — a non-string
    runtime value (int, float, bool, list, dict, object, hostile ``str`` subclass)
    is a malformed version, reported with ``malformed_code`` and never coerced via
    ``str()``. A year-bearing namespace is compared by exact string equality (after
    the same whitespace strip as before); the declared value is never stringified
    to manufacture a match.
    """
    codes: List[ConceptReasonCode] = []
    parsed = _parse_namespace(namespace)
    if parsed is None:
        codes.append(ConceptReasonCode.NAMESPACE_INVALID)
        return codes
    if _taxonomy_for_namespace(parsed) is None:
        # Not a recognised standard taxonomy namespace: no version assertion.
        return codes
    if declared_version is not None and not _is_str(declared_version):
        codes.append(malformed_code)
        return list(dict.fromkeys(codes))
    has_declared = not _blank(declared_version)
    if parsed.version is not None:
        # A year-bearing namespace fixes the version.
        if not has_declared:
            codes.append(ConceptReasonCode.NAMESPACE_VERSION_AMBIGUOUS)
        elif declared_version.strip() != parsed.version:
            codes.append(ConceptReasonCode.NAMESPACE_VERSION_MISMATCH)
    elif require_declared and not has_declared:
        codes.append(ConceptReasonCode.TAXONOMY_VERSION_MISSING)
    return list(dict.fromkeys(codes))


def _target_taxonomy_codes(
    tgt_def: ConceptDefinition, resolved_tgt: Optional[str]
) -> List[ConceptReasonCode]:
    """FIX-G: the target definition's taxonomy identity is mandatory.

    It must be present and non-blank, agree with the resolved standard namespace,
    and agree with the QName prefix. There is no conditional skip when it is None.
    """
    codes: List[ConceptReasonCode] = []
    if not _is_str(tgt_def.taxonomy) or _blank(tgt_def.taxonomy):
        codes.append(ConceptReasonCode.TARGET_TAXONOMY_MISSING)
        return codes
    if tgt_def.taxonomy != resolved_tgt:
        codes.append(ConceptReasonCode.TARGET_TAXONOMY_MISMATCH)
    # FIX-M: only a *prefix* QName names a taxonomy by text; an expanded QName is
    # bound by its embedded URI (checked via _qname_namespace_codes), so it must
    # not be flagged here. The previous brace check never fired after _split_qname
    # stripped the braces.
    if _qname_form(tgt_def.qname) == "prefix":
        prefix = _split_qname(tgt_def.qname)[0]
        if prefix != tgt_def.taxonomy:
            codes.append(ConceptReasonCode.QNAME_TAXONOMY_INCONSISTENT)
    return list(dict.fromkeys(codes))


def _extension_target_version_licensed(
    matched_rules: List["MappingRule"], target_qname: str, tgt_def: "ConceptDefinition"
) -> bool:
    """FIX-J: True iff some rule for ``target_qname`` explicitly licenses the
    target definition's taxonomy version via ``target_taxonomy_version``.

    FIX-T: a malformed (non-string) target version is never licensed — it cannot
    be coerced into a match. An absent (``None``) target version is likewise not
    licensed here (it is refused earlier as ``TAXONOMY_VERSION_MISSING``).
    """
    target_version = tgt_def.taxonomy_version
    if not _is_str(target_version) or _blank(target_version):
        return False
    return any(
        r.target_qname == target_qname
        and _is_str(r.target_taxonomy_version)
        and not _blank(r.target_taxonomy_version)
        and r.target_taxonomy_version.strip() == target_version.strip()
        for r in matched_rules
    )


def _extension_source_scope_codes(
    matched_rules: List["MappingRule"],
    src_id: "ConceptIdentity",
) -> Tuple[List[ConceptReasonCode], Optional["MappingRule"]]:
    """FIX-N / FIX-P: prove an extension rule explicitly licenses the *source* side.

    For an extension source, every candidate rule must bind the exact source
    namespace and explicitly cover the source taxonomy version. A rule that omits
    the source namespace, or that carries no version scope, cannot authorise the
    mapping. Missing information is never treated as "applies to everything".

    Version coverage is exactly one of:

    * **Exact-version scope** — the source carries a version, the rule carries a
      version, and they match exactly.
    * **Explicit version-independent scope** — ``source_version_independent`` is
      exactly ``True`` (a real ``bool``), covering any source version.
    * A rule that declares version-independence *and* pins a version is
      contradictory and refused (``RULE_SOURCE_SCOPE_CONTRADICTORY``).

    An unversioned source whose rule is neither versioned nor explicitly
    independent is ``RULE_SOURCE_SCOPE_MISSING``. A source that carries a version
    but whose rule carries none (without independence) is also scope-missing.

    Returns ``(codes, offending_rule)`` so a refusal can record the exact rule that
    failed the scope check. The source definition's namespace equality with the
    identity is already proven by FIX-A, so it is not re-checked here.
    """
    for r in matched_rules:
        if _blank(r.source_namespace):
            return [ConceptReasonCode.RULE_SOURCE_SCOPE_MISSING], r
        if r.source_namespace != src_id.namespace:
            return [ConceptReasonCode.RULE_SOURCE_NAMESPACE_MISMATCH], r
        # FIX-P: version-independence is an explicit boolean declaration, never
        # coerced. A non-bool value fails closed rather than being truth-tested.
        if not isinstance(r.source_version_independent, bool):
            return [ConceptReasonCode.MAPPING_RULE_INVALID], r
        rule_version = r.taxonomy_version
        has_rule_version = not _blank(rule_version)
        if r.source_version_independent:
            # An explicit version-independent declaration must not also pin a
            # version — that is contradictory scope metadata.
            if has_rule_version:
                return [ConceptReasonCode.RULE_SOURCE_SCOPE_CONTRADICTORY], r
            continue
        # Exact-version scope: the rule must pin the source's version exactly.
        if src_id.taxonomy_version is None:
            # Unversioned source, no version-independent declaration -> missing.
            return [ConceptReasonCode.RULE_SOURCE_SCOPE_MISSING], r
        if not has_rule_version:
            return [ConceptReasonCode.RULE_SOURCE_SCOPE_MISSING], r
        # FIX-T: exact-version scope is an exact string comparison, never a
        # stringified one. A non-string rule/source version cannot match.
        if not _is_str(rule_version) or rule_version != src_id.taxonomy_version:
            return [ConceptReasonCode.RULE_SOURCE_VERSION_MISMATCH], r
    return [], None


def _provenance_taxonomy_codes(prov: Any, taxonomy: str) -> List[ConceptReasonCode]:
    """FIX-I: bind M2 provenance taxonomy to the caller-supplied taxonomy.

    A missing (``None``) provenance taxonomy is accepted because the caller
    supplies it from the taxonomy layer and it is independently validated against
    the namespace. A present-but-blank or non-string value, or a value that
    disagrees with the caller's taxonomy, refuses — never coerced.
    """
    prov_taxonomy = getattr(prov, "taxonomy", None)
    if prov_taxonomy is None:
        return []
    if not _is_str(prov_taxonomy) or _blank(prov_taxonomy):
        return [ConceptReasonCode.PROVENANCE_TAXONOMY_MISMATCH]
    if prov_taxonomy.strip() != taxonomy:
        return [ConceptReasonCode.PROVENANCE_TAXONOMY_MISMATCH]
    return []


# ---------------------------------------------------------------------------
# FIX-R1 / FIX-S: immutable runtime snapshot of ConceptIdentity
# ---------------------------------------------------------------------------
#: Sentinel stored when a single-valued field (``qname``, ``namespace``,
#: ``taxonomy``, ``taxonomy_version``, ``source_evidence_id``, ``source_sha256``,
#: ``is_extension``) holds a malformed runtime value. A field holding this marker
#: is never trusted and is refused with a stable reason code via
#: :meth:`ConceptIdentity.issues`; it is never raised during construction.
_INVALID = object()

#: Sentinel stored when ``prefix_bindings`` is malformed. A non-None value here
#: means the bindings are invalid and must be refused (never partially trusted).
_INVALID_BINDINGS = object()


def _freeze_prefix_bindings(value: Any) -> Any:
    """Snapshot ``prefix_bindings`` into a deep-frozen, immutable mapping.

    * ``None`` stays ``None`` (no bindings supplied — the caller has none).
    * A :class:`~collections.abc.Mapping` with all-string, non-blank keys/values
      is copied into a read-only :class:`types.MappingProxyType` over a fresh
      dict, so later mutation of the caller's dict cannot reach the identity.
    * Anything else (non-mapping, non-string key/value, blank string) is replaced
      by the :data:`_INVALID_BINDINGS` sentinel — stored, never raised — so the
      failure surfaces as a stable reason code via :meth:`ConceptIdentity.issues`.

    The returned proxy is a *new* object distinct from ``value``; ``__post_init__``
    uses that identity to decide whether to store it.
    """
    if value is None:
        return None
    if isinstance(value, MappingProxyType):
        # Already immutable; re-wrap into a fresh proxy to be safe and uniform.
        value = dict(value)
    if not isinstance(value, Mapping):
        return _INVALID_BINDINGS
    snapshot: Dict[str, str] = {}
    for k, v in value.items():
        if not isinstance(k, str) or not isinstance(v, str):
            return _INVALID_BINDINGS
        plain_k, plain_v = str.__str__(k), str.__str__(v)
        if _blank(plain_k) or _blank(plain_v):
            return _INVALID_BINDINGS
        snapshot[plain_k] = plain_v
    return MappingProxyType(snapshot)


def _freeze_optional_str(value: Any) -> Any:
    """FIX-S: snapshot an optional string field without coercing.

    ``None`` stays ``None``. A ``str`` (including a subclass) is normalised to an
    exact ``str`` via ``str.__str__`` — which copies the C-level representation
    without invoking an overridden ``__str__``/``__eq__``/``__hash__`` — so a
    hostile subclass can neither retain a mutable payload nor make ``hash``/``eq``
    raise. Anything else (a list, dict, int, bool, or arbitrary object) becomes
    :data:`_INVALID`, so no foreign/mutable object is retained or coerced. The
    failure is reported by :meth:`ConceptIdentity.issues`, not raised here.
    """
    if value is None:
        return None
    if isinstance(value, str):
        return str.__str__(value)
    return _INVALID


def _freeze_extension_flag(value: Any) -> Any:
    """FIX-S: snapshot ``is_extension`` strictly as an exact ``bool`` (no truthiness).

    An exact ``bool`` is stored as-is. Anything else (``0``/``1``, a ``bool``
    subclass, ``"true"``, ``[]``, ``{}``, an arbitrary object) becomes
    :data:`_INVALID` — no truthiness coercion, no silent acceptance. Reported by
    :meth:`ConceptIdentity.issues`.
    """
    return value if type(value) is bool else _INVALID


def _identity_field_tuple(identity: "ConceptIdentity") -> Tuple[Any, ...]:
    """Hashable, mapping-normalised view of a :class:`ConceptIdentity`.

    Every field is already a validated immutable scalar, ``None``, or a sentinel
    (``_INVALID`` / ``_INVALID_BINDINGS``) by the time an identity exists, so the
    tuple is always hashable and ``__eq__``/``__hash__`` never raise.
    """
    bindings = identity.prefix_bindings
    if isinstance(bindings, Mapping):
        bindings = tuple(sorted((str(k), str(v)) for k, v in bindings.items()))
    return (
        identity.qname,
        identity.namespace,
        identity.taxonomy,
        identity.is_extension,
        identity.taxonomy_version,
        identity.source_evidence_id,
        identity.source_sha256,
        bindings,
    )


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

    FIX-R1 / FIX-S: every field is snapshotted at construction into an immutable,
    validated runtime value or an invalid sentinel. The caller's objects are never
    retained — ``prefix_bindings`` becomes a deep-frozen mapping, and every
    single-valued field (``qname``, ``namespace``, ``taxonomy``,
    ``taxonomy_version``, ``source_evidence_id``, ``source_sha256``,
    ``is_extension``) becomes a ``str``/``bool``/``None`` or the :data:`_INVALID`
    sentinel. Malformed runtime values (a list/dict/int/object in a string field,
    a non-``bool`` flag) are stored as sentinels and refused with a stable reason
    code via :meth:`issues` — never raised, never coerced. Mutating any original
    input afterwards cannot change the identity, its evidence, or any decision.
    """

    qname: str
    namespace: str
    taxonomy: str
    is_extension: bool = False
    taxonomy_version: Optional[str] = None
    source_evidence_id: Optional[str] = None
    source_sha256: Optional[str] = None
    #: FIX-M/FIX-O/FIX-R1: explicit prefix→namespace-URI bindings for prefix
    #: QNames, snapshotted to an immutable mapping at construction.
    prefix_bindings: Optional[Mapping[str, str]] = None

    def __post_init__(self) -> None:
        # FIX-R1 / FIX-S: snapshot + freeze every field. We never keep a caller
        # reference. Malformed input is stored as a sentinel (not raised) so
        # `issues()` can report it as a stable reason code. ``frozen=True`` alone
        # only blocks rebinding; this is what makes the object genuinely immutable.
        for name in ("qname", "namespace", "taxonomy", "taxonomy_version",
                     "source_evidence_id", "source_sha256"):
            object.__setattr__(self, name, _freeze_optional_str(getattr(self, name)))
        object.__setattr__(self, "is_extension", _freeze_extension_flag(self.is_extension))
        frozen = _freeze_prefix_bindings(self.prefix_bindings)
        if frozen is not self.prefix_bindings:
            object.__setattr__(self, "prefix_bindings", frozen)

    def __eq__(self, other: object) -> bool:
        # FIX-R1: an immutable mapping compares unequal to a plain dict, so compare
        # field-by-field with mappings normalised to plain dicts. A frozen identity
        # must still equal an equal-content dict-backed one. Never raises: every
        # field is a validated scalar/sentinel by construction.
        if not isinstance(other, ConceptIdentity):
            return NotImplemented
        return _identity_field_tuple(self) == _identity_field_tuple(other)

    def __hash__(self) -> int:
        return hash(_identity_field_tuple(self))

    def issues(self) -> Tuple[ConceptReasonCode, ...]:
        out: List[ConceptReasonCode] = []
        # FIX-S: a non-string field snapshot is an invalid sentinel. Refuse it with
        # the field's existing malformed-value code and skip all downstream parsing
        # (which assumes a string), so malformed input never reaches a parser.
        qname_ok = self.qname is not _INVALID
        namespace_ok = self.namespace is not _INVALID
        taxonomy_ok = self.taxonomy is not _INVALID
        if not qname_ok:
            out.append(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)
        if not namespace_ok:
            out.append(ConceptReasonCode.NAMESPACE_INVALID)
        if not taxonomy_ok:
            out.append(ConceptReasonCode.TAXONOMY_IDENTITY_MISSING)
        # A non-string version (list/dict/int/object) is malformed, not "mismatched".
        if self.taxonomy_version is _INVALID:
            out.append(ConceptReasonCode.TAXONOMY_VERSION_MISMATCH)
        # FIX-R1: a malformed bindings container / non-string / blank binding is
        # refused up front with a stable code — never trusted partially, never
        # raised.
        if self.prefix_bindings is _INVALID_BINDINGS:
            out.append(ConceptReasonCode.PREFIX_BINDING_INVALID)
        if qname_ok:
            # FIX-M: prove the QName belongs to the declared namespace. An expanded
            # QName's embedded URI must equal ``self.namespace``; a prefix QName
            # needs an explicit prefix binding. No branch skips namespace validation.
            out.extend(_qname_namespace_codes(self.qname, self.namespace))
            out.extend(_prefix_binding_codes(
                self.qname, self.taxonomy, self.namespace, self.prefix_bindings))

        # FIX-C: strict namespace validation + taxonomy binding.
        parsed = _parse_namespace(self.namespace) if namespace_ok else None
        if namespace_ok and parsed is None:
            out.append(ConceptReasonCode.NAMESPACE_INVALID)
        elif parsed is not None:
            if parsed.scheme not in ("http", "https"):
                out.append(ConceptReasonCode.NAMESPACE_SCHEME_INVALID)
            if not parsed.host:
                out.append(ConceptReasonCode.NAMESPACE_HOST_INVALID)

        if not taxonomy_ok or _blank(self.taxonomy):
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
                    # FIX-H: namespace year must bind to the declared version. A
                    # non-string version sentinel was already refused above; skip
                    # it here so a single malformed field never yields a duplicate,
                    # secondary code (deterministic across input ordering).
                    if self.taxonomy_version is not _INVALID:
                        out.extend(_namespace_version_binding(
                            self.namespace, self.taxonomy_version, require_declared=True))

        if self.is_extension is _INVALID:
            out.append(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)
        if self.source_evidence_id is _INVALID or not _is_str(self.source_evidence_id) or _blank(self.source_evidence_id):
            out.append(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)
        elif self.source_sha256 is _INVALID or not _is_str(self.source_sha256) or not _is_sha256(self.source_sha256):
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

    @property
    def qname_form(self) -> Optional[str]:
        """FIX-M: ``"expanded"`` or ``"prefix"`` (``None`` if malformed)."""
        return _qname_form(self.qname)

    def qname_binding_evidence(self) -> Dict[str, Any]:
        """FIX-M / FIX-R2: auditable QName↔namespace binding evidence.

        Records, per QName form, the namespace URI the resolver *actually* used to
        prove the binding and where that proof came from — derived only from the
        stored (immutable) identity, never re-read from mutable caller data.

        * **expanded** — the URI embedded in the QName; ``binding_source =
          "expanded_qname"``; the embedded URI is authoritative and never replaced.
        * **standard prefix** — the authoritative registry namespace URI;
          ``binding_source = "standard_registry"``. A caller-supplied binding that
          *agrees* is recorded separately as ``explicit_corroboration`` (the
          registry remains authoritative). A conflicting binding is surfaced with
          both the expected registry namespace and the conflicting explicit one.
        * **extension prefix** — the explicitly supplied binding;
          ``binding_source = "explicit_prefix_binding"``. When it is missing,
          ``binding_source = None`` and no namespace is manufactured.
        """
        form = _qname_form(self.qname)
        # FIX-S: a malformed (sentinel) field serialises to null so the evidence is
        # always JSON-safe and deterministic; the identity is already refused by
        # issues() when any of these is malformed.
        evidence: Dict[str, Any] = {
            "qname": None if self.qname is _INVALID else self.qname,
            "qname_form": form,
            "namespace": None if self.namespace is _INVALID else self.namespace,
            "prefix": self.prefix,
            "local_name": self.local_name,
        }
        if form == "expanded":
            embedded = _expanded_qname_namespace(self.qname)
            evidence["qname_namespace_uri"] = embedded
            evidence["effective_namespace"] = embedded
            evidence["binding_source"] = "expanded_qname"
            evidence["prefix_binding"] = None
            return evidence

        if form == "prefix":
            prefix = self.prefix
            supplied = None
            if isinstance(self.prefix_bindings, Mapping):
                supplied = self.prefix_bindings.get(prefix)
            evidence["qname_namespace_uri"] = None
            evidence["prefix_binding"] = {"prefix": prefix, "namespace": supplied}

            # FIX-S: the sentinel is not hashable; treat a malformed taxonomy as
            # "not standard" so evidence generation never raises.
            taxonomy_standard = (
                _is_str(self.taxonomy) and self.taxonomy in _STANDARD_TAXONOMIES)
            standard = (taxonomy_standard
                        and _is_standard_namespace(self.namespace, self.taxonomy))
            if standard:
                # Registry is authoritative; record the actual registry namespace.
                evidence["effective_namespace"] = self.namespace
                evidence["registry_namespace"] = self.namespace
                evidence["binding_source"] = "standard_registry"
                if supplied is not None:
                    if supplied == self.namespace:
                        evidence["explicit_corroboration"] = supplied
                    else:
                        evidence["explicit_conflict"] = {
                            "expected_registry_namespace": self.namespace,
                            "conflicting_explicit_namespace": supplied,
                        }
            else:
                # Extension / unknown: only an explicit binding can prove it.
                evidence["effective_namespace"] = supplied
                evidence["registry_namespace"] = None
                evidence["binding_source"] = (
                    "explicit_prefix_binding" if supplied is not None else None)
            return evidence

        # Malformed QName: nothing can be proven.
        evidence["qname_namespace_uri"] = None
        evidence["effective_namespace"] = None
        evidence["binding_source"] = None
        evidence["prefix_binding"] = None
        return evidence

    def as_dict(self) -> Dict[str, Any]:
        # FIX-R1 / FIX-S: always a fresh, independent, JSON-safe copy. Sentinel
        # fields (a malformed runtime value replaced at construction) serialise to
        # null so the result is always JSON-safe; mutating the return never affects
        # this identity (and the frozen proxy is copied).
        bindings = self.prefix_bindings
        if isinstance(bindings, Mapping):
            bindings = dict(bindings)
        elif bindings is _INVALID_BINDINGS:
            bindings = "invalid"
        else:
            bindings = None

        def scalar(value: Any) -> Any:
            return None if value is _INVALID else value

        return {
            "qname": scalar(self.qname),
            "qname_form": _qname_form(self.qname),
            "namespace": scalar(self.namespace),
            "taxonomy": scalar(self.taxonomy),
            "is_extension": scalar(self.is_extension),
            "taxonomy_version": scalar(self.taxonomy_version),
            "prefix_bindings": bindings,
            "source_evidence_id": scalar(self.source_evidence_id),
            "source_sha256": scalar(self.source_sha256),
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
    #: FIX-M: explicit prefix→namespace-URI bindings for prefix QNames.
    prefix_bindings: Optional[Mapping[str, str]] = None

    def __post_init__(self) -> None:
        # FIX-T: snapshot ``taxonomy_version`` to an exact ``str``/``None`` or the
        # ``_INVALID`` sentinel at construction. No caller reference is retained
        # and no value is coerced via ``str()``: a list/dict/int/bool/float/object
        # (or hostile ``str`` subclass) can never masquerade as a version. The
        # failure is reported by :meth:`issues`, never raised here.
        object.__setattr__(
            self, "taxonomy_version", _freeze_optional_str(self.taxonomy_version))

    def issues(self) -> Tuple[ConceptReasonCode, ...]:
        out: List[ConceptReasonCode] = []
        if not _is_str(self.qname) or _split_qname(self.qname) is None:
            out.append(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)
        if not _is_str(self.namespace) or _parse_namespace(self.namespace) is None:
            out.append(ConceptReasonCode.NAMESPACE_INVALID)
        # FIX-M: the QName must belong to the declared namespace. An expanded
        # QName's embedded URI must equal ``namespace``. Prefix-binding checks
        # (registry-vs-extension) are applied to a *source* identity/definition
        # only; a target's standard-taxonomy identity is adjudicated by FIX-G so
        # its specific reason codes are preserved, and a non-standard target is
        # refused by EXTENSION_TO_STANDARD_UNPROVEN.
        if _is_str(self.qname) and _split_qname(self.qname) is not None:
            out.extend(_qname_namespace_codes(self.qname, self.namespace))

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

        # taxonomy_version — FIX-T: a malformed (non-string) version is refused
        # outright (never coerced), and a standard taxonomy additionally requires
        # a version to be present.
        if self.taxonomy_version is _INVALID:
            out.append(ConceptReasonCode.CONCEPT_DEFINITION_INVALID)
        elif _is_str(self.taxonomy) and self.taxonomy in _STANDARD_TAXONOMIES:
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
            # FIX-T: a malformed version sentinel serialises to null so the result
            # is always JSON-safe; it is already refused by issues().
            "taxonomy_version": (None if self.taxonomy_version is _INVALID
                                 else self.taxonomy_version),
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

    FIX-J: ``target_taxonomy_version`` is the standard-taxonomy version the rule
    explicitly licenses on the *target* side. For an extension→standard mapping
    it is mandatory and must equal the target definition's version — a rule with
    no target-version scope may not silently authorise an arbitrary target
    version.
    """

    rule_id: str
    version: str
    source_qname: str
    target_qname: str
    taxonomy: str
    taxonomy_version: Optional[str] = None
    rationale: str = ""
    target_taxonomy_version: Optional[str] = None
    #: FIX-N: explicit source-side extension scope. For an extension source the
    #: rule must bind the exact source namespace and declare whether it applies to
    #: a single source taxonomy version or is explicitly version-independent.
    source_namespace: Optional[str] = None
    source_version_independent: bool = False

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
        if self.target_taxonomy_version is not None and not _is_str(self.target_taxonomy_version):
            out.append(ConceptReasonCode.MAPPING_RULE_INVALID)
        # FIX-N: scope metadata must be well-formed when present.
        if self.source_namespace is not None and not _is_str(self.source_namespace):
            out.append(ConceptReasonCode.MAPPING_RULE_INVALID)
        if not isinstance(self.source_version_independent, bool):
            out.append(ConceptReasonCode.MAPPING_RULE_INVALID)
        return tuple(dict.fromkeys(out))

    def as_dict(self) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "version": self.version,
            "source_qname": self.source_qname,
            "target_qname": self.target_qname,
            "taxonomy": self.taxonomy,
            "taxonomy_version": self.taxonomy_version,
            "target_taxonomy_version": self.target_taxonomy_version,
            "source_namespace": self.source_namespace,
            "source_version_independent": self.source_version_independent,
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
# FIX-L: deep immutability for nested audit evidence
# ---------------------------------------------------------------------------
def _deep_freeze(obj: Any) -> Any:
    """Recursively convert dict/list to immutable, JSON-ordered structures.

    Dicts become :class:`types.MappingProxyType` (read-only views) and lists
    become tuples, so no caller can mutate stored audit evidence through any
    nested level. Scalars pass through unchanged.
    """
    if isinstance(obj, dict):
        return MappingProxyType({k: _deep_freeze(v) for k, v in obj.items()})
    if isinstance(obj, (list, tuple)):
        return tuple(_deep_freeze(v) for v in obj)
    return obj


def _deep_thaw(obj: Any) -> Any:
    """Recursively convert immutable structures back to plain JSON-safe types."""
    if isinstance(obj, Mapping):
        return {k: _deep_thaw(v) for k, v in obj.items()}
    if isinstance(obj, tuple):
        return [_deep_thaw(v) for v in obj]
    return obj


# ---------------------------------------------------------------------------
# FIX-F / FIX-K / FIX-L: Mapping decision — final, auditable, immutable result
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MappingDecision:
    """The outcome of resolving one concept, with full audit evidence.

    Records the source identity, the *actual attribute values* of the source and
    target definitions that were compared, the exact rule (id, version,
    taxonomy, taxonomy version, rationale), per-field status, reason codes and a
    stable fingerprint. Serialization is deterministic and contains no
    unserializable runtime objects.

    FIX-L: nested evidence is deep-frozen at construction (``__post_init__``), so
    callers cannot mutate stored definitions/rule/candidates through any nested
    level. ``as_dict()`` returns a fresh, independent, JSON-safe copy.

    FIX-K: an ``AMBIGUOUS`` decision retains *every* licensed candidate, its
    definition, and every licensing rule — never a first-picked one — so the
    ambiguity is fully auditable.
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
    # FIX-K: full ambiguity evidence (empty for unambiguous decisions).
    candidate_qnames: Tuple[str, ...] = ()
    candidate_definitions: Tuple[Dict[str, Any], ...] = ()
    licensing_rules: Tuple[Dict[str, Any], ...] = ()

    def __post_init__(self) -> None:
        # Deep-freeze every nested evidence structure (FIX-L).
        object.__setattr__(self, "source_definition", _deep_freeze(self.source_definition))
        object.__setattr__(self, "target_definition", _deep_freeze(self.target_definition))
        object.__setattr__(self, "rule", _deep_freeze(self.rule))
        object.__setattr__(self, "candidate_definitions", _deep_freeze(self.candidate_definitions))
        object.__setattr__(self, "licensing_rules", _deep_freeze(self.licensing_rules))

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

    def binding_evidence(self) -> Dict[str, Any]:
        """FIX-M/FIX-N: deterministic audit view of QName and rule scope binding.

        Gathered from the stored source identity, rule and target-definition
        snapshots so it is present for refusals too (never only on success).
        """
        rule = _deep_thaw(self.rule) if self.rule is not None else None
        tgt = _deep_thaw(self.target_definition) if self.target_definition is not None else None
        source_scope = None
        target_authorization = None
        if isinstance(rule, Mapping):
            source_scope = {
                "taxonomy": rule.get("taxonomy"),
                "taxonomy_version": rule.get("taxonomy_version"),
                "source_namespace": rule.get("source_namespace"),
                "source_version_independent": rule.get("source_version_independent"),
            }
            target_authorization = {
                "rule_id": rule.get("rule_id"),
                "rule_version": rule.get("version"),
                "target_taxonomy_version": rule.get("target_taxonomy_version"),
                "target_taxonomy": (tgt or {}).get("taxonomy") if isinstance(tgt, Mapping) else None,
                "target_taxonomy_version_resolved": (
                    (tgt or {}).get("taxonomy_version") if isinstance(tgt, Mapping) else None),
            }
        return {
            "qname_binding": self.source.qname_binding_evidence(),
            "source_scope": source_scope,
            "target_authorization": target_authorization,
        }

    def as_dict(self) -> Dict[str, Any]:
        """Return a fresh, independent, JSON-safe copy of the audit evidence."""
        return {
            "source": self.source.as_dict(),
            "status": self.status.value,
            "target_qname": self.target_qname,
            "source_definition": _deep_thaw(self.source_definition),
            "target_definition": _deep_thaw(self.target_definition),
            "rule": _deep_thaw(self.rule),
            "binding_evidence": self.binding_evidence(),
            "field_status": [list(p) for p in sorted(self.field_status)],
            "checked_attributes": sorted(set(self.checked_attributes)),
            "missing_attributes": sorted(set(self.missing_attributes)),
            "not_applicable_attributes": sorted(set(self.not_applicable_attributes)),
            "reason_codes": sorted({c.value for c in self.reason_codes}),
            "detail": self.detail,
            "candidate_qnames": list(self.candidate_qnames),
            "candidate_definitions": _deep_thaw(self.candidate_definitions),
            "licensing_rules": _deep_thaw(self.licensing_rules),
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
    candidate_qnames: Tuple[str, ...] = (),
    candidate_definitions: Tuple[ConceptDefinition, ...] = (),
    licensing_rules: Tuple[MappingRule, ...] = (),
) -> MappingDecision:
    return MappingDecision(
        source=source,
        status=MappingStatus.AMBIGUOUS,
        source_definition=_def_snapshot(source_definition),
        field_status=field_status,
        reason_codes=tuple(dict.fromkeys(codes)),
        detail=detail,
        candidate_qnames=tuple(sorted(candidate_qnames)),
        candidate_definitions=tuple(
            d.as_dict() for d in sorted(candidate_definitions, key=lambda c: c.qname)),
        licensing_rules=tuple(
            r.as_dict() for r in sorted(
                licensing_rules,
                key=lambda r: (r.rule_id, r.version, r.target_qname,
                               r.taxonomy_version or "", r.target_taxonomy_version or ""))),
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
    # silently reused across versions). FIX-T: this is an exact comparison on
    # validated values — never a ``str()`` coercion. A malformed definition
    # version is refused as CONCEPT_DEFINITION_INVALID (the identity version is
    # already a validated str/None by FIX6).
    checked.append("taxonomy_version")
    def_version = src_def.taxonomy_version
    if def_version is not None and not _is_str(def_version):
        codes.append(ConceptReasonCode.CONCEPT_DEFINITION_INVALID)
    elif src_id.taxonomy_version is not None or def_version is not None:
        if src_id.taxonomy_version != def_version:
            codes.append(ConceptReasonCode.IDENTITY_DEFINITION_VERSION_MISMATCH)

    # FIX-H / FIX-T: the definition's namespace year must bind to its declared
    # version (a year-bearing standard namespace cannot disagree with the
    # definition); a malformed version is refused as a malformed definition.
    codes.extend(_namespace_version_binding(
        src_def.namespace, src_def.taxonomy_version,
        malformed_code=ConceptReasonCode.CONCEPT_DEFINITION_INVALID))

    # FIX-M / FIX-O: each QName must belong to its declared namespace. An expanded
    # QName's embedded URI must equal the namespace; a prefix QName must bind
    # deterministically (registry for standard taxonomies, explicit binding for
    # extension/unknown ones — mandatory there). The source *definition* shares the
    # identity's QName and namespace (proven above), so when it carries no binding
    # of its own it is proven by the identity's binding rather than demanding a
    # duplicate.
    for obj in (src_id, src_def):
        bindings = obj.prefix_bindings
        if obj is src_def and bindings is None:
            bindings = src_id.prefix_bindings
        codes.extend(_qname_namespace_codes(obj.qname, obj.namespace))
        codes.extend(_prefix_binding_codes(
            obj.qname, obj.taxonomy, obj.namespace, bindings))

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

    # taxonomy_version — required both sides for standard taxonomies; mismatch
    # fatal. FIX-T: comparison is on validated values, never ``str()``-coerced.
    # A malformed (non-string) version is refused as CONCEPT_DEFINITION_INVALID
    # and can never compare equal to a valid one.
    checked.append("taxonomy_version")
    src_ver, tgt_ver = src.taxonomy_version, tgt.taxonomy_version
    src_bad = src_ver is not None and not _is_str(src_ver)
    tgt_bad = tgt_ver is not None and not _is_str(tgt_ver)
    status["taxonomy_version"] = "src=%s,tgt=%s" % (
        "invalid" if src_bad else ("present" if not _blank(src_ver) else "missing"),
        "invalid" if tgt_bad else ("present" if not _blank(tgt_ver) else "missing"),
    )
    if require_version:
        if src_bad or tgt_bad:
            codes.append(ConceptReasonCode.CONCEPT_DEFINITION_INVALID)
        elif _blank(src_ver) or _blank(tgt_ver):
            codes.append(ConceptReasonCode.TAXONOMY_VERSION_MISSING)
        elif src_ver != tgt_ver:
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
        # FIX-N: for an extension source the source-version scope is owned by
        # FIX-N (which understands explicit version-independence), not FIX-D.
        if src_id.taxonomy_version is not None and not src_id.is_extension:
            if _blank(r.taxonomy_version):
                codes.append(ConceptReasonCode.TAXONOMY_VERSION_MISSING)
            # FIX-T: exact comparison on validated strings — no str() coercion, so
            # a malformed rule version can never match a valid source version.
            elif not _is_str(r.taxonomy_version) or r.taxonomy_version != src_id.taxonomy_version:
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
        signatures = {
            (g.version, g.target_qname, g.taxonomy_version, g.target_taxonomy_version,
             g.source_namespace, g.source_version_independent)
            for g in group
        }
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
    # FIX-K: retain every licensed candidate, its definition and every rule, so
    # the ambiguity is fully auditable (never a first-picked candidate).
    if len(licensed_targets) > 1:
        return _ambiguous(
            src_id,
            [ConceptReasonCode.MULTIPLE_CANDIDATES, ConceptReasonCode.AMBIGUOUS_MAPPING],
            detail=f"rule(s) license {len(licensed_targets)} distinct targets: {licensed_targets}",
            source_definition=src_def,
            candidate_qnames=tuple(licensed_targets),
            candidate_definitions=tuple(defs_by_qname[t] for t in licensed_targets),
            licensing_rules=tuple(
                r for r in matched_rules if r.target_qname in licensed_targets),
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
    # FIX-G: the target taxonomy identity is mandatory — it may not be omitted,
    # blank, malformed, or disagree with the resolved namespace / QName prefix.
    tgt_tax_codes = _target_taxonomy_codes(tgt_def, resolved_tgt)
    if tgt_tax_codes:
        return _refuse(
            src_id,
            tgt_tax_codes,
            detail="target taxonomy identity missing or inconsistent with its namespace",
            source_definition=src_def,
            target_definition=tgt_def,
        )
    # FIX-D / FIX-Q: the target definition must declare a taxonomy version, but a
    # source/target version *equality* is only meaningful when both sides belong to
    # the same taxonomy identity (a standard source). For an extension→standard
    # mapping the source version (extension taxonomy) and target version (standard
    # taxonomy) are distinct axes: each is authorised by its own rule scope —
    # FIX-N/FIX-P for the source, FIX-J ``target_taxonomy_version`` for the target —
    # so they must not be forced equal. FIX-H below still binds the target version
    # to its own namespace year.
    # FIX-T: a malformed (non-string) target version is refused as a malformed
    # definition, never coerced. This must precede the missing-version check so a
    # list/dict/int is reported as malformed rather than merely "missing".
    if tgt_def.taxonomy_version is not None and not _is_str(tgt_def.taxonomy_version):
        return _refuse(
            src_id,
            [ConceptReasonCode.CONCEPT_DEFINITION_INVALID],
            detail="target definition taxonomy version is malformed",
            source_definition=src_def,
            target_definition=tgt_def,
        )
    if _blank(tgt_def.taxonomy_version):
        return _refuse(
            src_id,
            [ConceptReasonCode.TAXONOMY_VERSION_MISSING],
            detail="target definition lacks a taxonomy version",
            source_definition=src_def,
            target_definition=tgt_def,
        )
    if not src_id.is_extension and src_id.taxonomy_version is not None:
        # FIX-T: exact comparison on validated strings — no str() coercion.
        if tgt_def.taxonomy_version != src_id.taxonomy_version:
            return _refuse(
                src_id,
                [ConceptReasonCode.TAXONOMY_VERSION_MISMATCH],
                detail="target definition taxonomy version differs from source identity",
                source_definition=src_def,
                target_definition=tgt_def,
            )

    # FIX-H / FIX-T: the target definition's namespace year must bind to its
    # declared version (a year-bearing standard namespace cannot disagree). A
    # malformed version is refused as a malformed definition.
    tgt_ns_codes = _namespace_version_binding(
        tgt_def.namespace, tgt_def.taxonomy_version,
        malformed_code=ConceptReasonCode.CONCEPT_DEFINITION_INVALID)
    if tgt_ns_codes:
        return _refuse(
            src_id,
            tgt_ns_codes,
            detail="target definition namespace version disagrees with its declared version",
            source_definition=src_def,
            target_definition=tgt_def,
        )

    # FIX-J: an extension→standard mapping's target version must be *explicitly
    # licensed by the rule*. The rule's target_taxonomy_version must be present
    # and equal the target definition's version — a rule without a target-version
    # scope may not silently authorise an arbitrary target taxonomy version.
    if src_id.is_extension and not _extension_target_version_licensed(
            matched_rules, target_qname, tgt_def):
        return _refuse(
            src_id,
            [ConceptReasonCode.RULE_TARGET_VERSION_UNSCOPED],
            detail="extension rule does not explicitly license the target taxonomy version",
            source_definition=src_def,
            target_definition=tgt_def,
        )

    # FIX-N: an extension source rule must explicitly license the *source* scope —
    # the exact source namespace and (where present) the source taxonomy version.
    # A generic rule with no source scope may not silently authorise all versions.
    if src_id.is_extension:
        scope_codes, scope_rule = _extension_source_scope_codes(matched_rules, src_id)
        if scope_codes:
            return _refuse(
                src_id,
                scope_codes,
                detail="extension rule does not explicitly license the source scope",
                source_definition=src_def,
                target_definition=tgt_def,
                rule=scope_rule,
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

    # Step 8 — accept. Deterministic rule selection. For an extension the
    # recorded rule is the one that explicitly licenses the target version
    # (FIX-J), so the audit evidence names the rule that actually authorised it.
    candidate_licensors = [r for r in matched_rules if r.target_qname == target_qname]
    if src_id.is_extension:
        # FIX-T: exact string comparison on validated values (tgt_def version is a
        # plain str here; a malformed rule version cannot match).
        version_scoped = [
            r for r in candidate_licensors
            if _is_str(r.target_taxonomy_version)
            and not _blank(r.target_taxonomy_version)
            and r.target_taxonomy_version.strip() == tgt_def.taxonomy_version.strip()
        ]
        candidate_licensors = version_scoped or candidate_licensors
    licensing = sorted(
        candidate_licensors,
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
    prefix_bindings: Optional[Mapping[str, str]] = None,
) -> Tuple[Optional[ConceptIdentity], Tuple[str, ...]]:
    """Build a :class:`ConceptIdentity` from an M2 ``FilingFactObservation``.

    FIX-E: this refuses to operate on anything but a real
    :class:`data.filing_facts.FilingFactObservation` with a real
    :class:`data.filing_facts.SecProvenance`. It does not duck-type, and it does
    not coerce ``is_extension`` with ``bool()``. M2's complete ``.issues()`` gate
    (availability + provenance + amendment) stays authoritative: if M2 reports any
    issue, or raises, or returns something other than a tuple of
    ``FilingFactIssue``, the bridge refuses.

    M2's provenance optionally carries a taxonomy id but not the namespace URI or
    taxonomy version; the caller supplies those from the taxonomy layer, and they
    are validated here. When M2 provenance *does* carry a taxonomy, it is bound to
    the caller's taxonomy (FIX-I) — a conflict refuses.

    FIX-O: an extension concept's prefix QName cannot be proven from the prefix
    text alone. The caller must supply an explicit ``prefix_bindings`` mapping
    (``{prefix: namespace-uri}``) that binds the QName's prefix to the declared
    namespace; a missing binding fails closed (``PREFIX_BINDING_MISSING``) rather
    than being manufactured. An expanded QName carries its own URI and needs no
    binding.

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

    # FIX-I: bind M2 provenance taxonomy to the caller-supplied taxonomy. Caller
    # parameters can never override a conflicting M2 provenance value.
    prov_tax_codes = _provenance_taxonomy_codes(prov, taxonomy)
    if prov_tax_codes:
        return _fail(*prov_tax_codes)

    qname = concept if ":" in concept else f"{taxonomy}:{concept}"
    if _split_qname(qname) is None:
        return _fail(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)
    # FIX-O: reject a malformed bindings container up front.
    if prefix_bindings is not None and not isinstance(prefix_bindings, Mapping):
        return _fail(ConceptReasonCode.PREFIX_BINDING_INVALID)
    # FIX-M / FIX-O: prove the reconstructed QName belongs to the caller-supplied
    # namespace. An expanded QName's embedded URI must equal it; a prefix QName
    # must bind deterministically — the standard-taxonomy registry for a standard
    # taxonomy, or the caller-supplied explicit binding for an extension concept.
    # A prefix is never trusted without a proven binding.
    qn_codes = _qname_namespace_codes(qname, namespace)
    qn_codes += _prefix_binding_codes(qname, taxonomy, namespace, prefix_bindings)
    if qn_codes:
        return _fail(*qn_codes)

    identity = ConceptIdentity(
        qname=qname,
        namespace=namespace,
        taxonomy=taxonomy,
        is_extension=is_extension,
        taxonomy_version=taxonomy_version,
        prefix_bindings=dict(prefix_bindings) if isinstance(prefix_bindings, Mapping) else None,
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
