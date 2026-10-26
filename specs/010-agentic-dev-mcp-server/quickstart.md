# Quickstart: validar o Servidor MCP do Agentic Dev

Guia de validação ponta a ponta. Contratos: [mcp-tools.md](contracts/mcp-tools.md),
[tokens-api.md](contracts/tokens-api.md), [ui-tokens.md](contracts/ui-tokens.md).

## Pré-requisitos

- Backend e frontend rodando localmente (README → "Rodando localmente") com a migração `0006` aplicada
  (`uv run alembic upgrade head` em `backend/`), ou uma instância de nuvem com o deploy da feature.
- `uv` instalado; Claude Code (ou outro cliente MCP).
- Um projeto com runner conectado (para a US3).

## 1. Testes automatizados

```bash
cd backend && uv run pytest tests/test_personal_tokens.py tests/test_token_auth.py tests/test_migrations.py
cd mcp-server && uv run pytest            # contract + unit + integration
cd frontend && npm test -- TokensPage Navbar
cd backend && uv run mypy app && cd ../mcp-server && uv run mypy agentic_mcp tests
```

Resultado esperado: tudo verde.

## 2. Gerar um token (FR-016, FR-018, FR-019)

1. Na interface, clicar na chave da navbar → `/tokens` → **Gerar token**.
2. Nome "quickstart-rw", escopo **Leitura e escrita**, validade padrão (30 dias) → o valor `agd_pat_…`
   aparece uma única vez. Copiar.
3. Repetir com "quickstart-ro" e escopo **Somente leitura**.
4. A lista mostra os dois tokens, com expiração em +30 dias e "Nunca usado".

## 3. Conectar o MCP (FR-014, SC-001)

```bash
claude mcp add agentic-dev \
  -e AGENTIC_MCP_URL=http://localhost:8000 \
  -e AGENTIC_MCP_TOKEN=<valor de quickstart-rw> \
  -- uv run --directory /caminho/para/agentic-dev/mcp-server agentic-mcp
```

(Para uma instância de nuvem, usar a URL dela e `uvx --from "git+https://github.com/mikansc/agentic-dev#subdirectory=mcp-server" agentic-mcp`.)

Em `claude` → `/mcp`: `agentic-dev` conectado, com 36 operações. Cronometrar do passo 2 até aqui: menos de
5 minutos.

## 4. Cenários (pedir ao assistente em linguagem natural)

| # | Pedido | Esperado |
|---|---|---|
| US1 | "Liste meus projetos e as entregas ativas do projeto X" | Dados iguais aos da interface. As arquivadas só aparecem quando pedidas. |
| US1 | "Mostre o histórico do card Y" | Execuções com agente, status, resposta e avisos, em ordem cronológica. |
| US1 | "Abra o projeto 00000000-0000-0000-0000-000000000000" | `nao_encontrado: Project not found`. |
| US2 | "Crie a entrega 'Teste MCP' no projeto X, escreva um Discovery curto, aprove e avance" | Na interface, a entrega está na 2ª fase, com o conteúdo no relatório. A atualização aparece sem recarregar (≤ 2 s). |
| US2 | "Avance a entrega" (fase atual não aprovada) | `conflito: Phase '…' must be approved before advancing`. |
| US2 | Na Lista de Tarefas: "Escreva 5 tarefas, aprove e avance" | 5 cards no Backlog do Kanban. |
| US3 | "Mova o card Z para Doing" (runner conectado) | O card muda de coluna, os agentes de Doing rodam e o Kanban aberto reflete a mudança. |
| US3 | O mesmo com o runner desconectado | Igual à web: o card muda de coluna e fica `queued` (aguardando runner), sem erro. `conflito/runner_offline` só aparece em `run_phase_pipeline`. |
| US4 | "Cadastre o agente 'revisor' e coloque-o no pipeline de Review" | Aparece em Agentes e Pipelines na interface. |
| US4 | "Renomeie a fase Discovery" (com entregas ativas) | `conflito` `phases_locked`. |
| FR-010 | "Exclua o agente 'revisor'" | 1ª chamada sem `confirm` → `validacao`. O assistente pede confirmação e só então exclui. |
| FR-010 | "Arquive a entrega 'Teste MCP'" | 1ª chamada sem `confirm` → `validacao` avisando que é permanente. O assistente pede confirmação e só então arquiva. |
| FR-010 | "Exclua a entrega 'Teste MCP'" | O assistente informa que pelo MCP só é possível arquivar (e que arquivar é permanente). |
| FR-013 | "Crie o projeto P2" | A resposta não tem `runner_token` e orienta a gerar o token na aba Runner. |

## 5. Segurança (FR-017, FR-018, SC-006)

1. Trocar `AGENTIC_MCP_TOKEN` pelo token `quickstart-ro` → "aprove a fase atual" → `sem_permissao`
   (`token_read_only`). Na interface, a fase continua não aprovada. As consultas funcionam.
2. Revogar `quickstart-rw` na interface → a próxima operação do MCP → `nao_autenticado`.
3. `curl -H "Authorization: Bearer <token ativo>" http://localhost:8000/` e `…/api/v1/tokens` → 401 (o PAT
   não serve como login da interface).
4. Parar o backend → qualquer operação → `indisponivel` em ≤ 15 s.
5. Na lista de tokens, "Último uso" do token usado está preenchido.

## Notas da validação (2026-10-25)

- Seções 2 a 5 executadas contra o backend local (`uvicorn` com SQLite e migrações até `0006`), com o
  `agentic-mcp` real por stdio (cliente `mcp.Client` + `StdioServerParameters`): 21/21 verificações ok. Os
  tokens foram gerados pela API `/api/v1/tokens` (a mesma chamada da página `/tokens`); a conexão pelo
  Claude Code e o passo a passo na interface não foram feitos nesta validação.
- Mudou em relação ao roteiro original: mover um card sem runner online **não** devolve `runner_offline`; o
  card fica `queued`, como na web (tabela acima corrigida). O SDK instalado é o `mcp` 2.x, em que o FastMCP
  se chama `MCPServer` e a sessão em memória dos testes é `mcp.Client(server)`.
