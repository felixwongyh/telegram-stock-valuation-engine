# T225 — Close the Parsed-Fact-to-Artifact Binding Gap

**Scope:** narrowly scoped fix to the isolated T224 matcher. No production ingestion, provenance signing,
qualification, valuation, FCF/NWC/TTM, dashboard/Telegram or SOLVED change. No live SEC requests. Tier-2 remains
unintegrated; SEC-origin authentication is **not** established.

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `ad5795fb0a27c00052651c144dc81de9d1f7867e`
(parent `6d1034ddc346e9c25c7cf5d3638c6429b53f04aa`).

---

## 1. The gap T224 left open
`match_observation_to_fact(observation, fact, *, filing_bundle)` and
`verify_observation(observation, instance_result, *, filing_bundle)` accepted `instance_result`/`fact` and
`filing_bundle` as independent inputs. The matcher only checked that the bundle had an `xbrl_instance.identity`; it never
established that the supplied parsed facts were produced from that artifact's exact bytes. A caller could pair a
`FilingInstanceResult` parsed from artifact A with an unrelated bundle B and obtain `MATCHED`.

## 2. Binding mechanism
New `bind_artifact_instance(filing_bundle) -> BindResult` (in `analysis/tier2_fact_matcher.py`) parses the bundle's
**exact** `xbrl_instance.body` inside a controlled helper and returns an immutable
`ArtifactBoundInstance`:

1. `filing_bundle`, `xbrl_instance`, `xbrl_instance.identity`, non-empty `bytes` body must be present.
2. `identity.role` must equal `ArtifactRole.XBRL_INSTANCE` (value `"XBRL_INSTANCE"`).
3. `identity.cik` / `identity.accession` must be present and equal the bundle's (normalised) CIK/accession.
4. `identity.sha256` must be a well-formed 64-lowercase-hex digest **equal to the SHA-256 recomputed from the exact
   body bytes**.
5. `identity.byte_length` (when an int) must equal `len(body)`.
6. Only then is `parse_consolidated_facts(body)` called; the resulting `FilingInstanceResult` is stored **with** the
   exact `identity`, `sha256`, `byte_length`, `cik`, `accession`, `form`.

`ArtifactBoundInstance` is frozen and may only be constructed by `bind_artifact_instance` (a module-private capability
is required). This is a **structural guard against accidental misuse, not a cryptographic boundary** against code
executing in the same Python process.

## 3. How the mechanism proves parsed facts came from the exact bytes
The wrapper is created only after the recomputed digest of the exact `body` matches `identity.sha256` and the bytes are
the ones parsed. The `instance_result` inside the wrapper is therefore, by construction, the parse of those exact
bytes. `match_observation_to_fact` returns `MATCHED` only when the supplied `fact` is an **element of that bound parse**
(object identity), and records `matched_artifact = bound.identity` plus `artifact_sha256` in diagnostics.

## 4. How mismatched artifacts and caller-created results are refused
- `match_observation_to_fact(observation, fact, *, bound=None, filing_bundle=None)`:
  - `bound is None` → after all correspondence checks pass, returns `UNSUPPORTED` / `"unbound_fact"` (never `MATCHED`).
  - `bound` given but `fact` is not an element of `bound.instance_result.facts` → `UNSUPPORTED` /
    `"fact_not_from_artifact"`.
- `verify_observation(observation, instance_result, *, bound=None, filing_bundle=None)`:
  - accepts an `ArtifactBoundInstance` directly (as `instance_result` or `bound=`);
  - a raw `FilingInstanceResult` with no bound parse → any would-be `MATCHED` becomes `UNSUPPORTED` / `"unbound_fact"`;
  - `bound` given but `instance_result is not bound.instance_result` → `UNSUPPORTED` /
    `"instance_result_not_from_artifact"`.
- Binding refusals: `filing_bundle_missing`, `xbrl_instance_missing`, `instance_identity_missing`,
  `instance_body_missing`, `wrong_artifact_role`, `identity_incomplete`, `cik_mismatch`, `accession_mismatch`,
  `identity_digest_missing_or_malformed`, `digest_mismatch`, `byte_length_mismatch`.

## 5. Can either public path still return MATCHED from unbound facts?
No. Both paths require a verified `ArtifactBoundInstance` and an element of its parse to return `MATCHED`. The raw
`FilingInstanceResult` / raw `Fact` APIs remain available for non-trusted diagnostics and negative assertions, but they
cannot yield an artifact-bound `MATCHED`. A fact parsed from artifact A paired with a bound instance for artifact B is
refused (`fact_not_from_artifact`).

## 6. Preserved behaviour
All T224 concept-namespace, unit/currency, entity, exact-period, dimension (typed / local-only / Clark), value/sign/
scale/precision, duplicate/ambiguity, and filing-identity rules are unchanged. The binding gate runs only **after** all
correspondence checks pass. Original-filing-only (`/A` refused) and amendment checks are preserved. No Company Facts
fallback was introduced; no parser rewrite; T218 transport untouched.

## 7. Tests and validation
New `tests/test_t225_artifact_binding.py` (**21 tests**, offline synthetic XBRL via `tests/_t225_artifact_fixtures.py`):
exact-bytes bind; digest mismatch; malformed digest; wrong role; wrong CIK; wrong accession; byte-length mismatch;
missing body; missing identity; missing bundle; direct `ArtifactBoundInstance` construction refused; valid bound fact
matches; `verify_observation(bound)` matches; bound dimension match; Fact from A cannot be relabelled as B;
caller-created `FilingInstanceResult` cannot match; `instance_result_not_from_artifact`; **T224-flaw regression**
(same-value fact + unrelated bundle → `UNSUPPORTED`); existing rules unchanged under binding (unit/period/sign/concept);
deterministic repeated binding; malformed bytes bind then `NO_MATCH`.

`tests/test_t224_fact_matcher.py` (**40 tests**) updated: the six positive cases now drive the bound path with real
parsed bytes; the duplicate-identical case reflects parser de-duplication; all negative/authority cases unchanged.

Results (actually run):
- `pytest tests/test_t225_artifact_binding.py tests/test_t224_fact_matcher.py` → **61 passed**.
- Filing/provenance regressions (T225 + T224 + `test_filing_instance_facts` + T218 + T219 + `test_filing_evidence` +
  `test_sec_segment_xbrl` + `test_t47`/`test_t64`/`test_t169` + `test_t93` + `tests/audit/test_t18_a03_m1_sec_fetcher`)
  → **570 passed**.
- Full suite: top-level **4536 / 21**, stress **183 / 1**, audit **1673 / 3** → **6392 passed / 25 skipped, 0 failed**.
- `ruff check --select E4,E7,E9,F` on the four changed/new Python files → **All checks passed**.

## 8. Remaining limitations
- **SEC-origin authentication is not established.** A matching SHA-256 proves the parsed bytes match the identity's
  recorded digest; it does not prove the bytes came from SEC.
- The private-capability guard is a structural guard, not a cryptographic boundary against in-process malicious code.
- Dimension namespace verification still requires namespaced (Clark) observation pairs; local-only pairs remain
  `UNSUPPORTED`.
- Tier-2 is **not** wired into production ingestion/qualification; this is an isolated primitive.

## 9. Git
Branch `agent/t18-a03-m5-phase1a-fix2`. Parent `6d1034ddc346e9c25c7cf5d3638c6429b53f04aa` → HEAD recorded in the commit
message and final report. Only T225 files are staged; pre-existing untracked documents are preserved.
