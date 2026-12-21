"""data/filing_instance_facts.py — T214 isolated XBRL instance fact parser.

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
* ``decimals`` describes reported precision only — it is **never** a multiplier.
* Inline XBRL ``scale`` / ``sign`` transformations are **not** applied here (that
  is a separate primary-document concern). ``abs()`` / guessed-sign / rounding /
  magnitude normalization are never performed.
* Values are exact :class:`decimal.Decimal`; the original lexical text is kept.
* Nil (``xsi:nil``) is preserved as nil, never as zero.
* Nonnumeric facts stay nonnumeric; unsupported/ambiguous numerics are refused
  with an explicit issue rather than guessed.
"""
from __future__ import annotations

import io
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import List, Optional, Tuple, Union

_XBRLI_NS = "http://www.xbrl.org/2003/instance"
_XBRLDI_NS = "http://xbrl.org/2006/xbrldi"
_XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
_NIL_ATTR = f"{{{_XSI_NS}}}nil"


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
        ns_map = _prefix_map(raw)
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return FilingInstanceResult((), (ParseIssue("MALFORMED_XML", f"XML parse error: {exc}"),))

    issues: List[ParseIssue] = []
    contexts, dup_ctx = _parse_contexts(root, ns_map, issues)
    units, dup_unit = _parse_units(root, ns_map, issues)

    facts: List[Fact] = []
    for el in root.iter():
        if "contextRef" not in el.attrib:
            continue
        fact = _parse_fact(el, contexts, dup_ctx, units, dup_unit, issues)
        if fact is not None:
            facts.append(fact)

    facts = _resolve_duplicates(facts, issues)
    return FilingInstanceResult(tuple(facts), tuple(issues))


# ---------------------------------------------------------------------------
# XML helpers
# ---------------------------------------------------------------------------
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


def _prefix_map(raw: bytes) -> dict:
    out: dict = {}
    for _event, (prefix, uri) in ET.iterparse(io.BytesIO(raw), events=("start-ns",)):
        if uri and prefix and prefix not in out:
            out[prefix] = uri
    return out


def _resolve_qname(text: Optional[str], ns_map: dict) -> Optional[QName]:
    """Resolve a ``prefix:local`` string to a QName, or None if a prefix is unknown."""
    if not text:
        return None
    text = text.strip()
    if ":" in text:
        prefix, local = text.split(":", 1)
        uri = ns_map.get(prefix)
        if uri is None:
            return None
        return QName(uri, local)
    return QName("", text)


# ---------------------------------------------------------------------------
# Contexts
# ---------------------------------------------------------------------------
def _parse_contexts(root, ns_map, issues):
    contexts: dict = {}
    dup = set()
    for el in root.iter():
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
        contexts[cid] = _build_context(cid, el, ns_map, issues)
    return contexts, dup


def _build_context(cid, el, ns_map, issues) -> Context:
    scheme = None
    identifier = None
    period = _parse_period(el, issues, cid)
    dims: List[Dimension] = []
    for sub in el.iter():
        ln = _local(sub.tag)
        if ln == "identifier" and _ns(sub.tag) == _XBRLI_NS:
            scheme = sub.get("scheme")
            identifier = (sub.text or "").strip() or None
        elif _ns(sub.tag) == _XBRLDI_NS and ln == "explicitMember":
            axis = _resolve_qname(sub.get("dimension"), ns_map)
            member = _resolve_qname(sub.text, ns_map)
            if axis is None or member is None:
                issues.append(ParseIssue(
                    "UNRESOLVED_QNAME_PREFIX",
                    f"explicitMember prefix unresolved ({sub.get('dimension')!r} -> {sub.text!r})",
                    context_id=cid,
                ))
                continue
            dims.append(Dimension("explicit", axis, member=member))
        elif _ns(sub.tag) == _XBRLDI_NS and ln == "typedMember":
            axis = _resolve_qname(sub.get("dimension"), ns_map)
            if axis is None:
                issues.append(ParseIssue(
                    "UNRESOLVED_QNAME_PREFIX",
                    f"typedMember dimension prefix unresolved ({sub.get('dimension')!r})",
                    context_id=cid,
                ))
                continue
            inner = "".join(ET.tostring(child, encoding="unicode") for child in sub)
            if not inner:
                inner = (sub.text or "").strip()
            dims.append(Dimension("typed", axis, typed_content=inner))
    return Context(cid, scheme, identifier, period, tuple(dims))


