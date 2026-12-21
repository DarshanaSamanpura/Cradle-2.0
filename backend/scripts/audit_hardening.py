"""Platform hardening mandate checker.

Scans the agent codebase for compliance with all hardening tasks.
Run with ``make audit`` or directly:

    python backend/scripts/audit_hardening.py

Exit 0 = all applicable checks pass.
Exit 1 = one or more checks failed — failures printed to stdout.

To add a check: implement a function that returns ``list[str]`` (empty =
pass, non-empty = failure messages), add it to ``run_audit()``, and add
a unit test in ``backend/tests/test_audit_hardening.py``.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

# ── Paths ────────────────────────────────────────────────────────────
HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
ROOT = BACKEND.parent

# Run as a plain script (`python backend/scripts/audit_hardening.py`), so the
# `scripts` package is only importable once backend/ is on the path.
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from scripts import (  # noqa: E402 — needs the path set above
    audit_authz,
    audit_frontend,
    audit_runtime,
    audit_tenancy,
)

AGENT_DIR = BACKEND / "agent"
FRONTEND_SRC = ROOT / "frontend" / "src"
NGINX_CONF = ROOT / "frontend" / "nginx.conf"


# ── File collectors ──────────────────────────────────────────────────

def _read_dir(directory: Path, *suffixes: str) -> dict[str, str]:
    """Return {relative-path: content} for all files matching suffixes."""
    result: dict[str, str] = {}
    if not directory.exists():
        return result
    for suffix in suffixes:
        for f in directory.rglob(f"*{suffix}"):
            try:
                result[str(f.relative_to(ROOT))] = f.read_text(encoding="utf-8")
            except Exception:  # nosec B110 — intentional: skip unreadable files
                pass
    return result


# ── Provider → required API key map (mirrors llm-routing.md) ────────

_PROVIDER_KEY_MAP: dict[str, str | None] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "xai": "XAI_API_KEY",
    "google": "GOOGLE_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "cohere": "COHERE_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "ollama": None,  # local — no key needed
}


#: Scans that could not run this time — never counted as a pass. Printed on every
#: run, and a failure when the CI environment variable is set (Bitbucket sets it).
NOT_RUN: list[str] = []

#: Settings the checks read, taken from the process environment over ``.env`` —
#: as the app itself reads them — so CI, which has no ``.env``, is checked too.
_ENV_KEYS = re.compile(r"^(FABRIC_STRATEGY|MODEL|LLM_[A-Z_]+|[A-Z]+_API_KEY)$")


def effective_env_content(env_content: str, environ: dict[str, str] | None = None) -> str:
    """``.env`` with the relevant process-environment values appended (later wins)."""
    source = os.environ if environ is None else environ
    extra = [f"{k}={v}" for k, v in sorted(source.items()) if _ENV_KEYS.match(k)]
    return env_content + ("\n" + "\n".join(extra) if extra else "")


def report_not_run(environ: dict[str, str] | os._Environ[str]) -> list[str]:
    """Print the scans that did not run; under CI they are failures too."""
    if not NOT_RUN:
        return []
    print("Not run — not a pass:")
    for note in NOT_RUN:
        print(f"  - {note}")
    print()
    if environ.get("CI"):
        return [f"{note} (CI requires every scan to run)" for note in NOT_RUN]
    return []


def _not_run(task: str, reason: str) -> list[str]:
    NOT_RUN.append(f"{task}: not run — {reason}")
    return []


def utf8_output() -> None:
    """Report symbols (✓ ✗ →) crash a cp1252 Windows console; write UTF-8 instead."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None and (stream.encoding or "").lower() != "utf-8":
            reconfigure(encoding="utf-8", errors="replace")


def _parse_env_vars(env_content: str) -> dict[str, str]:
    """Parse a .env file into {KEY: value}. Skips comments and blank lines."""
    result: dict[str, str] = {}
    for line in env_content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" in stripped:
            key, _, val = stripped.partition("=")
            result[key.strip()] = val.strip()
    return result


# ── Routing config — LLM_ROUTING_MODELS key coverage ────────────────

