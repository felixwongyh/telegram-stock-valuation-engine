# T102 — Role A: Close T101 R-C1 / R-C2 / R-C3

Bounded Phase A correction of T100. Baseline `agent/t18-a03-m5-phase1a-fix2` @
`fd99f4f` (unchanged before/after). No Phase B.

## 1. Baseline & file hashes

HEAD `fd99f4f`; branch `agent/t18-a03-m5-phase1a-fix2`. Trust-boundary files
**byte-identical** (T66/T93/T95/T97): `analysis/share_count_evidence.py`
`994cd1e6…`, `data/share_count_engine.py` `ed19a68a…`,
`analysis/sec_evidence_ingestion.py` `c20f994c…`, `data/sec_edgar_client.py`
`ca970f00…`, `data/filing_facts.py` `b847cdd2…`,
`analysis/sec_concept_mapping_composer.py` `cfb4784e…`.

## 2. Changed files

| File | sha256 | Why |
|---|---|---|
| `data/filing_share_extractor.py` | `06fe77bf…` | R-C1 association field + R-C2 strict decode in `extract` |
| `tests/test_t102_t101_amendments.py` | `87516461…` | new (14 tests) |

## 3. R-C1 — Structural identity association

`FilingShareFact` (frozen dataclass) gains an additive `identity:
Optional[FilingInstanceIdentity] = None` field. In `extract`, after parsing, each
fact is rebound via `dataclasses.replace(f, identity=_identity)` where `_identity`
is the exact `FilingInstanceIdentity` returned by the fetch **for that filing**.

Why it prevents cross-filing association: the identity is carried **on the fact
itself** (immutable), not via list position, ticker lookup, or extractor-global
state. Each filing iteration attaches its own identity to only its own facts. A
missing identity (`_identity is None`) drops the filing (`continue`) rather than
guessing. `as_dict()` is unchanged (serialization compatibility).

Tests: two filings → facts carry distinct identities; fact↔identity accession
match (dash-normalized); no identity → dropped; partial filing failure → only the
successful filing's facts; duplicate accession handled; shared extractor reuse
across tickers → no cross-association; repeated extraction → no stale reuse.

## 4. R-C2 — Strict XML decoding

`extract` now does `xml_bytes.decode("utf-8")` (strict) inside `try/except
UnicodeDecodeError` → `continue` (drop that filing). No `errors="replace"`, no
lossy/alternate decode, no text fallback, no caller-supplied text. The decode
operates on the exact bytes whose SHA-256 was verified. Raw bytes + identity are
preserved for audit in `self._raw_bytes[ticker]` (including decode-rejected
filings), and the verified digest lives in `FilingInstanceIdentity.payload_sha256`.

Tests: valid UTF-8 extracts; malformed UTF-8 rejected; malformed bytes produce no
fact; a later valid filing in the same run is still processed (failure isolation).

## 5. R-C3 — Missing-contact fail-closed

Tests (deterministic, env cleared via `monkeypatch.delenv`):
- `SecEdgarClient()` raises `ValueError` with no `SEC_CONTACT_EMAIL`/`SEC_USER_AGENT`.
- `_default_sec_client()` returns `None` (no unauthenticated fallback client).
- `fetch_filing_instance_authenticated(..., client=None)` returns `None` and never
  calls `_fetch_text`/`r.text`; no ShareFact produced.
- The test fails if `_default_sec_client()` is mutated to return a client (M10).

## 6. Mutation results (all executed)

| ID | Mutation | Command | Result |
|---|---|---|---|
| M7 | skip re-hash (trust caller hash) | `pytest tests/test_t100_sec_filing_instance_phase_a.py::TestRawBytesAndHash::test_caller_hash_cannot_override -q` | **1 failed** |
| M8 | text fallback on raw-fetch failure | `pytest tests/test_t102_t101_amendments.py::test_no_text_fallback_when_raw_fetch_fails -q` | **1 failed** |
| M9 | substitute companyfacts digest into identity | `pytest tests/test_t100_sec_filing_instance_phase_a.py::TestRawBytesAndHash::test_hash_from_exact_bytes -q` | **1 failed** |
| M10 | accept missing contact (return client) | `pytest tests/test_t102_t101_amendments.py::TestRC3MissingContact::test_default_client_fails_closed -q` | **1 failed** |

Each mutation restored immediately; `data/filing_share_extractor.py` hash verified
equal to the final `06fe77bf…` (`restored OK: True`). No mutation left in the tree.

M8 failure reason: with the fallback, the SERVER_ERROR case returned a
`_fetch_text`-derived result instead of `None`, and `_fetch_text` was called.
M9 failure reason: `test_hash_from_exact_bytes` saw a companyfacts-style digest in
place of `sha256(raw bytes)`. M7: wrong client digest was accepted. M10:
`_default_sec_client()` returned a non-`None` client without contact.

## 7. Tests & regression

Focused (T100+T102+T93+T95+T97+T88–T90): **217 passed**.
Full partitioned run:
- Top-level: **3404 passed / 21 skipped**
- Stress (excl t10): **165 passed / 1 skipped**
- Stress t10: **18 passed**
- Audit: **1673 passed / 3 skipped**
- **Total: 5260 passed / 25 skipped / 0 failed** (5246 + 14).

## 8. Ruff

`ruff check --select E4,E7,E9,F data/filing_share_extractor.py tests/test_t102_t101_amendments.py` → **All checks passed.**

## 9. No provenance / no wiring

No `ShareFactProvenance` minted; `ShareFact.provenance` remains `None`; no
`compose_share_observations`; no `build_share_count_evidence` wiring; no
`_EvidenceProvenance`/`_composition_digest` change; no `/val`/router/report/
dashboard/Telegram/SOLVED change. `FilingShareFact.identity` is identity
association only, not qualification authority.

## 10. Remaining limitations

- The association is a typed field on `FilingShareFact`; it is **not** part of
  `as_dict()` (kept for serialization compatibility) and does not mint provenance.
- Concurrency safety rests on immutable facts + per-filing identity attachment;
  the extractor's class-level `_MEM` remains shared (unchanged), but the
  association no longer depends on mutable per-ticker state.

## Final status (unchanged)

- Genuine SEC ShareFact producer: **NOT AVAILABLE**
- Genuine positive SEC ShareFact qualification path: **NOT AVAILABLE**
- ShareFact provenance: **NOT MINTED**
- Live qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
