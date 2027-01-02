"""The operation catalog against contracts/mcp-tools.md: names, descriptions, annotations and the
HTTP call each operation makes."""

import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest
from mcp import Client
from mcp.types import Tool, ToolAnnotations

from agentic_mcp.client import ApiClient
from agentic_mcp.results import SECRET_KEYS, sanitize
from agentic_mcp.server import build_server
from tests.conftest import MockApi

pytestmark = pytest.mark.anyio

READ_TOOLS = {
    "get_current_user",
    "list_projects",
    "get_project",
    "list_project_repositories",
    "list_epics",
    "get_epic",
    "get_epic_report",
    "get_kanban_board",
    "list_epic_cards",
    "get_card",
    "list_card_runs",
    "get_card_chain",
    "get_card_logs",
    "list_agents",
    "list_agent_tags",
    "get_agent",
    "list_models",
    "get_pipeline",
    "list_boards",
    "get_global_settings",
    "get_card_handoff",
    "list_repo_templates",
    "list_agent_actions",
}
EPIC_TOOLS = {
    "create_epic",
    "archive_epic",
    "start_technical_refinement",
    "send_technical_message",
    "answer_technical_questions",
    "close_technical_refinement",
    "submit_technical_review",
    "approve_epic",
    "retry_epic_preparation",
    "generate_epic_cards_for_changes",
    "start_complementary_round",
    "cancel_complementary_round",
    "confirm_technical_changes",
}
KANBAN_TOOLS = {
    "create_card",
    "update_card",
    "delete_card",
    "move_card",
    "set_card_agentic_execution",
    "run_card",
    "retry_card",
    "cancel_card",
    "archive_card",
    "restart_card_agent",
    "stop_card_agent",
    "run_card_agent",
    "update_card_handoff",
}
CONFIG_TOOLS = {
    "create_project",
    "create_project_from_template",
    "update_project",
    "add_project_repository",
    "update_project_repository",
    "unlink_project_repository",
    "create_agent",
    "update_agent",
    "delete_agent",
    "create_agent_tag",
    "update_agent_tag",
    "delete_agent_tag",
    "set_pipeline",
    "set_column_auto_advance",
    "set_board_default_repository",
    "set_board_column_roles",
}
DISCOVER_READ_TOOLS = {"list_ideas", "get_idea", "get_idea_file"}
DISCOVER_TOOLS = DISCOVER_READ_TOOLS | {
    "create_idea",
    "update_idea_text",
    "update_idea_title",
    "add_idea_files",
    "get_idea_file",
    "delete_idea_file",
    "add_idea_link",
    "delete_idea_link",
    "start_idea_refinement",
    "send_idea_message",
    "answer_idea_questions",
    "cancel_idea_turn",
    "close_idea",
    "confirm_idea",
    "discard_idea",
}
NOTES_READ_TOOLS = {"list_notes", "get_note"}
NOTES_TOOLS = NOTES_READ_TOOLS | {"create_note", "update_note", "archive_note", "reopen_note"}
DESTRUCTIVE_TOOLS = {
    "archive_epic",
    "delete_agent",
    "delete_agent_tag",
    "delete_card",
    "discard_idea",
    "delete_idea_file",
    "delete_idea_link",
}
OUT_OF_SCOPE = {"delete_epic", "unarchive_epic", "rotate_runner_token", "delete_project", "delete_note"}
# Removed by feature 029 with the delivery phases.
REMOVED = {
    "list_deliveries",
    "get_delivery",
    "get_delivery_report",
    "list_phase_runs",
    "list_delivery_cards",
    "get_phases",
    "create_delivery",
    "update_phase_content",
    "approve_phase",
    "advance_delivery",
    "run_phase_pipeline",
    "archive_delivery",
    "update_phases",
}

# Rough check that a text is Portuguese: accents or frequent short words.
PORTUGUESE = re.compile(r"[ãõçáéíóúâêô]|\b(de|do|da|dos|das|para|com|uma?|não|que)\b", re.IGNORECASE)

P, E, C, A, I, M, N = "p1", "e1", "c1", "a1", "i1", "m1", "n1"
TEMPLATE_ID = "3f2a1b4c-5d6e-4f70-8a9b-0c1d2e3f4a5b"


@dataclass
class Call:
    tool: str
    arguments: dict[str, Any]
    method: str
    path: str
    params: dict[str, str] = field(default_factory=dict)
    body: Any = None
    # What the mock API answers on this route (lists for the paginated operations).
    response: Any = field(default_factory=dict)
    # Other requests the operation makes first or after (board and card resolution), with their answers.
    prior: dict[str, Any] = field(default_factory=dict)


BOARDS = {f"GET /projects/{P}/boards": [{"id": "b1", "is_default": True}]}


