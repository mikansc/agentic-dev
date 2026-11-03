---

description: "Task list for feature 030 — agentes padrão de refinamento técnico e geração de cards"
---

# Tasks: Agentes padrão de refinamento técnico e geração de cards

**Input**: Design documents from `/specs/030-default-epic-agents/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R8), data-model.md, contracts/default-agents.md, contracts/agent-prompts.md, quickstart.md

**Tests**: Incluídos. O plano (Testing, research R8) e a constituição (V. Test-First) pedem testes pytest para a regra de seeding, a migração, o conteúdo dos prompts e a ordem dos cards. Os testes de cada história vêm antes da implementação e devem falhar primeiro.

**Organization**: Tarefas agrupadas por história de usuário (spec.md). US1 e US2 são P1, US3 é P2 e US4 é P3.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: história de usuário da tarefa (US1…US4)

## Path Conventions

Aplicação web existente: `backend/app/`, `backend/alembic/versions/`, `backend/tests/`, `runner/agentic_runner/`, `runner/tests/`. O frontend não muda.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: congelar os textos da versão anterior antes de qualquer reescrita, porque a migração `0018` compara contra eles (research R3).

- [X] T001 Criar `backend/alembic/versions/0018_default_epic_agents.py` com `revision = "0018"`, `down_revision = "0017"`, docstring explicando que a migração é só de dados (sem DDL, sem ADR) e `upgrade()`/`downgrade()` vazios (downgrade fica no-op). Copiar **literalmente**, de `backend/app/services/agent_presets.py` como está hoje (029), o `prompt` e a `description` de `TECHNICAL_ARCHITECT` e de `CARD_GENERATOR` para as constantes `LEGACY_TECHNICAL_PROMPT`, `LEGACY_TECHNICAL_DESCRIPTION`, `LEGACY_CARD_GENERATOR_PROMPT` e `LEGACY_CARD_GENERATOR_DESCRIPTION` dentro da migração (byte a byte; não importar de `agent_presets`, que será reescrito)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: a regra única de agente padrão por etapa (research R1, R2; data-model "Semear a etapa"), usada por US2 e pelas mudanças de primeiro uso.

**⚠️ CRITICAL**: US2 e US4 dependem desta fase; US1 e US3 (só prompts) podem começar em paralelo a ela.

- [X] T002 Tornar `backend/app/services/agent_presets.py` importável pela migração sem carregar o ORM: mover `from app.models import Agent` (e `agent_service`, se necessário) para dentro de `ensure_preset`, mantendo `TECHNICAL_ARCHITECT`, `CARD_GENERATOR` e `PR_WRITER` como constantes de módulo (mesmo cuidado que `discover_defaults.py` já tem para a `0010`); confirmar que `app.schemas.agents` não importa `app.models`
- [X] T003 Criar `backend/app/services/default_agents.py` (sem import de ORM no nível do módulo) com: `@dataclass(frozen=True) StageDefault(scope: PipelineScope, target: str, name: str, description: str, prompt: str, names: tuple[str, str], is_compatible: Callable[[bool, str | None], bool])`; as funções de compatibilidade `is_chat_compatible(can_write, command)` (= `not can_write and command is None`) e `is_card_generation_compatible(can_write, command)` (= `not can_write`); e `STAGE_DEFAULTS: dict[PipelineScope, StageDefault]` com as três instâncias da tabela do data-model — Discover a partir de `discover_defaults.DEFAULT_DISCOVER_AGENT`, técnico a partir de `agent_presets.TECHNICAL_ARCHITECT`, cards a partir de `agent_presets.CARD_GENERATOR`, nomes `(<nome>, "<nome> (padrão)")` e targets `DISCOVER_TARGET` / `TECHNICAL_TARGET` / `CARD_GENERATION_TARGET` de `app.models.enums`
- [X] T004 Em `backend/app/services/default_agents.py`, implementar `async def ensure_stage_default(session, project_id, scope) -> Agent | None` com a regra do data-model: se já existe `PipelineStep` de projeto (`board_id IS NULL`) nesse `scope`, retorna `None` sem tocar em nada; senão percorre `names` em ordem (cria o agente com `can_write=False`, `command=None`, sem skills e modelo padrão se o nome está livre; reaproveita se compatível; pula se incompatível); se nenhum nome serviu, retorna `None`; senão faz `flush` e cria `PipelineStep(scope, target, position=0, agent_id)` e faz `flush` (sem `commit`). Implementar também `async def ensure_default_agents(session, project)` que chama `ensure_stage_default` para `DISCOVER`, `TECHNICAL` e `CARD_GENERATION`
- [X] T005 Fazer `ensure_discover_defaults` em `backend/app/services/discover_defaults.py` delegar a `default_agents.ensure_stage_default(session, project.id, PipelineScope.DISCOVER)` (import local para evitar ciclo), mantendo exportados `DEFAULT_DISCOVER_AGENT`, `FALLBACK_DISCOVER_NAME`, `DISCOVER_AGENT_NAMES` e `is_discover_compatible` (usados pela `0010` e por testes existentes); rodar `cd backend && pytest tests/test_migration_0010_data.py tests/test_projects.py` para garantir que nada regrediu

**Checkpoint**: regra única pronta; o Discover continua se comportando igual.

---

## Phase 3: User Story 1 - Cards gerados como entregas separadas e executáveis (Priority: P1) 🎯 MVP

**Goal**: o "Gerador de cards" padrão quebra o épico em fatias verticais com Objetivo, Escopo, Critérios de aceite e Dependências, sem sobreposição, em ordem de execução, cobrindo todos os requisitos e decisões; o runner reforça a estrutura e a ordem; o backend preserva a ordem no Backlog.

**Independent Test**: `pytest tests/test_agent_presets.py -k card` e `runner: pytest tests/test_epic_jobs.py` passam; aprovar o épico de referência E1 (quickstart §5) gera cards que passam na checklist de SC-003 a SC-006.

### Tests for User Story 1 ⚠️

- [X] T006 [P] [US1] Em `backend/tests/test_agent_presets.py`, adicionar um teste parametrizado com as regras C1–C12 de `contracts/agent-prompts.md` que verifica que cada trecho-chave (`nunca altere arquivos`, `única execução`, `fatia vertical`, `só de testes`, `mesma área`, `## Critérios de aceite`, `decision_keys`, `ordem de execução`, `pelo menos um card`, `sem número mínimo`, `não repita`, ``envelope `cards` ``) está em `CARD_GENERATOR.prompt`, mais asserts de que `## Objetivo`, `## Escopo`, `## Dependências` e `Fora do escopo` também estão e de que `CARD_GENERATOR.can_write is False` e `command is None`
- [X] T007 [P] [US1] Em `backend/tests/test_epic_execution.py`, adicionar teste que aplica um envelope `cards` com 3 cards (títulos A, B, C, nessa ordem) num Backlog que já tem cards e verifica que os novos cards ficam no fim do Backlog com `position` estritamente crescente na ordem A, B, C (FR-015; comportamento já existente em `_create_cards`)
- [X] T008 [P] [US1] Em `runner/tests/test_epic_jobs.py`, adicionar teste de que `build_card_generation_prompt` contém `## Objetivo, ## Escopo, ## Critérios de aceite e ## Dependências` no exemplo do envelope e a regra `devolva os cards na ordem de execução`, e de que as chaves do envelope (`type`, `cards`, `title`, `description`, `requirement_refs`, `decision_keys`) continuam as mesmas

