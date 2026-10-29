# Quickstart: validar o fluxo de Discover

**Feature**: 019-product-discover-flow

## Pré-requisitos

- **Backend:** migração `0010_discover` aplicada (`cd backend && uv run alembic upgrade head`). Todo projeto existente deve ter o agente "Discover" e o passo `discover` (tela Pipelines → aba Discover).
- **Runner:** atualizado para o protocolo 4 e conectado ao projeto. Um runner v3 deve ser recusado com "Runner outdated".
- **Ambiente local:** `claude` (Claude Code CLI) autenticado na máquina do runner. Repositório do projeto com `origin` acessível.
- **Contratos e regras:** [discover-api.md](contracts/discover-api.md), [runner-protocol.md](contracts/runner-protocol.md), [agent-envelope.md](contracts/agent-envelope.md), [ui-discover.md](contracts/ui-discover.md), [mcp-tools.md](contracts/mcp-tools.md) e [data-model.md](data-model.md).

## Testes automatizados

```bash
cd backend && uv run pytest tests/test_discover_envelope.py tests/test_discover_api.py tests/test_discover_orchestration.py tests/test_websocket_protocol.py tests/test_migrations.py tests/test_migration_0010_data.py && uv run mypy app
```

```bash
cd runner && uv run pytest tests/test_agent_output.py tests/test_executor.py tests/test_discover_worktree.py tests/test_client.py
```

```bash
cd mcp-server && uv run pytest
```

```bash
cd frontend && npm run typecheck && npm test -- discover QuestionCard IdeaChatPage IdeaReviewPage useWebSocket PipelineSettings
```

## Cenários manuais

| # | Passos | Resultado esperado |
|---|---|---|
| 1 | Aba Discover → escrever uma ideia de 3 linhas → "Iniciar refinamento". | Abre o chat com a ideia como 1ª mensagem e "Pensando…" visível em até 2 s. A lista mostra a ideia "Em refinamento" com a 1ª linha como título. (US1, SC-001) |
| 2 | Aguardar a resposta. | O agente responde com perguntas: card com opções, recomendada marcada e "Outro". O input livre fica bloqueado com "Responda às perguntas acima". (US2, FR-014) |
| 3 | Responder com uma opção e com "Outro" numa pergunta múltipla → "Enviar respostas". | O card fica em modo leitura com as escolhas, aparece "Pensando…" e chega a próxima resposta. (FR-013, FR-015) |
| 4 | Durante "Pensando…", clicar "Interromper". | A mensagem fica marcada "interrompida" e o input é liberado. Uma nova mensagem continua a conversa com contexto. (FR-017) |
| 5 | Abrir a mesma ideia em duas abas e enviar numa delas. | As duas mostram "Pensando…". A outra aba não consegue enviar. (FR-018, FR-019) |
| 6 | Sair da tela, voltar pela lista e enviar uma mensagem que referencia algo decidido antes. | O agente responde considerando o histórico. (US4) |
| 7 | Apagar a sessão local (`~/.claude/projects/<worktree>/<session>.jsonl`) e enviar uma mensagem. | A resposta ainda considera o histórico (fallback). A atividade mostra o aviso de sessão reiniciada. (FR-008, SC-005) |
| 8 | Desligar o runner. | O input, "Fechar ideia" e o composer ficam desabilitados com "Runner offline". Religar reabilita sem recarregar. (FR-020) |
| 9 | Desligar o runner durante "Pensando…". | A mensagem fica "falhou", entra um erro legível no chat e, com o runner de volta, "Reenviar" funciona. |
| 10 | Mover um card para `doing` (agente demorado) e, em paralelo, enviar mensagens no discover. | Os turnos respondem sem esperar o card. `git status` no checkout principal e na worktree fica limpo depois. (SC-006, SC-007) |
| 11 | "Fechar ideia". | Aparece "Gerando PRD…" e depois "PRD gerado — Revisar". A revisão mostra título, objetivo e PRD com as 8 seções. (US3) |
| 12 | Na revisão, "Voltar ao chat", enviar mais uma mensagem e "Fechar ideia" de novo. | O PRD é regenerado incluindo a nova informação. (FR-032) |
| 13 | Editar o título e uma linha do PRD → "Criar Entrega". | Abre a Entrega com o título editado, na fase Discovery em rascunho com o PRD editado, e o link "Ver conversa de origem". A ideia fica "Fechada", com o chat só leitura e o link "Ver Entrega". (FR-033 a FR-035) |
| 14 | Em outra ideia, "Descartar" → confirmar. | Status "Descartada", sem input, histórico legível. (FR-005, FR-036) |
| 15 | Pipelines → Discover: tentar vincular um agente com `can_write`. | O agente não aparece no seletor. Pela API, `422 discover_agent_can_write`. |
| 16 | Remover o vínculo Discover e tentar criar uma ideia. | O envio é bloqueado com aviso e link para configurar. (FR-028) |

## MCP

1. `create_idea(project_id, "…")` e depois `get_idea` até `active_turn` ficar nulo: a última mensagem é do agente.
2. `send_idea_message` com perguntas pendentes retorna `conflito/questions_pending`.
3. `close_idea`, `get_idea` até haver `draft`, e `confirm_idea` retorna o `delivery_id`. `get_delivery` mostra o PRD na fase `discovery`.
