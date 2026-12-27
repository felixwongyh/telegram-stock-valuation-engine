# T211 — Enforce Production-Independent Client for Tier-1 Submissions Verification

**Verdict: FIXED.** With `verify_submissions=True`, only the internally constructed production client
(`independent=True`) may satisfy Submissions verification. A caller-injected client — including an actual
`SecEdgarClient` with an injected transport — is refused **before any Company Facts or Submissions network fetch**.

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `e520d739dbaab2939abdf3df073549b1f22f628f`
(parent `f3ee89d99a20f62fd8d04642285d96608cf19ebb`).

---

## Defect (T210 contract violation)
T210's guard used `isinstance(client, SecEdgarClient)` when `verify_submissions=True`. A caller could construct a real
`SecEdgarClient` with an injected transport and pass it in: the binder ran, `independent=False`, yet ingestion returned
`EVIDENCE_READY_UNQUALIFIED`. The contract requires a non-production-independent client to fail closed when verification
is requested.

## Fix
In `analysis/sec_evidence_ingestion.py`, immediately after client resolution and **before** CIK resolution / any fetch:

```
if verify_submissions:
    if not independent:            # independent is True ONLY for client=None
        return SOURCE_NOT_INDEPENDENT
               reason: SUBMISSIONS_VERIFICATION_REQUIRES_PRODUCTION_INDEPENDENCE
    # additional guard (defence-in-depth; independent=True is always a real client)
    if not isinstance(client, SecEdgarClient):
        return SOURCE_NOT_INDEPENDENT
               reason: SUBMISSIONS_VERIFICATION_REQUIRES_REAL_CLIENT
```

`independent` is never inferred from `isinstance`, User-Agent, transport behavior, a caller boolean, or a successful
binding. The only accepted condition is the existing `client=None` construction path that sets `independent=True`.

## Refusal behavior (caller-injected client + verify_submissions=True)
- `status = SOURCE_NOT_INDEPENDENT`
- `reasons` contains `SUBMISSIONS_VERIFICATION_REQUIRES_PRODUCTION_INDEPENDENCE`
- `independent is False`, `provenance is None`, `submissions_binding is None`
- **No Company Facts request and no Submissions request** (the guard returns before any `fetch_*`).

## Production behavior preserved
`run_sec_evidence_pilot` → `ingest_sec_evidence(client=None, verify_submissions=True)` → controlled `SecEdgarClient` →
Company Facts → Submissions binder → composition/reconciliation. The pilot's explicit `verify_submissions=True` is
unchanged; `client=None` yields `independent=True`, so the guard passes and the binder runs.

## Default-off compatibility preserved
A caller-injected client with the default `verify_submissions=False` retains its existing test-only behavior (T64
isolation). The legacy test seam is not globally prohibited.

## Tests
- `tests/test_t210_submissions_production_wiring.py` → **21 passed**:
  - `test_caller_client_with_verify_is_refused_before_any_fetch` (real `SecEdgarClient` + injected transport,
    `verify_submissions=True`): `SOURCE_NOT_INDEPENDENT`, reason
    `SUBMISSIONS_VERIFICATION_REQUIRES_PRODUCTION_INDEPENDENCE`, `independent False`, `provenance None`,
    `submissions_binding None`, `transport.calls == []` (no Company Facts, no Submissions).
  - `test_generic_fake_client_with_verify_without_real_client_check_refused` (fake + `require_real_client=False` +
    `verify_submissions=True`): `SOURCE_NOT_INDEPENDENT` with the same reason.
  - `test_fake_object_with_verify_refused`, `test_default_off_preserves_legacy_behavior`, and the success/shard/failure
    cases still pass.
- T64/T169/T202–T205 → **136 passed**; T47/T59/T61/T171 + T183/T185/T188/T191/T193/T195/T196/T197 → **241 passed**.
- Full suite: top-level **4195 / 21**, stress **183 / 1**, audit **1673 / 3** → **6051 passed / 25 skipped, 0 failed**.
  (One audit test failed once on an unrelated cross-file order/state flake — `test_fcf_component_bound_passes`; it has
  no ingestion references, passes in isolation, in its file, and on the full audit re-run.)
- Ruff `E4,E7,E9,F` on changed Python files: **All checks passed**.

## Preserved protections
T64 fake-client isolation; T66 provenance capability; `verify_production_provenance`; bridge attestation; T207 binder
behavior; T210 pilot wiring; production signer readiness. No financial calculation, mapping, period, sign, unit or
valuation logic changed.

## Remaining Tier-2 and signer limitations
- Tier-1 only: filing-metadata association; no filing-document/XBRL fact verification, no SEC-origin authentication.
- Production signer not provisioned (`UNAVAILABLE_NO_KEY`); no QUALIFIED/SOLVED path.
