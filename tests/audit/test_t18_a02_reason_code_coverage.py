"""T18-A02-R1 — documentation-consistency guard for PitReasonCode.

The independent review found the docs claimed "16" reason codes while the enum
had 18. This test pins the count to the enum itself (so the number can never
drift from the code again) and requires that every code has a documented
meaning and is exercised by at least one test in this suite.

It reads the sibling test/doc files from disk, so it fails if a new reason code
is added without a test or without documentation.
"""
from __future__ import annotations

import re
from pathlib import Path

from data.pit_contracts import PitReasonCode

HERE = Path(__file__).parent
DOC = HERE.parent.parent / "docs" / "audit" / "T18_A02_PIT_CONTRACTS.md"
TEST_FILES = [
    HERE / "test_t18_a02_pit_contracts.py",
    HERE / "test_t18_a02_pit_contract_mutations.py",
    HERE / "test_t18_a02_r1_remediation.py",
]


def _all_test_text() -> str:
    return "\n".join(p.read_text() for p in TEST_FILES if p.exists())


def test_enum_count_matches_documentation():
    """The documented count must equal the actual enum size."""
    doc = DOC.read_text()
    m = re.search(r"(\d+)\s+stable,?\s*machine-readable refusal codes", doc)
    assert m, "could not find the documented reason-code count"
    documented = int(m.group(1))
    actual = len(list(PitReasonCode))
    assert documented == actual, (
        f"docs say {documented} reason codes but the enum has {actual}; "
        f"reconcile T18_A02_PIT_CONTRACTS.md")


def test_every_code_has_a_documented_meaning():
    """Every enum value must appear in the reason-code table in the doc."""
    doc = DOC.read_text()
    missing = [c.value for c in PitReasonCode if c.value not in doc]
    assert not missing, f"reason codes missing from documentation: {missing}"


def test_every_code_is_exercised_by_a_test():
    """Every enum value must be referenced by at least one test file."""
    text = _all_test_text()
    unexercised = [c.value for c in PitReasonCode if c.value not in text]
    assert not unexercised, f"reason codes with no test reference: {unexercised}"


def test_every_code_is_its_own_string():
    """The string value is the wire contract; it must be unique and non-empty."""
    values = [c.value for c in PitReasonCode]
    assert len(values) == len(set(values)), "duplicate reason-code string values"
    assert all(v.strip() for v in values)
