"""Parsing and validation of the discover agent's reply envelope (contracts/agent-envelope.md, R5)."""

import json
from typing import Any

import pytest

from app.models.enums import DiscoverTurnKind
from app.schemas.discover import DiscoverAnswer
from app.services.discover_envelope import (
    TRANSCRIPT_CUT_MARKER,
    CardsEnvelope,
    DecisionsEnvelope,
    PrdEnvelope,
    QuestionsEnvelope,
    TextEnvelope,
    TranscriptEntry,
    parse_cards_envelope,
    parse_envelope,
    render_answers,
    render_transcript,
)

CHAT = DiscoverTurnKind.CHAT
CLOSE = DiscoverTurnKind.CLOSE
TECH_CLOSE = DiscoverTurnKind.TECH_CLOSE


def option(label: str, **extra: Any) -> dict[str, Any]:
    return {"label": label, "description": f"Implica {label}", **extra}


def question(n_options: int = 2, **overrides: Any) -> dict[str, Any]:
    return {
        "question": "Qual formato?",
        "header": "Formato",
        "multiSelect": False,
        "options": [option(f"Opção {i}") for i in range(n_options)],
        **overrides,
    }


def questions_envelope(*questions: dict[str, Any], text: str | None = None) -> str:
    return json.dumps({"type": "questions", "text": text, "questions": list(questions) or [question()]})


PRD = {"type": "prd", "title": "Exportar PDF", "objective": "Permitir exportar.", "prd": "# Exportar PDF\n## Problema"}


def test_plain_json_text_envelope() -> None:
    parsed = parse_envelope('{"type": "text", "text": "Olá **mundo**"}', CHAT)
    assert parsed == TextEnvelope(type="text", text="Olá **mundo**")


def test_last_json_block_wins() -> None:
    output = (
        "Analisei o repositório.\n```json\n{\"type\": \"text\", \"text\": \"primeiro\"}\n```\n"
        "Pensando melhor:\n```json\n{\"type\": \"text\", \"text\": \"segundo\"}\n```\n"
    )
    parsed = parse_envelope(output, CHAT)
    assert isinstance(parsed, TextEnvelope) and parsed.text == "segundo"


@pytest.mark.parametrize(
    "output",
    [
        "Só texto, sem envelope",
        '{"type": "text", "text": "   "}',
        '{"type": "unknown", "text": "x"}',
        "[1, 2]",
        "```json\n{not json}\n```",
    ],
)
def test_invalid_output_falls_back(output: str) -> None:
    assert parse_envelope(output, CHAT) is None


def test_questions_envelope_is_parsed() -> None:
    parsed = parse_envelope(questions_envelope(question(4, multiSelect=True), text="Antes de seguir:"), CHAT)
    assert isinstance(parsed, QuestionsEnvelope)
    assert parsed.text == "Antes de seguir:"
    assert len(parsed.questions) == 1 and parsed.questions[0].multiSelect is True
    assert [o.label for o in parsed.questions[0].options] == ["Opção 0", "Opção 1", "Opção 2", "Opção 3"]


@pytest.mark.parametrize("n_options", [1, 5])
def test_questions_need_two_to_four_options(n_options: int) -> None:
    assert parse_envelope(questions_envelope(question(n_options)), CHAT) is None


def test_duplicate_label_falls_back() -> None:
    q = question(options=[option("Sim"), option("Sim")])
    assert parse_envelope(questions_envelope(q), CHAT) is None


def test_more_than_four_questions_fall_back() -> None:
    assert parse_envelope(questions_envelope(*[question() for _ in range(5)]), CHAT) is None
    assert parse_envelope(json.dumps({"type": "questions", "questions": []}), CHAT) is None


def test_blank_question_or_header_falls_back() -> None:
    assert parse_envelope(questions_envelope(question(header=" ")), CHAT) is None
    assert parse_envelope(questions_envelope(question(question="")), CHAT) is None


def test_multiple_recommended_options_keep_only_the_first() -> None:
    q = question(options=[option("A"), option("B", recommended=True), option("C", recommended=True)])
    parsed = parse_envelope(questions_envelope(q), CHAT)
    assert isinstance(parsed, QuestionsEnvelope)
    assert [o.recommended for o in parsed.questions[0].options] == [False, True, False]


