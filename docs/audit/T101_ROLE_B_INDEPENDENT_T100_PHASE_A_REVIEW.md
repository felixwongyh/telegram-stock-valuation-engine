# T101 — Role B Independent Review: T100 Phase A (SEC Raw Fetch + Identity Binding)

**Role:** Independent Reviewer (Role B). Read-only. No production/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before and after (matches expected).
- **T100 changed-file hashes match**: `data/filing_share_extractor.py` `8307c457…`, `tests/test_t100_sec_filing_instance_phase_a.py` `545b6d33…`.
- **T66/T93/T95/T97 intact**: `analysis/sec_evidence_ingestion.py` `c20f994c…`, `data/share_count_engine.py` `ed19a68a…`, `analysis/share_count_evidence.py` `994cd1e6…`, `tests/test_t93_sharefact_provenance_bridge.py` `07bc2b99…`.
- **T98/T99/T100 audit reports present**. No unexpected prod/test mods; no commit/push/merge/PR/deploy; no cache contamination.

## 2. Raw-byte integrity — PASS

Path: `FilingShareExtractor.extract` → `fetch_filing_instance_authenticated` → `SecEdgarClient.fetch_raw` → `FilingInstanceIdentity` → `parse_share_facts_from_xbrl`.

- `fetch_raw` returns `outcome.body` (raw `resp.content` bytes) + `outcome.sha256 = hashlib.sha256(body)` over those exact bytes (`_finish`); no JSON/decode/normalize before hashing.
- `fetch_filing_instance_authenticated` **independently re-hashes**: `if hashlib.sha256(body).hexdigest() != digest: return None`. The same `body` is returned and later decoded for extraction — **hashed bytes == extracted bytes**.
- Caller cannot supply/override `sha256` (computed by `_finish`; `fetch_*` takes only `url`). Empty body / missing digest / malformed result / digest mismatch → `None` (reject). Non-200 → `fetch_raw` non-OK → `None`.
- No fallback to `_fetch_text`/`r.text` inside `fetch_filing_instance_authenticated` (the old `_fetch_text` still exists but is **not** on this path).

## 3. URL / host / redirect validation — PASS

`_url_identifies(url, cik, accession)` requires `scheme == "https"`, `hostname == _SEC_ARCHIVE_HOST` (`www.sec.gov`), and `"/edgar/data/{cik}/{accession}/"` in path. Probe: http → False, wrong host (evil.com) → False, wrong accession → False. `fetch_filing_instance_authenticated` also rejects `instance_name` containing `/`, `\`, `..` (path traversal). `fetch_raw`'s `httpx.Client` does **not** set `follow_redirects=True` (default = no redirects), so a 3xx is not followed to another host; the response is only accepted from the requested SEC URL. No final-URL mismatch surface (redirects not followed).

## 4. Filing identity binding — PASS

`build_filing_identity` validates the requested `cik/accession/form/period` against the independently retrieved **submissions record** (`record`), and `_url_identifies` confirms the URL CIK/accession match. Missing `cik`/`accession`/`form`/`period`/`digest` → `None` (no invented defaults). `FilingInstanceIdentity` binds `cik, accession, form, period, instance_url, payload_sha256, source_id, size`. Probe: wrong form → None; empty digest → None. Companyfacts vs filing-instance keep separate identities (distinct payloads/`source_id`). Accession normalization: the URL uses the dash-stripped directory form (`_SEC_ARCHIVE_FILE`), while `record.accession` keeps the SEC dash form; `_url_identifies` matches on the directory form and `build_filing_identity` compares the record form — the two representations are handled explicitly (not collapsed across distinct filings).

## 5. Extraction-to-identity association — BOUNDED (R-C1)

`extract` stores identities in `self._identities[ticker] = identities` — **separate mutable extractor state**, not bound to each `FilingShareFact`. The `ShareFact` carries no `FilingInstanceIdentity`; `_identity` is discarded (`xml_bytes, _identity = fetched`) before fact construction. Consequences: the per-fact→identity link is **positional/list-based**, not structural; a future consumer must not assume each fact is cryptographically bound to its identity. Risks to note: multiple filings in one extraction, repeated `extract` calls (overwrite `self._identities[ticker]`), partial failures (`continue` drops the filing but the list only grows for successes), and shared/concurrent extractor instances (`_MEM`/`_identities` are per-instance mutable). **This is acceptable for Phase A** (no qualification path consumes it) but is a **required amendment** before Phase C binds provenance: identities must be associated structurally with their facts (e.g., carry the identity/digest on the fact or a fact→identity map keyed by accession+instance), not via a parallel list.

## 6. SEC contact and failure behavior — PASS (with test gap R-C3)

`_default_sec_client()` constructs `SecEdgarClient()` and **fails closed** (`except → None`) when the fair-access contact is missing/invalid; `fetch_filing_instance_authenticated` returns `None` when `client is None` (probe: no-contact → `None`). No placeholder/silent default; missing contact does **not** trigger the old text path. Network/timeouts/non-200/malformed → reject; failed filings `continue` (not returned as valid facts). Existing SEC rate-limit/retry behavior is inherited from `SecEdgarClient._fetch` (unchanged).

## 7. Byte decoding / parser — BOUNDED (R-C2)

The digest is taken over raw bytes (integrity correct), but `extract` decodes with `xml_bytes.decode("utf-8", errors="replace")` — **replacement decoding can silently alter malformed XBRL**, and `parse_share_facts_from_xbrl` would then parse altered text, potentially yielding plausible-but-wrong facts. A correct hash does not guarantee correct parsing. **Required amendment:** for filing-instance XML, decode strictly (`errors="strict"`) and reject on `UnicodeDecodeError` (SEC filing-instance XBRL is UTF-8/ASCII; strict is justified). The exact original bytes remain available for audit (the digest/`outcome.body`).

## 8. Financial semantics — PASS

T100 did not change `parse_share_facts_from_xbrl`, period-end vs weighted-average semantics, caliber selection, issuer-wide vs class dimensions, `canonical_dimensions`, availability/cutoff, or TTM/market-implied fallback. A failed fetch/identity → `None` → the filing is dropped (never mistaken for SEC-reported shares). `ShareFact.provenance` remains `None` in production.

## 9. Tests and mutations

- Focused (T100 + T93 + T95 + T88): **117 passed**.
- Full suite: `[a-m]` 772/19 skip; `[n-z]` 2618/2 skip; stress 183/1 skip; audit 1673/3 skip → **5246 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F` on T100 files: **clean**.

