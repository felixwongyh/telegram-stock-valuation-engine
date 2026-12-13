"""C-F2 — test-side environment pinning must be scoped and restored.

``tests/test_history_concurrency_stability.py`` used to freeze the cache with a
module-level fixture that wrote straight into ``os.environ``::

    @pytest.fixture(scope="module")
    def frozen(module_missing_guard=None):
        os.environ.setdefault("UVE_FREEZE_CACHE", "1")

That had two failure modes, both reproduced below:

* **Leak** — with the variable initially absent, ``UVE_FREEZE_CACHE`` stayed set
  for the rest of the process. Any later module that needs the *default* state
  then behaved differently depending on collection order.
* **Silent no-op** — ``setdefault`` does nothing when the variable is already
  present, so an inherited ``UVE_FREEZE_CACHE=0`` left the "frozen" suite
  running unfrozen. The fixture reported success while measuring live data.

The fix routes the fixture through the project's existing
``tests._snapshot_support.snapshot_pinned()`` context manager, which uses
pytest's ``MonkeyPatch`` and restores on exit. These tests pin that behaviour so
a future edit cannot quietly reintroduce a bare ``os.environ`` write.

The fixtures are driven through their generator protocol (``__wrapped__``)
rather than by requesting them, because the contract under test is exactly what
happens at setup and teardown; a normal fixture request would hide teardown.
"""
from __future__ import annotations

import os

import pytest

from tests._snapshot_support import SNAPSHOT_ID, snapshot_pinned
from tests.test_history_concurrency_stability import frozen as frozen_fixture

ENV = "UVE_FREEZE_CACHE"


def _run_fixture_to_completion(fixture) -> tuple[object, object]:
    """Drive a module-scoped fixture generator, returning (yielded, teardown)."""
    gen = fixture.__wrapped__()
    yielded = next(gen)
    try:
        next(gen)
    except StopIteration:
        pass
    return yielded, gen


@pytest.fixture(autouse=True)
def _restore_env():
    """Leave the caller's environment exactly as it was found."""
    saved = dict(os.environ)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


# --------------------------------------------------------------- the fixture

def test_absent_variable_is_absent_again_after_teardown() -> None:
    os.environ.pop(ENV, None)
    _run_fixture_to_completion(frozen_fixture)
    assert ENV not in os.environ, (
        f"{ENV} leaked as {os.environ.get(ENV)!r}; an originally absent "
        "variable must return to absent"
    )


def test_present_variable_restores_its_exact_value() -> None:
    os.environ[ENV] = "0"
    _run_fixture_to_completion(frozen_fixture)
    assert os.environ[ENV] == "0", (
        f"{ENV} restored to {os.environ.get(ENV)!r}, expected '0'"
    )


@pytest.mark.parametrize("original", ["0", "false", "off", ""])
def test_fixture_freezes_even_when_variable_already_present(original: str) -> None:
    """``setdefault`` would leave these untouched and measure live data."""
    os.environ[ENV] = original
    gen = frozen_fixture.__wrapped__()
    next(gen)
    try:
        assert os.environ[ENV] == "1", (
            f"fixture did not freeze with {ENV}={original!r}; "
            f"observed {os.environ.get(ENV)!r}"
        )
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def test_teardown_restores_when_the_test_body_raises() -> None:
    """pytest throws the test's exception into the fixture at its yield point.

    ``snapshot_pinned`` is a context manager, so the ``with`` block's exit still
    runs ``MonkeyPatch.undo()`` on that path. Drive the generator the same way
    pytest does rather than closing it normally.
    """
    os.environ[ENV] = "0"
    gen = frozen_fixture.__wrapped__()
    next(gen)
    assert os.environ[ENV] == "1"
    with pytest.raises(RuntimeError, match="test body failed"):
        gen.throw(RuntimeError("test body failed"))
    assert os.environ[ENV] == "0", (
        f"{ENV} was not restored after an exception at the yield point: "
        f"{os.environ.get(ENV)!r}"
    )


def test_repeated_setup_teardown_does_not_accumulate_state() -> None:
    os.environ.pop(ENV, None)
    for _ in range(5):
        _run_fixture_to_completion(frozen_fixture)
        assert ENV not in os.environ
    os.environ[ENV] = "0"
    for _ in range(5):
        _run_fixture_to_completion(frozen_fixture)
        assert os.environ[ENV] == "0"


def test_nested_pins_restore_to_the_outer_value() -> None:
    # Some frozen-snapshot suites pin the process environment for their module
    # via setdefault. Start this isolation check from a known clean state and
    # restore whatever was there so the check does not depend on test order.
    prior_snapshot = os.environ.pop("UVE_SNAPSHOT_ID", None)
    os.environ[ENV] = "0"
    try:
        with snapshot_pinned():
            assert os.environ[ENV] == "1"
            assert os.environ["UVE_SNAPSHOT_ID"] == SNAPSHOT_ID
            with snapshot_pinned():
                assert os.environ[ENV] == "1"
            assert os.environ[ENV] == "1", "inner teardown must not undo the outer pin"
        assert os.environ[ENV] == "0"
        assert "UVE_SNAPSHOT_ID" not in os.environ
    finally:
        if prior_snapshot is not None:
            os.environ["UVE_SNAPSHOT_ID"] = prior_snapshot


# ------------------------------------------------------- the leak detector

def test_downstream_default_state_test_is_order_independent() -> None:
    """The failure the leak produced: a later module sees a polluted default."""
    os.environ.pop(ENV, None)
    _run_fixture_to_completion(frozen_fixture)
    assert os.environ.get(ENV) is None, (
        "a downstream test asserting the default environment would fail "
        f"here: {ENV}={os.environ.get(ENV)!r}"
    )


def test_no_test_module_writes_env_at_import_time() -> None:
    """Guard the whole ``tests/`` tree, not just the one module that regressed.

    A bare module-level ``os.environ[...]`` assignment cannot be undone and
    pollutes every module collected afterwards.
    """
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parent
    offenders = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            targets = []
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
                targets = [node.target]
            for target in targets:
                dumped = ast.dump(target)
                if "environ" in dumped and "Subscript" in dumped:
                    offenders.append(f"{path.name}:{node.lineno}")
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                dumped = ast.dump(node.value)
                if "environ" in dumped:
                    offenders.append(f"{path.name}:{node.lineno}")
    assert not offenders, (
        "module-level os.environ mutation is process-global and cannot be "
        f"undone; use snapshot_pinned() instead: {offenders}"
    )
