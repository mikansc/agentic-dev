import sqlite3
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.models.enums import TokenScope
from app.schemas.personal_token import PersonalTokenCreate
from app.schemas.repo_template import (
    MAX_FILE_BYTES,
    MAX_TEMPLATE_FILES,
    MAX_TOTAL_BYTES,
    TemplateDefinition,
    TemplateParameterSpec,
    TemplateProjectDefaults,
)
from app.services import personal_tokens
from app.services.errors import ValidationFailed
from app.services.repo_templates import (
    BUILTIN_BLANK_TEMPLATE_NAME,
    ensure_builtin_blank_template,
    interpolate_template,
)
from tests.conftest import run_db
from tests.test_migration_0002_data import alembic_config


def test_0040_migration_upgrade_and_downgrade(tmp_path: Path) -> None:
    db_file = tmp_path / "m.db"
    cfg = alembic_config(db_file)
    command.upgrade(cfg, "0040")
    with sqlite3.connect(db_file) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"repo_templates", "user_github_pats"} <= tables
        rt_cols = {row[1] for row in conn.execute("PRAGMA table_info(repo_templates)")}
        assert rt_cols == {"id", "name", "description", "is_builtin", "definition", "created_at", "updated_at"}
        pat_cols = {row[1] for row in conn.execute("PRAGMA table_info(user_github_pats)")}
        assert pat_cols == {"user_id", "token_encrypted", "github_login", "scopes", "created_at", "updated_at"}

    command.downgrade(cfg, "0039")
    with sqlite3.connect(db_file) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "repo_templates" not in tables
        assert "user_github_pats" not in tables

    command.upgrade(cfg, "0040")


def test_startup_seed_em_branco_is_idempotent(client: TestClient) -> None:
    resp = client.get("/api/v1/repo-templates")
    assert resp.status_code == 200
    items = resp.json()
    builtins = [item for item in items if item["is_builtin"]]
    assert len(builtins) == 1
    blank = builtins[0]
    assert blank["name"] == BUILTIN_BLANK_TEMPLATE_NAME
    assert set(blank["definition"]["files"].keys()) == {
        "README.md",
        "AGENTS.md",
        ".agents/rules/graphify.md",
        ".agents/rules/rtk.md",
    }

    # Updating description and re-running the seed must neither duplicate nor overwrite.
    edit_resp = client.put(
        f"/api/v1/repo-templates/{blank['id']}",
        json={"description": "Descrição customizada"},
    )
    assert edit_resp.status_code == 200

    import asyncio

    created_again = asyncio.run(ensure_builtin_blank_template(db.session))
    assert created_again is False

    after = client.get("/api/v1/repo-templates").json()
    assert len([item for item in after if item["name"] == BUILTIN_BLANK_TEMPLATE_NAME]) == 1
    assert after[0]["description"] == "Descrição customizada"


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "bad-extra", "unknown_field": 123, "definition": {}},
        {"name": "bad-def-extra", "definition": {"extra_key": True}},
        {
            "name": "bad-param-type",
            "definition": {"parameters": [{"name": "foo", "type": "number"}]},
        },
        *[
            {
                "name": f"collide-{builtin_var}",
                "definition": {"parameters": [{"name": builtin_var, "type": "string"}]},
            }
            for builtin_var in ("repo_name", "owner", "project_name", "description", "default_branch")
        ],
        {
            "name": "select-no-options",
            "definition": {"parameters": [{"name": "env", "type": "select"}]},
        },
        *[
            {
                "name": f"unsafe-{idx}",
                "definition": {"files": {bad_path: "x"}},
            }
            for idx, bad_path in enumerate(
                [
                    "../secret.txt",
                    "a/../b.txt",
                    ".",
                    "dir/.",
                    "dir\\file.txt",
                    "/etc/passwd",
                    "~/notes.md",
                    ".git/config",
                    ".git",
                    "trailing/",
                    "a//b.txt",
                ]
            )
        ],
        {
            "name": "bad-adr-dir",
            "definition": {"project_defaults": {"adr_dir": "../outside"}},
        },
        {
            "name": "too-many-files",
            "definition": {"files": {f"file_{i}.txt": "x" for i in range(MAX_TEMPLATE_FILES + 1)}},
        },
        {
            "name": "file-too-large",
            "definition": {"files": {"big.txt": "a" * (MAX_FILE_BYTES + 1)}},
        },
        {
            "name": "total-too-large",
            "definition": {
                "files": {
                    f"chunk_{i}.txt": "a" * (MAX_FILE_BYTES)
                    for i in range((MAX_TOTAL_BYTES // MAX_FILE_BYTES) + 1)
                }
            },
        },
    ],
)
def test_create_and_update_reject_invalid_payloads(client: TestClient, payload: dict[str, Any]) -> None:
    create_resp = client.post("/api/v1/repo-templates", json=payload)
    assert create_resp.status_code == 422

    # Also verify PUT validates with 422 on an existing custom template.
    valid = client.post("/api/v1/repo-templates", json={"name": f"valid-{payload['name']}"})
    assert valid.status_code == 201
    template_id = valid.json()["id"]
    put_resp = client.put(f"/api/v1/repo-templates/{template_id}", json=payload)
    assert put_resp.status_code == 422


