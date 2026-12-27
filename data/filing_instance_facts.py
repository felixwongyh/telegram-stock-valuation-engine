"""data/filing_instance_facts.py — T214/T215 isolated XBRL instance fact parser.

Scope (parser-only)
-------------------
Parse a raw XBRL **instance** document and return its facts, contexts and units
with exact numeric semantics, preserving dimensional facts rather than dropping
or relabeling them. This module is a pure parsing primitive: it is imported by no
production ingestion, qualification, provenance, mapping or valuation module and
changes no SOLVED behaviour.

This parser does **not** authenticate SEC origin, prove filing identity, verify
primary-document correspondence, or establish Tier-2 provenance.

Critical numeric semantics
--------------------------
* An instance fact's parsed numeric text **is** its instance value.
* ``decimals`` describes reported precision only - it is **never** a multiplier.
* Inline XBRL ``scale`` / ``sign`` transformations are **not** applied here.
* Numeric text is validated against the XML Schema ``decimal`` lexical space
  (no exponent / underscores / NaN / Infinity); values are exact ``Decimal`` and
  the original lexical text is preserved. ``float`` is never used.
* Nil (``xsi:nil``) is preserved as nil, never zero; invalid nil lexicals are
  refused rather than treated as ``false``.
* Nonnumeric facts stay nonnumeric; unsupported/ambiguous numerics are refused.

T215 hardening
--------------
1. Namespace-scoped QName resolution (prefix rebinding + default namespace).
2. Strict XML Schema ``decimal`` lexical validation.
3. Strict duplicate-fact equivalence (lexical/value/decimals/nil).
4. Context / entity / period structural validation.
5. Strict ``xsi:nil`` boolean lexical validation.
"""
from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Tuple, Union

_XBRLI_NS = "http://www.xbrl.org/2003/instance"
_XBRLDI_NS = "http://xbrl.org/2006/xbrldi"
_XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
_NIL_ATTR = f"{{{_XSI_NS}}}nil"

#: XML Schema ``decimal`` lexical space (no exponent / underscores / NaN / INF).
_DECIMAL_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")

#: XML Schema ``boolean`` lexical space (case-sensitive).
_TRUE_LEXICALS = frozenset({"true", "1"})
_FALSE_LEXICALS = frozenset({"false", "0"})

#: XML Schema ``date`` lexical space (YYYY-MM-DD). Timezone-bearing dates are
#: explicitly unsupported by the immutable Period model (see ``_to_date``).
_XSD_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_XSD_DATE_TZ_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:Z|[+-]\d{2}:\d{2})$")


# ---------------------------------------------------------------------------
# Immutable result model
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class QName:
    """A namespace-qualified name. ``namespace`` is the URI ("" if none)."""

    namespace: str
    local_name: str

    def canonical(self) -> str:
        return f"{{{self.namespace}}}{self.local_name}" if self.namespace else self.local_name


@dataclass(frozen=True)
class Unit:
    """A unit declaration. A divide unit keeps numerator and denominator apart."""

    unit_id: str
    numerator: Tuple[QName, ...]
    denominator: Tuple[QName, ...]

    def is_divide(self) -> bool:
        return bool(self.denominator)

    def canonical(self) -> str:
        num = "*".join(m.canonical() for m in self.numerator) or "1"
        if not self.denominator:
            return num
        den = "*".join(m.canonical() for m in self.denominator)
        return f"{num}/{den}"


@dataclass(frozen=True)
class Period:
    """Exact period boundaries. ``period_type`` is "instant" or "duration"."""

    period_type: str
    instant: Optional[date]
    start: Optional[date]
    end: Optional[date]
    lexical: Tuple[str, ...]


@dataclass(frozen=True)
class Dimension:
    """One dimension on a context. ``kind`` is "explicit" or "typed"."""

    kind: str
    axis: QName
    member: Optional[QName] = None
    typed_content: Optional[str] = None


@dataclass(frozen=True)
class Context:
    context_id: str
    entity_scheme: Optional[str]
    entity_identifier: Optional[str]
    period: Period
    dimensions: Tuple[Dimension, ...]

    @property
    def is_consolidated(self) -> bool:
        """An empty-dimension context is the consolidated (undimensioned) view."""
        return len(self.dimensions) == 0


@dataclass(frozen=True)
class Fact:
    concept: QName
    lexical_value: str
    value: Optional[Decimal]
    numeric: bool
    is_nil: bool
    unit_ref: Optional[str]
    unit: Optional[Unit]
    context_id: str
    context: Context
    decimals: Optional[str]


