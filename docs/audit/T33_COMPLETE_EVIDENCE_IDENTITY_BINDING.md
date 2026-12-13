# T33 — Complete Evidence Identity Binding and False-SOLVED Remediation

**Role:** Role A — Implementation and Remediation Engineer
**Branch:** `agent/t18-a03-m5-phase1a-fix2`
**Starting HEAD:** `0ffbb734cab70e0a1365a4e651bc723244e5fbff`
**Commit / push / merge / PR / deploy:** none
**M5:** NOT STARTED
**Production qualification readiness:** `BLOCKED`

## 1. Scope

T33 remediates the reproducible P0 findings in
`docs/audit/T32_ROLE_B_INDEPENDENT_T31_ACCEPTANCE_REVIEW.md` without redesigning
the Reverse DCF architecture and without changing any financial or economic
qualification threshold. T31 fixes that independently passed were preserved.

## 2. P0 remediation matrix

| T32 finding | Remediation | Evidence |
|---|---|---|
| P0-01 attestation binds only source records | `ProvenanceAttestation` now verifies an RSA signature over the **complete** canonical evidence context: ticker, security identifier, cutoff, share basis/concept, currency, policy, facts, mappings, derived facts, derived mappings, source records and provenance digest. | `analysis/evidence_context_builder.py::evidence_context_payload` / `evidence_context_digest` / `ProvenanceAttestation.verify` |
| P0-02 ticker change reuses attestation | Ticker and security identifier are in the signed payload and `_validate_context` rejects a target mismatch (`CONTEXT_TICKER_MISMATCH`, `CONTEXT_SECURITY_IDENTITY_MISMATCH`). | `_validate_context` |
| P0-03 cutoff change reuses attestation | Cutoff is in the signed payload; market `as_of` and `price_timestamp` must equal the context cutoff. | `_validate_context` |
| P0-04 currency/source-unit mismatch | Source-record units and observation units are collected; any mismatch with the evidence currency is refused; unsupported FX payloads are refused. | `currency_consistency`, `_validate_context` |
| P0-05 importable test issuance | `_issue_test_provenance`, `_PROVENANCE_TOKEN`, `_PROVENANCE_KEY` and `ProvenanceAttestation._issue` are removed from production. Production contains only the RSA public verification key. Test signing lives in `tests/support/t33_provenance.py`. | grep / T33 test |
| P0-06 private finalizer mints on deep copy | `_finalize_result` now consumes a one-shot lease keyed to the exact live result object. A deep/shallow copy has no lease; the call raises `PermissionError`. | `analysis/final_qualification.py::_begin_result_execution/_consume_result_execution`, `models/base.py::run` |
| P1 copied facts + identity replay | `evaluate_final_qualification` requires the exact executed facts object, the exact executed identity object and the exact live result object. Copies are refused. | `analysis/final_qualification.py::evaluate_final_qualification` |
| P1 stale serialized `breakdown["final_status"]` | Clones and serialized states demote the status snapshot; `validate_current_result_qualification` demotes it on a live refusal. The snapshot remains a display convenience, not authority. | `models/base.py::_clone/__getstate__`, `_demote_serialized_result` |

## 3. Direct-model validation

The public path

```python
ReverseDCFModel().run(data, profile, valuation_cutoff=..., qualification_context=context)
```

now calls the same complete `_validate_context` used by the production builder.
Previously the direct model path only called `qualify_valuation_inputs`, which
did not verify the attestation, target identity, currency or cutoff. This was a
bypass even when the builder path was correct.

## 4. Reproduction results

Positive control: `SOLVED`.

The following all return non-`SOLVED` through the public model path:

- observation value mutation after attestation;
- TTM aggregate value mutation;
- mapping mutation;
- source-record mutation;
- ticker substitution with the same CIK;
- CIK substitution;
- security-identifier substitution;
- cutoff / price-timestamp substitution;
- reporting-period substitution;
- source-record currency vs evidence currency mismatch;
- observation-unit mismatch;
- unsupported FX conversion payload;
- arbitrary caller-created signature;
- deep-copied result finalization;
- copied facts / copied identity replay;
- stale execution record;
- serialized `SOLVED` injection;
- dashboard and benchmark stale status.

## 5. Tests

Commands executed:

```text
python -m pytest tests/audit/test_t18_a04_valuation_qualification.py \
  tests/test_t33_complete_evidence_binding.py -q
74 passed

python -m pytest tests/test_t23_final_qualification.py \
  tests/test_t25_trusted_qualification.py \
  tests/test_t27_trusted_qualification.py \
  tests/test_t29_final_qualification_architecture.py \
  tests/test_t31_false_solved_remediation.py \
  tests/test_t33_complete_evidence_binding.py \
  tests/audit/test_t18_a04_valuation_qualification.py -q
204 passed

python -m pytest -q
4456 passed, 26 skipped, 0 failed, 0 errors
```

The T33 regression file is `tests/test_t33_complete_evidence_binding.py` (25
tests).

## 6. WMT / XOM

T32's replay already classified both as non-`SOLVED`
(`WMT = DATA_ERROR`, `XOM = UNQUALIFIED`). T33 did not weaken or alter those
qualification outcomes. The 49-ticker frozen replay remains part of the full
suite (`tests/stress/test_t03_data_integrity.py` and related stress tests).

## 7. Residual risks (not claimed closed)

1. **P1 — direct `result.breakdown["final_status"]` read.** The field is a
   display snapshot. Production dashboard/benchmark/expectation paths revalidate
   and the validator/clone/serialization demote it, but a caller that reads the
   raw dict without revalidation can still see the execution-time snapshot.
   It is not accepted as qualification authority.
2. **P2 — `QualifiedSnapshot` path.** The M5 snapshot path is not covered by the
   full evidence-context attestation; it has its own value validation. This
   remains a separate M5 authorization task.
3. **P2 — no genuine production M1–M5 ingestion.** `PRODUCTION_QUALIFICATION_READINESS`
   remains `BLOCKED`; the test-support signer is explicitly test-only.
4. **No commit / push / PR / deploy** was performed.

## 8. Verdict

T33 remediation is complete for the T32 P0 class and for the P1 exact-object
replay/stale-snapshot class. M5 must not begin automatically; a separate
authorization and independent audit are still required.
