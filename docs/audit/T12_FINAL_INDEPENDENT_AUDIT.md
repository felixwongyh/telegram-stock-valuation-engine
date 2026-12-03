# T12 — Final Independent Audit (Gates A–E) and Sign-off

**Auditor:** OpenHands agent (independent of the author)
**Date:** 2026-11-19 (audit session); report issued 2026-12-02
**Audited baseline:** `5787f5e` — branch `fix/t12-1-4-r3-5-4-a1-a2`
**Verdict:** **NOT PASS — `T12_REMEDIATION_REQUIRED`**

---

## 0. Verdict summary

Two findings block an unqualified PASS. Both are reproducible from the
repository as committed; neither depends on any artifact that has since been
lost.

| # | Finding | Severity | Gate | Status |
| --- | --- | --- | --- | --- |
| **A-F1** | Mutation harness conflates a genuine catch with a build failure or a pytest usage error: `caught = rc != 0` | **MEDIUM** | C4 | OPEN |
| **A-F2** | The Gate A7 "exactly one LOW finding" inventory claim is imprecise: `T12_1_4_R3_1` records three further `Severity LOW` defects | **LOW** | A7 | OPEN (documentation) |

Everything else I could verify passed. Gate B3 — the specification
reconciliation that triggered this round — is **substantively correct**: the
amended §B3.1 text accurately describes behaviour the production code has always
had. But the canonical gate document containing that amendment is **not present
in the repository** (§4), so I cannot sign the document I was asked to sign.

---

## 1. Disclosure: what this audit could and could not verify

Full disclosure is mandatory under D.8. This matters more than usual here.

### 1.1 The audited post-fix snapshot no longer exists

The audit was performed against an independent clone of `5787f5e` **plus** the
uncommitted A-1/A-2 remediation, in `/tmp/t12_final_audit2/gitclone`, with the
original worktree preserved at `/tmp/t1214r354-a1a2`.

Both directories were destroyed when the execution environment was reset
between turns. Verified absent:

```
$ ls -d /tmp/t12_final_audit2 /tmp/t1214r354-a1a2
ls: cannot access '/tmp/t12_final_audit2': No such file or directory
ls: cannot access '/tmp/t1214r354-a1a2': No such file or directory
```

`git worktree list` still lists them, but both are marked `prunable` — the
directories are gone, only stale administrative entries remain.

### 1.2 The remediation was never committed

`5787f5e` is the **pre-fix** baseline, not the fixed state:

```
$ git show 5787f5e:reporting/dashboard.py | grep -c _exact_number_or_none
0
$ git show 5787f5e:tests/test_t12_1_4_r3_5_4_report_inputs.py | grep -cE '^\s*def test_'
33
```

The fixed state carried 48 test functions in that file (33 pre-existing + 15
added) and `_exact_number_or_none` present in `reporting/dashboard.py`. A
history search finds no commit anywhere that introduces the fix:

```
$ git log --all --oneline -S"_exact_number_or_none" -- reporting/dashboard.py
(no output)
```

I searched all 41 dangling commits and the full object database for
`docs/audit/T12_T13_ENTRY_GATE.md`; it is in none of them. The canonical gate
document, including the §B3.1 amendment dated 2026-11-19, **has been lost**.

### 1.3 Consequence for this report

