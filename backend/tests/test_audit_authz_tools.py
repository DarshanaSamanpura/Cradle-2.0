"""Tests for scripts/audit_authz_tools.py — Task 9f, every tool is a capability.

Each case is shown failing on a deliberately broken fixture and passing on a
correct one, in the style of tests/test_audit_authz.py.
"""

from __future__ import annotations

import textwrap

from scripts import audit_authz
from scripts.audit_authz_tools import check_tools_are_capabilities

SERVICE = "backend/agent/services/payroll/commands.py"
SERVICE_INIT = "backend/agent/services/payroll/__init__.py"
TOOLS = "backend/agent/tools.py"
TOOLKIT = "backend/agent/toolkits/payroll.py"


def _src(code: str) -> str:
    return textwrap.dedent(code).lstrip()


GUARDED = _src('''
    from agent.authz import Principal, requires

    @requires("payroll:run", risk="irreversible")
    def run_payroll(principal: Principal, period: str) -> dict:
        """Run payroll."""
        return {}

    def unguarded(principal: Principal) -> dict:
        return {}
''')


def _check(files: dict[str, str], pyproject: str = "") -> list[str]:
    return check_tools_are_capabilities({SERVICE: GUARDED, **files}, pyproject)


def _custom_tool(handler_import: str, handler: str, name: str = "payroll_run") -> str:
    return _src(f'''
        {handler_import}
        from agent.tools import CustomTool, register_tool

        register_tool(CustomTool(name="{name}", description="Run payroll.", handler={handler}))
    ''')


def test_a_custom_tool_whose_handler_is_a_capability_passes() -> None:
    toolkit = _custom_tool("from agent.services.payroll.commands import run_payroll", "run_payroll")
    assert _check({TOOLKIT: toolkit}) == []


def test_a_handler_re_exported_through_a_package_is_followed() -> None:
    init = "from agent.services.payroll.commands import run_payroll\n"
    toolkit = _custom_tool("from agent.services.payroll import run_payroll", "run_payroll")
    assert _check({SERVICE_INIT: init, TOOLKIT: toolkit}) == []


def test_a_capability_declared_in_the_toolkit_itself_passes() -> None:
    toolkit = _src('''
        from agent.authz import Principal, requires
        from agent.tools import CustomTool, register_tool

        @requires("payslip:read_pdf", risk="read")
        def read_payslip_pdf(principal: Principal, upload_id: str) -> dict:
            """Read a payslip PDF."""
            return {}

        register_tool(CustomTool("payslip_read", "Read a payslip.", read_payslip_pdf))
    ''')
    assert _check({TOOLKIT: toolkit}) == []


def test_a_handler_without_requires_fails() -> None:
    toolkit = _custom_tool("from agent.services.payroll.commands import unguarded", "unguarded")
    [failure] = _check({TOOLKIT: toolkit})
    assert failure.startswith("Task 9f: agent/toolkits/payroll.py:4 tool 'payroll_run'")


def test_a_lambda_or_unresolvable_handler_fails_closed() -> None:
    lam = _custom_tool("", "lambda **_: {}")
    unknown = _custom_tool("from somewhere_else import thing", "thing")
    assert len(_check({TOOLKIT: lam})) == 1
    assert len(_check({TOOLS: unknown})) == 1


def test_a_listed_memory_tool_is_exempt() -> None:
    toolkit = _custom_tool("", "lambda **_: {}", name="memory_tag")
    pyproject = '[tool.cradle.authz]\nmemory_tools = ["memory_tag"]\n'
    assert _check({TOOLKIT: toolkit}, pyproject) == []
    assert len(_check({TOOLKIT: toolkit})) == 1, "a memory_ prefix alone is not an exemption"


def test_a_base_tool_must_call_a_capability_from_execute() -> None:
    good = _src('''
        from hippodb_agent import BaseTool
        from agent.services.payroll.commands import run_payroll

        class RunPayroll(BaseTool):
            name = "payroll_run"

            async def execute(self, inp: dict) -> dict:
                return run_payroll(self.principal, inp["period"])
    ''')
    bad = good.replace("run_payroll(self.principal", "unguarded(self.principal").replace(
        "import run_payroll", "import unguarded")
    assert _check({TOOLKIT: good}) == []
    [failure] = _check({TOOLKIT: bad})
    assert "'payroll_run' never calls a @requires function" in failure


def test_base_tools_outside_toolkits_are_not_this_checks_business() -> None:
    """memory_anchor is a BaseTool in agent/memory_anchor.py — a memory tool."""
    anchor = _src('''
        from hippodb_agent import BaseTool

        class MemoryAnchor(BaseTool):
            name = "memory_anchor"

            async def execute(self, inp: dict) -> dict:
                return {}
    ''')
    assert _check({"backend/agent/memory_anchor.py": anchor}) == []


def test_9f_runs_as_part_of_task_9() -> None:
    toolkit = _custom_tool("from agent.services.payroll.commands import unguarded", "unguarded")
    assert any(f.startswith("Task 9f") for f in audit_authz.run({SERVICE: GUARDED, TOOLKIT: toolkit}))