READ_CALLS = [
    Call("get_current_user", {}, "GET", "/me"),
    Call("list_projects", {}, "GET", "/projects", response=[]),
    Call("get_project", {"project_id": P}, "GET", f"/projects/{P}"),
    Call("list_project_repositories", {"project_id": P}, "GET", f"/projects/{P}/repositories", response=[]),
    Call("get_global_settings", {}, "GET", "/settings"),
    Call("list_agent_actions", {}, "GET", "/agent-actions"),
    Call("list_epics", {"project_id": P}, "GET", f"/projects/{P}/epics", response=[]),
    Call("list_epics", {"project_id": P, "archived": True}, "GET", f"/projects/{P}/epics/archived", response=[]),
    Call("get_epic", {"project_id": P, "epic_id": E}, "GET", f"/projects/{P}/epics/{E}"),
    Call("get_epic_report", {"project_id": P, "epic_id": E}, "GET", f"/projects/{P}/epics/{E}/report"),
    Call("get_kanban_board", {"project_id": P}, "GET", f"/projects/{P}/board", response=[]),
    Call(
        "get_kanban_board",
        {"project_id": P, "epic_id": E, "column": "doing"},
        "GET",
        f"/projects/{P}/board",
        params={"epic_id": E},
        response=[],
    ),
    Call(
        "get_kanban_board",
        {"project_id": P, "standalone": True, "include_archived": True},
        "GET",
        f"/projects/{P}/board",
        params={"standalone": "true", "include_archived": "true"},
        response=[],
    ),
    Call(
        "list_epic_cards",
        {"epic_id": E},
        "GET",
        f"/epics/{E}/cards",
        params={"include_archived": "true"},
        response=[],
    ),
    Call(
        "list_epic_cards",
        {"epic_id": E, "include_archived": False},
        "GET",
        f"/epics/{E}/cards",
        params={"include_archived": "false"},
        response=[],
    ),
    Call("get_card", {"card_id": C}, "GET", f"/cards/{C}"),
    Call("list_card_runs", {"card_id": C}, "GET", f"/cards/{C}/runs", response=[]),
    Call("get_card_chain", {"card_id": C}, "GET", f"/cards/{C}/chain", response={"steps": []}),
    Call("get_card_logs", {"card_id": C}, "GET", f"/cards/{C}/logs", params={"limit": "2000"}, response=[]),
    Call(
        "get_card_logs",
        {"card_id": C, "job_id": "j1"},
        "GET",
        f"/cards/{C}/logs",
        params={"limit": "2000", "job_id": "j1"},
        response=[],
    ),
    Call("list_agent_tags", {}, "GET", "/agent-tags", response=[]),
    Call("list_agents", {"project_id": P}, "GET", f"/projects/{P}/agents", response=[]),
    Call(
        "list_agents",
        {"project_id": P, "scope": "global", "q": "dev", "tag_ids": ["t1"], "tag_mode": "or"},
        "GET",
        f"/projects/{P}/agents",
        params={"scope": "global", "q": "dev", "tag_ids": "t1", "tag_mode": "or"},
        response=[],
    ),
    Call(
        "list_agents",
        {"project_id": P, "untagged": True},
        "GET",
        f"/projects/{P}/agents",
        params={"untagged": "true"},
        response=[],
    ),
    Call("get_agent", {"project_id": P, "agent_id": A}, "GET", f"/projects/{P}/agents/{A}"),
    Call("list_models", {}, "GET", "/models", response=[]),
    Call(
        "get_pipeline",
        {"project_id": P},
        "GET",
        f"/projects/{P}/pipeline",
        prior={**BOARDS, "GET /boards/b1/pipeline": {"columns": {}}, "GET /boards/b1/columns": {"columns": []}},
    ),
    Call(
        "get_pipeline",
        {"project_id": P, "board_id": "SPEC"},
        "GET",
        "/boards/b2/columns",
        response={"columns": [{"key": "doing", "name": "Doing", "auto_advance": True}]},
        prior={
            f"GET /projects/{P}/pipeline": {},
            f"GET /projects/{P}/boards/by-prefix/SPEC": {"id": "b2"},
            "GET /boards/b2/pipeline": {"columns": {"doing": []}},
        },
    ),
    Call("list_boards", {"project_id": P}, "GET", f"/projects/{P}/boards", response=[]),
    Call(
        "get_kanban_board",
        {"project_id": P, "board_id": "SPEC"},
        "GET",
        f"/projects/{P}/board",
        params={"board_id": "b2"},
        response=[],
        prior={f"GET /projects/{P}/boards/by-prefix/SPEC": {"id": "b2"}, "GET /boards/b2/columns": {"columns": []}},
    ),
    Call(
        "get_card",
        {"card_id": "SPEC-7", "project_id": P},
        "GET",
        "/cards/c7",
        prior={f"GET /projects/{P}/cards/by-key/SPEC-7": {"id": "c7"}},
    ),
]
EPIC_CALLS = [
    Call("retry_epic_preparation", {"project_id": P, "epic_id": E}, "POST", f"/projects/{P}/epics/{E}/prepare/retry"),
    Call(
        "generate_epic_cards_for_changes", {"project_id": P, "epic_id": E}, "POST", f"/projects/{P}/epics/{E}/cards/generate"
    ),
    Call(
        "create_epic",
        {"project_id": P, "title": "Auth", "objective": "Login com GitHub", "prd": "# PRD"},
        "POST",
        f"/projects/{P}/epics",
        body={"title": "Auth", "objective": "Login com GitHub", "prd": "# PRD"},
    ),
    Call("create_epic", {"project_id": P, "title": "Auth"}, "POST", f"/projects/{P}/epics", body={"title": "Auth"}),
    Call(
        "create_epic",
        {"project_id": P, "title": "Auth", "board_id": "b1"},
        "POST",
        f"/projects/{P}/epics",
        body={"title": "Auth", "board_id": "b1"},
    ),
    Call(
        "archive_epic",
        {"project_id": P, "epic_id": E, "reason": "Substituído", "confirm": True},
        "POST",
        f"/projects/{P}/epics/{E}/archive",
        body={"reason": "Substituído"},
    ),
    Call(
        "start_technical_refinement",
        {"project_id": P, "epic_id": E},
        "POST",
        f"/projects/{P}/epics/{E}/technical/start",
    ),
    Call(
        "send_technical_message",
        {"project_id": P, "epic_id": E, "text": "Use OAuth"},
        "POST",
        f"/ideas/{I}/messages",
        body={"text": "Use OAuth"},
        prior={f"GET /projects/{P}/epics/{E}": {"technical_conversation_id": I}},
    ),
    Call(
        "answer_technical_questions",
        {"project_id": P, "epic_id": E, "answers": [{"index": 0, "selected": ["OAuth"]}]},
        "POST",
        f"/ideas/{I}/answers",
        body={"question_message_id": "q2", "answers": [{"index": 0, "selected": ["OAuth"]}]},
        prior={
            f"GET /projects/{P}/epics/{E}": {"technical_conversation_id": I},
            f"GET /ideas/{I}": {
                "messages": [
                    {"id": "q1", "kind": "questions", "payload": {"answered": True}},
                    {"id": "q2", "kind": "questions", "payload": {"answered": False}},
                ]
            },
        },
    ),
    Call(
        "close_technical_refinement",
        {"project_id": P, "epic_id": E},
        "POST",
        f"/projects/{P}/epics/{E}/technical/close",
    ),
    Call(
        "submit_technical_review",
        {"project_id": P, "epic_id": E, "revision": 2, "items": [{"key": "D2", "comment": "E o refresh?"}, {"key": "D5"}]},
        "POST",
        f"/projects/{P}/epics/{E}/technical/review",
        body={"revision": 2, "items": [{"key": "D2", "comment": "E o refresh?"}, {"key": "D5"}]},
    ),
    Call(
        "start_complementary_round",
        {"project_id": P, "epic_id": E, "objective": "Cobrir exportação"},
        "POST",
        f"/projects/{P}/epics/{E}/technical/complement",
        body={"objective": "Cobrir exportação"},
    ),
    Call(
        "cancel_complementary_round",
        {"project_id": P, "epic_id": E},
        "POST",
        f"/projects/{P}/epics/{E}/technical/complement/cancel",
    ),
    Call(
        "confirm_technical_changes",
        {"project_id": P, "epic_id": E, "revision": 3},
        "POST",
        f"/projects/{P}/epics/{E}/technical/confirm",
        body={"revision": 3},
    ),
    Call(
        "approve_epic",
        {"project_id": P, "epic_id": E, "revision": 2},
        "POST",
        f"/projects/{P}/epics/{E}/approve",
        body={"revision": 2, "board_id": "b1"},
        prior=BOARDS,
    ),
    Call(
        "approve_epic",
        {"project_id": P, "epic_id": E, "revision": 2, "board_id": "SPEC"},
        "POST",
        f"/projects/{P}/epics/{E}/approve",
        body={"revision": 2, "board_id": "b2"},
        prior={f"GET /projects/{P}/boards/by-prefix/SPEC": {"id": "b2"}},
    ),
]
KANBAN_CALLS = [
    Call("create_card", {"project_id": P, "title": "Login"}, "POST", f"/projects/{P}/cards", body={"title": "Login"}),
    Call(
        "create_card",
        {"project_id": P, "title": "Login", "type": "bug"},
        "POST",
        f"/projects/{P}/cards",
        body={"title": "Login", "type": "bug"},
    ),
    Call(
        "create_card",
        {"project_id": P, "title": "Login", "type": None},
        "POST",
        f"/projects/{P}/cards",
        body={"title": "Login"},
    ),
    Call(
        "create_card",
        {"project_id": P, "title": "Login", "board_id": "SPEC"},
        "POST",
        f"/projects/{P}/cards",
        body={"title": "Login", "board_id": "b2"},
        prior={f"GET /projects/{P}/boards/by-prefix/SPEC": {"id": "b2"}},
    ),
    Call(
        "move_card",
        {"card_id": "SPEC-7", "project_id": P, "column": "c_1a2b3c4d"},
        "POST",
        "/cards/c7/move",
        body={"column": "c_1a2b3c4d", "force": False},
        prior={f"GET /projects/{P}/cards/by-key/SPEC-7": {"id": "c7"}},
    ),
    Call(
        "create_card",
        {"project_id": P, "epic_id": E, "title": "Login", "description": "Com GitHub", "board_id": "SPEC"},
        "POST",
        f"/projects/{P}/cards",
        body={"title": "Login", "description": "Com GitHub", "epic_id": E, "board_id": "b2"},
        prior={f"GET /projects/{P}/boards/by-prefix/SPEC": {"id": "b2"}},
    ),
    Call(
        "create_card",
        {"project_id": P, "title": "Parado", "agentic_execution": False},
        "POST",
        f"/projects/{P}/cards",
        body={"title": "Parado", "agentic_execution": False},
    ),
    Call(
        "create_card",
        {"project_id": P, "title": "Login", "github_issue_number": 123},
        "POST",
        f"/projects/{P}/cards",
        body={"title": "Login", "github_issue_number": 123},
    ),
    Call(
        "create_card",
        {"project_id": P, "title": "Login", "github_issue_number": "#123"},
        "POST",
        f"/projects/{P}/cards",
        body={"title": "Login", "github_issue_number": "#123"},
    ),
    Call("update_card", {"card_id": C, "title": "Novo"}, "PATCH", f"/cards/{C}", body={"title": "Novo"}),
    Call(
        "update_card",
        {"card_id": C, "description": "Texto", "epic_id": E},
        "PATCH",
        f"/cards/{C}",
        body={"description": "Texto", "epic_id": E},
    ),
    Call("update_card", {"card_id": C, "type": "bug"}, "PATCH", f"/cards/{C}", body={"type": "bug"}),
    Call(
        "update_card",
        {"card_id": C, "title": "Novo", "type": "study"},
        "PATCH",
        f"/cards/{C}",
        body={"title": "Novo", "type": "study"},
    ),
    Call("update_card", {"card_id": C, "unlink": True}, "PATCH", f"/cards/{C}", body={"epic_id": None}),
    Call(
        "update_card",
        {"card_id": C, "github_issue_number": "https://github.com/acme/demo/issues/42"},
        "PATCH",
        f"/cards/{C}",
        body={"github_issue_number": "https://github.com/acme/demo/issues/42"},
    ),
    Call("update_card", {"card_id": C, "clear_github_issue": True}, "PATCH", f"/cards/{C}", body={"github_issue_number": None}),
    Call(
        "update_card",
        {"card_id": C, "unlink": True, "clear_github_issue": True},
        "PATCH",
        f"/cards/{C}",
        body={"epic_id": None, "github_issue_number": None},
    ),
    Call("delete_card", {"card_id": C, "confirm": True}, "DELETE", f"/cards/{C}", response=None),
    Call("move_card", {"card_id": C, "column": "doing"}, "POST", f"/cards/{C}/move", body={"column": "doing", "force": False}),
    Call(
        "move_card",
        {"card_id": C, "column": "review", "position": 2, "force": True},
        "POST",
        f"/cards/{C}/move",
        body={"column": "review", "position": 2, "force": True},
    ),
    Call(
        "move_card",
        {"card_id": C, "column": "todo", "board_id": "SPEC", "project_id": P},
        "POST",
        f"/cards/{C}/move",
        body={"column": "todo", "force": False, "board_id": "b2"},
        prior={f"GET /projects/{P}/boards/by-prefix/SPEC": {"id": "b2"}},
    ),
    Call(
        "move_card",
        {"card_id": C, "column": "todo", "board_id": "b9"},
        "POST",
        f"/cards/{C}/move",
        body={"column": "todo", "force": False, "board_id": "b9"},
    ),
    Call(
        "set_card_agentic_execution",
        {"card_id": C, "enabled": False},
        "PATCH",
        f"/cards/{C}/agentic-execution",
        body={"agentic_execution": False},
    ),
    Call(
        "set_card_agentic_execution",
        {"card_id": "SPEC-7", "project_id": P, "enabled": True},
        "PATCH",
        "/cards/c7/agentic-execution",
        body={"agentic_execution": True},
        prior={f"GET /projects/{P}/cards/by-key/SPEC-7": {"id": "c7"}},
    ),
    Call("run_card", {"card_id": C}, "POST", f"/cards/{C}/run"),
    Call(
        "run_card",
        {"card_id": "SPEC-7", "project_id": P},
        "POST",
        "/cards/c7/run",
        prior={f"GET /projects/{P}/cards/by-key/SPEC-7": {"id": "c7"}},
    ),
    Call("retry_card", {"card_id": C}, "POST", f"/cards/{C}/retry"),
    Call("cancel_card", {"card_id": C}, "POST", f"/cards/{C}/cancel"),
    Call("archive_card", {"card_id": C}, "POST", f"/cards/{C}/archive"),
    Call(
        "restart_card_agent",
        {"card_id": C, "step_index": 1, "agent_id": A},
        "POST",
        f"/cards/{C}/steps/1/restart",
        body={"agent_id": A},
    ),
    Call(
        "stop_card_agent",
        {"card_id": C, "step_index": 0, "agent_id": A},
        "POST",
        f"/cards/{C}/steps/0/stop",
        body={"agent_id": A},
    ),
    Call(
        "run_card_agent",
        {"card_id": C, "step_index": 1, "agent_id": A},
        "POST",
        f"/cards/{C}/steps/1/run",
        body={"agent_id": A},
    ),
    Call(
        "run_card_agent",
        {"card_id": "SPEC-7", "project_id": P, "step_index": 0, "agent_id": A},
        "POST",
        "/cards/c7/steps/0/run",
        body={"agent_id": A},
        prior={f"GET /projects/{P}/cards/by-key/SPEC-7": {"id": "c7"}},
    ),
    Call("get_card_handoff", {"card_id": C}, "GET", f"/cards/{C}/handoffs", response={"producers": [], "agents": []}),
    Call(
        "get_card_handoff",
        {"card_id": C, "seq": 2},
        "GET",
        f"/cards/{C}/handoff-versions/2",
    ),
    Call(
        "update_card_handoff",
        {"card_id": C, "agent_id": A, "summary": "S", "decisions": ["d"], "pending": [], "risks": []},
        "POST",
        f"/cards/{C}/handoffs",
        body={"agent_id": A, "content": {"summary": "S", "decisions": ["d"], "pending": [], "risks": []}},
    ),
    Call(
        "update_card_handoff",
        {"card_id": C, "agent_id": A, "extras": {"plan": "P"}},
        "POST",
        f"/cards/{C}/handoffs",
        body={"agent_id": A, "content": {"extras": {"plan": "P"}}},
    ),
]
CONFIG_CALLS = [
    Call(
        "create_project",
        {"name": "Demo", "repositories": [{"repo_url": "https://github.com/acme/demo"}]},
        "POST",
        "/projects",
        body={
            "name": "Demo",
            "write_adrs": True,
            "repositories": [
                {"repo_url": "https://github.com/acme/demo", "default_branch": "main", "adr_dir": "docs/adr"}
            ],
        },
    ),
    Call(
        "create_project",
        {
            "name": "Demo",
            "description": "Multi",
            "repositories": [
                {
                    "repo_url": "https://github.com/acme/api",
                    "alias": "api",
                    "worktree_setup_command": "uv sync",
                },
                {"repo_url": "https://github.com/acme/web", "default_branch": "develop"},
            ],
        },
        "POST",
        "/projects",
        body={
            "name": "Demo",
            "description": "Multi",
            "write_adrs": True,
            "repositories": [
                {
                    "repo_url": "https://github.com/acme/api",
                    "alias": "api",
                    "default_branch": "main",
                    "worktree_setup_command": "uv sync",
                    "adr_dir": "docs/adr",
                },
                {
                    "repo_url": "https://github.com/acme/web",
                    "default_branch": "develop",
                    "adr_dir": "docs/adr",
                },
            ],
        },
    ),
    Call(
        "update_project",
        {"project_id": P, "description": "Novo texto"},
        "PATCH",
        f"/projects/{P}",
        body={"description": "Novo texto"},
    ),
    Call(
        "create_project",
        {"name": "Demo", "write_adrs": False, "repositories": [{"repo_url": "https://github.com/acme/demo"}]},
        "POST",
        "/projects",
        body={
            "name": "Demo",
            "write_adrs": False,
            "repositories": [
                {"repo_url": "https://github.com/acme/demo", "default_branch": "main", "adr_dir": "docs/adr"}
            ],
        },
    ),
    Call(
        "update_project",
        {"project_id": P, "write_adrs": False},
        "PATCH",
        f"/projects/{P}",
        body={"write_adrs": False},
    ),
    Call(
        "update_project",
        {"project_id": P, "name": "Renomeado"},
        "PATCH",
        f"/projects/{P}",
        body={"name": "Renomeado"},
    ),
    Call(
        "add_project_repository",
        {"project_id": P, "repo_url": "https://github.com/acme/web", "alias": "web"},
        "POST",
        f"/projects/{P}/repositories",
        body={
            "repo_url": "https://github.com/acme/web",
            "alias": "web",
            "default_branch": "main",
            "adr_dir": "docs/adr",
        },
    ),
    Call(
        "update_project_repository",
        {"project_id": P, "repository_id": "r1", "alias": "backend", "default_branch": "trunk"},
        "PATCH",
        f"/projects/{P}/repositories/r1",
        body={"alias": "backend", "default_branch": "trunk"},
    ),
    Call(
        "update_project_repository",
        {"project_id": P, "repository_id": "r1", "worktree_setup_command": "", "adr_dir": "docs/decisions"},
        "PATCH",
        f"/projects/{P}/repositories/r1",
        body={"worktree_setup_command": "", "adr_dir": "docs/decisions"},
    ),
    Call(
        "unlink_project_repository",
        {"project_id": P, "repository_id": "r1"},
        "DELETE",
        f"/projects/{P}/repositories/r1",
        response=None,
    ),
    Call(
        "create_agent",
        {"project_id": P, "name": "Dev", "prompt": "Implemente.", "skills": ["git"]},
        "POST",
        f"/projects/{P}/agents",
        body={"name": "Dev", "prompt": "Implemente.", "skills": ["git"], "can_write": False, "is_global": False},
    ),
    Call(
        "create_agent",
        {"project_id": P, "name": "Dev", "prompt": "Implemente.", "model_id": M},
        "POST",
        f"/projects/{P}/agents",
        body={"name": "Dev", "prompt": "Implemente.", "model_id": M, "can_write": False, "is_global": False},
    ),
    Call(
        "create_agent",
        {"project_id": P, "name": "Dev", "prompt": "Implemente.", "model_id": M, "fallback_model_id": "f1", "fallback_effort": "high"},
        "POST",
        f"/projects/{P}/agents",
        body={
            "name": "Dev",
            "prompt": "Implemente.",
            "model_id": M,
            "fallback_model_id": "f1",
            "fallback_effort": "high",
            "can_write": False,
            "is_global": False,
        },
    ),
    Call(
        "create_agent",
        {"project_id": P, "name": "Dev Global", "prompt": "Implemente.", "is_global": True},
        "POST",
        f"/projects/{P}/agents",
        body={"name": "Dev Global", "prompt": "Implemente.", "can_write": False, "is_global": True},
    ),
    Call(
        "create_agent",
        {"project_id": P, "name": "Dev", "prompt": "Implemente.", "skills": ["git"], "actions": ["get_card"]},
        "POST",
        f"/projects/{P}/agents",
        body={
            "name": "Dev",
            "prompt": "Implemente.",
            "skills": ["git"],
            "actions": ["get_card"],
            "can_write": False,
            "is_global": False,
        },
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "actions": ["get_card"], "skills": []},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"actions": ["get_card"], "skills": []},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "actions": []},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"actions": []},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "can_write": True},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"can_write": True},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "is_global": True},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"is_global": True},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "is_global": False},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"is_global": False},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "model_id": M},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"model_id": M},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "clear_model": True},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"model_id": None},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "fallback_model_id": "f1", "fallback_effort": "low"},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"fallback_model_id": "f1", "fallback_effort": "low"},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "clear_fallback_model": True},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"fallback_model_id": None},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "clear_fallback_effort": True},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"fallback_effort": None},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "fallback_model_id": "f2", "clear_fallback_effort": True},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"fallback_model_id": "f2", "fallback_effort": None},
    ),
    Call("delete_agent", {"project_id": P, "agent_id": A, "confirm": True}, "DELETE", f"/projects/{P}/agents/{A}"),
    Call("create_agent_tag", {"name": "Backend"}, "POST", "/agent-tags", body={"name": "Backend"}),
    Call(
        "create_agent_tag",
        {"name": "Frontend", "color": "indigo"},
        "POST",
        "/agent-tags",
        body={"name": "Frontend", "color": "indigo"},
    ),
    Call("update_agent_tag", {"tag_id": "t1", "name": "API"}, "PATCH", "/agent-tags/t1", body={"name": "API"}),
    Call("update_agent_tag", {"tag_id": "t1", "color": "teal"}, "PATCH", "/agent-tags/t1", body={"color": "teal"}),
    Call(
        "delete_agent_tag",
        {"tag_id": "t1"},
        "DELETE",
        "/agent-tags/t1",
        params={"confirm": "false"},
        response=None,
    ),
    Call(
        "delete_agent_tag",
        {"tag_id": "t1", "confirm": True},
        "DELETE",
        "/agent-tags/t1",
        params={"confirm": "true"},
        response=None,
    ),
    Call(
        "create_agent",
        {"project_id": P, "name": "Tagged", "prompt": "P.", "tag_ids": ["t1", "t2"]},
        "POST",
        f"/projects/{P}/agents",
        body={"name": "Tagged", "prompt": "P.", "tag_ids": ["t1", "t2"], "can_write": False, "is_global": False},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "tag_ids": ["t1"]},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"tag_ids": ["t1"]},
    ),
    Call(
        "update_agent",
        {"project_id": P, "agent_id": A, "tag_ids": []},
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={"tag_ids": []},
    ),
    Call(
        "create_agent",
        {
            "project_id": P,
            "name": "Dev",
            "prompt": "Faça.",
            "context_manifest": {"schema_version": 1, "read": {"card": True}, "produce": None},
        },
        "POST",
        f"/projects/{P}/agents",
        body={
            "name": "Dev",
            "prompt": "Faça.",
            "can_write": False,
            "is_global": False,
            "context_manifest": {"schema_version": 1, "read": {"card": True}, "produce": None},
        },
    ),
    Call(
        "update_agent",
        {
            "project_id": P,
            "agent_id": A,
            "context_manifest": {"schema_version": 1, "read": {"card": True}, "produce": {"default_fields": ["summary"]}},
        },
        "PATCH",
        f"/projects/{P}/agents/{A}",
        body={
            "context_manifest": {"schema_version": 1, "read": {"card": True}, "produce": {"default_fields": ["summary"]}}
        },
    ),
    Call(
        "set_pipeline",
        {"project_id": P, "columns": {"review": {"steps": [{"agent_id": A}], "auto_advance": True}}},
        "PUT",
        "/boards/b1/pipeline",
        body={"columns": {"review": [{"agent_id": A}]}},
        response={"columns": {}},
        prior={**BOARDS, f"PUT /projects/{P}/pipeline": {}, "PUT /boards/b1/columns/review/auto-advance": {}},
    ),
    Call(
        "set_pipeline",
        {"project_id": P, "technical": [{"agent_id": A}], "card_generation": []},
        "PUT",
        f"/projects/{P}/pipeline",
        body={"technical": [{"agent_id": A}], "card_generation": []},
    ),
    Call(
        "set_column_auto_advance",
        {"project_id": P, "column": "doing", "auto_advance": True},
        "PUT",
        "/boards/b1/columns/doing/auto-advance",
        body={"auto_advance": True},
        prior=BOARDS,
    ),
    Call(
        "set_column_auto_advance",
        {"project_id": P, "column": "c_1a2b3c4d", "auto_advance": False, "board_id": "b9"},
        "PUT",
        "/boards/b9/columns/c_1a2b3c4d/auto-advance",
        body={"auto_advance": False},
    ),
]
TEMPLATE_CALLS = [
    Call("list_repo_templates", {}, "GET", "/repo-templates", response=[]),
    Call(
        "create_project_from_template",
        {"repo_name": "demo"},
        "POST",
        "/projects/from-template",
        body={"repo_name": "demo", "parameters": {}},
        response={"project": {}, "repository": {}, "warnings": []},
    ),
    Call(
        "create_project_from_template",
        {"template": "service", "repo_name": "orders", "owner": "acme"},
        "POST",
        "/projects/from-template",
        body={"template_name": "service", "owner": "acme", "repo_name": "orders", "parameters": {}},
        response={"project": {}, "repository": {}, "warnings": []},
    ),
    Call(
        "create_project_from_template",
        {
            "template": TEMPLATE_ID,
            "repo_name": "demo",
            "owner": "acme",
            "project_name": "Demo",
            "description": "Aplicação de exemplo",
            "gitignore_template": "Python",
            "license_template": "mit",
            "parameters": {"service": "demo", "with_docker": True},
        },
        "POST",
        "/projects/from-template",
        body={
            "template_id": TEMPLATE_ID,
            "owner": "acme",
            "repo_name": "demo",
            "project_name": "Demo",
            "description": "Aplicação de exemplo",
            "gitignore_template": "Python",
            "license_template": "mit",
            "parameters": {"service": "demo", "with_docker": True},
        },
        response={"project": {}, "repository": {}, "warnings": []},
    ),
    Call(
        "create_project_from_template",
        {"project_id": P, "repo_name": "billing"},
        "POST",
        f"/projects/{P}/repositories/from-template",
        body={"repo_name": "billing", "parameters": {}},
        response={"repository": {}, "github": {}, "warnings": []},
    ),
    Call(
        "create_project_from_template",
        {
            "project_id": P,
            "template": TEMPLATE_ID,
            "repo_name": "billing",
            "owner": "acme",
            "alias": "billing",
            "description": "Serviço de cobrança",
            "gitignore_template": "Python",
            "license_template": "mit",
            "parameters": {"port": "8080"},
        },
        "POST",
        f"/projects/{P}/repositories/from-template",
        body={
            "template_id": TEMPLATE_ID,
            "owner": "acme",
            "repo_name": "billing",
            "alias": "billing",
            "description": "Serviço de cobrança",
            "gitignore_template": "Python",
            "license_template": "mit",
            "parameters": {"port": "8080"},
        },
        response={"repository": {}, "github": {}, "warnings": []},
    ),
]
DISCOVER_CALLS = [
    Call("list_ideas", {"project_id": P}, "GET", f"/projects/{P}/ideas", response={"items": [], "next_offset": None}),
    Call(
        "list_ideas",
        {"project_id": P, "status": "refining", "limit": 10, "offset": 20},
        "GET",
        f"/projects/{P}/ideas",
        params={"status": "refining", "limit": "10", "offset": "20"},
        response={"items": [], "next_offset": None},
    ),
    Call("get_idea", {"idea_id": I}, "GET", f"/ideas/{I}"),
    Call("create_idea", {"project_id": P, "text": "Login com GitHub"}, "POST", f"/projects/{P}/ideas", body={"text": "Login com GitHub"}),
    Call(
        "update_idea_text",
        {"idea_id": I, "text": "Login com GitHub e Google", "expected_revision": 3},
        "PATCH",
        f"/ideas/{I}",
        body={"text": "Login com GitHub e Google", "expected_revision": 3},
    ),
    Call(
        "update_idea_title",
        {"idea_id": I, "title": "Login social", "expected_title": "Login com GitHub"},
        "PUT",
        f"/ideas/{I}/title",
        body={"title": "Login social", "expected_title": "Login com GitHub"},
    ),
    Call(
        "add_idea_files",
        {"idea_id": I, "files": [{"name": "contexto.md", "content": "# Contexto"}]},
        "POST",
        f"/ideas/{I}/files",
        body={"files": [{"name": "contexto.md", "content": "# Contexto"}]},
        response={"idea": {}, "rejected": []},
    ),
    Call("get_idea_file", {"idea_id": I, "file_id": "f1"}, "GET", f"/ideas/{I}/files/f1"),
    Call("delete_idea_file", {"idea_id": I, "file_id": "f1"}, "DELETE", f"/ideas/{I}/files/f1"),
    Call(
        "add_idea_link",
        {"idea_id": I, "url": "https://example.com/spec", "title": "Spec", "description": "Regras de login"},
        "POST",
        f"/ideas/{I}/links",
        body={"url": "https://example.com/spec", "title": "Spec", "description": "Regras de login"},
    ),
    Call(
        "add_idea_link",
        {"idea_id": I, "url": "https://example.com/spec"},
        "POST",
        f"/ideas/{I}/links",
        body={"url": "https://example.com/spec"},
    ),
    Call("delete_idea_link", {"idea_id": I, "link_id": "l1"}, "DELETE", f"/ideas/{I}/links/l1"),
    Call(
        "start_idea_refinement",
        {"idea_id": I, "expected_revision": 4, "confirm": True},
        "POST",
        f"/ideas/{I}/start",
        body={"expected_revision": 4},
    ),
    Call("send_idea_message", {"idea_id": I, "text": "Só web"}, "POST", f"/ideas/{I}/messages", body={"text": "Só web"}),
    Call(
        "answer_idea_questions",
        {
            "idea_id": I,
            "question_message_id": "m1",
            "answers": [{"index": 0, "selected": ["Web"]}, {"index": 1, "selected": [], "other": "Ambos"}],
        },
        "POST",
        f"/ideas/{I}/answers",
        body={
            "question_message_id": "m1",
            "answers": [{"index": 0, "selected": ["Web"]}, {"index": 1, "selected": [], "other": "Ambos"}],
        },
    ),
    Call("cancel_idea_turn", {"idea_id": I, "turn_id": "t1"}, "POST", f"/ideas/{I}/turns/t1/cancel"),
    Call("close_idea", {"idea_id": I}, "POST", f"/ideas/{I}/close"),
    Call(
        "confirm_idea",
        {"idea_id": I, "title": "Login", "objective": "Entrar com GitHub.", "prd": "# Login"},
        "POST",
        f"/ideas/{I}/confirm",
        body={"title": "Login", "objective": "Entrar com GitHub.", "prd": "# Login"},
        response={"idea": {}, "epic_id": E},
    ),
    Call(
        "confirm_idea",
        {"idea_id": I, "title": "Login", "objective": "Entrar com GitHub.", "prd": "# Login", "board_id": "b1"},
        "POST",
        f"/ideas/{I}/confirm",
        body={"title": "Login", "objective": "Entrar com GitHub.", "prd": "# Login", "board_id": "b1"},
        response={"idea": {}, "epic_id": E},
    ),
    Call("discard_idea", {"idea_id": I, "confirm": True}, "POST", f"/ideas/{I}/discard"),
]
NOTES_CALLS = [
    Call("list_notes", {}, "GET", "/notes", params={"status": "active"}, response={"items": [], "next_offset": None}),
    Call(
        "list_notes",
        {"status": "archived", "project_id": P, "include_unassigned": True, "limit": 20, "offset": 10},
        "GET",
        "/notes",
        params={"status": "archived", "project_id": P, "include_unassigned": "true", "limit": "20", "offset": "10"},
        response={"items": [], "next_offset": None},
    ),
    Call(
        "list_notes",
        {"status": "all", "unassigned_only": True},
        "GET",
        "/notes",
        params={"unassigned_only": "true"},
        response={"items": [], "next_offset": None},
    ),
    Call("get_note", {"note_id": N}, "GET", f"/notes/{N}"),
    Call("create_note", {"text": "Anotação"}, "POST", "/notes", body={"text": "Anotação"}),
    Call(
        "create_note",
        {"text": "Anotação", "project_id": P},
        "POST",
        "/notes",
        body={"text": "Anotação", "project_id": P},
    ),
    Call(
        "update_note",
        {"note_id": N, "text": "Editada", "project_id": P},
        "PATCH",
        f"/notes/{N}",
        body={"text": "Editada", "project_id": P},
    ),
    Call(
        "update_note",
        {"note_id": N, "clear_project": True},
        "PATCH",
        f"/notes/{N}",
        body={"project_id": None},
    ),
    Call("archive_note", {"note_id": N}, "POST", f"/notes/{N}/archive"),
    Call("reopen_note", {"note_id": N}, "POST", f"/notes/{N}/reopen"),
]
CALLS = (
    READ_CALLS + EPIC_CALLS + KANBAN_CALLS + CONFIG_CALLS + DISCOVER_CALLS + TEMPLATE_CALLS + NOTES_CALLS
)


