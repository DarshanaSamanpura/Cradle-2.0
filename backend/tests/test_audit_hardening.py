"""Tests for backend/scripts/audit_hardening.py.

Each test verifies one check function: passing content produces no
failures, missing content produces the expected failure message.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.audit_hardening import (
    check_api_auth_coverage,
    check_async_stream_handler,
    check_eager_title,
    check_flush_sync,
    check_intentionally_aborted,
    check_litellm_env,
    check_npm_audit,
    check_pip_audit,
    check_routing_key_coverage,
    check_routing_wired,
    check_sse_proxy_buffering,
    check_stream_alive,
    run_audit,
)

# ── Task 1 ───────────────────────────────────────────────────────────

class TestLiteLLMEnv:
    def test_pass(self) -> None:
        py = {"server.py": 'os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"'}
        assert check_litellm_env(py) == []

    def test_fail_missing(self) -> None:
        assert check_litellm_env({}) != []

    def test_fail_env_only(self) -> None:
        py = {"server.py": "LITELLM_LOCAL_MODEL_COST_MAP=True"}
        assert check_litellm_env(py) != []


class TestIntentionallyAborted:
    def test_pass(self) -> None:
        ts = {"sse.ts": "const intentionallyAborted = useRef(false);"}
        assert check_intentionally_aborted(ts) == []

    def test_fail_missing(self) -> None:
        assert check_intentionally_aborted({}) != []


class TestFlushSync:
    def test_pass(self) -> None:
        ts = {"Chat.tsx": "import { flushSync } from 'react-dom';"}
        assert check_flush_sync(ts) == []

    def test_fail_missing(self) -> None:
        assert check_flush_sync({}) != []


class TestSseProxyBuffering:
    _STREAMING = """server {
    location /api/ {
        proxy_pass $backend_api;
        proxy_http_version 1.1;
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }
}"""

    _BUFFERED = """server {
    location /api/ {
        proxy_pass $backend_api;
        proxy_set_header Host $host;
    }
}"""

    def test_pass(self) -> None:
        assert check_sse_proxy_buffering(self._STREAMING) == []

    def test_pass_against_the_real_shipped_config(self) -> None:
        """The config this repo actually ships must satisfy its own check."""
        conf = Path(__file__).resolve().parents[2] / "frontend" / "nginx.conf"
        assert check_sse_proxy_buffering(conf.read_text(encoding="utf-8")) == []

    def test_fail_buffering_left_on(self) -> None:
        failures = check_sse_proxy_buffering(self._BUFFERED)
        assert any("proxy_buffering off" in f for f in failures)

    _NO_TIMEOUT = """server {
    location /api/ {
        proxy_pass $backend_api;
        proxy_buffering off;
    }
}"""

    def test_fail_no_read_timeout(self) -> None:
        failures = check_sse_proxy_buffering(self._NO_TIMEOUT)
        assert len(failures) == 1
        assert "proxy_read_timeout" in failures[0]

    def test_fail_reports_both_problems(self) -> None:
        assert len(check_sse_proxy_buffering(self._BUFFERED)) == 2

    def test_skip_when_no_nginx_config(self) -> None:
        """Agents behind someone else's ingress ship no nginx.conf."""
        assert check_sse_proxy_buffering("") == []
        assert check_sse_proxy_buffering("      ") == []

    def test_skip_when_no_api_location(self) -> None:
        assert check_sse_proxy_buffering("server { location / { root /x; } }") == []

    def test_directive_after_a_nested_block_is_still_found(self) -> None:
        """Brace-counted, not regex-matched — a nested block must not end the search."""
        conf = """server {
    location /api/ {
        if ($request_method = OPTIONS) { return 204; }
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }
}"""
        assert check_sse_proxy_buffering(conf) == []

    def test_wired_into_run_audit(self) -> None:
        failures = run_audit({}, {}, nginx_content=self._BUFFERED)
        assert any("proxy_buffering off" in f for f in failures)


# ── Task 2 ───────────────────────────────────────────────────────────

class TestAsyncStreamHandler:
    def test_pass(self) -> None:
        py = {
            "server.py": (
                'async def chat_stream():\n    return StreamingResponse(x, media_type="text/event-stream")'
            )
        }
        assert check_async_stream_handler(py) == []

    def test_fail_no_async(self) -> None:
        py = {
            "server.py": (
                'def chat_stream():\n    return StreamingResponse(x, media_type="text/event-stream")'
            )
        }
        assert check_async_stream_handler(py) != []

    def test_fail_missing(self) -> None:
        assert check_async_stream_handler({}) != []


