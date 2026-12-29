"""Issue #493: a PR that changes tests must record the negative verification in its body
(.agents/rules/backend-tests.md, .agents/rules/frontend-tests.md). The CI of the PR must check it: a job that runs again
when the body is edited and reads `github.event.pull_request.body` looking for the `## Verificação negativa` section."""

from pathlib import Path
from typing import Any

import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
SECTION = "Verificação negativa"


def _triggers(workflow: dict[Any, Any]) -> dict[str, Any]:
    # PyYAML reads the `on:` key as the boolean True.
    on = workflow.get("on", workflow.get(True)) or {}
    return {name: None for name in on} if isinstance(on, list) else ({on: None} if isinstance(on, str) else on)


def _runs_on_body_edit(workflow: dict[Any, Any]) -> bool:
    pull_request = _triggers(workflow).get("pull_request", "absent")
    return isinstance(pull_request, dict) and "edited" in (pull_request.get("types") or [])


def _checks_negative_verification(job: dict[str, Any], repo: Path) -> bool:
    text = yaml.safe_dump(job, allow_unicode=True)
    if "github.event.pull_request.body" not in text:
        return False
    scripts = [
        repo / token
        for step in job.get("steps", [])
        for token in str(step.get("run", "")).split()
        if token.endswith(".py") and (repo / token).is_file()
    ]
    return SECTION in text or any(SECTION in path.read_text(encoding="utf-8") for path in scripts)


def test_pr_ci_requires_the_negative_verification_section_in_the_body() -> None:
    repo = WORKFLOWS.parents[1]
    gates = [
        f"{path.name}:{name}"
        for path in sorted(WORKFLOWS.glob("*.y*ml"))
        if _runs_on_body_edit(workflow := yaml.safe_load(path.read_text(encoding="utf-8")) or {})
        for name, job in (workflow.get("jobs") or {}).items()
        if _checks_negative_verification(job, repo)
    ]
    assert gates, (
        "no PR workflow job (pull_request with `edited`) checks the `## Verificação negativa` section of the PR body"
    )
