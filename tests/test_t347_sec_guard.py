"""T347 / H2-C4: repository-wide SEC and HTTP transport enforcement.

The AST scan is **supplementary evidence**, not the security boundary (the
boundary is :func:`data.sec_edgar_client.fetch_sec_bounded` and the external
wrapper). This guard exists to keep the *shape* of the codebase from drifting
back into uncontrolled acquisition.

It detects:

* direct ``httpx`` / ``requests`` / ``urllib`` / ``urllib.request`` / ``urllib3``
  calls, including module aliases and ``from … import … as …`` aliases;
* transport methods on any value bound to a transport (``client`` / ``session``
  / ``transport`` parameters, ``build_*_client()`` results, ``self._client``):
  ``get/post/put/patch/delete/head/options/request/send/stream`` plus
  ``fetch_raw`` / ``fetch_raw_bounded`` / ``urlopen`` / ``urlretrieve``;
* SEC URLs forwarded from an upstream constant into a local generic helper that
  itself performs a transport call (the "SEC URL through a generic helper"
  pattern), regardless of whether that helper names ``sec.gov``;
* construction of ``Client`` / ``AsyncClient`` / ``Session`` / ``PoolManager`` /
  HTTP connection objects.

Reviewed exceptions live in :mod:`tests.sec_guard_allowlist` (file, exact call,
reason, owner, test-only flag, regression test). A free-form
``sec-guard-allow:`` comment is **not** an authorization and does not suppress a
finding.
"""
from __future__ import annotations

import ast
from pathlib import Path

from tests.sec_guard_allowlist import ALLOWLIST, AllowEntry

ROOT = Path(__file__).resolve().parent.parent
PRODUCTION_DIRS = (
    "data", "analysis", "models", "reporting", "telegram_bot",
    "forecasts", "valuation", "simulation", "classification",
)
#: The one module allowed to construct HTTP transports.
TRANSPORT_MODULE = ROOT / "data" / "sec_edgar_client.py"

NETWORK_MODULES = {
    "httpx", "requests", "urllib", "urllib.request", "urllib3",
    "aiohttp", "aiohttp.client",
}
TRANSPORT_ATTRS = {
    "get", "post", "put", "patch", "delete", "head", "options", "request",
    "send", "send_stream", "stream", "fetch_raw", "fetch_raw_bounded",
    "fetch_companyfacts", "fetch_submissions",
    "urlopen", "urlretrieve", "open_url",
}
TRANSPORT_CTORS = {
    "Client", "AsyncClient", "Session", "ClientSession", "PoolManager",
    "HTTPConnection", "HTTPSConnection", "TCPConnector",
}
TRANSPORT_PARAM_NAMES = {
    "client", "session", "http", "http_client", "http_session", "sec",
    "sec_client", "transport", "conn", "connection",
}
CLIENT_BUILDERS = {"build_external_http_client", "build_production_sec_client"}
#: Calls that may legitimately receive an SEC URL.
SEC_SAFE_CALLEES = {
    "fetch_sec_bounded", "build_production_sec_client", "fetch_and_store",
    "_url_identifies", "_normalize_cik", "_cik_int", "_SEC_ARCHIVE_FILE",
}
#: Constructors/entry points that historically accepted an untyped SEC client.
#: Passing ``client=`` to these is a caller-to-callee forwarding path even when
#: the file contains no literal ``sec.gov`` string.
CLIENT_FORWARDING_CALLEES = {
    "FilingBusinessExtractor", "FilingArtifactStore", "FilingShareExtractor",
    "SecSegmentXbrlResolver", "resolve_segments",
}


def _is_sec_text(value: str) -> bool:
    return "sec.gov" in value.lower()