# ── Task 3 ───────────────────────────────────────────────────────────

class TestStreamAlive:
    def test_pass(self) -> None:
        py = {"server.py": "stream_alive = True"}
        assert check_stream_alive(py) == []

    def test_fail_missing(self) -> None:
        assert check_stream_alive({}) != []


class TestEagerTitle:
    def test_pass(self) -> None:
        py = {
            "server.py": (
                "conversation_id = get_conversation_id(request)\n"
                "_new_title = _auto_title(text)\nawait agent.respond(...)"
            )
        }
        assert check_eager_title(py) == []

    def test_skips_without_multi_conversation_entity(self) -> None:
        # No conversation_id/conv_id references and no conversations table/model
        # anywhere in the codebase — a single continuous-surface chat UI has no
        # addressable conversation for the eager-title bug to affect.
        py = {"server.py": "await agent.respond(...)"}
        assert check_eager_title(py) == []
        assert check_eager_title({}) == []

    def test_fail_missing_when_multi_conversation_entity_present(self) -> None:
        # conversation_id makes this a multi-conversation codebase, so the
        # check is still enforced — and the eager-title pattern is absent.
        py = {"server.py": "conversation_id = get_conversation_id(request)\nawait agent.respond(...)"}
        assert check_eager_title(py) != []

    def test_skips_when_only_comments_and_docstrings_mention_it(self) -> None:
        # chat.py's reference wiring shows conversation_id in a docstring and
        # comments; that is documentation, not a conversation entity.
        py = {"chat.py": (
            'def make():\n    """Reference:\n\n        conversation_id = user_id\n    """\n'
            "    # pass conversation_id to the SDK\n    return 1\n"
        )}
        assert check_eager_title(py) == []

    def test_skips_the_sdk_history_keyword(self) -> None:
        # agent.chat(text, conversation_id=key) scopes the SDK agent's in-memory
        # history (SDK-LINKAGE.md #4); it is not a conversation anyone titles.
        py = {"runtime/session.py": (
            "async def turn(agent, text, key):\n"
            "    return await agent.chat(text, conversation_id=key)\n"
        )}
        assert check_eager_title(py) == []

    def test_an_assigned_conversation_id_still_counts(self) -> None:
        py = {"routes/chat.py": "conversation_id = body.conversation_id\nawait agent.respond(...)"}
        assert check_eager_title(py) != []

    def test_fail_enforced_via_conversations_table(self) -> None:
        py = {"models.py": '__tablename__ = "conversations"\n', "server.py": "await agent.respond(...)"}
        assert check_eager_title(py) != []


# ── run_audit orchestration ──────────────────────────────────────────

class TestRunAudit:
    def _minimal_passing(self) -> tuple[dict, dict]:
        py = {
            "server.py": (
                'os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"\n'
                'async def chat_stream():\n'
                "    stream_alive = True\n"
                "    _new_title = _auto_title(text)\n"
                "    await agent.respond()\n"
                '    return StreamingResponse(x, media_type="text/event-stream")\n'
            ),
        }
        ts = {
            "sse.ts": "const intentionallyAborted = useRef(false);",
            "Chat.tsx": "import { flushSync } from 'react-dom';\n",
        }
        return py, ts

    def test_all_pass(self) -> None:
        py, ts = self._minimal_passing()
        assert run_audit(py, ts) == []

    def test_single_missing_produces_one_failure(self) -> None:
        py, ts = self._minimal_passing()
        del ts["sse.ts"]  # remove intentionallyAborted
        failures = run_audit(py, ts)
        assert any("intentionallyAborted" in f for f in failures)

    def test_all_missing_produces_failures(self) -> None:
        failures = run_audit({}, {})
        # routing check passes with empty env_content; eager-title check skips
        # too — an empty codebase has no multi-conversation entity for it to apply to.
        assert len(failures) == 5


# ── Routing key coverage ─────────────────────────────────────────────

