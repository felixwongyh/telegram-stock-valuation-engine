# SOTP External Provenance Hardening

## 1. Baseline commit

| Item | Value |
|---|---|
| Baseline | `e450c0e6342bf4d18797a9b1176d75cd4f11ba8a` |
| Branch | `fix/sotp-external-provenance-hardening` |
| Worktree | `/workspace/sotp-provenance-hardening` (isolated) |
| Baseline suite | 1706 passed, 7 skipped |
| Commit / push / merge / PR | **none** |

## 2. Root cause

`SOTPModel` treated a caller-supplied `segments=` payload as self-validating.
`_normalize_external_segments` set `independent=True` on every record it
produced, `confidence` defaulted to `1.0`, and `source` defaulted to a generic
string. `calculate()` then asked one question — "is every business segment
flagged independent?" — and answered `SOLVED` when the answer was yes.

Three independent facts were conflated into that single flag:

1. a segment *exists*,
2. its *financial data* has provenance,
3. it is *economically independent* of the other parts.

A caller could therefore manufacture a median-eligible `SOLVED` valuation from a
bare `{"A": 1e11, "B": 2e11}` map.

## 3. Original external-input vulnerability

Verified against `e450c0e` before any change:

| Probe | Input | Result at baseline |
|---|---|---|
| 1 | `{"A":1e11,"B":2e11}` — no source, no period | `Approximate`, `$129.36` |
| 2 | distinct multiples, no `as_of` | `Approximate`, `$173.83` |
| 3b | identical revenue/EBIT/EBITDA, multiples 20× vs 25× | `Approximate`, `$196.07` |
| 4 | non-hybrid high-confidence Conglomerate, no source/period | `Solved`, `peer_valid=True` |

Probe 4 is the serious one: a non-hybrid high-confidence Conglomerate is *not*
downgraded by the `models/sotp.py:270` rule (which fires only for hybrid,
`Unknown`, or low-confidence Conglomerate), so unvalidated input reached the
consensus median.

Reachability: no first-party caller passes `segments=`. `ModelRouter` calls
`mdl.run(data, profile)` with no kwargs; the CLI takes a ticker only; the
Telegram path calls `run_all(data, profile)`. The defect is a **latent Python
API weakness**, not a production-reachable one — but `run()` forwards
`**kwargs`, so any future caller would inherit it.

## 4. New provenance contract

New module `analysis/segment_provenance.py`. It reuses the repository's existing
provenance vocabulary (`data.provenance.ProvenanceTier`,
`data.provenance.DataAvailability`) rather than introducing a parallel system.

### 4.1 Syntactic form is not authority

The earlier revision of this work conflated two different claims in one flag
called `source_validated`. Passing a regex was treated as equivalent to a filing
existing. That was wrong, and this revision separates them:

| Dimension | Question it answers | Decided by |
|---|---|---|
| `source_present` | is there a string at all? | the payload |
| `source_reference_well_formed` | does it *look like* a real citation? | lexical regex |
| `source_authoritatively_verified` | does an authoritative resolver confirm it exists? | `SourceVerifier` |
| `segment_associated` | does that verified record establish *this segment's* data? | `SourceVerifier` |
| `period_validated` | does the claimed period parse *and* match the verified filing? | both |
| `economic_activity_validated` | does the segment declare what it does? | the payload |
| `valuation_basis_validated` | is there a multiple *and* a declared basis? | the payload |
| `reconciliation_validated` | do parts stay within the consolidated whole? | set-level check |

The old name `source_validated` is gone. It was ambiguous in exactly the way
that caused this follow-up: it read as "the source is validated" when it only
meant "the string parsed". The replacement names say which is which.

`SegmentProvenance.validated` requires **authoritative verification and segment
association**, not merely well-formedness:

```python
return (
    self.source_authoritatively_verified
    and self.segment_associated
    and self.period_validated
    and self.economic_activity_validated
    and self.valuation_basis_validated
    and self.reconciliation_validated
)
```

`source_present` and `source_reference_well_formed` are excluded on purpose: a
well-formed citation is a claim, not a fact.

### 4.2 PENDING_VALIDATION

`SegmentProvenance.pending_validation` is true when a reference is well formed
but cannot be verified. It is explicitly *not* evidence. A fabricated accession
lands here, and so does a genuine filing reference this repository has no
resolver for.

