# T35 — Reverse DCF Valuation Quality Remediation

## Scope

Close the T34 P0 findings: a valid M1–M4 evidence context could be paired with
mutated annual statements, market inputs, or a copied result and still produce
`SOLVED`.

## Changes

### 1. Annual and market data are inside the bound identity

`analysis/valuation_input_identity.py` already hashed TTM, annual/quarterly
statements, balance sheets, cash-flow statements, market data and reconciliation
state. T35 removes ingestion clocks (`source_timestamp`, `raw_source_timestamp`)
from that identity so two identical snapshots hash identically.

`analysis/evidence_context_builder.py` now:

- compares `context.valuation_input_digest` with the digest of the **complete**
  `FinancialData` snapshot (market + TTM + annual + quarterly + balance/cashflow);
- explicitly validates annual history: at least two periods, required fields,
  positive revenue, duplicate periods, >400-day gaps, mixed currencies,
  `OCF + capex == FCF`, and annual/TTM share consistency;
- explicitly validates market inputs: finite positive price, finite beta/Rf,
  finite debt/cash/net-debt/market cap, `net_debt == total_debt - cash`,
  `market_cap == price × TTM shares` (10% tolerance), and no future
  `price_timestamp` / `as_of` beyond the valuation cutoff.

Any mismatch returns `REJECTED`; `ReverseDCFModel._qualification_gate` maps
value-binding and quality failures to `DATA_QUALITY_ERROR`, never `SOLVED`.

### 2. Snapshot path fails closed

The `qualified_snapshot` branch now:

- passes `data.cik` and the snapshot cutoff into `validate_snapshot_values`;
- returns `DATA_QUALITY_ERROR` (with `fcf_source="snapshot_unqualified"` and
  reasons) instead of an uncontrolled `AttributeError`;
- validates that required snapshot facts carry M3 mapping authorization, identity
  binding, taxonomy, namespace, concept, source hash, accession, CIK and
  availability evidence.

### 3. Authority is bound to the live execution

`analysis/final_qualification.py` now registers run provenance in a private
registry. `_begin_result_execution` and `_new_execution_record` accept only the
exact registered capability for that result object. A copied, deserialized or
fabricated result cannot obtain a record even if it carries a copied or
hand-assigned `_execution_provenance` attribute. Provenance is consumed exactly
once when the run lease ends.

`ValuationResult.__getstate__` already strips `_final_qualification`,
`_qualification_authority`, `_qualification_context`, `_qualified_snapshot`,
`_qualification_evidence`, `_qualification_cutoff`, `_execution_lease_token`
and `_execution_provenance`, and demotes serialized `final_status` to
`UNQUALIFIED`.

### 4. Existing authority tests updated

T23/T25/T27/T29/T31 helpers now build the evidence context against the same
data snapshot that the model consumes (`t18._context(data=data)`). The T31
repeated-execution test asserts that a second lease is refused. The T29
partial-gate test asserts that no execution record can be minted after the run
has finalized.

## Verification

- Full suite: `4488 passed, 26 skipped` (final run after all edits; see terminal
  log).
- T35 adversarial matrix: annual statement fields, annual period/currency,
  duplicate periods, FCF reconciliation, missing required fields, annual/TTM
  share inconsistency, market fields, future timestamps, deep copy, forged
  provenance, serialized result, changed price, forged snapshot, context
  provenance mutation.
- 50-ticker benchmark with frozen cache: SOLVED remains exactly the previous
  20 names; no new SOLVED, no lost SOLVED, no status changes.

## Residual risk

- The benchmark run uses the frozen local snapshot; it does not prove live
  vendor freshness.
- The positive-control context uses the test-support attestation signer because
  production has no signing key. The validation path itself is production code.
- Annual history is required to be internally continuous; a provider that omits
  `change_in_nwc` or reports a positive capex convention is rejected rather than
  repaired. That is intentional fail-closed behavior.