class TestRoutingKeyCoverage:
    def test_pass_no_routing_configured(self) -> None:
        assert check_routing_key_coverage("") == []

    def test_pass_single_model_no_routing_vars(self) -> None:
        env = "MODEL=anthropic/claude-sonnet-4-20250514\nANTHROPIC_API_KEY=sk-ant-test\n"
        assert check_routing_key_coverage(env) == []

    def test_pass_routing_fully_configured(self) -> None:
        env = (
            'LLM_ROUTING_MODELS={"anthropic/claude-opus-4-8": "complex", "openai/gpt-4o-mini": "simple"}\n'
            "LLM_ROUTER_MODEL=anthropic/claude-haiku-4-5-20251001\n"
            "ANTHROPIC_API_KEY=sk-ant-test\n"
            "OPENAI_API_KEY=sk-openai-test\n"
        )
        assert check_routing_key_coverage(env) == []

    def test_pass_ollama_needs_no_key(self) -> None:
        env = (
            'LLM_ROUTING_MODELS={"ollama/llama3": "local tasks"}\n'
            "LLM_ROUTER_MODEL=anthropic/claude-haiku-4-5-20251001\n"
            "ANTHROPIC_API_KEY=sk-ant-test\n"
        )
        assert check_routing_key_coverage(env) == []

    def test_fail_router_set_without_routing_map(self) -> None:
        env = "LLM_ROUTER_MODEL=anthropic/claude-haiku-4-5-20251001\nANTHROPIC_API_KEY=sk-ant\n"
        failures = check_routing_key_coverage(env)
        assert any("LLM_ROUTER_MODEL is set but LLM_ROUTING_MODELS is empty" in f for f in failures)

    def test_fail_routing_map_without_router(self) -> None:
        env = (
            'LLM_ROUTING_MODELS={"anthropic/claude-opus-4-8": "complex"}\n'
            "ANTHROPIC_API_KEY=sk-ant-test\n"
        )
        failures = check_routing_key_coverage(env)
        assert any("LLM_ROUTER_MODEL is missing" in f for f in failures)

    def test_fail_missing_provider_key(self) -> None:
        env = (
            'LLM_ROUTING_MODELS={"anthropic/claude-opus-4-8": "complex", "openai/gpt-4o-mini": "simple"}\n'
            "LLM_ROUTER_MODEL=anthropic/claude-haiku-4-5-20251001\n"
            "ANTHROPIC_API_KEY=sk-ant-test\n"
            # OPENAI_API_KEY deliberately absent
        )
        failures = check_routing_key_coverage(env)
        assert any("OPENAI_API_KEY" in f for f in failures)

    def test_fail_invalid_json(self) -> None:
        env = "LLM_ROUTING_MODELS=not-valid-json\nLLM_ROUTER_MODEL=anthropic/claude-haiku\n"
        failures = check_routing_key_coverage(env)
        assert any("not valid JSON" in f for f in failures)

    def test_routing_check_wired_into_run_audit(self) -> None:
        env = "LLM_ROUTER_MODEL=anthropic/claude-haiku-4-5-20251001\n"
        failures = run_audit({}, {}, env_content=env)
        assert any("LLM_ROUTING_MODELS" in f for f in failures)


# ── Task 5 — API auth coverage ───────────────────────────────────────