def check_routing_key_coverage(env_content: str) -> list[str]:
    """Validate LLM routing .env config.

    Rules from docs/llm-routing.md:
    - LLM_ROUTER_MODEL set + LLM_ROUTING_MODELS empty → SDK raises at startup.
    - LLM_ROUTING_MODELS set + LLM_ROUTER_MODEL missing → silent fallback to single-model.
    - Each provider in LLM_ROUTING_MODELS (and LLM_ROUTER_MODEL) must have its
      API key present in .env.
    """
    env = _parse_env_vars(env_content)
    routing_json = env.get("LLM_ROUTING_MODELS", "").strip()
    router_model = env.get("LLM_ROUTER_MODEL", "").strip()

    failures: list[str] = []

    if router_model and not routing_json:
        failures.append(
            "Routing: LLM_ROUTER_MODEL is set but LLM_ROUTING_MODELS is empty — "
            "the SDK will raise RuntimeError at startup. "
            "Add LLM_ROUTING_MODELS or remove LLM_ROUTER_MODEL."
        )
        return failures

    if routing_json and not router_model:
        failures.append(
            "Routing: LLM_ROUTING_MODELS is set but LLM_ROUTER_MODEL is missing — "
            "the SDK will fall back to single-model mode. Set LLM_ROUTER_MODEL."
        )

    if not routing_json:
        return failures

    try:
        routing_map: dict = json.loads(routing_json)
    except (json.JSONDecodeError, ValueError):
        failures.append(
            "Routing: LLM_ROUTING_MODELS is not valid JSON. "
            'Expected format: {"provider/model": "description", ...}'
        )
        return failures

    models_to_check = list(routing_map.keys())
    if router_model:
        models_to_check.append(router_model)

    seen_providers: set[str] = set()
    for model_str in models_to_check:
        provider = model_str.split("/")[0].lower() if "/" in model_str else model_str.lower()
        if provider in seen_providers:
            continue
        seen_providers.add(provider)
        required_key = _PROVIDER_KEY_MAP.get(provider)
        if required_key is None:
            continue  # ollama or unknown — no key needed
        if not env.get(required_key, ""):
            failures.append(
                f"Routing: model '{model_str}' requires {required_key} "
                "but it is not set in .env."
            )

    return failures


# ── Task 1 — Chat stream silent or broken ───────────────────────────

def check_litellm_env(py_files: dict[str, str]) -> list[str]:
    """LITELLM_LOCAL_MODEL_COST_MAP must be set via os.environ, not .env."""
    for content in py_files.values():
        if "LITELLM_LOCAL_MODEL_COST_MAP" in content and "os.environ" in content:
            return []
    return [
        "Task 1: LITELLM_LOCAL_MODEL_COST_MAP not set via os.environ. "
        "pydantic-settings does not push .env values into os.environ — "
        "add os.environ['LITELLM_LOCAL_MODEL_COST_MAP'] = 'True' in the "
        "server entry point before LiteLLM is imported."
    ]


def check_intentionally_aborted(ts_files: dict[str, str]) -> list[str]:
    """intentionallyAborted flag must exist in frontend SSE code."""
    for content in ts_files.values():
        if "intentionallyAborted" in content:
            return []
    return [
        "Task 1: intentionallyAborted flag missing in frontend SSE code. "
        "Without it, a stale AbortError from a cancelled fetch (unmount, "
        "navigating away) can overwrite state on the live stream."
    ]


def check_flush_sync(ts_files: dict[str, str]) -> list[str]:
    """flushSync must wrap the onComplete state update."""
    for content in ts_files.values():
        if "flushSync" in content:
            return []
    return [
        "Task 1: flushSync missing. React 18's concurrent scheduler can "
        "defer the onComplete re-render — wrap setIsStreaming(false) in "
        "flushSync() to force an immediate commit."
    ]


# ── Task 2 — Chat stream busy state blocks UI ───────────────────────