**Mutations independently executed (restored `8307c457…`):**
| Mutation | Result |
|---|---|
| M2 hash-A-extract-B (`sha256(b"")` vs body) | **4 failed (caught)** |
| M3 skip re-hash | **1 failed (caught)** |
| M4 accept http | **1 failed (caught)** |
| M5 accept wrong host | **1 failed (caught)** |
| M6 accept form mismatch | **1 failed (caught)** |
| **M7 accept missing contact** (`_default_sec_client` returns `SecEdgarClient()` on except) | **26 passed — NOT caught** |

**R-C3 (test gap):** the missing-contact fail-closed behavior is **not** covered by the T100 tests (M7 survived). T100 reports 8/8 but two were not executed (per task); I did not re-run the `r.text` fallback or companyfacts/filing-instance conflation mutations as full replay — the R-A1 probe and source inspection show the text fallback is off the authenticated path and companyfacts/filing-instance keep separate identities, but these specific mutations are **not independently confirmed executed**.

## 10. Scope and invariants — PASS

T100 did **not**: implement `compose_share_observations`; create `ShareFactProvenance`; call `_mint`; change `_EvidenceProvenance`/`_composition_digest`; wire `build_share_count_evidence`; enable live qualification; modify `/val`/router/report/dashboard/Telegram/SOLVED; enable M5. Production `ShareFact.provenance` default remains `None` (`data/share_count_engine.py:199`).

## 11. Verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

- **Raw-byte hash integrity: PASS** (exact bytes hashed; independent re-hash; no caller override; reject on empty/mismatch/non-200).
- **SEC endpoint/redirect validation: PASS** (HTTPS + exact SEC host + cik/accession path; no redirect following).
- **CIK/accession/form/period binding: PASS** (validated against submissions record + URL).
- **Extraction-to-identity association: BOUNDED (R-C1)** — `self._identities` is separate mutable state, not per-fact; acceptable for Phase A, must be structural before Phase C provenance.
- **SEC contact/failure behavior: PASS**, but **R-C3** missing-contact test gap (M7 survived).
- **Parser/encoding: BOUNDED (R-C2)** — `errors="replace"` can silently alter malformed XBRL; recommend strict decode + reject.
- **Existing financial semantics: PASS** (unchanged).
- **T66/T93/T95/T97 integrity: INTACT.**
- **Genuine SEC ShareFact producer: NOT AVAILABLE** (Phase A is authenticated-fetch infrastructure only; `ShareFact.provenance=None`; no `ShareFactProvenance`).
- **Genuine positive SEC ShareFact path: NOT AVAILABLE.**
- **ShareFact provenance: NOT MINTED. Live qualification wiring: NOT AUTHORIZED. Production readiness: BLOCKED. M5: PROHIBITED.**

No false-qualification / false-SOLVED path identified (no consumer mints provenance or wires the gate). Production SEC integration remains NOT AUTHORIZED.

No production code or tests were modified by Role B; nothing committed.

**Report SHA256:** `f2aa837d9f0ffb6c9d31d2f91396dc42692bd2d50b99fdb97a6ff1c7368d9953`
