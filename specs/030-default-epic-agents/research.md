# Research: Agentes padrão de refinamento técnico e geração de cards

**Feature**: 030-default-epic-agents | **Date**: 2026-11-02

O que existe hoje (lido no código):

- `backend/app/services/discover_defaults.py`: `ensure_discover_defaults` cria e liga o Discover na criação do projeto (`projects.create_project`). A regra de nome alternativo "Discover (padrão)" vem da feature 019 (R10), e a migração `0010` repete a mesma regra em SQL para os projetos existentes.
- `backend/app/services/agent_presets.py`: `TECHNICAL_ARCHITECT` e `CARD_GENERATOR` são `AgentCreate` criados por `ensure_preset` (busca só pelo nome) no primeiro uso da etapa:
  - `epic_technical.ensure_technical_step` cria o agente e, se o "Arquiteto técnico" existente for incompatível, falha com `DiscoverAgentMissingError`;
  - `epic_execution.card_generation_step` cria o agente sem checar compatibilidade.
- `epic_execution._create_cards` já cria os cards no fim do Backlog na ordem do envelope (`position + i`).
- O runner (`runner/agentic_runner/executor.py`, `build_card_generation_prompt`) junta o prompt do agente com o contexto: PRD, decisões, cards existentes no escopo `changed` e o formato do envelope `cards`.
- `pipeline_steps.agent_id` usa `ondelete=RESTRICT`. Um agente ligado a uma etapa não pode ser excluído, então uma etapa só fica sem agente se o usuário esvaziar o pipeline.
- O frontend já mostra e edita as etapas `technical` e `card_generation` (`PipelineSettings.tsx`), então não precisa mudar nada lá.

## R1 — Uma regra só para os agentes padrão das três etapas

**Decision**: generalizar `ensure_discover_defaults` para uma tabela de **padrões por etapa** (`StageDefault`) com:

- etapa (`scope`/`target`);
- definição do agente;
- lista de nomes aceitos (`<nome>`, `<nome> (padrão)`);
- função de compatibilidade.

Uma função `ensure_stage_default(session, project, stage)` aplica a regra da R10 da feature 019 a uma etapa. `ensure_default_agents(session, project)` aplica a regra às três etapas e passa a ser chamada em `create_project`. As funções `ensure_technical_step` e `card_generation_step` passam a chamar `ensure_stage_default` em vez de `ensure_preset`, e com isso o caminho de primeiro uso segue a mesma regra, inclusive o nome alternativo.

**Rationale**: FR-001 e FR-003 pedem para as etapas do épico exatamente o comportamento que o Discover já tem. Uma regra única evita três implementações divergentes. Também corrige o caso de hoje em que um "Arquiteto técnico" incompatível bloqueia o refinamento em vez de criar "Arquiteto técnico (padrão)".

**Alternatives considered**:

- Chamar `ensure_technical_step` e `card_generation_step` dentro de `create_project`. Rejeitada: as duas fazem `commit` e não tratam o nome alternativo.
- Um catálogo global de agentes com referência por projeto. Rejeitada: fora do modelo atual (os agentes pertencem ao projeto) e fora do escopo da spec.

## R2 — Compatibilidade por etapa

**Decision**:

| Etapa | Compatível quando |
|---|---|
| Discover | `can_write = false` e `command = null` (sem mudança) |
| Refinamento técnico | `can_write = false` e `command = null`: a conversa é retomada com `--resume`, igual ao Discover (`CHAT_SCOPES`) |
| Geração de cards | `can_write = false`: o job lê o repositório e não escreve (FR-004); um comando próprio continua permitido, como hoje |

**Rationale**: a regra segue o que `projects._validate_single_agent` já exige na edição do pipeline, com uma exceção: na geração de cards, só a regra de leitura é nova. A spec pede agentes padrão somente leitura, e um "Gerador de cards" do usuário com escrita não deve ser reaproveitado como padrão.

**Alternatives considered**: nenhuma checagem na geração de cards, como hoje. Rejeitada porque contradiz FR-003 ("compatível com a etapa").

## R3 — Projetos existentes: migração de dados `0018`

**Decision**: a migração `0018_default_epic_agents` não altera o schema e faz duas coisas:

1. **Semeia** as etapas `technical` e `card_generation` de cada projeto que ainda não tem passo nelas, com a mesma regra da R1 escrita em SQL. É o padrão da `0010`.
2. **Atualiza as instruções**: troca o `prompt` dos agentes chamados "Arquiteto técnico" e "Gerador de cards" (e das variantes "(padrão)") cujo prompt é **exatamente igual** ao da versão anterior. O `version` sobe em 1 e o `updated_at` é atualizado.

