# Agentic Dev

Gerenciador de processos de desenvolvimento agêntico: projetos vinculados ao GitHub, entregas multifásicas
(Discovery → Estudos Técnicos → Decisões Técnicas → Lista de Tarefas → Execução), pipelines configuráveis de
agentes por fase/coluna e um Kanban reativo cujas colunas disparam agentes num **Local Runner** conectado por
WebSocket reverso.

| Diretório   | Stack                                                        |
| ----------- | ------------------------------------------------------------ |
| `backend/`  | FastAPI, SQLAlchemy 2.0 async, Alembic, PostgreSQL 16        |
| `runner/`   | CLI Python (Typer + websockets + rich)                       |
| `frontend/` | React 19 + TypeScript + Styled Components + `@dnd-kit`       |

Especificação: [`specs/001-core-platform/`](specs/001-core-platform/).

## Rodando localmente

```bash
docker compose up -d                                   # PostgreSQL 16
cd backend && uv sync && uv run alembic upgrade head
uv run uvicorn app.main:app --reload                   # http://localhost:8000
```

```bash
cd frontend && npm install && npm run dev              # http://localhost:5173
```

Crie um projeto na UI, copie o token exibido (aba **Runner**) e, no clone local do repositório:

```bash
cd runner && uv sync
uv run agentic-runner start --token <TOKEN> --server-url ws://localhost:8000 --repo /caminho/do/clone
```

Por padrão cada agente é executado com `claude --print <prompt>`; troque com `--agent-command`
(placeholders `{prompt}`, `{model}`, `{name}`, já com escape de shell) ou defina `command` no agente para
rodar um comando fixo (ex.: `make test`). A coluna **Review** garante um Pull Request via `gh` antes dos agentes.

## Deploy

- **Render + Neon (gratuito, sem servidor):** [`deploy/render/README.md`](deploy/render/README.md).
- **VM própria** (ex.: Oracle Cloud Always Free) com Docker Compose, HTTPS automático e login:
  [`deploy/README.md`](deploy/README.md).

## Protocolo do Runner

O runner abre a conexão (`/ws/runners`) e envia `RUNNER_REGISTER` com o token; nenhuma porta é aberta localmente.
Mensagens: `JOB_DISPATCH`, `JOB_CANCEL`, `STAGE_DISPATCH` (nuvem → runner); `HEARTBEAT`, `LOG_STREAM`,
`JOB_FINISHED`, `STAGE_FINISHED` (runner → nuvem). Sem mensagens por 30s o runner é considerado desconectado e
os cards em execução ficam `runner_disconnected` (retentáveis). Navegadores assinam `/ws/clients?project_id=…`.

## Testes

```bash
cd backend && uv run pytest && uv run mypy app      # SQLite por padrão
AGENTIC_TEST_DATABASE_URL=postgresql+asyncpg://agentic:agentic@localhost:5432/agentic_test uv run pytest
cd runner && uv run pytest && uv run mypy agentic_runner
cd frontend && npm test && npm run typecheck
```