@pytest.fixture
async def mcp(api_client: ApiClient) -> AsyncIterator[Client]:
    async with Client(build_server(api_client)) as client:
        yield client


async def tools(mcp: Client) -> dict[str, Tool]:
    return {tool.name: tool for tool in (await mcp.list_tools()).tools}


async def call(mcp: Client, name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
    result = await mcp.call_tool(name, arguments)
    return bool(result.is_error), "".join(getattr(part, "text", "") for part in result.content)


async def test_catalog_has_exactly_the_contracted_operations(mcp: Client) -> None:
    names = set(await tools(mcp))
    assert names == READ_TOOLS | EPIC_TOOLS | KANBAN_TOOLS | CONFIG_TOOLS | DISCOVER_TOOLS | NOTES_TOOLS
    assert not names & (OUT_OF_SCOPE | REMOVED)


async def test_every_operation_and_parameter_is_described_in_portuguese(mcp: Client) -> None:
    for name, tool in (await tools(mcp)).items():
        assert tool.description and PORTUGUESE.search(tool.description), name
        for param, schema in tool.input_schema.get("properties", {}).items():
            assert schema.get("description"), f"{name}.{param}"


async def test_annotations(mcp: Client) -> None:
    for name, tool in (await tools(mcp)).items():
        assert tool.annotations is not None, name
        assert tool.annotations.read_only_hint is (name in READ_TOOLS | DISCOVER_READ_TOOLS | NOTES_READ_TOOLS), name
        assert bool(tool.annotations.destructive_hint) is (name in DESTRUCTIVE_TOOLS), name


@pytest.mark.parametrize("expected", CALLS, ids=lambda c: f"{c.tool}:{c.path}:{sorted(c.arguments)}")
async def test_operation_makes_the_contracted_http_call(mcp: Client, mock_api: MockApi, expected: Call) -> None:
    for route, response in expected.prior.items():
        mock_api.respond(route, response)
    mock_api.respond(f"{expected.method} {expected.path}", expected.response)
    is_error, text = await call(mcp, expected.tool, expected.arguments)
    assert not is_error, text
    assert len(mock_api.requests) == 1 + len(expected.prior)
    sent = next(r for r in mock_api.requests if (r.method, r.path) == (expected.method, expected.path))
    assert (sent.method, sent.path, sent.params) == (expected.method, expected.path, expected.params)
    assert sent.body == expected.body


async def test_api_errors_become_error_results(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(f"GET /projects/{P}", {"detail": "Project not found", "code": "not_found"}, status=404)
    is_error, text = await call(mcp, "get_project", {"project_id": P})
    assert is_error
    assert text.startswith("nao_encontrado: Project not found\n")
    assert json.loads(text.partition("\n")[2])["status"] == 404


async def test_list_projects_returns_a_page_of_summaries(mcp: Client, mock_api: MockApi) -> None:
    project = {
        "id": P,
        "name": "Demo",
        "description": None,
        "write_adrs": False,
        "repositories": [
            {
                "id": "r1",
                "repo_url": "https://github.com/acme/demo",
                "repo_slug": "acme/demo",
                "alias": None,
                "label": "acme/demo",
                "default_branch": "main",
                "worktree_setup_command": "uv sync && npm ci",
                "adr_dir": "docs/adr",
                "position": 0,
            }
        ],
        "created_at": "2026-10-25T00:00:00Z",
        "updated_at": "2026-10-25T00:00:00Z",
    }
    mock_api.respond("GET /projects", [project] * 3)
    _, text = await call(mcp, "list_projects", {"limit": 2})
    page = json.loads(text)
    assert (page["total"], page["limit"], page["next_offset"]) == (3, 2, 2)
    fields = ("id", "name", "description", "write_adrs", "repositories")
    assert page["items"][0] == {k: project[k] for k in fields}


async def test_list_models_returns_a_page_of_summaries(mcp: Client, mock_api: MockApi) -> None:
    models = [
        {
            "id": f"m{i}",
            "title": f"Modelo {i}",
            "identifier": f"id-{i}",
            "harness": "claude" if i % 2 == 0 else "litellm",
            "instructor_mode": "auto" if i % 2 == 0 else "json",
            "available_efforts": ["low", "high"] if i % 2 == 0 else [],
            "usage_count": i,
        }
        for i in range(3)
    ]
    mock_api.respond("GET /models", models)
    is_error, text = await call(mcp, "list_models", {"limit": 2, "offset": 1})
    assert not is_error, text
    page = json.loads(text)
    # Epic f80aaa16 (D9): available_efforts lets an assistant pick a valid fallback_effort.
    assert page["items"] == [
        {
            "id": "m1",
            "title": "Modelo 1",
            "identifier": "id-1",
            "harness": "litellm",
            "instructor_mode": "json",
            "available_efforts": [],
        },
        {
            "id": "m2",
            "title": "Modelo 2",
            "identifier": "id-2",
            "harness": "claude",
            "instructor_mode": "auto",
            "available_efforts": ["low", "high"],
        },
    ]
    assert page["next_offset"] is None


async def test_structured_output_and_agent_model_descriptions(mcp: Client) -> None:
    catalog = await tools(mcp)

    list_models_desc = catalog["list_models"].description or ""
    assert "instructor_mode" in list_models_desc
    assert "available_efforts" in list_models_desc and 'harness="agy"' in list_models_desc
    assert 'harness="claude"' in list_models_desc
    assert 'harness="codex"' in list_models_desc
    assert 'harness="litellm"' in list_models_desc
    assert "não servem para agentes" in list_models_desc

    settings_desc = catalog["get_global_settings"].description or ""
    assert "structured_output_model_id" in settings_desc
    assert "structured_output_model" in settings_desc

    for name in ("create_agent", "update_agent"):
        tool_def = catalog[name]
        description = tool_def.description or ""
        # Epic f80aaa16 (D9): any CLI harness is accepted, not only claude.
        assert 'harness="claude"' in description and 'harness="agy"' in description, name
        assert 'apenas modelos com harness="claude"' not in description, name
        properties = tool_def.input_schema["properties"]
        assert 'harness="claude"' in properties["model_id"]["description"], name
        assert 'harness="agy"' in properties["model_id"]["description"], name
        assert 'harness="agy"' in properties["fallback_model_id"]["description"], name
        assert 'harness="codex"' in description and 'harness="codex"' in properties["model_id"]["description"], name
        assert "available_efforts" in properties["fallback_effort"]["description"], name


async def test_kanban_board_filters_by_column_and_sorts(mcp: Client, mock_api: MockApi) -> None:
    cards = [
        {"id": "3", "column": "review", "position": 0},
        {"id": "2", "column": "doing", "position": 1},
        {"id": "1", "column": "doing", "position": 0},
        {"id": "0", "column": "backlog", "position": 0},
    ]
    mock_api.respond(f"GET /projects/{P}/board", cards)
    _, text = await call(mcp, "get_kanban_board", {"project_id": P})
    assert [c["id"] for c in json.loads(text)["items"]] == ["0", "1", "2", "3"]
    _, text = await call(mcp, "get_kanban_board", {"project_id": P, "column": "doing"})
    assert [c["id"] for c in json.loads(text)["items"]] == ["1", "2"]


async def test_card_runs_are_chronological(mcp: Client, mock_api: MockApi) -> None:
    # The API lists the most recent job first, steps in order within each job.
    runs = [
        {"job_id": "new", "step_index": 0, "agent_snapshot": {"name": "Reviewer"}, "output": "c", "outcome": "success"},
        {
            "job_id": "old",
            "step_index": 0,
            "agent_snapshot": {"name": "Dev"},
            "output": "a",
            "outcome": "error",
            "outcome_reason": "blocked",
        },
        {"job_id": "old", "step_index": 1, "agent_snapshot": {"name": "QA"}, "output": "b", "outcome": None, "outcome_reason": None},
    ]
    mock_api.respond(f"GET /cards/{C}/runs", runs)
    _, text = await call(mcp, "list_card_runs", {"card_id": C})
    items = json.loads(text)["items"]
    assert [(r["agent"], r["response"]) for r in items] == [("Dev", "a"), ("QA", "b"), ("Reviewer", "c")]
    # Feature 039: the outcome and reason travel through `_run_view` (failed run, legacy null, success).
    assert (items[0]["outcome"], items[0]["outcome_reason"]) == ("error", "blocked")
    assert items[1]["outcome"] is None and items[1]["outcome_reason"] is None
    assert items[2]["outcome"] == "success"


async def test_card_logs_paginate_and_flag_older_lines(mcp: Client, mock_api: MockApi) -> None:
    lines = [{"seq": i, "chunk": "x"} for i in range(2000)]
    mock_api.respond(f"GET /cards/{C}/logs", lines)
    _, text = await call(mcp, "get_card_logs", {"card_id": C})
    page = json.loads(text)
    assert (page["limit"], page["total"], page["next_offset"], page["older_available"]) == (200, 2000, 200, True)
    mock_api.respond(f"GET /cards/{C}/logs", lines[:10])
    _, text = await call(mcp, "get_card_logs", {"card_id": C, "limit": 5000})
    page = json.loads(text)
    assert (page["limit"], page["older_available"]) == (2000, False)


async def test_long_prd_is_truncated(mcp: Client, mock_api: MockApi) -> None:
    epic = {"id": E, "prd": "x" * 25_000, "decisions": [], "cards": []}
    mock_api.respond(f"GET /projects/{P}/epics/{E}", epic)
    _, text = await call(mcp, "get_epic", {"project_id": P, "epic_id": E})
    body = json.loads(text)
    assert len(body["prd"]) == 20_000 and body["truncated"] is True


async def test_get_epic_passes_write_adrs_and_adr_comment_fields_through(mcp: Client, mock_api: MockApi) -> None:
    epic = {
        "id": E,
        "write_adrs": False,
        "decisions": [],
        "cards": [],
        "repositories": [{"id": "r1", "adr_comment_id": 42, "adr_comment_url": "https://github.com/acme/demo/pull/1#c42"}],
    }
    mock_api.respond(f"GET /projects/{P}/epics/{E}", epic)
    _, text = await call(mcp, "get_epic", {"project_id": P, "epic_id": E})
    body = json.loads(text)
    assert body["write_adrs"] is False
    assert body["repositories"] == epic["repositories"]


async def test_get_project_description_mentions_write_adrs(mcp: Client) -> None:
    catalog = await tools(mcp)
    for name in ("list_projects", "get_project", "get_epic"):
        assert "write_adrs" in (catalog[name].description or ""), name


async def test_create_project_from_template_forwards_write_adrs_for_a_new_project(
    mcp: Client, mock_api: MockApi
) -> None:
    mock_api.respond("POST /projects/from-template", {"project": {"id": P}, "repository": {}, "warnings": []})
    is_error, text = await call(mcp, "create_project_from_template", {"repo_name": "demo", "write_adrs": False})
    assert not is_error, text
    assert mock_api.requests[-1].body["write_adrs"] is False
    await call(mcp, "create_project_from_template", {"repo_name": "demo"})
    assert "write_adrs" not in mock_api.requests[-1].body


async def test_create_project_from_template_rejects_write_adrs_with_project_id(
    mcp: Client, mock_api: MockApi
) -> None:
    for value in (True, False):
        is_error, text = await call(
            mcp, "create_project_from_template", {"project_id": P, "repo_name": "billing", "write_adrs": value}
        )
        assert is_error and text.startswith("validacao:")
    assert mock_api.requests == []


async def test_technical_message_before_the_refinement_starts(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(f"GET /projects/{P}/epics/{E}", {"technical_conversation_id": None})
    is_error, text = await call(mcp, "send_technical_message", {"project_id": P, "epic_id": E, "text": "oi"})
    assert is_error and text.startswith("conflito: o refinamento técnico ainda não começou")
    assert len(mock_api.requests) == 1


@pytest.mark.parametrize("confirm", [None, False])
async def test_archive_epic_requires_confirmation(mcp: Client, mock_api: MockApi, confirm: bool | None) -> None:
    arguments: dict[str, Any] = {"project_id": P, "epic_id": E, "reason": "Substituído"}
    if confirm is not None:
        arguments["confirm"] = confirm
    is_error, text = await call(mcp, "archive_epic", arguments)
    assert is_error
    assert text.startswith("validacao: arquivar é permanente; confirme com confirm=true após verificar com o usuário")
    assert mock_api.requests == []


async def test_move_card_column_is_validated_by_the_server(mcp: Client, mock_api: MockApi) -> None:
    """Columns are configured per board (feature 026): any key goes, and the API rejects unknown ones."""
    column = (await tools(mcp))["move_card"].input_schema["properties"]["column"]
    assert "enum" not in column and column["type"] == "string"
    mock_api.respond(
        f"POST /cards/{C}/move", {"detail": "A coluna 'done' não existe", "code": "column_not_in_board"}, status=422
    )
    is_error, text = await call(mcp, "move_card", {"card_id": C, "column": "done"})
    assert is_error and text.startswith("validacao: ")


async def test_move_card_board_prefix_requires_the_project(mcp: Client, mock_api: MockApi) -> None:
    """A prefix is looked up in the project, as with a card key; UUIDs need no project."""
    is_error, text = await call(mcp, "move_card", {"card_id": C, "column": "doing", "board_id": "SPEC"})
    assert is_error and text.startswith("validacao: informe project_id para usar o prefixo do quadro")
    assert mock_api.requests == []


async def test_move_card_description_covers_boards_and_the_running_job(mcp: Client) -> None:
    description = (await tools(mcp))["move_card"].description or ""
    for term in ("board_id", "job_running", "force"):
        assert term in description, term


async def test_get_card_and_listings_pass_the_agentic_flag(mcp: Client, mock_api: MockApi) -> None:
    card = {"id": C, "board_id": "b1", "column": "doing", "agentic_execution": False}
    mock_api.respond(f"GET /cards/{C}", card)
    is_error, text = await call(mcp, "get_card", {"card_id": C})
    assert not is_error and json.loads(text)["agentic_execution"] is False
    mock_api.respond(f"GET /projects/{P}/board", [card])
    mock_api.respond("GET /boards/b1/columns", {"columns": [{"key": "doing"}]})
    _, text = await call(mcp, "get_kanban_board", {"project_id": P})
    assert json.loads(text)["items"][0]["agentic_execution"] is False
    mock_api.respond(f"GET /epics/{E}/cards", [card])
    _, text = await call(mcp, "list_epic_cards", {"epic_id": E})
    assert json.loads(text)["items"][0]["agentic_execution"] is False
    catalog = await tools(mcp)
    for name in ("create_card", "get_card", "get_kanban_board", "list_epic_cards"):
        assert "agentic_execution" in (catalog[name].description or ""), name


async def test_read_tools_return_and_document_the_card_type(mcp: Client, mock_api: MockApi) -> None:
    # The API already filters archived cards; the MCP only forwards its JSON, type included.
    card = {"id": C, "board_id": "b1", "column": "production", "type": "bug", "is_archived": True}
    mock_api.respond(f"GET /cards/{C}", card)
    is_error, text = await call(mcp, "get_card", {"card_id": C})
    assert not is_error and json.loads(text)["type"] == "bug"

    mock_api.respond(f"GET /projects/{P}/board", [card])
    mock_api.respond("GET /boards/b1/columns", {"columns": [{"key": "production"}]})
    _, text = await call(mcp, "get_kanban_board", {"project_id": P, "include_archived": True})
    assert json.loads(text)["items"][0]["type"] == "bug"

    mock_api.respond(f"GET /epics/{E}/cards", [card])
    _, text = await call(mcp, "list_epic_cards", {"epic_id": E})
    assert json.loads(text)["items"][0]["type"] == "bug"

    catalog = await tools(mcp)
    for name in ("get_card", "get_kanban_board", "list_epic_cards"):
        description = catalog[name].description or ""
        for value in ("type", "task", "epic", "bug", "study"):
            assert value in description, (name, value)


async def test_get_pipeline_omits_legacy_handoff_flags(mcp: Client, mock_api: MockApi) -> None:
    for route, response in BOARDS.items():
        mock_api.respond(route, response)
    mock_api.respond("GET /boards/b1/pipeline", {"columns": {"doing": [], "review": []}})
    columns = [
        {"key": "doing", "name": "Doing", "auto_advance": True},
        {"key": "review", "name": "Review", "auto_advance": False},
    ]
    mock_api.respond("GET /boards/b1/columns", {"columns": columns})
    _, text = await call(mcp, "get_pipeline", {"project_id": P})
    result = json.loads(text)["columns"]
    assert result["doing"] == {"name": "Doing", "steps": [], "auto_advance": True}
    assert result["review"] == {"name": "Review", "steps": [], "auto_advance": False}
    description = (await tools(mcp))["get_pipeline"].description or ""
    assert "handoff_produces" not in description and "handoff_consumes" not in description


async def test_catalog_has_88_operations(mcp: Client) -> None:
    catalog = await tools(mcp)
    assert len(catalog) == 88
    assert "set_column_handoff" not in catalog


REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = REPO_ROOT / "mcp-server" / "agentic_mcp" / "tools"
# The modules whose tool functions make up the documented breakdown (UC037 and README).
TOOL_MODULES = ("read", "boards", "discover", "epics", "kanban", "config", "notes", "templates")
BREAKDOWN_RE = re.compile(r"`([a-z_]+)\.py`\s*\((\d+)\)")


def _module_tool_counts() -> dict[str, int]:
    return {
        module: len(
            re.findall(
                r"^    @tool\(",
                (TOOLS_DIR / f"{module}.py").read_text(encoding="utf-8"),
                re.MULTILINE,
            )
        )
        for module in TOOL_MODULES
    }


def _documented_breakdown(text: str, marker: str) -> dict[str, int]:
    start = text.index(marker)
    return {module: int(count) for module, count in BREAKDOWN_RE.findall(text[start : start + 600])}


TOTAL_COUNT_RE = re.compile(
    r"\b(\d+)\s+(?:tools|operações)\b(?!\s+de\s)|\*\*Operações \((\d+)\)\.\*\*",
    re.IGNORECASE,
)


def _documented_totals(path: Path, text: str) -> list[tuple[str, int, int]]:
    """Every mention of the total tool count as (file, line, value); 'N tools de …' subsets are skipped."""
    name = path.relative_to(REPO_ROOT).as_posix()
    return [
        (name, number, int(match.group(1) or match.group(2)))
        for number, line in enumerate(text.splitlines(), start=1)
        for match in TOTAL_COUNT_RE.finditer(line)
    ]


async def test_documented_tool_count_and_breakdown_match_the_catalog(mcp: Client) -> None:
    """README, PRODUCT, UC037 and US039 must agree with the number of tools the server exposes."""
    catalog_size = len(await tools(mcp))
    counts = _module_tool_counts()
    assert sum(counts.values()) == catalog_size

    paths = {
        "readme": REPO_ROOT / "README.md",
        "product": REPO_ROOT / "PRODUCT.md",
        "uc037": REPO_ROOT
        / "docs/use-cases/UC037 - Integrar Assistentes Externos via Servidor MCP Local ou Remoto.md",
        "us039": REPO_ROOT
        / "docs/user-stories/US039 - Operar Plataforma via Assistentes Externos com Servidor MCP.md",
    }
    texts = {key: path.read_text(encoding="utf-8") for key, path in paths.items()}
    readme, uc037 = texts["readme"], texts["uc037"]

    for key, path in paths.items():
        mentions = _documented_totals(path, texts[key])
        assert mentions, f"{path.name}: no documented total tool count found"
        for name, line, value in mentions:
            assert value == catalog_size, f"{name}:{line}: {value} != {catalog_size}"
    assert _documented_breakdown(readme, "Distribuição por módulo:") == counts
    assert _documented_breakdown(uc037, "tools em") == counts


LIVING_MCP_DOCS = (
    "README.md",
    "PRODUCT.md",
    "mcp-server/README.md",
    "docs/use-cases/UC037 - Integrar Assistentes Externos via Servidor MCP Local ou Remoto.md",
    "docs/user-stories/US039 - Operar Plataforma via Assistentes Externos com Servidor MCP.md",
)
MCP_OPERATION_PREFIXES = (
    "get", "list", "create", "update", "delete", "set", "run", "stop", "restart", "move",
    "archive", "cancel", "close", "confirm", "discard", "start", "send", "answer", "submit",
    "approve", "generate", "add", "unlink", "reopen", "retry",
)  # fmt: skip
MCP_OPERATION_TOKEN_RE = re.compile(rf"`((?:{'|'.join(MCP_OPERATION_PREFIXES)})_[a-z0-9_]+)(?:`|\()")
# Backticked identifiers in living docs that look like an MCP operation but are not one.
NON_MCP_DOC_IDENTIFIERS = {
    "run_blocked_reason": "campo/código de bloqueio de execução (README), não uma tool",
    "delete_repo": "permissão/escopo do GitHub citado no README, não uma tool",
    "update_adrs": "ação interna do runner citada no README, não uma tool",
    "generate_cards": "ação interna do runner citada no README, não uma tool",
}
# Tools removed from the server: living docs must never present them as active behavior.
REMOVED_MCP_TOOLS = {"set_column_handoff"}


def stale_mcp_tool_references(texts: dict[str, str], catalog: set[str]) -> list[str]:
    """Return `file:line: name` for backticked operation tokens that are not in the catalog."""
    stale: list[str] = []
    for path, text in texts.items():
        for number, line in enumerate(text.splitlines(), start=1):
            for name in MCP_OPERATION_TOKEN_RE.findall(line):
                if name not in catalog and name not in NON_MCP_DOC_IDENTIFIERS:
                    stale.append(f"{path}:{number}: `{name}`")
    return stale


def living_mcp_doc_texts() -> dict[str, str]:
    return {doc: (REPO_ROOT / doc).read_text(encoding="utf-8") for doc in LIVING_MCP_DOCS}


async def test_living_docs_cite_only_existing_mcp_tools(mcp: Client) -> None:
    """Living docs must not cite removed or nonexistent MCP tools (issue #635)."""
    catalog = set(await tools(mcp))
    assert not catalog & REMOVED_MCP_TOOLS
    assert not set(NON_MCP_DOC_IDENTIFIERS) & catalog
    assert not set(NON_MCP_DOC_IDENTIFIERS) & REMOVED_MCP_TOOLS
    assert stale_mcp_tool_references(living_mcp_doc_texts(), catalog) == []


def _index_rows(index: Path, prefix: str) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for line in index.read_text(encoding="utf-8").splitlines():
        match = re.match(rf"^\| ({prefix}\d{{3}}) \|.*\]\(([^)]+)\) \|$", line)
        if match is not None:
            rows.append((match.group(1), match.group(2)))
    return rows


async def test_use_case_and_user_story_indexes_are_consistent() -> None:
    """Every index link resolves, IDs do not collide and no document is left out of its index."""
    for folder, prefix in (("use-cases", "UC"), ("user-stories", "US")):
        directory = REPO_ROOT / "docs" / folder
        index = directory / "README.md"
        rows = _index_rows(index, prefix)
        ids = [row_id for row_id, _ in rows]
        assert len(ids) == len(set(ids)), f"duplicate IDs in {index}"
        linked: set[str] = set()
        for row_id, href in rows:
            assert not href.startswith(("http://", "https://")), href
            target = (directory / unquote(href.split("#", 1)[0])).resolve()
            assert target.is_file(), f"{index} links to missing {href}"
            assert target.name.startswith(f"{row_id} "), (row_id, target.name)
            assert f"- **ID:** {row_id}" in target.read_text(encoding="utf-8"), target
            linked.add(target.name)
        documents = {path.name for path in directory.glob("*.md") if path.name != "README.md"}
        assert documents == linked, f"{index} does not list every document"


async def test_card_agent_tools_require_their_parameters(mcp: Client, mock_api: MockApi) -> None:
    catalog = await tools(mcp)
    for name in ("restart_card_agent", "stop_card_agent", "run_card_agent"):
        schema = catalog[name].input_schema
        assert set(schema["required"]) == {"card_id", "step_index", "agent_id"}, name
        assert schema["properties"]["step_index"]["minimum"] == 0, name
        is_error, _ = await call(mcp, name, {"card_id": C, "step_index": -1, "agent_id": A})
        assert is_error, name
    assert mock_api.requests == []
    assert "restart_card_agent" in (catalog["retry_card"].description or "")


async def test_card_chain_summarizes_the_latest_runs(mcp: Client, mock_api: MockApi) -> None:
    chain = {
        "card_id": C,
        "card_status": "failed",
        "isolated_step_index": 1,
        "steps": [
            {
                "step_index": 0,
                "agent_id": A,
                "can_restart": True,
                "can_run": False,
                "run_blocked_reason": "step_not_runnable",
                "latest_run": {
                    "job_id": "j",
                    "agent_snapshot": {"name": "Dev"},
                    "output": "ok",
                    "status": "failed",
                    "outcome": "error",
                    "outcome_reason": "blocked",
                },
            },
            {
                "step_index": 1,
                "agent_id": "a2",
                "can_restart": False,
                "can_run": True,
                "run_blocked_reason": None,
                "latest_run": None,
            },
        ],
    }
    mock_api.respond(f"GET /cards/{C}/chain", chain)
    _, text = await call(mcp, "get_card_chain", {"card_id": C})
    result = json.loads(text)
    steps = result["steps"]
    assert result["isolated_step_index"] == 1
    assert (steps[0]["latest_run"]["agent"], steps[0]["latest_run"]["response"]) == ("Dev", "ok")
    assert (steps[0]["latest_run"]["outcome"], steps[0]["latest_run"]["outcome_reason"]) == ("error", "blocked")
    assert (steps[0]["can_run"], steps[0]["run_blocked_reason"]) == (False, "step_not_runnable")
    assert (steps[1]["can_run"], steps[1]["run_blocked_reason"]) == (True, None)
    assert steps[1]["latest_run"] is None


# Raw `fallback` of a run as the API returns it (AgentRunFallbackRead), with the fields MCP leaves out.
RAW_FALLBACK = {
    "status": "success",
    "reason_code": "quota_or_rate_limit",
    "reason_summary": "Limite de uso do modelo principal",
    "model": "claude-haiku-5-5",
    "title": "Haiku",
    "harness": "claude",
    "effort": "low",
    "error": None,
    "primary_model": "claude-opus-5-5",
    "primary_harness": "claude",
    "primary_effort": "high",
    "primary_error": "429 rate limit",
    "primary_usage_record_id": "u1",
    "primary_logs_available": True,
    "primary_logs_truncated": False,
    "primary_usage": {"input_tokens": 10, "output_tokens": 2},
}
COMPACT_FALLBACK = {
    "status": "success",
    "reason_code": "quota_or_rate_limit",
    "reason_summary": "Limite de uso do modelo principal",
    "model": "claude-haiku-5-5",
    "title": "Haiku",
    "harness": "claude",
    "effort": "low",
    "error": None,
    "primary_model": "claude-opus-5-5",
    "primary_harness": "claude",
    "primary_effort": "high",
    "primary_error": "429 rate limit",
    "primary_logs_available": True,
    "primary_logs_truncated": False,
}


async def test_card_runs_and_chain_carry_a_compact_fallback(mcp: Client, mock_api: MockApi) -> None:
    """Epic f80aaa16 (D9/D10): the run's fallback without the primary's usage; null when it did not trigger."""
    runs = [
        {"job_id": "j", "step_index": 0, "agent_snapshot": {"name": "Dev"}, "fallback": RAW_FALLBACK},
        {"job_id": "j", "step_index": 1, "agent_snapshot": {"name": "QA"}, "fallback": None},
    ]
    mock_api.respond(f"GET /cards/{C}/runs", runs)
    _, text = await call(mcp, "list_card_runs", {"card_id": C})
    items = json.loads(text)["items"]
    assert items[0]["fallback"] == COMPACT_FALLBACK
    assert items[1]["fallback"] is None

    chain = {"card_id": C, "steps": [{"step_index": 0, "agent_id": A, "latest_run": runs[0]}]}
    mock_api.respond(f"GET /cards/{C}/chain", chain)
    _, text = await call(mcp, "get_card_chain", {"card_id": C})
    assert json.loads(text)["steps"][0]["latest_run"]["fallback"] == COMPACT_FALLBACK


async def test_read_descriptions_cover_the_fallback(mcp: Client) -> None:
    catalog = await tools(mcp)
    for name in ("list_agents", "get_agent"):
        description = catalog[name].description or ""
        for term in ("fallback_model_id", "fallback_model", "fallback_effort"):
            assert term in description, (name, term)
    for name in ("list_card_runs", "get_card_chain"):
        assert "fallback" in (catalog[name].description or ""), name


async def test_instructions_explain_waiting_slot_and_queued() -> None:
    from agentic_mcp.server import INSTRUCTIONS

    assert "`waiting_slot`" in INSTRUCTIONS and "aguardando vaga" in INSTRUCTIONS
    assert "`waiting_clone`" in INSTRUCTIONS and "aguardando clone" in INSTRUCTIONS
    assert "começa sozinho" in INSTRUCTIONS
    assert "`queued` continua" in INSTRUCTIONS and "sem runner online" in INSTRUCTIONS


async def test_card_agent_descriptions_distinguish_play_restart_and_the_whole_chain(mcp: Client) -> None:
    catalog = await tools(mcp)
    play = catalog["run_card_agent"].description or ""
    restart = catalog["restart_card_agent"].description or ""
    stop = catalog["stop_card_agent"].description or ""
    run = catalog["run_card"].description or ""
    retry = catalog["retry_card"].description or ""
    chain = catalog["get_card_chain"].description or ""

    # Play runs only the chosen step; Reiniciar continues from it to the end; run_card/retry_card run all.
    assert "só este agente" in play and "não rodam" in play
    assert "até o fim" in restart and "agentes anteriores não rodam" in restart
    assert "cadeia completa" in run and "cadeia completa" in retry
    # Each description points to the other actions so the assistant picks the right scope.
    assert "restart_card_agent" in play and "run_card" in play and "retry_card" in play
    assert "run_card_agent" in restart and "cadeia inteira" in restart
    assert "restart_card_agent" in stop and "run_card_agent" in stop
    assert "run_card_agent" in run and "restart_card_agent" in run
    assert "run_card_agent" in retry and "restart_card_agent" in retry
    # get_card_chain documents the eligibility fields it exposes.
    assert "run_card_agent" in chain and "restart_card_agent" in chain and "stop_card_agent" in chain
    for field in ("can_run", "run_blocked_reason", "isolated_step_index"):
        assert field in chain


async def test_instructions_mention_the_card_agent_tools() -> None:
    from agentic_mcp.server import INSTRUCTIONS

    assert "get_card_chain" in INSTRUCTIONS
    assert "run_card_agent" in INSTRUCTIONS and "restart_card_agent" in INSTRUCTIONS
    assert "stop_card_agent" in INSTRUCTIONS
    assert "só um agente" in INSTRUCTIONS and "até o fim" in INSTRUCTIONS and "cadeia inteira" in INSTRUCTIONS


async def test_instructions_explain_the_type_exception() -> None:
    from agentic_mcp.server import INSTRUCTIONS

    assert "`type`" in INSTRUCTIONS
    assert "qualquer coluna e status, inclusive arquivado, sem confirmação" in INSTRUCTIONS
    # The old blanket "update_card only in the Backlog" no longer misleads about the type.
    assert "`update_card` e `delete_card` só valem" not in INSTRUCTIONS
    assert "Título, descrição, vínculo de épico e `delete_card` só valem para cards no Backlog" in INSTRUCTIONS


async def test_instructions_mention_github_issue_number() -> None:
    from agentic_mcp.server import INSTRUCTIONS

    assert "github_issue_number" in INSTRUCTIONS
    assert "clear_github_issue" in INSTRUCTIONS


@pytest.mark.parametrize("confirm", [None, False])
async def test_delete_agent_requires_confirmation(mcp: Client, mock_api: MockApi, confirm: bool | None) -> None:
    arguments: dict[str, Any] = {"project_id": P, "agent_id": A}
    if confirm is not None:
        arguments["confirm"] = confirm
    is_error, text = await call(mcp, "delete_agent", arguments)
    assert is_error
    assert text.startswith("validacao: confirme com confirm=true após verificar com o usuário")
    assert mock_api.requests == []


async def test_create_project_hides_the_runner_token(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(
        "POST /projects",
        {"id": P, "name": "Demo", "runner_token": "proj_tok_SECRET", "runner_token_prefix": "proj_tok_SEC"},
    )
    is_error, text = await call(mcp, "create_project", {"name": "Demo", "repositories": [{"repo_url": "https://github.com/acme/demo"}]})
    assert not is_error
    assert "proj_tok_SECRET" not in text and "runner_token" not in text
    assert "Tokens de acesso" in json.loads(text)["runner_setup"]


async def test_list_repo_templates_flattens_files_to_paths(mcp: Client, mock_api: MockApi) -> None:
    template: dict[str, Any] = {
        "id": "t1",
        "name": "service",
        "description": "Serviço Python",
        "is_builtin": False,
        "definition": {
            "parameters": [{"name": "service", "type": "string", "required": True}],
            "files": {"README.md": "# {{project_name}}", "src/main.py": "print(1)"},
            "project_defaults": {
                "default_branch": "main",
                "worktree_setup_command": "uv sync",
                "adr_dir": "docs/adr",
            },
        },
        "created_at": "2026-12-01T00:00:00Z",
        "updated_at": "2026-12-01T00:00:00Z",
    }
    mock_api.respond("GET /repo-templates", [template] * 3)
    is_error, text = await call(mcp, "list_repo_templates", {"limit": 2})
    assert not is_error, text
    page = json.loads(text)
    assert (page["total"], page["limit"], page["next_offset"]) == (3, 2, 2)
    item = page["items"][0]
    # Exact equality pins the whole contract, including every TEMPLATE_FIELDS metadata entry.
    assert item == {
        "id": "t1",
        "name": "service",
        "description": "Serviço Python",
        "is_builtin": False,
        "created_at": "2026-12-01T00:00:00Z",
        "updated_at": "2026-12-01T00:00:00Z",
        "parameters": template["definition"]["parameters"],
        "project_defaults": template["definition"]["project_defaults"],
        "files": ["README.md", "src/main.py"],
    }
    # The file contents never leave the API response.
    assert "# {{project_name}}" not in text and "print(1)" not in text


async def test_create_project_from_template_returns_the_creation_with_runner_setup(
    mcp: Client, mock_api: MockApi
) -> None:
    mock_api.respond(
        "POST /projects/from-template",
        {
            "project": {"id": P, "name": "Demo"},
            "repository": {"full_name": "acme/demo", "private": True},
            "warnings": [{"code": "branch_rename", "detail": "Branch renomeada"}],
            "runner_token": "proj_tok_SECRET",
            "backend_only_field": {"internal": "não deve sair"},
        },
    )
    is_error, text = await call(mcp, "create_project_from_template", {"repo_name": "demo"})
    assert not is_error, text
    result = json.loads(text)
    assert set(result) == {"project", "repository", "warnings", "runner_setup"}
    assert result["project"] == {"id": P, "name": "Demo"}
    assert result["repository"]["full_name"] == "acme/demo"
    assert result["warnings"] == [{"code": "branch_rename", "detail": "Branch renomeada"}]
    assert "Tokens de acesso" in result["runner_setup"]
    assert "proj_tok_SECRET" not in text and "runner_token" not in text
    assert "backend_only_field" not in text


async def test_create_project_from_template_schema_defaults_and_descriptions(mcp: Client) -> None:
    catalog = await tools(mcp)
    schema = catalog["create_project_from_template"].input_schema
    assert set(schema["required"]) == {"repo_name"}
    assert schema["properties"]["template"]["default"] is None
    assert schema["properties"]["owner"]["default"] is None
    assert schema["properties"]["project_id"]["default"] is None
    assert schema["properties"]["alias"]["default"] is None
    description = catalog["create_project_from_template"].description or ""
    for term in ("list_repo_templates", "em branco", "conta pessoal", "runner_setup", "project_id"):
        assert term in description, term


async def test_create_project_from_template_existing_project_returns_allowlist(
    mcp: Client, mock_api: MockApi
) -> None:
    mock_api.respond(
        f"POST /projects/{P}/repositories/from-template",
        {
            "repository": {"id": "r1", "repo_slug": "acme/billing", "alias": "billing"},
            "github": {"full_name": "acme/billing", "private": True},
            "warnings": [{"code": "github_app_access_missing", "detail": "Sem acesso"}],
            "runner_token": "proj_tok_SECRET",
            "backend_only_field": "internal",
        },
    )
    is_error, text = await call(
        mcp,
        "create_project_from_template",
        {"project_id": P, "repo_name": "billing", "alias": "billing"},
    )
    assert not is_error, text
    result = json.loads(text)
    assert set(result) == {"repository", "github", "warnings"}
    assert result["repository"]["alias"] == "billing"
    assert result["github"]["full_name"] == "acme/billing"
    assert result["warnings"] == [{"code": "github_app_access_missing", "detail": "Sem acesso"}]
    assert "proj_tok_SECRET" not in text and "backend_only_field" not in text


@pytest.mark.parametrize(
    "arguments",
    [
        {"project_id": "   ", "repo_name": "billing"},
        {"project_id": P, "project_name": "Outro", "repo_name": "billing"},
        {"alias": "billing", "repo_name": "billing"},
    ],
)
async def test_create_project_from_template_rejects_invalid_destination_combinations(
    mcp: Client, mock_api: MockApi, arguments: dict[str, Any]
) -> None:
    is_error, text = await call(mcp, "create_project_from_template", arguments)
    assert is_error
    assert text.startswith("validacao:")
    assert mock_api.requests == []


async def test_create_project_still_requires_repositories(mcp: Client, mock_api: MockApi) -> None:
    schema = (await tools(mcp))["create_project"].input_schema
    assert set(schema["required"]) == {"name", "repositories"}
    is_error, _ = await call(mcp, "create_project", {"name": "Demo"})
    assert is_error
    assert mock_api.requests == []


async def test_no_tool_accepts_the_github_pat(mcp: Client, mock_api: MockApi) -> None:
    catalog = await tools(mcp)
    secret_param = re.compile(r"(^|_)(pat|token|secret)($|_)")
    for name, tool_def in catalog.items():
        for param in tool_def.input_schema.get("properties", {}):
            assert not secret_param.search(param.lower()), (name, param)
    # The free-form template map only carries values declared by the template itself.
    parameters = catalog["create_project_from_template"].input_schema["properties"]["parameters"]
    assert "list_repo_templates" in parameters["description"]
    # Every alias rejected as an argument is known to the sanitizer, at any depth, including inside
    # a free-form map such as `parameters`.
    aliases = {"pat", "github_token", "access_token", "personal_access_token", "secret", "token"}
    assert aliases <= SECRET_KEYS
    assert sanitize({"parameters": {"access_token": "ghp_SECRET", "service": "demo"}}) == {
        "parameters": {"service": "demo"}
    }
    # Even if the API echoed a secret token, top level or nested, the sanitizer keeps it out of the result.
    mock_api.respond(
        "POST /projects/from-template",
        {
            "project": {"id": P, "access_token": "ghp_NESTED_SECRET"},
            "repository": {"full_name": "acme/demo"},
            "warnings": [],
            "token": "ghp_SECRET",
        },
    )
    is_error, text = await call(mcp, "create_project_from_template", {"repo_name": "demo"})
    assert not is_error, text
    assert "ghp_SECRET" not in text and "ghp_NESTED_SECRET" not in text


async def test_instructions_mention_the_repo_template_tools() -> None:
    from agentic_mcp.server import INSTRUCTIONS

    assert "list_repo_templates" in INSTRUCTIONS
    assert "create_project_from_template" in INSTRUCTIONS
    assert "em branco" in INSTRUCTIONS


@pytest.mark.parametrize("confirm", [None, False])
async def test_delete_card_requires_confirmation(mcp: Client, mock_api: MockApi, confirm: bool | None) -> None:
    arguments: dict[str, Any] = {"card_id": C}
    if confirm is not None:
        arguments["confirm"] = confirm
    is_error, text = await call(mcp, "delete_card", arguments)
    assert is_error
    assert text.startswith("validacao: excluir é definitivo; confirme com confirm=true após verificar com o usuário")
    assert mock_api.requests == []


@pytest.mark.parametrize(
    "arguments",
    [
        {"card_id": C},
        {"card_id": C, "unlink": True, "epic_id": E},
        {"card_id": C, "clear_github_issue": True, "github_issue_number": 123},
        {"card_id": C, "clear_github_issue": True, "github_issue_number": "#123"},
        {"card_id": C, "github_issue_number": None},
    ],
    ids=["nothing", "unlink+epic", "clear+issue-int", "clear+issue-str", "issue-null"],
)
async def test_update_card_refuses_invalid_combinations(mcp: Client, mock_api: MockApi, arguments: dict[str, Any]) -> None:
    is_error, text = await call(mcp, "update_card", arguments)
    assert is_error and text.startswith("validacao:")
    assert mock_api.requests == []


async def test_card_type_is_documented_and_forwarded(mcp: Client, mock_api: MockApi) -> None:
    catalog = await tools(mcp)
    for name in ("create_card", "update_card"):
        description = catalog[name].description or ""
        for value in ("task", "epic", "bug", "study"):
            assert value in description, (name, value)
        prop = catalog[name].input_schema["properties"]["type"]
        assert "tipo do card" in prop["description"].lower(), name
        for value in ("task", "epic", "bug", "study"):
            assert value in prop["description"], (name, value)
    update = catalog["update_card"].description or ""
    # The exception is explicit: type alone edits archived cards without confirm; the rest stays
    # restricted to an idle Backlog card.
    for term in (
        "qualquer coluna",
        "arquivado",
        "sem confirm",
        "Backlog",
        "epic_card_already_exists",
        "type=epic",
        "unlink=true",
    ):
        assert term in update, term
    create = catalog["create_card"].description or ""
    for term in ("epic_card_already_exists", "epic_id válido", "type=epic"):
        assert term in create, term

    is_error, text = await call(mcp, "update_card", {"card_id": C, "type": "bug"})
    assert not is_error, text
    assert mock_api.last.body == {"type": "bug"}
    assert (mock_api.last.method, mock_api.last.path) == ("PATCH", f"/cards/{C}")


async def test_epic_card_without_epic_422_becomes_validacao(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(
        f"POST /projects/{P}/cards",
        {
            "detail": [
                {"loc": ["body", "epic_id"], "msg": "epic_id is required when type is epic", "type": "value_error"}
            ]
        },
        status=422,
    )
    is_error, text = await call(mcp, "create_card", {"project_id": P, "title": "Epic", "type": "epic"})
    assert is_error and text.startswith("validacao:")


async def test_update_card_type_null_alone_is_refused_as_omitted(mcp: Client, mock_api: MockApi) -> None:
    is_error, text = await call(mcp, "update_card", {"card_id": C, "type": None})
    assert is_error
    assert text.startswith(
        "validacao: informe ao menos um de title, description, type, epic_id, unlink=true, github_issue_number, clear_github_issue=true, repository_id, decision_keys ou requirement_refs"
    )
    assert mock_api.requests == []


async def test_update_card_empty_with_key_fails_before_lookup(mcp: Client, mock_api: MockApi) -> None:
    is_error, text = await call(mcp, "update_card", {"card_id": "SPEC-7"})
    assert is_error
    assert text.startswith(
        "validacao: informe ao menos um de title, description, type, epic_id, unlink=true, github_issue_number, clear_github_issue=true, repository_id, decision_keys ou requirement_refs"
    )
    assert mock_api.requests == []


async def test_github_issue_number_is_documented_and_422_becomes_validacao(mcp: Client, mock_api: MockApi) -> None:
    catalog = await tools(mcp)
    for name in ("create_card", "update_card"):
        assert "github_issue_number" in (catalog[name].description or ""), name
        assert "github_issue_number" in catalog[name].input_schema["properties"], name
    assert "clear_github_issue" in (catalog["update_card"].description or "")
    assert "clear_github_issue" in catalog["update_card"].input_schema["properties"]

    mock_api.respond(
        f"POST /projects/{P}/cards",
        {
            "detail": [
                {
                    "loc": ["body", "github_issue_number"],
                    "msg": "github_issue_number must be a positive integer",
                    "type": "value_error",
                }
            ]
        },
        status=422,
    )
    is_error, text = await call(mcp, "create_card", {"project_id": P, "title": "T", "github_issue_number": 0})
    assert is_error and text.startswith("validacao: ")
    assert mock_api.last.body == {"title": "T", "github_issue_number": 0}

    mock_api.respond(
        f"PATCH /cards/{C}",
        {
            "detail": [
                {
                    "loc": ["body", "github_issue_number"],
                    "msg": "github_issue_number must be a positive integer, '#123', or a GitHub issue URL",
                    "type": "value_error",
                }
            ]
        },
        status=422,
    )
    is_error, text = await call(mcp, "update_card", {"card_id": C, "github_issue_number": "bad"})
    assert is_error and text.startswith("validacao: ")
    assert mock_api.last.body == {"github_issue_number": "bad"}


async def test_card_repository_and_board_default_accept_id_or_label(mcp: Client, mock_api: MockApi) -> None:
    repo_id = "00000000-0000-0000-0000-0000000000aa"
    board_id = "00000000-0000-0000-0000-0000000000bb"
    repos = [{"id": repo_id, "label": "API", "repo_slug": "acme/api", "alias": "API", "unlinked_at": None}]
    mock_api.respond(f"GET /projects/{P}/repositories", repos)
    mock_api.respond(f"POST /projects/{P}/cards", {"id": C, "project_id": P, "repository_id": repo_id}, status=201)
    is_error, _ = await call(mcp, "create_card", {"project_id": P, "title": "Card", "repository_id": "API"})
    assert not is_error
    assert mock_api.last.path == f"/projects/{P}/cards"
    assert mock_api.last.body["repository_id"] == repo_id

    mock_api.respond(f"GET /cards/{C}", {"id": C, "project_id": P})
    mock_api.respond(f"PATCH /cards/{C}", {"id": C, "project_id": P, "repository_id": repo_id})
    is_error, _ = await call(mcp, "update_card", {"card_id": C, "repository_id": "acme/api"})
    assert not is_error
    assert mock_api.last.path == f"/cards/{C}"
    assert mock_api.last.body == {"repository_id": repo_id}

    mock_api.respond(f"GET /projects/{P}/boards", [{"id": board_id, "is_default": True}])
    mock_api.respond(f"PATCH /boards/{board_id}", {"id": board_id, "default_repository_id": repo_id})
    is_error, _ = await call(mcp, "set_board_default_repository", {"project_id": P, "repository_id": "API"})
    assert not is_error
    assert mock_api.last.path == f"/boards/{board_id}"
    assert mock_api.last.body == {"default_repository_id": repo_id}

    mock_api.respond(f"PATCH /boards/{board_id}", {"id": board_id, "default_repository_id": None})
    is_error, _ = await call(mcp, "set_board_default_repository", {"project_id": P, "clear": True})
    assert not is_error
    assert mock_api.last.body == {"default_repository_id": None}


async def test_set_board_column_roles_sends_the_whole_column_list(mcp: Client, mock_api: MockApi) -> None:
    columns = [
        {"key": "backlog", "name": "Backlog", "description": None, "auto_advance": False, "role": "initial",
         "auto_merge": False, "auto_archive": False},
        {"key": "todo", "name": "To Do", "description": "x", "auto_advance": True, "role": "free",
         "auto_merge": False, "auto_archive": False},
        {"key": "production", "name": "Production", "description": None, "auto_advance": False, "role": "final",
         "auto_merge": True, "auto_archive": True},
    ]
    mock_api.respond(f"GET /projects/{P}/boards", [{"id": "b1", "is_default": True}])
    mock_api.respond("GET /boards/b1/columns", {"columns_version": 4, "columns": columns})
    mock_api.respond("PUT /boards/b1/columns", {"columns_version": 5, "columns": columns})

    is_error, _ = await call(
        mcp, "set_board_column_roles", {"project_id": P, "initial": "todo", "final": "backlog", "auto_archive": False}
    )

    assert not is_error
    assert mock_api.last.body == {
        "expected_version": 4,
        "columns": [
            {"key": "backlog", "name": "Backlog", "description": None, "auto_advance": False, "role": "final",
             "auto_merge": False, "auto_archive": False},
            {"key": "todo", "name": "To Do", "description": "x", "auto_advance": True, "role": "initial"},
            {"key": "production", "name": "Production", "description": None, "auto_advance": False, "role": "free"},
        ],
    }


async def test_set_board_column_roles_refuses_the_same_or_an_unknown_column_locally(
    mcp: Client, mock_api: MockApi
) -> None:
    mock_api.respond(f"GET /projects/{P}/boards", [{"id": "b1", "is_default": True}])
    mock_api.respond("GET /boards/b1/columns", {"columns_version": 0, "columns": [{"key": "backlog"}]})

    same, text = await call(mcp, "set_board_column_roles", {"project_id": P, "initial": "doing", "final": "doing"})
    unknown, unknown_text = await call(
        mcp, "set_board_column_roles", {"project_id": P, "initial": "backlog", "final": "nope"}
    )

    assert same and text.startswith("validacao: ")
    assert unknown and unknown_text.startswith("validacao: ") and "nope" in unknown_text
    assert [r.method for r in mock_api.requests if r.path == "/boards/b1/columns"] == ["GET"]


@pytest.mark.parametrize("value", ["spike", ""])
async def test_invalid_card_type_becomes_validacao(
    mcp: Client, mock_api: MockApi, value: str
) -> None:
    mock_api.respond(
        f"PATCH /cards/{C}",
        {
            "detail": [
                {
                    "loc": ["body", "type"],
                    "msg": "Input should be 'task', 'epic', 'bug' or 'study'",
                    "type": "enum",
                }
            ]
        },
        status=422,
    )
    is_error, text = await call(mcp, "update_card", {"card_id": C, "type": value})
    assert is_error and text.startswith("validacao: ")
    payload = json.loads(text.partition("\n")[2])
    assert payload["status"] == 422
    assert payload["detalhes"]["campos"] == [
        {"campo": "type", "regra": "Input should be 'task', 'epic', 'bug' or 'study'"}
    ]
    assert mock_api.last.body == {"type": value}

    mock_api.respond(
        f"POST /projects/{P}/cards",
        [{"loc": ["body", "type"], "msg": "Input should be 'task', 'epic', 'bug' or 'study'"}],
        status=422,
    )
    is_error, text = await call(mcp, "create_card", {"project_id": P, "title": "T", "type": value})
    assert is_error and text.startswith("validacao: ")
    assert mock_api.last.body == {"title": "T", "type": value}


async def test_update_agent_refuses_model_id_with_clear_model(mcp: Client, mock_api: MockApi) -> None:
    is_error, text = await call(mcp, "update_agent", {"project_id": P, "agent_id": A, "model_id": M, "clear_model": True})
    assert is_error and text.startswith("validacao:")
    assert mock_api.requests == []


@pytest.mark.parametrize(
    ("value", "flag"),
    [({"fallback_model_id": "f1"}, "clear_fallback_model"), ({"fallback_effort": "high"}, "clear_fallback_effort")],
)
async def test_update_agent_refuses_fallback_value_with_its_clear_flag(
    mcp: Client, mock_api: MockApi, value: dict[str, str], flag: str
) -> None:
    """Epic f80aaa16 (D9): each clear_* flag conflicts only with its own field; nothing reaches the API."""
    is_error, text = await call(mcp, "update_agent", {"project_id": P, "agent_id": A, **value, flag: True})
    assert is_error and text.startswith("validacao: ")
    assert f'"campo": "{flag}"' in text
    assert mock_api.requests == []


async def test_create_agent_defaults_send_no_fallback(mcp: Client) -> None:
    properties = (await tools(mcp))["create_agent"].input_schema["properties"]
    assert properties["fallback_model_id"]["default"] is None
    assert properties["fallback_effort"]["default"] is None
    update = (await tools(mcp))["update_agent"].input_schema["properties"]
    assert (update["clear_fallback_model"]["default"], update["clear_fallback_effort"]["default"]) == (False, False)


async def test_set_card_agentic_execution_requires_the_flag_and_reports_conflicts(
    mcp: Client, mock_api: MockApi
) -> None:
    catalog = await tools(mcp)
    assert catalog["set_card_agentic_execution"].input_schema["required"] == ["card_id", "enabled"]
    assert "agentic_execution" in (catalog["set_card_agentic_execution"].description or "")
    is_error, _ = await call(mcp, "set_card_agentic_execution", {"card_id": C})
    assert is_error
    assert mock_api.requests == []

    mock_api.respond(
        f"PATCH /cards/{C}/agentic-execution",
        {"detail": "Archived cards cannot be edited", "code": "card_not_editable"},
        status=409,
    )
    is_error, text = await call(mcp, "set_card_agentic_execution", {"card_id": C, "enabled": False})
    assert is_error and text.startswith("conflito: Archived cards cannot be edited")
    assert json.loads(text.partition("\n")[2])["code"] == "card_not_editable"


async def test_run_card_explains_the_active_run_precondition_and_keeps_the_flag(
    mcp: Client, mock_api: MockApi
) -> None:
    catalog = await tools(mcp)
    assert catalog["run_card"].input_schema["required"] == ["card_id"]
    description = catalog["run_card"].description or ""
    for term in ("Execução Agêntica", "sem execução ativa", "failed", "running", "conflito"):
        assert term in description, term
    mock_api.respond(
        f"POST /cards/{C}/run",
        {"detail": "Cards with status 'running' cannot run agents", "code": "conflict"},
        status=409,
    )
    is_error, text = await call(mcp, "run_card", {"card_id": C})
    assert is_error and text.startswith("conflito: Cards with status 'running' cannot run agents")


async def test_instructions_mention_the_board_move_manual_run_and_the_flag() -> None:
    from agentic_mcp.server import INSTRUCTIONS

    for name in ("board_id", "run_card", "set_card_agentic_execution", "agentic_execution"):
        assert name in INSTRUCTIONS, name
    # The manual-run summary matches the tool contract: works with the flag on or off, refuses active runs.
    assert (
        "`run_card` executa a cadeia da coluna na hora com a flag ligada ou desligada, "
        "desde que o card não tenha execução ativa"
    ) in INSTRUCTIONS


# ---------- Discover (feature 019) ----------


@pytest.mark.parametrize("confirm", [None, False])
async def test_discard_idea_requires_confirmation(mcp: Client, mock_api: MockApi, confirm: bool | None) -> None:
    arguments: dict[str, Any] = {"idea_id": I}
    if confirm is not None:
        arguments["confirm"] = confirm
    is_error, text = await call(mcp, "discard_idea", arguments)
    assert is_error
    assert text.startswith("validacao: descartar é definitivo; confirme com confirm=true após verificar com o usuário")
    assert mock_api.requests == []


@pytest.mark.parametrize("confirm", [None, False])
async def test_start_idea_refinement_requires_confirmation(mcp: Client, mock_api: MockApi, confirm: bool | None) -> None:
    arguments: dict[str, Any] = {"idea_id": I, "expected_revision": 2}
    if confirm is not None:
        arguments["confirm"] = confirm
    is_error, text = await call(mcp, "start_idea_refinement", arguments)
    assert is_error
    assert text.startswith("validacao: iniciar aciona o agente; confirme com confirm=true")
    assert mock_api.requests == []


async def test_start_idea_refinement_requires_the_revision(mcp: Client, mock_api: MockApi) -> None:
    schema = (await tools(mcp))["start_idea_refinement"].input_schema
    assert set(schema["required"]) == {"idea_id", "expected_revision"}
    is_error, _ = await call(mcp, "start_idea_refinement", {"idea_id": I, "confirm": True})
    assert is_error
    assert mock_api.requests == []


async def test_start_idea_refinement_tells_the_assistant_to_present_the_summary_first(mcp: Client) -> None:
    description = (await tools(mcp))["start_idea_refinement"].description or ""
    assert "get_idea" in description and "ok explícito" in description and "confirm=true" in description
    assert "idea_changed" in description and "de novo" in description
    assert "active_turn" in description


async def test_start_idea_refinement_refusals_pass_unchanged(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(f"POST /ideas/{I}/start", {"detail": "A ideia mudou", "code": "idea_changed"}, status=409)
    is_error, text = await call(mcp, "start_idea_refinement", {"idea_id": I, "expected_revision": 1, "confirm": True})
    assert is_error
    assert text.startswith("conflito: A ideia mudou\n")
    assert json.loads(text.partition("\n")[2])["code"] == "idea_changed"


async def test_send_idea_message_with_pending_questions_is_a_conflict(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(
        f"POST /ideas/{I}/messages",
        {"detail": "Responda as perguntas pendentes", "code": "questions_pending"},
        status=409,
    )
    is_error, text = await call(mcp, "send_idea_message", {"idea_id": I, "text": "Oi"})
    assert is_error
    assert text.startswith("conflito: Responda as perguntas pendentes\n")
    payload = json.loads(text.partition("\n")[2])
    assert (payload["code"], payload["status"]) == ("questions_pending", 409)


async def test_list_ideas_sends_several_statuses_as_a_repeated_param(mcp: Client, mock_api: MockApi) -> None:
    is_error, _ = await call(mcp, "list_ideas", {"project_id": P, "status": ["awaiting", "refining"]})
    assert not is_error
    assert mock_api.requests[0].query == [("status", "awaiting"), ("status", "refining")]
    is_error, _ = await call(mcp, "list_ideas", {"project_id": P, "status": ["awaiting", "open"]})
    assert is_error
    assert len(mock_api.requests) == 1


async def test_list_ideas_sends_q_and_passes_the_totals_through(mcp: Client, mock_api: MockApi) -> None:
    body = {"items": [], "next_offset": 50, "total": 7, "project_total": 30}
    mock_api.responses[f"GET /projects/{P}/ideas"] = (200, body)
    is_error, text = await call(mcp, "list_ideas", {"project_id": P, "q": "Média"})
    payload = json.loads(text)
    assert not is_error
    assert mock_api.requests[0].query == [("q", "Média")]
    assert (payload["total"], payload["project_total"], payload["next_offset"]) == (7, 30, 50)


async def test_list_ideas_description_mentions_search_statuses_and_totals(mcp: Client) -> None:
    description = (await tools(mcp))["list_ideas"].description or ""
    for term in ("título", "várias situações", "total", "project_total", "next_offset"):
        assert term in description


async def test_list_ideas_filters_by_status(mcp: Client, mock_api: MockApi) -> None:
    status = (await tools(mcp))["list_ideas"].input_schema["properties"]["status"]
    assert "awaiting" in json.dumps(status) and "refining" in json.dumps(status) and "discarded" in json.dumps(status)
    is_error, _ = await call(mcp, "list_ideas", {"project_id": P, "status": "open"})
    assert is_error
    assert mock_api.requests == []


async def test_answer_idea_questions_validates_the_answers(mcp: Client, mock_api: MockApi) -> None:
    schema = (await tools(mcp))["answer_idea_questions"].input_schema
    assert set(schema["required"]) == {"idea_id", "question_message_id", "answers"}
    is_error, _ = await call(
        mcp, "answer_idea_questions", {"idea_id": I, "question_message_id": "m1", "answers": [{"index": -1}]}
    )
    assert is_error
    assert mock_api.requests == []


async def test_create_idea_only_registers_and_does_not_trigger_the_agent(mcp: Client) -> None:
    description = (await tools(mcp))["create_idea"].description or ""
    assert "awaiting" in description and "sem acionar o agente" in description
    assert "start_idea_refinement" in description
    assert "active_turn" not in description and "runner_offline" not in description


async def test_conversation_tools_point_an_awaiting_idea_to_start_idea_refinement(mcp: Client) -> None:
    catalog = await tools(mcp)
    for name in ("send_idea_message", "answer_idea_questions", "close_idea"):
        description = catalog[name].description or ""
        for term in ("awaiting", "conflito/idea_not_started", "start_idea_refinement", "confirm=true"):
            assert term in description, (name, term)


async def test_get_note_points_to_the_start_step_after_create_idea(mcp: Client) -> None:
    description = (await tools(mcp))["get_note"].description or ""
    assert "create_idea" in description and "start_idea_refinement" in description and "confirm=true" in description


async def test_preparation_tools_require_the_revision_and_the_files(mcp: Client, mock_api: MockApi) -> None:
    catalog = await tools(mcp)
    assert set(catalog["update_idea_text"].input_schema["required"]) == {"idea_id", "text", "expected_revision"}
    assert set(catalog["add_idea_files"].input_schema["required"]) == {"idea_id", "files"}
    is_error, _ = await call(mcp, "update_idea_text", {"idea_id": I, "text": "x", "expected_revision": -1})
    assert is_error
    is_error, _ = await call(mcp, "add_idea_files", {"idea_id": I, "files": [{"name": "a.md"}]})
    assert is_error
    assert mock_api.requests == []


async def test_idea_changed_is_a_conflict_that_asks_to_read_again(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(
        f"PATCH /ideas/{I}", {"detail": "A ideia mudou", "code": "idea_changed"}, status=409
    )
    is_error, text = await call(mcp, "update_idea_text", {"idea_id": I, "text": "x", "expected_revision": 1})
    assert is_error
    assert text.startswith("conflito: A ideia mudou\n")
    assert json.loads(text.partition("\n")[2])["code"] == "idea_changed"
    description = (await tools(mcp))["update_idea_text"].description or ""
    assert "idea_changed" in description and "get_idea" in description


async def test_update_idea_title_requires_both_titles_and_describes_the_rules(mcp: Client, mock_api: MockApi) -> None:
    catalog = await tools(mcp)
    tool_ = catalog["update_idea_title"]
    assert set(tool_.input_schema["required"]) == {"idea_id", "title", "expected_title"}
    assert tool_.annotations is not None and tool_.annotations.read_only_hint is False
    description = tool_.description or ""
    for term in ("120", "independente do texto", "expected_title", "get_idea", "não aciona o agente", "espaço"):
        assert term in description, term
    assert "primeira linha" in (catalog["create_idea"].description or "")
    assert "título" in (catalog["update_idea_text"].description or "")
    assert "update_idea_title" in (catalog["update_idea_text"].description or "")
    is_error, _ = await call(mcp, "update_idea_title", {"idea_id": I, "title": "x"})
    assert is_error
    assert mock_api.requests == []


@pytest.mark.parametrize(
    ("status", "code", "category"),
    [
        (422, "idea_title_invalid", "validacao"),
        (409, "idea_not_refining", "conflito"),
        (409, "technical_conversation", "conflito"),
    ],
)
async def test_update_idea_title_passes_the_refusals_unchanged(
    mcp: Client, mock_api: MockApi, status: int, code: str, category: str
) -> None:
    mock_api.respond(f"PUT /ideas/{I}/title", {"detail": "Recusado", "code": code}, status=status)
    is_error, text = await call(mcp, "update_idea_title", {"idea_id": I, "title": "x", "expected_title": "y"})
    assert is_error
    assert text.startswith(f"{category}: Recusado\n")
    assert json.loads(text.partition("\n")[2])["code"] == code


async def test_update_idea_title_concurrent_change_returns_the_current_title(mcp: Client, mock_api: MockApi) -> None:
    body = {"detail": "O título mudou", "code": "idea_title_changed", "current_title": "Outro título"}
    mock_api.respond(f"PUT /ideas/{I}/title", body, status=409)
    is_error, text = await call(mcp, "update_idea_title", {"idea_id": I, "title": "x", "expected_title": "y"})
    assert is_error
    assert text.startswith("conflito: O título mudou\n")
    payload = json.loads(text.partition("\n")[2])
    assert (payload["code"], payload["detalhes"]["current_title"]) == ("idea_title_changed", "Outro título")


async def test_add_idea_files_returns_the_idea_and_the_rejected_files(mcp: Client, mock_api: MockApi) -> None:
    rejected = [{"name": "a.txt", "code": "file_name_invalid", "message": "Só .md"}]
    mock_api.respond(f"POST /ideas/{I}/files", {"idea": {"id": I}, "rejected": rejected})
    is_error, text = await call(mcp, "add_idea_files", {"idea_id": I, "files": [{"name": "a.txt", "content": "x"}]})
    assert not is_error, text
    assert json.loads(text) == {"idea": {"id": I}, "rejected": rejected}


async def test_get_idea_file_returns_the_whole_content(mcp: Client, mock_api: MockApi) -> None:
    content = "linha\n" * 10_000
    mock_api.respond(f"GET /ideas/{I}/files/f1", {"id": "f1", "name": "a.md", "content": content})
    is_error, text = await call(mcp, "get_idea_file", {"idea_id": I, "file_id": "f1"})
    assert not is_error, text
    result = json.loads(text)
    assert result["content"] == content and "truncated" not in result


async def test_turn_starting_tools_explain_the_polling(mcp: Client) -> None:
    catalog = await tools(mcp)
    for name in ("send_idea_message", "answer_idea_questions"):
        assert "active_turn" in (catalog[name].description or ""), name


async def test_instructions_mention_the_idea_to_epic_flow() -> None:
    from agentic_mcp.server import INSTRUCTIONS

    assert "create_idea" in INSTRUCTIONS and "confirm_idea" in INSTRUCTIONS
    assert "ideia → preparar → iniciar → conversar → PRD → épico" in INSTRUCTIONS
    assert "Entrega" not in INSTRUCTIONS and "fase" not in INSTRUCTIONS


async def test_instructions_explain_that_creating_an_idea_does_not_trigger_the_agent(mcp: Client) -> None:
    from agentic_mcp.server import INSTRUCTIONS

    catalog = await tools(mcp)
    for name in (
        "update_idea_text",
        "add_idea_files",
        "get_idea_file",
        "delete_idea_file",
        "add_idea_link",
        "delete_idea_link",
        "start_idea_refinement",
    ):
        assert name in catalog and f"`{name}`" in INSTRUCTIONS, name
    assert "`create_idea` só registra a ideia" in INSTRUCTIONS and "não aciona o agente" in INSTRUCTIONS
    assert "`start_idea_refinement`" in INSTRUCTIONS and "ok explícito" in INSTRUCTIONS
    assert "único gatilho do agente" in INSTRUCTIONS
    assert "`idea_changed`" in INSTRUCTIONS and "apresente o resumo de novo" in INSTRUCTIONS
    assert "iniciar o refinamento exigem `confirm=true`" in INSTRUCTIONS


async def test_discover_import_instructions_mention_the_start_step() -> None:
    from agentic_mcp.server import INSTRUCTIONS

    note_flow = INSTRUCTIONS[INSTRUCTIONS.index("Para levar uma nota ao Discover") :]
    assert "`create_idea`" in note_flow and "`start_idea_refinement`" in note_flow
    assert "o agente só começa depois do passo de iniciar" in note_flow


async def test_card_key_requires_the_project(mcp: Client, mock_api: MockApi) -> None:
    is_error, text = await call(mcp, "get_card", {"card_id": "SPEC-7"})
    assert is_error and text.startswith("validacao: informe project_id para usar a chave do card")
    assert mock_api.requests == []


async def test_kanban_board_orders_by_the_columns_of_the_cards_board(mcp: Client, mock_api: MockApi) -> None:
    cards = [
        {"id": "2", "board_id": "b1", "column": "doing", "position": 0},
        {"id": "1", "board_id": "b1", "column": "c_1a2b3c4d", "position": 0},
    ]
    mock_api.respond(f"GET /projects/{P}/board", cards)
    columns = [{"key": k} for k in ("backlog", "c_1a2b3c4d", "doing", "production")]
    mock_api.respond("GET /boards/b1/columns", {"columns": columns})
    _, text = await call(mcp, "get_kanban_board", {"project_id": P})
    assert [c["id"] for c in json.loads(text)["items"]] == ["1", "2"]


async def test_get_card_handoff_picks_the_agent_and_version(mcp: Client, mock_api: MockApi) -> None:
    latest = {"agent_id": A, "seq": 3, "version": 2, "content": {"summary": "S"}}
    older = {"agent_id": A, "seq": 1, "version": 1, "content": {"summary": "Old"}}
    mock_api.respond(
        f"GET /cards/{C}/handoffs",
        {
            "producers": [],
            "agents": [
                {
                    "key": A,
                    "agent_id": A,
                    "latest": latest,
                    "versions": [{"seq": 3, "version": 2}, {"seq": 1, "version": 1}],
                }
            ],
        },
    )
    mock_api.respond(f"GET /cards/{C}/handoff-versions/1", older)
    is_error, text = await call(mcp, "get_card_handoff", {"card_id": C, "agent_id": A})
    assert not is_error and json.loads(text)["version"] == 2
    is_error, text = await call(mcp, "get_card_handoff", {"card_id": C, "agent_id": A, "version": 1})
    assert not is_error and json.loads(text)["seq"] == 1
    is_error, text = await call(mcp, "get_card_handoff", {"card_id": C, "agent_id": "other-agent"})
    assert is_error and text.startswith("nao_encontrado:")


async def test_get_card_handoff_returns_the_refs_by_seq(mcp: Client, mock_api: MockApi) -> None:
    refs = {"files": [], "commits": [{"sha": "abcdef1", "url": None}], "pr_url": "https://github.com/a/b/pull/1", "checks": []}
    latest = {"agent_id": A, "seq": 3, "version": 3, "content": {"summary": "S"}, "refs": refs}
    mock_api.respond(f"GET /cards/{C}/handoff-versions/3", latest)
    is_error, text = await call(mcp, "get_card_handoff", {"card_id": C, "seq": 3})
    assert not is_error and json.loads(text)["refs"] == refs


async def test_update_card_handoff_has_no_refs_parameter_and_says_refs_are_kept(mcp: Client) -> None:
    tool = next(t for t in (await mcp.list_tools()).tools if t.name == "update_card_handoff")
    assert not {"refs", "references", "column_key"} & set(tool.input_schema["properties"])
    assert {"agent_id", "extras"} <= set(tool.input_schema["properties"])
    assert "handoff_refs_read_only" in (tool.description or "")
    assert "mantém" in (tool.description or "")


async def test_update_card_handoff_refs_refusal_is_a_validation_error(mcp: Client, mock_api: MockApi) -> None:
    detail = "As referências do handoff não são editáveis; a nova versão mantém as da versão anterior."
    mock_api.respond(f"POST /cards/{C}/handoffs", {"detail": detail, "code": "handoff_refs_read_only"}, status=422)
    arguments = {"card_id": C, "agent_id": A, "summary": "S", "decisions": [], "pending": [], "risks": []}
    is_error, text = await call(mcp, "update_card_handoff", arguments)
    assert is_error and text.startswith("validacao:") and "não são editáveis" in text


async def test_get_card_handoff_validates_seq_and_version_args(mcp: Client, mock_api: MockApi) -> None:
    is_error, text = await call(mcp, "get_card_handoff", {"card_id": C, "version": 1})
    assert is_error and text.startswith("validacao: version exige agent_id")
    is_error, text = await call(mcp, "get_card_handoff", {"card_id": C, "seq": 1, "version": 1})
    assert is_error and text.startswith("validacao: use seq ou version")
    is_error, text = await call(mcp, "get_card_handoff", {"card_id": C, "seq": 1, "agent_id": A})
    assert is_error and text.startswith("validacao: use seq ou agent_id")
    assert mock_api.requests == []


async def test_update_card_handoff_of_a_running_card_is_a_conflict(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(f"POST /cards/{C}/handoffs", {"detail": "O card está em execução", "code": "card_running"}, status=409)
    arguments = {"card_id": C, "agent_id": A, "summary": "S", "decisions": [], "pending": [], "risks": []}
    is_error, text = await call(mcp, "update_card_handoff", arguments)
    assert is_error and text.startswith("conflito: O card está em execução")


async def test_instructions_mention_the_handoff_tools() -> None:
    from agentic_mcp.server import INSTRUCTIONS

    for name in ("context_manifest", "get_card_handoff", "update_card_handoff"):
        assert name in INSTRUCTIONS, name
    assert "set_column_handoff" not in INSTRUCTIONS


# ---------- agent context manifest ----------


async def test_update_agent_returns_manifest_breaks_chain_conflict(mcp: Client, mock_api: MockApi) -> None:
    mock_api.respond(
        f"PATCH /projects/{P}/agents/{A}",
        {
            "detail": "Alterar o manifesto quebra uma cadeia em uso.",
            "code": "manifest_breaks_chain",
            "usages": [{"target": "doing", "position": 0}],
        },
        status=409,
    )
    manifest = {"schema_version": 1, "read": {"card": True}, "produce": None}
    is_error, text = await call(
        mcp, "update_agent", {"project_id": P, "agent_id": A, "context_manifest": manifest}
    )
    assert is_error and text.startswith("conflito:")
    payload = json.loads(text.splitlines()[1])
    assert payload["code"] == "manifest_breaks_chain"
    assert payload["detalhes"]["usages"] == [{"target": "doing", "position": 0}]


@pytest.mark.parametrize("tool_name", ["create_agent", "update_agent"])
async def test_agent_tools_expose_context_manifest(mcp: Client, tool_name: str) -> None:
    tool_def = (await tools(mcp))[tool_name]
    assert "context_manifest" in tool_def.input_schema["properties"]
    assert "warnings" in (tool_def.description or "")


@pytest.mark.parametrize("tool_name", ["list_agents", "get_agent"])
async def test_agent_read_tools_mention_context_manifest(mcp: Client, tool_name: str) -> None:
    description = (await tools(mcp))[tool_name].description or ""
    assert "context_manifest" in description


@pytest.mark.parametrize("tool_name", ["create_agent", "update_agent"])
async def test_invalid_actions_come_back_as_validation_errors_on_actions(
    mcp: Client, mock_api: MockApi, tool_name: str
) -> None:
    detail = {
        "detail": "Invalid actions",
        "code": "validation_error",
        "errors": [{"loc": ["body", "actions", 0], "msg": "blocked action: delete_card"}],
    }
    if tool_name == "create_agent":
        mock_api.respond(f"POST /projects/{P}/agents", detail, status=422)
        arguments: dict[str, Any] = {"project_id": P, "name": "Dev", "prompt": "x", "actions": ["delete_card"]}
    else:
        mock_api.respond(f"PATCH /projects/{P}/agents/{A}", detail, status=422)
        arguments = {"project_id": P, "agent_id": A, "actions": ["delete_card"]}
    is_error, text = await call(mcp, tool_name, arguments)
    assert is_error and text.startswith("validacao: ")
    assert "actions.0" in text and "blocked action: delete_card" in text


@pytest.mark.parametrize("tool_name", ["create_agent", "update_agent"])
async def test_agent_tools_describe_skills_and_actions_as_rules(mcp: Client, tool_name: str) -> None:
    schema = (await tools(mcp))[tool_name].input_schema["properties"]
    for field in ("skills", "actions"):
        assert "A lista é regra" in schema[field]["description"]


@pytest.mark.parametrize(
    ("tool_name", "rule_phrase"),
    [
        ("list_agents", "a seleção é regra"),
        ("get_agent", "a lista é regra"),
    ],
)
async def test_agent_read_tools_describe_skills_and_actions_as_rules(
    mcp: Client, tool_name: str, rule_phrase: str
) -> None:
    description = (await tools(mcp))[tool_name].description or ""
    assert "skills" in description and "actions" in description
    assert rule_phrase in description


async def test_agent_tools_document_global_agents_and_project_id(mcp: Client) -> None:
    catalog = await tools(mcp)

    for name in ("list_agents", "get_agent", "create_agent", "update_agent", "delete_agent"):
        tool_def = catalog[name]
        desc = tool_def.description or ""
        assert "global" in desc.lower(), name
        assert "project_id" in desc, name
        assert "project_id" in tool_def.input_schema.get("required", []), name

    assert "project_id" in (catalog["list_agents"].description or "")
    assert "usages" in (catalog["get_agent"].description or "")
    assert "usages" in (catalog["delete_agent"].description or "")
    assert "422" in (catalog["update_agent"].description or "")

    create_schema = catalog["create_agent"].input_schema["properties"]
    assert create_schema["is_global"]["default"] is False
    assert "is_global" in create_schema["name"]["description"]

    update_schema = catalog["update_agent"].input_schema["properties"]
    assert update_schema["is_global"]["default"] is None
    assert "422" in update_schema["is_global"]["description"]


# ---------- Notes (epic bc12fa44, D2, D5, D9) ----------


async def test_list_notes_validates_status_and_limit_bounds(mcp: Client, mock_api: MockApi) -> None:
    schema = (await tools(mcp))["list_notes"].input_schema["properties"]
    assert schema["status"]["default"] == "active"
    assert "archived" in json.dumps(schema["status"]) and "all" in json.dumps(schema["status"])
    limit_int = next(branch for branch in schema["limit"]["anyOf"] if branch.get("type") == "integer")
    assert (limit_int["minimum"], limit_int["maximum"]) == (1, 100)
    for args in ({"status": "deleted"}, {"limit": 0}, {"limit": 101}):
        is_error, _ = await call(mcp, "list_notes", args)
        assert is_error, args
    assert mock_api.requests == []


async def test_create_note_enforces_text_limit_and_non_blank(mcp: Client, mock_api: MockApi) -> None:
    text_schema = (await tools(mcp))["create_note"].input_schema["properties"]["text"]
    assert "20.000" in text_schema["description"]
    assert (text_schema["minLength"], text_schema["maxLength"]) == (1, 20_000)
    for bad_text in ("", "   ", "a" * 20_001):
        is_error, text = await call(mcp, "create_note", {"text": bad_text})
        assert is_error, len(bad_text)
        if bad_text == "   ":
            assert text.startswith("validacao: ")
    assert mock_api.requests == []


async def test_update_note_validates_clear_project_and_empty_payload(mcp: Client, mock_api: MockApi) -> None:
    for args in (
        {"note_id": N},
        {"note_id": N, "project_id": P, "clear_project": True},
        {"note_id": N, "text": "   "},
    ):
        is_error, text = await call(mcp, "update_note", args)
        assert is_error and text.startswith("validacao: "), args
    assert mock_api.requests == []


async def test_archive_note_is_reversible_without_confirm(mcp: Client) -> None:
    archive = (await tools(mcp))["archive_note"]
    assert "confirm" not in archive.input_schema.get("properties", {})
    assert archive.annotations is not None and archive.annotations.destructive_hint is False


async def test_instructions_document_notes_scope_and_discover_import() -> None:
    from agentic_mcp.server import INSTRUCTIONS

    for term in ("list_notes", "get_note", "create_note", "update_note", "archive_note", "reopen_note", "create_idea"):
        assert term in INSTRUCTIONS, term
    assert "read" in INSTRUCTIONS and "write" in INSTRUCTIONS


def test_cli_harnesses_description_matches_backend_registry() -> None:
    """The hand-written harness list in model_id/fallback_model_id descriptions mirrors the backend registry."""
    from app.core.harnesses import cli_harnesses

    from agentic_mcp.tools._common import CLI_HARNESSES

    assert set(re.findall(r'harness="([^"]+)"', CLI_HARNESSES)) == set(cli_harnesses())


async def test_list_models_description_harnesses_match_backend_registry(mcp: Client) -> None:
    """list_models cites exactly the CLI harnesses of the backend registry (plus litellm as the excluded one)."""
    from app.core.harnesses import cli_harnesses

    description = (await tools(mcp))["list_models"].description or ""
    cited = set(re.findall(r'harness="([^"]+)"', description)) - {"litellm"}
    assert cited == set(cli_harnesses())


AGENT_ACTIONS_FILE = REPO_ROOT / "contracts" / "agent-actions.json"


def _catalog_actions() -> dict[str, dict[str, Any]]:
    actions = json.loads(AGENT_ACTIONS_FILE.read_text(encoding="utf-8"))["actions"]
    return {action["name"]: action for action in actions}


async def test_every_registered_tool_is_in_the_agent_actions_catalog(mcp: Client) -> None:
    """Epic 1cc2aba3 D2: a tool registered outside contracts/agent-actions.json (or left there after it was
    removed) fails here, so each new operation is classified in the same PR."""
    registered = set(await tools(mcp))
    cataloged = set(_catalog_actions())
    assert registered - cataloged == set(), "registered tools missing from contracts/agent-actions.json"
    assert cataloged - registered == set(), "catalog entries without a registered tool"


async def test_consulta_group_has_only_read_only_tools(mcp: Client) -> None:
    registered = await tools(mcp)
    consulta = {name for name, action in _catalog_actions().items() if action.get("group") == "consulta"}
    assert consulta
    assert {name for name in consulta if (registered[name].annotations or ToolAnnotations()).read_only_hint is not True} == set()
    assert "list_agent_actions" in consulta


async def test_list_agent_actions_takes_no_parameters(mcp: Client) -> None:
    tool = (await tools(mcp))["list_agent_actions"]
    assert tool.input_schema.get("properties", {}) == {}


async def test_list_agents_refuses_untagged_with_tag_ids(mcp: Client, mock_api: MockApi) -> None:
    is_error, text = await call(mcp, "list_agents", {"project_id": P, "untagged": True, "tag_ids": ["t1"]})
    assert is_error and text.startswith("validacao: ")
    assert mock_api.requests == []


async def test_update_agent_tag_requires_at_least_one_field(mcp: Client, mock_api: MockApi) -> None:
    is_error, text = await call(mcp, "update_agent_tag", {"tag_id": "t1"})
    assert is_error and text.startswith("validacao: ")
    assert mock_api.requests == []


async def test_agent_tag_descriptions_and_instructions(mcp: Client) -> None:
    from agentic_mcp.server import INSTRUCTIONS

    catalog = await tools(mcp)
    assert "tags" in (catalog["get_agent"].description or "")
    assert "tag_ids" in (catalog["create_agent"].description or "")
    assert "tag_ids" in (catalog["update_agent"].description or "")
    for name in ("list_agent_tags", "create_agent_tag", "update_agent_tag", "delete_agent_tag"):
        assert name in INSTRUCTIONS, name


async def test_submit_technical_review_documents_the_focused_adjustment(mcp: Client) -> None:
    description = (await tools(mcp))["submit_technical_review"].description or ""
    assert "Ajuste focado" in description
    assert "pendentes" in description
    assert "start_complementary_round" in description


async def test_server_instructions_mention_the_complementary_round_flow(mcp: Client) -> None:
    from agentic_mcp.server import INSTRUCTIONS

    for name in ("start_complementary_round", "cancel_complementary_round", "confirm_technical_changes"):
        assert name in INSTRUCTIONS
