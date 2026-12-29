"""Remedição de consumo somente leitura (épico f8e061c6, D9): `python -m app.analysis.remeasure`."""

import asyncio
import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis import remeasure
from app.core.database import db
from app.models import (
    AgentRun,
    AgentRunStatus,
    CardHandoff,
    HandoffOrigin,
    KanbanBoard,
    PipelineScope,
    UsageRecord,
    UsageRecordModel,
    UsageRecordPromptParts,
    UsageRecordStep,
)
from app.services.usage import _origin_counters
from tests.conftest import chain_card, make_project, run_db

TZ = "America/Sao_Paulo"
DAY = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)  # 12:00 em São Paulo
PERIOD = ["--from", "2026-12-02", "--to", "2026-12-23", "--tz", TZ]

CLAUDE = {"harness": "claude", "model": "claude-opus-5-5"}
AGY = {"harness": "agy", "model": "gemini-3-pro"}
OPENROUTER = {"harness": "claude", "model": "z-ai/glm-4.6"}


def step(
    tokens: tuple[int, int, int, int] = (10, 5, 100, 0),
    tools: list[tuple[str, str | None]] | None = None,
    origin: str | None = None,
) -> dict[str, Any]:
    """Um passo: (entrada, saída, cache lido, cache escrito) e as ferramentas (nome, alvo)."""
    return {"tokens": tokens, "tools": tools or [], "origin": origin}


