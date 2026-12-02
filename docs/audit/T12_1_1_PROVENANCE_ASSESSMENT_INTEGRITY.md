# T12.1.1 — Provenance Assessment Integrity

**Branch:** `t12-1-1-provenance-integrity`
**Scope:** Close the trust-boundary gaps left by T12.1 in the SOTP
formal-evidence decision.
**Verdict:** PASS — the decision boundary now derives its answer from an
immutable, sealed, payload-bound assessment object. Nine adversarial attacks
are refused; the pre-fix code accepted them.

---

## 1. The defect

T12.1 taught `ValuationResult.is_formal_evidence()` to ask whether a SOTP
result's segment multiples were attested. The answer came from
`breakdown["segment_provenance"]`.

`models/sotp.py` stored that value as `provenance.as_dict()` — **a plain,
mutable dict**. So the decision read a copy that any caller could edit. The
frozen `SegmentProvenanceAssessment` dataclass was never consulted at the
decision point; `frozen=True` bought nothing, because nothing frozen was read.

The security property the phase promised ("a non-formal SOTP report cannot
become formal") therefore did not hold.

## 2. Proven bypasses

Each was reproduced against the pre-fix code.

| # | Attack | Pre-fix result |
|---|---|---|
| 1 | Set `all_formally_eligible=True` in the reporting dict | became formal |
| 2 | Set every per-segment `formally_eligible` flag in the dict | became formal |
| 3 | Replace `breakdown["segment_provenance"]` with `{"all_formally_eligible": True}` | became formal |
| 4 | **Fail-open on shape** — the guard was `isinstance(provenance, dict)`, so a `str` or `SimpleNamespace` skipped the check entirely | became formal |
| 5 | `object.__setattr__` on the frozen dataclass | became formal |

Attack 4 is the sharpest: it turned a *type mismatch* into a *pass*. Any value
that was not a dict bypassed the gate by construction.

## 3. The fix

Three changes, each closing a distinct class of attack.

### 3.1 Separate the report from the decision

`models/sotp.py` now writes two keys:

* `segment_provenance` — the `as_dict()` payload, **still a plain dict** so the
  breakdown stays JSON-serializable. It is explicitly inert.
* `_segment_assessment` — the frozen `SegmentProvenanceAssessment` object. This
  is the authority.

Rewriting the dict cannot change the decision, because the decision no longer
reads it.

### 3.2 Recompute, never trust a stored boolean

`SegmentProvenanceAssessment.formal_eligibility()` derives the verdict on every
call from the segment primitives:

```python
if not isinstance(segments, tuple) or len(segments) < 2: return False
if not all(isinstance(s, SegmentProvenance) for s in segments): return False
if self.set_invalid: return False
return all(s.formally_eligible for s in segments)
```

Each `s.formally_eligible` is itself a property recomputed from that segment's
own fields. The cached `all_formally_eligible` field is retained for reporting
and is never read by the decision — `as_dict()` reports the *recomputed* value,
so the report cannot disagree with the decision.

### 3.3 Seal against post-validation edits

`frozen=True` blocks attribute assignment but **not** `object.__setattr__` on a
nested frozen segment. A content seal closes that:

* `seal()` hashes every verdict-bearing field of every segment (including
  `evidence_fingerprint`) plus `set_invalid`.
* `assess_segment_set()` computes it **last**, over the finished object, via
  `replace(assessment, content_seal=assessment.seal())`.
* `is_intact()` recomputes and compares. An empty seal means "never sealed" and
  fails closed.

The seal is deterministic (verified: three runs produce one identical digest),
so it does not perturb snapshots.

### 3.4 Bind the assessment to the recorded payload

`matches_segment_payload()` re-derives each segment's evidence fingerprint from
`breakdown["segments_detail"]` and compares. An assessment left over from a
different segment set, or one whose payload was edited after validation, no
longer matches.

### 3.5 The decision boundary

`models/base.py`:

```python
provenance = breakdown.get("_segment_assessment")
if provenance is None:
    if "segments_detail" in breakdown or "segment_provenance" in breakdown:
        return False        # segment result whose assessment was stripped
    return True             # non-segment model
if not isinstance(provenance, SegmentProvenanceAssessment): return False
if not provenance.is_intact(): return False
if not provenance.matches_segment_payload(breakdown.get("segments_detail")): return False
return provenance.formal_eligibility()
```

Deleting the authority key is itself an attack, so absence fails closed for any
result that carries segment records. Non-segment models are untouched.

## 4. Deep immutability

`segments` and `reasons` were `List[...]`. A frozen dataclass still permits
`.append()`, so both are now `Tuple[...]`. Verified: `hasattr(segments,
"append")` is `False`.

## 5. Verification

### 5.1 Adversarial suite

`tests/test_t12_1_1_provenance_assessment_integrity.py` — 20 tests.

| Attack / property | Test |
|---|---|
| Stored value is the immutable object | 01 |
| Reporting payload stays JSON round-trippable | 02 |
| Dict flag rewriting | 03 |
| Dict wholesale replacement | 04 |
| Authority key deleted | 05 |
| Authority nulled | 06 |
| Duck-typed look-alike | 07 |
| `object.__setattr__` on nested segment | 08 |
| Recorded payload mutated | 09 |
| Segment fingerprint edited | 10 |
| **Positive control** — eligible segments recompute to `True` | 11 |
| Cached boolean never consulted | 12 |
| Degenerate sets (0, 1 segment) | 13 |
| `set_invalid` veto | 14 |
| Seal determinism | 15 |
| Report agrees with recomputation | 16 |
| Fresh assessment is intact | 17 |
| Non-segment models unaffected | 18 |
| Segment result without assessment | 19 |

### 5.2 Negative control

The fix was reverted to the pre-fix decision logic and the suite re-run:

```
9 failed, 11 passed
```

Nine tests fail without the fix and pass with it — they test the real boundary,
not tautologies. Test 11 (the positive control) passes either way by design: it
proves the *rule* can say yes, so the fix is not a blanket refusal.

### 5.3 Not vacuous

A legitimate verified segment set was pushed through the strongest synthetic
resolver. `all_validated` is `True` but `all_formally_eligible` is `False`,
because `multiple_evidence_verified` has **no producer in this repository** —
the fail-closed policy is intact. Test 11 constructs eligible records directly
to prove the recomputation is not hard-wired to `False`.

### 5.4 Regression

| Run | Result |
|---|---|
| Full suite, fixed order | 1906 passed, 7 skipped, 1 pre-existing error |
| Full suite, shuffled order A | 1904 passed, 7 skipped |
| Full suite, shuffled order B | 1904 passed, 7 skipped |
| Golden/routing/NWC/shadow | 37 passed |

The single error is `scripts/test_phase1_refactoring.py::test_share_count` — a
`test_`-prefixed helper in `scripts/` that pytest collects and that lacks its
`ticker` fixture. It reproduces identically in the untouched source worktree,
so it is pre-existing and unrelated.

**Snapshot drift: none.** `tests/golden/report_fingerprints.json` md5 is
`fa07d5e44c59888cfb69e65a88b5750a` before and after, and `git status` reports no
change under `tests/golden/`. The seal never enters serialized output —
`grep content_seal tests/**/*.json` is empty.

### 5.5 Consumer review

Only two production call sites consume the verdict, and both call the single
hardened method:

* `analysis/model_agreement.py:683` — `if not r.is_formal_evidence(): ...`
* `reporting/dashboard.py:656` — `_display_only = not r.is_formal_evidence()`

No production code reads `breakdown["segment_provenance"]`, so keeping it a
dict breaks nothing.

## 6. Residual limitation (stated plainly)

An attacker who can **execute Python in-process** can construct eligible
`SegmentProvenance` records, recompute the seal with `seal()`, and re-seal the
result. This was demonstrated (attack A8) and is not closed by this phase.

It cannot be closed by an in-process digest, because any digest the verifier
can compute the attacker can also compute. Closing it would require either a
secret key (which breaks reproducibility and merely moves the secret into the
same process) or an out-of-process trust anchor. Both are out of scope, and
neither is meaningfully stronger against a caller who already holds code
execution — such a caller could equally patch `is_formal_evidence` itself.

What *is* closed is the realistic threat: data-level forgery. Editing the
serialized breakdown, rewriting flags, swapping dicts, deleting keys, or
mutating a segment after validation are all refused. That is the boundary
T12.1.1 set out to establish.

## 7. Governing principle

宁可少一只 Solved，也不能多一只错误的 Solved。

Every gap in this phase erred toward *admitting* a non-formal result. Each fix
errs toward refusal: an absent assessment, a broken seal, a mismatched payload,
or a non-tuple segment collection all return `False`. The cost is a SOTP that
stays diagnostic; the benefit is that no diagnostic can be published as a
formal target.