@dataclass(frozen=True)
class ParseIssue:
    code: str
    detail: str
    concept: Optional[QName] = None
    context_id: Optional[str] = None


@dataclass(frozen=True)
class FilingInstanceResult:
    facts: Tuple[Fact, ...]
    issues: Tuple[ParseIssue, ...]

    @property
    def ok(self) -> bool:
        return not self.issues

    def consolidated_facts(self) -> Tuple[Fact, ...]:
        """Facts whose context has no dimensions (the consolidated view)."""
        return tuple(f for f in self.facts if f.context.is_consolidated)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def parse_consolidated_facts(xml: Union[bytes, str, None]) -> FilingInstanceResult:
    """Parse a raw XBRL instance document. Never raises; issues are explicit."""
    if xml is None:
        return FilingInstanceResult((), (ParseIssue("MALFORMED_XML", "xml is None"),))
    raw = xml.encode("utf-8") if isinstance(xml, str) else bytes(xml)
    try:
        entries = _scan(raw)
    except ET.ParseError as exc:
        return FilingInstanceResult((), (ParseIssue("MALFORMED_XML", f"XML parse error: {exc}"),))
    if not entries:
        return FilingInstanceResult((), (ParseIssue("MALFORMED_XML", "empty document"),))

    scope_by_id: Dict[int, Dict[str, str]] = {id(el): scope for el, scope in entries}

    issues: List[ParseIssue] = []
    contexts, dup_ctx, invalid_ctx = _parse_contexts(entries, scope_by_id, issues)
    units, dup_unit = _parse_units(entries, scope_by_id, issues)

    facts: List[Fact] = []
    for el, _scope in entries:
        if "contextRef" not in el.attrib:
            continue
        fact = _parse_fact(el, contexts, dup_ctx, invalid_ctx, units, dup_unit, issues)
        if fact is not None:
            facts.append(fact)

    facts = _resolve_duplicates(facts, issues)
    return FilingInstanceResult(tuple(facts), tuple(issues))


# ---------------------------------------------------------------------------
# XML scanning with scoped namespaces
# ---------------------------------------------------------------------------
def _scan(raw: bytes) -> List[Tuple[ET.Element, Dict[str, str]]]:
    """Return ``(element, in_scope_prefix_map)`` in document order.

    A single ``iterparse`` pass maintains a stack of namespace frames so each
    element carries the prefix bindings actually in scope at that element
    (handling prefix rebinding in nested scopes and default namespaces).
    """
    entries: List[Tuple[ET.Element, Dict[str, str]]] = []
    stack: List[Dict[str, str]] = []
    pending: List[Tuple[str, str]] = []
    for event, obj in ET.iterparse(
        io.BytesIO(raw), events=("start", "end", "start-ns", "end-ns")
    ):
        if event == "start-ns":
            prefix, uri = obj
            pending.append((prefix or "", uri))
        elif event == "start":
            frame = dict(stack[-1]) if stack else {}
            for prefix, uri in pending:
                frame[prefix] = uri
            pending = []
            stack.append(frame)
            entries.append((obj, frame))
        elif event == "end":
            if stack:
                stack.pop()
        # "end-ns": scope ends with the element's "end"; nothing to do.
    return entries


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _ns(tag: str) -> str:
    if tag.startswith("{"):
        return tag[1:].split("}", 1)[0]
    return ""


def _qname_from_tag(tag: str) -> QName:
    if tag.startswith("{"):
        uri, local = tag[1:].split("}", 1)
        return QName(uri, local)
    return QName("", tag)