def _module_alias_map(tree: ast.AST) -> tuple[dict[str, str], set[str]]:
    """Map local alias -> network module, and collect imported transport names."""
    modules: dict[str, str] = {}
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name
                if root in NETWORK_MODULES or root.split(".")[0] in NETWORK_MODULES:
                    modules[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            base = node.module
            if base in NETWORK_MODULES or base.split(".")[0] in NETWORK_MODULES:
                for alias in node.names:
                    local = alias.asname or alias.name
                    modules[local] = f"{base}.{alias.name}"
                    if alias.name in TRANSPORT_ATTRS or alias.name in TRANSPORT_CTORS:
                        names.add(local)
    return modules, names


def _transport_vars(tree: ast.AST) -> set[str]:
    """Names bound to a transport: parameters, builder results, self._client."""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.arg in TRANSPORT_PARAM_NAMES:
            out.add(node.arg)
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            func = node.value.func
            name = func.id if isinstance(func, ast.Name) else (
                func.attr if isinstance(func, ast.Attribute) else ""
            )
            if name in CLIENT_BUILDERS or name in TRANSPORT_MODULES_CTORS:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        out.add(target.id)
            # T356: a method name obtained dynamically is still a transport
            # handle. ``bounded = getattr(client, "fetch_raw_bounded")`` must
            # not evade the scanner.
            if name == "getattr" and len(node.value.args) >= 2:
                attr = node.value.args[1]
                if isinstance(attr, ast.Constant) and attr.value in TRANSPORT_ATTRS:
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            out.add(target.id)
        elif isinstance(node, ast.Attribute) and node.attr in {
            "_client", "_session", "_http", "_transport",
        }:
            out.add(node.attr)
    return out


TRANSPORT_MODULES_CTORS = TRANSPORT_CTORS


def _string_constants(tree: ast.AST) -> dict[str, str]:
    """Module constants whose value is a literal string (name -> value)."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            if isinstance(node.value.value, str):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        out[target.id] = node.value.value
    return out


def _passes_sec_url(node: ast.Call, constants: dict[str, str]) -> bool:
    """True when the call receives an SEC URL literal or SEC-URL constant."""
    for position, arg in enumerate(node.args):
        if position > 2:
            break
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            if _is_sec_text(arg.value):
                return True
        elif isinstance(arg, ast.Name):
            value = constants.get(arg.id)
            if value and _is_sec_text(value):
                return True
    for keyword in node.keywords:
        value = keyword.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            if _is_sec_text(value.value):
                return True
        elif isinstance(value, ast.Name):
            constant = constants.get(value.id)
            if constant and _is_sec_text(constant):
                return True
    return False


def _func_has_transport_call(node: ast.AST, transport_names: set[str]) -> bool:
    for inner in ast.walk(node):
        if isinstance(inner, ast.Call):
            func = inner.func
            if isinstance(func, ast.Attribute) and func.attr in TRANSPORT_ATTRS:
                return True
            if isinstance(func, ast.Name) and func.id in transport_names:
                return True
    return False


def _dynamic_transport_handles(tree: ast.AST) -> dict[str, str]:
    """Local names assigned from ``getattr(obj, "<transport-method>")``."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if isinstance(node.value, ast.Call):
            call = node.value
            func = call.func
            if not isinstance(func, ast.Name) or func.id != "getattr":
                continue
            if len(call.args) < 2:
                continue
            attr = call.args[1]
            if not isinstance(attr, ast.Constant) or attr.value not in TRANSPORT_ATTRS:
                continue
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out[target.id] = str(attr.value)
    # Transitive aliases (``n = m``) are still the same dynamic transport.
    changed = True
    while changed:
        changed = False
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Assign) and isinstance(node.value, ast.Name)):
                continue
            source = out.get(node.value.id)
            if source is None:
                continue
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id not in out:
                    out[target.id] = source
                    changed = True
    return out