class TestApiAuthCoverage:
    _PYPROJECT = """
[tool.cradle.auth]
public_routes = ["GET /api/health", "POST /api/register", "POST /api/login"]
"""
    _PER_USER = "FABRIC_STRATEGY=per-user\n"
    _SINGLE = "FABRIC_STRATEGY=single\n"

    def test_skip_in_single_mode(self) -> None:
        py = {"server.py": '@app.get("/api/users")\ndef users(): return []'}
        assert check_api_auth_coverage(py, self._SINGLE, self._PYPROJECT) == []

    def test_skip_when_no_fabric_strategy_set(self) -> None:
        py = {"server.py": '@app.get("/api/users")\ndef users(): return []'}
        assert check_api_auth_coverage(py, "", self._PYPROJECT) == []

    def test_pass_route_with_require_user(self) -> None:
        py = {"server.py": (
            '@app.get("/api/profile")\n'
            'def profile(authorization: str | None = Header(default=None)):\n'
            '    claims = _require_user(settings_, authorization)\n'
            '    return {}\n'
        )}
        assert check_api_auth_coverage(py, self._PER_USER, self._PYPROJECT) == []

    def test_single_fabric_router_routes_are_skipped_in_per_user_mode(self) -> None:
        """They are not mounted in per-user mode, so a public one is not a hole —
        but only the router named in single_fabric_routers is skipped."""
        py = {"auth_routes.py": (
            '@single_router.get("/api/me")\n'
            'def me_anon(): return {}\n'
            '@per_user_router.get("/api/other")\n'
            'def other(): return {}\n'
        )}
        pyproject = self._PYPROJECT + '\nsingle_fabric_routers = ["single_router"]\n'
        failures = check_api_auth_coverage(py, self._PER_USER, pyproject)
        assert len(failures) == 1 and "/api/other" in failures[0]

    def test_without_the_declaration_the_single_router_is_checked(self) -> None:
        py = {"auth_routes.py": '@single_router.get("/api/me")\ndef me_anon(): return {}\n'}
        assert check_api_auth_coverage(py, self._PER_USER, self._PYPROJECT) != []

    def test_pass_route_resolving_a_principal(self) -> None:
        """get_principal authenticates through _require_user, so it counts."""
        py = {"authz_routes.py": (
            '@router.get("/api/admin/groups")\n'
            'def admin_groups(principal: Principal = Depends(get_principal)):\n'
            '    return []\n'
        )}
        assert check_api_auth_coverage(py, self._PER_USER, self._PYPROJECT) == []

    def test_pass_exempted_health_route(self) -> None:
        py = {"server.py": '@app.get("/api/health")\ndef health(): return {"ok": True}'}
        assert check_api_auth_coverage(py, self._PER_USER, self._PYPROJECT) == []

    def test_pass_exempted_register_route(self) -> None:
        py = {"server.py": '@app.post("/api/register")\ndef register(req): return {}'}
        assert check_api_auth_coverage(py, self._PER_USER, self._PYPROJECT) == []

    def test_fail_unprotected_get_route(self) -> None:
        py = {"server.py": '@app.get("/api/users")\ndef users(): return []'}
        failures = check_api_auth_coverage(py, self._PER_USER, self._PYPROJECT)
        assert any("GET /api/users" in f for f in failures)

    def test_fail_unprotected_post_route(self) -> None:
        py = {"server.py": '@app.post("/api/data")\ndef create(body): return {}'}
        failures = check_api_auth_coverage(py, self._PER_USER, self._PYPROJECT)
        assert any("POST /api/data" in f for f in failures)

    def test_pass_non_api_route_excluded(self) -> None:
        py = {"server.py": '@app.get("/")\ndef root(): return {}'}
        assert check_api_auth_coverage(py, self._PER_USER, self._PYPROJECT) == []

    def test_fallback_defaults_without_pyproject(self) -> None:
        py = {"server.py": '@app.get("/api/health")\ndef health(): return {}'}
        assert check_api_auth_coverage(py, self._PER_USER, "") == []

    def test_fail_multiple_unprotected_routes(self) -> None:
        py = {"server.py": (
            '@app.get("/api/a")\ndef a(): pass\n'
            '@app.post("/api/b")\ndef b(): pass\n'
        )}
        failures = check_api_auth_coverage(py, self._PER_USER, self._PYPROJECT)
        assert len(failures) == 2

    def test_wired_into_run_audit(self) -> None:
        py = {"server.py": '@app.get("/api/secret")\ndef secret(): return {}'}
        failures = run_audit(py, {}, env_content=self._PER_USER, pyproject_content=self._PYPROJECT)
        assert any("/api/secret" in f for f in failures)


# ── Task 6 — LLM routing wiring ──────────────────────────────────────

