"""Provider-side acquisition issuance (T368 / T367-1).

Private to the ``data`` package. ``data.providers`` is its only importer: the two
sites that open an acquisition claim (a live fetch, and a cache read that
re-acquired data this process had already sealed) live there.

Import it *inside* the method that needs it (T374). A module-level import in
``data.providers`` - ``from data._provider_authority import open_claim`` - is an
ordinary public attribute of a public module, so ``from data.providers import
open_claim`` minted a fresh production claim for any object, including data the
caller had already rewritten (T373). Keeping the import function-local leaves no
module attribute to reach for, under any name.

Why this is a separate module
-----------------------------
Before T368 the capability token and ``claim()`` were attributes of
``data.acquisition``, so ``from data.acquisition import PROVIDER_CAPABILITY,
claim`` - an ordinary import of the public module - was enough to mint
production authority for any object. It is no longer: ``data.acquisition`` exports
no capability and no claim function, and ``import data.acquisition as a`` has no
``a.claim`` / ``a.PROVIDER_CAPABILITY`` to reach for.

Threat boundary - stated honestly
---------------------------------
This is a *surface* boundary, not a sandbox. Code with unrestricted import rights
inside this interpreter can still ``import data._provider_authority`` and claim
data it invented; no pure-Python mechanism can tell library code from an attacker
in the same process. Two things are nevertheless true and are what the boundary
buys:

* an application caller using the documented API cannot manufacture provider
  authority - there is no public function that produces it, and the request has
  to import a module whose name says "private";
* every production claim therefore originates at one of the two auditable sites
  in ``data.providers``, and a record minted elsewhere is visible in review as
  the private import it is.

The cryptographic half of the boundary is in ``data.acquisition``: the record is
MAC'd with a process-local key and bound to the exact data and qualification
facts it was sealed to, so copying, decoding, relabelling or mutating data never
transfers authority.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

_MINT = object()


class _ProviderCapability:
    """Opaque proof that the holder is the provider seam. Not constructible."""

    __slots__ = ()

    def __init__(self, token: Any = None) -> None:
        if token is not _MINT:
            raise TypeError(
                "the provider capability is issued by data._provider_authority; "
                "it cannot be constructed"
            )


_CAPABILITY = _ProviderCapability(_MINT)


def is_issuer(capability: Any) -> bool:
    """True only for this module's own capability instance.

    ``data.acquisition._issue_pending`` calls this at the moment a claim is
    created. It is the check that makes issuance a property of *who is asking*
    rather than of *which function was called* (T370 / F-4.1).
    """
    return capability is _CAPABILITY


def open_claim(
    data: Any, *, provider: str, detail: str = ""
) -> Any:
    """Open a pending production acquisition claim for ``data``.

    The provider seam calls this the moment it hands a record over. The claim is
    pending: it carries no fingerprint until ``acquisition.finalize`` (or the
    first ``acquisition.acquisition_of``) seals it to the data - and, since
    T368, to the qualification facts the final gate re-derives.
    """
    from data.acquisition import _issue_pending

    return _issue_pending(
        data, provider=provider, detail=detail, capability=_CAPABILITY
    )


def open_claim_with_facts(
    data: Any,
    *,
    provider: str,
    detail: str = "",
    facts: Optional[Dict[str, Any]] = None,
) -> Any:
    """Open a claim and seal it immediately against ``facts`` (fixture seam).

    Used where a record has to be minted for data that cannot carry a live
    projection (serialized evidence fixtures). Production never needs it: a live
    provider seals through the normal preparation path.
    """
    from data.acquisition import _issue_pending, finalize

    record = _issue_pending(
        data, provider=provider, detail=detail, capability=_CAPABILITY
    )
    if record is None:
        return None
    return finalize(data, facts=facts)


__all__: list[str] = []
