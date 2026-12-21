"""Tests for ``make audit`` Task 10 — frontend conformance (scripts/audit_frontend.py).

Each rule fails on a screen that goes around its building block and passes on
one that uses it. Files are keyed as the audit reads them, under frontend/src.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.audit_frontend import check, opt_outs, run
from scripts.audit_hardening import _read_dir

NL = chr(10)

SRC = "frontend/src/"
VE = ('import type { Item } from "../types/inbox";\n'      # switches F7-F11 on
      'import type { Limit } from "../types/org";\n')
AUTHZ = 'import type { Group } from "../types/authz";\n'   # switches F4–F6 on
ROUTER_OK = "<SeatGate><Routes><Route path='/' element={<RequireAuth><Home /></RequireAuth>} /></Routes></SeatGate>"


def _rules(files: dict[str, str]) -> list[str]:
    return [f.split(" ")[2] for f in check({SRC + k: v for k, v in files.items()})[0]]


# ── Always on ────────────────────────────────────────────────────────

@pytest.mark.parametrize(("rule", "bad", "good"), [
    ("F1", 'const r = await fetch("/api/admin/groups", { headers });',
     'return apiRequest<Group[]>("/api/admin/groups", {}, token);'),
    ("F1", "await fetch(`/api/inbox/${id}`)", "await apiRequest(`/api/inbox/${id}`, {}, token)"),
    ("F2", 'if (err.detail === "you hold several seats — choose one to act in") pick();',
     "if (isSeatRequired(err)) pick();"),
    ("F2", 'if (error.message.includes("409")) retry();', "if (isApiError(error) && error.status === 409) retry();"),
    ("F2", "if (/beyond your reach/.test(err.detail)) warn();", "if (err.code === 'seat_required') warn();"),
])
def test_always_on_rules(rule: str, bad: str, good: str) -> None:
    assert _rules({"pages/Groups/api.ts": bad}) == [rule]
    assert _rules({"pages/Groups/api.ts": good}) == []


def test_f3_error_text_is_rendered_only_by_refusal() -> None:
    bad = "return <p className='error'>{mutation.error?.detail}</p>;"
    assert _rules({"pages/Groups/GroupForm.tsx": bad}) == ["F3"]
    assert _rules({"pages/Groups/GroupForm.tsx": "return <Refusal error={mutation.error} />;"}) == []
    assert _rules({"pages/Groups/api.ts": "const text = err.detail;"}) == []  # not rendered


def test_the_building_blocks_and_tests_are_not_screens() -> None:
    blocks = {
        "lib/refusal.ts": 'if (error.detail === "not permitted") return "x";',
        "lib/api.ts": 'const res = await fetch("/api/health");',
        "components/Refusal.tsx": "<p>{error.detail}</p>",
        "pages/Groups/Groups.test.tsx": 'await fetch("/api/admin/groups");',
        "components/ui/Alert/Alert.tsx": "<p>{x.detail}</p>",
    }
    assert _rules(blocks) == []


def test_comments_do_not_count_but_urls_in_strings_do_not_confuse() -> None:
    files = {"pages/Help.tsx": '// fetch("/api/admin/groups") was the old way\n'
                               '/* <p>{err.detail}</p> */\n'
                               'const doc = "https://example.com/api";'}
    assert _rules(files) == []


# ── Authorization screens: F4–F6 ─────────────────────────────────────

def test_f4_capabilities_are_read_only_through_use_can() -> None:
    bad = AUTHZ + "const { data } = useEntitlements();\nconst admin = data?.capabilities.includes('authz_group:create');"
    assert _rules({"pages/Admin/Toolbar.tsx": bad}) == ["F4"]
    good = AUTHZ + "const canCreate = useCan('authz_group:create');"
    assert _rules({"pages/Admin/Toolbar.tsx": good}) == []
    # a group's own capability list is data, not the caller's entitlements
    assert _rules({"pages/Admin/Group.tsx": AUTHZ + "const has = group.capabilities.includes(key);"}) == []


def test_f5_guarded_routes_are_wrapped_in_require_capability() -> None:
    bad = AUTHZ + ROUTER_OK.replace("</Routes>", "<Route path='/admin/groups' element={<Groups />} /></Routes>")
    assert _rules({"App.tsx": bad}) == ["F5"]
    good = AUTHZ + ROUTER_OK.replace("</Routes>", "<Route path='/admin/groups' element={<RequireCapability capability='authz_group:list'><Groups /></RequireCapability>} /></Routes>")
    assert _rules({"App.tsx": good}) == []
    objects = AUTHZ + "const routes = [{ path: '/admin', element: <Admin /> }, { path: '/', element: <Home /> }];"
    assert _rules({"router.tsx": objects}) == ["F5", "F7"]  # and outside any SeatGate


def test_f6_access_writes_go_through_use_access_mutation() -> None:
    api = AUTHZ + "export const grant = (g: string, c: string, t: string) => apiRequest(`/api/admin/groups/${g}/capabilities/${c}`, { method: 'PUT' }, t);"
    bad_hooks = "import { grant } from './api';\nexport const useGrant = () => useMutation({ mutationFn: grant });"
    assert _rules({"pages/Admin/api.ts": api, "pages/Admin/hooks.ts": bad_hooks}) == ["F6"]
    good_hooks = "import { grant } from './api';\nexport const useGrant = () => useAccessMutation(grant, { invalidate: [['authz']] });"
    assert _rules({"pages/Admin/api.ts": api, "pages/Admin/hooks.ts": good_hooks}) == []
    reads = "import { listGroups } from './queries';\nexport const useX = () => useMutation({ mutationFn: listGroups });"
    assert _rules({"pages/Admin/queries.ts": AUTHZ + "apiRequest('/api/admin/groups', {}, t)",
                   "pages/Admin/hooks.ts": reads}) == []


# ── Virtual employee screens: F7–F11 ─────────────────────────────────

def test_f7_signed_in_routes_sit_inside_the_seat_gate() -> None:
    router = "<Routes><Route path='/' element={<RequireAuth><Home /></RequireAuth>} /></Routes>"
    assert _rules({"App.tsx": router, "pages/Inbox.tsx": VE}) == ["F7"]
    assert _rules({"App.tsx": ROUTER_OK, "pages/Inbox.tsx": VE}) == []


GUARDED_INBOX = "<RequireCapability capability='inbox:list'><Inbox /></RequireCapability>"


def test_f7_checks_each_guarded_route_not_just_that_a_gate_exists() -> None:
    gated = "<Route path='/' element={<SeatGate><Home /></SeatGate>} />"
    outside = f"<Route path='/inbox' element={{{GUARDED_INBOX}}} />"
    assert _rules({"App.tsx": VE + f"<Routes>{gated}{outside}</Routes>"}) == ["F7"]


def test_a_guard_on_a_parent_route_or_around_the_routes_counts() -> None:
    layout = ("<Routes><Route element={<RequireAuth><SeatGate><RequireCapability capability='inbox:list'>"
              "<Layout /></RequireCapability></SeatGate></RequireAuth>}>"
              "<Route path='/inbox' element={<Inbox />} /><Route path='/inbox/:id' element={<Item />} />"
              "</Route></Routes>")
    assert _rules({"App.tsx": VE + layout}) == []
    after = layout + "<Route path='/process' element={<Map />} />"  # outside the layout
    assert _rules({"App.tsx": VE + after.replace("</Routes>", "") + "</Routes>"}) == ["F5", "F7"]
    wrapped = f"<SeatGate><Routes><Route path='/inbox' element={{{GUARDED_INBOX}}} /></Routes></SeatGate>"
    assert _rules({"App.tsx": VE + wrapped}) == []


def test_f9_ignores_kinds_other_types_share() -> None:
    shared = VE + "const up = edge.kind === 'limit';\nconst warn = item.kind === 'budget';"
    assert _rules({"App.tsx": ROUTER_OK, "pages/Process/Map.tsx": shared}) == []
    assert _rules({"App.tsx": ROUTER_OK, "pages/Agent/Setup.tsx": VE + "if (p.kind === 'subscribe') x();"}) == ["F9"]


def test_f4_runs_without_admin_screens_and_f6_for_agent_screens() -> None:
    reads = "const { data } = useEntitlements();\nconst ok = data?.capabilities.some((c) => c.startsWith('org_'));"
    assert _rules({"pages/Home.tsx": reads}) == ["F4"]
    api = VE + "export const give = (s: string, c: string, t: string) => apiRequest(`/api/org/agents/${s}/delegations/${c}`, { method: 'PUT' }, t);"
    hooks = "import { give } from './api';\nexport const useGive = () => useMutation({ mutationFn: give });"
    assert _rules({"App.tsx": ROUTER_OK, "pages/Agent/api.ts": api, "pages/Agent/hooks.ts": hooks}) == ["F6"]


def test_the_proposal_card_is_a_building_block() -> None:
    card = "switch (p.kind) { case 'delegate': return 1; case 'ask_first': return 2; }"
    assert _rules({"App.tsx": ROUTER_OK, "components/ProposalCard.tsx": VE + card}) == []


@pytest.mark.parametrize(("rule", "path", "bad", "good"), [
    ("F8", "pages/Inbox/api.ts", "apiRequest(`/api/inbox/${id}/decision`, { method: 'POST' }, t)",
     "const decide = useDecideItem(id);"),
    ("F8", "pages/Inbox/api.ts", "apiRequest(base + '/messages', { method: 'POST' }, t)",
     "const send = useSendMessage(id);"),
    ("F9", "pages/Agent/Setup.tsx", "if (p.kind === 'delegate') grantAll(p);",
     "await apply.mutateAsync(confirmed);"),
    ("F9", "pages/Agent/Setup.tsx", "switch (p.kind) { case 'ask_first': break; }", "const talk = useConverse(id);"),
    ("F10", "pages/Agent/Limits.tsx", "<td>{limit.condition}</td>",
     "<td><RuleText sentence={limit.description} expression={limit.condition} /></td>"),
    ("F10", "pages/Agent/Wakes.tsx", "<code>{sub.filter}</code>",
     "<RuleText sentence={sub.filter_description} expression={sub.filter} />"),
    ("F11", "pages/Process/History.tsx", "<Link to={`/process/cases/${step.case}`}>{step.case}</Link>",
     "<CaseRef caseRef={step.case} />"),
])
def test_virtual_employee_rules(rule: str, path: str, bad: str, good: str) -> None:
    assert _rules({"App.tsx": ROUTER_OK, path: VE + bad}) == [rule]
    assert _rules({"App.tsx": ROUTER_OK, path: VE + good}) == []


def test_f5_also_guards_the_virtual_employee_prefixes() -> None:
    router = ROUTER_OK.replace("</Routes>", "<Route path='/inbox' element={<Inbox />} /></Routes>")
    assert _rules({"App.tsx": VE + router}) == ["F5"]


# ── Activation, opt-outs, configuration ──────────────────────────────

def test_a_project_without_either_ui_runs_only_the_always_on_rules() -> None:
    files = {"App.tsx": "<Routes><Route path='/admin' element={<Admin />} /></Routes>",
             "pages/Notes.tsx": "<p>{note.condition}</p>"}
    assert _rules(files) == []


def test_an_opt_out_with_a_reason_is_honoured_and_reported() -> None:
    files = {SRC + "pages/Legacy.ts": "// conformance-ignore F1: the export download streams a file, not JSON\n"
                                      "const r = await fetch('/api/admin/export');"}
    failures, notes = check(files)
    assert failures == []
    assert len(notes) == 1 and "F1" in notes[0] and "streams a file" in notes[0]
    assert "pages/Legacy.ts:2" in notes[0]


def test_an_opt_out_without_a_reason_or_for_another_rule_does_not_count() -> None:
    no_reason = {SRC + "pages/Legacy.ts": "const r = await fetch('/api/x'); // conformance-ignore F1"}
    failures, notes = check(no_reason)
    assert len(failures) == 1 and "has no reason" in failures[0] and notes == []
    wrong_rule = {SRC + "pages/Legacy.ts": "// conformance-ignore F2: reason\nconst r = await fetch('/api/x');"}
    assert len(check(wrong_rule)[0]) == 1


def test_a_failure_names_the_rule_the_line_and_the_guide() -> None:
    [failure] = check({SRC + "pages/A.ts": "\n\nawait fetch('/api/admin/groups')"})[0]
    assert failure.startswith("Task 10 F1 [frontend/src/pages/A.ts:3]")
    assert "docs/guides/FRONTEND-CONFORMANCE.md#f1" in failure


def test_guarded_prefixes_come_from_conformance_json(tmp_path: Path) -> None:
    (tmp_path / "conformance.json").write_text(json.dumps({"guardedPrefixes": ["/staff/"]}))
    files = {SRC + "App.tsx": AUTHZ + ROUTER_OK.replace(
        "</Routes>", "<Route path='/staff/rota' element={<Rota />} /><Route path='/admin' element={<A />} /></Routes>")}
    # /admin is no longer guarded here, so neither F5 nor F7 looks at it
    failures = run(files, tmp_path)
    assert len(failures) == 1 and "/staff/rota" in failures[0]
    assert opt_outs(files, tmp_path) == []


def test_windows_paths_are_read_like_posix_ones() -> None:
    assert len(check({"frontend\\src\\pages\\A.ts": "await fetch('/api/x')"})[0]) == 1


def test_cradles_own_frontend_conforms() -> None:
    """No failures. Opt-outs are allowed: a project's screens may carry
    ``conformance-ignore`` comments with reasons, and the audit counts those as
    conforming (the pilot's F31)."""
    root = Path(__file__).resolve().parents[2]
    files = _read_dir(root / "frontend" / "src", ".ts", ".tsx")
    assert files
    failures, _opted_out = check(files)
    assert failures == []


# -- Domain words are not rules (found by the acceptance build) ----------

def test_domain_fields_named_like_the_rules_are_left_alone() -> None:
    clinic = {
        "App.tsx": ROUTER_OK,
        "pages/Inbox.tsx": 'import type { Item } from "../types/inbox";' + NL,  # the UI is in play
        "pages/Patients/Patient.tsx": "<td>{patient.condition}</td><p>{order.detail}</p>",
        "pages/Legal/Cases.tsx": "<Link to={`/legal/cases/${id}`}>{id}</Link>",
        "pages/Chat/api.ts": "apiRequest('/api/chat/messages', {}, t)",
        "pages/Toast.tsx": "if (toast.message === 'saved') close();",
        "pages/Process/api.ts": "apiRequest(`/api/process/cases/${ref}`, {}, t)",
    }
    assert _rules(clinic) == []


@pytest.mark.parametrize("route", [
    '<Route path="/process/cases/:caseRef" element={<CaseView />} />',
    "<Route path={'/process/cases/:caseRef'} element={<CaseView />} />",
    "{ path: `/process/cases/:caseRef`, element: <CaseView /> },",
])
def test_f11_lets_the_case_page_be_registered(route: str) -> None:
    """Every project builds the page CaseRef links to (the pilot's F32)."""
    assert "F11" not in _rules({"App.tsx": ROUTER_OK, "pages/Routes.tsx": VE + route})
    link = route + " <Link to={`/process/cases/${c}`}>{c}</Link>"  # a link beside it still counts
    assert "F11" in _rules({"App.tsx": ROUTER_OK, "pages/Routes.tsx": VE + link})


@pytest.mark.parametrize(("rule", "path", "bad"), [
    ("F1", "pages/A/api.ts", "await fetch(`${base}/api/inbox`)"),
    ("F2", "pages/A/A.tsx", "if (err.detail.toLowerCase().includes('reach')) x();"),
    ("F2", "pages/A/A.tsx", "switch (error.detail) { default: }"),
    ("F3", "pages/A/A.tsx", "<p>{mutation.error?.message}</p>"),
    ("F11", "pages/A/A.ts", "navigate(`/process/cases/${c}`)"),
])
def test_ways_round_a_rule_that_are_still_caught(rule: str, path: str, bad: str) -> None:
    assert rule in _rules({"App.tsx": ROUTER_OK, path: VE + bad})