def scan_source(text: str, *, filename: str = "<sample>") -> list[tuple[int, str]]:
    """Return ``(lineno, pattern)`` for every uncontrolled transport call."""
    tree = ast.parse(text, filename=filename)
    modules, imported_names = _module_alias_map(tree)
    transport_vars = _transport_vars(tree)
    dynamic_handles = _dynamic_transport_handles(tree)
    constants = _string_constants(tree)
    local_funcs = {
        n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    sec_local_helpers = {
        name for name, node in local_funcs.items()
        if _func_has_transport_call(node, imported_names)
    }
    findings: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        pattern = None
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            receiver = func.value.id
            if receiver in modules and func.attr in TRANSPORT_ATTRS | TRANSPORT_CTORS:
                pattern = f"{receiver}.{func.attr}"
            elif (receiver in transport_vars or receiver in modules) and func.attr in (
                TRANSPORT_ATTRS | TRANSPORT_CTORS
            ):
                pattern = f"{receiver}.{func.attr}"
        elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Attribute):
            # self._client.get(...) / self.http.request(...)
            if func.attr in TRANSPORT_ATTRS and func.value.attr in {
                "_client", "_session", "_http", "_transport",
            }:
                pattern = f"self.{func.value.attr}.{func.attr}"
            elif func.value.attr in modules and func.attr in TRANSPORT_ATTRS:
                pattern = f"{func.value.attr}.{func.attr}"
        elif isinstance(func, ast.Name):
            if func.id in dynamic_handles:
                pattern = f"{func.id}(<dynamic-{dynamic_handles[func.id]}>)"
            elif func.id in imported_names:
                pattern = func.id
            elif (
                func.id in CLIENT_FORWARDING_CALLEES
                and any(keyword.arg == "client" for keyword in node.keywords)
            ):
                pattern = f"{func.id}(<client>)"
            elif (
                func.id in sec_local_helpers
                and func.id not in SEC_SAFE_CALLEES
                and _passes_sec_url(node, constants)
            ):
                # SEC URL handed to a generic local helper that does transport.
                pattern = f"{func.id}(<sec-url>)"
        elif isinstance(func, ast.Call):
            # getattr(client, "fetch_raw_bounded")(url)
            inner = func
            inner_func = inner.func
            if (
                isinstance(inner_func, ast.Name)
                and inner_func.id == "getattr"
                and len(inner.args) >= 2
                and isinstance(inner.args[1], ast.Constant)
                and inner.args[1].value in TRANSPORT_ATTRS
            ):
                pattern = f"getattr(<dynamic-{inner.args[1].value}>)"
        if pattern is None:
            continue
        findings.append((node.lineno, pattern))
    return sorted(findings)


def _allowlist_for(path: Path) -> list[AllowEntry]:
    rel = str(path.relative_to(ROOT)).replace("\\", "/")
    return [entry for entry in ALLOWLIST if entry.path == rel]


def _unreviewed(path: Path, findings: list[tuple[int, str]]) -> list[str]:
    entries = _allowlist_for(path)
    out: list[str] = []
    for line, pattern in findings:
        if any(entry.call == pattern and entry.line == line for entry in entries):
            continue
        out.append(f"{path.relative_to(ROOT)}:{line}: {pattern}")
    return out


def test_no_unreviewed_transport_call_in_production():
    offenders: list[str] = []
    for dirname in PRODUCTION_DIRS:
        directory = ROOT / dirname
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*.py")):
            if "__pycache__" in path.parts or path == TRANSPORT_MODULE:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            offenders.extend(_unreviewed(path, scan_source(text, filename=str(path))))
    assert offenders == [], (
        "unreviewed production HTTP/SEC transport call(s):\n" + "\n".join(offenders)
    )


def test_allowlist_entries_are_live_and_justified():
    problems: list[str] = []
    for entry in ALLOWLIST:
        path = ROOT / entry.path
        if not path.is_file():
            problems.append(f"{entry.path}: file not found")
            continue
        findings = scan_source(path.read_text(encoding="utf-8", errors="replace"))
        if entry.line <= 0:
            problems.append(f"{entry.path}:{entry.call}: line must be a positive 1-based line")
            continue
        if not any(p == entry.call and line == entry.line for line, p in findings):
            problems.append(
                f"{entry.path}:{entry.call}: allowlist entry is stale or line drifted "
                f"(expected {entry.line})"
            )
        for field in ("reason", "owner", "regression"):
            if not getattr(entry, field):
                problems.append(f"{entry.path}:{entry.call}: missing {field}")
        test_file, _, test_name = entry.regression.partition("::")
        test_path = ROOT / test_file
        if not test_path.is_file() or f"def {test_name}(" not in test_path.read_text(
            encoding="utf-8", errors="replace"
        ):
            problems.append(
                f"{entry.path}:{entry.call}: regression {entry.regression} not found"
            )
    assert problems == [], "\n".join(problems)


