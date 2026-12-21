# T135 — Financial Evidence → Qualification Adapter: ARCHITECTURAL BLOCKER (stop + report)

Role A. Per the task's instruction — *"If implementation reveals an architectural blocker, stop and
report it instead of creating an unsafe workaround"* — this reports the blocker. **No source/test
changes were made.**

## Integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` before **and** after (unchanged).
- Protected baseline unchanged (spot-verified): ingestion `c20f994c`, bridge `2ebb5a69`, builder
  `b1cdfa67`, qualification `598730d4`, D4 `57638118`, PIT gate `003eb0d4`, telegram `e4403721`.
- `production_signer_status() == UNAVAILABLE_NO_KEY`.
- Files added/modified by T135: **none** (only this report + progress doc).

## Verified pipeline trace (read-only)

`ingest_sec_evidence(client=None)` → `SecIngestionResult.status = EVIDENCE_READY_UNQUALIFIED`
(genuine, independent, signed-capability) → `bridge_sec_evidence` →
`BridgeResult.status = EVIDENCE_BRIDGED_UNQUALIFIED` (annual observations + M3 mappings) →
`build_qualification_context(observations=, mappings=)` → **`REJECTED`, `context=None`**.

Executed concretely with the isolated T61/T64 fixtures:
- ingest `EVIDENCE_READY_UNQUALIFIED`, bridge `EVIDENCE_BRIDGED_UNQUALIFIED`;
- builder `REJECTED` (`context=None`) — first at `TARGET_TICKER_MISSING`/`SECURITY_IDENTITY_UNVERIFIABLE`
  on the minimal fixture, and by design at `CONTEXT_PROVENANCE_UNATTESTED`/`CONTEXT_TTM_PERIOD_MISMATCH`
  on a full context.
- The **existing** test `test_builder_context_fails_closed_on_annual_only_bridge` (T64) **passes**
  and its docstring states: *"A FULL qualified context needs currency + TTM/shares/FCF binding,
  which annual-only evidence cannot supply. The builder must refuse (fail-closed), never mint
  QUALIFIED from annual evidence alone."*

Regression: `tests/test_t61_sec_provenance_boundary.py` + `tests/test_t64_sec_evidence_bridge.py`
→ **67 passed**; the annual-only rejection test → **1 passed**.

## The architectural blocker

A **financial-only** adapter (`ingest → bridge → builder`) **cannot** produce a qualified context:

1. **Annual-only evidence is insufficient.** The SEC ingestion yields *annual* facts; the builder's
   `_validate_context` requires a full context (TTM/shares/FCF binding + currency + a **signed**
   `ProvenanceAttestation`). The builder **intentionally** returns `REJECTED` for annual-only
   evidence — this is asserted by an existing test and must not be weakened.
2. **The signing authority is unwired.** `analysis/production_signer.sign_context()` (the RSA
   attestation mint) has **no caller** anywhere in `analysis/`; `build_qualification_context`'s
   observations path **verifies** a `ProvenanceAttestation` (`CONTEXT_PROVENANCE_UNATTESTED`) but
   **never mints** one. Qualifying requires a `sign_context` step that does not exist in the
   production path.
3. **The production signing key is absent** (`UNAVAILABLE_NO_KEY`) — `sign_context` would raise
   `SignerUnavailable`; "no key ⇒ no trusted production Evidence" holds.
4. **The share-count evidence (D1–D4) is not wired** into the same `observations`
   (`build_share_count_evidence`/`share_evidence_to_observation` have no production caller), so the
   `shares_outstanding` observation the builder requires is absent.

A financial-only adapter would therefore **always** return `REJECTED` — a no-op that cannot reach a
qualified SOLVED. Wiring it would be misleading (it would not change behavior). The legitimate
completion needs all four pieces above, which are **out of T135's financial-only scope** and
include a security-sensitive signing step. Implementing that here would be the "unsafe workaround"
the task forbids (e.g., duplicating the builder's context construction + self-signing, or
fabricating shares).

## Explicit distinctions

- **Test-only successful orchestration:** **NOT achieved** — the builder intentionally rejects
  annual-only evidence; the orchestration cannot reach a qualified state even with test fixtures.
- **Production signer unavailable:** `UNAVAILABLE_NO_KEY` (verified).
- **Genuine production qualification:** **NOT possible** — no financial+share evidence + no signing
  + no key reach the qualification.

## Remaining blockers

- B1: `sign_context` unwired in the builder's observations path (needs a minimal builder change to
  mint the attestation **after** building, **before** validating).
- B2: production signing key not provisioned (ops: `UVE_EVIDENCE_SIGNING_KEY`/`MODULUS` +
  `UVE_ATTESTATION_PUBLIC_MODULUS`).
- B3: share-count evidence (D1–D4) not wired into the qualification `observations`.
- B4: full-context binding (TTM/shares/FCF + currency) not assembled from the SEC + share evidence.
- B5: no production caller chains `ingest → bridge → builder` (the adapter itself).

## Recommended T136 (dependency-ordered, smallest first)

1. **Provision the production signing key + verifier trust anchor** (ops).
2. **Minimal builder change**: in the observations path, `sign_context(context)` (when the signer is
   available) **before** `_validate_context` — using the existing signing primitive, no new API.
3. **Wire share-count evidence (D1–D4)** into the same `observations` (`shares_outstanding`).
4. **Wire the adapter** (`ingest → bridge → build_qualification_context`) at the entry point.
5. Apply the T134 unified PIT gate across the combined inputs.

## Verdict

**NOT READY — ARCHITECTURAL BLOCKER.** A financial-only adapter cannot produce a genuine SOLVED;
completing the path requires the signing step (B1), the key (B2), and share evidence (B3) — none of
which are in T135's financial-only scope. Stopping and reporting per the task; no unsafe workaround
created. No commit/push/merge/PR/deploy.
