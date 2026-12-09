# TASK QUEUE

Statuses: `TODO` / `IN_PROGRESS` / `DONE` / `BLOCKED` / `NOT_TESTED`

| ID | Task | Status | Notes |
| --- | --- | --- | --- |
| BOOT-1 | Startup GitHub/repo verification | DONE | main @ 730702d, clean |
| BOOT-2 | Environment bootstrap (CI pins) | DONE | pytest/numpy/scipy/pandas installed |
| BOOT-3 | Work branch `agent/reverse-dcf-stress-test` | DONE | created off main |
| BOOT-4 | Cache-pollution cleanup | DONE | 9 extras backed up, not deleted |
| BOOT-5 | Recovery system (docs/agent_state + reports tree) | DONE | files being written |
| BOOT-6 | Baseline full-suite run + record | DONE | background log |
| BOOT-7 | Baseline frozen 50-ticker status snapshot | DONE | status tally + false-solved inventory |
| T01 | Mathematical correctness (independent cross-check) | DONE | forward DCF math re-implemented independently |
| T02 | Reverse-valuation correctness (fwd/rev consistency) | DONE | |
| T03 | Financial data quality (missing/degenerate inputs) | DONE | |
| T04 | Cross-industry coverage | DONE | |
| T05 | Market-regime stress | DONE | |
| T06 | Extreme cases (NaN/inf/units) | DONE | |
| T07 | Evidence quality | DONE | |
| T08 | **False-SOLVED adversarial stress (highest priority)** | DONE | False Solved must be 0 |
| T09 | SOLVED-eligibility gate | DONE | 10 clauses, each broken alone must demote. NOTE: originally scoped as 'historical backtest'; no historical price series exists in the frozen snapshot, so the suite gates SOLVED-eligibility instead. A true backtest remains NOT DONE. |
| T10 | Mutation testing of guards | DONE | each guard's removal must fail a test |
| T11 | Regression | DONE | |
| T12 | Data/cache isolation | DONE | |
| RES-01..05 | Resilience (interrupt, wipe, push-fail, context loss, repeat) | DONE | |

## Notes on priority

Per protocol §0 and §12: False-SOLVED prevention (T08) outranks coverage
breadth. Mathematical correctness (T01) must be established independently —
production code may not be its own oracle.

