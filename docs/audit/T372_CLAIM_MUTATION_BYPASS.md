# T372 — Remediation of the T371 claim-mutation bypass

Verdict: **FIXED.**
F-4 is **not** formally CLOSED: an independent Role-B audit (T332) is still
required. M5 is **not** started. Production readiness remains **BLOCKED**.

## 1. What T371 found

`finalize()` exempted the object the claim was issued to from the
claimed-identity comparison:

```python
if owner == id(data):          # the provider's own object: no check at all
    ...
else:
    if data_identity(data) != claimed_identity:
        _drop(data); return None
```

The exemption existed because the provider legitimately mutates its own object
between the claim and the seal (T366: "claim as late as possible, seal at the
end of preparation"). It also meant that a caller holding the *pending* object
could rewrite the financial data after the claim and still receive a valid
provider MAC: the seal never re-checked the owner, and every downstream gate
verifies the MAC, not the values. That is a production false-SOLVED path.

## 2. What T372 changed (`data/acquisition.py`)

One rule for the owner and for a copy. Between claim and seal the data may be:

1. exactly what the provider handed over, or
2. exactly the canonical preparation of it — `normalize_all` then `validate`,
   run on a deep copy of the provider's snapshot that the caller cannot supply.

Nothing else. The claim now records `(owner, ticket, identity_at_claim,
snapshot_at_claim)`; the snapshot is a private deep copy taken at issuance, and
the accepted second form is *re-derived* from it, so a caller cannot steer the
result.

Two supporting corrections were needed to make that rule expressible:

* **Derivation clock.** `generated_at` is the wall clock of a derivation, not a
  value a valuation reads. It stays in the record's identity (moving it would
  move every declared-snapshot decision), but the *seal comparison* masks it
  (`data_identity(..., bind_clock=False)` / `_CLOCK_FIELDS`). Without this, a
  legitimate record sealed or failed depending on whether the clock ticked
  between the provider's preparation and the re-derivation.
* **Re-entrancy.** The preparation runs the application's own pipeline, which
  may itself read the acquisition. The guard is per-thread
  (`threading.local`), because providers are awaited on worker threads and a
  process-wide flag would make one thread's preparation look like recursion in
  another.

The authorization boundary itself is unchanged: the MAC still binds the fiscal
proof digest and every identity/source field; the ticket is still one-shot;
`_issue_pending` is still private to the capability holder (T370); a copy still
cannot spend the original's ticket (T364).

## 3. Test-seam repairs (no production behaviour change)

Three fixture families set provider-supplied fields (`price_timestamp`,
`market.total_debt`, `leases_in_debt`) *after* the claim. Under the new rule
that is a mutation and the seal is refused — correctly, since those values are
data the provider must vouch for. The fixtures now either stamp the value before
claiming (`t18._model_data`) or re-issue the claim after the surgery
(`tests/_production_shape.restamp`, `t25._live`, `t18._built_t243`).

`tests/test_t25_trusted_qualification.py::test_unqualified_implied_values_are_labelled_diagnostic`
now runs at the snapshot's own cutoff: with the default (`now`) the frozen 2024
quote is stale and the price-basis gate pre-empts the qualification path, so the
test would have measured the wrong branch.

## 4. Evidence

| Control | Result |
|---|---|
| attack: mutate owner claim after issuance | not sealed, authority `unknown`, model `DATA_AUTHENTICITY_UNVERIFIED`, implied CAGR `None` |
| legitimate provider preparation | seals (unchanged) |
| `data_identity` stable across `generated_at` | yes (clock-masked comparison) |
| 50-ticker frozen benchmark | **identical** to `9c70736` — `DATA_ERROR 11 / MODEL_NOT_APPLICABLE 9 / NO_SOLUTION_MATHEMATICAL 9 / UNQUALIFIED 15 / SOLVED_OUTSIDE_ECONOMIC_BAND 6` |
| full suite | `7659 passed, 30 skipped` |

Remaining limitation: a caller that re-issues a *fresh* claim after mutating the
data is still outside this boundary — that is T370's issuance surface, not the
seal's. In-process code that can call the private issuer is trusted by
construction; the MAC proves *which data a provider vouched for*, not *that the
process is uncompromised*.
