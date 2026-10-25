# Research: Fases de Entrega Editáveis

**Feature**: [spec.md](spec.md) | **Date**: 2026-10-25

As duas decisões de produto em aberto foram fechadas na especificação (sessão 2026-10-25), e não restou nenhum `NEEDS CLARIFICATION` no Technical Context. As decisões abaixo são de desenho, tomadas a partir do código atual:

- `backend/app/models/enums.py` (`DeliveryPhase`, `REFINEMENT_PHASES`);
- `services/deliveries.py`, `projects.py`, `delivery_archive.py`, `delivery_report.py`, `orchestrator.py` e `agents.py`;
- `schemas/stage_config.py`, `delivery_report.py` e `ws_messages.py`;
- no runner, `agentic_runner/executor.py`;
- no frontend, `types/api.ts` (`DELIVERY_PHASES`, `PHASE_LABELS`) e os componentes de `components/delivery/` e `components/settings/PipelineSettings.tsx`.

Hoje `DeliveryPhase` é um `StrEnum` de 5 valores, referenciado em cerca de 70 pontos do backend. As colunas que guardam fase (`deliveries.phase`, `delivery_stage_data.phase`, `delivery_archive_events.phase`, `pipeline_steps.target` e `agent_runs.target`) já são `VARCHAR`, porque `str_enum` usa `native_enum=False`. Isso torna a migração barata.

---

## R1. Como representar fases configuráveis

**Decision**: Uma tabela nova, `delivery_phases`, com uma linha por fase de cada projeto: `project_id`, `key`, `name` e `position`.

- **`key`** é um identificador imutável, gerado na criação da fase. As colunas que já existem continuam guardando esse `key`.
- **Fases padrão**: os keys são os valores atuais do enum (`discovery`, `technical_studies`, `technical_decisions`, `task_breakdown`, `execution`). Assim, nenhum dado existente precisa ser reescrito.
- **Fases novas**: o key segue o formato `p_<8 hex>`.
- **Renomear** muda só `name`. Pipelines, etapas e execuções continuam apontando para o mesmo `key` (FR-008).

**Rationale**:
- Usar um key estável, separado do nome, evita reescrever `pipeline_steps`, `agent_runs` e `delivery_stage_data` a cada renomeação.
- Reaproveitar os valores do enum como keys deixa a migração apenas aditiva.
- O runner já compara `job["phase"] == "task_breakdown"`, e o key dessa fase nunca muda.

**Alternatives considered**:
- Referenciar fases por FK (`phase_id` UUID) em todas as tabelas. É mais "correto", mas exige reescrever 5 colunas e quebra o histórico de fases removidas, já que a FK teria de ser anulada ou bloquear a remoção.
- Usar o nome como identificador. Uma renomeação teria de propagar para todo o histórico.
- Guardar as fases em uma coluna JSON em `projects`. Isso dificulta a unicidade e as consultas, e não tem vantagem sobre uma tabela pequena.

---

## R2. Fases com papel especial

**Decision**: As fases especiais são identificadas pelo key, sem coluna `kind`.

- Constantes `TASK_BREAKDOWN = "task_breakdown"` e `EXECUTION = "execution"` substituem o enum.
- **Remoção**: o serviço recusa qualquer configuração sem esses dois keys.
- **Posição**: o serviço exige que eles sejam, nessa ordem, as duas últimas posições (FR-010a).
- **Execução**: continua sem etapa de artefato (`delivery_stage_data`) e sem pipeline de fase. Seu "pipeline" são as colunas do Kanban, como hoje.

`DeliveryPhase.next()` e `REFINEMENT_PHASES` saem do código. A ordem passa a vir de `delivery_phases.position`, e "refinamento" é qualquer fase diferente de `execution`.

**Rationale**: Os keys especiais são fixos por definição (Q1 da especificação). Uma coluna `kind` duplicaria a mesma informação.

**Alternatives considered**: Uma coluna `kind` (`refinement` / `task_breakdown` / `execution`). Ela seria útil se as fases especiais pudessem ser recriadas com outro key, o que a especificação não permite.

---

## R3. Contrato de edição: substituir a lista inteira

