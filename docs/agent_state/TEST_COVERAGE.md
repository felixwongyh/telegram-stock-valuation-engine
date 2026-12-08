# TEST COVERAGE (stress-test protocol view)

Maps protocol suites T01–T12 + RES to status. A suite is `PASS` only after it has
actually run and produced a report under `reports/stress_tests/`.

| Suite | Description | Status | Report |
| --- | --- | --- | --- |
| Baseline | Existing repo suite on clean cache | PASS (2479p/25s/0f) | RECOVERY_LOG |
| T01 | Mathematical correctness (independent) | PASS (19) | T01_REPORT |
| T02 | Reverse-valuation correctness | PASS (25) | T02_REPORT |
| T03 | Financial data quality | PASS (49 tickers, 0 false-SOLVED) | T03_REPORT |
| T04 | Cross-industry | PASS (15) | T04_REPORT |
| T05 | Market regimes | PASS (8) | T05_REPORT |
| T06 | Extreme cases | PASS (14) | T06_REPORT |
| T07 | Evidence quality | PASS (6) | T07_REPORT |
| T08 | False-SOLVED adversarial | PASS (fixed KI-02) | T08_REPORT |
| T09 | Solved eligibility | PASS (25) | T09_REPORT |
| T10 | Mutation | PASS (17/17 killed) | T10_REPORT |
| T11 | Regression | PASS (6) | T11_REPORT |
| T12 | Data/cache isolation | PASS (22) | T12_REPORT |
| RES-01..05 | Resilience | PASS (9) | RES_REPORT |
| T18-A01 | Historical data feasibility audit | PASS (read-only; probes re-runnable) | T18_A01_DATA_FEASIBILITY_AUDIT |
| T18-A02 | PIT contracts + reason codes | PASS (superseded by A02-R1) | T18_A02_PIT_CONTRACTS |
| T18-A02-R1 | Review remediation (R1/R2/R3) | PASS (superseded by A02-R1-FIX1) | T18_A02_PIT_CONTRACTS |
| T18-A02-R1-FIX1 | restatement_status runtime-type fail-closed | PASS (43 base + 13 mutation 13/13 + 40 remediation + 4 coverage) | T18_A02_PIT_CONTRACTS |
| T18-A03-M1 | SEC raw evidence fetcher | PASS (44 unit + 6 mutation 6/6) | T18_A03_M1_SEC_FETCHER |
| T18-A03-M1-FIX1 | Evidence-integrity remediation R5–R9 | PASS (66 unit + 9 mutation 9/9) | T18_A03_M1_SEC_FETCHER |
| T18-A03-M1-FIX2 | Final close-out (offline UA, real mutants) | PASS (69 unit + 10 mutation 10/10) | T18_A03_M1_SEC_FETCHER |
| T18-A03-M1-FIX3 | M3 404 missing-vs-error real mutation | PASS (69 unit + 11 mutation 11/11) | T18_A03_M1_SEC_FETCHER |
| T18-A03-M1-FIX4 | Complete M3 404 assertions + SHA docs | PASS (69 unit + 11 mutation 11/11) | T18_A03_M1_SEC_FETCHER |
| T18-A03-M1-FIX5 | Record exact authoritative branch tip (docs only; no code/test change) | PASS (unchanged: 69 unit + 11 mutation 11/11) | T18_A03_M1_SEC_FETCHER |
| T18-A03-M1-FIX6 | Distinguish historical FIX4 HEAD from current FIX5 HEAD (docs only; no code/test change) | PASS (unchanged: 69 unit + 11 mutation 11/11) | T18_A03_M1_SEC_FETCHER |
| T18-A03-M1-FIX7 | Record FIX6 as current remote HEAD (docs only; no code/test change) | PASS (unchanged: 69 unit + 11 mutation 11/11) | T18_A03_M1_SEC_FETCHER |

## Exact SHA record (verbatim)

