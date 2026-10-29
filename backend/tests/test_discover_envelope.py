"""Parsing and validation of the discover agent's reply envelope (contracts/agent-envelope.md, R5)."""

import json
from typing import Any

import pytest

from app.models.enums import DiscoverTurnKind
from app.schemas.discover import DiscoverAnswer
from app.services.discover_envelope import (
    TRANSCRIPT_CUT_MARKER,
    PrdEnvelope,
    QuestionsEnvelope,
    TextEnvelope,
    TranscriptEntry,
    parse_envelope,
    render_answers,
    render_transcript,
)

CHAT = DiscoverTurnKind.CHAT
CLOSE = DiscoverTurnKind.CLOSE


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


def test_render_transcript_keeps_the_end_when_too_long() -> None:
    entries = [TranscriptEntry(author="user", kind="text", body=f"mensagem {i} " + "x" * 50) for i in range(100)]
    full = render_transcript(entries, limit=10**9)
    cut = render_transcript(entries, limit=1_000)
    assert len(cut) <= 1_000
    assert cut.startswith(TRANSCRIPT_CUT_MARKER)
    assert full.endswith(cut[len(TRANSCRIPT_CUT_MARKER):])
    assert "mensagem 99" in cut and "mensagem 0 " not in cut
