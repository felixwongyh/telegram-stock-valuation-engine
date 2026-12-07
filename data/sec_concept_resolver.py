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
  checks, merge amendments with originals, or assume a fact is public. Those
  behaviours live entirely in M2 and are untouched.
* It never lets name / label similarity, value equality, "industry convention", a
  single sample, or a guessed synonym establish a mapping. Those may only surface
  *candidate* concepts for a human to consider; they are never sufficient on
  their own.

Design discipline (mirrors M2)
------------------------------
* **Fail-closed** — a mapping is only ``EXACT`` or ``ACCEPTED`` when the full
  structural evidence agrees; anything missing, conflicting or unprovable is
  ``AMBIGUOUS`` or ``REFUSED`` with a stable reason code, never a success.
* **Evidence-bearing** — every decision records the source concept, its
  namespace/taxonomy, the rule that produced it, the structural attributes that
  were checked, and *why* it was accepted or refused. A bare normalised string is
  never the output.
* **Deterministic** — results depend only on the content of the inputs, never on
  dict/set iteration order or on the order candidates happen to be supplied.
* **Offline & dependency-free** — standard library only. No network, no
  valuation imports. The resolver is a pure function over caller-supplied
  evidence, which keeps the test suite deterministic and the module reusable.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional, Tuple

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

    # --- definition / structure ------------------------------------------
    CONCEPT_DEFINITION_MISSING = "CONCEPT_DEFINITION_MISSING"
    CONCEPT_DEFINITION_INVALID = "CONCEPT_DEFINITION_INVALID"
    PERIOD_TYPE_MISSING = "PERIOD_TYPE_MISSING"
    PERIOD_TYPE_MISMATCH = "PERIOD_TYPE_MISMATCH"
    UNIT_INCOMPATIBLE = "UNIT_INCOMPATIBLE"
    BALANCE_ATTRIBUTE_CONFLICT = "BALANCE_ATTRIBUTE_CONFLICT"
    DIMENSION_MISMATCH = "DIMENSION_MISMATCH"
    TAXONOMY_VERSION_MISMATCH = "TAXONOMY_VERSION_MISMATCH"
    DATA_TYPE_INCOMPATIBLE = "DATA_TYPE_INCOMPATIBLE"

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


# ---------------------------------------------------------------------------
# Small validators (local, so M3 does not depend on M2 internals)
# ---------------------------------------------------------------------------
def _blank(x: Any) -> bool:
    return x is None or not str(x).strip()


def _is_str(x: Any) -> bool:
    return isinstance(x, str)


def _canonical_hash(obj: Any) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def _norm_namespace(ns: Any) -> Optional[str]:
    """Return a canonical namespace URI, or ``None`` if it is unusable.

    A namespace must be a non-blank string that contains a ``:`` (i.e. looks like
    a URI such as ``http://fasb.org/us-gaap/2023``). A bare prefix like
    ``us-gaap`` is *not* a namespace and is refused — treating a prefix as a
    namespace is how different taxonomies get silently conflated.
    """
    if not _is_str(ns):
        return None
    s = ns.strip()
    if not s or ":" not in s:
        return None
    return s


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
        if not ns or not local:
            return None
        return ns, local
    if ":" not in s:
        return None
    prefix, _, local = s.partition(":")
    if not prefix or not local:
        return None
    return prefix, local