# XML 1.0 (Fifth Edition) character productions, excluding ":" (NCName, not Name).
# Source: W3C XML 1.0 5th ed., sections 2.3 (Common Syntactic Constructs) / 2.2.
#   NameStartChar ::= ":" | [A-Z] | "_" | [a-z] | [#xC0-#xD6] | [#xD8-#xF6] | [#xF8-#x2FF]
#                   | [#x370-#x37D] | [#x37F-#x1FFF] | [#x200C-#x200D] | [#x2070-#x218F]
#                   | [#x2C00-#x2FEF] | [#x3001-#xD7FF] | [#xF900-#xFDCF] | [#xFDF0-#xFFFD]
#                   | [#x10000-#xEFFFF]
#   NameChar      ::= NameStartChar | "-" | "." | [0-9] | #xB7 | [#x0300-#x036F] | [#x203F-#x2040]
def _is_name_start_char(cp: int) -> bool:
    """XML 1.0 NameStartChar (5th ed.), excluding ':' (NCName)."""
    return (
        0x41 <= cp <= 0x5A            # A-Z
        or cp == 0x5F                 # _
        or 0x61 <= cp <= 0x7A         # a-z
        or 0xC0 <= cp <= 0xD6
        or 0xD8 <= cp <= 0xF6
        or 0xF8 <= cp <= 0x2FF
        or 0x370 <= cp <= 0x37D
        or 0x37F <= cp <= 0x1FFF
        or 0x200C <= cp <= 0x200D
        or 0x2070 <= cp <= 0x218F
        or 0x2C00 <= cp <= 0x2FEF
        or 0x3001 <= cp <= 0xD7FF
        or 0xF900 <= cp <= 0xFDCF
        or 0xFDF0 <= cp <= 0xFFFD
        or 0x10000 <= cp <= 0xEFFFF
    )


def _is_name_char(cp: int) -> bool:
    """XML 1.0 NameChar (5th ed.), excluding ':' (NCName)."""
    return (
        _is_name_start_char(cp)
        or cp == 0x2D                 # -
        or cp == 0x2E                 # .
        or 0x30 <= cp <= 0x39         # 0-9
        or cp == 0xB7                 # middle dot
        or 0x300 <= cp <= 0x36F       # combining marks
        or 0x203F <= cp <= 0x2040     # undertie / character tie
    )


def _is_ncname(value: str) -> bool:
    """Return True iff ``value`` is an XML 1.0 NCName (exact character ranges).

    Uses the exact NameStartChar / NameChar productions (colon excluded) rather
    than Python's Unicode category predicates, so characters Python reports as
    alphabetic/numeric but XML forbids (e.g. superscript numerals U+00B2) are
    rejected. Surrogate code points (U+D800-U+DFFF) are never valid. No
    normalisation or character rewriting is performed.
    """
    if not value:
        return False
    cps = [ord(ch) for ch in value]
    if any(0xD800 <= cp <= 0xDFFF for cp in cps):
        return False
    if not _is_name_start_char(cps[0]):
        return False
    return all(_is_name_char(cp) for cp in cps[1:])


def _resolve_qname(text: Optional[str], scope: Dict[str, str]) -> Tuple[Optional[QName], Optional[str]]:
    """Validate and resolve a QName-typed value using the in-scope prefix map.

    Returns ``(QName, None)`` on success, else ``(None, code)`` where ``code`` is
    ``"MALFORMED_QNAME"`` (invalid lexical form / NCName) or
    ``"UNRESOLVED_QNAME_PREFIX"`` (well-formed but the prefix is not in scope).
    An unprefixed QName value uses the default namespace (XML Schema QName rules).
    """
    if text is None:
        return None, "MALFORMED_QNAME"
    text = text.strip()
    if not text:
        return None, "MALFORMED_QNAME"
    parts = text.split(":")
    if len(parts) > 2:
        return None, "MALFORMED_QNAME"
    if len(parts) == 2:
        prefix, local = parts
        if not _is_ncname(prefix) or not _is_ncname(local):
            return None, "MALFORMED_QNAME"
        uri = scope.get(prefix)
        if uri is None:
            return None, "UNRESOLVED_QNAME_PREFIX"
        return QName(uri, local), None
    local = parts[0]
    if not _is_ncname(local):
        return None, "MALFORMED_QNAME"
    return QName(scope.get("", ""), local), None


# ---------------------------------------------------------------------------
# Contexts
# ---------------------------------------------------------------------------
def _parse_contexts(entries, scope_by_id, issues):
    contexts: Dict[str, Context] = {}
    dup = set()
    invalid = set()
    for el, _scope in entries:
        if _ns(el.tag) != _XBRLI_NS or _local(el.tag) != "context":
            continue
        cid = el.get("id")
        if not cid:
            issues.append(ParseIssue("CONTEXT_WITHOUT_ID", "context element missing id"))
            continue
        if cid in contexts or cid in dup:
            dup.add(cid)
            issues.append(ParseIssue("DUPLICATE_CONTEXT_ID", f"duplicate context id {cid!r}", context_id=cid))
            continue
        ctx, ok = _build_context(cid, el, scope_by_id, issues)
        contexts[cid] = ctx
        if not ok:
            invalid.add(cid)
    return contexts, dup, invalid