### Implementation for User Story 1

- [X] T009 [US1] Reescrever `CARD_GENERATOR.prompt` em `backend/app/services/agent_presets.py`, em português, com seções fixas cobrindo as regras C1–C12 e as oito regras de research R5: papel somente leitura ("nunca altere arquivos"); unidade do card = fatia vertical com código, testes e documentação do próprio comportamento, concluída numa única execução de um agente numa coluna do Kanban e revisável num PR; proibição de cards só de testes, só de preparação, só de refatoração sem comportamento ou só de documentação quando o trabalho pertence a outro card; sem sobreposição (alterações na mesma área no mesmo card ou com dependência declarada, para evitar conflito de merge na feature branch); estrutura da descrição em Markdown com `## Objetivo`, `## Escopo` (com "Fora do escopo"), `## Critérios de aceite` (lista verificável `- [ ]`) e `## Dependências` (títulos exatos de cards do épico ou "Nenhuma"), incluindo o exemplo de `contracts/agent-prompts.md`; citar requisitos e decisões na descrição e em `requirement_refs` / `decision_keys`; cards em ordem de execução; conferir antes de responder que todo RF/RNF/US e toda decisão está em pelo menos um card; sem número mínimo, agrupando trabalhos pequenos e relacionados (dizendo o que agrupou), referência de até ~12 cards; no escopo `changed`, não repita os cards existentes e gere só novos ou complementares citando em Dependências o card existente complementado; responder só com o envelope `cards` pedido na mensagem. Atualizar `CARD_GENERATOR.description` para refletir o novo papel. Manter `can_write=False` e sem `command`
- [X] T010 [US1] Em `runner/agentic_runner/executor.py`, trocar a `description` do exemplo em `CARDS_ENVELOPE` para `"Markdown com ## Objetivo, ## Escopo, ## Critérios de aceite e ## Dependências"` e acrescentar às "Regras" de `build_card_generation_prompt` a frase `devolva os cards na ordem de execução` (sem mudar chaves do envelope nem a regra "ao menos 1 card")
- [X] T011 [US1] Rodar `cd backend && pytest tests/test_agent_presets.py tests/test_epic_execution.py` e `cd runner && pytest tests/test_epic_jobs.py`; corrigir até passar

