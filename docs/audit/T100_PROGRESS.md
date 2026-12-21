# T100 Progress — Phase A: Authenticated SEC Filing-Instance Fetch + Identity Binding

## Status
Phase A implemented: raw-byte fetch via `SecEdgarClient.fetch_raw` + deterministic
CIK/accession/form/period/URL/SHA256 identity binding. HEAD `fd99f4f` unchanged.
No provenance mint, no positive qualification path.

## Changed
- `data/filing_share_extractor.py` (`8307c457…`): `FilingInstanceIdentity`;
  `_normalize_cik` / `_url_identifies` / `build_filing_identity` /
  `fetch_filing_instance_authenticated`; `extract()` uses the authenticated fetch
  (decode at boundary, no `r.text` fallback); `_get_latest_filings` carries `cik`.
- `tests/test_t100_sec_filing_instance_phase_a.py` (`545b6d33…`): new (26).

## Verified
- Raw bytes hashed (not decoded/re-serialised); empty/HTTP-failure/host/scheme/
  traversal rejected; caller cannot supply bytes or hash; identity validated
  against submissions record + URL; rebinding rejected; companyfacts vs
  filing-instance separate.
- Mutation **8/8 executed and caught**; 2 not executed and stated honestly
  (r.text fallback needs network; companyfacts/filing-instance conflation has no
  clean production mutation — separation is asserted directly).
- Regression: top-level 3390/21; stress 165/1 + 18; audit 1673/3 →
  **5246 passed / 25 skipped / 0 failed**. Ruff clean.
- T66/T93/T95/T97 files byte-identical; `ShareFact.provenance` remains `None`.
- Fail closed without `SEC_CONTACT_EMAIL` (no silent `r.text` fallback).

## Final status
- Genuine SEC ShareFact producer: NOT AVAILABLE
- Genuine positive SEC ShareFact path: NOT AVAILABLE
- ShareFact provenance: NOT MINTED
- Live qualification wiring: NOT AUTHORIZED
- Production readiness: BLOCKED
- M5: PROHIBITED
