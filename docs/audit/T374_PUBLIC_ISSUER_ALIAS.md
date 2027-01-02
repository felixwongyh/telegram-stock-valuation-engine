# T374 — Removal of the public provider claim-issuer alias (F-4.3)

Verdict: **FIXED.**
F-4 / H2 remain **OPEN**: an independent Role-B audit is still required.
M5 is **not** started. Production readiness remains **BLOCKED**.

## 1. What T373 found

`data/providers.py` imported the claim issuer at module scope:

```python
from data._provider_authority import open_claim      # public attribute of a public module
```

`__all__` did not list it, but `__all__` is not a boundary — explicit imports
reach any module attribute. So this worked, and it defeated T372 entirely:

```python
from data.providers import open_claim
open_claim(mutated_data, provider="forged")   # fresh production claim
finalize(mutated_data)                        # seals the forged values
```

The seal compared the data with the identity captured at *this* claim, so the
T371/T372 owner rule had nothing to catch: the attacker simply claimed again
after mutating. Reproduced on `046b9fe` against the frozen 20261123 snapshot —
`kind=provider`, `trusted_acquisition=True`, `SOLVED`, implied CAGR 1.46%.

## 2. The fix

The two provider sites import the issuer **inside the method that needs it**, so
no module attribute resolves to it — not `open_claim`, not `_open_claim`, not
anything else. A local import is the narrowest form that keeps issuance inside
trusted provider implementation code without leaving a name to reach for.

Rejected alternative: `from data._provider_authority import open_claim as
_open_claim` at module scope. It removes the *public* name but leaves an
invokable attribute one underscore away, which is the same class of defect T373
reported.

| Surface | Before | After |
|---|---|---|
| `from data.providers import open_claim` | works, mints a claim | `ImportError` |
| `data.providers.open_claim` | the issuer | absent |
| `data.providers._open_claim` / `_issue_claim` | n/a | absent |
| any attribute of `data.providers` that *is* the issuer | 1 | 0 (identity scan) |
| `data.open_claim`, `data.__all__` | absent | absent |
| provider instance attributes | none | none |
| `data.providers.__all__` | two providers | two providers |

## 3. Reproduction after the fix

Exact T373 sequence, same snapshot:

```
4. from data.providers import open_claim
   ImportError: cannot import name 'open_claim' from 'data.providers'
5. finalize: None
   production acquisition: False
6. status: DATA_AUTHENTICITY_UNVERIFIED
   trusted_acquisition: False
   implied_revenue_cagr: None
   rejected_implied_revenue_cagr: 0.0146   (diagnostic only, never emitted)
VERDICT: ATTACK REFUSED
```

Mutation check: re-adding the module-level alias makes **6** of the new tests
fail, including the attack test. The guard is not vacuous.

## 4. What this does not claim

`data/_provider_authority.py` remains importable by name: code with unrestricted
import rights in this interpreter can still call it. That is a *surface*
boundary, unchanged since T368 and stated in the module docstring. T374 closes
the ordinary, documented-looking route — a public attribute of a public module —
not a sandbox. No SEC-origin authentication or external trust anchor is implied.

## 5. Tests

`tests/test_t374_public_claim_issuer_alias.py` (19): public import denial, module
attribute and identity scans, package exports, provider instances, the T373
reproduction (with and without a pending claim), the genuine-provider positive
control (`SOLVED`, `trusted_acquisition=True`), T372 owner mutation, canonical
preparation, one-claim-one-seal, roundtrip adoption at the same fingerprint, and
copy-at-same-identity vs copy-after-mutation.