**Decision**: `PUT /projects/{id}/phases` recebe a lista ordenada completa, `[{key?, name}]`.

- **Item com `key`**: fase existente, possivelmente renomeada.
- **Item sem `key`**: fase nova.
- **Key existente ausente da lista**: fase removida.
- **Atomicidade**: o servidor valida tudo e aplica em uma transação (FR-007).

**Validações**:
- de 2 a 12 itens (FR-006): só as duas fases fixas são obrigatórias (edge case "Remover todas as fases de refinamento livres");
- nomes com `strip()`, entre 1 e 60 caracteres, únicos por `casefold()`;
- `task_breakdown` e `execution` presentes e nas duas últimas posições;
- keys desconhecidos rejeitados;
- **as fases existentes mantêm a ordem relativa entre si**, porque reordenar está fora do escopo e só fases novas podem ser inseridas entre elas.

**Concorrência entre editores**: `projects.phases_version` é um inteiro incrementado a cada salvamento.
- O PUT exige `version`. Se a versão não bater, a resposta é `409 phases_changed`.
- O evento WS `PHASES_UPDATED` avisa quem está com a aba aberta (edge case "Outro usuário com a aba aberta").

**Rationale**:
- A interface edita um rascunho e salva de uma vez, e o contrato espelha isso.
- Rotas separadas por fase (POST/PATCH/DELETE) tornariam o "tudo ou nada" de FR-007 responsabilidade do cliente.
- O controle por versão é barato e dá a mensagem certa a quem ficou com o rascunho desatualizado.

**Alternatives considered**:
- Rotas por fase: não atendem FR-007 sem um mecanismo de transação no cliente.
- `If-Match`/ETag: equivalente, mas destoa do resto da API, que usa corpo JSON.

---

## R4. Bloqueio por entregas ativas e corrida com criação de entrega

**Decision**: O PUT de fases e o `create_delivery` passam a bloquear a linha do projeto (`SELECT … FROM projects WHERE id = :id FOR UPDATE`) antes de tudo.

- Com a linha bloqueada, o PUT conta as entregas `archived_at IS NULL`. Se houver alguma, responde `409 phases_locked` com `active_deliveries: N` (FR-012/014).
- A criação de entrega lê as fases do projeto com o mesmo lock, para escolher a primeira fase.
- Assim, as duas operações se serializam: uma entrega nunca nasce em uma sequência meio editada (US2, cenários 4 e 5).

`GET /projects/{id}/phases` devolve `editable` e `active_deliveries` para a interface desabilitar os controles (FR-013). O valor é só informativo. Quem decide é o PUT.

O desarquivamento deixa de existir (R7), então uma entrega arquivada nunca volta a ser ativa. Por isso, "nenhuma entrega ativa" é uma condição estável enquanto ninguém criar entregas novas.

Configurar agentes (`PUT /pipeline`) **não** passa por esse bloqueio (FR-011).

**Rationale**: É um lock de linha curto, no PostgreSQL, e não precisa de tabela de lock nem de lock consultivo. No SQLite dos testes, `FOR UPDATE` é ignorado, mas a escrita já é serializada.

**Alternatives considered**:
- Checar e escrever sem lock: deixa a janela de corrida que a especificação pede para fechar.
- `pg_advisory_xact_lock(project)`: equivalente, mas específico do PostgreSQL e menos legível.

---

## R5. O que acontece com os dados de uma fase removida

**Decision**:
- **Pipeline**: as linhas de `pipeline_steps` com `scope = phase` e `target = key` são apagadas (FR-005). Os agentes continuam no catálogo.
- **Histórico**: `delivery_stage_data`, `agent_runs` e `delivery_archive_events` que usem esse key **não são tocados** (FR-026). Esses dados só existem em entregas arquivadas, porque não há entregas ativas no momento da edição.
- **Relatório**: o relatório dessas entregas vem do snapshot (R6), que guarda o nome da fase como era. Por isso o key "órfão" nunca precisa ser resolvido para um nome atual.

A confirmação de remoção mostra quantos agentes estão no pipeline da fase. O GET de fases devolve `agent_count` por fase.

**Rationale**: O histórico é imutável e o relatório não depende da configuração atual. Uma FK ou um cascade aqui só destruiria auditoria.

