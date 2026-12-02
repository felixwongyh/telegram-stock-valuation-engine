"""TEST-ONLY support for results that need trusted standing.

Production obtains a trusted identity only from a model run
(:func:`models.base._stamp_identity`) and, with it, owner-bound authorization
(:func:`models.base._authorize_result`). A test that needs a result with formal
standing must therefore go through the same issuance path rather than rely on
the constructor — that reliance is exactly the T12.1.4R vulnerability.

:func:`stamped` performs that issuance for a *registered* model name and
deliberately issues nothing for an unregistered label (``"Bull"``, ``"ADR"``,
``"TotallyMadeUp"``). Such a result stays untrusted, which is the fail-closed
behaviour the remediation requires; tests that want the old "arbitrary bucket is
formal" behaviour must be changed, because that behaviour was the defect.

**Call ordering matters.** ``stamped`` authorizes at the end, committing the
payload as it exists at that moment. A test that mutates the result *after*
``stamped`` has finalized it will (correctly) be refused by ``__setattr__`` or
lose standing via the fingerprint. Mutate the ``breakdown``/``comparability``
dict *before* passing them in, or pass final values as kwargs.
"""
from __future__ import annotations

from typing import Any

from models.base import (
    ModelIdentity,
    ValuationResult,
    _authorize_result,
    _stamp_identity,
)
from config import ModelName


def stamped(model_name: str, **kwargs: Any) -> ValuationResult:
    """Build a ``ValuationResult`` attributed as if produced by a real model."""
    result = ValuationResult(model_name=model_name, **kwargs)
    identity = ModelIdentity.derive(model_name)
    if identity.known:
        issued = ModelIdentity.from_model_class(
            next(m for m in ModelName if m.value == identity.canonical)
        )
        _stamp_identity(result, issued)
        _authorize_result(result)
    return result