As definições novas vêm de `app.services.agent_presets`, como a `0010` faz com `discover_defaults`. Os prompts antigos ficam **congelados como constantes na própria migração**, porque são eles que servem de referência para a comparação.

**Rationale**: FR-002 e FR-005 valem para todos os projetos de uma vez, sem depender de uma ação do usuário. A igualdade exata do texto é o único sinal disponível de "não editado": o agente não guarda origem e `version` sobe por outros motivos. Um agente editado e depois revertido ao texto original também recebe a atualização, o que é aceitável porque o conteúdo era o padrão.

**Alternatives considered**:

- Coluna nova `agents.preset_key` + `preset_version`. Rejeitada: muda o schema (pede ADR) só para um caso que a comparação de texto já resolve.
- Atualizar na inicialização do backend (startup hook). Rejeitada: roda a cada deploy, e a migração é o lugar que o projeto já usa para dados (0010, 0016).
- `downgrade` que restaura os prompts antigos. Rejeitada: a `0018` é idempotente e o `downgrade` é no-op, como o seeding da `0010`.

## R4 — Instruções do agente de refinamento técnico

**Decision**: reescrever `TECHNICAL_ARCHITECT.prompt` em seções fixas. A cobertura exigida está em [contracts/agent-prompts.md](contracts/agent-prompts.md).

- **Papel**: arquiteto técnico, somente leitura.
- **Primeira resposta**: ler o PRD e as áreas do repositório afetadas e abrir com um envelope `text` que resume onde o código muda (módulos, contratos, dados e testes), antes de qualquer pergunta (FR-006).
- **Como conduzir**:
  - o que o código responde não vira pergunta;
  - decisão do usuário vai sempre como `questions`, com 2 a 4 opções, a recomendada marcada e as implicações (FR-007);
  - uma pergunta por ponto de decisão.
- **Decisões no fechamento**:
  - cada uma tem `requirement_refs` ou `cross_cutting`, `tradeoffs` com as alternativas rejeitadas e `impacts` com caminhos de código (FR-008);
  - leva ADR quando muda arquitetura, contrato, schema ou dependência; decisões menores podem ir sem ADR;
  - a ADR segue o formato Contexto, Decisão, Consequências e Alternativas.
- **Cobertura**: o `summary` lista os requisitos do PRD que nenhuma decisão cobre e diz se isso é um buraco ou se o requisito não exige decisão técnica (FR-009).
- **Revisão**: alterar só as decisões do `review_scope`; mudança fora do escopo é sinalizada no texto e entregue como versão nova da decisão afetada (FR-010).
- **Formato da resposta**: o bloco atual (`text` / `questions` / `decisions`), sem mudança de contrato.

**Rationale**: o envelope `decisions` já tem `tradeoffs`, `impacts` e `adr`. A melhoria fica no método e na exigência de preencher esses campos. A spec mantém os contratos, e `TECH_CLOSE_INSTRUCTION` continua como está.

**Alternatives considered**: colocar as regras em `TECH_CLOSE_INSTRUCTION` (mensagem do backend). Rejeitada: a regra valeria também para agentes personalizados pelo usuário e só no fechamento, e a spec pede que o método esteja nas instruções do agente.

## R5 — Instruções do agente de geração de cards

**Decision**: reescrever `CARD_GENERATOR.prompt` com as regras de quebra listadas em [contracts/agent-prompts.md](contracts/agent-prompts.md):

1. **Unidade do card**: uma fatia vertical, um comportamento completo com código, testes e documentação que ele próprio exige. O card cabe numa única execução de um agente numa coluna do Kanban e pode ser revisado num PR (FR-011, FR-013, FR-017).
2. **Proibições**: nada de cards só de testes, só de preparação, só de refatoração sem comportamento ou só de documentação, quando esse trabalho pertence a outro card (FR-013).
3. **Sem sobreposição**: cada alteração aparece em um único card. Duas decisões que mexem na mesma área ficam no mesmo card ou têm a dependência declarada, para evitar conflito de merge na feature branch (FR-014).
4. **Descrição em Markdown** com `## Objetivo`, `## Escopo` (com "Fora do escopo"), `## Critérios de aceite` (lista verificável) e `## Dependências` (títulos exatos de outros cards do épico, ou "Nenhuma"). A descrição cita os requisitos e decisões, que também vão em `requirement_refs` e `decision_keys` (FR-012, FR-016).
5. **Ordem**: a lista sai em ordem de execução, e todo card vem depois daqueles de que depende (FR-015).
6. **Cobertura**: todo `RF`/`RNF`/`US` do PRD e toda decisão aparecem em pelo menos um card. Antes de responder, o agente confere a cobertura (FR-016).
7. **Tamanho**: sem mínimo. Épicos pequenos podem ter 1 card. Trabalhos pequenos e relacionados são agrupados, e o card diz o que agrupou; a referência é até ~12 cards por épico (FR-017).
8. **Escopo `changed`**: não repetir os cards listados como existentes. Gerar só cards novos ou complementares, citando na seção Dependências o card existente que complementam (FR-018).