class TestRoutingWired:
    _ROUTING_ENV = (
        'LLM_ROUTING_MODELS={"anthropic/claude-opus-4-8": "complex"}\n'
        "LLM_ROUTER_MODEL=anthropic/claude-haiku-4-5-20251001\n"
        "ANTHROPIC_API_KEY=sk-ant-test\n"
    )
    _SINGLE_ENV = "MODEL=anthropic/claude-sonnet-4-20250514\nANTHROPIC_API_KEY=sk-ant-test\n"
    # Simulates the default stub: BaseAgent( appears in docstring, raise NotImplementedError in body
    _STUB = (
        "def _make_sdk_handler():\n"
        '    """agent = BaseAgent(role=role, registry=registry, ...)\n    """\n'
        "    raise NotImplementedError('stub')\n"
    )
    # Simulates a wired handler: BaseAgent( instantiated, no NotImplementedError
    _WIRED_NO_ROUTER = "agent = BaseAgent(role=role, registry=registry, model=settings.model)\n"
    _WIRED_WITH_ROUTER = (
        "from hippodb_agent.core.llm import ModelRouter\n"
        "router = ModelRouter(routing_models, router_model)\n"
        "agent = BaseAgent(role=role, registry=registry, llm=ModelRouter(rm, rm_model))\n"
    )

    def test_skip_when_no_routing_configured(self) -> None:
        py = {"chat.py": self._WIRED_NO_ROUTER}
        assert check_routing_wired(py, self._SINGLE_ENV) == []

    def test_skip_when_sdk_stub_not_replaced(self) -> None:
        py = {"chat.py": self._STUB}
        assert check_routing_wired(py, self._ROUTING_ENV) == []

    def test_pass_when_model_router_passed_as_llm(self) -> None:
        py = {"chat.py": self._WIRED_WITH_ROUTER}
        assert check_routing_wired(py, self._ROUTING_ENV) == []

    def test_fail_when_wired_without_model_router(self) -> None:
        py = {"chat.py": self._WIRED_NO_ROUTER}
        failures = check_routing_wired(py, self._ROUTING_ENV)
        assert any("Task 6" in f for f in failures)
        assert any("ModelRouter" in f for f in failures)

    def test_fail_when_model_router_not_in_llm_param(self) -> None:
        # ModelRouter imported and instantiated but not passed as llm=
        py = {"chat.py": (
            "from hippodb_agent.core.llm import ModelRouter\n"
            "router = ModelRouter(routing_models, router_model)\n"
            "agent = BaseAgent(role=role, registry=registry, model=settings.model)\n"
        )}
        failures = check_routing_wired(py, self._ROUTING_ENV)
        assert any("Task 6" in f for f in failures)

    def test_wired_into_run_audit(self) -> None:
        py = {"chat.py": self._WIRED_NO_ROUTER}
        failures = run_audit(py, {}, env_content=self._ROUTING_ENV)
        assert any("Task 6" in f for f in failures)


# ── Task 7 — pip-audit ───────────────────────────────────────────────

class TestPipAudit:
    _CLEAN_JSON = '{"dependencies": []}'
    _VULN_JSON = (
        '{"dependencies": [{"name": "requests", "version": "2.25.0",'
        ' "vulns": [{"id": "PYSEC-2023-001", "fix_versions": ["2.31.0"]}]}]}'
    )

    def test_skip_when_venv_missing(self) -> None:
        assert check_pip_audit(Path("/nonexistent/python")) == []

    def test_pass_when_clean(self, tmp_path: Path, mocker) -> None:  # type: ignore[no-untyped-def]
        python = tmp_path / "python"
        python.touch()
        mocker.patch(
            "subprocess.run",
            return_value=mocker.Mock(returncode=0, stdout=self._CLEAN_JSON, stderr=""),
        )
        assert check_pip_audit(python) == []

    def test_fail_with_vulnerability(self, tmp_path: Path, mocker) -> None:  # type: ignore[no-untyped-def]
        python = tmp_path / "python"
        python.touch()
        mocker.patch(
            "subprocess.run",
            return_value=mocker.Mock(returncode=1, stdout=self._VULN_JSON, stderr=""),
        )
        failures = check_pip_audit(python)
        assert any("Task 7" in f for f in failures)
        assert any("requests" in f for f in failures)
        assert any("PYSEC-2023-001" in f for f in failures)

    def test_skip_when_pip_audit_not_installed(self, tmp_path: Path, mocker) -> None:  # type: ignore[no-untyped-def]
        python = tmp_path / "python"
        python.touch()
        mocker.patch(
            "subprocess.run",
            return_value=mocker.Mock(
                returncode=1, stdout="", stderr="No module named pip_audit"
            ),
        )
        assert check_pip_audit(python) == []

    def test_skip_on_file_not_found(self, tmp_path: Path, mocker) -> None:  # type: ignore[no-untyped-def]
        python = tmp_path / "python"
        python.touch()
        mocker.patch("subprocess.run", side_effect=FileNotFoundError)
        assert check_pip_audit(python) == []


# ── Task 8 — npm audit ───────────────────────────────────────────────

