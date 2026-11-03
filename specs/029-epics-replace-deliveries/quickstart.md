# Quickstart: validar Épicos

## Pré-requisitos

- Backend, frontend e runner v7 rodando localmente (README), runner conectado ao projeto.
- Repositório do projeto com remoto no GitHub, `gh` autenticado na máquina do runner, permissão de push e de merge.
- Banco com ao menos uma Entrega antiga (com cards) criada antes de aplicar a migração `0016`.

```bash
cd backend && uv run alembic upgrade head
```

## Testes automatizados

```bash
cd backend && uv run pytest tests/test_epics.py tests/test_epic_technical.py tests/test_epic_execution.py tests/test_migration_0016.py tests/test_ws_protocol_v7.py
```

```bash
cd runner && uv run pytest tests/test_epic_jobs.py tests/test_merge_pull_request.py
```

```bash
cd mcp-server && uv run pytest tests/contract/test_tools.py
```

```bash
cd frontend && npm test -- epic
```

## Cenários manuais

1. **Migração (US1, SC-006)**: abrir `Épicos` → a Entrega antiga aparece; aba Produto com o conteúdo da fase Discovery; aba Técnico com o texto legado de Estudos/Decisões; aba Tarefas com os cards. Não há "Entrega" nem aba de fases nas configurações.
2. **Discover → épico (US1)**: criar ideia, conversar, fechar, confirmar → página do épico na aba Produto, PRD com `RF-NN`, "PRD aprovado por você".
3. **Refinamento técnico (US2)**: aba Técnico → "Iniciar refinamento técnico" → responder perguntas → "Fechar refinamento" → resumo + decisões com chips de requisito, todas em Aprovado, botão "Aprovar épico".
4. **Revisão (US3)**: marcar D1 e D2 como Revisar, comentar D1 → botão "Enviar 2 para revisão" → chat reabre com o card "Rodada de revisão" → fechar → D1/D2 com nova versão; se outra decisão mudou, aparece "alterada nesta rodada" com diff. Recarregar no meio da marcação mantém o rascunho.
5. **Aprovação e preparação (US4)**: "Aprovar épico" → escolher um quadro não padrão → Tarefas mostra "Criando branch e ADRs" → "Gerando cards". Conferir no GitHub: branch `epic/…`, ADRs em `docs/adr`, PR draft para `main`. Cards no Backlog do quadro escolhido, cada um com requisitos/decisões.
6. **Execução (US5)**: mover um card até `review` → PR do card aponta para a feature branch. Levar à coluna final → PR mergeado na feature branch, card arquivado.
7. **Conflito (US5)**: criar conflito manual na feature branch, levar o card à coluna final → card volta à última coluna com agentes com a pendência de conflito no handoff.
8. **Conclusão (US5, SC-007)**: concluir o último card → PR de feature fica "Ready for review" com o relatório no corpo, épico "Aguardando merge". Mergear no GitHub → em até 1 min o épico vira "Concluído". Arquivar.
9. **Reabrir (US3/US4)**: num épico em execução, enviar D1 para revisão → aprovação invalidada, cards intactos; reaprovar → ADR de D1 atualizada na feature branch; "Gerar cards para as mudanças" cria só cards novos.
10. **MCP**: `list_epics`, `get_epic`, `submit_technical_review`, `approve_epic` reproduzem 4–5; `list_deliveries` não existe.

## Resultado (2026-11-03)

Testes automatizados: todos passam.

| Pacote | Comando acima | Suíte completa |
|---|---|---|
| backend | 50 passed | 747 passed; `mypy app` limpo |
| runner | 25 passed | 205 passed; `mypy agentic_runner` limpo |
| mcp-server | 114 passed | 188 passed; `mypy agentic_mcp` limpo |
| frontend | 55 passed (11 arquivos) | 527 passed; `tsc --noEmit` limpo |

Cenários manuais 1–10: **não executados**. Precisam do login com GitHub no app, de um runner v7 conectado com
`gh` autenticado (push e merge) e das migrações 0016 e 0017 aplicadas no banco local (a 0016 foi aplicada no banco
de desenvolvimento; a 0017 ainda não).