**Rationale**: as oito regras correspondem uma a uma aos FR-011 a FR-018, e cada uma pode ser conferida nos épicos de referência (R7).

**Alternatives considered**: validar no backend a presença das quatro seções (rejeitar o envelope). Rejeitada: muda o contrato e faria falhar agentes personalizados. A validação fica na avaliação dos épicos de referência.

## R6 — Reforço no prompt montado pelo runner

**Decision**: em `runner/agentic_runner/executor.py`, ajustar só os textos que acompanham o envelope `cards`. O formato do envelope não muda:

- a `description` do exemplo do `CARDS_ENVELOPE` passa a dizer "Markdown com ## Objetivo, ## Escopo, ## Critérios de aceite e ## Dependências";
- as "Regras" ganham "devolva os cards na ordem de execução".

**Rationale**: o exemplo do envelope é o texto mais próximo da resposta, e hoje sugere "o que fazer e os critérios de aceite", o que contradiz a estrutura nova. A ordem é a única regra que o sistema depende de vir na resposta (FR-015).

**Alternatives considered**: não mexer no runner. Rejeitada: o exemplo atual induz descrições sem as seções.

## R7 — Épicos de referência (SC-003 a SC-006)

**Decision**: três épicos de referência descritos em [quickstart.md](quickstart.md), rodados num projeto de teste com o agente padrão:

- **E1 (médio)**: PRD com 6 RF, 1 RNF e 2 US, e 4 decisões. Duas decisões mexem no mesmo módulo e uma é transversal.
- **E2 (pequeno)**: PRD com 1 RF e 1 decisão. Espera-se 1 card, ou 2 no máximo.
- **E3 (revisão)**: E1 depois de uma rodada de revisão que altera 1 decisão e geração com `changed`. Espera-se nenhum card repetido.

A avaliação usa uma checklist por card: quatro seções, referências presentes, nenhum card só de testes ou só de preparação, dependências antes na ordem, e cobertura de requisitos e decisões. A cobertura e as seções são conferidas por um script de leitura (`list_epic_cards` / `get_card`). Sobreposição e cards "só de preparação" ficam para revisão humana, como a SC-005 prevê.

**Rationale**: as SCs são sobre o comportamento de um LLM. Testes unitários garantem que as instruções contêm as regras, e os épicos de referência medem o resultado.

**Alternatives considered**: um teste automatizado com um LLM real no CI. Rejeitada: é não determinístico, custa tokens e o runner não roda no CI.

## R8 — Testes automatizados

**Decision** (pytest):

- `tests/test_default_agents.py`:
  - um projeto novo recebe os três passos e os três agentes;
  - um agente compatível com o mesmo nome é reaproveitado;
  - um incompatível gera o "(padrão)";
  - uma etapa já configurada não é tocada;
  - o primeiro uso de uma etapa vazia religa o padrão.
- `tests/test_agent_presets.py`: um teste por regra de [contracts/agent-prompts.md](contracts/agent-prompts.md), que procura no prompt o trecho-chave de cada uma.
- `tests/test_migration_0018_data.py`, com projetos semeados antes da `0018`:
  - sem passos;
  - com passo do usuário;
  - com "Gerador de cards" de escrita;
  - com prompts antigos idênticos e com prompts editados.
- `tests/test_epic_execution.py`: a ordem do envelope é preservada no Backlog (FR-015). O comportamento já existe e ganha um teste.
- `runner/tests`: `build_card_generation_prompt` traz a estrutura das seções e a regra de ordem.

`tests/test_epic_technical.py` muda num ponto: um "Arquiteto técnico" incompatível agora gera "Arquiteto técnico (padrão)" em vez de `DiscoverAgentMissingError`.