def seed_call(
    project_id: str,
    card_id: str | None = None,
    *,
    at: datetime = DAY,
    created_at: datetime | None = None,
    attempt: int = 1,
    column: str = "doing",
    agent_name: str = "Dev",
    snapshot: dict[str, Any] | None = CLAUDE,
    tokens: tuple[int, int, int, int] = (100, 50, 1000, 200),
    cost: str | None = "1.00",
    source: str = "card",
    models: list[str] | None = None,
    steps: list[dict[str, Any]] | None = None,
    chained_input: str | None = None,
    consumed_handoff_id: uuid.UUID | None = None,
    parts: dict[str, int] | None = None,
    run_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Grava uma execução (`AgentRun` + `UsageRecord`) como o orquestrador a deixa; devolve o id da chamada."""
    record_id = uuid.uuid4()
    run_uuid = run_id or uuid.uuid4()

    async def work(session: AsyncSession) -> None:
        if card_id is not None and await session.get(AgentRun, run_uuid) is None:
            session.add(
                AgentRun(
                    id=run_uuid,
                    project_id=uuid.UUID(project_id),
                    job_id=uuid.uuid4(),
                    card_id=uuid.UUID(card_id),
                    scope=PipelineScope.COLUMN,
                    target=column,
                    step_index=0,
                    agent_snapshot=snapshot or {},
                    chained_input=chained_input,
                    consumed_handoff_id=consumed_handoff_id,
                    status=AgentRunStatus.SUCCESS,
                )
            )
            await session.flush()
        origin = _origin_counters([SimpleNamespace(origin=s["origin"], **_token_fields(s)) for s in steps]) if steps else {}
        record = UsageRecord(
            id=record_id,
            agent_run_id=run_uuid if card_id else None,
            attempt_index=attempt,
            project_id=uuid.UUID(project_id),
            source=source,
            agent_name=agent_name,
            run_status="success",
            occurred_at=at,
            state="complete" if cost is not None else "partial",
            input_tokens=tokens[0],
            output_tokens=tokens[1],
            cache_read_tokens=tokens[2],
            cache_write_tokens=tokens[3],
            cost_usd=Decimal(cost) if cost is not None else None,
            stage_kind="column",
            stage_key=column,
            stage_label=column.title(),
            steps_reported=bool(steps),
            steps_count=len(steps) if steps else None,
            **origin,
        )
        if created_at is not None:
            record.created_at = created_at
        for model in models or []:
            record.models.append(UsageRecordModel(model=model))
        session.add(record)
        await session.flush()
        for position, item in enumerate(steps or []):
            session.add(
                UsageRecordStep(
                    usage_record_id=record_id,
                    position=position,
                    model="m",
                    tools=[{"name": name, "target": target} for name, target in item["tools"]],
                    origin=item["origin"],
                    **_token_fields(item),
                )
            )
        if parts is not None:
            session.add(UsageRecordPromptParts(usage_record_id=record_id, **parts))

    run_db(work)
    return record_id


def seed_handoff(project_id: str, card_id: str, content: dict[str, Any]) -> uuid.UUID:
    handoff_id = uuid.uuid4()

    async def work(session: AsyncSession) -> None:
        board = await session.scalar(select(KanbanBoard).where(KanbanBoard.project_id == uuid.UUID(project_id)))
        assert board is not None
        session.add(
            CardHandoff(
                id=handoff_id,
                project_id=uuid.UUID(project_id),
                card_id=uuid.UUID(card_id),
                board_id=board.id,
                column_key="todo",
                version=1,
                content=content,
                origin=HandoffOrigin.AGENT,
            )
        )

    run_db(work)
    return handoff_id


def _token_fields(item: dict[str, Any]) -> dict[str, int]:
    input_tokens, output_tokens, cache_read, cache_write = item["tokens"]
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_tokens": cache_read,
        "cache_write_tokens": cache_write,
    }


@pytest.fixture
def project(client: TestClient) -> dict[str, Any]:
    return make_project(client, name="Alpha", repo_url="https://github.com/acme/alpha")


@pytest.fixture
def card(client: TestClient, project: dict[str, Any]) -> dict[str, Any]:
    return chain_card(client, project["id"], status="success")


def measure(
    capsys: pytest.CaptureFixture[str], project_id: str, *extra: str, period: list[str] | None = None
) -> tuple[int, str, str]:
    """Roda a linha de comando contra o banco do teste; devolve (código, stdout, stderr)."""
    capsys.readouterr()
    argv = ["--project", project_id, *(period or PERIOD), *extra]
    code = remeasure.main(argv, engine=db.engine)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def report(capsys: pytest.CaptureFixture[str], project_id: str, *extra: str, period: list[str] | None = None) -> Any:
    code, out, err = measure(capsys, project_id, "--format", "json", *extra, period=period)
    assert (code, err) == (0, "")
    return json.loads(out)


def provider(data: dict[str, Any], key: str) -> dict[str, Any]:
    found = [row for row in data["provedores"] if row["chave"] == key]
    assert len(found) == 1, key
    row: dict[str, Any] = found[0]
    return row


# ---------- universo e provedores ----------


def test_totals_by_provider_follow_the_snapshot_harness_and_model(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    seed_call(pid, cid, snapshot=CLAUDE, tokens=(100, 50, 1000, 200), cost="1.50")
    seed_call(pid, cid, snapshot=CLAUDE, tokens=(10, 5, 100, 20), cost="0.25")
    seed_call(pid, cid, snapshot=AGY, tokens=(1000, 10, 0, 0), cost="2.00")
    seed_call(pid, cid, snapshot=OPENROUTER, tokens=(0, 0, 0, 0), cost="0.10")
    seed_call(pid, cid, snapshot=CLAUDE, tokens=(1, 1, 1, 1), cost=None)

    data = report(capsys, pid)

    assert data["totais"] == {
        "execucoes": 5,
        "custo_usd": "3.85",
        "sem_custo": 1,
        "tokens_entrada": 1300 + 130 + 1000 + 0 + 3,
        "tokens_saida": 66,
    }
    assert provider(data, "claude") | {"nome": ""} == {
        "chave": "claude", "nome": "", "execucoes": 3, "custo_usd": "1.75", "sem_custo": 1,
        "tokens_entrada": 1433, "tokens_saida": 56,
    }
    assert (provider(data, "gemini_agy")["execucoes"], provider(data, "gemini_agy")["custo_usd"]) == (1, "2.00")
    assert (provider(data, "openrouter")["execucoes"], provider(data, "openrouter")["custo_usd"]) == (1, "0.10")
    assert [row["chave"] for row in data["provedores"]] == ["claude", "gemini_agy", "openrouter"]


def test_the_universe_is_card_executions_of_the_project_in_the_local_period_before_the_cutoff(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    other = make_project(client, name="Beta", repo_url="https://github.com/acme/beta")
    other_card = chain_card(client, other["id"], status="success")
    pid, cid = project["id"], card["id"]
    seed_call(pid, cid)  # dentro
    seed_call(pid, cid, at=datetime(2026, 12, 2, 2, 59, tzinfo=UTC))  # 1º/12 23:59 em São Paulo: antes do período
    seed_call(pid, cid, at=datetime(2026, 12, 2, 3, 0, tzinfo=UTC))  # 2/12 00:00 em São Paulo: dentro
    seed_call(pid, cid, at=datetime(2026, 12, 24, 2, 59, tzinfo=UTC))  # 23/12 23:59 em São Paulo: dentro
    seed_call(pid, cid, at=datetime(2026, 12, 24, 3, 0, tzinfo=UTC))  # 24/12 00:00 em São Paulo: fora
    seed_call(pid, None, source="epic")  # outra origem
    seed_call(pid, None, source="backend")
    seed_call(other["id"], other_card["id"])  # outro projeto

    assert report(capsys, pid)["totais"]["execucoes"] == 3


def test_the_recorded_before_cutoff_drops_later_records_and_is_printed(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    cutoff = datetime(2026, 12, 23, 23, 18, 14, tzinfo=UTC)
    seed_call(pid, cid, created_at=cutoff - timedelta(seconds=1))
    seed_call(pid, cid, created_at=cutoff)
    seed_call(pid, cid, created_at=cutoff + timedelta(hours=1))

    data = report(capsys, pid, "--recorded-before", "2026-12-23T20:18:14-03:00")  # o mesmo instante, em outro fuso

    assert data["totais"]["execucoes"] == 1
    assert data["corte_registrado_antes_de"] == "2026-12-23T23:18:14Z"
    _, markdown, _ = measure(capsys, pid, "--recorded-before", "2026-12-23T23:18:14Z")
    assert "Corte (`--recorded-before`): 2026-12-23T23:18:14Z" in markdown
    assert "sem corte" in measure(capsys, pid)[1]
    assert report(capsys, pid)["corte_registrado_antes_de"] is None


@pytest.mark.parametrize(
    ("source", "attempt", "snapshot", "models", "profiles", "expected"),
    [
        ("backend", 1, CLAUDE, [], {}, "plataforma"),
        ("card", 1, CLAUDE, [], {}, "claude"),
        ("card", 1, {"model": "sonnet[1m]"}, [], {}, "claude"),  # snapshot antigo, sem harness: claude
        ("card", 1, {"harness": "claude"}, [], {}, "claude"),
        ("card", 1, AGY, [], {}, "gemini_agy"),
        ("card", 1, {"harness": "litellm", "model": "gpt"}, [], {}, "plataforma"),
        ("card", 1, OPENROUTER, [], {}, "openrouter"),
        ("card", 1, {"harness": "claude", "model": "anthropic/claude-sonnet-5"}, [], {}, "openrouter"),
        ("card", 1, {**CLAUDE, "provider_profile_id": "p1"}, [], {"p1": "openrouter"}, "openrouter"),
        ("card", 1, {**OPENROUTER, "provider_profile_id": "p1"}, [], {"p1": "anthropic"}, "claude"),
        ("card", 1, {**CLAUDE, "provider_profile_id": "gone"}, [], {}, "claude"),
        # A tentativa 2 usa o fallback do snapshot.
        ("card", 2, {**CLAUDE, "fallback_harness": "agy", "fallback_model": "gemini"}, [], {}, "gemini_agy"),
        ("card", 2, {**CLAUDE, "fallback_model": "z-ai/glm-4.6"}, [], {}, "openrouter"),
        ("card", 1, {**CLAUDE, "fallback_harness": "agy"}, [], {}, "claude"),
        # Sem snapshot (execução apagada): os modelos registrados.
        ("card", 1, {}, [], {}, "nao_classificado"),
        ("card", 1, None, ["claude-opus-5-5", "claude-haiku-5-5"], {}, "claude"),
        ("card", 1, {}, ["claude-opus-5-5", "z-ai/glm-4.6"], {}, "openrouter"),
    ],
)
def test_classify_provider(
    source: str, attempt: int, snapshot: Any, models: list[str], profiles: dict[str, str], expected: str
) -> None:
    assert remeasure.classify_provider(source, attempt, snapshot, models, profiles) == expected


def test_a_run_without_snapshot_is_classified_by_the_models_recorded_on_the_call(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    seed_call(project["id"], None, snapshot=None, models=["z-ai/glm-4.6"])
    seed_call(project["id"], card["id"], snapshot={}, models=[])
    data = report(capsys, project["id"])
    assert provider(data, "openrouter")["execucoes"] == 1
    assert provider(data, "nao_classificado")["execucoes"] == 1


# ---------- somente leitura e determinismo ----------


def snapshot_of_tables() -> dict[str, Any]:
    async def work(session: AsyncSession) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for table in ("usage_records", "usage_record_steps", "usage_record_models", "usage_record_prompt_parts",
                      "agent_runs", "projects", "task_cards", "provider_profiles"):
            out[table] = (await session.execute(text(f"SELECT * FROM {table} ORDER BY 1"))).all()  # noqa: S608
        return out

    return run_db(work)


def test_two_runs_over_the_same_data_print_the_same_numbers_and_change_no_row(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    seed_call(project["id"], card["id"], steps=[step(tools=[("Read", "a.py")]), step((10, 5, 150, 0))])
    seed_call(project["id"], card["id"], snapshot=AGY)
    before = snapshot_of_tables()

    first = measure(capsys, project["id"])
    second = measure(capsys, project["id"])
    first_json = measure(capsys, project["id"], "--format", "json")
    second_json = measure(capsys, project["id"], "--format", "json")

    assert first[0] == 0 and first == second
    assert first_json[0] == 0 and first_json == second_json
    assert snapshot_of_tables() == before


def test_the_analysis_connection_refuses_writes(client: TestClient, project: dict[str, Any], card: dict[str, Any]) -> None:
    record_id = seed_call(project["id"], card["id"])

    async def attempt() -> int:
        assert db.engine is not None
        async with remeasure.open_readonly(db.engine) as conn:
            assert await conn.scalar(select(func.count()).select_from(UsageRecord)) == 1  # lê normalmente
            with pytest.raises(DBAPIError, match="readonly|read-only"):
                await conn.execute(text("UPDATE usage_records SET agent_name = 'x'"))
            with pytest.raises(DBAPIError, match="readonly|read-only"):
                await conn.execute(text("DELETE FROM usage_records"))
        # O modo não vaza para a próxima conexão do mesmo engine.
        async with db.engine.begin() as writable:
            await writable.execute(text("UPDATE usage_records SET agent_name = 'novo'"))
        async with db.engine.connect() as reader:
            return int(await reader.scalar(select(func.count()).select_from(UsageRecord).where(UsageRecord.id == record_id)) or 0)

    assert asyncio.run(attempt()) == 1


def test_the_whole_analysis_reads_one_snapshot_even_if_another_connection_writes_in_the_middle(
    client: TestClient, project: dict[str, Any], card: dict[str, Any]
) -> None:
    seed_call(project["id"], card["id"])

    async def delete_from_another_connection() -> None:
        assert db.engine is not None
        if db.engine.dialect.name == "sqlite":
            # Sem espera: com o instantâneo, o commit do outro escritor é recusado na hora ("database is locked").
            writer = sqlite3.connect(str(db.engine.url.database), timeout=0)
            try:
                writer.execute("DELETE FROM usage_records")
                writer.commit()
            except sqlite3.OperationalError:
                pass
            finally:
                writer.close()
        else:
            async with db.engine.begin() as writer_conn:
                await writer_conn.execute(text("DELETE FROM usage_records"))

    async def attempt() -> tuple[int, int]:
        assert db.engine is not None
        async with remeasure.open_readonly(db.engine) as conn:
            before = int(await conn.scalar(select(func.count()).select_from(UsageRecord)) or 0)
            await delete_from_another_connection()
            after = int(await conn.scalar(select(func.count()).select_from(UsageRecord)) or 0)
        return before, after

    assert asyncio.run(attempt()) == (1, 1)


def test_steps_and_prompt_parts_of_a_record_outside_the_read_set_are_ignored(
    client: TestClient, project: dict[str, Any], card: dict[str, Any]
) -> None:
    seed_call(project["id"], card["id"], steps=[step()], parts=part_sizes(1, agent=10))
    params = remeasure.parse_params(["--project", project["id"], *PERIOD])

    async def attach() -> None:
        assert db.engine is not None
        async with remeasure.open_readonly(db.engine) as conn:
            # Como se o registro tivesse sido gravado depois da leitura das execuções.
            await remeasure._attach_steps(conn, params, [])
            await remeasure._attach_prompt_parts(conn, params, [])

    asyncio.run(attach())


# ---------- entrada inválida e período sem dados ----------


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--project", "nao-e-uuid", *PERIOD], "UUID"),
        (["--project", str(uuid.uuid4()), *PERIOD], "Projeto não encontrado"),
        (["--project", "{pid}", "--from", "2026-13-01", "--to", "2026-12-23", "--tz", TZ], "--from"),
        (["--project", "{pid}", "--from", "2026-12-02", "--to", "23/12/2026", "--tz", TZ], "--to"),
        (["--project", "{pid}", "--from", "20261202", "--to", "2026-12-23", "--tz", TZ], "AAAA-MM-DD"),
        (["--project", "{pid}", "--from", "2026-12-23", "--to", "2026-12-02", "--tz", TZ], "depois de --to"),
        (["--project", "{pid}", "--from", "2026-12-02", "--to", "2026-12-23", "--tz", "Marte/Olympus"], "Fuso desconhecido"),
        (["--project", "{pid}", *PERIOD, "--recorded-before", "2026-12-23T23:18:14"], "com fuso"),
        (["--project", "{pid}", *PERIOD, "--recorded-before", "ontem"], "--recorded-before"),
        (["--project", "{pid}", *PERIOD, "--format", "xml"], "--format"),
        (["--project", "{pid}", "--from", "2026-12-02"], "obrigatórios ausentes"),
        ([], "obrigatórios ausentes"),
    ],
)
def test_invalid_input_exits_2_with_a_clear_message_and_no_report(
    client: TestClient, project: dict[str, Any], capsys: pytest.CaptureFixture[str], argv: list[str], message: str
) -> None:
    capsys.readouterr()
    code = remeasure.main([item.replace("{pid}", project["id"]) for item in argv], engine=db.engine)
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err.startswith("Erro: ") and message in captured.err
    assert "Traceback" not in captured.err


def test_a_database_failure_exits_1_without_a_partial_report(
    client: TestClient, project: dict[str, Any], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_: Any, **__: Any) -> list[Any]:
        raise RuntimeError("conexão perdida")

    monkeypatch.setattr(remeasure, "load_executions", broken)
    code, out, err = measure(capsys, project["id"])
    assert (code, out) == (1, "")
    assert "conexão perdida" in err


def test_a_failure_prints_one_line_without_the_connection_details(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_settings() -> Any:
        raise ValueError("configuração inválida\ninput_value={'database_url': 'postgresql://user:SEGREDO@host/db'}")

    monkeypatch.setattr(remeasure, "get_settings", broken_settings)
    capsys.readouterr()
    code = remeasure.main(["--project", str(uuid.uuid4()), *PERIOD])
    captured = capsys.readouterr()
    assert (code, captured.out) == (1, "")
    assert captured.err == "Erro: a análise falhou (ValueError): configuração inválida\n"


def test_an_empty_period_reports_zeros(
    client: TestClient, project: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    data = report(capsys, project["id"])
    assert data["totais"] == {"execucoes": 0, "custo_usd": "0.00", "sem_custo": 0, "tokens_entrada": 0, "tokens_saida": 0}
    assert data["cobertura"] == {"execucoes": 0, "com_passos": 0, "com_origem": 0, "com_partes_do_prompt": 0}
    assert all(row["execucoes"] == 0 for row in data["provedores"])


# ---------- medidas do estudo: origem da entrada ----------


def origins(data: dict[str, Any], key: str) -> dict[str, Any]:
    found = [row for row in data["origem_da_entrada"]["provedores"] if row["chave"] == key]
    assert len(found) == 1, key
    row: dict[str, Any] = found[0]
    return row


def shares(provider_origins: dict[str, Any]) -> dict[str, tuple[int, str]]:
    return {row["origem"]: (row["valor"], row["percentual"]) for row in provider_origins["origens"]}


def test_claude_input_origin_weighs_the_turns_by_price_and_credits_the_growth_to_the_previous_turns_tools(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    seed_call(
        project["id"],
        card["id"],
        steps=[
            step((8, 5, 0, 992), [("Read", "a.py"), ("Bash", "cd")]),  # 1.000 tokens: consome 8 + 992 × 1,25 = 1.248
            step((10, 5, 990, 100), [("Bash", "pytest")]),  # 1.100: cresceu 100 (50 do Read, 50 do cd); consome 234
            step((10, 5, 1090, 0)),  # 1.100: sem crescimento; consome 119
        ],
    )

    data = report(capsys, project["id"])

    claude = origins(data, "claude")
    assert claude["total"] == 1601  # 1.248 + 234 + 119
    assert shares(claude) == {
        "prompt_inicial": (1569, "98.0"),  # 1.248 + 353 × 1.000/1.100
        "leitura_arquivo": (16, "1.0"),  # 353 × 50/1.100
        "cd": (16, "1.0"),
    }
    assert claude["leitura_de_codigo_percentual"] == "1.0"
    assert data["origem_da_entrada"]["execucoes_medidas"] == 1


def test_non_claude_input_origin_counts_tokens_and_a_context_drop_shrinks_every_origin(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    seed_call(
        project["id"],
        card["id"],
        snapshot=AGY,
        steps=[
            step((1000, 1, 0, 0), [("read_file", "a.py")]),
            step((1500, 1, 0, 0), [("write_file", "a.py")]),  # +500 do read_file
            step((750, 1, 0, 0)),  # compactação: a composição inteira cai pela metade
        ],
    )

    gemini = origins(report(capsys, project["id"]), "gemini_agy")

    assert gemini["unidade"] == "tokens de entrada"
    assert gemini["total"] == 3250
    assert shares(gemini) == {"prompt_inicial": (2500, "76.9"), "leitura_arquivo": (750, "23.1")}


def test_origin_lanes_keep_the_subagents_turns_apart_and_unreported_steps_are_ignored(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    seed_call(
        project["id"],
        card["id"],
        snapshot=AGY,
        steps=[
            step((1000, 1, 0, 0), [("Task", None)], origin="main"),
            step((200, 1, 0, 0), origin="subagent"),
            step((0, 0, 0, 0), [("Read", "x")], origin="main"),  # não informado pelo provedor: ignorado
            step((250, 1, 0, 0), origin="subagent"),  # +50 sem ferramenta: texto do modelo
            step((1100, 1, 0, 0), origin="main"),  # +100 do Task, apesar dos passos de subagente no meio
        ],
    )

    gemini = origins(report(capsys, project["id"]), "gemini_agy")

    assert gemini["total"] == 2550
    assert shares(gemini) == {
        "prompt_inicial": (2000, "78.4"),
        "prompt_subagente": (400, "15.7"),
        "subagente": (100, "3.9"),
        "texto_modelo": (50, "2.0"),
    }


@pytest.mark.parametrize(
    ("name", "target", "category"),
    [
        ("Read", "a.py", "leitura_arquivo"),
        ("read_file", "a.py", "leitura_arquivo"),
        ("view_file", "a.py", "leitura_arquivo"),
        ("Bash", "cat src/a.py", "leitura_terminal"),
        ("Bash", "sed src/a.py", "leitura_terminal"),
        ("run_command", "rtk read src/a.py", "leitura_terminal"),
        ("Bash", "head", "leitura_terminal"),
        ("Bash", "cd", "cd"),
        ("Bash", "export", "cd"),
        ("Bash", "pushd", "cd"),
        ("Bash", "grep", "busca"),
        ("Bash", "rtk grep", "busca"),
        ("Bash", "ls", "busca"),
        ("Grep", None, "busca"),
        ("list_dir", "src", "busca"),
        ("Bash", "pytest", "terminal"),
        ("Bash", "git commit", "terminal"),
        ("Bash", None, "terminal"),
        ("Edit", "a.py", "edicao"),
        ("write_to_file", "a.py", "edicao"),
        ("Task", None, "subagente"),
        ("mcp__agentic-dev__get_card", None, "mcp"),
        ("TodoWrite", None, "outras"),
    ],
)
def test_tool_category(name: str, target: str | None, category: str) -> None:
    assert remeasure.tool_category(name, target) == category


@pytest.mark.parametrize(
    ("name", "target", "paths"),
    [
        ("Bash", "cat a.py b.py", ["a.py", "b.py"]),
        ("Bash", "sed src/a.py", ["src/a.py"]),
        ("run_command", "rtk read src/a.py", ["src/a.py"]),
        ("Bash", "cat a.py (fora do repo) (+3)", ["a.py"]),
        ("Bash", "cat", []),
        ("Bash", "pytest", None),
        ("Read", "a.py", None),
    ],
)
def test_terminal_read_paths(name: str, target: str | None, paths: list[str] | None) -> None:
    assert remeasure.terminal_read_paths(name, target) == paths


# ---------- medidas do estudo: primeiro turno, saída encadeada e handoff ----------


def test_first_turn_is_the_first_informed_main_step_with_nearest_rank_percentiles(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    for total, cache_write in ((100, 10), (200, 20), (300, 30)):
        seed_call(
            project["id"],
            card["id"],
            steps=[
                step((0, 0, 0, 0), origin="main"),  # não informado: nunca é o primeiro turno
                step((total - cache_write, 1, 0, cache_write), origin="main"),
                step((total + 50, 1, 0, 0), origin="main"),
            ],
        )
    seed_call(project["id"], card["id"])  # sem passos: fora da medida

    first = report(capsys, project["id"])["primeiro_turno"]

    assert [(row["chave"], row["execucoes"], row["mediana_tokens"], row["p90_tokens"], row["mediana_cache_escrito"])
            for row in first] == [("claude", 3, 200, 300, 20)]


def test_chained_output_and_consumed_handoff_report_sizes_and_shares(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    two_steps = [step((900, 1, 100, 0)), step((900, 1, 100, 0))]  # 2 × 1.000 tokens
    handoff = seed_handoff(pid, cid, {"summary": "abcde", "decisions": ["ab", "cd"], "pending": [], "risks": ["x"]})
    seed_call(pid, cid, chained_input="x" * 40, steps=two_steps)
    seed_call(pid, cid, chained_input="y" * 10, consumed_handoff_id=handoff)
    seed_call(pid, cid, chained_input="", steps=two_steps)  # vazio não conta
    seed_call(pid, cid, consumed_handoff_id=uuid.uuid4())  # handoff que não existe mais: não conta

    data = report(capsys, pid)

    assert data["saida_encadeada"] == {
        "execucoes": 2,
        "percentual_das_execucoes": "50.0",
        "caracteres": {"mediana": 10, "p90": 40, "maximo": 40},
        "percentual_da_entrada_estimado": "0.50",  # 40 / 4 × 2 turnos = 20 tokens de 4.000
    }
    assert data["handoff_consumido"] == {
        "execucoes": 1,
        "percentual_das_execucoes": "25.0",
        "caracteres": {"mediana": 10, "p90": 10, "maximo": 10},
    }


def test_a_period_without_steps_has_no_study_measures_and_says_so(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    seed_call(project["id"], card["id"])

    data = report(capsys, project["id"])
    markdown = measure(capsys, project["id"])[1]

    assert data["origem_da_entrada"] == {
        "execucoes_medidas": 0, "execucoes_sem_passos_informados": 1, "provedores": []
    }
    assert data["primeiro_turno"] == []
    assert "Sem passos informados no período." in markdown


# ---------- releitura por card ----------


def at(hour: int, day: int = 10) -> datetime:
    return datetime(2026, 12, day, hour, 0, tzinfo=UTC)


def reads(*tools: tuple[str, str | None]) -> list[dict[str, Any]]:
    return [step((10, 1, 90, 0), list(tools))]


def reread_rows(data: dict[str, Any]) -> dict[str, tuple[tuple[int, int, str], tuple[int, int, str], str | None]]:
    return {
        row["coluna"]: (
            (row["metodo_arquivos"]["lidos"], row["metodo_arquivos"]["relidos"], row["metodo_arquivos"]["taxa"]),
            (row["metodo_ampliado"]["lidos"], row["metodo_ampliado"]["relidos"], row["metodo_ampliado"]["taxa"]),
            row["linha_de_base_do_estudo"],
        )
        for row in data["releitura"]["colunas"]
    }


def test_reread_by_column_in_both_methods_next_to_the_study_baseline(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    other_card = chain_card(client, pid, status="success")
    # Antes do período: não conta como histórico.
    seed_call(pid, cid, at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC), column="todo", steps=reads(("Read", "z.py")))
    seed_call(pid, cid, at=at(10), column="todo", steps=reads(
        ("Read", "a.py"), ("Read", "b.py"), ("Bash", "cat c.py"), ("Read", "(fora do repo)")))
    seed_call(pid, cid, at=at(11), column="doing", steps=reads(
        ("Read", "a.py"), ("Read", "d.py"), ("Bash", "cat c.py e.py"), ("Read", "./a.py")))
    seed_call(pid, cid, at=at(12), column="review", steps=reads(("Read", "c.py"), ("Read", "d.py"), ("Read", "z.py")))
    seed_call(pid, other_card["id"], at=at(13), column="doing", steps=reads(("Read", "a.py"), ("Bash", "cat")))

    data = report(capsys, pid)

    assert reread_rows(data) == {
        "todo": ((2, 0, "0.0"), (3, 0, "0.0"), "0.1"),
        "doing": ((3, 1, "33.3"), (5, 2, "40.0"), "53.1"),
        "review": ((3, 1, "33.3"), (3, 2, "66.7"), "56.8"),
    }
    assert [row["coluna"] for row in data["releitura"]["colunas"]] == ["todo", "doing", "review"]  # ordem do quadro
    assert data["releitura"]["total"] == {
        "metodo_arquivos": {"lidos": 8, "relidos": 2, "taxa": "25.0"},
        "metodo_ampliado": {"lidos": 11, "relidos": 4, "taxa": "36.4"},
    }
    assert data["releitura"]["linha_de_base_do_estudo"]["total"] == {"lidos": 6492, "relidos": 1916, "taxa": "29.5"}
    assert data["releitura"]["leituras_por_terminal"] == {"total": 3, "com_caminho": 2, "cobertura_percentual": "66.7"}
    markdown = measure(capsys, pid)[1]
    assert "| Doing | 3 | 1 | 33.3 | 5 | 2 | 40.0 | 53.1 |" in markdown
    assert "29.5 (1916 de 6492)" in markdown


def test_reread_orders_a_card_by_when_it_happened_and_keeps_retries_apart(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    run = uuid.uuid4()
    # Gravada por último, mas aconteceu primeiro: é ela que lê pela primeira vez.
    seed_call(pid, cid, at=at(12), column="review", steps=reads(("Read", "a.py")))
    seed_call(pid, cid, at=at(9), column="doing", steps=reads(("Read", "a.py")), run_id=run)
    # A tentativa 2 do fallback é uma execução à parte, depois da 1, e relê o que a 1 leu.
    seed_call(pid, cid, at=at(9), column="doing", attempt=2, steps=reads(("Read", "a.py")), run_id=run)

    rows = reread_rows(report(capsys, pid))

    assert rows["doing"][0] == (2, 1, "50.0")
    assert rows["review"][0] == (1, 1, "100.0")


def test_reread_counts_a_file_once_per_execution_and_ignores_executions_without_a_card(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    seed_call(pid, cid, at=at(9), steps=reads(("read_file", "a.py"), ("read_file", "a.py"), ("view_file", "a.py")))
    seed_call(pid, None, at=at(10), steps=reads(("Read", "a.py")))  # execução apagada: sem card

    data = report(capsys, pid)

    assert reread_rows(data)["doing"][0] == (1, 0, "0.0")
    assert data["releitura"]["execucoes_sem_card"] == 1


def test_reread_tokens_are_the_share_of_input_that_reread_reads_account_for(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    seed_call(pid, cid, at=at(9), snapshot=AGY, steps=[step((100, 1, 0, 0), [("read_file", "a.py")]), step((100, 1, 0, 0))])
    # Segunda execução: 1.000 de contexto inicial; o turno lê a.py (já lido), o próximo recebe +1.000 dele.
    seed_call(
        pid, cid, at=at(10), snapshot=AGY,
        steps=[step((1000, 1, 0, 0), [("read_file", "a.py")]), step((2000, 1, 0, 0)), step((2000, 1, 0, 0))],
    )

    tokens = report(capsys, pid)["releitura"]["entrada_relida"]

    # Execução 1: 100 + 100 (a.py nunca lido: não é releitura). Execução 2: 1.000 + 2.000 + 2.000, e a.py
    # relido responde por 1.000 de cada um dos dois últimos turnos = 2.000 de 5.000. Total geral: 5.200.
    assert tokens == [{"chave": "gemini_agy", "nome": "Gemini (AGY)", "metodo_arquivos_percentual": "38.5",
                       "metodo_ampliado_percentual": "38.5"}]


# ---------- medidas novas ----------


def part_sizes(scheme: int = 1, **sizes: int) -> dict[str, int | None]:
    names = ("agent", "card", "epic", "instructions", "handoff", "chained")
    out: dict[str, int | None] = {"scheme": scheme, **{f"{name}_chars": sizes.get(name, 0) for name in names}}
    if scheme == 2:
        out["context_chars"] = sizes.get("context", 0)
        out["platform_notices_chars"] = sizes.get("platform_notices", 0)
    return out


def test_main_vs_subagents_by_provider_and_by_agent_only_over_instrumented_calls(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    seed_call(pid, cid, agent_name="Review - Orquestrador", cost="1.00",
              steps=[step((10, 5, 100, 0), origin="main"), step((30, 15, 300, 0), origin="subagent")])
    seed_call(pid, cid, agent_name="Dev", cost="2.00",
              steps=[step((10, 5, 100, 0), origin="main"), step((10, 5, 100, 0), origin="main")])
    seed_call(pid, cid, agent_name="Dev", snapshot=AGY, steps=[step((10, 5, 100, 0)), step((10, 5, 100, 0))])  # sem origem
    seed_call(pid, cid, agent_name="Dev")  # sem passos

    split = report(capsys, pid)["principal_x_subagentes"]

    assert split["cobertura"] == {"medidas": 2, "execucoes": 4, "percentual": "50.0", "medida": True}
    # Claude pesa entrada + 0,1 cache lido + 1,25 cache escrito + 5 saída: o orquestrador tem 900 (principal) e 2.700
    # (subagente) unidades de 3.600, e o US$ 1,00 se divide em 0,25 e 0,75; o Dev tem só o principal.
    assert split["provedores"] == [
        {
            "chave": "claude", "nome": "Claude", "execucoes": 2,
            "passos_principal": 3, "passos_subagentes": 1,
            "entrada_principal": 330, "entrada_subagentes": 330,
            "saida_principal": 15, "saida_subagentes": 15,
            "percentual_entrada_subagentes": "50.0",
            "custo_estimado_principal_usd": "2.25", "custo_estimado_subagentes_usd": "0.75",
        }
    ]
    assert [(row["agente"], row["execucoes"], row["passos_subagentes"], row["percentual_entrada_subagentes"],
             row["custo_estimado_subagentes_usd"]) for row in split["agentes"]] == [
        ("Review - Orquestrador", 1, 1, "75.0", "0.75"),
        ("Dev", 1, 0, "0.0", "0.00"),  # zero de subagente numa chamada informada é dado real
    ]


def test_unreported_steps_are_counted_by_provider_and_left_out_of_the_other_step_measures(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    seed_call(pid, cid, steps=[step((10, 5, 100, 0), [("Read", "a.py")]), step((0, 0, 0, 0))])
    seed_call(pid, cid, snapshot=OPENROUTER, steps=[step((0, 0, 0, 0))] * 3)
    seed_call(pid, cid, snapshot=OPENROUTER)  # sem passos: fora da medida

    data = report(capsys, pid)

    assert data["passos_nao_informados"]["cobertura"] == {"medidas": 2, "execucoes": 3, "percentual": "66.7", "medida": True}
    assert [
        (r["chave"], r["execucoes"], r["passos"], r["passos_nao_informados"], r["percentual"],
         r["execucoes_com_algum"], r["execucoes_com_todos"])
        for r in data["passos_nao_informados"]["provedores"]
    ] == [("claude", 1, 2, 1, "50.0", 1, 0), ("openrouter", 1, 3, 3, "100.0", 1, 1)]
    assert data["origem_da_entrada"]["execucoes_medidas"] == 1  # a execução toda zerada não entra
    assert [row["chave"] for row in data["origem_da_entrada"]["provedores"]] == ["claude"]


def test_prompt_parts_are_summarized_per_scheme_and_never_mixed(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    for agent, card_chars, instructions in ((100, 10, 50), (200, 10, 50), (300, 10, 50)):
        seed_call(pid, cid, parts=part_sizes(1, agent=agent, card=card_chars, instructions=instructions))
    seed_call(pid, cid, parts=part_sizes(2, agent=1000, epic=500, context=250, platform_notices=50))
    seed_call(pid, cid)  # sem tamanhos: fora da medida

    parts = report(capsys, pid)["partes_do_prompt"]

    assert parts["cobertura"] == {"medidas": 4, "execucoes": 5, "percentual": "80.0", "medida": True}
    assert [(group["scheme"], group["execucoes"]) for group in parts["esquemas"]] == [(1, 3), (2, 1)]
    first = parts["esquemas"][0]
    assert first["total"] == {"mediana": 260, "p90": 360}
    assert {p["parte"]: (p["mediana"], p["p90"], p["percentual_do_total"]) for p in first["partes"]} == {
        "agent": (200, 300, "76.9"),
        "card": (10, 10, "3.8"),
        "epic": (0, 0, "0.0"),
        "instructions": (50, 50, "19.2"),
        "handoff": (0, 0, "0.0"),
        "chained": (0, 0, "0.0"),
    }
    second = parts["esquemas"][1]
    assert second["total"] == {"mediana": 1800, "p90": 1800}
    assert {p["parte"]: (p["mediana"], p["p90"]) for p in second["partes"]} == {
        "agent": (1000, 1000),
        "card": (0, 0),
        "epic": (500, 500),
        "instructions": (0, 0),
        "context": (250, 250),
        "platform_notices": (50, 50),
    }


@pytest.mark.parametrize("with_calls", [False, True], ids=["no-calls", "calls-without-instrumentation"])
def test_a_period_without_measured_calls_says_so_with_zero_coverage(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str], with_calls: bool
) -> None:
    if with_calls:
        seed_call(project["id"], card["id"])
    total = 1 if with_calls else 0

    data = report(capsys, project["id"])
    markdown = measure(capsys, project["id"])[1]

    for name in ("principal_x_subagentes", "passos_nao_informados", "partes_do_prompt"):
        assert data[name]["cobertura"] == {"medidas": 0, "execucoes": total, "percentual": "0.0", "medida": False}
    assert data["principal_x_subagentes"]["provedores"] == data["passos_nao_informados"]["provedores"] == []
    assert data["partes_do_prompt"]["esquemas"] == []
    assert markdown.count(f"Cobertura 0 de {total} execuções: sem chamadas medidas") == 3


# ---------- só agregados, sem superfície nova ----------


def test_the_report_has_only_aggregates_never_prompts_responses_paths_or_handoff_text(
    client: TestClient, project: dict[str, Any], card: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    pid, cid = project["id"], card["id"]
    secret_handoff = seed_handoff(pid, cid, {"summary": "SEGREDO-HANDOFF", "decisions": ["SEGREDO-HANDOFF-2"],
                                             "pending": [], "risks": []})
    seed_call(
        pid, cid,
        snapshot={**CLAUDE, "prompt": "SEGREDO-PROMPT"},
        chained_input="SEGREDO-ENCADEADO",
        consumed_handoff_id=secret_handoff,
        steps=[step((10, 5, 100, 0), [("Read", "src/SEGREDO-CAMINHO.py"), ("Bash", "cat src/SEGREDO-CAMINHO-2.py")])],
        parts=part_sizes(1, agent=10),
    )
    seed_call(pid, cid, steps=[step((10, 5, 100, 0), [("Read", "src/SEGREDO-CAMINHO.py")])])

    outputs = [measure(capsys, pid)[1], measure(capsys, pid, "--format", "json")[1]]

    for output in outputs:
        assert "SEGREDO" not in output
    # O caminho foi lido e contou como releitura: só o número sai.
    assert reread_rows(json.loads(outputs[1]))["doing"][0] == (2, 1, "50.0")


def test_the_analysis_is_not_exposed_by_the_app() -> None:
    from pathlib import Path

    from app.main import create_app

    paths = {getattr(route, "path", "") for route in create_app().routes}
    assert not any("remeasure" in path or "remedi" in path for path in paths)
    app_dir = Path(remeasure.__file__).parents[1]
    importers = [
        str(path.relative_to(app_dir))
        for path in sorted(app_dir.rglob("*.py"))
        if "analysis" not in path.parts and "app.analysis" in path.read_text(encoding="utf-8")
    ]
    assert importers == []
