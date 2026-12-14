# T61 Progress — Role A SEC provenance boundary fix

## Status: implementation complete — pending Role B review

## Done
- F1 root cause: isinstance(client, SecEdgarClient) was the only provenance proof; the
  class is injectable/subclassable/monkeypatchable and sha256 is body-integrity not origin.
- Fixed analysis/sec_evidence_ingestion.py:
  - client optional; client=None -> internally constructed SecEdgarClient() -> independent=True
    (failed construction -> SOURCE_NOT_INDEPENDENT); caller/test client -> independent=False
    (non-SecEdgarClient -> SOURCE_NOT_INDEPENDENT).
  - new CUTOFF_INVALID + _normalise_cutoff() (tz-aware mandatory, UTC-normalised).
- New tests/test_t61_sec_provenance_boundary.py (29 tests). Updated 2 T59 assertions
  (independent True->False for the test seam).
- Mutation: source-boundary disabled -> 9 failed; cutoff disabled -> 3 failed; restored
  sha256 6905e007… (verified).
- Full suite: 4922 passed / 26 skipped / 0 failed. Ruff E4,E7,E9,F clean.

## Hashes
- analysis/sec_evidence_ingestion.py 6905e0079b82cf83749aaee887da44d91fa1936682046a4227f71410a1caef90
- tests/test_t61_sec_provenance_boundary.py 7790fbd3fc08d1975119d97a8c87c5426e0b7821e7e97e695dda12f2a7cf3fc1
- tests/test_t59_m3_sec_ingestion_integration.py f24aed67597cc51ebd32fcb6f781582e39b6bcdc9673060d3485979a0c5e131d
- composer (unchanged) b7a82d9d8053c86a881a15f21c631569894c34b39f062a70d38d8f02d85e6f9f
- HEAD 4f617bc (unchanged)

## Not done (honest)
- class-level monkeypatch runtime-tampering limit NOT closed (documented + test).
- No M5, no live wiring, no signer, no TTM/BS, no commit.