### 4.3 The trust boundary is the resolver

Verification comes from a `SourceVerifier` that no supported interface can
supply — not the constructor, not `run`, not `calculate` — see §16, which records
both the original kwargs defect and the constructor defect that replaced it. `_normalize_external_segments` does not read any verification key, so a
caller passing `source_authoritatively_verified=True` in a segment dict is
structurally ignored (test 07). A `SOTPSegment` has no such field at all, and
setting one dynamically is not read either (test 08). A resolver that raises
degrades to *unverified*, never to verified
(test `verifier_failure_never_grants_evidence`).

### 4.4 Explicit non-evidence

Each is covered by a test:

* a non-empty `source` string (`"peer comps"`, an arbitrary URL),
* a well-formed but fabricated accession,
* a caller-supplied `source_authoritatively_verified=True`,
* a caller-supplied `source_validated=True` (an ignored key),
* a caller-supplied `independent=True`,
* a caller-supplied `confidence=1.0`,
* a different multiple,
* a different label,
* a distinct Python object.

## 5. What the repository can actually verify

This section answers the central question directly, because the honest answer is
narrower than "we validate sources".

### 5.1 Infrastructure audit

| Component | What it really does |
|---|---|
| `data/filing_evidence.py` `FilingRef` / `latest_filing` | Locates a 10-K/20-F by calling `data.sec.gov/submissions` **live**. `_offline` gates only `get_segments`, not `latest_filing`. No local fallback. |
| `data/filing_evidence.py` `get_segments` | Extracts segment *revenue* from the XBRL instance. Caches to `.cache/filing_evidence.json`. |
| `.cache/filing_evidence.json` | Stores `{ticker: [{label, revenue, as_of}]}`. **Contains no accession numbers.** |
| `.cache/share_count_engine.json` | Written from real SEC XBRL facts. Stores per ticker: `accession_number`, `form_type`, `filing_date`, `period_end`. This is a genuine local accession registry. |
| Segment-to-filing association | **Does not exist anywhere in the repository.** |

### 5.2 What can be verified, and by what

| Question | Answerable? | By what |
|---|---|---|
| Does this filing exist (by accession)? | **Yes**, for tickers in the local registry | `LocalFilingRegistryVerifier` |
| Is the accession correct? | **Yes** — exact string match | same |
| Does the reporting period match? | **Yes** — claimed vs `period_end`, month granularity | same |
| Does this filing disclose *this segment's* data? | **No** | nothing in the repository |

The last row is the decisive one. `share_count_engine.json` records share-count
facts, not segment disclosures. There is no XBRL segment-fact reader, no
segment-tag mapping, and no linkage from a segment label to a filing concept.
Filing existence is verifiable; **segment association is not**.

### 5.3 Consequence for the default verifier

`LocalFilingRegistryVerifier` returns `verified=True` for a real accession but
always `segment_associated=False`. Since `validated` requires association, **no
external segment can reach `validated` under the production default**. That is
the correct outcome, not a gap to paper over: the repository genuinely cannot
prove the claim, so it must not assert it.

### 5.4 Source classification table

| Source form | `source_reference_well_formed` | `source_authoritatively_verified` | `segment_associated` |
|---|---|---|---|
| Real accession in local registry | true | **true** | false |
| Real accession, wrong period | true | true | false (period fails) |
| Well-formed fabricated accession | true | **false** | false |
| `10-K FY2025 Note 4` (unresolvable) | true | false | false |
| Named provider (`FMP`, `Yahoo`) | true | false | false |
| `peer comps`, arbitrary URL, empty | false | false | false |

Only the first row is verified, and none is associated. `SOLVED` therefore
requires authoritative provenance **plus** segment association, which means
`SOLVED` is currently reachable for external segments only through an injected
authoritative resolver — a capability no production caller supplies.

## 6. Economic-independence validation

Set-level checks in `assess_segment_set`:

1. **Duplicate financial data** — segments sharing a rounded
   revenue/EBIT/EBITDA fingerprint are the same business line twice, whatever
   their labels or multiples say.
2. **Same economic activity** — normalised activity descriptions are compared by
   Jaccard overlap; at or above 0.75 the two parts are one business described
   twice. The threshold is high on purpose: "Consumer Payments" and
   "Cross-Border Payments" share a token and survive; "Cloud" and "Cloud
   Services" do not.
