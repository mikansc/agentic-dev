"""Pure composition of the variable context from handoff versions (epic 04edd5a0, D4; RF-08..RF-12, RF-21)."""

import uuid

from app.schemas.context_manifest import ContextManifest
from app.schemas.handoff import STANDARD_FIELDS, HandoffContent, HandoffFileRef, HandoffRefs
from app.services import context_composer as cc

BOARD = uuid.uuid4()
A, B, C, ME = (uuid.uuid4() for _ in range(4))
NAMES = {A: "Analista", B: "Planejador", C: "Revisor", ME: "Dev"}
STD = cc.ProduceSpec()


def version(agent: uuid.UUID, seq: int, *, board: uuid.UUID = BOARD, column: str = "todo", refs=None, **content):
    base = {"summary": f"resumo {NAMES[agent]} {seq}", "decisions": [f"d{seq}"], "pending": [f"p{seq}"], "risks": [f"r{seq}"]}
    return cc.VersionView(
        id=uuid.uuid4(),
        board_id=board,
        seq=seq,
        column_key=column,
        agent_id=agent,
        agent_name=NAMES[agent],
        agent_version=1,
        content=HandoffContent.model_validate({**base, **content}),
        refs=refs,
    )


def key(agent: uuid.UUID) -> str:
    return cc.producer_key(agent, "x")


def flow(*agents: uuid.UUID, produce: cc.ProduceSpec = STD) -> list[cc.FlowStep]:
    return [cc.FlowStep(key(a), produce) for a in agents]


def run(versions, read=None, steps=None, index=None, **kw) -> cc.ComposedContext:
    return cc.compose(
        versions,
        board_id=BOARD,
        consumer=key(ME),
        read=read or cc.ReadSpec(scope="all_producers"),
        flow=steps if steps is not None else flow(A, B, ME),
        consumer_index=index,
        **kw,
    )


def test_decisions_add_up_without_repeating_and_pending_risks_come_from_latest_producer() -> None:
    out = run(
        [
            version(A, 1, decisions=["x", "y"], pending=["pa"], risks=["ra"]),
            version(B, 2, decisions=["y", "z"], pending=["pb"], risks=[]),
        ]
    )
    assert out.decisions == ["x", "y", "z"]
    assert out.pending == ["pb"]
    assert out.risks == []  # the latest producer says there are none


def test_refs_are_united_and_summary_comes_from_the_newest_version_of_each_producer() -> None:
    ref_a = HandoffRefs(files=[HandoffFileRef(path="a.py", access="read")], pr_url="https://x/pr/1")
    ref_b = HandoffRefs(files=[HandoffFileRef(path="a.py", access="changed", change="modified")])
    out = run([version(A, 1), version(A, 3, refs=ref_a), version(B, 2, refs=ref_b)])
    assert out.refs is not None
    assert [(f.path, f.access) for f in out.refs.files] == [("a.py", "changed")]
    assert out.refs.pr_url == "https://x/pr/1"
    assert [s.text for s in out.summaries] == ["resumo Analista 3", "resumo Planejador 2"]  # newest first
    assert [s.seq for s in out.sources] == [2, 3]


def test_previous_step_takes_the_highest_seq_of_another_producer_never_the_consumers_own() -> None:
    versions = [version(A, 1), version(B, 2), version(ME, 5), version(A, 3)]
    out = run(versions, read=cc.ReadSpec(scope="previous_step"))
    assert [s.text for s in out.summaries] == ["resumo Analista 3"]


def test_only_versions_of_the_current_board_take_part() -> None:
    other = uuid.uuid4()
    out = run([version(A, 1, board=other), version(B, 2)], steps=flow(A, B, ME))
    assert [s.author for s in out.summaries] == ["Planejador"]
    assert [s.agent_id for s in out.sources] == [B]


def test_homonymous_extras_are_labelled_by_author_newest_first() -> None:
    read = cc.ReadSpec(scope="all_producers", extras=(cc.ExtraRead("plano"),))
    out = run([version(A, 1, extras={"plano": "do analista"}), version(B, 2, extras={"plano": "do planejador"})], read)
    assert [(e.author, e.key, e.text) for e in out.extras] == [
        ("Planejador", "plano", "do planejador"),
        ("Analista", "plano", "do analista"),
    ]


