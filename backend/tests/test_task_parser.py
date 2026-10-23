from app.services.task_parser import parse_tasks


def test_artifact_tasks_take_precedence() -> None:
    tasks = parse_tasks("- ignored", {"tasks": [{"title": "A", "description": "d"}, "B"]})
    assert tasks == [{"title": "A", "description": "d"}, {"title": "B", "description": ""}]


def test_json_array_in_content() -> None:
    content = 'Here are the tasks:\n```json\n[{"title": "One"}, {"title": "Two", "description": "x"}]\n```'
    assert [t["title"] for t in parse_tasks(content)] == ["One", "Two"]


def test_markdown_list_with_descriptions() -> None:
    content = "# Tasks\n\n1. First\n   detail a\n   detail b\n2) Second\n* [x] Third\n"
    tasks = parse_tasks(content)
    assert [t["title"] for t in tasks] == ["First", "Second", "Third"]
    assert tasks[0]["description"] == "detail a\ndetail b"


def test_no_tasks() -> None:
    assert parse_tasks("Nothing here") == []
