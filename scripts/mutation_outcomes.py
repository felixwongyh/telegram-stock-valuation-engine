"""Structured outcome classification for the mutation harness.

A non-zero pytest exit code does **not** mean a mutation was caught. ``rc=2``
is an interrupted run, ``rc=3`` an internal error, ``rc=4`` a usage error and
``rc=5`` "no tests collected"; a broken build produces one of those just as
readily as a genuine assertion failure produces ``rc=1``. Classifying on the
return code alone therefore counts a harness crash as a kill.

This module reads the machine-readable JUnit XML result and decides, per
target test node, what actually happened. Only two verdicts count as a catch:

* ``CAUGHT_BY_EXPECTED_ASSERTION`` — the target test was collected, ran, and
  failed in its own body.
* ``CAUGHT_BY_STATIC_GUARD`` — the target test was collected, ran, and failed
  inside a guard assertion (a pinned constant or contract check).

Everything else is a non-catch, and the caller must treat it as one.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

# --- verdicts -------------------------------------------------------------
CAUGHT_BY_EXPECTED_ASSERTION = "CAUGHT_BY_EXPECTED_ASSERTION"
CAUGHT_BY_STATIC_GUARD = "CAUGHT_BY_STATIC_GUARD"
BUILD_FAILURE = "BUILD_FAILURE"
COLLECTION_ERROR = "COLLECTION_ERROR"
TARGET_NODE_NOT_COLLECTED = "TARGET_NODE_NOT_COLLECTED"
TARGET_TEST_NOT_EXECUTED = "TARGET_TEST_NOT_EXECUTED"
UNEXPECTED_PASS = "UNEXPECTED_PASS"
EXECUTION_ERROR = "EXECUTION_ERROR"

CAUGHT_VERDICTS = frozenset({CAUGHT_BY_EXPECTED_ASSERTION, CAUGHT_BY_STATIC_GUARD})


@dataclass
class NodeOutcome:
    """What happened to one requested test node."""

    node_id: str
    present: bool = False
    passed: bool = False
    failed: bool = False
    skipped: bool = False
    errored: bool = False
    failure_text: str = ""


@dataclass
class Verdict:
    verdict: str
    detail: str = ""
    nodes: List[NodeOutcome] = field(default_factory=list)
    unrelated_failures: List[str] = field(default_factory=list)

    @property
    def caught(self) -> bool:
        return self.verdict in CAUGHT_VERDICTS


def _node_id_from_case(case: ET.Element) -> str:
    """JUnit ``classname``/``name`` -> pytest node id.

    ``classname`` is dotted (``tests.test_mod.Class``) and ``name`` is the bare
    test name; pytest's node id uses ``::`` between module, class and test.
    """
    classname = case.get("classname") or ""
    name = case.get("name") or ""
    if not classname:
        return name
    parts = classname.split(".")
    # Split module (last dotted component that looks like a module) from class.
    # A pytest class is Capitalised; everything before it is the module path.
    idx = len(parts)
    for i in range(len(parts) - 1, -1, -1):
        if parts[i][:1].isupper():
            idx = i
        else:
            break
    module = "/".join(parts[:idx]) + ".py" if idx > 0 else ""
    classes = "::".join(parts[idx:])
    out = module
    if classes:
        out = f"{out}::{classes}" if out else classes
    return f"{out}::{name}" if out else name


def parse_junit(path: str) -> Dict[str, NodeOutcome]:
    """Parse a JUnit XML file into ``node_id -> NodeOutcome``."""
    outcomes: Dict[str, NodeOutcome] = {}
    root = ET.parse(path).getroot()
    for case in root.iter("testcase"):
        node = _node_id_from_case(case)
        oc = NodeOutcome(node_id=node, present=True)
        for child in case:
            tag = child.tag
            if tag == "failure":
                oc.failed = True
                oc.failure_text = (child.get("message") or "") + "\n" + (child.text or "")
            elif tag == "skipped":
                oc.skipped = True
            elif tag == "error":
                oc.errored = True
                oc.failure_text = (child.get("message") or "") + "\n" + (child.text or "")
        if not (oc.failed or oc.skipped or oc.errored):
            oc.passed = True
        outcomes[node] = oc
    return outcomes


def _match(target: str, outcomes: Dict[str, NodeOutcome]) -> List[NodeOutcome]:
    """All result nodes for ``target``, including parametrised instances.

    A target declared as ``tests/x.py::C::test`` must match
    ``tests/x.py::C::test[0.1]`` — pytest appends the parameter id, so exact
    lookup would report a collected, executed test as "not collected". A target
    that names its own parameter matches exactly.
    """
    if target in outcomes:
        return [outcomes[target]]
    prefix = target + "["
    return [oc for node, oc in outcomes.items() if node.startswith(prefix)]


def classify(
    returncode: int,
    junit_path: Optional[str],
    targets: Sequence[str],
    *,
    guard_markers: Sequence[str] = (),
) -> Verdict:
    """Classify one mutated test run against its expected target nodes.

    ``targets`` are pytest node ids (``path::Class::test``). ``guard_markers``
    are substrings that identify a static-guard assertion; a failure whose text
    contains one is reported as ``CAUGHT_BY_STATIC_GUARD``.
    """
    nodes: List[NodeOutcome] = []
    try:
        outcomes = parse_junit(junit_path) if junit_path else {}
    except (ET.ParseError, FileNotFoundError, OSError) as exc:
        # No usable result file: the run never produced test results.
        if returncode == 0:
            return Verdict(EXECUTION_ERROR, f"no JUnit result and rc=0: {exc}", nodes)
        if returncode == 4:
            return Verdict(BUILD_FAILURE, f"usage/collection error (rc=4): {exc}", nodes)
        if returncode == 5:
            return Verdict(TARGET_NODE_NOT_COLLECTED, f"no tests collected (rc=5): {exc}", nodes)
        return Verdict(EXECUTION_ERROR, f"no JUnit result, rc={returncode}: {exc}", nodes)

    for t in targets:
        matched = _match(t, outcomes)
        if matched:
            nodes.extend(matched)
        else:
            nodes.append(NodeOutcome(node_id=t, present=False))

    # A collection/import error is reported by pytest as an <error> on a
    # synthetic case (classname often the module or empty).
    errors = [n for n in outcomes.values() if n.errored]
    if errors:
        return Verdict(
            COLLECTION_ERROR,
            f"{len(errors)} collection/import error(s): {errors[0].node_id}",
            nodes,
        )

    missing = [n.node_id for n in nodes if not n.present]
    if missing:
        if returncode == 5:
            return Verdict(TARGET_NODE_NOT_COLLECTED, f"no tests collected: {missing[0]}", nodes)
        return Verdict(
            TARGET_NODE_NOT_COLLECTED,
            f"target node absent from result: {missing[0]}",
            nodes,
        )

    if nodes and all(n.skipped for n in nodes):
        return Verdict(TARGET_TEST_NOT_EXECUTED, f"target skipped: {nodes[0].node_id}", nodes)

    target_failures = [n for n in nodes if n.failed]
    if target_failures:
        node = target_failures[0]
        for marker in guard_markers:
            if marker and marker in node.failure_text:
                return Verdict(
                    CAUGHT_BY_STATIC_GUARD,
                    f"{node.node_id} failed in guard assertion ({marker!r})",
                    nodes,
                )
        return Verdict(
            CAUGHT_BY_EXPECTED_ASSERTION,
            f"{node.node_id} failed: {_first_line(node.failure_text)}",
            nodes,
        )

    # Target passed. Any other failure in the run is unrelated to this target.
    target_ids = {n.node_id for n in nodes}
    unrelated = [
        n.node_id for n in outcomes.values()
        if n.failed and n.node_id not in target_ids
    ]
    if unrelated:
        return Verdict(
            UNEXPECTED_PASS,
            f"target passed; unrelated failure: {unrelated[0]}",
            nodes,
            unrelated_failures=unrelated,
        )

    if returncode == 2:
        return Verdict(BUILD_FAILURE, "interrupted (rc=2)", nodes)
    if returncode == 4:
        return Verdict(BUILD_FAILURE, "usage error (rc=4)", nodes)
    if returncode == 3:
        return Verdict(EXECUTION_ERROR, "internal pytest error (rc=3)", nodes)

    return Verdict(UNEXPECTED_PASS, "target test passed under mutation", nodes)


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()[:160]
    return ""