def _extract_location_block(nginx_content: str, path_prefix: str) -> str | None:
    """Return the body of ``location <path_prefix> { ... }``, or None if absent.

    Brace-counted rather than regex-matched: an nginx location body may contain
    nested blocks, and a non-greedy regex would stop at the first inner brace.
    """
    match = re.search(rf"location\s+{re.escape(path_prefix)}\s*\{{", nginx_content)
    if match is None:
        return None
    open_brace = match.end() - 1
    depth = 0
    for i, char in enumerate(nginx_content[open_brace:], start=open_brace):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return nginx_content[open_brace + 1 : i]
    return None


def check_sse_proxy_buffering(nginx_content: str) -> list[str]:
    """A reverse proxy in front of the chat streams (POST /api/agui/...) must not buffer them.

    Skipped when the project ships no nginx config — an agent deployed behind
    someone else's ingress has nothing here to check.

    This exists because v1.8.0 moved streaming from /ws/chat to
    POST /api/chat/stream but left the streaming-friendly proxy settings on the
    WebSocket block that migration deleted. It is silent in dev, where Vite
    proxies straight through, and only shows up in a container deployment.

    The read timeout is the sharp edge: nginx defaults to 60s and severs any
    longer generation, and no application header can prevent that. Buffering is
    checked as defence in depth -- agent/agui/http.py already sends
    X-Accel-Buffering: no, which nginx honours, so this catches the case where
    that header is refactored away or a proxy ignores it.
    """
    if not nginx_content.strip():
        return []
    block = _extract_location_block(nginx_content, "/api/")
    if block is None:
        return []

    failures: list[str] = []
    if not re.search(r"proxy_buffering\s+off\s*;", block):
        failures.append(
            "Task 1: nginx proxies /api/ — which carries the chat streams, POST /api/agui/… — "
            "without 'proxy_buffering off'. The app currently sends "
            "X-Accel-Buffering: no, which nginx honours, so this is defence in "
            "depth rather than a live break — but it is the only thing still "
            "protecting the stream if that header is refactored away or the "
            "deployment moves behind a proxy that ignores it. Add "
            "'proxy_buffering off;' to the location /api/ block in "
            "frontend/nginx.conf."
        )
    if not re.search(r"proxy_read_timeout\s+\d+[smhd]?\s*;", block):
        failures.append(
            "Task 1: nginx's location /api/ block sets no proxy_read_timeout. "
            "The default is 60s, which severs any generation that streams for "
            "longer than a minute. Set an explicit, generous value (e.g. 3600s)."
        )
    return failures


def check_async_stream_handler(py_files: dict[str, str]) -> list[str]:
    """The SSE stream handler must be an async coroutine."""
    for content in py_files.values():
        if "text/event-stream" in content and "async def" in content:
            return []
    return [
        "Task 2: No async SSE stream handler found in backend/agent/. "
        "A synchronous handler blocks the FastAPI event loop and freezes "
        "all other routes while streaming."
    ]


# ── Task 3 — Response lost mid-stream ────────────────────────────────

def check_stream_alive(py_files: dict[str, str]) -> list[str]:
    """stream_alive flag must be present in the SSE stream handler."""
    for content in py_files.values():
        if "stream_alive" in content:
            return []
    return [
        "Task 3: stream_alive flag missing in the backend SSE handler. "
        "Without it, the response and conversation title are lost when "
        "the user navigates away before streaming completes."
    ]