3. **Conflicting periods** — more than one distinct reporting period without an
   explicit reconciliation invalidates the set.
4. **Group-level reconciliation** — segment revenue must not exceed
   consolidated `FinancialData.ttm.revenue` (1 % tolerance for disclosed-split
   rounding).

There is no hard-coded minimum segment count as the *eligibility* rule; the only
count check is the definitional one that a sum-of-parts needs at least two
parts. Two well-evidenced segments pass; ten duplicated rows do not.

## 7. SOLVED / APPROXIMATE / peer_valid changes

The provenance verdict is applied **after** the existing arithmetic and
independence tests, so it can only ever downgrade:

```python
if uniform_multiple:                      # unchanged P0-2 invariant
    evidence_state = SOTP_INSUFFICIENT
elif business and n_independent == len(business):
    evidence_state = SOTP_SOLVED
elif n_independent > 0 or n_reported > 0:
    evidence_state = SOTP_APPROXIMATE
else:
    evidence_state = SOTP_INSUFFICIENT

if provenance is not None and not provenance.all_validated:   # new
    evidence_state = SOTP_INSUFFICIENT
```

Consequences, all tested:

* `SOLVED` now requires `all_validated` — every part **authoritatively verified
  and segment-associated**, set internally consistent, at least two parts.
* `APPROXIMATE` is unreachable for an invalid external set, so it can no longer
  disguise missing fundamental evidence.
* `peer_valid=(evidence_state == SOTP_SOLVED)` is unchanged as an expression,
  but the state it reads can no longer be reached by unvalidated input. No path
  sets `peer_valid=True` merely because the arithmetic completed.
* `display_only=True` and `status=INSUFFICIENT_DATA` keep the result out of
  `solved`, the median, coverage and `n_solved`.

## 8. First-party derived-data behavior

Unchanged, deliberately. `_derive_segments_from_profile` sets
`independent=False` on everything it emits, so the derived path never claimed
independence and needs no new gate. The contract is external-only
(`segment_provenance is None` on the derived path, asserted in test 25).

The derived path keeps its honest limitations:

* reported segment revenue (FMP/SEC) → `APPROXIMATE`, `independent=False`;
* ML exposure weights → `INSUFFICIENT_DATA`, circular;
* single operating block → `INSUFFICIENT_DATA`.

The uniform-multiple protection (P0-2) is untouched and still fires (test 26).

## 9. Before / after adversarial results

| Case | Before | After |
|---|---|---|
| `{label: ev}` map | `Approximate` | `Insufficient Data` |
| no source | `Approximate` | `Insufficient Data` |
| no reporting period | `Approximate` | `Insufficient Data` |
| `source="peer comps"` | `Approximate` | `Insufficient Data` |
| identical financials, 20× vs 25× | `Approximate` | `Insufficient Data` |
| same activity, two labels | `Approximate` | `Insufficient Data` |
| caller `independent=True` | `Solved` | `Insufficient Data` |
| non-hybrid Conglomerate, no source | `Solved`, `peer_valid=True` | `Insufficient Data`, `peer_valid=False` |
| well-formed but fabricated accession | `Solved` | `Insufficient Data`, `PENDING_VALIDATION` |
| real accession, wrong period | `Solved` | `Insufficient Data` |
| real accession, correct period, no segment association | `Solved` | `Insufficient Data` (association missing) |
| caller `source_authoritatively_verified=True` | `Solved` | `Insufficient Data` |
| two segments verified by an authoritative resolver | `Solved`/`Approximate` | **unchanged** — `Solved`, `peer_valid=True` |

## 10. New regression tests

`tests/test_sotp_provenance_contract.py` — 54 tests:

* **Source verification (1-6):** real resolver-recognised source (verified but
  not associated), well-formed nonexistent citation, fabricated accession,
  valid source with mismatched period, source that exists but does not establish
  the segment data, missing source.
* **Caller claims and entry points (7-12):** caller-supplied
  `source_authoritatively_verified=True` on dicts, the same on `SOTPSegment`
  objects, `calculate()` gated, `run()` gated, and both entry points honouring
  an injected resolver.
* **Economic independence (13-18):** identical financials different multiples,
  same activity different labels, conflicting periods, no valuation basis, no
  activity, fewer than two segments.