def _parse_period(el, issues, cid) -> Period:
    instant = start = end = None
    lexical: List[str] = []
    ptype: Optional[str] = None
    for sub in el.iter():
        if _ns(sub.tag) != _XBRLI_NS:
            continue
        ln = _local(sub.tag)
        text = (sub.text or "").strip()
        if ln == "instant":
            ptype = "instant"
            lexical.append(text)
            instant = _to_date(text, issues, cid)
        elif ln == "startDate":
            lexical.append(text)
            start = _to_date(text, issues, cid)
            if ptype is None:
                ptype = "duration"
        elif ln == "endDate":
            lexical.append(text)
            end = _to_date(text, issues, cid)
            if ptype is None:
                ptype = "duration"
    if ptype is None:
        issues.append(ParseIssue("MALFORMED_PERIOD", "context has no period", context_id=cid))
        return Period("unknown", None, None, None, tuple(lexical))
    if ptype == "instant" and (start is not None or end is not None):
        issues.append(ParseIssue("MALFORMED_PERIOD", "context mixes instant and duration", context_id=cid))
    if ptype == "duration" and (instant is not None or start is None or end is None):
        issues.append(ParseIssue("MALFORMED_PERIOD", "duration context needs startDate and endDate", context_id=cid))
    return Period(ptype, instant, start, end, tuple(lexical))


def _to_date(text: str, issues, cid) -> Optional[date]:
    try:
        return date.fromisoformat(text)
    except (ValueError, TypeError):
        issues.append(ParseIssue("MALFORMED_PERIOD", f"invalid period date {text!r}", context_id=cid))
        return None


# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------
def _parse_units(root, ns_map, issues):
    units: dict = {}
    dup = set()
    for el in root.iter():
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
        unit = _build_unit(uid, el, ns_map, issues)
        if unit is not None:
            units[uid] = unit
    return units, dup


def _build_unit(uid, el, ns_map, issues) -> Optional[Unit]:
    divide = next((sub for sub in el.iter() if _ns(sub.tag) == _XBRLI_NS and _local(sub.tag) == "divide"), None)
    if divide is None:
        measures = _collect_measures(el, ns_map, issues)
        if not measures:
            issues.append(ParseIssue("EMPTY_UNIT", f"unit {uid!r} has no measures"))
            return None
        return Unit(uid, tuple(measures), ())
    num = _measures_of(divide, "unitNumerator", ns_map, issues)
    den = _measures_of(divide, "unitDenominator", ns_map, issues)
    if not num or not den:
        issues.append(ParseIssue("MALFORMED_DIVIDE_UNIT", f"divide unit {uid!r} missing numerator/denominator"))
        return None
    return Unit(uid, tuple(num), tuple(den))


def _collect_measures(container, ns_map, issues) -> List[QName]:
    out: List[QName] = []
    for m in container.iter():
        if _ns(m.tag) == _XBRLI_NS and _local(m.tag) == "measure":
            text = (m.text or "").strip()
            q = _resolve_qname(text, ns_map)
            if q is None:
                issues.append(ParseIssue("UNRESOLVED_QNAME_PREFIX", f"measure prefix unresolved: {text!r}"))
                continue
            out.append(q)
    return out


def _measures_of(divide, tag_local, ns_map, issues) -> List[QName]:
    for sub in divide:
        if _ns(sub.tag) == _XBRLI_NS and _local(sub.tag) == tag_local:
            return _collect_measures(sub, ns_map, issues)
    return []


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------
def _parse_fact(el, contexts, dup_ctx, units, dup_unit, issues) -> Optional[Fact]:
    cref = el.get("contextRef")
    concept = _qname_from_tag(el.tag)
    is_nil = _is_nil(el)
    uref = el.get("unitRef")
    decimals = el.get("decimals")
    text = (el.text or "").strip()

    if cref in dup_ctx:
        issues.append(ParseIssue("AMBIGUOUS_CONTEXT_REFERENCE",
                                 f"context {cref!r} is duplicated", concept=concept, context_id=cref))
        return None
    ctx = contexts.get(cref)
    if ctx is None:
        issues.append(ParseIssue("MISSING_CONTEXT",
                                 f"context {cref!r} not found", concept=concept, context_id=cref))
        return None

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


def _is_nil(el) -> bool:
    flag = el.get(_NIL_ATTR)
    if flag is None:
        return False
    return flag.strip().lower() in ("true", "1")


def _parse_decimal(text: str, concept, cref, issues) -> Optional[Decimal]:
    if not text:
        issues.append(ParseIssue("MALFORMED_NUMERIC_VALUE", "empty numeric value",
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
def _resolve_duplicates(facts: List[Fact], issues) -> List[Fact]:
    groups: dict = {}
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
        distinct = {(f.value, f.is_nil) for f in group}
        if len(distinct) == 1:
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
