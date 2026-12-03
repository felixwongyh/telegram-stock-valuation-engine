"""A-F1 — the mutation harness must classify *outcomes*, not return codes.

The defect: ``caught = rc != 0``. A build failure (rc=2) or a usage error (rc=4)
was recorded as a caught mutation. These tests drive the classifier with
simulated pytest results — a real JUnit XML file plus a return code — and assert
the verdict for every outcome the audit named.

The classifier is pure, so each case is a genuine unit test of the decision
logic rather than a mock of it: the XML is written to disk and parsed by the
real parser.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from scripts.mutation_outcomes import (
    BUILD_FAILURE,
    CAUGHT_BY_EXPECTED_ASSERTION,
    CAUGHT_BY_STATIC_GUARD,
    COLLECTION_ERROR,
    EXECUTION_ERROR,
    TARGET_NODE_NOT_COLLECTED,
    TARGET_TEST_NOT_EXECUTED,
    UNEXPECTED_PASS,
    classify,
)

TARGET = "tests/test_x.py::TestThing::test_target"


def _write_junit(tmp_path, cases):
    """``cases`` is a list of ``(classname, name, status, message)``.

    ``status`` is one of ``pass``/``fail``/``skip``/``error``.
    """
    suite = ET.Element("testsuite", name="pytest")
    for classname, name, status, message in cases:
        case = ET.SubElement(suite, "testcase", classname=classname, name=name)
        if status == "fail":
            ET.SubElement(case, "failure", message=message or "assertion failed")
        elif status == "skip":
            ET.SubElement(case, "skipped", message=message or "skipped")
        elif status == "error":
            ET.SubElement(case, "error", message=message or "error")
    path = tmp_path / "junit.xml"
    ET.ElementTree(suite).write(str(path), encoding="utf-8", xml_declaration=True)
    return str(path)


TARGET_CASE = ("tests.test_x.TestThing", "test_target", "pass", "")


def _fail_case(message=""):
    return ("tests.test_x.TestThing", "test_target", "fail", message)


# ---------------------------------------------------------------------------
# The two verdicts that may count as a catch
# ---------------------------------------------------------------------------
def test_rc0_target_passed_is_unexpected_pass(tmp_path):
    j = _write_junit(tmp_path, [TARGET_CASE])
    v = classify(0, j, [TARGET])
    assert v.verdict == UNEXPECTED_PASS
    assert not v.caught


def test_rc1_target_assertion_failure_is_a_catch(tmp_path):
    j = _write_junit(tmp_path, [_fail_case("AssertionError: assert 1 == 2")])
    v = classify(1, j, [TARGET])
    assert v.verdict == CAUGHT_BY_EXPECTED_ASSERTION
    assert v.caught


def test_static_guard_failure_is_a_catch(tmp_path):
    j = _write_junit(tmp_path, [_fail_case("AssertionError: config default drifted")])
    v = classify(1, j, [TARGET], guard_markers=["config default drifted"])
    assert v.verdict == CAUGHT_BY_STATIC_GUARD
    assert v.caught


# ---------------------------------------------------------------------------
# Return codes that must NOT be read as a catch
# ---------------------------------------------------------------------------
def test_rc2_build_failure_is_not_a_catch(tmp_path):
    """The original defect: a broken build exited 2 and was recorded CAUGHT."""
    j = _write_junit(tmp_path, [TARGET_CASE])
    v = classify(2, j, [TARGET])
    assert v.verdict == BUILD_FAILURE
    assert not v.caught


def test_rc4_usage_error_is_not_a_catch(tmp_path):
    j = _write_junit(tmp_path, [TARGET_CASE])
    v = classify(4, j, [TARGET])
    assert v.verdict == BUILD_FAILURE
    assert not v.caught


def test_rc4_with_no_result_file_is_not_a_catch(tmp_path):
    v = classify(4, str(tmp_path / "absent.xml"), [TARGET])
    assert v.verdict == BUILD_FAILURE
    assert not v.caught


# ---------------------------------------------------------------------------
# Collection / execution problems
# ---------------------------------------------------------------------------
def test_collection_error_is_not_a_catch(tmp_path):
    j = _write_junit(
        tmp_path,
        [("tests.test_x", "test_target", "error", "ImportError: cannot import name 'foo'")],
    )
    v = classify(1, j, [TARGET])
    assert v.verdict == COLLECTION_ERROR
    assert not v.caught


def test_target_not_collected_is_not_a_catch(tmp_path):
    j = _write_junit(tmp_path, [("tests.test_x.Other", "test_something_else", "pass", "")])
    v = classify(1, j, [TARGET])
    assert v.verdict == TARGET_NODE_NOT_COLLECTED
    assert not v.caught


def test_target_skipped_is_not_a_catch(tmp_path):
    j = _write_junit(tmp_path, [("tests.test_x.TestThing", "test_target", "skip", "")])
    v = classify(0, j, [TARGET])
    assert v.verdict == TARGET_TEST_NOT_EXECUTED
    assert not v.caught


def test_target_not_executed_reports_the_node(tmp_path):
    j = _write_junit(tmp_path, [("tests.test_x.TestThing", "test_target", "skip", "")])
    v = classify(0, j, [TARGET])
    assert v.nodes[0].node_id == TARGET
    assert v.nodes[0].skipped


# ---------------------------------------------------------------------------
# Misattribution: something else failed, the target did not
# ---------------------------------------------------------------------------
def test_unrelated_failure_while_target_passed_is_not_a_catch(tmp_path):
    j = _write_junit(
        tmp_path,
        [TARGET_CASE, ("tests.test_x.Other", "test_unrelated", "fail", "AssertionError")],
    )
    v = classify(1, j, [TARGET])
    assert v.verdict == UNEXPECTED_PASS
    assert not v.caught
    assert v.unrelated_failures == ["tests/test_x.py::Other::test_unrelated"]


# ---------------------------------------------------------------------------
# Interruption
# ---------------------------------------------------------------------------
def test_interruption_is_execution_error(tmp_path):
    j = _write_junit(tmp_path, [TARGET_CASE])
    v = classify(3, j, [TARGET])
    assert v.verdict == EXECUTION_ERROR
    assert not v.caught


def test_missing_result_file_with_zero_rc_is_execution_error(tmp_path):
    v = classify(0, str(tmp_path / "absent.xml"), [TARGET])
    assert v.verdict == EXECUTION_ERROR
    assert not v.caught


def test_no_tests_collected_rc5_is_not_a_catch(tmp_path):
    v = classify(5, str(tmp_path / "absent.xml"), [TARGET])
    assert v.verdict == TARGET_NODE_NOT_COLLECTED
    assert not v.caught


# ---------------------------------------------------------------------------
# Only the two catch verdicts count
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "verdict_verdict,expected",
    [
        (CAUGHT_BY_EXPECTED_ASSERTION, True),
        (CAUGHT_BY_STATIC_GUARD, True),
        (BUILD_FAILURE, False),
        (COLLECTION_ERROR, False),
        (TARGET_NODE_NOT_COLLECTED, False),
        (TARGET_TEST_NOT_EXECUTED, False),
        (UNEXPECTED_PASS, False),
        (EXECUTION_ERROR, False),
    ],
)
def test_only_two_verdicts_are_catches(tmp_path, verdict_verdict, expected):
    from scripts.mutation_outcomes import CAUGHT_VERDICTS

    assert (verdict_verdict in CAUGHT_VERDICTS) is expected


# ---------------------------------------------------------------------------
# Node-id reconstruction
# ---------------------------------------------------------------------------
def test_class_node_id_is_reconstructed(tmp_path):
    j = _write_junit(tmp_path, [("tests.test_x.TestThing", "test_target", "fail", "boom")])
    v = classify(1, j, [TARGET])
    assert v.nodes[0].present
    assert v.nodes[0].node_id == TARGET


def test_module_level_node_id_is_reconstructed(tmp_path):
    j = _write_junit(tmp_path, [("tests.test_x", "test_plain", "fail", "boom")])
    v = classify(1, j, ["tests/test_x.py::test_plain"])
    assert v.verdict == CAUGHT_BY_EXPECTED_ASSERTION


# ---------------------------------------------------------------------------
# Parametrised targets: a bare node id must match its instances
# ---------------------------------------------------------------------------
def test_parametrised_target_failure_is_a_catch(tmp_path):
    """pytest appends the parameter id, so exact lookup would miss the node."""
    j = _write_junit(
        tmp_path,
        [("tests.test_x.TestThing", "test_target[0.1]", "fail", "AssertionError: boom"),
         ("tests.test_x.TestThing", "test_target[0.2]", "pass", "")],
    )
    v = classify(1, j, [TARGET])
    assert v.verdict == CAUGHT_BY_EXPECTED_ASSERTION
    assert v.caught


def test_parametrised_target_all_pass_is_not_a_catch(tmp_path):
    j = _write_junit(
        tmp_path,
        [("tests.test_x.TestThing", "test_target[0.1]", "pass", ""),
         ("tests.test_x.TestThing", "test_target[0.2]", "pass", "")],
    )
    v = classify(0, j, [TARGET])
    assert v.verdict == UNEXPECTED_PASS
    assert not v.caught


def test_parametrised_sibling_failure_alone_is_not_a_catch(tmp_path):
    """A failing sibling must not be counted: only the target's own instances."""
    j = _write_junit(
        tmp_path,
        [("tests.test_x.TestThing", "test_target[0.1]", "pass", ""),
         ("tests.test_x.TestThing", "test_other[0.1]", "fail", "boom")],
    )
    v = classify(1, j, [TARGET])
    assert v.verdict == UNEXPECTED_PASS
    assert not v.caught
