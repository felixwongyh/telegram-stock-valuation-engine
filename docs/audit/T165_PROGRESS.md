# T165 Progress — Test/Production Trust-Anchor Separation

## Status
**IMPLEMENTED** (committed + pushed on `agent/t18-a03-m5-phase1a-fix2`; see final report for SHA).

## Change
- Removed the committed compromised test private key; `tests/support/t33_provenance.py` now generates
  an **ephemeral ~1200-bit RSA key pair at runtime** (stdlib Miller–Rabin), in memory only.
- `tests/conftest.py` injects test trust via a **scoped monkeypatch** of
  `analysis.evidence_context_builder._trusted_public_key` — it never sets
  `UVE_ATTESTATION_PUBLIC_MODULUS` (or any production env var).
- `analysis/evidence_context_builder.py` adds `_KNOWN_COMPROMISED_TEST_MODULUS`; the verifier returns
  `None` when the anchor equals it (secondary safeguard).
- Corrected T163 docs (appended a clear T165 correction) and the T163 test docstring.

## Verification (fresh)
- Focused (t165+t161+t163+t47+t47_identity+t37+t18_a04+t33+t23): **152 passed**.
- Previously-affected qualification files: **214 passed**.
- Full suite: top-level **3850 / 21 skipped**, stress **183 / 1 skipped**, audit **1673 / 3 skipped**
  → **5706 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed**.

## Constraints honored
Protected qualification/financial files untouched (hashes verified); no production key/signature/caller;
SEC ingestion unchanged; T137–T158 intact; T161/T162 docs preserved (excluded from commit); no
merge/PR/deploy.

## Limitation
Anchor authenticity (who provisioned a valid non-denylisted key) is out of scope; denylist covers only
the known compromised modulus. SEC authenticity BLOCKED. Not a production-readiness claim.