* **Status integrity (19-22):** no `SOLVED`/`APPROXIMATE`, no Model Agreement
  effect, no benchmark effect, pending-validation note emitted.
* **Positive controls (23-27):** two verified segments pass, genuine conglomerate
  not universally blocked, derived path unchanged, uniform-multiple still
  effective, router cannot inject segments.
* **Trust boundary (trust_01-17):** kwargs verifier refused on `run` and
  `calculate`; duck-typed verifier refused; test resolver cannot reach production;
  **constructor rejects a verifier and has no such parameter**; no public
  classmethod accepts one; router instance carries none and its result stays
  blocked; injection seam confined to `tests/`; payload flags inert;
  module-attribute rebind has no effect; positive control still reaches SOLVED.
* **Contract units:** lexical vs authoritative separation, accession extraction,
  period matching, registry fail-closed behaviour, real accession resolution,
  resolver-failure degradation, flag independence, serializability, group
  reconciliation.

Two existing tests were updated (`tests/test_special_models.py`,
`tests/test_p0_routing_contracts.py`). They now inject the shared synthetic
resolver and cite a clearly-synthetic accession. **No assertion was weakened,
relaxed or removed** — both still assert `SOLVED`, `n_independent_segments == 2`
and `display_only is False`. The previous revision of this work used invented
citations (`10-K FY2025 Note 12`) that *looked* real; those are gone.

`tests/conftest.py` gained `SyntheticSourceVerifier` and the
`synthetic_source_verifier` fixture, marked in-file as test infrastructure only.
The synthetic accession `0000000000-99-000001` is deliberately absent from the
real registry so the two can never be confused.

## 11. Full suite results

| Run | Result |
|---|---|
| Baseline `e450c0e` | 1706 passed, 7 skipped |
| After change | **1760 passed, 7 skipped** (+54 new) |
| Provenance / special models / agreement / share-class / P0 / benchmark / filing evidence / scenario | 204 passed, 3 skipped |

Zero unexplained failures. No xfail added. No test deleted.

### 11.1 Environment requirement: the `.cache` symlink

The suite needs a `.cache` directory holding the frozen provider caches
(`filing_evidence.json`, `share_count_engine.json`, `segment_revenue.json`, …).
In a fresh git worktree that directory does not exist, so this branch uses:

```
ln -s /workspace/telegram-stock-valuation-engine/.cache .cache
```

Measured, not assumed:

| Worktree | With `.cache` | Without `.cache` |
|---|---|---|
| This branch | 1743 passed, 7 skipped | 19 failed, 4 errors |
| Baseline `classifier-routing-p0` | 1706 passed, 7 skipped | 16 failed, 4 errors |

The dependency is **pre-existing**, not introduced here — the baseline fails the
same way. The `.cache` directory is gitignored and is not part of any commit.


## 12. Numeric drift report

All 50 fixtures run through `ModelRouter.run_all` + `ModelAgreementAnalyzer`
before and after:

| Metric | Differences |
|---|---|
| median value | **0** |
| per-model `value_per_share` | **0** |
| per-model status | **0** |
| `n_solved` / `n_applicable` | **0** |

Named checks:

| Check | Result |
|---|---|
| MSFT healthy valuation | `DCF $206.04`, `Solved` — unchanged |
| JPM Bank RIM | `$145.26`, `Solved` — unchanged |
| BAC Bank RIM | `$38.48` — unchanged |
| BRK-B share-basis gate | `P/E`, `P/B` still blocked |
| Visa DCF sensitivity | refused (0 cells) — unchanged |
| Visa SOTP | `Insufficient Data`, `display_only=True`, no trusted target price |
| Visa median | `80.39` before and after |

Zero drift is expected: no production caller supplies `segments=`, so the new
gate has nothing to act on in the fixture run.

## 13. Remaining limitations

1. **Segment-to-filing association is not implementable here.** Filing existence
   is verifiable; that a filing *discloses this segment's numbers* is not. No
   XBRL segment-fact reader or label→concept mapping exists in the repository.
   Consequence: external segments cannot reach `SOLVED` under the default
   verifier. Status: `PENDING_VALIDATION`, by design.
2. **`LocalFilingRegistryVerifier` covers only registered tickers.** It reads
   `.cache/share_count_engine.json`, which the share-count engine populates for
   the tickers it has processed. A ticker outside that set cannot have even
   filing existence verified. It also fails closed if the cache is absent.