# ---------------------------------------------------------------------------
# Concept identity — the raw concept as it appears in the filing
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ConceptIdentity:
    """The raw concept being mapped, with its taxonomy identity preserved.

    ``qname`` is the concept QName (``us-gaap:Revenues``). ``namespace`` is the
    namespace URI. ``taxonomy`` is the human taxonomy id (``us-gaap`` /
    ``dei`` / an issuer extension namespace). ``taxonomy_version`` is optional
    because not every payload exposes it, but when two sides both carry a version
    they must agree (see :class:`ConceptDefinition`).
    """

    qname: str
    namespace: str
    taxonomy: str
    is_extension: bool = False
    taxonomy_version: Optional[str] = None
    #: Provenance: the SEC evidence this identity was read from. Must resolve to
    #: the M2 fact this mapping is about.
    source_evidence_id: Optional[str] = None
    source_sha256: Optional[str] = None

    def issues(self) -> Tuple[ConceptReasonCode, ...]:
        out: List[ConceptReasonCode] = []
        # Runtime types are validated explicitly — a non-string qname/namespace
        # must fail closed, never be coerced by str().
        if not _is_str(self.qname):
            out.append(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)
        elif _split_qname(self.qname) is None:
            out.append(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)
        if not _is_str(self.namespace) or _norm_namespace(self.namespace) is None:
            out.append(ConceptReasonCode.NAMESPACE_INVALID)
        if not _is_str(self.taxonomy) or _blank(self.taxonomy):
            out.append(ConceptReasonCode.TAXONOMY_IDENTITY_MISSING)
        if not isinstance(self.is_extension, bool):
            out.append(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)
        # Provenance must be present and well-formed; a mapping with no traceable
        # evidence is not a mapping.
        if not _is_str(self.source_evidence_id) or _blank(self.source_evidence_id):
            out.append(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)
        elif not _is_str(self.source_sha256) or not _is_sha256(self.source_sha256):
            out.append(ConceptReasonCode.MAPPING_PROVENANCE_INVALID)
        return tuple(dict.fromkeys(out))

    @property
    def local_name(self) -> Optional[str]:
        parts = _split_qname(self.qname)
        return parts[1] if parts else None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "qname": self.qname,
            "namespace": self.namespace,
            "taxonomy": self.taxonomy,
            "is_extension": bool(self.is_extension),
            "taxonomy_version": self.taxonomy_version,
            "source_evidence_id": self.source_evidence_id,
            "source_sha256": self.source_sha256,
        }


def _is_sha256(x: Any) -> bool:
    if not _is_str(x) or len(x) != 64:
        return False
    return all(c in "0123456789abcdef" for c in x)


#: Namespace URI fragments that identify a *standard* taxonomy (US-GAAP, SRT,
#: DEI). A concept outside these is treated as an issuer extension. Kept
#: deliberately narrow: a namespace not recognised here is never assumed standard.
_STANDARD_NAMESPACE_MARKERS: Tuple[str, ...] = (
    "fasb.org/us-gaap",
    "fasb.org/srt",
    "xbrl.sec.gov/dei",
    "sec.gov/dei",
)


def _is_standard_namespace(ns: Any) -> bool:
    """True only for a recognised standard-taxonomy namespace URI."""
    norm = _norm_namespace(ns)
    if norm is None:
        return False
    return any(marker in norm for marker in _STANDARD_NAMESPACE_MARKERS)


