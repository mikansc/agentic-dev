# Quickstart: validar os agentes padrão do épico

## Pré-requisitos

- Backend com migrações aplicadas até a `0018` (`cd backend && alembic upgrade head`).
- Runner conectado a um projeto de teste (para os cenários 4 e 5).
- MCP `agentic-dev` disponível (ou a UI).

## 1. Testes automatizados

```bash
cd backend && pytest tests/test_default_agents.py tests/test_agent_presets.py \
  tests/test_migration_0018_data.py tests/test_epic_execution.py tests/test_epic_technical.py tests/test_projects.py
cd runner && pytest tests/test_epic_jobs.py
```

Esperado: todos passam. Os testes cobrem [contracts/default-agents.md](contracts/default-agents.md) e cada regra de [contracts/agent-prompts.md](contracts/agent-prompts.md).

## 2. Projeto novo (US2, SC-001)

1. `create_project` com um repositório qualquer.
2. `list_agents`: aparecem Discover, Arquiteto técnico e Gerador de cards.
3. `get_pipeline`: `technical` e `card_generation` têm um passo cada, com esses agentes.

## 3. Projeto existente (US2, US4, SC-002)

Antes de aplicar a `0018`, prepare três projetos:

- **A**: sem passos nas etapas do épico.
- **B**: etapa técnica ligada a um agente do usuário.
- **C**: "Gerador de cards" com o prompt antigo, mais um "Arquiteto técnico" com prompt editado.

Depois de `alembic upgrade head`:

- **A** tem os dois agentes padrão ligados.
- **B** mantém o agente do usuário.
- **C** tem o "Gerador de cards" com o prompt novo e `version + 1`, e o "Arquiteto técnico" continua com o prompt editado.

## 4. Refinamento técnico (US3)

No projeto novo, crie um épico com o PRD de **E1** (abaixo) e chame `start_technical_refinement`.

- A primeira resposta do agente resume as áreas do código afetadas, antes de qualquer pergunta.
- Cada pergunta tem 2 a 4 opções, uma com a marca de recomendada.
- Depois de `close_technical_refinement`, cada decisão traz refs ou é transversal, e tem `tradeoffs`, `impacts` e ADR quando for estrutural. O resumo lista os requisitos não cobertos.
- Peça a revisão de uma decisão com `submit_technical_review`: só ela muda, ou o agente sinaliza a mudança fora do escopo.

## 5. Épicos de referência para os cards (US1, SC-003 a SC-006)

| Épico | PRD | Decisões | Esperado |
|---|---|---|---|
| **E1** médio | 6 RF, 1 RNF, 2 US | 4 (D1 e D2 no mesmo módulo; D4 transversal) | 3 a 8 cards; D1 e D2 no mesmo card ou com dependência declarada |
| **E2** pequeno | 1 RF | 1 | 1 card (no máximo 2) |
| **E3** revisão | E1 | revisão altera D3; reaprovação + `generate_epic_cards_for_changes` | só cards novos ou complementares; nenhum título repetido |

Para cada épico, aprove com `approve_epic`, espere o status `executing` e confira com `list_epic_cards` / `get_card`:

- [ ] Toda descrição tem `## Objetivo`, `## Escopo`, `## Critérios de aceite` e `## Dependências` (SC-003).
- [ ] Todo card cita pelo menos um requisito ou decisão (SC-003).
- [ ] A união das refs cobre todos os RF/RNF/US do PRD e todas as decisões (SC-004).
- [ ] Nenhum card é só de testes ou só de preparação, e nenhum par descreve a mesma alteração (SC-005, revisão humana).
- [ ] Todo título citado em Dependências está numa posição anterior no Backlog (SC-006).

Os itens de seções, cobertura e ordem são mecânicos: dá para conferir lendo os cards. O item de sobreposição é de revisão humana.

## Resultados

**2026-11-02 (implementação):**

- §1: passa. Backend 787 testes, runner 206, MCP 188.
- §2 e §3: cobertos pelos testes automatizados. `test_projects.py` e `test_default_agents.py` cobrem o projeto novo. `test_migration_0018_data.py` cobre os projetos A, B e C, o fallback "(padrão)" e a idempotência. **Ainda falta** rodar contra um backend local com `alembic upgrade head` (T031).
- §4 e §5: **ainda faltam**. Precisam de um runner conectado e de um LLM real. Rodar com os épicos E1, E2 e E3 e aplicar a checklist (T031, T032).