3. **`data/filing_evidence.py` performs live network I/O in `latest_filing`**,
   which the `offline=True` flag does not gate (it only gates `get_segments`).
   The contract does not use `latest_filing`, precisely so that a read-only
   verification step cannot depend on the network. Worth fixing separately.
4. **Activity duplication is lexical.** The Jaccard threshold catches relabelled
   copies, not two genuinely different businesses described with shared
   vocabulary. A false negative remains possible.
5. **No segment-level peer multiples exist in the data model.** The contract can
   validate that a *declared* basis is present; it cannot supply one.
6. **Reconciliation uses consolidated TTM revenue only.** Segments reported on a
   different consolidation basis (e.g. including inter-segment revenue) may trip
   the 1 % tolerance in either direction.

## 14. Exact changed-file list

New:

* `analysis/segment_provenance.py` — contract, `SourceVerifier` protocol,
  `LocalFilingRegistryVerifier`, `PENDING_VALIDATION` state, import-time
  `_resolve_verifier` default.
* `tests/test_sotp_provenance_contract.py` — 54 tests.
* `docs/audit/SOTP_EXTERNAL_PROVENANCE_HARDENING.md` (this file)

Modified:

* `models/sotp.py` — `activity` field on `SOTPSegment`; no verifier on any
  supported interface (constructor and kwargs both refused); final downgrade in
  `calculate`;
  `segment_provenance` in `breakdown`; pending-validation vs rejected notes;
  corrected `_normalize_external_segments` docstring.
* `tests/conftest.py` — `SyntheticSourceVerifier`, `synthetic_source_verifier`
  fixture, and the `sotp_with_verifier` test-only factory (test infrastructure,
  clearly marked; the only place a verifier is injected).
* `tests/test_special_models.py` — uses the synthetic resolver.
* `tests/test_p0_routing_contracts.py` — uses the synthetic resolver.

No snapshot, golden baseline, or frozen fixture was changed.

## 15. Production-reachable vs latent

| Item | Class |
|---|---|
| Unvalidated `segments=` producing `SOLVED`/`APPROXIMATE` | **Latent Python API weakness** — no first-party caller passes `segments=` |
| Well-formed fabricated citation accepted as verified | **Closed by this change** — verification is now resolver-decided |
| Non-hybrid Conglomerate reaching median on thin input | **Latent** — no fixture is such a company |
| Uniform-multiple collapse in the derived path | **Production-reachable** — already fixed at `e450c0e` (P0-2), preserved here |
| Derived-path circularity (`APPROXIMATE`/`INSUFFICIENT_DATA`) | **Production-reachable** — correctly disclosed, not silently trusted |

The production path's behaviour is unchanged. The change closes the latent
external-input surface so that a future caller cannot inherit it.

## 16. Trust boundary audit (final gate)

This section was added after an adversarial review of verifier injection. The
first implementation **failed** that review and was corrected.

### 16.1 The defect

The verifier was read from ordinary caller kwargs:

```python
verifier=kwargs.get("segment_verifier"),     # models/sotp.py, before the fix
```

Because `ValuationModel.run()` forwards `**kwargs` to `calculate()`, any caller
could supply both the claim *and* its verdict. Measured, on a payload whose only
defect was `source="peer comps"`:

| Vector | Before | After |
|---|---|---|
| `run(segment_verifier=EverythingVerifier())` | `Solved`, `peer_valid=True`, `$173.83` | `TypeError` |
| `calculate(segment_verifier=EverythingVerifier())` | `Solved`, `peer_valid=True`, `$173.83` | `TypeError` |
| Duck-typed verifier in kwargs | accepted | `TypeError` |
| Test-only `SyntheticSourceVerifier` via kwargs | accepted | `TypeError` |
| Rebind module `_DEFAULT_VERIFIER` | `Solved`, `peer_valid=True` | no effect |

An earlier probe with *thin* input (bare `{label: ev}`) did not expose this,
because thin input also fails period/activity/basis. Only a fully-populated
payload isolates the boundary. That is why the fix is backed by tests that use a
fully-populated payload.

### 16.2 The first correction was insufficient

The first attempt replaced the kwargs read with **constructor injection**:
`SOTPModel(source_verifier=...)`. That was a mistake, and the review caught it.

A public constructor *is* an ordinary supported interface. Measured on the same
fully-populated payload:

| Vector | Before | After first fix |
|---|---|---|
| `run(segment_verifier=...)` | `Solved` | `TypeError` |
| `SOTPModel(source_verifier=EverythingVerifier()).run(...)` | — | **`Solved`, `peer_valid=True`, `$173.83`** |

It reached Model Agreement too: `n_solved` 2 → 3 and the consensus median moved
`$80.39 → $139.37`. The hole had been **relocated, not closed**. "Dependency
injection convention" is not a trust argument: the question is whether an
untrusted caller controls the injection site, and here they did.

### 16.3 The correction (final)

1. **No verifier on any supported interface** (`models/sotp.py`). The public
   constructor signature is `__init__(self, conglomerate_discount=0.10)`.
   `calculate()` raises `TypeError` if `segment_verifier` appears in kwargs.
   Refusing loudly beats ignoring: a caller relying on it finds out immediately.
2. **Test-only injection in test code** (`tests/conftest.py`). The positive path
   is reached by assigning `model._source_verifier` from a test fixture. That is
   ordinary in-process attribute assignment — the same power as monkeypatching —
   and is deliberately not a shipped API. Nothing in `models/` exposes a seam.
3. **Import-time default** (`analysis/segment_provenance.py`).
   `_resolve_verifier(verifier, _trusted_default=_DEFAULT_VERIFIER)` captures the
   production verifier in `__defaults__` at import, so rebinding the module
   attribute cannot redirect the default path.

All production paths (`ModelRouter`, CLI, Telegram, benchmark) construct
`SOTPModel()` with no verifier, so removing the parameter changed nothing for
them — confirmed by zero numeric drift against baseline `e450c0e`.

### 16.4 What remains outside the boundary

Arbitrary in-process monkeypatching (replacing `SOTPModel.calculate`, assigning
`model._source_verifier`, rewriting a module) is not preventable by a library and
is equivalent to executing code. The claim here is narrower and accurate: **no
supported model execution interface accepts a verifier** — not the constructor,
not `run`, not `calculate`, not the router — and the production default is not
reachable through a name lookup.

### 16.5 Enforcement locations

| Concern | Location |
|---|---|
| No verifier on the constructor | `models/sotp.py` `SOTPModel.__init__` |
| Test-only injection | `tests/conftest.py` `sotp_with_verifier` fixture |
| kwargs verifier refused | `models/sotp.py` `calculate()`, `if kwargs.get("segment_verifier") is not None: raise TypeError` |
| Default not rebindable in effect | `analysis/segment_provenance.py` `_resolve_verifier` default argument |
| Caller flags inert | `_normalize_external_segments` reads no verification key |

Test evidence: `test_trust_01` … `test_trust_17` in
`tests/test_sotp_provenance_contract.py`. `test_trust_09`–`12` pin that the
constructor rejects a verifier and has no such parameter; `test_trust_13`–`14`
pin the router; `test_trust_15` pins that the injection seam lives only in
`tests/`; `test_trust_16` is the positive control.

## 17. Direct answers to the review questions

**Which sources can actually be verified?** SEC accession numbers that appear in
`.cache/share_count_engine.json` for the supplied ticker. Nothing else. That
registry is populated from real SEC XBRL facts, so it is a genuine authority for
filing existence and period — but only for tickers it has processed.

**Which sources are only syntactically validated?** Everything else:
`10-K FY2025 Note 4`-style references, named providers (FMP/Yahoo/AkShare), and
any accession not present in the local registry — including a correctly-shaped
fabricated one. These report `source_reference_well_formed=True` and
`source_authoritatively_verified=False`.

**Does `SOLVED` require authoritative provenance?** Yes. `validated` requires
`source_authoritatively_verified` **and** `segment_associated`, and `SOLVED`
requires every segment validated. Since the default verifier can never set
`segment_associated`, external segments cannot reach `SOLVED` in production.
No supported interface accepts a verifier at all (§16), so an untrusted caller
cannot supply one that sets `segment_associated` either.

**Does any source-verification limitation remain?** Yes, and it is the material
one: the repository cannot tie a segment's numbers to a filing. Filing existence
and period are verifiable; segment disclosure is not. This is stated as
`PENDING_VALIDATION` rather than being papered over with a syntactic pass.

---

**STOP.** No commit, push, merge or PR. Awaiting independent review.