def test_extra_read_from_one_author_ignores_the_others() -> None:
    read = cc.ReadSpec(scope="all_producers", extras=(cc.ExtraRead("plano", A),))
    out = run([version(A, 1, extras={"plano": "a"}), version(B, 2, extras={"plano": "b"})], read)
    assert [e.text for e in out.extras] == ["a"]


def test_total_cap_cuts_the_oldest_with_a_warning() -> None:
    read = cc.ReadSpec(scope="all_producers", extras=(cc.ExtraRead("plano"),))
    old, mid, new = ("o" * 9000), ("m" * 9000), ("n" * 9000)
    out = run(
        [
            version(A, 1, summary="s", extras={"plano": old}),
            version(B, 2, summary="s", extras={"plano": mid}),
            version(C, 3, summary="s", extras={"plano": new}),
        ],
        read,
        steps=flow(A, B, C, ME),
    )
    assert out.size <= cc.CONTEXT_TOTAL_CAP
    assert [e.text[0] for e in out.extras] == ["n", "m"]
    assert [w["code"] for w in out.warnings] == [cc.CONTEXT_TRUNCATED]


def test_everything_under_the_cap_is_kept_without_warning() -> None:
    out = run([version(A, 1)])
    assert cc.CONTEXT_TOTAL_CAP == 24_000 and not out.warnings


def test_absent_section_is_omitted_and_warns_when_a_producer_came_before() -> None:
    out = run([version(A, 1, summary="so resumo", decisions=[], pending=[], risks=[])], steps=flow(A, B, ME))  # B (before) delivered nothing
    assert out.pending == [] and out.risks == []
    sections = [w["section"] for w in out.warnings]
    assert sections == ["decisions", "pending", "risks"]


def test_section_not_produced_by_anyone_before_does_not_warn() -> None:
    only_summary = cc.ProduceSpec(fields=frozenset({"summary"}))
    out = run([version(A, 1)], steps=flow(A, ME, produce=only_summary))
    assert out.warnings == []


def test_first_column_and_board_without_producers_never_warn() -> None:
    assert run([], steps=flow(ME, A, B), index=0).warnings == []
    assert run([], steps=[], index=0).warnings == []
    assert run([], steps=flow(ME)).warnings == []


def test_producer_ahead_that_already_delivered_warns_but_one_that_did_not_does_not() -> None:
    steps = flow(ME, B)  # B is ahead of the consumer
    not_delivered = run([], steps=steps, index=0)
    assert not_delivered.warnings == []
    returned = run([version(B, 4, summary="s", decisions=[], pending=[], risks=[])], steps=steps, index=0)  # card came back
    assert {w["section"] for w in returned.warnings} == {"decisions", "pending", "risks"}
    assert {w["code"] for w in returned.warnings} == {cc.SECTION_MISSING}


def test_column_return_uses_the_newest_version_of_each_producer() -> None:
    out = run([version(A, 1, decisions=["velha"]), version(B, 2, decisions=["b"]), version(A, 4, decisions=["nova"])])
    assert out.decisions == ["b", "nova"]  # A's old decision is superseded by its newest version


def test_missing_extra_warns_only_when_expected() -> None:
    read = cc.ReadSpec(scope="all_producers", extras=(cc.ExtraRead("plano"),))
    producing = cc.ProduceSpec(extras=frozenset({"plano"}))
    expected = run([version(A, 1)], read, steps=flow(A, ME, produce=producing))
    assert [w["section"] for w in expected.warnings] == ["extras.plano"]
    not_expected = run([version(A, 1)], read, steps=flow(A, ME))
    assert not_expected.warnings == []


def test_reads_the_versions_it_is_given_at_call_time() -> None:
    versions = [version(A, 1, decisions=["a"])]
    assert run(versions).decisions == ["a"]
    versions.append(version(B, 2, decisions=["b"]))
    assert run(versions).decisions == ["a", "b"]