**Checkpoint**: o gerador padrão (novo ou recém-criado no primeiro uso) produz cards com a estrutura nova.

---

## Phase 4: User Story 2 - Agentes do épico presentes desde a criação do projeto (Priority: P1)

**Goal**: todo projeto nasce com Discover, "Arquiteto técnico" e "Gerador de cards" ligados às suas etapas; o primeiro uso de uma etapa vazia usa a mesma regra (com fallback "(padrão)"); a `0018` semeia projetos existentes sem tocar na configuração do usuário.

**Independent Test**: `pytest tests/test_default_agents.py tests/test_projects.py tests/test_epic_technical.py tests/test_migration_0018_data.py -k seed`; quickstart §2 e §3 (projetos A e B).

### Tests for User Story 2 ⚠️

- [X] T012 [P] [US2] Criar `backend/tests/test_default_agents.py` cobrindo `ensure_stage_default` / `ensure_default_agents` (research R8): projeto sem agentes recebe os três agentes e os três passos (`position=0`, `board_id` nulo); "Arquiteto técnico" compatível existente é reaproveitado; "Arquiteto técnico" com `can_write=True` ou com `command` gera "Arquiteto técnico (padrão)" e o original fica intacto; "Gerador de cards" com `command` próprio e sem escrita é reaproveitado; "Gerador de cards" com escrita gera "Gerador de cards (padrão)"; os dois nomes existentes e incompatíveis → retorna `None` sem passo; etapa já com passo não é tocada; chamada repetida é idempotente
- [X] T013 [P] [US2] Em `backend/tests/test_projects.py`, adicionar teste de que após `POST /api/v1/projects` o `GET /api/v1/projects/{id}/agents` lista Discover, Arquiteto técnico e Gerador de cards (`can_write=false`, `command=null`, descrição e prompt não vazios) e `GET /api/v1/projects/{id}/pipeline` tem um passo em `discover`, `technical` e `card_generation` com esses agentes (contracts/default-agents.md)
- [X] T014 [P] [US2] Em `backend/tests/test_epic_technical.py`, ajustar o teste que hoje espera `409 discover_agent_missing` com "Arquiteto técnico" incompatível: agora o início do refinamento cria e liga "Arquiteto técnico (padrão)"; adicionar teste em que "Arquiteto técnico" e "Arquiteto técnico (padrão)" existem incompatíveis e a etapa vazia → 409 `discover_agent_missing` com mensagem da etapa técnica; e teste de que, com a etapa esvaziada, o primeiro uso religa o padrão
- [X] T015 [P] [US2] Em `backend/tests/test_epic_execution.py`, adicionar teste de que `card_generation_step` com etapa vazia e um "Gerador de cards" com `can_write=True` cria e liga "Gerador de cards (padrão)"
- [X] T016 [P] [US2] Criar `backend/tests/test_migration_0018_data.py` no padrão de `backend/tests/test_migration_0010_data.py` (migra até `0017`, insere dados via SQL, aplica `0018`): projeto sem passos `technical`/`card_generation` recebe os dois passos com os agentes padrão; projeto com passo técnico ligado a agente do usuário fica igual; projeto com "Gerador de cards" de escrita recebe "Gerador de cards (padrão)"; rodar a `0018` duas vezes (downgrade no-op + upgrade) não duplica passos nem agentes