| T18-A01 | Historical data feasibility audit (read-only) | DONE | docs/audit/T18_A01_DATA_FEASIBILITY_AUDIT.md — verdict PARTIALLY_VERIFIED, PROCEED-NARROWED |
| T18-A02 | PIT observation/snapshot dataclasses + reason codes (no I/O) | DONE | data/pit_contracts.py; awaiting review |
| T18-A02-R1 | Review remediation: R1 restatement fail-closed, R2 WACC/FX vintage eligibility, R3 identity malformed input, docs count | DONE | 43 base + 12 mutation (12/12) + 29 remediation + 4 coverage; reviewed |
| T18-A02-R1-FIX1 | restatement_status runtime-type fail-closed (None/str/object rejected) | DONE | +RESTATEMENT_STATUS_INVALID (19 codes); 43 base + 13 mutation (13/13) + 40 remediation + 4 coverage; awaiting review |
| T18-A03-M1 | SEC raw evidence fetcher (read-only, fail-closed, write-once) | DONE | 44 unit + 6 mutation (6/6); reviewed |
| T18-A03-M1-FIX1 | Evidence-integrity remediation R5–R9 | DONE | 66 unit + 9 mutation (9/9); reviewed |
| T18-A03-M1-FIX2 | Final close-out: offline-only test UA, real M8/M9 mutants, doc SHA alignment | DONE | 69 unit + 10 mutation (10/10); reviewed |
| T18-A03-M1-FIX3 | M3 404 missing-vs-error real mutation; doc totals staged | DONE | 69 unit + 11 mutation (11/11); reviewed |
| T18-A03-M1-FIX4 | Complete M3 404 assertions (acquisition-failure) + SHA doc alignment | DONE | 69 unit + 11 mutation (11/11); reviewed |
| T18-A03-M1-FIX5 | Record exact authoritative branch tip (docs only) | DONE | FIX3 code commit (not tip) `ccc0e1e1a8967f34266674952fc1337f5411d116`; FIX4 commit = branch HEAD immediately after FIX4 `b31b6ae143ae90a66f890afc18a92ea657e549d5` (historical); main `730702d`; reviewed |
| T18-A03-M1-FIX6 | Distinguish historical FIX4 HEAD from FIX5 HEAD (docs only) | DONE | FIX4 `b31b6ae143ae90a66f890afc18a92ea657e549d5` (historical); FIX5 `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1` (historical at FIX7; was branch HEAD immediately after FIX5); main `730702d`; reviewed |
| T18-A03-M1-FIX7 | Record FIX6 as current remote HEAD (docs only) | DONE | FIX4 `b31b6ae…`/FIX5 `d9f25ec…` historical; FIX6 `20fbc116a9e55427446e0d630a0d2cbd3eedbe90` = current remote HEAD; FIX7 commit `8c2e7d06dac08c19014c00c234ed534306f6fea2` (tip = `git ls-remote`); main `730702d`; awaiting review |
| T18-A03-M2 | Filing-dated fact extraction (fail-closed; provenance, amendment, conflict) | DONE | data/filing_facts.py; 90 adversarial + 14 mutation (14/14); 17 guards source-mutation-verified; docs/audit/T18_A03_M2_FILING_FACTS.md; feature commit `1587f91` |
| T18-A03-M2-FIX1 | Availability integrity (forged availability + unsafe tz fallback) | DONE | new codes AVAILABILITY_MISSING/BEFORE_FILING/POLICY_INVALID/UNRESOLVABLE; 23 adversarial + 4 mutation (all 4 source-mutation-verified); awaiting review |
| T18-A03-M3..M5 | Concept resolver, PIT cutoff, adversarial | IN_PROGRESS | M3 VERIFIED (Role B + Role C PASSED); M4 VERIFIED (Role B + Role C PASSED); M5 entry gate now satisfied |
| T18-A03-M3 | SEC concept resolver (fail-closed; versioned rule + structural proof) | DONE | data/sec_concept_resolver.py; 48 adversarial + 9 mutation; 22 reason codes; docs/audit/T18_A03_M3_CONCEPT_RESOLVER.md; awaiting review |
| T18-A03-M3-FIX1 | Integrity remediation FIX-A..F | DONE | 48 orig adversarial (unchanged) + 9 orig mutation retargeted + 62 new adversarial + 8 new mutation; all 6 guards source-mutation-verified (module restored byte-identical); 43 reason codes; awaiting review |
| T18-A03-M3-FIX2 | Taxonomy + evidence integrity FIX-G..L | DONE | 43 new adversarial + 11 new mutation; M3 total 181; all 6 guards source-mutation-verified (module restored byte-identical); awaiting review |
| T18-A03-M3-FIX3 | QName namespace binding + extension source scope (M, N) | DONE | 35 new adversarial + 7 new mutation; M3 total 223; all 3 guards source-mutation-verified (module restored byte-identical); awaiting review |
| T18-A03-M3-FIX4 | Extension prefix binding + explicit source-version scope + independent source/target versions (O, P, Q) | DONE | 32 new adversarial + 4 new mutation; M3 total 259; all 3 guards source-mutation-verified (module restored byte-identical, sha256 1748a79d…); awaiting review |
| T18-A03-M3-FIX5 | ConceptIdentity evidence immutability + real QName binding evidence (R1, R2) | DONE | 26 new adversarial + 3 new mutation; M3 total 288; 3 source-level mutants killed (module restored byte-identical, sha256 477937e7…); awaiting review |
| T18-A03-M3-FIX6 | Complete ConceptIdentity runtime immutability (S) | DONE | 41 new adversarial (A–I) + 12 new mutation; M3 total 341; 3 source-level mutants killed (module restored byte-identical, sha256 f12f0c4c…); awaiting review |
| T18-A03-M3-FIX7 | ConceptDefinition.taxonomy_version runtime-type integrity (T) | DONE | 59 new adversarial (A–H) + 4 new mutation; M3 total 404; 4 source-level mutants killed (module restored byte-identical, sha256 0a9fbdf8…); awaiting review |
| T18-A03-M4 | PIT cutoff resolver (fail-closed eligibility: cutoff semantics, availability floor, conflicts, amendments, M2/M3 boundary) | DONE | 85 adversarial (A–H) + 8 mutation; 8/8 real source-level mutants killed (module restored byte-identical, sha256 4e0a2e41…); full suite 3609 passed/7 skipped; awaiting review |
| T18-A03-M4-FIX1 | Bind M3 identity to observation + strict M2/M3 runtime types | DONE | F1 identity binding + F2 strict types; 24 group-I tests + mutants 9–12; 4/4 real source-level mutants killed (sha256 c0004aae…); M4 121 passed; awaiting review |
| T18-A03-M4-FIX2 | Validate M3 authorization evidence (F1) + refuse unprovable taxonomy/namespace (F2) + M2 eligibility/code consistency (F3) | DONE | F1 replays decision evidence via M3 resolve_concept (as_dict match); F2 requires explicit provenance taxonomy; F3 `eligible==(codes empty)`; groups J/K/L/M added + group I on real decisions; mutants 13–16; 4/4 real source-level mutants killed (sha256 0255c82e…); M4 145 passed; awaiting review |
| T18-A03-M4-FIX3 | Wire M3 authorization evidence into the production eligibility path (preserve result+evidence; fail closed on raise; prove guard load-bearing on public path) | DONE | F1: `mapping_authorized`/`mapping_authorization_detail` in verdict+payload+checks, try/except fail-closed, snapshot independent; F2: group N (13 public-resolver tests) + call-count + mutants m17–m19; 3/3 real source-level mutants killed (sha256 e264e2ab…); M4 161 passed; awaiting review |
| T18-A03-M4-FIX4 | Preserve M3 authorization evidence across every post-authorization verdict (all downstream `_refuse_verdict` paths) | DONE | F: local `refuse()` closure defaults `mapping_identity`; 11 downstream calls converted; no-mapping path unchanged; group O (12 public-resolver tests) + guards m20–m23; 5/5 real source-level mutants killed (sha256 7ea49414…); M4 177 passed; awaiting review |
| T18-A03-M4-FIX4-FIX1 | Isolate authorization evidence in the fingerprint test (dataclasses.replace twin) + real floor-unresolvable coverage | DONE | Test-only: rewritten fingerprint test isolates auth fields (negative control collides when payload drops them); added floor-unresolvable test (availability_for→None); real source-level payload mutation killed; M4 178 passed; M2+M3 508; awaiting review |
| T18-A03-M4-FIX4-FIX2 | Snapshot fail-closed: B1 empty snapshot → REFUSED; B2 invalid cutoff preserves keyed verdicts | DONE | New NO_OBSERVATIONS code; removed `cutoff_utc is not None` grouping gate; `_resolve_group` cutoff Optional; group P (10 public-API tests); mutations S1–S6 real source-level all killed (sha256 aec42e2c…); M4 188; M2+M3 508; awaiting review |
| T18-A03-M4-FIX4-FIX2-FIX1 | Invalid-cutoff M2/M3 evidence preservation (real values, not names) | DONE | New `_refuse_invalid_cutoff()` runs cutoff-independent M2 (`_strict_m2_verdict`) and M3 (`_authorize_mapping_evidence`+`_bind_mapping_identity`) preserving True/False/None faithfully; valid path unchanged; group Q (15 public-API + fingerprint) + fixed group P test; mutations M1–M5 all killed (sha256 125a4f27…); M4 203; M2+M3 508; awaiting review |
| T18-A03-M4-FIX4-FIX2-FIX1-FIX1 | Invalid-cutoff rejection-code completeness (M2_REFUSED / CONCEPT_MAPPING_NOT_ACCEPTED / CONCEPT_MAPPING_MISSING) | DONE | `_refuse_invalid_cutoff()` emits same M2/M3 codes as valid path + accepts `require_concept_mapping`; True/False/None, binding, strict validation, valid path unchanged; group R (12 public-API + fingerprint); mutations M1–M4 all killed (sha256 046784f8…); M4 215; M2+M3 508; awaiting review |
| T18-A04 | Temporal guard (availability<=cutoff) + adversarial tests | TODO | leakage-critical |
| T18-A05 | Price-basis audit (raw vs adjusted close) | TODO | highest-risk unknown |
| T18-A06 | Snapshot builder with input/output hashes | TODO | |
| T18-A07 | Prototype backtest, >=2 industries incl. delisted XBRL-era name | TODO | |
| T18-A08 | Outcome evaluation separated from input reconstruction | TODO | |
| T18-A09 | Adversarial + mutation suite for temporal controls | TODO | |
| T18-A10 | Independent audit + final T18 report | TODO | |
| T18-A03-M4-REM-A-E | Remediate independent-audit blockers B1/B2/B3 + risks F2/F5/F6 (exact-type trust boundary; floor fail-closed; deterministic duplicates; M2 evidence tests; iteration/eligible_facts safety) | DONE | A: exact-type `FilingFactObservation`/`SecProvenance` (subclass→REFUSED OBSERVATION_INVALID, no false ELIGIBLE); B: narrow floor try/except→AVAILABILITY_UNRESOLVABLE; C: dedup+sort on full fingerprint, materially-distinct same-accession→MULTIPLE_OBSERVATIONS deterministically; D: group V kills M2D/M2C/M3N; E: iteration fail-closed + `eligible_facts()` gated on aggregate ELIGIBLE; groups S5/T5/U8/V6/W9 (+33); 9/9 real source-level mutants killed (sha256 bb01a9bb…); M4 248; M2+M3 508; full 3775 passed/7 skip/2 failed/1 error (2 failed + 1 error pre-existing on pristine 58e8e12); awaiting independent audit |
