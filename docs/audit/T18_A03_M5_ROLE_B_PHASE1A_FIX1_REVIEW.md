# T18-A03-M5 — ROLE B PHASE 1A FIX1 INDEPENDENT REVIEW

Auditor: Role B (independent)
Audit target: immutable FIX1 backup commit `05830acda6f1289a44101f74c9822726d290f6dc`
Parent: `d6be0ce2f31902978cc16890fd6edab41844cd2a`
Status: **REJECT — BLOCKER FOUND**

Role B performed this review independently from the FIX1 implementation report. The
implementation report was not treated as proof of correctness.

---

## A. Overall verdict

**REJECT.**

One BLOCKER is independently reproduced: the composer does not treat the M4
`MULTIPLE_OBSERVATIONS` refusal as a conflict, and issues a `QUALIFIED`
capability for a same-value multi-filing group that M4 refuses as ambiguous.
This is a direct violation of FIX-2's requirement that the composer must not
issue `QUALIFIED` when M4 returns a conflict refusal.

Phase 1B remains prohibited.

---

## B. Repository baseline and integrity

| Item | Value |
|---|---|
| Branch during review | `backup/t18-a03-m5-phase1a-fix1` |
| Audit HEAD | `05830acda6f1289a44101f74c9822726d290f6dc` |
| Parent | `d6be0ce2f31902978cc16890fd6edab41844cd2a` |
| Backup commit contents | exactly 4 files (module, `analysis/__init__.py`, test, FIX1 report) |
| Local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` (unchanged) |
| External remote `main` | `6ba79bab0cfb6e432578bf5255e16516ce39d6da` (acknowledged; not modified by this task) |
| Remote backup SHA | `05830acda6f1289a44101f74c9822726d290f6dc` — matches local exactly |

Phase 0 artifact SHA256 values were re-verified unchanged (baseline, test spec,
revisions 1–4, Role B reviews). No Phase 0 document, M2/M3/M4 source, or
ReverseDCF/SOTP consumer was modified by Role B. Role B created only this review
document.

External main advance `38cf7ab..6ba79bab` does not touch FIX1-adjacent files
(`analysis/__init__.py`, `data/pit_cutoff_resolver.py`, `data/filing_facts.py`,
`data/sec_concept_resolver.py`, the FIX1 module/tests). It was acknowledged as
authorized for this audit and was not merged, rebased, or cherry-picked.

---

## C. Independent reproduction steps

- Read the complete FIX1 source and the M2/M3/M4 contracts directly.
- Ran 42 independent adversarial probes covering provenance, M4 integration,
  required facts, fail-closed policies/exceptions, and capability issuance.
- Ran the new module tests, the audit suite, the full suite with and without the
  new module, lint, and the three reported pre-existing failures.
- Reproduced the three reported failures at the parent commit `d6be0ce` in a
  temporary archive (`git archive d6be0ce`), proving they are pre-existing.
- Reproduced the BLOCKER below with real M2/M3/M4 dataclasses.

---

## D. Provenance audit (FIX-1) — PASS

Independently reproduced:

| Case | Observed |
|---|---|
| Observation SHA `a*64`, mapping SHA `b*64` | `PARTIAL`; `MAPPING_NOT_AUTHORIZED`; fact `REJECTED` with `CONCEPT_MAPPING_PROVENANCE_MISMATCH`; `qualified=None` |
| Observation evidence `e1`, mapping evidence `e2` | same refusal |
| Both SHA and evidence differ | same refusal |
| Exact SHA + evidence match | `QUALIFIED`; capability issued |
| One mapping reused across two observations with different SHA | matching fact `QUALIFIED`; mismatching fact `REJECTED` with provenance mismatch; snapshot `PARTIAL` |
| Missing/blank observation SHA | refused |
| Missing/blank mapping SHA | refused |
| Wrong-type mapping SHA | refused |

The M3 local-name/taxonomy binding is still enforced by M4; the composer adds the
document-identity binding (`source_sha256`, `source_evidence_id`) using the
authoritative M3 `ConceptIdentity` and M2 `SecProvenance` fields. No mismatch
produced a `QUALIFIED` capability.

M2 value integrity was also verified: `None`, string, bool → `VALUE_MISSING`;
NaN/±inf → `VALUE_NON_FINITE`; none qualified. A `datetime` used as `period_end`
is rejected by M2 (`PERIOD_END_INVALID`). Exact-type checks reject
`FilingFactObservation`/`SecProvenance`/`ConceptIdentity` subclasses.

---

## E. Cutoff resolver audit (FIX-2) — BLOCKER

### BLOCKER-1 — `MULTIPLE_OBSERVATIONS` is not treated as a conflict

- **Severity:** BLOCKER.
- **Source:** `analysis/historical_evidence_snapshot.py::compose_snapshot`,
  line 1099:
  ```python
  conflict_codes = {
      code.value for code in m4_snapshot.reason_codes
  } & {"CONFLICTING_FILINGS", "DUPLICATE_ACCESSION_CONFLICT"}
  ```
- **M4 contract:** `data/pit_cutoff_resolver.py::_conflict_code` (lines 307-317)
  returns `MULTIPLE_OBSERVATIONS` when a deduped group has more than one distinct
  observation but **equal values** (different accessions). The docstring states:
  “Equal values across distinct filings are NOT equivalence, so a same-value
  multi-filing set is still ambiguous (`MULTIPLE_OBSERVATIONS`).”
  `_resolve_group` returns `CutoffStatus.REFUSED` for that group.
- **Reproduction (independently run):**
  ```python
  a = obs(value=1.0, accession="0000320193-24-000001")
  b = obs(value=1.0, accession="0000320193-24-000002")
  resolve_cutoff_snapshot([a, b], CUT)
  # CutoffStatus.REFUSED, reason_codes=['MULTIPLE_OBSERVATIONS']
  compose_snapshot(..., observations={"a": a, "b": b},
                   mappings={"a": mapping(), "b": mapping()},
                   required=("a", "b"))
  # SnapshotStatus.QUALIFIED, qualified=True, codes=[],
  # facts a/b both QUALIFIED with value 1.0
  ```
- **Observed:** composer returns `QUALIFIED` and issues a capability.
- **Optional-fact variant (independently run):** required `revenue` on a different
  concept; optional `a`/`b` share a concept/period/value with different
  accessions. M4 refuses `a`/`b` with `MULTIPLE_OBSERVATIONS`; the composer
  returns `QUALIFIED` and qualifies `a`, `b`, and `revenue`.
- **Expected:** at least `PARTIAL`/`REFUSED` with a restatement/ambiguity code,
  `qualified=None`, and the ambiguous facts not qualified.
- **False ELIGIBLE possible:** yes — the composer issues a capability for a group
  M4 refuses as ambiguous.
- **Remediation required:** add `"MULTIPLE_OBSERVATIONS"` to the composer's
  conflict-code set at line 1099 (and map it to
  `SnapshotReasonCode.RESTATEMENT_CONFLICT` if needed). Add a regression test in
  `TestM4ConflictIntegration`; re-run the audit.

### Other M4 cases — PASS

| Case | Observed |
|---|---|
| Different accessions, differing values | `PARTIAL`; `RESTATEMENT_CONFLICT`; both facts rejected; `qualified=None` |
| Same accession, differing values | `PARTIAL`; `RESTATEMENT_CONFLICT`; both facts rejected; `qualified=None` |
| Non-conflicting concepts/periods | `QUALIFIED` |
| Cutoff-excluded filing | `PARTIAL`; `FUTURE_INFORMATION`; `qualified=None` |
| Missing/invalid cutoff | `REFUSED`; `INVALID_CUTOFF`; `qualified=None` |
| Resolver raises | `REFUSED`; `SNAPSHOT_ERROR`; `qualified=None` |
| Input order reversed (conflict and qualified cases) | same status; identical fingerprint |
| Identical duplicate observations | `QUALIFIED` with equal values |

The M4 integration is genuine (`resolve_cutoff_snapshot` is called), but the
conflict-code set is incomplete.

---

## F. Required-facts audit (FIX-3) — PASS

| Case | Observed |
|---|---|
| `required=()` | `CompositionInputError` (no snapshot) |
| `required`/`optional` overlap | `CompositionInputError` |
| Duplicate required/optional names | `CompositionInputError` |
| Undeclared observation | `CompositionInputError` |
| Undeclared mapping | `CompositionInputError` |
| Invalid name (non-string/blank) | `CompositionInputError` |
| Missing required observation | `PARTIAL`; `MISSING_REQUIRED`; `qualified=None` |
| Empty input | `REFUSED`; `NO_OBSERVATIONS`; `qualified=None` |
| Wrong container types (`observations`/`mappings` list, `required=None`) | `CompositionInputError` |

No incomplete required evidence produced a `QUALIFIED` capability.

---

## G. Fail-closed audit (FIX-4) — PASS for ordinary inputs

| Case | Observed |
|---|---|
| String/unknown `period_policy` | `CompositionInputError` |
| `cross_accession_policy="single_accession"` | `CompositionInputError` (no silent ALLOW) |
| String `composition_policy` | `CompositionInputError` |
| Canonicalization raises | `REFUSED`; `SNAPSHOT_ERROR`; `qualified=None` |
| Issuance raises | `REFUSED`; `SNAPSHOT_ERROR`; `qualified=None` |
| Malformed observation (`object()`) | `REFUSED`/`PARTIAL`; `qualified=None` |
| Eligibility layer raises | `REFUSED`; `SNAPSHOT_ERROR`; `qualified=None` |

**LOW residual:** a hostile same-process `Mapping` subclass whose `__iter__` /
`__len__` / `get` raises can escape as an unexpected `RuntimeError` (it does not
become `ALLOW`/`QUALIFIED`). This is same-process malicious code, outside the
accepted threat model. Ordinary malformed inputs fail closed with
`CompositionInputError`.

---

## H. Capability issuance audit — PASS within the threat model

| Case | Observed |
|---|---|
| External `_build` without token | `QualificationError` |
| External `_build` with forged token | `QualificationError` |
| Mutating a fact field on an issued snapshot | `require_qualified` rejects |
| Forging `_mac` | rejects |
| Mutating `canonicalization_version` | rejects |
| Mutating cutoff/entity/payload | rejects |
| `dataclasses.replace` / pickle / subclass | refused |
| `object.__new__(QualifiedSnapshot)` | gate rejects |
| Empty required-facts capability | impossible (`required=()` raises) |
| Distinct enum classes with same value | distinct canonical bytes |
| Non-`str` enum | `CanonicalizationError` |

**Out-of-threat-model notes:** module-private `_ISSUANCE_TOKEN` /
`_CAPABILITY_KEY` can be imported by same-process malicious code;
`object.__new__(HistoricalEvidenceSnapshot)` can construct a QUALIFIED snapshot
without the token, but it does not produce a `QualifiedSnapshot` capability, and
the public authorization boundary is `require_qualified`. These are explicitly
outside the accepted threat model.

---

## I. Test-quality assessment

- 191 tests total (107 original + 84 new); all pass.
- The “all 17 reason codes” test genuinely asserts each code through derivation;
  the status-enum invariant test is legitimate. No vacuous assertion was found.
- The new provenance, required-facts, malformed-input, and issuance-boundary
  tests assert status, codes, gate behavior, and absence of a false capability.
- The fingerprint field tests are white-box, but the new issuance-boundary tests
  mutate issued snapshots and assert end-to-end gate rejection.
- No order dependence or state pollution was found in the new tests; monkeypatch
  and try/finally restorations are used.
- **MEDIUM test gap:** there is no test for the M4 `MULTIPLE_OBSERVATIONS`
  conflict. `TestM4ConflictIntegration` covers `CONFLICTING_FILINGS` and
  `DUPLICATE_ACCESSION_CONFLICT` only. This gap allowed BLOCKER-1 to pass.
- **LOW test gap:** missing/blank/wrong-type provenance and resolver-exception
  paths are covered by independent probes but not by dedicated new regression
  tests.

---

## J. Regression results (independently run)

| Command | Result |
|---|---|
| `pytest -q tests/audit/test_t18_a03_m5_snapshot_composer.py` | **191 passed** |
| `pytest -q tests/audit` | **1606 passed** |
| `pytest -q` | **4281 passed, 25 skipped, 2 failed, 1 error** |
| `pytest -q --ignore=tests/audit/test_t18_a03_m5_snapshot_composer.py` | **4090 passed, 25 skipped, same 2 failed, 1 error** |
| `ruff check --select E4,E7,E9,F` (changed files) | **All checks passed** |

Pre-existing failures independently reproduced at the **parent commit
`d6be0ce`** in a temporary archive:

- `tests/test_c_f2_env_isolation.py::test_no_test_module_writes_env_at_import_time`
  — fails alone (1 failed, 10 passed) at both `d6be0ce` and FIX1.
- `tests/test_c_f2_env_isolation.py::test_nested_pins_restore_to_the_outer_value`
  — passes alone; fails when `tests/audit/test_t16_adversarial_solved.py` is
  collected first, at both `d6be0ce` and FIX1 (2 failed, 41 passed). The offender
  writes `os.environ.setdefault` at import time (lines 24-25).
- `scripts/test_phase1_refactoring.py::test_share_count` — `fixture 'ticker' not
  found` at both `d6be0ce` and FIX1.

These are not introduced by FIX1. The FIX1 module adds 191 passing tests and does
not introduce new failures.

---

## K. Remaining findings and severity

| ID | Severity | Finding |
|---|---|---|
| BLOCKER-1 | **BLOCKER** | `MULTIPLE_OBSERVATIONS` (same-value multi-filing, different accessions) is refused by M4 but accepted as `QUALIFIED` by the composer. False capability. |
| MEDIUM-1 | MEDIUM | M4 `_bind_mapping_identity` still does not compare `source_sha256` / `source_evidence_id`; the composer compensates, but other M4 consumers remain exposed (out of Phase 1A scope). |
| MEDIUM-2 | MEDIUM | Production M2/M3 `source_evidence_id` formats must align; otherwise the composer refuses all mappings (fail-closed, non-functional). Verify in Phase 1B. |
| MEDIUM-3 | MEDIUM | Missing regression test for `MULTIPLE_OBSERVATIONS`; this allowed BLOCKER-1. |
| LOW-1 | LOW | Hostile same-process `Mapping`/iterable can raise unexpected `RuntimeError`; out of threat model; no false QUALIFIED. |
| LOW-2 | LOW | `required`/`optional` accept dict/set (keys); permissive but not a false-QUALIFIED path. |
| LOW-3 | LOW | `INVALID_CUTOFF`/`CIK_INVALID` diagnostics identify the invalid field but do not echo the rejected value; the FIX1 report's “record the rejected input” is slightly overstated. |
| LOW-4 | LOW | `_ISSUANCE_TOKEN` / `_CAPABILITY_KEY` and `object.__new__(HistoricalEvidenceSnapshot)` are same-process bypass surfaces; outside the threat model. |
| LOW-5 | LOW | Missing/blank/wrong-type provenance and resolver-exception paths are probe-covered but not dedicated regression tests. |

---

## L. Exact source/test references

- `analysis/historical_evidence_snapshot.py:1099` — incomplete conflict-code
  set (`{"CONFLICTING_FILINGS", "DUPLICATE_ACCESSION_CONFLICT"}`).
- `data/pit_cutoff_resolver.py:82` — `MULTIPLE_OBSERVATIONS` enum member.
- `data/pit_cutoff_resolver.py:307-317` — `_conflict_code` returns
  `MULTIPLE_OBSERVATIONS` for equal values across distinct filings.
- `data/pit_cutoff_resolver.py::_resolve_group` — returns `REFUSED` for
  `MULTIPLE_OBSERVATIONS`.
- `tests/audit/test_t18_a03_m5_snapshot_composer.py:937` —
  `TestM4ConflictIntegration`; no `MULTIPLE_OBSERVATIONS` test.
- `analysis/historical_evidence_snapshot.py:638-639` — restatement mapping for
  `DUPLICATE_ACCESSION_CONFLICT` / `CONFLICTING_FILINGS`; no
  `MULTIPLE_OBSERVATIONS` entry.

---

## M. Narrowly scoped remediation task (not implemented by Role B)

1. Add `"MULTIPLE_OBSERVATIONS"` to the conflict-code set in
   `compose_snapshot` (`analysis/historical_evidence_snapshot.py:1099`).
2. Map `MULTIPLE_OBSERVATIONS` to `SnapshotReasonCode.RESTATEMENT_CONFLICT` (or
   a dedicated ambiguity code) so the snapshot is at least `PARTIAL` and no
   capability is issued.
3. Add regression tests:
   - required same-value multi-filing (different accessions) → not `QUALIFIED`,
     `qualified=None`;
   - optional same-value multi-filing → not `QUALIFIED`;
   - control: different accessions with differing values remains refused.
4. Re-run the Phase 1A suite, audit suite, full suite, and lint; submit for
   independent re-review.

---

## N. Final verdict

**REJECT — BLOCKER FOUND.**

The FIX1 backup is intact and remote-verified; the provenance, required-facts,
fail-closed, and capability-issuance work is largely sound and well tested. But
FIX-2 is incomplete: a group M4 refuses as `MULTIPLE_OBSERVATIONS` can still
receive a `QUALIFIED` capability. Under the governing principle “better one fewer
SOLVED than one wrong SOLVED”, this must be fixed before Phase 1A can be
accepted.

**Phase 1B remains prohibited until a separate explicit authorization is issued
after a Role B ACCEPT.**
