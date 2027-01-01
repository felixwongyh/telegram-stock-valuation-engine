"""T343/T345 H-2 guard: every production SEC acquisition path is accounted for.

Scope (corrected by T350/T351 — this is a **static** check, not a runtime
network control):

* **AST-detected patterns** — direct ``httpx``/``requests``/``urllib``/
  ``urllib3`` calls, imported aliases, and indirect ``client.get``/``session.get``
  acquisition in files that declare an SEC URL. Reviewed non-SEC/test-seam
  exceptions must carry an explicit ``sec-guard-allow:`` entry in
  :mod:`tests.sec_guard_allowlist`; SEC acquisition modules must use the bounded
  controlled transport.
* **Runtime-enforced SEC restrictions** — ``_validated_external_url`` (external
  wrapper: scheme, userinfo, SEC host and lookalikes, forbidden headers,
  per-hop redirect re-validation) and ``_transport_denial`` /
  ``_require_production_authorization`` (authorized-transport requirement).
* **Outside AST detection** (documented limits, locked by
  ``tests/test_t351_transport_authorization.py``): ``getattr(httpx, "get")``,
  attribute receivers such as ``self._http.get``, short/renamed receivers,
  ``from urllib import request`` + ``request.urlopen``, ``aiohttp``, and hosts
  composed at runtime. Arbitrary code inside the process can always import an
  HTTP library directly; only the runtime URL/transport checks constrain it.
"""
from __future__ import annotations

import ast
from pathlib import Path

from tests.sec_guard_allowlist import ALLOWLIST

ROOT = Path(__file__).resolve().parent.parent
PRODUCTION_DIRS = (
    "data", "analysis", "models", "reporting", "telegram_bot",
    "forecasts", "valuation", "simulation", "classification",
)
# The one module allowed to construct the shared HTTP transports directly.
ALLOWED = {ROOT / "data" / "sec_edgar_client.py"}
FORBIDDEN_ATTRS = {
    "Client", "AsyncClient", "Session", "get", "post", "put", "patch",
    "delete", "head", "options", "stream", "request", "urlopen",
}
MODULE_NAMES = {"httpx", "requests", "urllib3", "urllib.request"}
INDIRECT_RECEIVERS = {"client", "session", "http_client", "transport"}
ALLOW_MARKER = "sec-guard-allow:"


def _import_aliases(tree: ast.AST) -> tuple[dict[str, str], set[str]]:
    module_aliases: dict[str, str] = {}
    client_aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in MODULE_NAMES:
                    module_aliases[alias.asname or alias.name] = alias.name
                if alias.name == "urllib.request":
                    module_aliases[alias.asname or "urllib.request"] = "urllib.request"
        elif isinstance(node, ast.ImportFrom):
            if node.module in MODULE_NAMES:
                for alias in node.names:
                    if alias.name in FORBIDDEN_ATTRS:
                        client_aliases.add(alias.asname or alias.name)
            if node.module == "urllib.request":
                for alias in node.names:
                    if alias.name == "urlopen":
                        client_aliases.add(alias.asname or "urlopen")
    return module_aliases, client_aliases


def _reviewed(path: Path, pattern: str) -> bool:
    """T347: reviewed exceptions come from the explicit allowlist, not a comment."""
    try:
        rel = str(path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return False
    return any(e.path == rel and e.call == pattern for e in ALLOWLIST)


def _offending_calls(path: Path) -> list[tuple[int, str]]:
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=str(path))
    lines = text.splitlines()
    module_aliases, client_aliases = _import_aliases(tree)
    has_sec_url = "sec.gov" in text
    out: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        pattern: str | None = None
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            receiver = func.value.id
            attr = func.attr
            if receiver in module_aliases and attr in FORBIDDEN_ATTRS:
                pattern = f"{receiver}.{attr}"
            elif has_sec_url and receiver in INDIRECT_RECEIVERS and attr in FORBIDDEN_ATTRS:
                pattern = f"{receiver}.{attr}"
        elif isinstance(func, ast.Name) and func.id in client_aliases:
            pattern = func.id
        if pattern and not _reviewed(path, pattern):
            out.append((node.lineno, pattern))
    return out


def test_no_production_module_constructs_direct_http_client():
    offenders: list[str] = []
    for dirname in PRODUCTION_DIRS:
        directory = ROOT / dirname
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*.py")):
            if "__pycache__" in path.parts or path in ALLOWED:
                continue
            for line, pattern in _offending_calls(path):
                offenders.append(f"{path.relative_to(ROOT)}:{line}: {pattern}")
    assert offenders == [], "uncontrolled production HTTP transport:\n" + "\n".join(offenders)


def test_indirect_sec_session_is_detected(tmp_path):
    sample = tmp_path / "sample.py"
    sample.write_text(
        'URL = "https://data.sec.gov/submissions/CIK0000320193.json"\n'
        "def f(session):\n"
        "    return session.get(URL)\n",
        encoding="utf-8",
    )
    assert _offending_calls(sample) == [(3, "session.get")]


def test_five_sec_modules_use_the_controlled_client():
    expected = {
        "data/filing_share_extractor.py",
        "data/industry_resolver.py",
        "data/share_count_engine.py",
        "data/filing_evidence.py",
        "data/sec_segment_xbrl.py",
    }
    for name in expected:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "httpx" not in text, f"{name} still mentions httpx"
        assert (
            "fetch_sec_bounded" in text
            or "build_production_sec_client" in text
            or "build_external_http_client" in text
        ), f"{name} has no controlled transport path"


def test_shadow_snapshot_is_nonproduction_and_refuses_sec():
    # The benchmark-only shadow snapshot is not imported by any production
    # package, and its SEC URLs are refused rather than silently fetched.
    offenders: list[str] = []
    for dirname in PRODUCTION_DIRS:
        directory = ROOT / dirname
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*.py")):
            if path.name == "shadow_snapshot.py":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if "data.shadow_snapshot" in text or "from data import shadow_snapshot" in text:
                offenders.append(str(path.relative_to(ROOT)))
    assert offenders == [], f"shadow_snapshot must remain non-production: {offenders}"

    from data.shadow_snapshot import fetch_artifact

    class _TripwireSession:
        def get(self, *_args, **_kwargs):
            raise AssertionError("SEC URL must never reach the shadow session")

    assert fetch_artifact(
        _TripwireSession(), "sec_company_tickers",
        "https://www.sec.gov/files/company_tickers.json",
    ) is None