def test_interpolate_template_paths_and_contents() -> None:
    definition = TemplateDefinition(
        parameters=[
            TemplateParameterSpec(name="service_name", type="string", required=True),
            TemplateParameterSpec(name="use_docker", type="boolean", default=True),
            TemplateParameterSpec(name="license_kind", type="select", options=["mit", "apache"], default="mit"),
        ],
        files={
            "services/{{service_name}}/README.md": (
                "# {{project_name}} ({{owner}}/{{repo_name}})\n"
                "Branch: {{default_branch}}\n"
                "Desc: {{description}}\n"
                "Docker: {{use_docker}} | License: {{license_kind}}\n"
                "Literal: ${{github.sha}}\n"
            ),
        },
    )

    rendered = interpolate_template(
        definition,
        repo_name="orders-api",
        owner="acme",
        project_name="Orders API",
        description="Core orders service",
        default_branch="develop",
        parameter_values={"service_name": "orders", "use_docker": False},
    )
    assert list(rendered.keys()) == ["services/orders/README.md"]
    content = rendered["services/orders/README.md"]
    assert "# Orders API (acme/orders-api)" in content
    assert "Branch: develop" in content
    assert "Desc: Core orders service" in content
    assert "Docker: false | License: mit" in content
    assert "Literal: ${{github.sha}}" in content

    # Missing required parameter raises ValidationFailed
    with pytest.raises(ValidationFailed):
        interpolate_template(
            definition,
            repo_name="orders-api",
            owner="acme",
            project_name="Orders API",
        )

    # Post-interpolation path traversal is rejected
    with pytest.raises(ValidationFailed):
        interpolate_template(
            definition,
            repo_name="orders-api",
            owner="acme",
            project_name="Orders API",
            parameter_values={"service_name": "../escape"},
        )

    # Post-interpolation .git/ path is rejected
    git_def = TemplateDefinition(
        parameters=[TemplateParameterSpec(name="folder", type="string", required=True)],
        files={"{{folder}}/config": "bad"},
    )
    with pytest.raises(ValidationFailed):
        interpolate_template(
            git_def,
            repo_name="orders-api",
            owner="acme",
            project_name="Orders API",
            parameter_values={"folder": ".git"},
        )


def test_builtin_template_protection(client: TestClient) -> None:
    items = client.get("/api/v1/repo-templates").json()
    blank = next(item for item in items if item["is_builtin"])

    delete_resp = client.delete(f"/api/v1/repo-templates/{blank['id']}")
    assert delete_resp.status_code == 409
    assert delete_resp.json()["code"] == "template_protected"

    rename_resp = client.put(
        f"/api/v1/repo-templates/{blank['id']}",
        json={"name": "outro nome"},
    )
    assert rename_resp.status_code == 409
    assert rename_resp.json()["code"] == "template_protected"


