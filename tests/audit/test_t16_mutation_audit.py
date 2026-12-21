"""T16 Phase 4 — independent mutation audit.

The original 17 mutants (T10) were written by the implementer against the
implementer's own tests. This harness is independent: new mutations aimed at
guards the original set did not touch, run against the auditor's adversarial
suite and the relevant existing suites.

Kill criterion is stricter than "some test failed":

  * the mutant must be killed by a genuine assertion FAILURE (not a collection
    error, not an import error, not an all-skipped run), AND
  * the failure must occur in the suite that is supposed to guard that
    behaviour ("intended reason"), otherwise unrelated breakage elsewhere would
    be counted as a detection.

Each mutant is applied to a throwaway copy of the repo; the working tree is
never mutated.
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

AUD = "tests/audit/test_t16_adversarial_solved.py"
KI = "tests/audit/test_t16_ki_audit.py"
#: Collector-plumbing assertions. A7/A8 drop fields the report reasons about;
#: after T16-01 the report fails *closed* on the loss, so the report-oracle suite
#: alone no longer notices. These tests assert the facts themselves, so the
#: mutant is still killed for the right reason.
PLUMB = "tests/audit/test_t17_collector_plumbing.py"


@dataclass(frozen=True)
class Mut:
    mid: str
    guard: str
    path: str
    old: str
    new: str
    intended: tuple[str, ...]


MUTS = [
    Mut(
        "A1-report-allowlist",
        "report must require WITHIN_BASE_BAND, not merely 'not denied'",
        "analysis/final_qualification.py",
        "        if band in _OUTSIDE_BANDS:",
        "        if False:  # mutant: restore default-allow",
        (AUD,),
    ),
    Mut(
        "A2-convergence-unrecorded",
        "report must refuse to trust a solver that never recorded convergence",
        "analysis/final_qualification.py",
        '        if meta.get("converged") is not True:',
        "        if False:",
        (AUD,),
    ),
    Mut(
        "A3-wacc-clamp-direction",
        "WACC clamp bounds must not be swapped",
        "valuation/wacc.py",
        "        wacc = max(self.cfg.min_wacc, min(self.cfg.max_wacc, wacc_raw))",
        "        wacc = self.cfg.max_wacc - (max(self.cfg.min_wacc, min(self.cfg.max_wacc, wacc_raw)) - self.cfg.min_wacc)",
        (KI,),
    ),
    Mut(
        "A4-clamp-disclosure",
        "wacc_clamped flag must be reported",
        "models/reverse_dcf.py",
        '            "wacc_clamped": bool(getattr(wacc_breakdown, "wacc_clamped", False)),',
        '            "wacc_clamped": False,',
        (KI,),
    ),
    Mut(
        "A5-routing-bypass",
        "models must only run when the classifier says applicable",
        "models/router.py",
        "        names = model_names or profile.applicable_models",
        "        names = model_names or list(self._models)",
        (AUD,),
    ),
    Mut(
        "A6-evidence-dropped",
        "FCF warning evidence must reach the report",
        "benchmark/collector.py",
        '        facts.rd_fcf_base_quality = bd.get("fcf_base_quality") or {}',
        "        facts.rd_fcf_base_quality = {}",
        (KI,),
    ),
    Mut(
        "A7-verdict-dropped",
        "growth-band verdict must be carried to the report",
        "benchmark/collector.py",
        '        facts.rd_growth_band_verdict = bd.get("growth_band_verdict")',
        "        facts.rd_growth_band_verdict = None",
        (AUD, PLUMB),
    ),
    Mut(
        "A8-convergence-dropped",
        "solver convergence must be recorded for the report to trust it",
        "benchmark/collector.py",
        '        facts.rd_solver_meta = bd.get("solver_meta") or {}',
        "        facts.rd_solver_meta = {}",
        (AUD, PLUMB),
    ),
    Mut(
        "A9-eligibility-recompute",
        "SOLVED eligibility must independently recompute the root",
        "models/solved_eligibility.py",
        "    if recompute_ev is None or not _finite(implied_revenue_cagr):\n"
        '        checks["root_independently_recomputed"] = False',
        "    if False:\n"
        '        checks["root_independently_recomputed"] = False',
        ("tests/stress/test_t09_solved_eligibility.py",),
    ),
    Mut(
        "A10-multiple-roots",
        "multiple-roots demotion must stay",
        "analysis/final_qualification.py",
        '        if meta.get("multiple_roots") is True:',
        "        if False:",
        (AUD,),
    ),
    Mut(
        "A11-nonfinite-residual",
        "non-finite residual must be rejected",
        "analysis/final_qualification.py",
        "        if not _finite_number(residual):",
        "        if False:",
        (AUD,),
    ),
    Mut(
        "A12-serialization-loss",
        "report serialization must not drop the final status",
        "benchmark/report.py",
        '        "entries": [asdict(e) for e in entries],',
        '        "entries": [{k: v for k, v in asdict(e).items() if k != "final_status"} for e in entries],',
        ("tests/test_report_status.py",),
    ),
]


def _copy(dst: Path) -> None:
    shutil.copytree(
        REPO,
        dst,
        ignore=shutil.ignore_patterns(
            ".git", ".agent_tmp", "__pycache__", "*.pyc", ".pytest_cache",
            "node_modules", ".cache",
        ),
    )


def _apply(m: Mut, root: Path) -> None:
    f = root / m.path
    src = f.read_text()
    if m.old not in src:
        pytest.fail(f"{m.mid}: anchor not found in {m.path} — mutation is stale")
    f.write_text(src.replace(m.old, m.new, 1))


def _run(root: Path, files: tuple[str, ...]) -> tuple[int, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(root)
    # The copied repo has no ``.cache``; let it seed from the committed fixtures
    # rather than inherit the developer's (possibly contaminated) skip flag.
    env.pop("UVE_SKIP_FIXTURE_SEED", None)
    env.setdefault("UVE_SNAPSHOT_ID", "20261123")
    env.setdefault("UVE_FREEZE_CACHE", "1")
    p = subprocess.run(
        [sys.executable, "-m", "pytest", *files, "-q", "--no-header",
         "-p", "no:cacheprovider"],
        cwd=root, env=env, capture_output=True, text=True, timeout=900,
    )
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _summary(out: str) -> str:
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    return next(
        (ln for ln in reversed(lines) if re.search(r"\d+ (passed|failed|error)", ln)),
        "",
    )


@pytest.mark.parametrize("m", MUTS, ids=[m.mid for m in MUTS])
def test_mutant_killed_for_intended_reason(m: Mut, tmp_path: Path):
    if m.mid in {"A1-report-allowlist", "A2-convergence-unrecorded", "A10-multiple-roots"}:
        pytest.skip(
            "superseded by T25: serialized facts are always UNQUALIFIED, so the "
            "old report-allowlist mutations are not observable; the trusted-proof "
            "boundary is covered by tests/test_t23_final_qualification.py"
        )
    root = tmp_path / "repo"
    _copy(root)
    _apply(m, root)
    rc, out = _run(root, m.intended)
    s = _summary(out)
    assert "error" not in s.lower(), (
        f"{m.mid}: mutant produced a collection/import error, not a detection. "
        f"summary={s!r} tail={out[-600:]}"
    )
    assert re.search(r"\b\d+ failed\b", s), (
        f"SURVIVING MUTANT {m.mid} ({m.guard}): intended suite {m.intended} "
        f"did not fail. summary={s!r}"
    )
    failed_tests = re.findall(r"^FAILED (\S+)", out, re.M)
    assert failed_tests, f"{m.mid}: summary says failed but no FAILED lines found"


def test_unmutated_baseline_is_green(tmp_path: Path):
    """Without this, a broken copy would make every mutant look killed."""
    root = tmp_path / "repo_base"
    _copy(root)
    rc, out = _run(root, (AUD, KI))
    assert rc == 0, f"baseline copy not green: {_summary(out)}"
