# T95 — R-A1 Legacy Dimensions Ambiguity Fix

Fixes T94 R-A1: `canonical_dimensions` returned legacy strings unchanged, so a
legacy string could be value-identical to the canonical JSON of structured
dimensions. Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f` (unchanged).

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## 1. Changed files (SHA256)

| File | sha256 | Change |
|---|---|---|
| `data/share_count_engine.py` | `ed19a68a…` | Tagged `canonical_dimensions`; `DimensionKind` + `DimensionInfo` + `parse_dimensions`; extraction always tags (empty → `v1:[]`) |
| `analysis/share_count_evidence.py` | `51babc4f…` | `_dimensions_trust_ok` fail-closed gate in `_trusted_provenance` / `_mint` / `verify`; kind-aware `is_dimensioned` |
| `tests/test_t95_dimensions_trust.py` | `f8879232…` | new (25 tests) |
| `tests/test_t93_sharefact_provenance_bridge.py` | `07bc2b99…` | 4 assertions updated for the tagged representation |

No `telegram_bot/`, `reporting/`, `models/router`, `main.py`; no cache.

## 2. Chosen representation & compatibility

A **tagged, versioned** serialization (`DimensionKind`):
- STRUCTURED — `"xbrl-dims/v1:" + json(sorted [axis,member] pairs)`.
- EMPTY_STRUCTURED — `"xbrl-dims/v1:[]"` (issuer-wide; trusted).
- LEGACY_OPAQUE — `"xbrl-dims/legacy:" + raw` (untrusted; exact, no strip/lower).
- MISSING — `None`.
- INVALID — malformed type/structure (reject).

`parse_dimensions` classifies; **only** STRUCTURED / EMPTY_STRUCTURED are trusted.
Legacy strings remain constructible (`ShareFact(dimensions="ClassA")`) and are
still bound by the fact digest, but are classified LEGACY_OPAQUE and cannot
qualify. The genuine extraction (`_enrich_from_filing_xbrl`) now always tags —
`canonical_dimensions(ff.dimensions)` — so an issuer-wide fact yields `v1:[]`
(EMPTY_STRUCTURED), never a legacy `""`.

## 3. Collision prevention

- structured `{"Axis":"Member"}` → `xbrl-dims/v1:[["Axis","Member"]]`.
- legacy `'[["Axis","Member"]]'` → `xbrl-dims/legacy:[["Axis","Member"]]`.

The two carry distinct, mandatory prefixes → never equal. Stripping a prefix
yields an untagged string → `parse_dimensions` → LEGACY_OPAQUE (fail closed), so
the discriminator cannot be removed/bypassed. `parse_dimensions` requires the v1
body to be the **exact canonical JSON** (sorted pairs, str members, round-trip);
a non-canonical/malformed v1 body → INVALID.

## 4. Legacy fail-closed

`_dimensions_trust_ok(fact)` is `False` for LEGACY_OPAQUE / INVALID and is enforced
in `_trusted_provenance` (→ `UNTRUSTED_PROVENANCE`), `_mint_share_fact_provenance`
(→ `ValueError`) and `ShareFactProvenance.verify` (→ `False`). No silent parsing
or trust upgrade of legacy strings. `is_dimensioned` is now kind-aware: an
explicit empty structured set is issuer-wide (not a class dimension).

## 5. Fact digest binding

`_fact_binding_payload` binds the exact (tagged) `dimensions` string, so a change
in representation or trust classification changes the fact digest (tested:
structured vs legacy with identical content → different digest).

## 6. Tests and mutation

`tests/test_t95_dimensions_trust.py` (25): collision prevention (structured vs
legacy JSON / `str(dict)` / two legacy / missing-vs-empty / empty-vs-nonempty);
fail-closed (legacy tagged, untagged, no silent upgrade, malformed→INVALID,
unsupported type, trust gate); canonical stability (insertion order, pair
association, case distinct, whitespace significant, digest changes); regression
(caller facts remain `UNTRUSTED_PROVENANCE`).

Mutation **9/9 caught**, restored + hash-verified: remove structured prefix;
remove legacy prefix; untagged→STRUCTURED; legacy-prefix→STRUCTURED; drop
dimensions from fact payload (T95 + T88); structured `.lower()`; trust gate
always True; (T90) drop decision_fingerprint.

## 7. Regression

| Group | T93 | T95 |
|---|---|---|
| Top-level | 3322 / 21 | **3347 / 21** (+25) |
| Stress (excl t10) | 165 / 1 | **165 / 1** |
| Stress t10 | 18 | **18** |
| Audit | 1673 / 3 | **1673 / 3** |

**Total: 5203 passed / 25 skipped / 0 failed.** Ruff (`E4,E7,E9,F`) on touched
files → **All checks passed.**

## 8. T66 / qualification unchanged

`_EvidenceProvenance` semantics **unchanged** (no edit). `_composition_digest`
unchanged since T93 (additive). No `/val`, router, report, dashboard, Telegram, or
SOLVED-qualification change. `analysis/share_count_evidence.py` changes are
additive fail-closed gates + kind-aware `is_dimensioned` only.

## 9. Honest limitation

A string that is **exactly** the canonical `xbrl-dims/v1:…` form is, at the string
level, indistinguishable from a genuine structured value — but the provenance binds
the genuine composition observation + fact digest, so a forged string cannot
produce a valid capability. A legacy string passed through `canonical_dimensions`
always receives the `legacy:` tag and is never confused with structured.

## 10. Final status

- T88–T90 binding: **CLOSED**
- T91 review: **ACCEPTED**
- T93 bridge components: **implemented but not fully wired**
- T94 R-A1: **fixed by T95, pending Role B review**
- Genuine SEC ShareFact producer: **NOT AVAILABLE**
- Positive genuine SEC ShareFact path: **NOT AVAILABLE**
- Production SEC integration: **NOT AUTHORIZED**
- Live qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
