# T86 — Role A: Exact ShareFact Provenance Binding

Closes the single T85 amendment: bind trusted SEC provenance to the **exact
`ShareFact` content**, not merely the upstream M3 composition. No production route
wired; no signer; no M5. Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`.
T76/T78/T80/T82/T84 preserved (only `analysis/share_count_evidence.py` amended, as
required).

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## The actual T66 trust boundary (inspected)

- `_EvidenceProvenance` is minted **only** inside `ingest_sec_evidence`
  (`analysis/sec_evidence_ingestion.py`), with `composition_digest =
  _composition_digest(composition)`, `cik`, `accession`, `payload_sha256`, a private
  `marker`, and `__reduce__` raising (non-serialisable).
- `verify_production_provenance(result)` requires `result.provenance` to be that
  `_EvidenceProvenance` and re-checks the marker, status, `independent`, and that
  `composition_digest == _composition_digest(result.composition)` plus
  `(cik, accession, payload_sha256)`.
- **The capability authenticates the M3 composition**, not a `ShareFact`.
- `_composition_digest` covers accepted observations (metric, concept, unit,
  period_end, accession, cik, fact.value, fact.provenance, decision fingerprint).

## Facts established

1. **No ingestion path produces a `ShareFact`.** All `ShareFact` constructors are in
   `data/share_count_engine.py` (edgartools / sec_api / filing_xbrl), which is **not**
   wired to `ingest_sec_evidence` / T66.
2. The M3 composition has **no share-count observation** (`CanonicalMetric` has no
   shares metric), so a genuine (non-share) upstream cannot validate any `ShareFact`.

Therefore the qualification path **stays fail-closed**, and no genuine positive-path
capability exists to test transplantation against.

## R3 amendment — exact-content binding

New in `analysis/share_count_evidence.py`:

- **Canonical payload** `_fact_binding_payload(...)` — deterministic dict of:
  `value` (canonical numeric via `_canonical_number`: int/float only, finite,
  `-0.0`→`0.0`, `repr`), `unit` (lower/stripped), `basis`, `scope`, `concept`,
  `cik`, `accession`, `period_end`, `period_start`, `availability`
  (or the fact's `filing_date` when no explicit availability), `target_ticker`
  (upper/stripped), `target_share_class`, `composition_digest`.
- **`_fact_digest`** — `sha256` of `json.dumps(payload, sort_keys=True,
  separators=(",",":"))`. Non-finite/invalid value → `None` (fail closed).
- **`ShareFactProvenance`** (frozen, opaque, non-serialisable via `__reduce__`):
  `fact_digest`, `composition_digest`, `upstream` (the genuine
  `SecIngestionResult`), private `marker`.
  - `verify(fact, ...)`: (1) marker; (2) `verify_production_provenance(upstream)`
    (T66); (3) `composition_digest == _composition_digest(upstream.composition)`;
    (4) the composition must contain a **matching accepted observation**
    (`_composition_has_matching_share_obs`); (5) `fact_digest` recomputed from the
    **live** fact equals the bound digest (`hmac.compare_digest`).
- **Creation boundary** `_mint_share_fact_provenance(...)` (private, not exported):
  refuses unless `verify_production_provenance(upstream)` holds; otherwise raises
  `ValueError`. It cannot mint a verifiable capability for any real fact because no
  ShareFact producer is wired to T66.
- **`_trusted_provenance(fact, ...)`** requires a `ShareFactProvenance` and calls
  `verify(...)`. Anything else (string `source`, enum, bool, fabricated object,
  `_EvidenceProvenance`, copied/serialised fact) → `False`.

### Why callers cannot mint or transplant authority

- A plain `source="SEC"`, enum, or boolean is not a `ShareFactProvenance` → rejected.
- A directly constructed `ShareFactProvenance` has no genuine `upstream` →
  `verify_production_provenance` fails.
- Even with a genuine upstream, the composition has **no matching share-count
  observation** → `_composition_has_matching_share_obs` is `False` → fail closed.
- Any change to an authenticated field (value/unit/basis/scope/cik/accession/period/
  availability/ticker/share class/composition digest) changes the recomputed digest
  → `verify` fails (digest binding proven by tests).
- `ShareFactProvenance` is non-picklable; `deepcopy` raises; `as_dict` omits
  provenance, so serialise/copy drops authority.
- No test-only signer or minting shortcut was added.

## Adversarial tests (`tests/test_t86_sharefact_binding.py`, 34)

- **Caller rejection (8):** direct construction, `source="SEC"`, enum/bool,
  fabricated provenance object, fabricated digest, fixture, mock, and an
  `_EvidenceProvenance` (wrong capability type) — all `UNTRUSTED_PROVENANCE` /
  `qualified=False`.
- **Exact-content binding (18):** determinism; int/float equivalence; `-0.0`→`0.0`;
  non-finite → `None`; each of value/unit/concept/period_end/period_start/accession
  invalidates; `filing_date` bound when availability absent; cik/availability/ticker/
  share_class/composition_digest invalidate; basis/scope invalidate.
- **Creation/replacement/serialization (7):** mint refuses without genuine upstream;
  wrong marker fails; provenance not picklable; deepcopy of bound fact raises;
  `dataclasses.replace` provenance rejected; serialise round-trip drops authority;
  copy-then-modify changes the digest.
- **Semantics separate (2):** semantic rejection (`BASIS_MISMATCH`) precedes
  provenance; a semantically valid fact is still `UNTRUSTED_PROVENANCE`.

**Capability transplantation (to a different fact/target/etc.):** NOT TESTABLE — no
genuine positive-path capability exists. The digest-binding tests prove any content
change alters the digest; the fail-closed anchor proves no upstream validates any
fact.

## Mutation testing (4/4 caught, restored)

- M1 drop `value` from payload → value-change test fails.
- M2 drop `target_ticker` from payload → ticker-change test fails.
- M3 drop `composition_digest` from payload → composition-change test fails.
- M4 always-trust gate (`_trusted_provenance` → `True`) → direct-construction test
  fails.

## Regression (vs T84 baseline 5078)

| Group | T84 | T86 |
|---|---|---|
| Top-level | 3222 / 21 | **3256 / 21** (+34) |
| Stress (excl t10) | 165 / 1 | **165 / 1** |
| Stress t10 | 18 | **18** |
| Audit | 1673 / 3 | **1673 / 3** |

**Total: 5112 passed / 25 skipped / 0 failed** (5078 + 34). No regression.

## Ruff

`ruff check --select E4,E7,E9,F` on touched files → **All checks passed.**

## Files changed (SHA256)

| File | sha256 |
|---|---|
| `analysis/share_count_evidence.py` (amended) | `f4dd8038…` |
| `tests/test_t86_sharefact_binding.py` (new) | `11ca604c…` |

All other T82/T84 files unchanged; T76/T78/T80 hashes all `OK`.

## Integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged; no commit).
- `security_identity`/`share_count_evidence` not imported by `models/`,
  `telegram_bot/`, `reporting/` — no `/val`, pipeline, router, ingestion, signer,
  report, dashboard, or M5 wiring.
- No `.cache` files used/modified as fixtures.

## Missing live capability

There is **no** production SEC share-count ingestion path that produces a trusted
`ShareFact`, and the M3 composition carries no share-count observation. The
fact-level binding contract is implemented and verified, but the **genuine SEC
ShareFact creation path is NOT AVAILABLE**. The system remains fail-closed until an
independently validated producer exists.

## Final status

- **Exact ShareFact content binding: PASS**
- **T66 provenance verification preserved: PASS**
- **Capability transplantation resistance: NOT TESTABLE** (no genuine positive path)
- **Caller/fixture/mock fail-closed behavior: PASS**
- **Genuine SEC ShareFact creation path: NOT AVAILABLE**
- **Production SEC integration: NOT AUTHORIZED**
- **Live qualification wiring: NOT AUTHORIZED**
- **Production readiness: BLOCKED**
- **M5: PROHIBITED**