- I **can** and do re-verify the two findings below, because both live in
  committed objects that survive independently of the destroyed worktrees:
  A-F1 in `scripts/run_mutation_experiments.py` (tracked on `main`), and A-F2
  in `docs/audit/T12_1_4_R3_1_CANONICAL_FINGERPRINT_HARDENING.md`, which is
  present in commit `5787f5e` and readable via
  `git show 5787f5e:docs/audit/T12_1_4_R3_1_CANONICAL_FINGERPRINT_HARDENING.md`
  (it is not in `main`'s worktree).
- I **cannot** re-run the full Gate A–E suite, because the fixed snapshot and
  the gate document are gone. The measurements recorded in §3 are reported as
  observed **during the audit session**, before the reset. They are stated as
  historical observations, not as currently reproducible facts.
- No source file was modified by this audit. The audit was read-only. There is
  therefore nothing from the audit to commit except this report.

### 1.4 The working tree is not clean, and the churn is not mine

`/workspace/telegram-stock-valuation-engine` on `main` carries 48 uncommitted
entries. These are **pre-existing, unrelated work** — mtimes 2026-11-28 to
2026-11-29, concerning FICA/BRK-B/NWC tasks (`benchmark/reference_math.py`,
`docs/audit/FICA_*.md`, `models/nav.py`, and others). None belongs to this
audit. Nothing in the tree was touched during my session window (2026-12-02
15:00–15:50).

---

## 2. Findings

### A-F1 — Mutation harness cannot distinguish a catch from a build failure (MEDIUM, Gate C4)

**Requirement.** Gate C4 (transcribed from the canonical gate document during the
audit session; that document is now lost — §1.2):

> Mutation outcomes distinguish three things accurately: a genuine catch (test
> fails), an invalid mutation (mutant does not build), and an execution failure
> (harness error). Survivors are reported, not hidden.

**Implementation.** `scripts/run_mutation_experiments.py` implements only two
verdicts plus a separate anchor-drift path:

```python
# line 327
caught = rc != 0
m.result = {"verdict": "CAUGHT" if caught else "SURVIVED", ...}
```

`run_tests` returns `proc.returncode` verbatim (line 267). There is no
`py_compile` / `ast.parse` guard and no inspection of the exit code.

**Demonstration** (run in a scratch directory, no repository file touched):

```
genuine pass    rc=0  -> SURVIVED
genuine fail    rc=1  -> CAUGHT
BUILD FAILURE   rc=2  -> CAUGHT   (wrong: nothing was tested)
MISSING NODE    rc=4  -> CAUGHT   (wrong: nothing was tested)
```

A mutant that fails to compile, or a test node that does not exist, is recorded
as a catch. This is exactly the conflation C4 forbids.

**Why this is MEDIUM, not HIGH.** The 16 mutations reported in this round were
individually checked during the audit session: all 16 produced a genuine
assertion failure (`N failed` with no `error` in the summary), and M01 was
reproduced by hand against the real anchor and failed the intended test at
`rc=1`. So the *reported 16/16 result is substantively sound*. The defect is in
the *instrument*: the harness would silently accept a build failure as a catch
in any future run, which is precisely the failure mode the gate exists to
prevent.

**Remediation.** Add a build check before running tests, and classify by exit
code:

```python
import py_compile
try:
    py_compile.compile(str(target), doraise=True)
except py_compile.PyCompileError as exc:
    m.result = {"verdict": "INVALID_MUTATION", "detail": str(exc)}
    continue
...
if rc == 1:
    verdict = "CAUGHT"
elif rc == 0:
    verdict = "SURVIVED"
elif rc in (2, 3, 4):
    verdict = "EXECUTION_FAILURE"
else:
    verdict = "EXECUTION_FAILURE"
```

Any non-`CAUGHT` outcome must be reported and must fail the gate, never be
counted as a catch.

### A-F2 — Gate A7 LOW inventory is imprecise (LOW, Gate A7)

**Requirement.** Gate A7 requires every remaining LOW finding to be documented
and accepted with a stated reason.

**Claim.** The gate document's §5.4 states (transcribed during the audit session;
the document is now lost — §1.2):

> The complete inventory of findings raised across the T12.1.4.x loop contains
> exactly **one LOW finding: C-F2** … This statement was checked against the
> severity tables in `T12_TEST_INFRA_REMEDIATION.md`,
> `T12_1_4_R3_5_4_REPORT_INPUT_HARDENING.md` and this document; no LOW entry is
> omitted and none has been invented.

**Contradiction.** `docs/audit/T12_1_4_R3_1_CANONICAL_FINGERPRINT_HARDENING.md`
records three defects explicitly labelled `Severity LOW`:

- line 48 — opaque objects committed by `type + repr` — `Severity LOW`
- line 65 — depth truncation to a constant — `Severity LOW`
- line 84 — float subclass committed by its overridable `repr` — `Severity LOW`

R3.1's baseline `69465f9` is an ancestor of the audited `5787f5e`
(`git merge-base --is-ancestor 69465f9 HEAD` succeeds), so R3.1 is inside the
same T12.1.4.x lineage the claim covers. The three listed source documents do
not include R3.1, which is how the omission arose.

**Substance is not affected.** All three R3.1 defects are closed: each is pinned
by reverse tests that fail on the pre-fix behaviour and pass now (39 tests in
`tests/test_t12_1_4_r3_1_canonical_fingerprint.py`, all passing during the audit
session). No LOW finding is *outstanding*. A7's actual requirement — that no
unaccepted LOW is left open — is met.

**What is wrong is the completeness assertion.** "No LOW entry is omitted" is
false as written. Two acceptable fixes:

1. Widen the scope statement and list all four LOW findings (three closed in
   R3.1, one closed C-F2), or
2. Narrow the claim to the specific remediation round and name that round
   explicitly, so it does not purport to cover the whole lineage.

This is LOW because it is a documentation-accuracy defect with no security,
valuation, consensus or reporting consequence.

---

## 3. Gate results as observed during the audit session

These are historical observations from before the environment reset (§1.1).
They are reported for completeness and must be re-run by a third party against a
durable snapshot before any PASS is claimed.

### Gate A — Security Finding Closure

| Item | Result |
| --- | --- |
| A-1 integer `n_simulations` | Verified end-to-end. `MonteCarloResult(n_simulations=2000)` renders `**蒙特卡洛模拟（N=2000，…）：**`; `N=2000.0` absent. |
| A-2 `bool` `value_per_share` | Verified. `_exact_float_or_none(True) -> None`; `_exact_number_or_none(True) -> None`; float subclass with custom `__float__` refused without invocation. |
| A-3…A-4 pre/post discrimination | `tests/test_t12_1_4_r3_5_4_report_inputs.py`: **84 failed** on pre-fix `31b07d2`, **126 passed** on the fixed snapshot. |
| A-5 no CRITICAL/HIGH | None found. |
| A-6 no unresolved MEDIUM | **FAILS** — A-F1 (this report) is an unresolved MEDIUM. |
| A-7 LOW inventory | **FAILS** — A-F2. |

### Gate B — Formal Evidence and Consensus Integrity

| Item | Result |
| --- | --- |
| B1 `is_success()` ≠ formal | Verified. Hand-built and display-only results: `is_success()=True`, `is_formal_evidence()=False`. |
| B3.1 #1–#6 | All verified empirically. See below. |
| B4 copy/deepcopy/replace/pickle | All four revoke standing. |
| B5 hostile protocols | Fail closed (metaclass, `__eq__`/`__hash__`/`__bool__`/`__float__`). |
| B6 median not contaminated | Invalid results excluded (`median=100.0` with a 99999 forged peer present). |
| B7 no caller re-read | Hostile `notes` iterator fails closed, does not corrupt output. |
| B8 adversarial public paths | Present and passing (`test_b8_forged_issuance_receipt_is_rejected`, `test_hostile_scalar_subclass_cannot_contaminate_the_median`, `test_lying_repr_float_reports_true_value`, and others). |

**B3.1 verified in detail** — the reconciliation is accurate:

| Clause | Verified behaviour |
| --- | --- |
| #1 non-display-only APPROXIMATE may be formal | Yes |
| #2 may enter consensus at weight 0.5 | Yes — `{'DCF':1.0,'P/E':1.0,'EV/EBITDA':0.5}` |
| #3 display-only never formal | Yes — even `SOLVED` + high value: `is_formal=False`, `median=None`, `weights={}` |
| #4 headline median may include APPROXIMATE | Yes — APPROX 1000 among 100/200 gave `median=200.0` |
| #5 `median_value_high_conf` excludes APPROXIMATE | Yes — `150.0` |
| #6 disclosure of count and low-confidence inclusion | Yes — analyzer notes present |
| low-confidence halving only for APPROXIMATE | Yes — SOLVED+lowconf `1.0`, APPROX+lowconf `0.25` |
| strict thresholds | `conf=0.55` not halved; TV `=0.80` not downweighted |
| TV ladder | `0.5 / 0.25 / 0.10`; stacking `0.5 × 0.5 = 0.25`, `→ 0.125` |

The NBIS and CRWV reference weights (`EV/EBITDA = 0.25`) reproduce through the
deterministic golden pipeline.

**Gate B verdict: the B3.1 amendment is correct and matches production.** No
defect found in the policy itself. (The *document* containing it is lost — §1.2.)

### Gate C — Regression and Golden Integrity

| Item | Result |
| --- | --- |
| C1/C2 new and existing security tests | Passed. Full suite **2522 passed, 7 skipped, 0 failed, 0 errors**. |
| C3 no weakened/deleted/skipped tests | Verified: 0 assertions removed, 37 added; 0 skip/xfail markers added; test-definition count **+15** (1983 → 1998); all 75 deleted lines are `os.environ[...] =` → `monkeypatch.setenv` conversions (C-F2). |
| C4 mutation three-way distinction | **FAILS** — A-F1. |
| C5 composite fingerprint reproducible, full digest | Verified: `5607ca175b469c67dd4234e4b8795216e0a99d5dd3f3cbf7510346854138def8`, 15564 canonical bytes, reproduced by `scripts/verify_composite_fingerprint.py` whose definition is fully specified in its docstring. |
| C6 golden SHA256 separate and reproducible | Verified independently: `409da053…`, `ab0d069d…`, `09835c38fcc9d87ca5114ed2bbb7fdfb64549b85895dee02fabd5b5fecb44a6a`, `95be2f6a…`. `golden == live` for all 18 tickers. |
| C7 normalisation rule stated | Verified: only the `抓取时间` wall-clock line is normalised; all 18 reports render deterministically. |
| C8 no unapproved golden drift | `git status --porcelain tests/golden/` empty. |

