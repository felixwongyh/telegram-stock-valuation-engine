# T12.1.2 — Evidence Authenticity & Canonical Fingerprint Integrity

**Branch:** `fix/t12-1-2-evidence-authenticity` (off `69465f9`)
**Scope:** Close the trust-boundary gap left by the T12.1.1R independent audit,
which returned **CONDITIONAL PASS**.
**Verdict:** PASS — an assessment now has to be *issued* by an authorized
verifier, not merely *sealed* by a caller. Reverting the authorization gate
fails 7 tests that pass with it; the pre-fix code accepted every one of those
seven.

---

## 1. The gap the audit found

T12.1.1 proved that a **sealed** assessment cannot be edited. It never proved
that the sealed assessment was **issued**. The two properties are different:

* **Integrity** — the contents have not changed since they were sealed.
* **Authenticity** — the contents were produced by an authorized verifier.

T12.1.1 delivered integrity only. Its own §6 residual limitation said so: a
caller with code execution could "construct eligible `SegmentProvenance`
records, recompute the seal with `seal()`, and re-seal the result."

That limitation was wider than it read. It did not require code execution. The
public API was sufficient:

```python
seg = SegmentProvenance(
    label="A",
    source_authoritatively_verified=True,
    segment_associated=True,
    value_bound=True,
    ev_bound=True,
    period_validated=True,
    methodology_validated=True,
    multiple_evidence_verified=True,      # <-- the flag that matters
    evidence_fingerprint="...",
    economic_activity_validated=True,
    valuation_basis_validated=True,
    reconciliation_validated=True,
    ...
)
assessment = SegmentProvenanceAssessment(segments=(seg_a, seg_b))
assessment = dataclasses.replace(assessment, content_seal=assessment.seal())
assessment.formal_eligibility()   # True — and it is not evidence
```

Every field is a plain constructor argument. `seal()` is a public method. A
correctly sealed, perfectly intact assessment with no verifier behind it
granted formal-evidence status.

### 1.1 Implied requirements

The audit's findings imply three further requirements, all now implemented:

1. **Canonical numeric fingerprint.** The live segment and its serialized
   payload must fingerprint identically, or valid results are refused for
   representation reasons (`0.1 + 0.2` vs `0.3`).
2. **Non-finite rejection.** `NaN`/`±Infinity` cannot describe a filing and
   must never satisfy a numeric gate.
3. **JSON-safe reporting.** The authority must not enter `breakdown`, which is
   serialized. Precision must survive the payload so the fingerprint can be
   re-derived.

## 2. The fix

### 2.1 Issuance authority

A receipt is minted by exactly one function — `assess_segment_set`, the only
place that consults a `SourceVerifier`:

```python
_ISSUANCE_KEY: bytes = secrets.token_bytes(32)   # process-private

def _issuance_receipt(assessment):
    payload = {
        "assessment_id": id(assessment),
        "content_seal": assessment.content_seal,
        "segments": [id(s) for s in assessment.segments],
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hmac.new(_ISSUANCE_KEY, blob.encode(), hashlib.sha256).hexdigest()
```

The receipt is an HMAC over the assessment's **identity**, its seal, and the
identity of each segment object. It is therefore:

| Property | Mechanism |
|---|---|
| Unforgeable | requires `_ISSUANCE_KEY`, which is process-private |
| Non-transferable | names the exact segment objects it was minted for |
| Not reproducible by copy | `copy`/`deepcopy` create new segment objects → new ids |
| Not serializable | `as_dict()` omits it; a reload cannot restore it |
| Not revived by `id()` reuse | a live-object registry checked with `weakref` |

`formal_eligibility()` checks the receipt **first**:

```python
if not _is_issued(self):
    return False
return all(s.formally_eligible for s in segments)
```

### 2.2 Why a registry, not just an `id()`