def test_prd_in_chat_turn_falls_back() -> None:
    assert parse_envelope(json.dumps(PRD), CHAT) is None


def test_prd_in_close_turn_is_accepted() -> None:
    parsed = parse_envelope(f"Pronto.\n```json\n{json.dumps(PRD)}\n```", CLOSE)
    assert parsed == PrdEnvelope(**PRD)


@pytest.mark.parametrize(
    "output",
    ['{"type": "text", "text": "Ainda não"}', questions_envelope(), json.dumps({**PRD, "prd": " "}), "texto"],
)
def test_close_turn_requires_a_prd_envelope(output: str) -> None:
    assert parse_envelope(output, CLOSE) is None


def test_render_answers() -> None:
    questions = [
        question(header="Formato", question="Qual formato?", multiSelect=True, options=[option("PDF"), option("CSV")]),
        question(header="Quem", question="Quem exporta?"),
    ]
    answers = [
        DiscoverAnswer(index=1, selected=[], other="Só administradores"),
        DiscoverAnswer(index=0, selected=["PDF", "CSV"]),
    ]
    assert render_answers(questions, answers) == (
        "Respostas:\n"
        "1. [Formato] Qual formato? → PDF, CSV\n"
        "2. [Quem] Quem exporta? → Outro: Só administradores"
    )


def test_render_transcript() -> None:
    entries = [
        TranscriptEntry(author="user", kind="text", body="Quero exportar PDF"),
        TranscriptEntry(
            author="agent",
            kind="questions",
            body="Preciso decidir:",
            payload={"questions": [question(options=[option("A", recommended=True), option("B")])], "answered": True},
        ),
        TranscriptEntry(author="user", kind="answers", body="Respostas:\n1. [Formato] Qual formato? → A"),
        TranscriptEntry(author="system", kind="error", body="Runner desconectado"),
        TranscriptEntry(author="user", kind="text", body="falhou", state="failed"),
        TranscriptEntry(author="agent", kind="text", body="Entendido."),
    ]
    assert render_transcript(entries) == (
        "### Usuário\nQuero exportar PDF\n\n"
        "### Agente\nPreciso decidir:\n\n"
        "1. [Formato] Qual formato?\n"
        "   - A (recomendada): Implica A\n"
        "   - B: Implica B\n\n"
        "### Usuário\nRespostas:\n1. [Formato] Qual formato? → A\n\n"
        "### Agente\nEntendido."
    )


def test_the_context_line_stays_out_of_the_transcript() -> None:
    """The agent gets the context in `idea_context`; the system line that says it was read is only for the people."""
    entries = [
        TranscriptEntry(author="user", kind="text", body="Quero exportar PDF"),
        TranscriptEntry(
            author="system",
            kind="context",
            body="Contexto lido: 1 arquivo e 1 link",
            payload={
                "files": [{"id": "f1", "name": "regras.md", "char_count": 40}],
                "links": [{"id": "l1", "url": "https://exemplo.com/pesquisa", "title": "Pesquisa"}],
            },
        ),
        TranscriptEntry(author="agent", kind="text", body="Entendido."),
    ]
    transcript = render_transcript(entries)
    assert transcript == "### Usuário\nQuero exportar PDF\n\n### Agente\nEntendido."
    assert render_transcript(entries[1:2]) == ""


def test_render_transcript_keeps_the_end_when_too_long() -> None:
    entries = [TranscriptEntry(author="user", kind="text", body=f"mensagem {i} " + "x" * 50) for i in range(100)]
    full = render_transcript(entries, limit=10**9)
    cut = render_transcript(entries, limit=1_000)
    assert len(cut) <= 1_000
    assert cut.startswith(TRANSCRIPT_CUT_MARKER)
    assert full.endswith(cut[len(TRANSCRIPT_CUT_MARKER):])
    assert "mensagem 99" in cut and "mensagem 0 " not in cut


# ---------- technical decisions (feature 029) ----------