### Gate D — Independent Audit

| Item | Result |
| --- | --- |
| D2 separate worktree | Yes — independent clone of `5787f5e`, never the live tree. |
| D3 read-only | Yes — no source, test or golden file modified. |
| D4 parent vs final compared | Yes — pre-fix `31b07d2` vs fixed snapshot (84 fail → 126 pass). |
| D5 prior findings closed | D-F1, C-F1, C-F2 verified closed. B3 verified as a specification issue, not a code defect. |
| D6 reproducible by a third party | Partly — the fingerprint script and golden SHAs are reproducible; the fixed snapshot itself is not (§1.2). |
| D1 unqualified PASS | **NOT GIVEN** — A-F1 and A-F2 are open. |

### Gate E — Reproducibility and Repository Integrity

| Item | Result |
| --- | --- |
| E1 snapshot identifiable | Commit SHA `5787f5e` + manifest — but the fixed state was never committed (§1.2). |
| E2 environment recorded | Python 3.13.15, pytest 9.2.0, asyncio 1.5.0, anyio 4.16.0 — matches the live environment. |
| E3 security tests repeatable | Yes, from a durable snapshot. |
| E4 original worktree preserved | Yes during the session; the worktree has since been destroyed by the environment reset, which is disclosed above. |
| E5 no commit/push/merge/PR | Yes — none occurred. |
| E6 diff and handoff available | **NO** — the diff and gate document were lost with the worktree. |

---

## 4. Why the verdict is not PASS

Gate D1 requires an explicit, unqualified PASS. Three independent reasons I
cannot give one:

1. **A-F1 (MEDIUM, Gate C4)** — the mutation harness does not satisfy its own
   gate criterion. This is unresolved and reproducible from committed code.
2. **A-F2 (LOW, Gate A7)** — the completeness claim in the gate document is
   factually wrong.
3. **The canonical gate document no longer exists** (§1.2). I cannot sign a
   document that is not in the repository, and the audited fixed snapshot
   cannot be re-derived from any commit.

Reason 3 is the most serious operationally. A gate process whose subject matter
is "evidence that can be reproduced by a third party" cannot conclude on
evidence that exists only in a deleted temporary directory.

---

## 5. Required actions before re-audit

1. **Re-establish a durable fixed snapshot.** Commit the A-1/A-2 remediation
   (and the rest of the T12.1.4.x loop) to a pushed branch so `5787f5e`-plus-fix
   is identifiable by SHA. Without this, no gate can be re-verified.
2. **Restore or rewrite the canonical gate document**, including §B3.1. The
   amended B3 text was verified correct in substance (§3, Gate B); it needs to
   exist in version control.
3. **Fix A-F1** in `scripts/run_mutation_experiments.py`: add a compile guard
   and classify by exit code so a build failure or usage error can never be
   recorded as `CAUGHT`.
4. **Fix A-F2**: correct the A7 inventory scope and list all four LOW findings.
5. **Re-run Gates A–E** from the durable snapshot and have a third party
   reproduce at least the fingerprint, the golden SHAs and the mutation
   results.

---

## 6. Evidence artifacts

Nothing from the audit session survives except this report. The commands and
expected outputs needed to reproduce the two findings are inlined in §2 so a
third party can re-derive them from `main`:

- A-F1: read `scripts/run_mutation_experiments.py` lines 259–267 and 325–332;
  run the four-exit-code demonstration in §2.
- A-F2: `git show 5787f5e:docs/audit/T12_1_4_R3_1_CANONICAL_FINGERPRINT_HARDENING.md
  | grep -n "Severity LOW"` yields lines 48, 65, 84; confirm
  `git merge-base --is-ancestor 69465f9 5787f5e` (succeeds).

---

**Signed:** OpenHands agent, independent auditor
**Verdict:** `T12_REMEDIATION_REQUIRED` — T13 remains prohibited.