def _build_context(cid, el, scope_by_id, issues) -> Tuple[Context, bool]:
    valid = True

    entity = next(
        (c for c in el if _ns(c.tag) == _XBRLI_NS and _local(c.tag) == "entity"), None
    )
    scheme = identifier = None
    if entity is None:
        issues.append(ParseIssue("CONTEXT_MISSING_ENTITY", "context has no entity element", context_id=cid))
        valid = False
    else:
        ident = next(
            (c for c in entity.iter() if _ns(c.tag) == _XBRLI_NS and _local(c.tag) == "identifier"), None
        )
        if ident is None:
            issues.append(ParseIssue("CONTEXT_MISSING_IDENTIFIER", "entity has no identifier", context_id=cid))
            valid = False
        else:
            scheme = (ident.get("scheme") or "").strip() or None
            identifier = (ident.text or "").strip() or None
            if not scheme or not identifier:
                issues.append(ParseIssue(
                    "CONTEXT_INVALID_IDENTIFIER",
                    "identifier scheme and value are both required",
                    context_id=cid,
                ))
                valid = False

    period, period_ok = _parse_period(el, issues, cid)
    if not period_ok:
        valid = False

    dims: List[Dimension] = []
    for sub in el.iter():
        ln = _local(sub.tag)
        if _ns(sub.tag) == _XBRLDI_NS and ln == "explicitMember":
            scope = scope_by_id.get(id(sub), {})
            axis, axis_err = _resolve_qname(sub.get("dimension"), scope)
            member, member_err = _resolve_qname(sub.text, scope)
            if axis is None or member is None:
                issues.append(ParseIssue(
                    axis_err or member_err or "MALFORMED_QNAME",
                    f"explicitMember QName invalid ({sub.get('dimension')!r} -> {sub.text!r})",
                    context_id=cid,
                ))
                valid = False
                continue
            dims.append(Dimension("explicit", axis, member=member))
        elif _ns(sub.tag) == _XBRLDI_NS and ln == "typedMember":
            scope = scope_by_id.get(id(sub), {})
            axis, axis_err = _resolve_qname(sub.get("dimension"), scope)
            if axis is None:
                issues.append(ParseIssue(
                    axis_err or "MALFORMED_QNAME",
                    f"typedMember dimension QName invalid ({sub.get('dimension')!r})",
                    context_id=cid,
                ))
                valid = False
                continue
            inner = "".join(ET.tostring(child, encoding="unicode") for child in sub)
            if not inner:
                inner = (sub.text or "").strip()
            dims.append(Dimension("typed", axis, typed_content=inner))

    return Context(cid, scheme, identifier, period, tuple(dims)), valid


def _parse_period(el, issues, cid) -> Tuple[Period, bool]:
    instants: List[str] = []
    starts: List[str] = []
    ends: List[str] = []
    lexical: List[str] = []
    for sub in el.iter():
        if _ns(sub.tag) != _XBRLI_NS:
            continue
        ln = _local(sub.tag)
        text = (sub.text or "").strip()
        if ln == "instant":
            instants.append(text)
            lexical.append(text)
        elif ln == "startDate":
            starts.append(text)
            lexical.append(text)
        elif ln == "endDate":
            ends.append(text)
            lexical.append(text)

    lex = tuple(lexical)
    if not instants and not starts and not ends:
        issues.append(ParseIssue("CONTEXT_MISSING_PERIOD", "context has no period", context_id=cid))
        return Period("unknown", None, None, None, lex), False
    if len(instants) > 1 or len(starts) > 1 or len(ends) > 1:
        issues.append(ParseIssue("MALFORMED_PERIOD", "multiple period declarations", context_id=cid))
        return Period("unknown", None, None, None, lex), False
    if instants and (starts or ends):
        issues.append(ParseIssue("MALFORMED_PERIOD", "context mixes instant and duration", context_id=cid))
        return Period("unknown", None, None, None, lex), False
    if instants:
        instant = _to_date(instants[0], issues, cid)
        if instant is None:
            return Period("instant", None, None, None, lex), False
        return Period("instant", instant, None, None, lex), True
    if not starts or not ends:
        issues.append(ParseIssue("MALFORMED_PERIOD", "duration context needs startDate and endDate", context_id=cid))
        return Period("duration", None, None, None, lex), False
    start = _to_date(starts[0], issues, cid)
    end = _to_date(ends[0], issues, cid)
    if start is None or end is None:
        return Period("duration", None, start, end, lex), False
    if start >= end:
        issues.append(ParseIssue(
            "MALFORMED_PERIOD",
            f"duration start {start} must precede end {end}",
            context_id=cid,
        ))
        return Period("duration", None, start, end, lex), False
    return Period("duration", None, start, end, lex), True