- FIX3 code commit = `ccc0e1e1a8967f34266674952fc1337f5411d116` (code/test only — **not** the branch tip)
- FIX4 commit = `b31b6ae143ae90a66f890afc18a92ea657e549d5` (historical; remote HEAD immediately after FIX4 = same SHA, **not** the current tip)
- FIX5 commit = `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1` (historical; remote HEAD immediately after FIX5 = same SHA, **not** the current tip)
- FIX6 commit = `20fbc116a9e55427446e0d630a0d2cbd3eedbe90` (current authoritative remote branch HEAD = same SHA)
- FIX7 commit = `8c2e7d06dac08c19014c00c234ed534306f6fea2` (this documentation commit; actual branch tip = `git ls-remote origin refs/heads/agent/reverse-dcf-stress-test`, verified after push)
- Main remains = `730702d772c56c3ec1150dce4a79f58e9afcb76d`
| T18-A03-M2 | Filing-dated fact extraction (fail-closed) | PASS (67 adversarial + 10 mutation 10/10) | T18_A03_M2_FILING_FACTS |
| T18-A03-M2-FIX1 | Availability integrity (forged availability, unsafe tz fallback) | PASS (23 adversarial + 4 mutation, 4/4 source-mutation-verified) | T18_A03_M2_FILING_FACTS §11 |
| T18-A03-M3 | SEC concept resolver (fail-closed; versioned rule + structural proof) | PASS (48 adversarial/positive/determinism + 9 mutation 9/9) | T18_A03_M3_CONCEPT_RESOLVER |
| T18-A03-M3-FIX1 | Integrity remediation FIX-A..F (identity binding, per-field status, strict namespace, rule version, M2 runtime types, audit evidence) | PASS (48 orig adversarial unchanged + 9 orig mutation + 62 new adversarial + 8 new mutation; all 6 guards source-mutation-verified, module restored byte-identical) | T18_A03_M3_CONCEPT_RESOLVER §FIX1 |
| T18-A03-M3-FIX2 | Taxonomy + evidence integrity FIX-G..L (mandatory target taxonomy, namespace-version binding, provenance taxonomy binding, extension target-version licensing, complete ambiguity evidence, deep immutability) | PASS (43 new adversarial + 11 new mutation; M3 total 181; all 6 guards source-mutation-verified, module restored byte-identical) | T18_A03_M3_CONCEPT_RESOLVER §FIX2 |
| T18-A03-M3-FIX3 | QName namespace binding + extension source scope (expanded QName URI binding, deterministic prefix binding, extension source scope) | PASS (35 new adversarial + 7 new mutation; M3 total 223; all 3 guards source-mutation-verified, module restored byte-identical) | T18_A03_M3_CONCEPT_RESOLVER §FIX3 |

## M3 SHA record (verbatim)

