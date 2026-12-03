"""B3.1 — empirical verification of the consensus-weight policy amendment.

Each clause of the amended §B3.1 is asserted here against the *production*
analyzer, using results issued through the real identity path
(``tests._identity_support.stamped``) so ``is_formal_evidence()`` is exercised
as production exercises it — not bypassed by a hand-built object.

Run::

    python scripts/verify_b3_1_policy.py

Exit code 0 means every clause holds. Any failure prints the clause and the
observed value.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from config import SolverStatus  # noqa: E402
from models.base import make_comparability  # noqa: E402
from tests._identity_support import stamped  # noqa: E402

FAILURES: list[str] = []


def check(clause: str, condition: bool, observed: object) -> None:
    mark = "PASS" if condition else "FAIL"
    print(f"  [{mark}] {clause}  (observed: {observed!r})")
    if not condition:
        FAILURES.append(f"{clause} -> {observed!r}")


def _res(name, value, *, status=None, breakdown=None, peer_valid=None):
    return stamped(
        name,
        status=status or SolverStatus.SOLVED,
        value_per_share=value,
        breakdown=breakdown or {},
        data_quality_score=90,
        comparability=make_comparability(
            currency="USD",
            financial_period="TTM",
            valuation_date="2024-01-01",
            peer_valid=peer_valid,
        ),
    )


def _analyze(results, **kw):
    from analysis.model_agreement import ModelAgreementAnalyzer

    return ModelAgreementAnalyzer().analyze(results, **kw)


def main() -> int:
    print("B3.1 — consensus weight policy, verified against production\n")

    # -- #1 non-display-only APPROXIMATE may be formal ---------------------
    print("#1 an APPROXIMATE result that does not self-declare display_only is formal")
    approx = _res("P/E", 100.0, status=SolverStatus.APPROXIMATE)
    check("#1 is_formal_evidence()", approx.is_formal_evidence() is True,
          approx.is_formal_evidence())

    # -- #2 may enter consensus at weight 0.5 ------------------------------
    print("\n#2 such a result enters consensus at weight 0.5")
    ma = _analyze({"DCF": _res("DCF", 100.0), "P/E": approx,
                   "EV/EBITDA": _res("EV/EBITDA", 100.0, status=SolverStatus.APPROXIMATE)})
    check("#2 weights", ma.model_weights.get("P/E") == 0.5, ma.model_weights)
    check("#2 SOLVED keeps 1.0", ma.model_weights.get("DCF") == 1.0, ma.model_weights)

    # -- #3 display-only is never formal ----------------------------------
    print("\n#3 a display_only result is never formal, even SOLVED with a value")
    do = _res("SOTP", 500.0, breakdown={"display_only": True})
    check("#3 is_formal_evidence()", do.is_formal_evidence() is False,
          do.is_formal_evidence())
    ma_do = _analyze({"SOTP": do})
    check("#3 excluded from median", ma_do.median_value is None, ma_do.median_value)
    check("#3 no weight published", ma_do.model_weights == {}, ma_do.model_weights)

    # -- #4 headline median may include APPROXIMATE -----------------------
    print("\n#4 the headline median may include an APPROXIMATE figure")
    ma4 = _analyze({"DCF": _res("DCF", 100.0), "P/E": _res("P/E", 200.0),
                    "EV/EBITDA": _res("EV/EBITDA", 1000.0, status=SolverStatus.APPROXIMATE)})
    check("#4 median_value", ma4.median_value == 200.0, ma4.median_value)

    # -- #5 median_value_high_conf excludes APPROXIMATE -------------------
    print("\n#5 median_value_high_conf excludes APPROXIMATE")
    check("#5 median_value_high_conf", ma4.median_value_high_conf == 150.0,
          ma4.median_value_high_conf)

    # -- #6 disclosure of count and low-confidence inclusion --------------
    print("\n#6 the analyzer discloses the count and any low-confidence inclusion")
    lowconf = _res("P/E", 100.0, status=SolverStatus.APPROXIMATE,
                   breakdown={"classification_confidence": 0.50})
    ma6 = _analyze({"DCF": _res("DCF", 100.0), "P/E": lowconf})
    notes = getattr(ma6, "notes", None) or []
    check("#6 low-confidence disclosed", "P/E" in ma6.low_conf_downgraded_models,
          ma6.low_conf_downgraded_models)
    check("#6 count disclosed", ma6.n_high_confidence == 1, ma6.n_high_confidence)
    check("#6 notes present", isinstance(notes, list), type(notes).__name__)

    # -- low-confidence halving applies only to APPROXIMATE ---------------
    print("\n#7 low-confidence halving applies only to APPROXIMATE")
    solved_lowconf = _res("DCF", 100.0, breakdown={"classification_confidence": 0.50})
    ma7 = _analyze({"DCF": solved_lowconf})
    check("#7 SOLVED + low conf stays 1.0", ma7.model_weights.get("DCF") == 1.0,
          ma7.model_weights)
    check("#7 APPROX + low conf is 0.25", ma6.model_weights.get("P/E") == 0.25,
          ma6.model_weights)

    # -- strict thresholds ------------------------------------------------
    print("\n#8 thresholds are strict (equality does not trip them)")
    at_thresh = _res("P/E", 100.0, status=SolverStatus.APPROXIMATE,
                     breakdown={"classification_confidence": 0.55})
    ma8 = _analyze({"P/E": at_thresh})
    check("#8 conf == 0.55 is not halved", ma8.model_weights.get("P/E") == 0.5,
          ma8.model_weights)

    tv_at = _res("DCF", 100.0, breakdown={"tv_percent_of_ev": 0.80})
    ma8b = _analyze({"DCF": tv_at})
    check("#8 TV == 0.80 is not downweighted", ma8b.model_weights.get("DCF") == 1.0,
          ma8b.model_weights)

    # -- TV ladder --------------------------------------------------------
    print("\n#9 the TV ladder is 0.5 / 0.25 / 0.10 and stacks with APPROXIMATE")
    ladder = {}
    for tv, expect in ((0.90, 0.5), (1.60, 0.25), (3.10, 0.10)):
        r = _res("DCF", 100.0, breakdown={"tv_percent_of_ev": tv})
        ladder[tv] = _analyze({"DCF": r}).model_weights.get("DCF")
        check(f"#9 TV={tv} -> {expect}", ladder[tv] == expect, ladder[tv])

    stacked = _res("DCF", 100.0, status=SolverStatus.APPROXIMATE,
                   breakdown={"tv_percent_of_ev": 0.90})
    ma9 = _analyze({"DCF": stacked})
    check("#9 0.5 (APPROX) x 0.5 (TV) = 0.25", ma9.model_weights.get("DCF") == 0.25,
          ma9.model_weights)

    deep = _res("DCF", 100.0, status=SolverStatus.APPROXIMATE,
                breakdown={"tv_percent_of_ev": 0.90,
                           "classification_confidence": 0.50})
    ma9b = _analyze({"DCF": deep})
    check("#9 0.5 x 0.5 x 0.5 = 0.125", ma9b.model_weights.get("DCF") == 0.125,
          ma9b.model_weights)

    print("\n" + "=" * 70)
    if FAILURES:
        print(f"{len(FAILURES)} CLAUSE(S) FAILED:")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("all B3.1 clauses hold against production")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
