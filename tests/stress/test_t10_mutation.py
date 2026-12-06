"""T10 — Mutation testing of the correctness guards.

A test suite is only worth what it *catches*. This harness deliberately breaks
each load-bearing guard and requires that at least one test fails ("the mutant is
killed"). A surviving mutant means the guard is decorative — nothing would notice
if a future refactor deleted it.

Design: each mutation is applied to a **copy of the repo** in a temp directory
(so the working tree is never left mutated), the relevant test subset is run
there, and the copy is discarded. Tests run as a subprocess against the copy.

Guards covered:
  G1  Gordon TV suppression of non-positive terminal FCF (no sign flip)
  G2  WACC−g spread floor (``MIN_WACC_TG_SPREAD``)
  G3  Non-finite target EV → DATA_QUALITY_ERROR in the reverse solver
  G4  ``_non_finite_outputs`` finiteness gate
  G5  Multiple-roots demotion in ``report._final_status``
  G6  Out-of-band demotion in ``report._final_status`` (KI-02 fix)
  G7  Non-finite residual → DATA_ERROR in ``report._final_status``
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
# Guards under test live in these files; the mutation copies them verbatim.
GUARD_FILES = [
    "forecasts/fcf_projection.py",
    "models/reverse_dcf.py",
    "benchmark/report.py",
]
TEST_SUBSET = [
    "tests/stress/test_t01_math_correctness.py",
    "tests/stress/test_t02_reverse_correctness.py",
    "tests/stress/test_t08_false_solved.py",
    "tests/test_reverse_dcf.py",
    "tests/test_report_status.py",
    "tests/stress/test_t09_solved_eligibility.py",
    "tests/stress/test_t05_market_regime.py",
    "tests/stress/test_t06_extreme_inputs.py",
    "tests/stress/test_t07_evidence_quality.py",
    "tests/stress/test_t04_cross_industry.py",
    "tests/stress/test_t12_cache_isolation.py",
    "tests/stress/test_res_resilience.py",
]


@dataclass(frozen=True)
class Mutation:
    mid: str
    guard: str
    path: str
    old: str
    new: str


MUTATIONS = [
    Mutation(
        "G1-signflip", "Gordon TV must not turn negative terminal FCF positive",
        "forecasts/fcf_projection.py",
        "    if last_fcf is None or last_fcf <= 0:",
        "    if last_fcf is None:",
    ),
    Mutation(
        "G2-spread-floor", "WACC-g spread floor removed",
        "forecasts/fcf_projection.py",
        "    if inflated:\n        spread = MIN_WACC_TG_SPREAD",
        "    if inflated:\n        spread = 1e-9",
    ),
    Mutation(
        "G3-nonfinite-target", "non-finite target EV guard removed",
        "models/reverse_dcf.py",
        "        if not (isinstance(target_ev, (int, float)) and math.isfinite(target_ev)):",
        "        if False:",
    ),
    Mutation(
        "G4-nonfinite-outputs", "_non_finite_outputs always returns empty",
        "models/reverse_dcf.py",
        "    bad: List[str] = []\n    if not (isinstance(target_ev, (int, float)) and math.isfinite(target_ev)):",
        "    bad: List[str] = []\n    return bad\n    if not (isinstance(target_ev, (int, float)) and math.isfinite(target_ev)):",
    ),
    Mutation(
        "G5-multiple-roots", "multiple-roots demotion removed",
        "benchmark/report.py",
        "        if meta.get(\"multiple_roots\"):\n            return MULTIPLE_ROOTS, \"multiple roots detected in range\"",
        "        if False:\n            return MULTIPLE_ROOTS, \"multiple roots detected in range\"",
    ),
    Mutation(
        "G6-out-of-band", "out-of-band demotion reverted to short-string compare (KI-02)",
        "benchmark/report.py",
        "        if verdict in (\n            GrowthBandVerdict.OUTSIDE_BASE_BAND.value,\n            GrowthBandVerdict.EXTREME_GROWTH.value,\n        ):",
        "        if verdict in (\n            \"OUTSIDE_BASE_BAND\",\n            \"EXTREME_GROWTH\",\n        ):",
    ),
    Mutation(
        "G7-nonfinite-residual", "non-finite residual gate removed",
        "benchmark/report.py",
        "        if not isinstance(rr, (int, float)) or isinstance(rr, bool) or not math.isfinite(rr):",
        "        if False:",
    ),
    Mutation(
        "G8-eligibility-residual", "eligibility residual clause forced True",
        "models/solved_eligibility.py",
        "        and meta[\"relative_residual\"] <= price_residual_tol\n    )",
        "        and True\n    )",
    ),
    Mutation(
        "G9-eligibility-recompute", "eligibility independent-recompute forced True",
        "models/solved_eligibility.py",
        "    if recompute_ev is None or not _finite(implied_revenue_cagr):\n        checks[\"root_independently_recomputed\"] = False",
        "    if False:\n        checks[\"root_independently_recomputed\"] = False",
    ),
    Mutation(
        "G10-wacc-clamp-disclosure", "WACC clamp disclosure dropped (KI-03)",
        "models/reverse_dcf.py",
        '            "wacc_clamped": bool(getattr(wacc_breakdown, "wacc_clamped", False)),',
        '            "wacc_clamped": False,',
    ),
    Mutation(
        "G11-price-share-guard", "non-finite/zero price-share guard removed (T06)",
        "models/reverse_dcf.py",
        "        if not _is_finite_positive(price) or not _is_finite_positive(shares):",
        "        if False:",
    ),
    Mutation(
        "G12-fcf-missing-guard", "missing-FCF guard replaced by a fabricated zero",
        "models/reverse_dcf.py",
        "        if base_fcf is None:",
        "        if base_fcf is None and False:",
    ),
    Mutation(
        "G13-fcf-evidence-wiring", "FCF warning evidence dropped before the report",
        "benchmark/collector.py",
        '        facts.rd_fcf_base_quality = bd.get("fcf_base_quality") or {}',
        '        facts.rd_fcf_base_quality = {}',
    ),
    Mutation(
        "G14-bank-routing", "bank/REIT/insurer decline signal dropped (T04)",
        "benchmark/collector.py",
        '        facts.rd_routed_out = "ReverseDCF" in facts.not_applicable_models',
        "        facts.rd_routed_out = False",
    ),
    Mutation(
        "G15-archival-guard", "archival cache protection disabled (T12)",
        "data/providers.py",
        "    if os.environ.get(SNAPSHOT_ID_ENV, \"\").strip():\n        return True",
        "    if False:\n        return True",
    ),
    Mutation(
        "G16-malformed-pin", "malformed snapshot pin falls back to the clock (T12)",
        "data/providers.py",
        '    if not (len(pinned) == 8 and pinned.isdigit()):',
        '    if not (len(pinned) == 8 and pinned.isdigit()) and False:',
    ),
    Mutation(
        "G17-schema-guard", "stale cache schema accepted as valid (RES-02)",
        "data/providers.py",
        "            if int(blob.get(\"__cache_schema_version__\") or 0) != self._CACHE_SCHEMA_VERSION:",
        "            if False:",
    ),
]


def _copy_repo(dst: Path) -> None:
    shutil.copytree(
        REPO, dst,
        ignore=shutil.ignore_patterns(
            ".git", ".agent_tmp", "__pycache__", "*.pyc", ".pytest_cache",
            "node_modules",
        ),
    )


def _apply(mut: Mutation, root: Path) -> None:
    f = root / mut.path
    src = f.read_text()
    if mut.old not in src:
        pytest.fail(f"{mut.mid}: anchor not found in {mut.path} — mutation is stale")
    f.write_text(src.replace(mut.old, mut.new, 1))


def _run_tests(root: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(root)
    env["UVE_SKIP_FIXTURE_SEED"] = env.get("UVE_SKIP_FIXTURE_SEED", "")
    return subprocess.run(
        [sys.executable, "-m", "pytest", *TEST_SUBSET,
         "-x", "-q", "--no-header", "-p", "no:cacheprovider"],
        cwd=root, env=env, capture_output=True, text=True, timeout=600,
    )


@pytest.mark.parametrize("mut", MUTATIONS, ids=[m.mid for m in MUTATIONS])
def test_mutant_is_killed(mut: Mutation, tmp_path: Path):
    root = tmp_path / "repo"
    _copy_repo(root)
    _apply(mut, root)
    proc = _run_tests(root)
    out = proc.stdout or ""
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    tail = lines[-3:]
    # A mutant only counts as killed by a genuine test FAILURE. A collection
    # error or an all-skipped run is a broken harness, not a detection, so parse
    # the pytest summary line rather than trusting the exit code.
    summary = next(
        (ln for ln in reversed(lines) if re.search(r"\d+ (passed|failed|error)", ln)),
        "",
    )
    killed = bool(re.search(r"\b\d+ failed\b", summary)) and not re.search(
        r"\b\d+ error", summary
    )
    assert killed, (
        f"SURVIVING MUTANT {mut.mid} ({mut.guard}): guard is not load-bearing — "
        f"no test failed after breaking it. tail={tail}"
    )


def test_unmutated_copy_passes_baseline(tmp_path: Path):
    """Guard against a false 'all mutants killed': the unmutated copy must pass.

    Without this, a collection error in the copy would make *every* mutant look
    killed. This test proves the copy runs the suite green before any mutation,
    so a mutant's failure is attributable to the mutation, not the harness.
    """
    root = tmp_path / "repo_baseline"
    _copy_repo(root)
    proc = _run_tests(root)
    assert proc.returncode == 0, (
        "baseline copy failed — mutation results are meaningless. "
        f"stderr tail: {(proc.stderr or '')[-800:]}"
    )