- Module commit = `c5c07afc48f7a6c21c9d3fd662e82455c024b24c` (data/sec_concept_resolver.py)
- Tests commit = `254d8e82cda728382377cb5ebb2c955ca867507d` (adversarial + mutation tests)
- Docs commit = this documentation commit (actual branch tip = `git ls-remote origin refs/heads/agent/reverse-dcf-stress-test`, verified after push)
- Main remains = `730702d772c56c3ec1150dce4a79f58e9afcb76d`
| T18-A03-M3-FIX4 | Extension prefix binding + explicit source-version scope + independent source/target versions (O, P, Q) | PASS (32 new adversarial + 4 new mutation; M3 total 259; all 3 guards source-mutation-verified, module restored byte-identical) | T18_A03_M3_CONCEPT_RESOLVER §FIX4 |
| T18-A03-M3-FIX5 | ConceptIdentity evidence immutability + real QName binding evidence (R1, R2) | PASS (26 new adversarial + 3 new mutation; M3 total 288; 3 source-level mutants killed, module restored byte-identical) | T18_A03_M3_CONCEPT_RESOLVER §FIX5 |
| T18-A03-M3-FIX6 | Complete ConceptIdentity runtime immutability (S) | PASS (41 new adversarial A–I + 12 new mutation; M3 total 341; 3 source-level mutants killed, module restored byte-identical) | T18_A03_M3_CONCEPT_RESOLVER §FIX6 |
| T18-A03-M3-FIX7 | ConceptDefinition.taxonomy_version runtime-type integrity (strict snapshot + no str() coercion in any version comparison) | PASS (59 new adversarial A–H + 4 new mutation; M3 total 404; 4 source-level mutants killed, module restored byte-identical) | T18_A03_M3_CONCEPT_RESOLVER §FIX7 |
| T18-A03-M4 | PIT cutoff resolver (fail-closed eligibility: cutoff boundaries, availability floor, conflict/amendment handling, M2/M3 boundary) | PASS (85 adversarial A–H + 8 mutation; 8/8 real source-level mutants killed, module restored byte-identical) | T18_A03_M4_CUTOFF_RESOLVER |
| T18-A03-M4-FIX1 | M3 identity binding + strict M2/M3 runtime types | PASS (24 group-I + 4 patch mutants; 4/4 real source-level mutants killed) | T18_A03_M4_CUTOFF_RESOLVER §FIX1 |
| T18-A03-M4-FIX2 | M3 authorization-evidence validation (F1) + unprovable taxonomy/namespace refusal (F2) + M2 eligibility/code consistency (F3) | PASS (129 integrity incl. groups J/K/L/M + 16 mutation; 4/4 real source-level mutants killed, module restored byte-identical) | T18_A03_M4_CUTOFF_RESOLVER §FIX2 |
| T18-A03-M4-FIX3 | Wire M3 authorization evidence into the production eligibility path (preserve result+evidence, fail closed on raise, prove load-bearing on public path) | PASS (142 integrity incl. group N public-resolver + 19 mutation; 3/3 real source-level mutants killed, module restored byte-identical) | T18_A03_M4_CUTOFF_RESOLVER §FIX3 |
| T18-A03-M4-FIX4 | Preserve M3 authorization evidence across every post-authorization verdict | PASS (154 integrity incl. group O + 23 mutation; 5/5 real source-level mutants killed, module restored byte-identical; guards m20–m23 supplementary) | T18_A03_M4_CUTOFF_RESOLVER §FIX4 |
| T18-A03-M4-FIX4-FIX1 | Isolate authorization evidence in the fingerprint test + real floor-unresolvable coverage | PASS (155 integrity + 23 mutation; fingerprint test uses dataclasses.replace twin with negative control; real source-level payload mutation killed) | T18_A03_M4_CUTOFF_RESOLVER §FIX4-FIX1 |
| T18-A03-M4-FIX4-FIX2 | Snapshot fail-closed: B1 empty snapshot → REFUSED (NO_OBSERVATIONS); B2 invalid cutoff preserves keyed per-observation verdicts | PASS (165 integrity incl. group P public-API + 23 mutation; 6/6 real source-level mutants S1–S6 killed, module restored byte-identical sha256 aec42e2c…; M4 188, M2+M3 508, full 3706 passed / 7 skipped / 1 pre-existing error) | T18_A03_M4_CUTOFF_RESOLVER §FIX4-FIX2 |
| T18-A03-M4-FIX4-FIX2-FIX1 | Invalid-cutoff M2/M3 evidence preservation: real M2 values + real M3 auth/bind (True/False/None semantics), valid path unchanged | PASS (180 integrity incl. group Q public-API + fingerprint, 23 mutation; 5/5 real source-level mutants M1–M5 killed, module restored byte-identical sha256 125a4f27…; M4 203, M2+M3 508, full 3721 passed / 7 skipped / 1 pre-existing error) | T18_A03_M4_CUTOFF_RESOLVER §FIX4-FIX2-FIX1 |
| T18-A03-M4-FIX4-FIX2-FIX1-FIX1 | Invalid-cutoff rejection-code completeness: M2_REFUSED / CONCEPT_MAPPING_NOT_ACCEPTED / CONCEPT_MAPPING_MISSING emitted on invalid cutoff, matching valid path | PASS (192 integrity incl. group R public-API + fingerprint, 23 mutation; 4/4 real source-level mutants M1–M4 killed, module restored byte-identical sha256 046784f8…; M4 215, M2+M3 508, full 3733 passed / 7 skipped / 1 pre-existing error) | T18_A03_M4_CUTOFF_RESOLVER §FIX4-FIX2-FIX1-FIX1 |