---

## R6. Registro de auditoria (snapshot) do relatório

**Decision**: Uma coluna nova, `deliveries.report_snapshot` (`JSONType`: JSONB no PostgreSQL), nula enquanto a entrega está ativa. Envelope:

```json
{ "schema_version": 1, "generated_at": "…", "backfilled": false, "report": { …DeliveryReport… } }
```

**Escrita**:
- Em `archive_delivery`, depois do `UPDATE` condicional e do evento `archive`, a transação faz `flush`, chama `build_report(session, id)` e grava o snapshot. Só então vem o commit (FR-020).
- Arquivamento, evento e snapshot são atômicos.
- O conteúdo é completo, porque `build_report` já não trunca nada. O truncamento é só visual, no frontend.

**`DeliveryReport` passa a ser autossuficiente** (não depende mais da configuração de fases para ser lido):
- `StageReport` ganha `name` e `position`, e `phase` vira `str`;
- `RunSummaryItem` e `RunResult` ganham `target_name`;
- `ArchiveEventRead` ganha `phase_name`;
- o relatório lista as fases da configuração **vigente no momento**, na ordem. Fases sem etapa aparecem como `not_started`. Etapas cujo key não está na configuração (impossível hoje, mas possível em backfills futuros) entram no fim, com `name = key`.

**Imutabilidade (FR-021/024)**:
- Nenhuma rota escreve `report_snapshot`.
- O serviço grava com `UPDATE … WHERE report_snapshot IS NULL`.
- A coluna só desaparece com a exclusão da linha.
- Um teste garante que `PUT /phases`, a edição de agentes e o `PATCH` de projeto não alteram snapshots.

**Leitura (FR-025)**: `GET …/report` de entrega arquivada devolve `DeliveryReport.model_validate(snapshot["report"])`. Entregas ativas continuam com o relatório montado na hora, embora a interface só abra o relatório para arquivadas.

**`schema_version`**: um mapa `{1: DeliveryReport}` em `delivery_report.py`. Quando o formato evoluir, versões antigas ganham um adaptador de leitura e o JSON gravado nunca é reescrito.

**Rationale**:
- A especificação pede uma "coluna JSON" e que ela seja a fonte do relatório (Q2).
- Serializar o próprio `DeliveryReport` garante que o que se lê é exatamente o que se exibiu.

**Alternatives considered**:
- Uma tabela `delivery_report_snapshots`: só vale a pena se houver vários snapshots por entrega, mas arquivar é permanente e acontece uma vez.
- Guardar apenas os dados brutos (stages, runs, cards) e montar na leitura: a montagem dependeria de código que evolui, e o resultado deixaria de ser "como foi exibido".

---

## R7. Backfill das entregas já arquivadas

**Decision**: Uma rotina idempotente, `backfill_report_snapshots(session)`, roda no `lifespan` do app, depois de `recover_after_restart`.

- Ela percorre as entregas com `archived_at IS NOT NULL AND report_snapshot IS NULL` e, para cada uma, chama `build_report` e grava o envelope com `backfilled: true`.
- Cada entrega é commitada separadamente, para que uma falha não bloqueie as outras. Falhas são logadas.
- **Rede de segurança**: `GET …/report` de uma entrega arquivada sem snapshot faz o mesmo backfill na hora.

A migração `0004` não chama código do app. Migrações ficam congeladas e não importam serviços que evoluem.

**Ordem garantida**: a migração cria `delivery_phases` com os 5 padrões. O backfill monta os relatórios com esses nomes. Nenhuma edição de fases é possível antes de o servidor aceitar requisições, e o `lifespan` termina antes disso. A implantação no Render tem uma instância (`render.yaml`).

**Alternatives considered**:
- Backfill dentro da migração: exigiria rodar o `build_report` assíncrono sobre a conexão síncrona do Alembic e acoplar a migração ao código atual do relatório.
- Só sob demanda: não atende "ao implantar" (FR-023), e entregas nunca abertas ficariam sem registro.

---

## R8. Fim do desarquivamento

