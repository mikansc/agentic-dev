"""merge_refs and parse_system_refs: the system states files and commits, the agent only adds notes, reads and
checks (epic 3d19367b, D3)."""

from typing import Any

from app.schemas.handoff import REF_LIST_MAX, AgentHandoffRefs, HandoffRefs
from app.services.handoffs import merge_refs, parse_system_refs

SHA1, SHA2 = "a" * 40, "b" * 40


def system(**extra: Any) -> HandoffRefs:
    data: dict[str, Any] = {
        "files": [
            {"path": "src/a.py", "access": "changed", "change": "modified"},
            {"path": "src/new.py", "access": "changed", "change": "renamed", "previous_path": "src/old.py"},
        ],
        "commits": [{"sha": SHA1}, {"sha": SHA2}],
        "pr_url": "https://github.com/acme/demo/pull/3",
        **extra,
    }
    return HandoffRefs.model_validate(data)


def agent(**data: Any) -> AgentHandoffRefs:
    return AgentHandoffRefs.model_validate(data)


def test_system_only_keeps_files_commits_and_pr() -> None:
    merged = merge_refs(system(), None)
    assert [f.path for f in merged.files] == ["src/a.py", "src/new.py"]
    assert [c.sha for c in merged.commits] == [SHA1, SHA2]
    assert merged.pr_url == "https://github.com/acme/demo/pull/3"
    assert merged.checks == []


def test_nothing_collected_is_empty() -> None:
    assert merge_refs(None, None).is_empty()
    assert merge_refs(HandoffRefs(), agent()).is_empty()


def test_agent_file_seen_as_changed_is_one_changed_entry_with_the_agents_note() -> None:
    merged = merge_refs(system(), agent(files=[{"path": "./src/a.py", "note": "core change"}]))
    entry = next(f for f in merged.files if f.path == "src/a.py")
    assert (entry.access, entry.change, entry.note) == ("changed", "modified", "core change")
    assert len([f for f in merged.files if f.path == "src/a.py"]) == 1


def test_agent_file_named_by_its_old_rename_path_folds_into_the_renamed_entry() -> None:
    merged = merge_refs(system(), agent(files=[{"path": "src/old.py", "note": "moved"}]))
    assert [f.path for f in merged.files] == ["src/a.py", "src/new.py"]
    renamed = merged.files[1]
    assert (renamed.access, renamed.change, renamed.previous_path, renamed.note) == (
        "changed", "renamed", "src/old.py", "moved"
    )


def test_other_agent_files_are_read_and_repeats_keep_the_first_non_empty_note() -> None:
    merged = merge_refs(
        system(),
        agent(
            files=[
                {"path": "docs/x.md"},
                {"path": "docs/./x.md", "note": "first"},
                {"path": "docs/x.md", "note": "second"},
            ]
        ),
    )
    reads = [f for f in merged.files if f.access == "read"]
    assert [(f.path, f.note, f.change) for f in reads] == [("docs/x.md", "first", None)]


def test_system_file_note_is_not_overwritten_by_a_later_agent_note() -> None:
    merged = merge_refs(system(), agent(files=[{"path": "src/a.py", "note": "one"}, {"path": "src/a.py", "note": "two"}]))
    assert next(f for f in merged.files if f.path == "src/a.py").note == "one"


def test_checks_come_only_from_the_agent_and_commits_never() -> None:
    merged = merge_refs(
        system(checks=[{"name": "sys", "result": "passed"}]),
        agent(checks=[{"name": "pytest", "result": "passed", "note": "ok"}]),
    )
    assert [(c.name, c.result, c.note) for c in merged.checks] == [("pytest", "passed", "ok")]
    assert [c.sha for c in merged.commits] == [SHA1, SHA2]


def test_pr_comes_from_the_runner_or_else_the_card() -> None:
    assert merge_refs(system(), None, "https://github.com/acme/demo/pull/99").pr_url == "https://github.com/acme/demo/pull/3"
    assert merge_refs(system(pr_url=None), None, "https://github.com/acme/demo/pull/99").pr_url == (
        "https://github.com/acme/demo/pull/99"
    )
    assert merge_refs(None, None, None).pr_url is None


def test_lists_are_cut_at_the_limit() -> None:
    many = agent(files=[{"path": f"f{i}.py"} for i in range(REF_LIST_MAX + 20)])
    assert len(merge_refs(system(), many).files) == REF_LIST_MAX


def test_parse_system_refs_keeps_only_what_the_system_states() -> None:
    parsed = parse_system_refs(
        {
            "files": [
                {"path": "a.py", "access": "changed", "change": "created"},
                {"path": "b.py", "access": "read"},
            ],
            "commits": [{"sha": SHA1}],
            "checks": [{"name": "x", "result": "passed"}],
        }
    )
    assert parsed is not None
    assert [f.path for f in parsed.files] == ["a.py"] and parsed.checks == [] and len(parsed.commits) == 1


def test_parse_system_refs_drops_malformed_values_without_raising() -> None:
    assert parse_system_refs(None) is None
    assert parse_system_refs({"files": [{"path": "../escape", "access": "changed", "change": "created"}]}) is None
    assert parse_system_refs({"commits": [{"sha": "nope"}]}) is None
    assert parse_system_refs({"files": "x"}) is None


def test_refs_of_different_producers_are_united_in_the_composition() -> None:
    import uuid

    from app.schemas.handoff import HandoffContent
    from app.services import context_composer as cc

    content = HandoffContent(summary="s", decisions=[], pending=[], risks=[])
    board, a, b = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    def view(agent: uuid.UUID, seq: int, refs: HandoffRefs) -> cc.VersionView:
        return cc.VersionView(uuid.uuid4(), board, seq, "doing", agent, "x", 1, content, refs)

    composed = cc.compose(
        [view(a, 1, system()), view(b, 2, HandoffRefs.model_validate({"commits": [{"sha": "c" * 40}, {"sha": SHA1}]}))],
        board_id=board,
        consumer="agent:consumer",
        read=cc.ReadSpec(scope="all_producers"),
    )
    assert composed.refs is not None
    assert [c.sha for c in composed.refs.commits] == [SHA1, SHA2, "c" * 40]
    assert [f.path for f in composed.refs.files] == ["src/a.py", "src/new.py"]