# ---------------------------------------------------------------------------
# Concept definition — taxonomy definition and structural attributes
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ConceptDefinition:
    """The structural meaning of a concept, as declared by its taxonomy.

    These are the attributes that actually decide whether two concepts can be the
    same thing. A mapping that cannot verify them is refused; it is never assumed
    from the name.
    """

    qname: str
    namespace: str
    taxonomy_version: Optional[str] = None
    #: ``instant`` or ``duration`` — never inferred from the name.
    period_type: Optional[str] = None
    #: XBRL balance: ``debit`` / ``credit`` / ``None`` where not applicable.
    balance: Optional[str] = None
    #: XBRL item type, e.g. ``monetaryItemType``, ``sharesItemType``.
    data_type: Optional[str] = None
    #: The unit(s) the concept is declared/observed in.
    unit: Optional[str] = None
    #: Dimension signature: sorted ``(axis, member)`` pairs. ``()`` means
    #: un-dimensioned (consolidated). Two definitions are dimension-compatible
    #: only when these signatures match exactly.
    dimensions: Tuple[Tuple[str, str], ...] = ()
    #: Optional human-readable definition/documentation, used only as supporting
    #: evidence — never as the deciding factor.
    documentation: Optional[str] = None

    def issues(self) -> Tuple[ConceptReasonCode, ...]:
        out: List[ConceptReasonCode] = []
        if not _is_str(self.qname) or _split_qname(self.qname) is None:
            out.append(ConceptReasonCode.CONCEPT_QNAME_MALFORMED)
        if not _is_str(self.namespace) or _norm_namespace(self.namespace) is None:
            out.append(ConceptReasonCode.NAMESPACE_INVALID)
        if self.period_type is None:
            out.append(ConceptReasonCode.PERIOD_TYPE_MISSING)
        elif not _is_str(self.period_type) or self.period_type not in (
                PeriodType.INSTANT.value, PeriodType.DURATION.value):
            out.append(ConceptReasonCode.CONCEPT_DEFINITION_INVALID)
        # ``dimensions`` must be a tuple of (axis, member) string pairs. A
        # malformed dimension container is refused rather than silently ignored,
        # because ignoring dimensions is exactly how dimensioned and consolidated
        # facts get wrongly merged.
        if not isinstance(self.dimensions, tuple):
            out.append(ConceptReasonCode.DIMENSION_MISMATCH)
        else:
            for pair in self.dimensions:
                if (not isinstance(pair, tuple) or len(pair) != 2
                        or not _is_str(pair[0]) or not _is_str(pair[1])):
                    out.append(ConceptReasonCode.DIMENSION_MISMATCH)
                    break
        return tuple(dict.fromkeys(out))

    @property
    def dimension_signature(self) -> Tuple[Tuple[str, str], ...]:
        # Sorted so two dimensionally-identical definitions compare equal
        # regardless of the order the pairs were supplied in.
        return tuple(sorted((str(a), str(m)) for a, m in self.dimensions))

    def as_dict(self) -> Dict[str, Any]:
        return {
            "qname": self.qname,
            "namespace": self.namespace,
            "taxonomy_version": self.taxonomy_version,
            "period_type": self.period_type,
            "balance": self.balance,
            "data_type": self.data_type,
            "unit": self.unit,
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
    and label equality are never rules. The rule records the taxonomy it was
    authored against so a version drift is detectable rather than silent.
    """

    rule_id: str
    version: str
    source_qname: str
    target_qname: str
    #: Taxonomy id the rule was authored for (e.g. ``us-gaap``).
    taxonomy: str
    #: Optional taxonomy version the rule was authored against.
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
    """The evidence a mapping decision is built from.

    ``source_identity`` is the raw concept; ``source_definition`` its structural
    meaning. ``target_candidates`` are the *definitions* of concepts the rule(s)
    propose (plus any explicitly-supplied candidates). ``rules`` are the versioned
    rules being applied. ``label_hints`` are recorded but never decisive.
    """

    source_identity: ConceptIdentity
    source_definition: Optional[ConceptDefinition] = None
    target_candidates: Tuple[ConceptDefinition, ...] = ()
    rules: Tuple[MappingRule, ...] = ()
    #: Similarity hints (name/label). Recorded for auditability only; never used
    #: to accept a mapping.
    label_hints: Tuple[str, ...] = ()

    def issues(self) -> Tuple[ConceptReasonCode, ...]:
        out: List[ConceptReasonCode] = []
        # Runtime types are validated before anything is iterated.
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
# Mapping decision — the final, auditable result
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MappingDecision:
    """The outcome of resolving one concept, with full provenance.

    A bare normalised string is never the output: ``as_dict`` records the source
    identity, the target (if any), the status, the rule(s) applied, the structural
    attributes checked, and the reason codes. Two decisions with the same content
    have the same ``canonical_hash`` regardless of how candidates were ordered.
    """

    source: ConceptIdentity
    status: MappingStatus
    target_qname: Optional[str] = None
    rule_id: Optional[str] = None
    rule_version: Optional[str] = None
    checked_attributes: Tuple[str, ...] = ()
    missing_attributes: Tuple[str, ...] = ()
    reason_codes: Tuple[ConceptReasonCode, ...] = ()
    detail: str = ""

    @property
    def accepted(self) -> bool:
        return self.status in (MappingStatus.EXACT, MappingStatus.ACCEPTED)

    @property
    def refused(self) -> bool:
        return self.status in (MappingStatus.AMBIGUOUS, MappingStatus.REFUSED)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source.as_dict(),
            "status": self.status.value,
            "target_qname": self.target_qname,
            "rule_id": self.rule_id,
            "rule_version": self.rule_version,
            "checked_attributes": list(self.checked_attributes),
            "missing_attributes": list(self.missing_attributes),
            "reason_codes": sorted({c.value for c in self.reason_codes}),
            "detail": self.detail,
        }

    def canonical_hash(self) -> str:
        return _canonical_hash(self.as_dict())


# ---------------------------------------------------------------------------
# The resolver
# ---------------------------------------------------------------------------
def _refuse(
    source: ConceptIdentity,
    codes: Iterable[ConceptReasonCode],
    *,
    detail: str = "",
    checked: Tuple[str, ...] = (),
    missing: Tuple[str, ...] = (),
) -> MappingDecision:
    return MappingDecision(
        source=source,
        status=MappingStatus.REFUSED,
        checked_attributes=checked,
        missing_attributes=missing,
        reason_codes=tuple(dict.fromkeys(codes)),
        detail=detail,
    )


def _ambiguous(
    source: ConceptIdentity,
    codes: Iterable[ConceptReasonCode],
    *,
    detail: str = "",
    checked: Tuple[str, ...] = (),
    missing: Tuple[str, ...] = (),
) -> MappingDecision:
    return MappingDecision(
        source=source,
        status=MappingStatus.AMBIGUOUS,
        checked_attributes=checked,
        missing_attributes=missing,
        reason_codes=tuple(dict.fromkeys(codes)),
        detail=detail,
    )


def _structural_mismatch(
    src: ConceptDefinition, tgt: ConceptDefinition
) -> Tuple[Tuple[ConceptReasonCode, ...], Tuple[str, ...]]:
    """Compare two definitions' structural attributes.

    Returns ``(mismatch_codes, checked_attributes)``. An empty ``mismatch_codes``
    means every attribute that was present on *both* sides agreed; an attribute
    present on only one side is recorded as checked but not decisive on its own
    (the caller treats a missing critical attribute as fail-closed separately).
    """
    codes: List[ConceptReasonCode] = []
    checked: List[str] = ["period_type", "unit", "dimensions"]

    # Period type: must be equal and known on both sides. instant≠duration is a
    # hard mismatch (never map an instant fact to a duration concept).
    if (src.period_type is not None and tgt.period_type is not None
            and src.period_type != tgt.period_type):
        codes.append(ConceptReasonCode.PERIOD_TYPE_MISMATCH)

    # Unit: an exact-string match is required. A convertible-but-different unit
    # (e.g. USD vs USD/shares) is NOT the same economic quantity.
    if src.unit is not None and tgt.unit is not None and src.unit != tgt.unit:
        codes.append(ConceptReasonCode.UNIT_INCOMPATIBLE)

    # Dimensions: signatures must match exactly; cannot prove dimensional
    # compatibility when one side is dimensioned and the other is not.
    if src.dimension_signature != tgt.dimension_signature:
        codes.append(ConceptReasonCode.DIMENSION_MISMATCH)

    # Balance: only decisive when both sides declare one; a conflict is fatal.
    if src.balance is not None and tgt.balance is not None:
        checked.append("balance")
        if src.balance != tgt.balance:
            codes.append(ConceptReasonCode.BALANCE_ATTRIBUTE_CONFLICT)

    # Data type: decisive when both declare one.
    if src.data_type is not None and tgt.data_type is not None:
        checked.append("data_type")
        if src.data_type != tgt.data_type:
            codes.append(ConceptReasonCode.DATA_TYPE_INCOMPATIBLE)

    # Taxonomy version: if both sides name a version and they differ, the
    # definition may have changed meaning between versions — refuse.
    if (src.taxonomy_version is not None and tgt.taxonomy_version is not None
            and src.taxonomy_version != tgt.taxonomy_version):
        checked.append("taxonomy_version")
        codes.append(ConceptReasonCode.TAXONOMY_VERSION_MISMATCH)

    return tuple(dict.fromkeys(codes)), tuple(checked)


def _critical_missing(src: ConceptDefinition, tgt: ConceptDefinition) -> Tuple[str, ...]:
    """Attributes that must be present on both sides to certify identity.

    These are the attributes without which we cannot *prove* the two concepts
    mean the same thing. If any is missing on either side, the mapping cannot be
    accepted (fail-closed).
    """
    missing: List[str] = []
    if src.period_type is None or tgt.period_type is None:
        missing.append("period_type")
    if src.unit is None or tgt.unit is None:
        missing.append("unit")
    return tuple(missing)


def resolve_concept(evidence: MappingEvidence) -> MappingDecision:
    """Resolve one concept to a standard concept, or refuse — never guess.

    Decision procedure (all steps fail-closed):

    1. Validate the evidence itself (identity, definition, rules). Any invalid
       provenance/rule → ``REFUSED`` with the specific code.
    2. An extension concept is never auto-promoted to a standard concept. It can
       only map when an explicit, versioned extension rule exists *and* every
       structural attribute agrees; otherwise ``REFUSED``
       (``EXTENSION_MAPPING_UNSUPPORTED``).
    3. Collect the target(s) licensed by rules that match the source QName and
       the source taxonomy. If a rule matches but names a target with no
       definition supplied, that is unprovable → ``REFUSED``.
    4. If more than one *distinct* target is licensed → ``AMBIGUOUS``
       (``MULTIPLE_CANDIDATES``). The first candidate is never picked.
    5. Compare the single target's structural attributes with the source. Any
       mismatch → ``REFUSED`` with the specific mismatch code. Missing critical
       attributes → ``REFUSED``.
    6. Only when a versioned rule licenses exactly one target and every structural
       attribute agrees is the mapping ``ACCEPTED`` (``EXACT`` when the source and
       target QNames are identical).
    """
    src_id = evidence.source_identity

    # Step 1 — evidence integrity. Any defect in identity/definition/rule
    # provenance refuses the whole attempt.
    ev_issues = evidence.issues()
    if ev_issues:
        return _refuse(src_id, ev_issues, detail="mapping evidence failed validation")

    src_def = evidence.source_definition
    assert src_def is not None  # guaranteed by ev_issues being empty

    # Step 2 — extension concepts need an explicit extension rule.
    if src_id.is_extension:
        ext_rules = [r for r in evidence.rules if r.source_qname == src_id.qname]
        if not ext_rules:
            return _refuse(
                src_id,
                [ConceptReasonCode.EXTENSION_MAPPING_UNSUPPORTED],
                detail="issuer extension concept has no explicit mapping rule",
            )

    # Step 3 — rules licensed for this exact source QName and taxonomy.
    matched_rules = [
        r for r in evidence.rules
        if r.source_qname == src_id.qname and r.taxonomy == src_id.taxonomy
    ]
    if not matched_rules:
        if evidence.rules:
            # Rules exist but none licenses this source concept.
            return _refuse(
                src_id,
                [ConceptReasonCode.UNKNOWN_CONCEPT],
                detail="no rule licenses this concept (rules exist for other concepts)",
            )
        # Only candidate definitions were supplied, with no rule to license them.
        return _refuse(
            src_id,
            [ConceptReasonCode.MAPPING_RULE_INVALID],
            detail="candidate concepts supplied without a licensing rule",
        )

    # Step 3a — a rule_id may not carry conflicting versions/targets. Two rules
    # with the same id but a different version or target are a conflict, not an
    # ambiguity to break by order.
    by_rule_id: Dict[str, List[MappingRule]] = {}
    for r in matched_rules:
        by_rule_id.setdefault(r.rule_id, []).append(r)
    for rid, group in by_rule_id.items():
        signatures = {(g.version, g.target_qname) for g in group}
        if len(signatures) > 1:
            return _refuse(
                src_id,
                [ConceptReasonCode.CONFLICTING_MAPPING_EVIDENCE, ConceptReasonCode.MAPPING_RULE_INVALID],
                detail=f"rule {rid!r} has conflicting versions/targets",
            )

    # Step 3b — a candidate qname may not be defined twice with different
    # structure. Same name + different definition = conflicting evidence.
    defs_by_qname: Dict[str, ConceptDefinition] = {}
    for d in evidence.target_candidates:
        prior = defs_by_qname.get(d.qname)
        if prior is not None and prior.as_dict() != d.as_dict():
            return _refuse(
                src_id,
                [ConceptReasonCode.CONFLICTING_MAPPING_EVIDENCE],
                detail=f"candidate {d.qname!r} supplied with conflicting definitions",
            )
        defs_by_qname[d.qname] = d

    # Targets licensed by the matched rules, de-duplicated deterministically.
    licensed_targets = sorted({r.target_qname for r in matched_rules})

    # A licensed target must have a supplied definition; otherwise we cannot
    # verify its structure and must refuse.
    undefined = [t for t in licensed_targets if t not in defs_by_qname]
    if undefined:
        return _refuse(
            src_id,
            [ConceptReasonCode.CONCEPT_DEFINITION_MISSING],
            detail=f"licensed target(s) lack a definition: {sorted(undefined)}",
            missing=("target_definition",),
        )

    # Step 4 — more than one distinct target is ambiguous; never pick one.
    if len(licensed_targets) > 1:
        return _ambiguous(
            src_id,
            [ConceptReasonCode.MULTIPLE_CANDIDATES, ConceptReasonCode.AMBIGUOUS_MAPPING],
            detail=f"rule(s) license {len(licensed_targets)} distinct targets: {licensed_targets}",
        )

    target_qname = licensed_targets[0]
    tgt_def = defs_by_qname[target_qname]

    # Step 4a — same QName but a different namespace is a DIFFERENT concept.
    # Two concepts spelled ``us-gaap:Revenues`` in different namespaces must
    # never be treated as identical.
    if src_id.qname == target_qname and src_id.namespace != tgt_def.namespace:
        return _refuse(
            src_id,
            [ConceptReasonCode.NAMESPACE_INVALID],
            detail="source and target share a QName but differ in namespace",
        )

    # Step 4b — a mapped target must be a standard concept. Mapping *to* an
    # issuer extension namespace is not a standardisation and is refused.
    if not _is_standard_namespace(tgt_def.namespace):
        return _refuse(
            src_id,
            [ConceptReasonCode.EXTENSION_TO_STANDARD_UNPROVEN],
            detail=f"target namespace {tgt_def.namespace!r} is not a recognised standard taxonomy",
        )

    # Step 5 — structural comparison.
    mismatch, checked = _structural_mismatch(src_def, tgt_def)
    if mismatch:
        return _refuse(src_id, mismatch, detail="structural attributes disagree", checked=checked)

    missing = _critical_missing(src_def, tgt_def)
    if missing:
        return _refuse(
            src_id,
            [ConceptReasonCode.CONCEPT_DEFINITION_MISSING],
            detail=f"critical attribute(s) missing: {missing}",
            checked=checked,
            missing=missing,
        )

    # Step 6 — accept. The rule that licensed the single target (deterministically
    # the lowest rule_id/version among those naming it).
    licensing = sorted(
        (r for r in matched_rules if r.target_qname == target_qname),
        key=lambda r: (r.rule_id, r.version),
    )[0]

    # An extension→standard mapping must carry an explicit versioned extension
    # rule; a plain rule is not enough to promote an extension.
    if src_id.is_extension and _blank(licensing.rationale):
        return _refuse(
            src_id,
            [ConceptReasonCode.EXTENSION_TO_STANDARD_UNPROVEN],
            detail="extension rule lacks an auditable rationale",
            checked=checked,
        )

    status = MappingStatus.EXACT if src_id.qname == target_qname else MappingStatus.ACCEPTED
    return MappingDecision(
        source=src_id,
        status=status,
        target_qname=target_qname,
        rule_id=licensing.rule_id,
        rule_version=licensing.version,
        checked_attributes=checked + ("source_definition", "target_definition"),
        detail="all structural attributes agree",
    )


# ---------------------------------------------------------------------------
# M2 bridge — build an identity from a filing fact, never bypassing M2's gate
# ---------------------------------------------------------------------------
def concept_identity_from_observation(
    observation: Any,
    *,
    taxonomy: str,
    namespace: str,
    is_extension: bool = False,
    taxonomy_version: Optional[str] = None,
) -> Tuple[Optional[ConceptIdentity], Tuple[str, ...]]:
    """Build a :class:`ConceptIdentity` from an M2 ``FilingFactObservation``.

    This is the *only* sanctioned way to turn a filing fact into a mapping
    input, and it deliberately refuses to operate on a fact M2 itself would
    reject: if ``observation.issues()`` is non-empty the fact is not usable, so no
    identity is produced. That keeps M2's fail-closed availability/provenance
    gate authoritative — M3 never re-derives or relaxes it.

    M2's provenance carries the raw concept *name* and a taxonomy id, but not the
    namespace URI or taxonomy version (those are taxonomy-level facts). The caller
    must therefore supply ``taxonomy``, ``namespace`` and, where known,
    ``taxonomy_version`` from the taxonomy layer; the bridge does not invent them.

    Returns ``(identity_or_None, refusal_codes)``. A non-empty ``refusal_codes``
    tuple always accompanies a ``None`` identity.
    """
    if observation is None or not hasattr(observation, "issues"):
        return None, (ConceptReasonCode.MAPPING_PROVENANCE_INVALID.value,)

    issues = observation.issues()
    if issues:
        # M2 says the fact is not usable. Do not map it; surface M2's own codes so
        # the caller sees the real reason rather than a vague M3 failure.
        codes = set()
        for i in issues:
            code = getattr(i, "code", None)
            codes.add(code.value if code is not None else "M2_INVALID")
        return None, tuple(sorted(codes))

    prov = getattr(observation, "provenance", None)
    if prov is None:
        return None, (ConceptReasonCode.MAPPING_PROVENANCE_INVALID.value,)

    concept = getattr(prov, "concept", None)
    # M2 stores the raw concept name (no namespace prefix). Reconstruct a QName
    # from the supplied taxonomy id; a bare concept name alone is not an identity.
    qname = concept if (isinstance(concept, str) and ":" in concept) else f"{taxonomy}:{concept}"
    identity = ConceptIdentity(
        qname=qname,
        namespace=namespace,
        taxonomy=taxonomy,
        is_extension=bool(is_extension),
        taxonomy_version=taxonomy_version,
        source_evidence_id=getattr(prov, "source_evidence_id", None),
        source_sha256=getattr(prov, "source_sha256", None),
    )
    if identity.issues():
        return None, tuple(sorted({c.value for c in identity.issues()}))
    return identity, ()


__all__ = [
    "ConceptDefinition",
    "ConceptIdentity",
    "ConceptReasonCode",
    "MappingDecision",
    "MappingEvidence",
    "MappingRule",
    "MappingStatus",
    "PeriodType",
    "concept_identity_from_observation",
    "resolve_concept",
]