**Decision**:
- `POST …/unarchive` continua existindo e sempre responde `409 delivery_archive_permanent`. Assim, clientes antigos recebem uma mensagem clara, e não um `404`/`405` (FR-016).
- `services.delivery_archive.unarchive_delivery` é removida.
- `Permission.DELIVERY_UNARCHIVE` sai do enum, então `/me` deixa de listá-la (FR-017).
- No frontend, `'delivery.unarchive'` sai de `Permission`, e o botão sai de `DeliveryActions`.
- `DeliveryArchiveAction.UNARCHIVE` **permanece**, porque eventos antigos de desarquivamento continuam no histórico e no relatório (FR-018).

**Rationale**: Remover a permissão, e não só a rota, impede que alguém a reconceda por engano quando a RBAC chegar.

---

## R9. Protocolo do runner (`STAGE_DISPATCH`)

**Decision**:
- `phase` continua sendo o key (`str`), e o valor no fio não muda para as fases padrão.
- Novo campo opcional `phase_name: str`. O runner o usa no cabeçalho do prompt (`## Current phase: {phase_name or phase}`).
- `context` passa a ser indexado pelo **nome** da fase, em ordem, para que o agente leia "Approved artifact — Estudos Técnicos".
- O runner antigo continua funcionando: ignora `phase_name` e imprime as chaves de `context`, que agora são nomes.
- `executor.py` mantém a comparação com `"task_breakdown"`.

Os modelos de mensagem do backend (`StageDispatch`, `StageLogEvent`, `StageFinished`, `DeliveryEvent`, `LogStream`) trocam `DeliveryPhase` por `str` com `max_length=40`.

**Rationale**: É uma mudança aditiva e compatível nos dois sentidos. Ainda assim, mexe no protocolo do runner, e por isso entra no ADR-0005 (governança).

---

## R10. Frontend: fases deixam de ser constantes

**Decision**:
- `DELIVERY_PHASES` e `PHASE_LABELS` saem de `types/api.ts`. `DeliveryPhase` vira `string`.
- Entram o tipo `ProjectPhase { key, name, position, fixed, agent_count }` e o hook `useProjectPhases(projectId)` (React Query, chave `['phases', projectId]`).
- Consumidores:
  - `PhaseStepper`, `DeliveriesView` e `StageEditor` usam o hook;
  - `DeliveryReport` usa os nomes que vêm no próprio relatório (`stage.name`, `target_name`);
  - `usageLabel` usa `usage.target_name`, que passa a vir do backend.
- `PipelineSettings`, aba "Fases da entrega":
  - um novo `PhaseListEditor` edita um rascunho: adicionar com seletor de posição (só antes das fases fixas), renomear inline e remover com confirmação que mostra `agent_count`;
  - com `editable = false`, mostra um aviso com `active_deliveries` e os controles desabilitados;
  - o editor de agentes por fase continua abaixo, sempre habilitado.
- `useWebSocket`:
  - `PHASES_UPDATED` invalida `['phases', projectId]` e `['pipeline', projectId]`. Se houver um rascunho sujo, ele é mantido e aparece o aviso "A configuração de fases mudou".
  - `DELIVERY_UPDATED` e `DELIVERY_DELETED` também invalidam `['phases', projectId]`, porque `editable` muda.

**Rationale**: A fonte de verdade passa a ser o servidor. Nomes vêm do relatório quando a entrega está arquivada, e da configuração quando está ativa, exatamente como na especificação.

---

## R11. Constituição, Princípio III

**Decision**: O Princípio III lista as 5 fases como ciclo fixo, e esta funcionalidade torna esse ciclo configurável. Isso é uma **violação justificada**: está na Complexity Tracking do plano e é proposta como emenda no ADR-0005. A emenda deve ser aplicada com `/speckit-constitution` (versão 1.1.0) antes do merge.

Nova redação sugerida:

> Toda Delivery percorre a sequência de fases de refinamento configurada no seu projeto (padrão: Discovery, Technical Studies, Technical Decisions), sempre terminando em **Task Breakdown** (gera os cards) e **Execution** (Kanban), que podem ser renomeadas, mas não removidas nem reordenadas.

A última frase do princípio ("pipelines … configuráveis e ordenáveis por projeto") já aponta nessa direção.
