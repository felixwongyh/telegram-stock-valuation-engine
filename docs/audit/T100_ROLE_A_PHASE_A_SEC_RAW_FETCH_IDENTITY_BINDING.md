# T100 — Phase A: Authenticated SEC Filing-Instance Fetch + Identity Binding

Replaces the filing-instance XBRL text-fetch path with a raw-byte SEC fetch and
establishes a deterministic identity binding (CIK / accession / form / period /
URL / exact-bytes SHA256). Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`.

**This phase does NOT create a genuine ShareFact producer or authorize any positive
qualification path.** Product rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED。**

## 1. Integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` **before and after**.
- No commit/push/merge/PR/deploy; no cache contamination; no unrelated files.
- T98/T99 audit reports present.

## 2. Changed files (SHA256)

| File | sha256 | Change |
|---|---|---|
| `data/filing_share_extractor.py` | `8307c457…` | raw-byte authenticated fetch + identity binding; `extract()` uses it; `_get_latest_filings` carries `cik` |
| `tests/test_t100_sec_filing_instance_phase_a.py` | `545b6d33…` | new (26 tests) |

Unchanged (byte-identical): `analysis/share_count_evidence.py` `994cd1e6…`,
`data/share_count_engine.py` `ed19a68a…`, `analysis/sec_evidence_ingestion.py`
`c20f994c…`, `data/sec_edgar_client.py` `ca970f00…`, `data/filing_facts.py`
`b847cdd2…`, `analysis/sec_concept_mapping_composer.py` `cfb4784e…`.

## 3. Raw-byte fetch

`fetch_filing_instance_authenticated(record, instance_name, client=None)`:
- Uses `SecEdgarClient.fetch_raw` (verbatim bytes + `sha256`; no JSON requirement).
- Rejects: missing/empty record identity; path traversal in `instance_name`; URL
  whose host ≠ `www.sec.gov` or path missing `/edgar/data/{cik}/{accession}/`;
  non-OK status; empty body; missing digest.
- Re-hashes `hashlib.sha256(body).hexdigest() == outcome.sha256` — the caller may
  not supply bytes or a hash; a client-reported wrong digest is rejected (the
  computed digest wins).
- No `r.text` fallback (`_fetch_text` is no longer called by `extract`; it remains
  only for `scripts/test_hood_filing_xbrl.py`).
- Decoding happens **only** at the extraction boundary (`utf-8`, `errors="replace"`);
  the digest is over the exact raw bytes, never over decoded/re-serialised text.

## 4. Identity binding

`FilingInstanceIdentity(cik, accession, form, period, instance_url, payload_sha256,
source_id, size)`. `build_filing_identity` validates the requested cik/accession/
form/period against the independently retrieved SEC submissions record (exact
match; non-empty required) and the URL against the same CIK + accession. `_get_latest_filings`
now carries `cik` on each record. A payload cannot be rebound to a different
CIK/accession/form/period without a different binding (and the URL must match).

## 5. Source-authentication limitations (explicit)

A SHA256 digest proves the bytes are **unchanged** from what the client received;
it does **not** by itself prove SEC origin. Origin rests on the HTTPS request to
`www.sec.gov` plus the **independently retrieved submissions metadata** that
supplied CIK/accession/form/period and were matched against the URL. Companyfacts
and filing-instance payloads are **different source payloads** with separate
identities/hashes (asserted by `test_companyfacts_and_filing_instance_separate`).

Production configuration note: `SecEdgarClient()` requires a real fair-access
contact (`SEC_CONTACT_EMAIL`/`SEC_USER_AGENT`). Without it the client cannot be
constructed → `fetch_filing_instance_authenticated` returns `None` → the filing is
dropped (fail closed). This is intentional: no silent fallback to `r.text`.

## 6. Tests (26 passed)

Raw bytes/hash: hash from exact bytes; XML not re-serialised; non-UTF-8 bytes hash
raw (not decoded); empty rejected; HTTP failure rejected; invalid `instance_name`
rejected; unexpected host/scheme rejected; malformed record fails closed; caller
hash cannot override; caller cannot supply payload/hash (signature check).

Identity: correct identity succeeds; wrong CIK / accession / form / period rejected;
URL accession mismatch rejected; URL CIK mismatch rejected; empty hash rejected;
rebinding to another issuer rejected; companyfacts vs filing-instance separate.

Extraction semantics preserved: `canonical_dimensions` unchanged; issuer-wide
`xbrl-dims/v1:[]`; missing stays missing; legacy stays opaque; caliber map
unchanged; period/`period_type` semantics unchanged.

## 7. Mutation results

**Executed and caught (8/8):**
| Mutation | Caught by |
|---|---|
| hash decoded text instead of raw bytes | `test_hash_uses_raw_bytes_not_decoded` |
| skip CIK validation | `test_wrong_cik_rejects` |
| skip accession validation | `test_wrong_accession_rejects` |
| skip form validation | `test_wrong_form_rejects` |
| skip period validation | `test_wrong_period_rejects` |
| accept unexpected host | `test_unexpected_host_rejected` |
| trust caller-supplied hash (skip re-hash) | `test_caller_hash_cannot_override` |
| convert missing → structured-empty | `test_missing_remains_missing` |

**Not executed (honest):**
- "silently fall back to `r.text`" — not practical offline (needs network); the new
  path contains no `r.text`, and `extract` no longer calls `_fetch_text`.
- "conflate companyfacts and filing-instance identities" — no clean production
  mutation; separation is instead asserted directly by
  `test_companyfacts_and_filing_instance_separate`.

## 8. Regression

| Group | T99 | T100 |
|---|---|---|
| Top-level | 3364 / 21 | **3390 / 21** (+26) |
| Stress (excl t10) | 165 / 1 | **165 / 1** |
| Stress t10 | 18 | **18** |
| Audit | 1673 / 3 | **1673 / 3** |

**Total: 5246 passed / 25 skipped / 0 failed.** Ruff (`E4,E7,E9,F`) → **All checks
passed.**

## 9. Invariants intact

- T66 `_EvidenceProvenance` **unchanged**; `_composition_digest` **unchanged**.
- T93/T95/T97 files **byte-identical** (hashes above).
- `ShareFact.provenance` default remains **`None`**; no provenance mint; no
  `build_share_count_evidence` wiring; no `compose_share_observations`.
- No `/val`, router, report, dashboard, Telegram, or SOLVED change.

## 10. Final status

- Genuine SEC ShareFact producer: **NOT AVAILABLE**
- Genuine positive SEC ShareFact path: **NOT AVAILABLE**
- ShareFact provenance: **NOT MINTED**
- Live qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