def decision(**overrides: Any) -> dict[str, Any]:
    return {
        "key": "D1",
        "title": "Reaproveitar o chat do Discover",
        "description": "A conversa técnica é uma ideia `technical`.",
        "requirement_refs": ["RF-03", "US-02"],
        "cross_cutting": False,
        "tradeoffs": "Menos código, acoplamento ao Discover",
        "impacts": "services/discover.py",
        **overrides,
    }


def decisions_envelope(*decisions: dict[str, Any], **extra: Any) -> str:
    return json.dumps({"type": "decisions", "summary": "## Resumo", "decisions": list(decisions), **extra})


def test_decisions_in_technical_close_are_accepted() -> None:
    envelope = parse_envelope(decisions_envelope(decision(adr="# ADR"), removed=["D4"]), TECH_CLOSE)
    assert isinstance(envelope, DecisionsEnvelope)
    assert envelope.summary == "## Resumo" and envelope.removed == ["D4"]
    assert [d.key for d in envelope.decisions] == ["D1"]
    assert envelope.decisions[0].requirement_refs == ["RF-03", "US-02"]


@pytest.mark.parametrize("kind", [CHAT, CLOSE])
def test_decisions_outside_a_technical_close_are_refused(kind: DiscoverTurnKind) -> None:
    assert parse_envelope(decisions_envelope(decision()), kind) is None


@pytest.mark.parametrize(
    "output",
    [json.dumps({"type": "text", "text": "oi"}), json.dumps({"type": "prd", "title": "t", "objective": "o", "prd": "p"})],
)
def test_technical_close_requires_a_decisions_envelope(output: str) -> None:
    assert parse_envelope(output, TECH_CLOSE) is None


def test_requirement_refs_accept_ids_or_a_short_quote() -> None:
    refs = ["RF-01", "RNF-12", "US-3", "O usuário exporta em PDF"]
    envelope = parse_envelope(decisions_envelope(decision(requirement_refs=refs)), TECH_CLOSE)
    assert isinstance(envelope, DecisionsEnvelope) and envelope.decisions[0].requirement_refs == refs


@pytest.mark.parametrize("ref", ["x" * 201, "  "])
def test_long_or_blank_requirement_quote_is_invalid(ref: str) -> None:
    assert parse_envelope(decisions_envelope(decision(requirement_refs=[ref])), TECH_CLOSE) is None


def test_decision_without_refs_must_be_cross_cutting() -> None:
    assert parse_envelope(decisions_envelope(decision(requirement_refs=[])), TECH_CLOSE) is None
    envelope = parse_envelope(decisions_envelope(decision(requirement_refs=[], cross_cutting=True)), TECH_CLOSE)
    assert isinstance(envelope, DecisionsEnvelope) and envelope.decisions[0].cross_cutting


@pytest.mark.parametrize("field", ["title", "description", "tradeoffs", "impacts"])
def test_decision_fields_are_required(field: str) -> None:
    assert parse_envelope(decisions_envelope(decision(**{field: " "})), TECH_CLOSE) is None
    missing = decision()
    del missing[field]
    assert parse_envelope(decisions_envelope(missing), TECH_CLOSE) is None


def test_malformed_keys_are_left_for_the_backend() -> None:
    envelope = parse_envelope(decisions_envelope(decision(key="decisão 1"), decision(key="d2")), TECH_CLOSE)
    assert isinstance(envelope, DecisionsEnvelope)
    assert [d.key for d in envelope.decisions] == [None, "D2"]


def test_decision_repositories_field() -> None:
    omitted = parse_envelope(decisions_envelope(decision()), TECH_CLOSE)
    assert isinstance(omitted, DecisionsEnvelope)
    assert omitted.decisions[0].repositories is None

    empty = parse_envelope(decisions_envelope(decision(repositories=[])), TECH_CLOSE)
    assert isinstance(empty, DecisionsEnvelope)
    assert empty.decisions[0].repositories == []

    filled = parse_envelope(
        decisions_envelope(decision(repositories=["  api ", "acme/web", "   ", "mobile/"])), TECH_CLOSE
    )
    assert isinstance(filled, DecisionsEnvelope)
    assert filled.decisions[0].repositories == ["api", "acme/web", "mobile/"]


# ---------- card generation (feature 029, US4) ----------