`id()` is unique only among *live* objects; a freed address can be reused.
Storing `id → receipt` alone would let a later object inherit an earlier
object's authorization. The registry stores `id → (weakref, receipt)` and
`_is_issued` requires `ref() is assessment`, so a recycled address fails
closed. `weakref.finalize` drops the entry when the object dies, so the
registry does not grow without bound (test B11).

### 2.3 Authority leaves `breakdown`

`breakdown` is serialized and is the reporting surface. A credential must not
live there — anything in it is a reusable, copyable token. The authority is
therefore a field on `ValuationResult`:

```python
@dataclass
class ValuationResult:
    ...
    evidence_authority: Optional[Any] = None   # the immutable assessment
```

`is_formal_evidence()` reads that field. `breakdown["segment_provenance"]`
remains a plain dict and is explicitly inert — a caller rewriting it changes
nothing (test B3).

### 2.4 Canonical fingerprint

```python
_CANONICAL_SIGNIFICANT_DIGITS = 15

def _canonical_number(value):
    if value is None: return None              # distinct from 0
    if isinstance(value, bool): raise TypeError
    number = float(value)
    if not math.isfinite(number): return "<non-finite>"
    if number == 0.0: return "0"               # collapses -0.0
    return format(number, f".{_CANONICAL_SIGNIFICANT_DIGITS}g")
```

15 significant digits is the smallest count that collapses binary
representation noise while surviving a JSON round-trip (CPython emits at most
17). Verified:

| Input | Canonical form |
|---|---|
| `0.1 + 0.2` | `"0.3"` |
| `0.3` | `"0.3"` |
| `1/3` | `"0.333333333333333"` |
| `-0.0` | `"0"` |
| `None` | `None` |
| `nan` / `inf` | `"<non-finite>"` |

Meaningful differences stay distinct: `1e10` vs `1e10 + 1`, `18.0` vs
`18.0001`, and `1e14` vs `1e14 + 1e6` all produce different digests (test E3).

### 2.5 Precision preserved in the payload

`SOTPSegment.as_dict()` used to round `segment_ev`/`revenue` to 2dp and
`applied_multiple` to 3dp. The live segment is not rounded, so the two
fingerprints disagreed for any value that does not survive that rounding — the
false negative the audit reported. Rounding is removed; the canonical form
handles representation on both sides (test E7, E10).

### 2.6 The attested multiple must match the applied multiple

Adding an attestation path introduced a new attack surface, closed in the same
change. A resolver may now report a comparator multiple under
`verified_values["multiple"]`. That attestation authorizes **only its own
value**:

```python
if multiple_attested:
    if math.isclose(float(multiple), float(attested_multiple), ...):
        multiple_verified = True
    else:
        reasons.append("applied multiple ... does not match the "
                       "verifier-attested multiple ...")
```

Without it, a caller could obtain an attested 30× and apply a plausible 25×
with a self-consistent EV, and the EV identity would still hold (test D4).

No production resolver supplies `verified_values["multiple"]`, so the
fail-closed policy is unchanged: a real pipeline run still cannot reach formal
eligibility. The path exists so the *rule* can be shown to say yes through an
authorized producer (test C1–C4), rather than by hand-building records.

## 3. Verification

### 3.1 Adversarial suite

`tests/test_t12_1_2_evidence_authenticity.py` — **56 tests**.