def _to_date(text: str, issues, cid) -> Optional[date]:
    """Validate an XML Schema ``date`` lexical value and convert it.

    Only ``YYYY-MM-DD`` is supported. Basic ISO (``YYYYMMDD``), week dates,
    malformed separators and other non-XSD variants are rejected even where
    Python's ``date.fromisoformat`` would accept them. Timezone-bearing dates
    (``Z`` / ``+HH:MM`` / ``-HH:MM``) cannot be represented by the immutable
    ``Period`` model, so they are explicitly refused (never silently reinterpreted).
    """
    text = text.strip()
    if _XSD_DATE_TZ_RE.match(text):
        issues.append(ParseIssue(
            "DATE_TIMEZONE_UNSUPPORTED",
            f"timezone-bearing XSD date is not supported: {text!r}",
            context_id=cid,
        ))
        return None
    if not _XSD_DATE_RE.match(text):
        issues.append(ParseIssue(
            "MALFORMED_PERIOD",
            f"not a valid XSD date lexical value (YYYY-MM-DD): {text!r}",
            context_id=cid,
        ))
        return None
    try:
        return date.fromisoformat(text)
    except (ValueError, TypeError):
        issues.append(ParseIssue("MALFORMED_PERIOD", f"invalid calendar date {text!r}", context_id=cid))
        return None


# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------
def _parse_units(entries, scope_by_id, issues):
    units: Dict[str, Unit] = {}
    dup = set()
    for el, _scope in entries:
        if _ns(el.tag) != _XBRLI_NS or _local(el.tag) != "unit":
            continue
        uid = el.get("id")
        if not uid:
            issues.append(ParseIssue("UNIT_WITHOUT_ID", "unit element missing id"))
            continue
        if uid in units or uid in dup:
            dup.add(uid)
            issues.append(ParseIssue("DUPLICATE_UNIT_ID", f"duplicate unit id {uid!r}"))
            continue
        unit = _build_unit(uid, el, scope_by_id, issues)
        if unit is not None:
            units[uid] = unit
    return units, dup


def _build_unit(uid, el, scope_by_id, issues) -> Optional[Unit]:
    divide = next((sub for sub in el.iter() if _ns(sub.tag) == _XBRLI_NS and _local(sub.tag) == "divide"), None)
    if divide is None:
        measures = _collect_measures(el, scope_by_id, issues)
        if not measures:
            issues.append(ParseIssue("EMPTY_UNIT", f"unit {uid!r} has no measures"))
            return None
        return Unit(uid, tuple(measures), ())
    num = _measures_of(divide, "unitNumerator", scope_by_id, issues)
    den = _measures_of(divide, "unitDenominator", scope_by_id, issues)
    if not num or not den:
        issues.append(ParseIssue("MALFORMED_DIVIDE_UNIT", f"divide unit {uid!r} missing numerator/denominator"))
        return None
    return Unit(uid, tuple(num), tuple(den))


def _collect_measures(container, scope_by_id, issues) -> List[QName]:
    out: List[QName] = []
    for m in container.iter():
        if _ns(m.tag) == _XBRLI_NS and _local(m.tag) == "measure":
            text = (m.text or "").strip()
            q, err = _resolve_qname(text, scope_by_id.get(id(m), {}))
            if q is None:
                issues.append(ParseIssue(err or "MALFORMED_QNAME", f"measure QName invalid: {text!r}"))
                continue
            out.append(q)
    return out