### Implementation for User Story 2

- [X] T017 [US2] Em `backend/app/services/projects.py`, trocar a chamada `ensure_discover_defaults(session, project)` em `create_project` por `default_agents.ensure_default_agents(session, project)` (mesmo ponto, antes do commit existente)
- [X] T018 [US2] Em `backend/app/services/epic_technical.py`, reescrever `ensure_technical_step` para chamar `default_agents.ensure_stage_default(session, project_id, PipelineScope.TECHNICAL)`; se retornar `None` e não houver passo, lançar `DiscoverAgentMissingError("Nenhum agente compatível para o refinamento técnico: renomeie ou ajuste o agente \"Arquiteto técnico\"")`; senão `commit` e devolver o passo via `project_service.get_steps`. Remover o uso de `agent_presets.ensure_preset` e de `is_discover_compatible` desse caminho
- [X] T019 [US2] Em `backend/app/services/epic_execution.py`, reescrever `card_generation_step` da mesma forma com `PipelineScope.CARD_GENERATION`, lançando `DiscoverAgentMissingError` com mensagem da etapa de geração de cards quando nenhum nome servir; garantir que o chamador já trata esse erro (aprovação/geração de cards) ou propagar como a falha atual de preparação
- [X] T020 [US2] Implementar a parte de seeding de `upgrade()` em `backend/alembic/versions/0018_default_epic_agents.py`, replicando em SQL a regra de `ensure_stage_default` como a `0010` faz para o Discover, para `technical` e `card_generation`: para cada projeto sem `pipeline_steps` naquele `scope` com `board_id IS NULL`, escolher o primeiro nome livre ou compatível de `(<nome>, "<nome> (padrão)")` (compatível: técnico = `can_write = false AND command IS NULL`; cards = `can_write = false`), inserir em bulk os agentes que faltam com nome, descrição e prompt **novos** importados de `app.services.agent_presets` e os `pipeline_steps` (`position = 0`); pular o projeto quando nenhum nome servir
- [X] T021 [US2] Rodar `cd backend && pytest tests/test_default_agents.py tests/test_projects.py tests/test_epic_technical.py tests/test_epic_execution.py tests/test_migration_0018_data.py tests/test_migrations.py`; corrigir até passar

**Checkpoint**: projetos novos e existentes têm as três etapas configuradas; configuração do usuário intacta.

---

## Phase 5: User Story 3 - Refinamento técnico conduzido com método (Priority: P2)

**Goal**: o "Arquiteto técnico" padrão abre resumindo as áreas do código afetadas, só pergunta o que é decisão do usuário (2 a 4 opções), fecha com decisões ligadas a requisitos com trade-offs, impactos e ADR, lista requisitos não cobertos e respeita o escopo da revisão.

**Independent Test**: `pytest tests/test_agent_presets.py -k technical`; quickstart §4 com o PRD de E1.

### Tests for User Story 3 ⚠️

- [X] T022 [P] [US3] Em `backend/tests/test_agent_presets.py`, adicionar teste parametrizado com as regras T1–T9 de `contracts/agent-prompts.md` verificando em `TECHNICAL_ARCHITECT.prompt` os trechos `nunca altere arquivos`, `primeira resposta`, `decisão dele`, `2 a 4 opções`, `tradeoffs`, `## Contexto`, `não cobertos`, `fora do escopo` e `"type": "questions"`, mais `"recommended": true`, `requirement_refs`, `cross_cutting` e `impacts`; e asserts de `can_write is False` e `command is None`

### Implementation for User Story 3

