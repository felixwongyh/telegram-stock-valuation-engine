# T12.1.3 — Trusted Verifier Boundary & Fail-Closed SOTP Eligibility

**Branch:** `fix/t12-1-3-trusted-verifier` (off `69465f9`)
**Scope:** Close the two defects confirmed by independent audit T12.1.2R
(verdict **FAIL**).
**Verdict:** PASS — the public issuance path no longer accepts a verifier, and
SOTP formal eligibility is decided by model identity rather than by breakdown
keys a caller can delete. Both findings have a reproduction that fails before
the fix and passes after; both have a positive control proving the fix refuses
the *attack*, not SOTP formal eligibility itself.

---

## 1. Finding 1 (CRITICAL) — public verifier injection

`assess_segment_set` was exported in `__all__` and accepted
`verifier: Optional[SourceVerifier] = None`. `SOTPModel` had already refused
exactly this input, with the comment: *"A verifier decides whether a segment's
evidence is real, so a caller able to supply one could verify its own claim."*
That reasoning was correct and was never applied to the function that mints the
receipt.

```python
class AttackerVerifier:
    def verify(self, *, reference, ticker, claimed_period, label=None):
        return SourceVerification(
            verified=True, segment_associated=True,
            verified_values={"revenue": 1e10, "multiple": 30.0},
            authority="attacker",
        )

assessment = assess_segment_set(fabricated, verifier=AttackerVerifier())
assessment.formal_eligibility()   # True, with a genuine HMAC receipt
```

### 1.1 The fix

The parameter is **removed**, not validated. There is no safe value for it: the
hazard is caller control, not a particular verifier object. The body moved to a
private `_assess_with_verifier`, which the SOTP composition root calls with the
trusted verifier it owns.

`assess_segment_set` remains public and keeps working; it simply consults the
trusted default and cannot be handed a verdict. `_assess_with_verifier` is not
in `__all__` — reaching it requires executing code in this process, which is
already outside every trust boundary in this module and is the same limitation
T12.1.2 §4 stated.

**Why removal and not a receipt bound to the verifier's identity.** Binding
would leave a second, weaker path: a caller-supplied verifier would still decide
`verified`, `segment_associated` and `verified_values`, so the only thing
preventing a formal receipt would be a name comparison against an allow-list of
trusted authority strings. That list would live in the same process and be
equally reachable. Removing the parameter deletes the attack surface instead of
guarding it.

## 2. Finding 2 (HIGH) — fail-open eligibility on key absence

`is_formal_evidence()` decided "is this a segment model?" by checking whether
`breakdown` contained `segments_detail` or `segment_provenance`. Both are
mutable reporting data. Four `dict.pop` calls promoted a diagnostic to formal
evidence:

```python
r = ValuationResult(model_name="SOTP", status=SolverStatus.APPROXIMATE,
                    value_per_share=999.0,
                    breakdown={"segments_detail": [], "display_only": True,
                               "formal_evidence": False})
r.is_formal_evidence()          # False  (correct)
r.evidence_authority = None
for k in ("segments_detail", "segment_provenance", "display_only", "formal_evidence"):
    r.breakdown.pop(k, None)
r.is_formal_evidence()          # True   ← laundered
```

The consequence was measured, not theoretical: the laundered result entered the
median with weight `0.5`, moving a 100.0 consensus to 999.0.

### 2.1 The fix

Eligibility now branches on `model_name`, normalised against `ModelName` so case
and whitespace cannot evade it. A `SOTP` result with no `evidence_authority`
returns `False` regardless of what `breakdown` says. Names outside the enum are
returned unchanged: those are caller-labelled scenario buckets (`"ADR"`,
`"Annual"`, `"Junk"`), which the comparability gate judges on their declared
caliber, not on model identity. An empty, blank or non-string identity fails
closed — a result that cannot name its producer cannot inherit its standing.

## 3. Verification

| Check | Before | After |
|---|---|---|
| `assess_segment_set(verifier=custom)` | mints formal receipt | `TypeError` |
| `ValuationResult("SOTP", breakdown={})` | `True` | `False` |
| laundered diagnostic, 4 keys popped | `True`, median 999.0 | `False`, no weight |
| trusted verifier via private helper | formal | formal (unchanged) |
| DCF / P/E / NAV / Bank / scenario buckets | formal | formal (unchanged) |

Full suite: **1993 passed, 7 skipped** (baseline 1960 passed / 7 skipped). The
net +33 is 32 tests in `tests/test_t12_1_3_trusted_verifier_boundary.py` plus
one added to `tests/test_sotp_provenance_contract.py`; the test there that had
asserted the old vulnerable behaviour was rewritten in place.

## 4. Tests changed rather than added

Five tests used a bare `SOTP` result as a convenience vehicle for a gate that is
orthogonal to SOTP identity — the comparability gate, the evidence-family count,
and the weight-ordering checks. Those results are now correctly refused before
those gates run, so each test was moved to a vehicle that reaches the gate under
test (`P/B`, `FCF Yield`). Their assertions and intent are unchanged; only the
carrier differs. This is the expected consequence of finding 2 and is the reason
the fix is observable: a bare SOTP result no longer behaves like an ordinary
model anywhere in the pipeline.

## 5. Residual limitation

`_assess_with_verifier` is importable. A caller with code execution in this
process can pass any verifier to it. That is not a regression — it is the same
boundary T12.1.1 and T12.1.2 documented, and it cannot be closed from inside
Python. What changed is that the *supported* surface no longer offers it: no
exported function, no constructor and no kwargs path accepts a verifier. The
guarantee is about interfaces, and it is pinned by signature in
`test_trust_08_public_assessment_rejects_a_caller_supplied_verifier`.

## 6. Governing principle

A credential is only as trustworthy as the least-controlled input that can mint
it. T12.1.1 made the credential tamper-evident. T12.1.2 made it require
issuance. T12.1.3 makes issuance unreachable from the public API — and stops a
result from claiming an identity's privileges by deleting the evidence that it
is that identity.
