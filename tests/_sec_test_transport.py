"""T351: explicit test authorization for SEC transport doubles.

T350-F2 showed that ``UVE_SEC_TEST_TRANSPORT`` / ``PYTEST_CURRENT_TEST`` used to
short-circuit transport authorization, so any injected client could perform SEC
acquisition whenever those variables were present. That escape is gone: a test
that wants a socket double must now *say so in code* by calling
``authorize_test_transport``.

``authorize_test_transport`` only satisfies ``fetch_raw_bounded``; it never
satisfies ``fetch_sec_bounded`` or ``_require_production_authorization``, so a
test double can never be mistaken for production authority.
"""
from __future__ import annotations

from typing import Any


def authorize_test_client(client: Any, *, allow_subclass: bool = False) -> Any:
    """Mark ``client`` as an explicit test transport and return it."""
    from data.sec_edgar_client import authorize_test_transport

    authorize_test_transport(client, allow_subclass=allow_subclass)
    return client


def sec_test_client(**kwargs: Any) -> Any:
    """Construct a ``SecEdgarClient`` and explicitly authorize it for tests."""
    from data.sec_edgar_client import SecEdgarClient

    return authorize_test_client(SecEdgarClient(**kwargs))