- [X] T023 [US3] Reescrever `TECHNICAL_ARCHITECT.prompt` em `backend/app/services/agent_presets.py`, em português, com as seções de research R4: Papel (arquiteto técnico, somente leitura, "nunca altere arquivos"); Primeira resposta (ler o PRD e o repositório antes de perguntar; a primeira resposta é um envelope `text` que resume as áreas do código afetadas — módulos, contratos, dados e testes); Como conduzir (o que o código responde não vira pergunta; ao usuário só vai o que é decisão dele, sempre como envelope `questions` com 2 a 4 opções, a recomendada com `"recommended": true` e as implicações na `description`; uma pergunta por ponto de decisão); Decisões no fechamento (cada decisão com `requirement_refs` ou `cross_cutting`, `tradeoffs` com as alternativas rejeitadas e o que se perde, `impacts` com caminhos do código; ADR em Markdown com `## Contexto`, `## Decisão`, `## Consequências`, `## Alternativas` quando muda arquitetura, contrato, schema ou dependência); Cobertura (o `summary` lista os requisitos do PRD não cobertos por nenhuma decisão e diz se é um buraco ou se não precisa de decisão técnica); Revisão (altera só as decisões do `review_scope` e sinaliza no texto qualquer mudança fora do escopo, entregando-a como versão nova da decisão afetada); Formato da resposta (os envelopes `text` / `questions` / `decisions` da 029, reaproveitando o exemplo de `questions` do Discover e `TECH_DECISIONS_FORMAT`). Atualizar `TECHNICAL_ARCHITECT.description`. Não alterar `TECH_CLOSE_INSTRUCTION`
- [X] T024 [US3] Rodar `cd backend && pytest tests/test_agent_presets.py tests/test_epic_technical.py`; corrigir até passar

**Checkpoint**: o refinamento técnico padrão segue o método.

---

## Phase 6: User Story 4 - Atualização das instruções padrão sem perder personalizações (Priority: P3)

**Goal**: agentes "Arquiteto técnico"/"Gerador de cards" (e variantes "(padrão)") com o prompt idêntico ao da 029 recebem o prompt novo; editados ficam como estão.

**Independent Test**: `pytest tests/test_migration_0018_data.py -k prompt`; quickstart §3 (projeto C).

**Depends on**: T001 (constantes legadas), T009 e T023 (prompts novos), T020 (arquivo da migração).

### Tests for User Story 4 ⚠️

- [X] T025 [US4] Em `backend/tests/test_migration_0018_data.py`, adicionar testes: "Gerador de cards" com prompt igual a `LEGACY_CARD_GENERATOR_PROMPT` passa a ter `agent_presets.CARD_GENERATOR.prompt`, `version + 1` e `updated_at` atualizado; idem "Arquiteto técnico (padrão)" com `LEGACY_TECHNICAL_PROMPT`; agente com prompt editado (texto legado + uma linha) não muda (prompt e `version`); `description` só é trocada quando igual à legada; agente com outro nome e prompt legado não é tocado; segunda execução não sobe `version` de novo

### Implementation for User Story 4

- [X] T026 [US4] Em `backend/alembic/versions/0018_default_epic_agents.py`, acrescentar ao `upgrade()` (antes do seeding, para que agentes reaproveitados também recebam o texto novo) os `UPDATE agents SET prompt = :new, version = version + 1, updated_at = now() WHERE name IN (<nome>, '<nome> (padrão)') AND prompt = :legacy` para técnico e cards, e `UPDATE agents SET description = :new_description WHERE name IN (...) AND description = :legacy_description`, usando as constantes `LEGACY_*` de T001 e os textos novos de `app.services.agent_presets`
- [X] T027 [US4] Rodar `cd backend && pytest tests/test_migration_0018_data.py tests/test_migrations.py`; corrigir até passar

**Checkpoint**: projetos que já usavam épicos recebem as instruções novas sem perder personalizações.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: regressão completa, lint e validação com os épicos de referência.