def _code_only(source: str) -> str:
    """``source`` without its comments and docstrings.

    A reference example in a docstring — ``chat.py``'s SDK wiring sketch passes
    ``conversation_id`` — is not code the project runs, so it must not switch a
    check on. Source that does not parse is returned unchanged.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    lines = source.splitlines()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list) or not body:
            continue
        first = body[0]
        if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str) and first.end_lineno is not None):
            for i in range(first.lineno - 1, first.end_lineno):
                lines[i] = ""
    return "\n".join(re.sub(r"#.*$", "", line) for line in lines)


_SDK_HISTORY_KWARG = re.compile(r"(?<=[(,])\s*conversation_id\s*=(?!=)")


def _has_multi_conversation_entity(py_files: dict[str, str]) -> bool:
    """True if the codebase has an addressable multi-conversation entity.

    Looks for conversation_id/conv_id references, or a conversations
    table/model (a `class Conversation`, or a `"conversations"`/`'conversations'`
    table name). Absent all of these, there is nothing for the eager-title
    bug (a conversation showing "Untitled" if the user navigates away before
    the LLM responds) to affect — see check_eager_title.
    """
    for content in map(_code_only, py_files.values()):
        # The SDK's per-history keyword (``agent.chat(text, conversation_id=...)``)
        # scopes an agent's in-memory history; it is not a conversation anyone titles.
        content = _SDK_HISTORY_KWARG.sub("", content)
        if "conversation_id" in content or "conv_id" in content:
            return True
        if "class Conversation" in content:
            return True
        if re.search(r'["\']conversations["\']', content):
            return True
    return False


def check_eager_title(py_files: dict[str, str]) -> list[str]:
    """Conversation title must be set before the LLM call.

    The check is skipped when the codebase has no addressable multi-conversation
    entity (no conversation_id/conv_id references, no conversations table/model).
    The eager-title concern — a conversation showing "Untitled" if the user
    navigates away before the LLM responds — doesn't apply to a single
    continuous-surface chat UI with nothing to title.
    """
    if not _has_multi_conversation_entity(py_files):
        return []

    for content in py_files.values():
        if ("_auto_title" in content or "auto_title" in content) \
                and "agent.respond" in content:
            return []
    return [
        "Task 3: Eager title setting not found. Derive and persist the "
        "conversation title from the user message BEFORE calling the LLM — "
        "titles set after agent.respond() show 'Untitled' on early return."
    ]


# ── Task 6 — LLM routing wiring ──────────────────────────────────────

def check_routing_wired(py_files: dict[str, str], env_content: str) -> list[str]:
    """If routing is configured in .env and BaseAgent is wired, ModelRouter
    must be passed as llm= — otherwise routing is silently ignored and the
    agent uses the default MODEL for every turn.

    The check is skipped when the SDK stub is still in place (the stub has
    `raise NotImplementedError` in the same file as the BaseAgent reference —
    a wired implementation removes that line).
    """
    env = _parse_env_vars(env_content)
    routing_json = env.get("LLM_ROUTING_MODELS", "").strip()
    router_model = env.get("LLM_ROUTER_MODEL", "").strip()

    if not (routing_json and router_model):
        return []

    # The default stub in chat.py contains BaseAgent( in its docstring AND
    # `raise NotImplementedError` in the function body. A real wired
    # implementation removes the raise, keeping only the actual instantiation.
    sdk_wired = any(
        "BaseAgent(" in content and "raise NotImplementedError" not in content
        for content in py_files.values()
    )
    if not sdk_wired:
        return []

    model_router_used = any(
        "llm=ModelRouter" in content or "llm = ModelRouter" in content
        for content in py_files.values()
    )
    if not model_router_used:
        return [
            "Task 6: LLM_ROUTING_MODELS and LLM_ROUTER_MODEL are set in .env and "
            "BaseAgent is instantiated, but ModelRouter is not passed as llm=. "
            "BaseAgent ignores routing vars and uses the default MODEL for every turn. "
            "Fix: from hippodb_agent.core.llm import ModelRouter; "
            "agent = BaseAgent(..., llm=ModelRouter(routing_models, router_model)). "
            "See docs/llm-routing.md."
        ]
    return []


# ── Task 5 — API auth coverage ───────────────────────────────────────

_ROUTE_RE = re.compile(
    r'@(\w+)\.(get|post|put|delete|patch|head|options)\s*\(\s*["\']([^"\']+)["\']',
    re.IGNORECASE,
)
# get_principal (agent/routes/identity.py) authenticates through _require_user
# and additionally resolves the caller's principal and permissions.
_AUTH_INDICATORS = [
    "_require_user", "get_principal", "get_current_user", "require_auth", "verify_token",
]
_DEFAULT_PUBLIC_ROUTES = {"GET /api/health", "POST /api/register", "POST /api/login"}


def _parse_public_routes(pyproject_content: str) -> set[str]:
    """Read public_routes from [tool.cradle.auth] in pyproject.toml content."""
    if not pyproject_content:
        return _DEFAULT_PUBLIC_ROUTES
    try:
        data = tomllib.loads(pyproject_content)
        raw = data.get("tool", {}).get("cradle", {}).get("auth", {}).get("public_routes", [])
        return {r.strip() for r in raw} or _DEFAULT_PUBLIC_ROUTES
    except Exception:
        return _DEFAULT_PUBLIC_ROUTES


def _parse_single_fabric_routers(pyproject_content: str) -> set[str]:
    """Routers mounted only in single-fabric mode — [tool.cradle.auth]
    single_fabric_routers. Their routes never exist in per-user mode, so a
    public one there (auth_routes' anonymous /api/me) is not a hole."""
    if not pyproject_content:
        return set()
    try:
        data = tomllib.loads(pyproject_content)
    except Exception:
        return set()
    raw = data.get("tool", {}).get("cradle", {}).get("auth", {}).get("single_fabric_routers", [])
    return {str(r).strip() for r in raw}


def check_api_auth_coverage(
    py_files: dict[str, str],
    env_content: str,
    pyproject_content: str,
) -> list[str]:
    """In per-user mode every /api/ route must be auth-protected or explicitly exempted.

    Exempt routes are declared in [tool.cradle.auth] public_routes in pyproject.toml.
    In single-fabric mode this check is skipped entirely — auth is not expected.
    """
    env = _parse_env_vars(env_content)
    if env.get("FABRIC_STRATEGY", "single").lower() != "per-user":
        return []

    public_routes = _parse_public_routes(pyproject_content)
    single_fabric_routers = _parse_single_fabric_routers(pyproject_content)
    failures: list[str] = []

    for filepath, content in py_files.items():
        lines = content.splitlines()
        for i, line in enumerate(lines):
            m = _ROUTE_RE.search(line)
            if not m:
                continue
            router, method, path = m.group(1), m.group(2).upper(), m.group(3)
            if not path.startswith("/api/") or router in single_fabric_routers:
                continue
            route_key = f"{method} {path}"
            if route_key in public_routes:
                continue
            block = "\n".join(lines[i: i + 25])
            if any(indicator in block for indicator in _AUTH_INDICATORS):
                continue
            failures.append(
                f"Task 5: {route_key} in {filepath} is not auth-protected "
                f"and not in the public_routes exemption list. "
                f"Add _require_user(...) to the handler, or add '{route_key}' to "
                f"[tool.cradle.auth] public_routes in pyproject.toml."
            )

    return failures


# ── Task 7 — Python dependency CVE scan ──────────────────────────────

def check_pip_audit(venv_python: Path | None = None) -> list[str]:
    """Task 7: check Python dependencies for known CVEs using pip-audit.

    Skipped gracefully when the venv does not exist or pip-audit is not
    installed. Install pip-audit via `make install` (it is listed in
    [project.optional-dependencies] dev in pyproject.toml).
    """
    python = venv_python
    if python is None:
        unix_py = BACKEND / ".venv" / "bin" / "python"
        win_py = BACKEND / ".venv" / "Scripts" / "python.exe"
        python = unix_py if unix_py.exists() else win_py

    if not python.exists():
        return _not_run("Task 7 [pip-audit]", "no backend/.venv — run make install")

    try:
        result = subprocess.run(
            [str(python), "-m", "pip_audit", "--format", "json", "-q"],
            capture_output=True,
            text=True,
            timeout=120,
        )
    except FileNotFoundError:
        return _not_run("Task 7 [pip-audit]", "the venv's python could not be started")
    except subprocess.TimeoutExpired:
        return _not_run("Task 7 [pip-audit]", "timed out after 120 s (offline?)")

    if result.returncode == 0:
        return []

    if "No module named pip_audit" in result.stderr:
        return _not_run("Task 7 [pip-audit]", "pip-audit is not installed — run make install")

    failures: list[str] = []
    try:
        data = json.loads(result.stdout)
        for dep in data.get("dependencies", []):
            for vuln in dep.get("vulns", []):
                fix = ", ".join(vuln.get("fix_versions", [])) or "no fix available"
                failures.append(
                    f"Task 7 [pip-audit]: {dep['name']}=={dep['version']} — "
                    f"{vuln['id']} (fix: {fix})"
                )
    except (json.JSONDecodeError, KeyError):
        if result.stdout.strip():
            failures.append(f"Task 7 [pip-audit]: {result.stdout.strip()[:300]}")

    return failures


# ── Task 8 — npm dependency CVE scan ─────────────────────────────────

def accepted_npm_risks(pyproject_content: str) -> dict[str, tuple[str, str]]:
    """``[tool.cradle.audit] accepted_npm`` — {package: (reason, review_by)}.

    An accepted risk names one package, why it is accepted and a review date
    (YYYY-MM-DD). Past that date it fails again, so nothing stays accepted by
    default. Malformed entries are ignored, so they never hide a finding.
    """
    try:
        data = tomllib.loads(pyproject_content) if pyproject_content else {}
    except tomllib.TOMLDecodeError:
        return {}
    entries = data.get("tool", {}).get("cradle", {}).get("audit", {}).get("accepted_npm", [])
    out: dict[str, tuple[str, str]] = {}
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        package, reason, review = entry.get("package"), entry.get("reason"), entry.get("review_by")
        if (isinstance(package, str) and isinstance(reason, str) and isinstance(review, str)
                and package.strip() and reason.strip() and review.strip()):
            out[package] = (reason, review)
    return out


def _npm_findings(data: dict, accepted: dict[str, tuple[str, str]], today: str) -> list[str]:
    """Each package at moderate severity or above, unless accepted and not yet due."""
    failures: list[str] = []
    for pkg_name, pkg_data in data.get("vulnerabilities", {}).items():
        severity = pkg_data.get("severity", "unknown")
        if severity not in ("moderate", "high", "critical"):
            continue
        if pkg_name in accepted:
            reason, review_by = accepted[pkg_name]
            if review_by >= today:
                continue
            failures.append(f"Task 8 [npm audit]: {pkg_name} — severity={severity}; its accepted "
                            f"risk was due for review on {review_by} ({reason}).")
            continue
        fix = "fix available" if pkg_data.get("fixAvailable") else "no fix available"
        failures.append(
            f"Task 8 [npm audit]: {pkg_name} — severity={severity} ({fix}). Run `npm audit fix` "
            "in frontend/, or accept it in [tool.cradle.audit] with a reason and review date."
        )
    return failures


def check_npm_audit(frontend_dir: Path | None = None,
                    accepted: dict[str, tuple[str, str]] | None = None,
                    today: str | None = None) -> list[str]:
    """Task 8: check frontend npm dependencies for known CVEs.

    Skipped gracefully when the frontend directory, package.json, or
    node_modules are absent. Run `npm install` in frontend/ to enable.
    Only reports moderate severity and above (low is ignored).
    """
    fdir = frontend_dir if frontend_dir is not None else (ROOT / "frontend")

    if not (fdir / "package.json").exists():
        return []
    if not (fdir / "node_modules").exists():
        return _not_run("Task 8 [npm audit]", "no frontend/node_modules — run npm install")
    # On Windows npm is npm.cmd, which subprocess cannot find by the bare name.
    npm = shutil.which("npm")
    if npm is None:
        return _not_run("Task 8 [npm audit]", "npm is not on PATH")

    try:
        result = subprocess.run(
            [npm, "audit", "--audit-level=moderate", "--json"],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(fdir),
        )
    except FileNotFoundError:
        return _not_run("Task 8 [npm audit]", "npm could not be started")
    except subprocess.TimeoutExpired:
        return _not_run("Task 8 [npm audit]", "timed out after 120 s (offline?)")

    if result.returncode == 0:
        return []

    import datetime as _dt

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return [f"Task 8 [npm audit]: {result.stdout.strip()[:300]}"] if result.stdout.strip() else []
    return _npm_findings(data, accepted or {}, today or _dt.date.today().isoformat())


# ── Orchestrator ─────────────────────────────────────────────────────

def run_audit(
    py_files: dict[str, str],
    ts_files: dict[str, str],
    env_content: str = "",
    pyproject_content: str = "",
    nginx_content: str = "",
) -> list[str]:
    """Run all checks. Returns list of failure messages."""
    failures: list[str] = []

    # Task 1 — Chat stream silent or broken
    failures += check_litellm_env(py_files)
    failures += check_intentionally_aborted(ts_files)
    failures += check_flush_sync(ts_files)
    failures += check_sse_proxy_buffering(nginx_content)

    # Task 2 — Chat stream busy state
    failures += check_async_stream_handler(py_files)

    # Task 3 — Response lost mid-stream
    failures += check_stream_alive(py_files)
    failures += check_eager_title(py_files)

    # Routing — LLM provider key coverage
    failures += check_routing_key_coverage(env_content)

    # Task 5 — API auth coverage (per-user mode only)
    failures += check_api_auth_coverage(py_files, env_content, pyproject_content)

    # Task 6 — LLM routing wiring (routing configured but ModelRouter not passed)
    failures += check_routing_wired(py_files, env_content)

    # Task 9 — Authorization build gates (9c, the registry, runs from main())
    failures += audit_authz.run(py_files, pyproject_content)

    # Task 10 — Frontend conformance: screens use the shared building blocks
    failures += audit_frontend.run(ts_files, ROOT / "frontend")

    return failures


def main() -> int:
    utf8_output()
    py_files = _read_dir(AGENT_DIR, ".py")
    ts_files = _read_dir(FRONTEND_SRC, ".ts", ".tsx")
    env_file = BACKEND / ".env"
    env_content = effective_env_content(
        env_file.read_text(encoding="utf-8") if env_file.exists() else "")
    pyproject_file = BACKEND / "pyproject.toml"
    pyproject_content = pyproject_file.read_text(encoding="utf-8") if pyproject_file.exists() else ""
    nginx_content = NGINX_CONF.read_text(encoding="utf-8") if NGINX_CONF.exists() else ""

    failures = run_audit(
        py_files,
        ts_files,
        env_content=env_content,
        pyproject_content=pyproject_content,
        nginx_content=nginx_content,
    )

    # Task 11 — a multi-tenant project (AGENT.md §10) installs an email verifier
    agent_md = ROOT / "AGENT.md"
    failures += audit_tenancy.run(
        agent_md.read_text(encoding="utf-8") if agent_md.exists() else "", py_files)

    # Task 9c — the capability registry matches the code (reads the filesystem)
    failures += audit_authz.check_registry_in_sync(AGENT_DIR, AGENT_DIR / "authz" / "registry.json")

    # Tasks 7–8 — dependency CVE scanning (subprocess-based; separate from file-content checks)
    failures += check_pip_audit()
    failures += check_npm_audit(accepted=accepted_npm_risks(pyproject_content))
    failures += report_not_run(os.environ)

    # Task 10 opt-outs are shown on every run, pass or fail, so they get reviewed
    opted = audit_frontend.opt_outs(ts_files, ROOT / "frontend")
    if opted:
        print("Frontend conformance opt-outs (reviewed, not failures):")
        for note in opted:
            print(f"  - {note}")
        print()

    # The agent runtime: what will and won't run (docs/reference/AGENT-RUNTIME.md)
    notes = audit_runtime.runtime_notes(audit_runtime.parse_env(env_content), py_files)
    if notes:
        print("Agent runtime (notes, not failures):")
        for note in notes:
            print(f"  - {note}")
        print()

    if failures:
        print("Hardening audit FAILED — mandates not satisfied:\n")
        for msg in failures:
            print(f"  ✗ {msg}")
        print(f"\n{len(failures)} issue(s). See docs/protocols/HARDENING-TASKS.md and "
              "backend/scripts/audit_hardening.py for details.")
        return 1

    print("Hardening audit passed — all platform mandates satisfied.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
