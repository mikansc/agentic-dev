# agentic-mcp

Servidor MCP do Agentic Dev: por stdio (`agentic-mcp`) e por HTTP, servido pelo backend em `/mcp` (feature 011).
Instalação, token e configuração dos clientes: seção
[Servidor MCP](../README.md#servidor-mcp) do README principal. Contrato das operações:
[`specs/010-agentic-dev-mcp-server/contracts/mcp-tools.md`](../specs/010-agentic-dev-mcp-server/contracts/mcp-tools.md); as operações de cards (criar avulso, editar, excluir) em
[`specs/014-standalone-cards/contracts/mcp-tools.md`](../specs/014-standalone-cards/contracts/mcp-tools.md).

## Desenvolvimento

```bash
cd mcp-server
uv sync                              # inclui o backend (../backend) como dependência de desenvolvimento
uv run pytest                        # contrato, unidade e integração (app FastAPI real em SQLite)
uv run mypy agentic_mcp tests        # strict
```

Os testes de integração sobem o app do backend em processo (`httpx.ASGITransport`) e abrem uma sessão MCP em
memória (`mcp.Client(build_server(client))`); não precisam de rede nem de PostgreSQL.

## Tipo de card

Cada card tem um tipo entre quatro chaves estáveis (os rótulos da interface estão entre parênteses): `task`
(Tarefa, padrão), `epic` (Épico), `bug` (Bug) e `study` (Estudo).

- `create_card` aceita `type` opcional; omitido, a API cria `task`.
- `update_card` aceita `type` opcional. Um payload só com `type` reclassifica o card em qualquer coluna e
  status, inclusive card arquivado, sem `confirm`; com `type` e outro campo, vale a regra do Backlog e, fora
  dela, o REST recusa tudo atomicamente (conflito/card_not_editable).
- `get_card`, `get_kanban_board` e `list_epic_cards` devolvem o campo `type`, inclusive para cards arquivados.
- Tipo desconhecido ou vazio é recusado com `validacao` (422) e não altera o card. No MCP, `type` nulo equivale
  a omitir o campo; um payload de `update_card` só com `type` nulo é recusado pela validação de ao menos um
  campo.

## Gravação opcional de ADRs (`write_adrs`)

Projetos escolhem se as ADRs dos épicos aprovados são gravadas no repositório (`write_adrs`, padrão `true`) ou
publicadas em um único comentário no PR de feature (modo desligado, que exige Runner no protocolo 21 para publicar o
comentário):

- `create_project` e `update_project` aceitam `write_adrs` opcional (em `create_project`, omitido vira `true`).
- `create_project_from_template` aceita `write_adrs` apenas ao criar projeto novo; se informado junto com `project_id`,
  a tool recusa antes de chamar a API porque a escolha pertence ao projeto existente.
- `list_projects`, `get_project` e `get_epic` devolvem `write_adrs` (no épico, o valor efetivo booleano: `epics.write_adrs`
  congelado após a primeira aprovação, ou o `projects.write_adrs` atual enquanto nunca foi aprovado — nunca `null`);
  `adr_dir` continua obrigatório nos vínculos e só é usado quando `write_adrs` é `true`.
- A republicação manual do comentário no PR (**Publicar de novo**, job `comment_adrs`) é exclusiva da interface web e
  da API REST (`POST /api/v1/projects/{project_id}/epics/{epic_id}/repositories/{repository_id}/adr-comment/publish`);
  não há tool MCP correspondente.

## Execuções: `outcome` e `outcome_reason`

As execuções devolvidas por `list_card_runs` e por `get_card_chain` (cada passo em `latest_run`) reutilizam o
mesmo `_run_view` e expõem dois campos novos, derivados do veredito do agente (`<agent_status>`):

- `outcome`: `success`, `error` ou `null`.
- `outcome_reason`: o motivo do veredito de erro (`string`) ou `null`.

Execuções puladas (cadeia interrompida por um veredito de erro) e as anteriores à migração `0039` têm
`outcome = null`.

## Teste manual

Com o backend local rodando (`http://localhost:8000`) e um token gerado em **Configurações → Tokens de acesso** (`/settings/tokens`, no menu do avatar):

```bash
AGENTIC_MCP_URL=http://localhost:8000 AGENTIC_MCP_TOKEN=agd_pat_... \
  npx @modelcontextprotocol/inspector uv run agentic-mcp
```

Também funciona `uv run python -m agentic_mcp`. O stdout é exclusivo do protocolo; os logs vão para o stderr
(nível em `AGENTIC_MCP_LOG_LEVEL`, padrão `WARNING`) e nunca incluem o token.

## Estrutura

| Módulo | Papel |
| --- | --- |
| `config.py` | `AGENTIC_MCP_URL`, `AGENTIC_MCP_TOKEN`, `AGENTIC_MCP_TIMEOUT` |
| `client.py` | `ApiClient` (httpx, `Authorization: Bearer`) e tradução de erros em categorias |
| `results.py` | paginação, truncamento de textos e remoção de segredos |
| `server.py` | `build_server()`: `MCPServer("agentic-dev")` com as instruções e todas as operações |
| `http.py` | `build_http_app()`: app Streamable HTTP (stateless, JSON) montado pelo backend em `/mcp`; o token de cada requisição chega ao `ApiClient` por um `ContextVar` |
| `tools/read.py`, `boards.py`, `discover.py`, `epics.py`, `kanban.py`, `notes.py`, `config.py`, `templates.py` | as operações (o `discover.py` inclui `update_idea_text`, que edita só o texto, e `update_idea_title`, que ajusta o título de uma ideia `awaiting` ou `refining` com `expected_title`; o `kanban.py` inclui `get_card_handoff` e `update_card_handoff` por `agent_id`, devolvendo as `refs` de cada versão e mantendo as da versão anterior na escrita; o `config.py` expõe `context_manifest` em `create_agent`/`update_agent` com conflito `manifest_breaks_chain`; e o `templates.py` traz `list_repo_templates` e `create_project_from_template`) |

## CI

O repositório não tem pipeline de CI nem `Makefile`; rode os comandos acima junto com os de `backend/`,
`runner/` e `frontend/` (seção "Testes" do README principal) antes de abrir um PR.