- [X] T028 [P] Atualizar docstrings: `backend/app/services/agent_presets.py` (TECHNICAL_ARCHITECT e CARD_GENERATOR agora são agentes padrão de etapa, semeados por `default_agents`) e `backend/app/services/discover_defaults.py` (delegação a `default_agents`)
- [X] T029 [P] Rodar lint/format do backend e do runner conforme a configuração do repositório (ex.: `ruff check` e `ruff format --check` em `backend/` e `runner/`) e corrigir
- [X] T030 Rodar a suíte completa `cd backend && pytest` e `cd runner && pytest`; corrigir regressões
- [ ] T031 Executar quickstart §2 a §4 (projeto novo, projetos A/B/C da migração, refinamento técnico com E1) contra um backend local com `alembic upgrade head` e anotar o resultado em `specs/030-default-epic-agents/quickstart.md` (seção "Resultados")
- [ ] T032 Executar quickstart §5 com os épicos de referência E1, E2 e E3 num projeto de teste com runner conectado, aplicar a checklist (SC-003 a SC-006) a cada um e registrar o resultado em `specs/030-default-epic-agents/quickstart.md`; se algum item falhar, ajustar `CARD_GENERATOR.prompt` em `backend/app/services/agent_presets.py` mantendo os trechos-chave testados

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: T001 primeiro — congela os textos legados antes de qualquer reescrita de prompt.
- **Foundational (Phase 2)**: depende de T001; bloqueia US2 e US4.
- **US1 (Phase 3)** e **US3 (Phase 5)**: dependem só de T001 (os prompts legados já estão congelados); podem rodar em paralelo à Fase 2. T009 e T023 editam o mesmo arquivo (`agent_presets.py`), então não rodam ao mesmo tempo que T002.
- **US2 (Phase 4)**: depende da Fase 2.
- **US4 (Phase 6)**: depende de T001, T009, T020 e T023.
- **Polish (Phase 7)**: depende de todas as histórias.

### User Story Dependencies

- **US1 (P1)**: independente das demais (prompt + runner + teste de ordem). O efeito em projetos novos aparece quando US2 também estiver pronta.
- **US2 (P1)**: depende da Fase 2; independente de US1/US3 (semeia com o prompt que estiver em `agent_presets` no momento).
- **US3 (P2)**: independente.
- **US4 (P3)**: depende de US1, US2 (arquivo da migração) e US3.

### Within Each User Story

- Testes primeiro, falhando; depois a implementação; por fim a tarefa de rodar a suíte da história.

### Parallel Opportunities

- T006, T007 e T008 (arquivos diferentes) em paralelo.
- T012–T016 (cinco arquivos de teste diferentes) em paralelo.
- US1 (T006–T011) e US3 (T022–T024) em paralelo com a Fase 2, exceto pelas edições de `agent_presets.py` (T002, T009, T023), que devem ser sequenciais.
- T028 e T029 em paralelo.

---

## Parallel Example: User Story 2

```bash
Task: "Criar backend/tests/test_default_agents.py (T012)"
Task: "Teste de criação de projeto em backend/tests/test_projects.py (T013)"
Task: "Ajustar backend/tests/test_epic_technical.py para o fallback '(padrão)' (T014)"
Task: "Teste do fallback em backend/tests/test_epic_execution.py (T015)"
Task: "Criar backend/tests/test_migration_0018_data.py — seeding (T016)"
```

## Parallel Example: User Story 1

```bash
Task: "Regras C1–C12 em backend/tests/test_agent_presets.py (T006)"
Task: "Ordem no Backlog em backend/tests/test_epic_execution.py (T007)"
Task: "Prompt montado em runner/tests/test_epic_jobs.py (T008)"
```

---

## Implementation Strategy

### MVP First

1. T001 (congelar textos legados).
2. Fase 2 (regra única).
3. US1 + US2 (ambas P1): o gerador de cards padrão com as instruções novas e presente em todo projeto.
4. **STOP and VALIDATE**: quickstart §2 e épico de referência E1.

### Incremental Delivery

1. Setup + Foundational → regra única, Discover sem regressão.
2. US1 → cards com estrutura nova (vale para projetos que acionarem a etapa).
3. US2 → agentes presentes desde a criação e em projetos existentes.
4. US3 → método no refinamento técnico.
5. US4 → instruções novas para quem já usava os agentes antigos sem editar.
6. Polish → épicos de referência E1–E3.

---

## Notes

- Não há mudança de schema, endpoint, protocolo nem frontend; não é preciso ADR.
- Os testes de prompt conferem trechos-chave, não o texto inteiro: ao ajustar os prompts, mantenha os trechos da tabela de `contracts/agent-prompts.md`.
- As constantes `LEGACY_*` da `0018` nunca devem ser editadas depois de criadas.
- Commit após cada tarefa ou grupo lógico.