| Group | Attacks / properties | Tests |
|---|---|---|
| **A. Public construction cannot manufacture eligibility** | hand-built + `seal()` refused; placed on a result, still refused; repeated `seal()` never accumulates authority | A1–A3 |
| **B. Unauthorized issuance fails closed** | direct constructor; duck-typed look-alike; modified reporting dict; replaced object; `copy`/`deepcopy`; `pickle`; JSON round-trip; forged receipt; cross-result reuse; forged evidence identity; registry does not leak | B1–B11 |
| **C. Authorized issuance still works** | verifier-issued assessment reaches eligibility; valid seal; computes a value; enters Model Agreement; revenue-only resolver stays fail-closed | C1–C5 |
| **D. Post-issuance mutation** | 15 parametrized field mutations; segment swap; payload mutation; attested-vs-applied mismatch; NaN/±Inf | D1–D5 |
| **E. Canonical fingerprint** | representation noise collapses; equivalent forms agree; material differences stay distinct; non-finite sentinel; `None ≠ 0`; bool rejected; live = payload; determinism across `PYTHONHASHSEED`; precision fix does not admit a mutation; end-to-end false negative gone | E1–E10 |
| **F. Downstream** | `is_formal_evidence()` is authoritative; APPROXIMATE never enters consensus; excluded models keep no weight; non-SOTP models unaffected | F1–F4 |
| **S. Serialization boundary** | breakdown JSON-safe; report carries no authority; deserialization cannot recreate eligibility; no reusable credential exported | S1–S4 |

### 3.2 Negative controls

Each fix was reverted individually and the suite re-run, to prove the tests
measure the boundary rather than restate it.

| Reverted | Result | Meaning |
|---|---|---|
| `_is_issued()` forced to `True` (T12.1.1 world) | **7 failed** — A1, A3, B1, B5, B6, B8, B9 | the authenticity boundary is real |
| `_canonical_number` back to `repr(number)` | **1 failed** — E1 | the canonicalisation is real |
| `as_dict()` rounding restored | **2 failed** — E7, E10 | the precision fix is real |

Every reverted file was restored and re-verified afterwards.

### 3.3 Regression

| Run | Result |
|---|---|
| Full suite, fixed order | **1960 passed, 7 skipped** |
| T12.1.2 alone, random order | **56 passed** |
| T12.1.1 + T12.1 + T12.1.2 + fail-closed | **110 passed** |

Baseline before this phase was 1904 passed, 7 skipped. 1904 + 56 = 1960
exactly: the new suite adds tests and breaks none.

**Snapshot drift: none.** `tests/golden/report_fingerprints.json` md5 is
`fa07d5e44c59888cfb69e65a88b5750a` before and after — identical to the T12.1.1
value. `git status tests/golden/` is empty.

### 3.4 Files changed

| File | Change |
|---|---|
| `analysis/segment_provenance.py` | issuance authority, canonical fingerprint, `_PayloadView`, extended seal, attested-multiple binding |
| `models/base.py` | `ValuationResult.evidence_authority` field; `is_formal_evidence()` reads it |
| `models/sotp.py` | payload precision preserved; authority attached to the result |
| `tests/test_t12_1_1_provenance_assessment_integrity.py` | updated to the new contract (positive control now goes through issuance) |
| `tests/test_t12_1_2_evidence_authenticity.py` | new — 56 tests |

## 4. Residual limitation (stated plainly)

A caller who can execute arbitrary Python **in this process** can still obtain
formal standing. They can read `_ISSUANCE_KEY`, mint a receipt, or patch
`formal_eligibility` directly. This is not closable by an in-process mechanism:
any check the verifier can perform, an attacker with the same privileges can
perform or replace.

What the fix does close is the gap the audit actually found — **forgery through
the public API**. Constructing records, calling `seal()`, rewriting the
reporting dict, copying, pickling, serializing, transplanting between results,
and forging an identity are all refused. That is a strictly smaller attack
surface than "any caller who can call a constructor", and it is the boundary
T12.1.2 set out to establish.

The remaining exposure requires the attacker to already hold code execution in
the valuation process, at which point they can also change the number the
report prints.

## 5. Governing principle

宁可少一只 Solved，也不能多一只错误的 Solved。

Every prior gap erred toward *admitting* a non-evidence result. Each change here
errs toward refusal: no receipt, a stale registry entry, a mismatched payload,
a non-finite primitive, or a seal that no longer recomputes all return `False`.
The cost is a SOTP that stays diagnostic; the benefit is that no diagnostic can
be published as a formal target.