def card(**overrides: Any) -> dict[str, Any]:
    return {"title": "Migração 0016", "description": "Critérios", "requirement_refs": ["RF-07"], "decision_keys": ["d2"], **overrides}


def test_cards_envelope_is_parsed() -> None:
    envelope = parse_cards_envelope(
        "Pronto:\n```json\n" + json.dumps({"type": "cards", "cards": [card(repository=" API ")]}) + "\n```"
    )
    assert isinstance(envelope, CardsEnvelope)
    assert envelope.cards[0].decision_keys == ["D2"] and envelope.cards[0].requirement_refs == ["RF-07"]
    assert envelope.cards[0].repository == "API"


def test_cards_envelope_normalizes_blank_repository_to_none() -> None:
    envelope = parse_cards_envelope(json.dumps({"type": "cards", "cards": [card(repository="   ")]}))
    assert isinstance(envelope, CardsEnvelope)
    assert envelope.cards[0].repository is None


@pytest.mark.parametrize(
    "cards",
    [
        [],
        [card(title="x" * 301)],
        [card(title=" ")],
        [card(requirement_refs=[], decision_keys=[])],
    ],
)
def test_invalid_cards_envelope(cards: list[dict[str, Any]]) -> None:
    assert parse_cards_envelope(json.dumps({"type": "cards", "cards": cards})) is None


def test_card_with_only_a_decision_is_traceable() -> None:
    envelope = parse_cards_envelope(json.dumps({"type": "cards", "cards": [card(requirement_refs=[])]}))
    assert isinstance(envelope, CardsEnvelope)


def test_other_envelopes_are_not_cards() -> None:
    assert parse_cards_envelope(json.dumps({"type": "text", "text": "oi"})) is None
    assert parse_cards_envelope("sem json") is None


# ---------- selective chat normalization guard (feature 034, FR-007, SC-004) ----------


@pytest.mark.parametrize(
    "plain_markdown",
    [
        "",
        "   ",
        "Entendi sua ideia! Vamos refinar os requisitos principais.",
        "## Resumo\n- Item 1\n- Item 2 com `{variavel}` inline",
        "Exemplo em Python:\n```python\ndata = {'type': 'questions', 'questions': []}\n```",
        "Script bash:\n```bash\necho \"hello\"\n```",
        "TypeScript:\n```ts\ninterface Foo { bar: string }\n```",
    ],
)
def test_looks_like_json_attempt_is_false_for_plain_markdown(plain_markdown: str) -> None:
    from app.services.discover_envelope import looks_like_json_attempt

    assert looks_like_json_attempt(plain_markdown) is False


@pytest.mark.parametrize(
    "broken_structured",
    [
        '{"type": "questions", "questions": [{"header": "Escopo", "question": "Qual?"}]}',
        '  {\n  "questions": [\n    {"question": "Faltou fechar chave"',
        'Aqui estão as perguntas:\n```json\n{"type": "questions", "questions": []}\n```',
        '```json\n{"type": "questions", invalid json',
        '```\n{"type": "questions", "questions": [{"header": "A"}]}\n```',
    ],
)
def test_looks_like_json_attempt_is_true_for_json_envelope_attempts(broken_structured: str) -> None:
    from app.services.discover_envelope import looks_like_json_attempt

    assert looks_like_json_attempt(broken_structured) is True


# ---------- backend envelope normalization (feature 034, T021) ----------


