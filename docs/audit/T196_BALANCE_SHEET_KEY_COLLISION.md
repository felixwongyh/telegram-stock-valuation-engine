# T196 — Balance-Sheet Producer Key Collision (Fail Closed)

**Verdict: FIXED — BALANCE-SHEET KEY COLLISIONS FAIL CLOSED.**

The T195 balance-sheet producer keyed facts as `balance_sheet:<metric>:<period_end>`, omitting accession identity. Two
distinct accepted observations with the same metric+period therefore silently overwrote one another in the dict
(`facts[key] = fact`, last-wins) **before** the T183 single-accession selector ever saw them. T196 detects the collision,
emits **no** balance-sheet facts, and refuses the ingestion with an explicit `BALANCE_SHEET_FACT_KEY_COLLISION` reason.
Annual observations remain available. No balance-sheet producer is added beyond this correction; no SOLVED/QUALIFIED path.

---

## 1. Branch and HEAD before/after
- Before: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `05832bac8dc9975f470c9468d399582a7c571870` (parent `aa7654b…`).
- After: see final report / `T196_PROGRESS.md` (committed SHA and remote).

## 2. Exact collision mechanism and fix
- Mechanism (`analysis/sec_evidence_ingestion.py::_balance_sheet_context_facts`, pre-fix):
  `facts[f"balance_sheet:{metric.value}:{period.isoformat()}"] = fact`. Two accepted cash facts (e.g. accession
  `…0001` and `…0002`, same period) map to the **same key**; the second overwrites the first (last-wins). Verified by
  a probe: the composer accepted both cash facts but only one key survived.
- Fix: `_balance_sheet_context_facts(composition)` now returns `(facts, collision: bool)`.
  - A per-key **source identity** `_fact_identity(prov, fact) = (cik, accession, concept, unit, period_end,
    source_sha256, value)` distinguishes a duplicate from a collision.
  - If a key recurs with an **identical** identity → dedupe (the composition contract proves the same observation).
  - If a key recurs with a **distinct** identity → return `({}, True)` (emit **no** balance-sheet facts).
  - No first-wins/last-wins, no accession sorting, no value merge, no synthetic reconstruction.

## 3. Refusal propagation
The three call sites in `ingest_sec_evidence` consume `(facts, collision)`:
- `NO_ANNUAL_FACTS` / `INCOMPLETE_ANNUAL_FACTS`: `observations` uses the (empty-on-collision) facts; `reasons` append
  `BALANCE_SHEET_FACT_KEY_COLLISION`.
- `EVIDENCE_READY` path: on collision, `refusal_reasons.append("BALANCE_SHEET_FACT_KEY_COLLISION")` → the result is
  `RECONCILIATION_REFUSED` (fail closed). The annual observations remain in `observations` / `annual_observations`
  (`base`), and the balance-sheet set is empty.
- No zero values, no missing-value defaults; the conflicting observations remain in `composition` for inspection.

## 4. Independent accession and period behavior (T183/T185 preserved)
- Same metric + same period + **different accession** → producer collision → refuse all (neither overwrites).
- Same metric + same period + **same accession, distinct observations** → collision → refuse.
- Same metric + same period + **same accession, identical observation** → dedupe (no collision).
- **Cash from accession A + debt from accession B** (distinct metrics) → no producer collision; both accessions remain
  visible; the downstream `select_balance_sheet_snapshot` refuses `CROSS_ACCESSION_AMBIGUOUS`.
- **Distinct periods** → distinct keys; no period substitution or merge.
- No collision can produce an apparently complete balance-sheet snapshot: on collision the balance-sheet set is empty
  → the downstream snapshot refuses `NO_ELIGIBLE`.

## 5. Annual observation preservation
On a balance-sheet collision the annual observations remain (`"revenue" in res.observations`, `annual_observations`
non-empty) while the balance-sheet set is refused. Annual reconciliation behavior is unchanged.

## 6. Changed files and hashes
- `analysis/sec_evidence_ingestion.py` — `_balance_sheet_context_facts` returns `(facts, collision)`; `_fact_identity`
  helper; three call sites propagate `BALANCE_SHEET_FACT_KEY_COLLISION`.
- `tests/test_t196_balance_sheet_key_collision.py` — new focused tests.
- `tests/test_t195_balance_sheet_producer.py` — **scope expansion (required)**: the weak `assert len(accs) <= 2` was
  replaced with an exact collision-refusal assertion (`_bs_keys == []` + reason), and the `None` helper assertion
  adapted to the tuple return. The task explicitly required strengthening/replacing this weak assertion.
- `docs/audit/T196_BALANCE_SHEET_KEY_COLLISION.md`, `docs/audit/T196_PROGRESS.md`.

## 7. Tests and Ruff
- `tests/test_t196_balance_sheet_key_collision.py`: 11 passed (unit collision/dedupe/distinct-metric/distinct-period;
  end-to-end collision refusal + reason; annual preserved; normal 4-key behavior; no complete snapshot on collision;
  cash-A + debt-B → downstream `CROSS_ACCESSION_AMBIGUOUS`; `independent=False`; no new SOLVED).
- T195 + T193 + T191 + T188 + T185 + T183: 129 passed (with T196).
- Focused ingestion/qualification regression: 382 passed.
- Full suite: top-level **4073 passed / 21 skipped**; stress **183 passed / 1 skipped**; audit **1673 passed /
  3 skipped** → **5929 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## 8. False-SOLVED analysis
A producer key collision no longer silently discards evidence; the whole ingestion refuses (`RECONCILIATION_REFUSED`
+ `BALANCE_SHEET_FACT_KEY_COLLISION`), the balance-sheet set is empty, and the downstream snapshot cannot form a
complete single-accession set. No new SOLVED/QUALIFIED path; `res.qualified` is always `False`; caller-injected
ingestion remains `independent=False`. Synthetic fixtures do not prove a live SEC connection.

## 9. Remaining blockers
Production attestation/signing, amendment lineage/supersession, and live SEC authenticity remain outstanding. No
merge/PR/deploy/signing.

**No SOLVED. No QUALIFIED. Not production-ready.**