def _measures_of(divide, tag_local, scope_by_id, issues) -> List[QName]:
    for sub in divide:
        if _ns(sub.tag) == _XBRLI_NS and _local(sub.tag) == tag_local:
            return _collect_measures(sub, scope_by_id, issues)
    return []


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------
def _parse_fact(el, contexts, dup_ctx, invalid_ctx, units, dup_unit, issues) -> Optional[Fact]:
    cref = el.get("contextRef")
    concept = _qname_from_tag(el.tag)
    uref = el.get("unitRef")
    decimals = el.get("decimals")
    text = (el.text or "").strip()

    is_nil, nil_ok = _parse_nil(el, concept, cref, issues)
    if not nil_ok:
        return None

    if cref in dup_ctx:
        issues.append(ParseIssue("AMBIGUOUS_CONTEXT_REFERENCE",
                                 f"context {cref!r} is duplicated", concept=concept, context_id=cref))
        return None
    if cref not in contexts:
        issues.append(ParseIssue("MISSING_CONTEXT",
                                 f"context {cref!r} not found", concept=concept, context_id=cref))
        return None
    if cref in invalid_ctx:
        issues.append(ParseIssue("INVALID_CONTEXT_REFERENCE",
                                 f"context {cref!r} is structurally invalid", concept=concept, context_id=cref))
        return None
    ctx = contexts[cref]

    unit: Optional[Unit] = None
    if uref is not None:
        if uref in dup_unit:
            issues.append(ParseIssue("AMBIGUOUS_UNIT_REFERENCE",
                                     f"unit {uref!r} is duplicated", concept=concept, context_id=cref))
            return None
        unit = units.get(uref)
        if unit is None:
            issues.append(ParseIssue("MISSING_UNIT",
                                     f"unit {uref!r} not found", concept=concept, context_id=cref))
            return None

    numeric = uref is not None
    value: Optional[Decimal] = None
    if is_nil:
        value = None
    elif numeric:
        value = _parse_decimal(text, concept, cref, issues)
        if value is None:
            return None
    return Fact(
        concept=concept,
        lexical_value=text,
        value=value,
        numeric=numeric,
        is_nil=is_nil,
        unit_ref=uref,
        unit=unit,
        context_id=cref,
        context=ctx,
        decimals=decimals,
    )


def _parse_nil(el, concept, cref, issues) -> Tuple[bool, bool]:
    raw = el.get(_NIL_ATTR)
    if raw is None:
        return False, True
    if raw in _TRUE_LEXICALS:
        return True, True
    if raw in _FALSE_LEXICALS:
        return False, True
    issues.append(ParseIssue(
        "INVALID_XSI_NIL",
        f"invalid xsi:nil lexical value {raw!r}",
        concept=concept,
        context_id=cref,
    ))
    return False, False


def _parse_decimal(text: str, concept, cref, issues) -> Optional[Decimal]:
    if not text:
        issues.append(ParseIssue("MALFORMED_NUMERIC_VALUE", "empty numeric value",
                                 concept=concept, context_id=cref))
        return None
    if not _DECIMAL_RE.match(text):
        issues.append(ParseIssue("MALFORMED_NUMERIC_VALUE",
                                 f"not a valid XML Schema decimal lexical value: {text!r}",
                                 concept=concept, context_id=cref))
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        issues.append(ParseIssue("MALFORMED_NUMERIC_VALUE", f"invalid decimal {text!r}",
                                 concept=concept, context_id=cref))
        return None
    if not value.is_finite():
        issues.append(ParseIssue("MALFORMED_NUMERIC_VALUE", f"non-finite decimal {text!r}",
                                 concept=concept, context_id=cref))
        return None
    return value


# ---------------------------------------------------------------------------
# Duplicate resolution (deterministic, fail-closed on conflict)
# ---------------------------------------------------------------------------
def _fact_signature(fact: Fact) -> tuple:
    # Conservative equivalence: any difference in lexical value, exact Decimal
    # value, decimals metadata or nil status is a conflict, not a duplicate.
    return (fact.lexical_value, fact.value, fact.is_nil, fact.decimals)


def _resolve_duplicates(facts: List[Fact], issues) -> List[Fact]:
    groups: Dict[tuple, List[Fact]] = {}
    order: List[tuple] = []
    for fact in facts:
        key = (fact.concept.namespace, fact.concept.local_name, fact.context_id, fact.unit_ref)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(fact)

    out: List[Fact] = []
    for key in order:
        group = groups[key]
        if len(group) == 1:
            out.append(group[0])
            continue
        if len({_fact_signature(f) for f in group}) == 1:
            # Exact duplicate: keep the first occurrence deterministically.
            out.append(group[0])
        else:
            concept = group[0].concept
            issues.append(ParseIssue(
                "CONFLICTING_DUPLICATE_FACT",
                f"conflicting duplicate facts for {concept.canonical()} context={key[2]!r} unit={key[3]!r}",
                concept=concept,
                context_id=key[2],
            ))
    return out


__all__ = [
    "Context",
    "Dimension",
    "Fact",
    "FilingInstanceResult",
    "ParseIssue",
    "Period",
    "QName",
    "Unit",
    "parse_consolidated_facts",
]