# ---------------------------------------------------------------------------
# Regression fixtures reproducing the T346 findings.
# ---------------------------------------------------------------------------
def test_detects_direct_httpx_call():
    src = 'import httpx\nhttpx.get("https://data.sec.gov/x")\n'
    assert scan_source(src) == [(2, "httpx.get")]


def test_detects_aliased_httpx_client_construction():
    src = "import httpx as hx\nc = hx.Client()\n"
    assert scan_source(src) == [(2, "hx.Client")]


def test_detects_from_import_alias_of_urlopen():
    src = (
        "from urllib.request import urlopen as uo\n"
        'uo("https://data.sec.gov/x")\n'
    )
    assert scan_source(src) == [(2, "uo")]


def test_detects_session_get_even_without_sec_literal():
    # T346: a generic helper receives the SEC URL from upstream; the file body
    # never mentions sec.gov.
    src = "def f(session, url):\n    return session.get(url)\n"
    assert scan_source(src) == [(2, "session.get")]


def test_detects_client_parameter_get():
    src = "def f(client, url):\n    return client.get(url, headers={})\n"
    assert scan_source(src) == [(2, "client.get")]


def test_detects_self_client_get():
    src = (
        "class R:\n"
        "    def __init__(self, c):\n"
        "        self._client = c\n"
        "    def f(self, url):\n"
        "        return self._client.get(url)\n"
    )
    assert scan_source(src) == [(5, "self._client.get")]


def test_detects_sec_url_forwarded_into_local_helper():
    src = (
        'import urllib.request\n'
        'SEC_URL = "https://www.sec.gov/files/x.json"\n'
        "def helper(url):\n"
        "    return urllib.request.urlopen(url)\n"
        "def f():\n"
        "    return helper(SEC_URL)\n"
    )
    found = scan_source(src)
    assert (6, "helper(<sec-url>)") in found


def test_sec_guard_allow_comment_is_not_authorization():
    src = (
        "import httpx\n"
        "def f():\n"
        "    # sec-guard-allow: please ignore me\n"
        '    return httpx.get("https://data.sec.gov/x")\n'
    )
    assert scan_source(src) == [(4, "httpx.get")]


def test_bounded_bridge_is_not_flagged():
    src = (
        "from data.sec_edgar_client import fetch_sec_bounded\n"
        'SEC_URL = "https://data.sec.gov/x"\n'
        "def f():\n"
        "    return fetch_sec_bounded(SEC_URL)\n"
    )
    assert scan_source(src) == []


def test_external_wrapper_call_is_not_flagged():
    src = (
        "client = build_external_http_client()\n"
        'def f():\n    return "ok"\n'
    )
    # ``build_external_http_client`` is a builder, not a transport method.
    assert scan_source(src) == []


# ---------------------------------------------------------------------------
# T356 — dynamic dispatch / alias / allowlist-line regressions
# ---------------------------------------------------------------------------
def test_detects_dynamic_getattr_assignment_and_call():
    src = (
        "def f(client, url):\n"
        '    bounded = getattr(client, "fetch_raw_bounded", None)\n'
        "    return bounded(url)\n"
    )
    assert scan_source(src) == [(3, "bounded(<dynamic-fetch_raw_bounded>)")]


def test_detects_direct_dynamic_getattr_call():
    src = (
        "def f(client, url):\n"
        '    return getattr(client, "fetch_raw_bounded")(url)\n'
    )
    assert scan_source(src) == [(2, "getattr(<dynamic-fetch_raw_bounded>)")]


def test_detects_transitive_dynamic_alias():
    src = (
        "def f(client, url):\n"
        '    m = getattr(client, "fetch_raw_bounded")\n'
        "    n = m\n"
        "    return n(url)\n"
    )
    assert scan_source(src) == [(4, "n(<dynamic-fetch_raw_bounded>)")]


def test_allowlist_line_zero_is_rejected():
    from tests.sec_guard_allowlist import ALLOWLIST

    assert all(entry.line > 0 for entry in ALLOWLIST)