class TestNpmAudit:
    _CLEAN_JSON = (
        '{"vulnerabilities": {},'
        ' "metadata": {"vulnerabilities": {"total": 0, "moderate": 0, "high": 0, "critical": 0}}}'
    )
    _HIGH_VULN_JSON = (
        '{"vulnerabilities": {"lodash": {"severity": "high", "fixAvailable": true}},'
        ' "metadata": {"vulnerabilities": {"total": 1, "moderate": 0, "high": 1, "critical": 0}}}'
    )
    _MOD_VULN_JSON = (
        '{"vulnerabilities": {"axios": {"severity": "moderate", "fixAvailable": true}},'
        ' "metadata": {"vulnerabilities": {"total": 1, "moderate": 1, "high": 0, "critical": 0}}}'
    )

    @pytest.fixture(autouse=True)
    def _npm_on_path(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Pin npm's location so these tests mean the same with or without npm installed."""
        import scripts.audit_hardening as ah

        monkeypatch.setattr(ah.shutil, "which", lambda _name: "/usr/bin/npm")
        monkeypatch.setattr(ah, "NOT_RUN", [])

    def _make_frontend(self, tmp_path: Path) -> Path:
        fdir = tmp_path / "frontend"
        fdir.mkdir()
        (fdir / "package.json").write_text('{"name": "test"}')
        (fdir / "node_modules").mkdir()
        return fdir

    def test_skip_when_no_package_json(self, tmp_path: Path) -> None:
        assert check_npm_audit(tmp_path / "nonexistent") == []

    def test_skip_when_no_node_modules(self, tmp_path: Path) -> None:
        fdir = tmp_path / "frontend"
        fdir.mkdir()
        (fdir / "package.json").write_text('{"name": "test"}')
        assert check_npm_audit(fdir) == []

    def test_pass_when_clean(self, tmp_path: Path, mocker) -> None:  # type: ignore[no-untyped-def]
        fdir = self._make_frontend(tmp_path)
        mocker.patch(
            "subprocess.run",
            return_value=mocker.Mock(returncode=0, stdout=self._CLEAN_JSON, stderr=""),
        )
        assert check_npm_audit(fdir) == []

    def test_fail_with_high_severity(self, tmp_path: Path, mocker) -> None:  # type: ignore[no-untyped-def]
        fdir = self._make_frontend(tmp_path)
        mocker.patch(
            "subprocess.run",
            return_value=mocker.Mock(returncode=1, stdout=self._HIGH_VULN_JSON, stderr=""),
        )
        failures = check_npm_audit(fdir)
        assert any("Task 8" in f for f in failures)
        assert any("lodash" in f for f in failures)
        assert any("high" in f for f in failures)

    def test_fail_with_moderate_severity(self, tmp_path: Path, mocker) -> None:  # type: ignore[no-untyped-def]
        fdir = self._make_frontend(tmp_path)
        mocker.patch(
            "subprocess.run",
            return_value=mocker.Mock(returncode=1, stdout=self._MOD_VULN_JSON, stderr=""),
        )
        failures = check_npm_audit(fdir)
        assert any("Task 8" in f for f in failures)
        assert any("moderate" in f for f in failures)

    def test_skip_on_file_not_found(self, tmp_path: Path, mocker) -> None:  # type: ignore[no-untyped-def]
        fdir = self._make_frontend(tmp_path)
        mocker.patch("subprocess.run", side_effect=FileNotFoundError)
        assert check_npm_audit(fdir) == []


# ── Scans that could not run, accepted risks, environment, console ──


class TestNotRunAndAcceptedRisks:
    _TWO = ('{"vulnerabilities": {"braces": {"severity": "high", "fixAvailable": true},'
            ' "vitest": {"severity": "critical", "fixAvailable": true}}}')

    @pytest.fixture(autouse=True)
    def _fresh(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import scripts.audit_hardening as ah

        monkeypatch.setattr(ah, "NOT_RUN", [])

    def _frontend(self, tmp_path: Path) -> Path:
        fdir = tmp_path / "frontend"
        (fdir / "node_modules").mkdir(parents=True, exist_ok=True)
        (fdir / "package.json").write_text("{}")
        return fdir

    def test_npm_found_through_path_lookup_so_windows_npm_cmd_runs(
        self, tmp_path: Path, mocker,  # type: ignore[no-untyped-def]
    ) -> None:
        import scripts.audit_hardening as ah

        mocker.patch.object(ah.shutil, "which", return_value=r"C:\node\npm.cmd")
        run = mocker.patch("subprocess.run", return_value=mocker.Mock(returncode=0, stdout="{}"))
        check_npm_audit(self._frontend(tmp_path))
        assert run.call_args.args[0][0] == r"C:\node\npm.cmd"

    def test_missing_npm_is_not_run_not_a_pass(self, tmp_path: Path, mocker) -> None:  # type: ignore[no-untyped-def]
        import scripts.audit_hardening as ah

        mocker.patch.object(ah.shutil, "which", return_value=None)
        assert check_npm_audit(self._frontend(tmp_path)) == []
        assert ah.NOT_RUN == ["Task 8 [npm audit]: not run — npm is not on PATH"]

    def test_a_timeout_is_not_run_not_a_pass(self, tmp_path: Path, mocker) -> None:  # type: ignore[no-untyped-def]
        import subprocess as sp

        import scripts.audit_hardening as ah

        mocker.patch.object(ah.shutil, "which", return_value="npm")
        mocker.patch("subprocess.run", side_effect=sp.TimeoutExpired("npm", 120))
        check_npm_audit(self._frontend(tmp_path))
        assert "timed out" in ah.NOT_RUN[0]

    def test_not_run_scans_fail_under_ci_only(self, capsys: pytest.CaptureFixture[str]) -> None:
        import scripts.audit_hardening as ah

        ah.NOT_RUN.append("Task 7 [pip-audit]: not run — offline")
        assert ah.report_not_run({}) == []
        assert ah.report_not_run({"CI": "true"}) == [
            "Task 7 [pip-audit]: not run — offline (CI requires every scan to run)"]
        assert "Not run — not a pass" in capsys.readouterr().out

    def test_an_accepted_risk_is_skipped_until_its_review_date(
        self, tmp_path: Path, mocker,  # type: ignore[no-untyped-def]
    ) -> None:
        import scripts.audit_hardening as ah

        mocker.patch.object(ah.shutil, "which", return_value="npm")
        mocker.patch("subprocess.run", return_value=mocker.Mock(returncode=1, stdout=self._TWO))
        accepted = {"braces": ("build-time only", "2026-12-31")}
        before = check_npm_audit(self._frontend(tmp_path), accepted, today="2026-10-07")
        assert [f for f in before if "braces" in f] == []
        assert any("vitest" in f and "critical" in f for f in before)
        after = check_npm_audit(self._frontend(tmp_path), accepted, today="2027-01-01")
        assert any("braces" in f and "due for review on 2026-12-31" in f for f in after)

    def test_accepted_risks_need_a_package_reason_and_review_date(self) -> None:
        import scripts.audit_hardening as ah

        toml = (
            "[tool.cradle.audit]\n"
            "accepted_npm = [\n"
            '  { package = "braces", reason = "build-time only", review_by = "2026-12-31" },\n'
            '  { package = "nodate", reason = "no review date" },\n'
            '  { package = "", reason = "blank", review_by = "2026-12-31" },\n'
            "]\n"
        )
        assert ah.accepted_npm_risks(toml) == {"braces": ("build-time only", "2026-12-31")}
        assert ah.accepted_npm_risks("not toml [") == {}
        assert ah.accepted_npm_risks("") == {}

    def test_the_shipped_accepted_risks_are_reviewable(self) -> None:
        import scripts.audit_hardening as ah

        shipped = ah.accepted_npm_risks((Path(ah.BACKEND) / "pyproject.toml").read_text("utf-8"))
        assert shipped, "the Tailwind v3 chain is accepted in pyproject.toml"
        for package, (reason, review_by) in shipped.items():
            assert len(reason) > 10 and len(review_by) == 10, package


def test_ci_settings_come_from_the_environment_over_dotenv() -> None:
    import scripts.audit_hardening as ah

    merged = ah.effective_env_content(
        "FABRIC_STRATEGY=single\nOTHER=1\n",
        {"FABRIC_STRATEGY": "per-user", "ANTHROPIC_API_KEY": "k", "HOME": "/root"})
    env = ah._parse_env_vars(merged)
    assert env["FABRIC_STRATEGY"] == "per-user" and env["ANTHROPIC_API_KEY"] == "k"
    assert "HOME" not in env and env["OTHER"] == "1"


def test_audit_output_survives_a_cp1252_console(monkeypatch: pytest.MonkeyPatch) -> None:
    import io

    import scripts.audit_hardening as ah

    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(ah.sys, "stdout", stream)
    ah.utf8_output()
    print("  ✗ Task 8", file=stream)
    stream.flush()
    assert "✗".encode() in stream.buffer.getvalue()  # type: ignore[attr-defined]