def test_manifest_adapter_defaults_and_reads_sections() -> None:
    assert cc.read_spec_from_manifest(None) == cc.ReadSpec()
    spec = cc.read_spec_from_manifest(
        {"read": {"scope": "all_producers", "fields": ["summary"], "extras": [{"key": "k", "agent_id": str(A)}, "j"]}}
    )
    assert spec.scope == "all_producers" and spec.fields == {"summary"}
    assert spec.extras == (cc.ExtraRead("k", A), cc.ExtraRead("j"))
    assert cc.read_spec_from_manifest({"read": {"scope": "bogus"}}).scope == "previous_step"
    produced = cc.produce_spec_from_manifest({"produce": {"fields": ["summary"], "extras": [{"key": "k"}]}})
    assert produced == cc.ProduceSpec(frozenset({"summary"}), frozenset({"k"}))


def stored_manifest(**sections) -> dict:
    """A manifest as the agent API stores it: the JSON dump of `ContextManifest`, not a hand-written dict."""
    return ContextManifest.model_validate(sections).model_dump(mode="json")


def test_adapter_follows_the_source_of_a_stored_manifest() -> None:
    assert cc.read_spec_from_manifest(stored_manifest()).scope == "all_producers"  # the stored default (RF-02)
    previous = stored_manifest(read={"source": "previous_step"})
    assert cc.read_spec_from_manifest(previous).scope == "previous_step"
    # `read.scope` is the "Escopo" checkbox (a bool), not the producers selector: it never changes the source.
    assert cc.read_spec_from_manifest(stored_manifest(read={"scope": True})).scope == "all_producers"
    assert cc.read_spec_from_manifest(stored_manifest(read={"scope": True, "source": "previous_step"})).scope == (
        "previous_step"
    )


def test_adapter_reads_the_default_fields_of_a_stored_manifest() -> None:
    assert cc.read_spec_from_manifest(stored_manifest()).fields == frozenset(STANDARD_FIELDS)
    only = stored_manifest(read={"default_fields": ["summary", "risks", "refs"]})
    assert cc.read_spec_from_manifest(only).fields == {"summary", "risks"}  # `refs` is not a text field
    assert cc.read_spec_from_manifest(stored_manifest(read={"default_fields": []})).fields == frozenset()
    delivered = stored_manifest(produce={"default_fields": ["summary", "pending"], "extras": [{"key": "plano"}]})
    assert cc.produce_spec_from_manifest(delivered) == cc.ProduceSpec(
        frozenset({"summary", "pending"}), frozenset({"plano"})
    )


def test_a_stored_manifest_decides_which_producers_feed_the_context() -> None:
    versions = [version(A, 1), version(B, 2)]
    everyone = run(versions, read=cc.read_spec_from_manifest(stored_manifest()))
    assert [s.text for s in everyone.summaries] == ["resumo Planejador 2", "resumo Analista 1"]
    previous = run(versions, read=cc.read_spec_from_manifest(stored_manifest(read={"source": "previous_step"})))
    assert [s.text for s in previous.summaries] == ["resumo Planejador 2"]
    some = run(versions, read=cc.read_spec_from_manifest(stored_manifest(read={"default_fields": ["decisions"]})))
    assert some.summaries == [] and some.decisions == ["d1", "d2"]


def test_dispatch_content_keeps_homonymous_long_extras_distinct_and_valid() -> None:
    from app.services import handoffs as handoff_service

    key = "k" * 64
    composed = cc.ComposedContext(
        extras=[
            cc.ComposedExtra(author="A" * 200, agent_id=uuid.uuid4(), seq=2, text="one", key=key),
            cc.ComposedExtra(author="A" * 200, agent_id=uuid.uuid4(), seq=1, text="two", key=key),
            cc.ComposedExtra(author="B" * 60, agent_id=uuid.uuid4(), seq=2, text="five", key="plano"),
            cc.ComposedExtra(author="B" * 60, agent_id=uuid.uuid4(), seq=1, text="six", key="plano"),
            cc.ComposedExtra(author="Ana", agent_id=uuid.uuid4(), seq=1, text="three", key="short"),
            cc.ComposedExtra(author="Bia", agent_id=uuid.uuid4(), seq=1, text="four", key="short"),
        ]
    )
    content = handoff_service._dispatch_content(composed)
    assert sorted(content.extras.values()) == ["five", "four", "one", "six", "three", "two"]
    assert all(len(k) <= 64 for k in content.extras)
    assert any(k.startswith("plano (") and k.endswith(")") for k in content.extras)
    assert {"short (Ana)", "short (Bia)"} <= set(content.extras)