def test_member_and_token_access(
    client: TestClient,
    anonymous_client: TestClient,
    login_as: Any,
) -> None:
    member_client, member = login_as(role="member", github_login="devmember")

    # Member without settings.manage can list (including built-in), create, get, update, delete
    listed = member_client.get("/api/v1/repo-templates")
    assert listed.status_code == 200
    assert any(item["name"] == BUILTIN_BLANK_TEMPLATE_NAME for item in listed.json())

    created = member_client.post(
        "/api/v1/repo-templates",
        json={
            "name": "Python Service",
            "description": "FastAPI service template",
            "definition": {
                "parameters": [{"name": "pkg", "type": "string", "required": True}],
                "files": {"{{pkg}}/__init__.py": ""},
                "project_defaults": {"default_branch": "main", "adr_dir": "docs/adr"},
            },
        },
    )
    assert created.status_code == 201
    template_id = created.json()["id"]

    # Case-insensitive duplicate name rejected with 409 conflict
    dup = member_client.post("/api/v1/repo-templates", json={"name": "python service"})
    assert dup.status_code == 409
    assert dup.json()["code"] == "conflict"

    fetched = member_client.get(f"/api/v1/repo-templates/{template_id}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Python Service"

    updated = member_client.put(
        f"/api/v1/repo-templates/{template_id}",
        json={"name": "Python API", "description": "Updated"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Python API"

    deleted = member_client.delete(f"/api/v1/repo-templates/{template_id}")
    assert deleted.status_code == 204
    assert member_client.get(f"/api/v1/repo-templates/{template_id}").status_code == 404

    # Personal access tokens: write succeeds, read is rejected on writes, runner is rejected everywhere
    async def create_tokens(session: AsyncSession) -> tuple[str, str, str]:
        write_issued = await personal_tokens.issue(
            session, member.id, PersonalTokenCreate(name="w", scope=TokenScope.WRITE)
        )
        read_issued = await personal_tokens.issue(
            session, member.id, PersonalTokenCreate(name="r", scope=TokenScope.READ)
        )
        runner_issued = await personal_tokens.issue(
            session, member.id, PersonalTokenCreate(name="rn", scope=TokenScope.RUNNER)
        )
        return write_issued.token, read_issued.token, runner_issued.token

    write_tok, read_tok, runner_tok = run_db(create_tokens)

    assert anonymous_client.get(
        "/api/v1/repo-templates", headers={"Authorization": f"Bearer {read_tok}"}
    ).status_code == 200
    read_write_resp = anonymous_client.post(
        "/api/v1/repo-templates",
        json={"name": "From Read Token"},
        headers={"Authorization": f"Bearer {read_tok}"},
    )
    assert read_write_resp.status_code == 403
    assert read_write_resp.json()["code"] == "token_read_only"

    runner_resp = anonymous_client.get(
        "/api/v1/repo-templates", headers={"Authorization": f"Bearer {runner_tok}"}
    )
    assert runner_resp.status_code == 403
    assert runner_resp.json()["code"] == "runner_scope_not_allowed"

    pat_create = anonymous_client.post(
        "/api/v1/repo-templates",
        json={"name": "From Write Token"},
        headers={"Authorization": f"Bearer {write_tok}"},
    )
    assert pat_create.status_code == 201


def test_project_from_template_schema_defaults_and_validation() -> None:
    from pydantic import ValidationError

    from app.schemas.repo_template import ProjectDefaultsOverride, ProjectFromTemplateCreate

    data = ProjectFromTemplateCreate(repo_name="  orders-api  ", gitignore_template="  ", license_template="MIT")
    assert data.repo_name == "orders-api"
    assert data.template_name is None  # the service supplies "em branco"
    assert data.project_name is None  # the service falls back to repo_name
    assert data.gitignore_template is None
    assert data.license_template == "MIT"
    assert data.parameters == {}
    assert data.project_defaults is None

    for invalid in ("../escape", "name with space", ".", ".."):
        with pytest.raises(ValidationError):
            ProjectFromTemplateCreate(repo_name=invalid)
    with pytest.raises(ValidationError):
        ProjectFromTemplateCreate(repo_name="x", owner="bad owner")
    with pytest.raises(ValidationError):
        ProjectFromTemplateCreate(repo_name="x", parameters={"env": 3})  # type: ignore[dict-item]

    # Omitted overrides keep the template's values; an explicit null on a NOT NULL field is refused.
    override = ProjectDefaultsOverride(worktree_setup_command=None)
    assert override.model_fields_set == {"worktree_setup_command"}
    with pytest.raises(ValidationError):
        ProjectDefaultsOverride(default_branch=None)
    with pytest.raises(ValidationError):
        ProjectDefaultsOverride(adr_dir=None)


def test_render_template_interpolates_files_and_project_defaults() -> None:
    from app.services.repo_templates import render_template

    definition = TemplateDefinition(
        parameters=[TemplateParameterSpec(name="service_name", type="string", required=True)],
        files={"services/{{service_name}}/README.md": "# {{project_name}} on {{default_branch}}\n"},
        project_defaults=TemplateProjectDefaults(
            default_branch="release/{{owner}}",
            worktree_setup_command="npm run setup -- {{service_name}}",
            adr_dir="docs/{{service_name}}/adr",
        ),
    )

    rendered = render_template(
        definition,
        repo_name="orders",
        owner="acme",
        project_name="Orders",
        parameter_values={"service_name": "orders"},
    )

    assert rendered.files == {"services/orders/README.md": "# Orders on release/acme\n"}
    assert rendered.project_defaults.default_branch == "release/acme"
    assert rendered.project_defaults.worktree_setup_command == "npm run setup -- orders"
    assert rendered.project_defaults.adr_dir == "docs/orders/adr"

    # An explicit default_branch override changes both the built-in and the rendered defaults.
    merged = TemplateProjectDefaults(
        default_branch="trunk",
        worktree_setup_command="npm ci",
        adr_dir="docs/adr",
    )
    overridden = render_template(
        definition,
        repo_name="orders",
        owner="acme",
        project_name="Orders",
        project_defaults=merged,
        parameter_values={"service_name": "orders"},
    )
    assert overridden.files["services/orders/README.md"] == "# Orders on trunk\n"
    assert overridden.project_defaults.default_branch == "trunk"

    # A parameter that renders an invalid default is a 422, not a 500.
    traversal = TemplateDefinition(
        parameters=[TemplateParameterSpec(name="dir", type="string", required=True)],
        files={},
        project_defaults=TemplateProjectDefaults(
            default_branch="main",
            worktree_setup_command=None,
            adr_dir="{{dir}}",
        ),
    )
    with pytest.raises(ValidationFailed):
        render_template(
            traversal,
            repo_name="orders",
            owner="acme",
            project_name="Orders",
            parameter_values={"dir": "../outside"},
        )
