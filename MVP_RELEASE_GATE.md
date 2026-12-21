# MVP_RELEASE_GATE — Reverse DCF Screening

**Rule:** a failed **critical** criterion must **prevent SOLVED**. False SOLVED is unacceptable;
prefer rejecting a stock over an unsupported valuation.

Status legend: [ ] not yet demonstrated · [x] demonstrated with evidence (link the evidence).

## Critical criteria (any failure ⇒ no SOLVED)

- [ ] **C1 — Real financial data provenance.** Revenue/FCF/operating-income/D&A/CapEx come from an
      authenticated SEC filing (CIK + accession + SHA256 + period), not synthetic/fallback/test data.
      Evidence: production run on a real ticker shows the filing accession + payload SHA256.
- [ ] **C2 — Currency consistency.** Market, statements, Evidence and model share one currency; a
      mismatch is a hard `CURRENCY_MISMATCH` refusal (no silent conversion).
- [ ] **C3 — Financial period correctness.** Annual facts are 10-K/20-F duration facts (≈300–400
      days), period-aligned; no TTM/YTD/quarterly mixups; fiscal-year boundaries respected.
- [ ] **C4 — Cash and debt reconciliation.** EV→equity bridge uses reconciled cash/debt (SEC), with
      missing debt/cash failing closed (no silent zero).
- [ ] **C5 — Diluted share-count reliability.** Diluted shares are authenticated (D1–D4) and
      reconciled to the statement; issued≠outstanding; basis (period-end / weighted basic / diluted)
      is explicit and consistent.
- [ ] **C6 — Reverse DCF calculation correctness.** Solver converges (residual ≤ 1e-4), EV→equity
      bridge correct, terminal-value suppression honored for negative base FCF; independent
      re-computation of the root matches.
- [ ] **C7 — Market data freshness.** Price/shares are point-in-time fresh at the valuation cutoff;
      stale/naive/missing timestamps refused.
- [ ] **C8 — Final qualification.** A positive SOLVED requires a signed, qualified evidence context;
      `UNAVAILABLE_NO_EVIDENCE` and any failed input ⇒ no SOLVED.
- [ ] **C9 — Dashboard revalidation.** The report revalidates the executed result/evidence; a hostile
      or unqualified result is display-only / refused, never shown as SOLVED.
- [ ] **C10 — End-to-end production execution.** A real ticker runs the full path (Ticker → Market →
      SEC ingestion → Normalization → Qualification → Reverse DCF → Final Qualification → Report)
      **without test-only signers/helpers**, and either yields a qualified SOLVED or an explicit
      refusal with a machine-readable reason.

## Non-critical (track, do not block SOLVED by themselves)

- [ ] N1 — D&A fallback disclosed (no silent 5%); material missing D&A ⇒ refuse.
- [ ] N2 — Operating-income metric identity reconciled to SEC (no pretax-as-operating-income).
- [ ] N3 — FCF derivation (`OCF − CapEx`) disclosed with component provenance.
- [ ] N4 — Unified combined-PIT gate applied across share + financial inputs.

## Release decision

- **MVP validation may begin** only when **C1–C10** are all `[x]` with linked evidence.
- A single failed critical criterion keeps the system at **NOT READY** and **blocks SOLVED**.
- Passing unit tests alone does **not** satisfy this gate.