async def test_normalize_envelopes_short_circuit_blank_and_plain_chat_without_llm_calls(
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import uuid
    from sqlalchemy import func, select
    from app.core.database import db
    from app.models import Project, UsageRecord
    from app.services import structured_output
    from app.services.discover_envelope import normalize_cards_envelope, normalize_discover_envelope
    from tests.conftest import reset_database

    reset_database(database_url)
    calls = 0

    async def fail_if_called(**_kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        raise AssertionError("acompletion should not be called on blank or plain-markdown chat inputs")

    monkeypatch.setattr(structured_output, "acompletion", fail_if_called)

    async with db.session() as session:
        project = Project(name="NormDemo")
        session.add(project)
        await session.commit()

        for kind in (CLOSE, TECH_CLOSE, CHAT):
            assert await normalize_discover_envelope(session, "   \n\t  ", kind, project_id=project.id) is None
        assert await normalize_cards_envelope(session, "   ", project_id=project.id) is None

        # Plain conversational Markdown in CHAT must never call LLM even when non-empty (SC-004).
        assert (
            await normalize_discover_envelope(
                session,
                "Vamos refinar o escopo.\n```python\nx = {'type': 'questions'}\n```",
                CHAT,
                project_id=project.id,
            )
            is None
        )

        usage_count = await session.scalar(select(func.count(UsageRecord.id)))
        assert calls == 0
        assert usage_count == 0
        assert isinstance(project.id, uuid.UUID)


async def test_normalize_envelopes_agent_fallback_and_failed_usage_status(
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from decimal import Decimal
    from sqlalchemy import select
    from app.core.crypto import encrypt
    from app.core.database import db
    from app.models import (
        InstructorMode,
        ModelCatalogEntry,
        ModelHarness,
        Project,
        ProviderKind,
        ProviderProfile,
        UsageRecord,
        UsageSource,
    )
    from app.services import structured_output
    from app.services.discover_envelope import normalize_cards_envelope, normalize_discover_envelope
    from app.services.structured_output import RawCallMetrics, StructuredCallOutcome
    from tests.conftest import reset_database

    reset_database(database_url)

    async with db.session() as session:
        project = Project(name="FallbackDemo")
        profile = ProviderProfile(
            name="AgentAnthropicProfile",
            provider=ProviderKind.ANTHROPIC,
            base_url=None,
            token_encrypted=encrypt("sk-ant-agent-secret"),
        )
        session.add_all([project, profile])
        await session.flush()
        agent_model = ModelCatalogEntry(
            title="Agent Sonnet",
            identifier="claude-sonnet-4-5",
            harness=ModelHarness.CLAUDE,
            instructor_mode=InstructorMode.JSON,
            provider_profile_id=profile.id,
            input_price_per_mtok=Decimal("3.00"),
            output_price_per_mtok=Decimal("15.00"),
        )
        session.add(agent_model)
        await session.commit()

        from litellm.types.utils import Choices, Message, ModelResponse, Usage

        async def ok_text_acompletion(**_kwargs: Any) -> ModelResponse:
            payload = {"content": {"outcome": "extracted", "data": {"type": "text", "text": "Texto recuperado"}}}
            return ModelResponse(
                id="resp_agent_fb",
                choices=[Choices(index=0, message=Message(role="assistant", content=json.dumps(payload)))],
                usage=Usage(prompt_tokens=50, completion_tokens=15, total_tokens=65),
            )

        monkeypatch.setattr(structured_output, "acompletion", ok_text_acompletion)
        chat_res = await normalize_discover_envelope(
            session,
            '```json\n{"type": "text", "text": "Texto recuperado"\n```',
            CHAT,
            project_id=project.id,
            agent_model_identifier="claude-sonnet-4-5",
        )
        assert chat_res == TextEnvelope(type="text", text="Texto recuperado")

        # Simulate exhausted retries (`status="failed"` with metrics) -> records `run_status="failed"`.
        async def failed_extract_or_fail(*_args: Any, **_kwargs: Any) -> StructuredCallOutcome[Any]:
            return StructuredCallOutcome(
                status="failed",
                error="Max retries exceeded",
                metrics=RawCallMetrics(
                    model="claude-sonnet-4-5",
                    provider=ProviderKind.ANTHROPIC,
                    effective_mode="json",
                    input_tokens=80,
                    output_tokens=20,
                    latency_ms=110,
                ),
            )

        monkeypatch.setattr(structured_output, "extract_or_fail", failed_extract_or_fail)
        cards_res = await normalize_cards_envelope(
            session,
            "broken cards output",
            project_id=project.id,
            agent_model_id=agent_model.id,
        )
        assert cards_res is None
        await session.commit()

        records = (
            await session.scalars(
                select(UsageRecord)
                .where(UsageRecord.project_id == project.id, UsageRecord.source == UsageSource.BACKEND)
                .order_by(UsageRecord.occurred_at)
            )
        ).all()
        assert [(r.run_status, r.input_tokens, r.output_tokens) for r in records] == [
            ("success", 50, 15),
            ("failed", 80, 20),
        ]


