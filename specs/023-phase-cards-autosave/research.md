# Research: Refatoração da tela de fases da entrega

**Feature**: `023-phase-cards-autosave` | **Date**: 2026-10-29 | **Spec**: [spec.md](spec.md)

Estado atual do código (base das decisões):

- `backend/app/services/delivery_phases.py::replace_phases` trava **qualquer** gravação com entregas ativas (`PhasesLockedError`). Também recusa reordenar fases existentes (`"Existing phases cannot be reordered"`, regra R3 da feature 007, que deixou a reordenação fora do escopo).
- `PUT /projects/{id}/phases` grava a lista inteira e ordenada, com `version` (otimista). `PUT /projects/{id}/pipeline` é parcial (só as fases/colunas enviadas) e sem versão.
- O frontend tem dois rascunhos independentes: `PhaseListEditor` ("Descartar"/"Salvar fases") e `PipelineSettings` (rascunho de fases + colunas + discover, "Salvar pipeline"). O "Salvar pipeline" envia os passos de **todas** as fases, mesmo quando o usuário só mexeu nas colunas.
- `GET /pipeline` omite `execution` em `phases` (os agentes da execução ficam nas colunas). Por isso a grade atual não mostra a fase Execução.
- `@dnd-kit/core` 6, `@dnd-kit/sortable` 10 e `@dnd-kit/utilities` 3 já são dependências (usados nos passos do `StepEditor`, só com `PointerSensor`).

---

## R1 — Regra de bloqueio com entregas ativas: estrutural × textual

**Decision**: `replace_phases` compara a lista recebida com a configuração atual e classifica a mudança:

- **Estrutural**: a sequência de chaves muda (fase nova sem `key`, chave removida ou ordem diferente).
- **Textual**: a mesma sequência de chaves, com `name` e/ou `description` diferentes.

Com entregas ativas, só a mudança estrutural levanta `PhasesLockedError` (`phases_locked`). A textual passa pela mesma validação e pela mesma checagem de `version`. A ordem das checagens fica assim:

1. `lock_project`.
2. `phases_locked`, se a mudança for estrutural e houver entregas ativas. É calculado contra a configuração atual e mantém o teste `test_lock_is_reported_before_a_stale_version`.
3. `phases_changed`, se a `version` estiver desatualizada.
4. `_validate`.

**Mudança textual com entregas ativas**:

- Não apaga nem recria linhas: faz `UPDATE` de `name`/`description` nas linhas existentes. Assim os `id` ficam estáveis, os `position` não mudam e as unique keys não são tocadas.
- Incrementa `phases_version`, faz broadcast de `PHASES_UPDATED` e grava auditoria como hoje.

**Rationale**:

- As entregas, etapas, pipelines e runs guardam a **chave** da fase (ADR-0005), nunca o nome. Renomear não muda em que fase uma entrega está (FR-025 / US4-4).
- Entregas arquivadas usam o registro de auditoria, então não são afetadas.
- Adicionar, remover ou reordenar mudaria o "próximo passo" de entregas em andamento, e é isso que o Princípio III protege.

**Alternatives considered**:

- **Endpoint separado `PATCH /phases/{key}`** para texto: rejeitado. Duplica validação (unicidade de nome é da lista inteira) e cria um segundo caminho de gravação no MCP. A detecção "mesma sequência de chaves" é trivial e mantém um contrato só.
- **Campo `editable` passa a significar "textual liberado"**: rejeitado. `editable` continua significando "estrutura editável" (`active_deliveries == 0`), que é o que a UI usa para desabilitar adicionar/mover/remover. Não há campo novo: título e descrição são sempre editáveis.

## R2 — Reordenar fases livres

**Decision**:

- Remover de `_validate` a regra "Existing phases cannot be reordered".
- Continuam valendo:
  - `task_breakdown`, `execution` como as duas últimas, nessa ordem;
  - chaves conhecidas e não repetidas;
  - nomes únicos (casefold);
  - de 2 a 12 fases.
- A reordenação é estrutural (R1): bloqueada com entregas ativas.

**Rationale**: a regra existia só porque reordenar estava fora do escopo da 007 (spec 007, Assumptions). Sem entregas ativas, nenhuma entrega aponta para posição; pipelines são por chave. Reordenar é seguro.

**Alternatives considered**: manter a regra e reordenar com remover + adicionar. Rejeitado, porque apagaria os pipelines das fases movidas.

## R3 — Campo `description`

**Decision**:

- Coluna `delivery_phases.description VARCHAR(80) NULL` (migração `0012`).
- `PHASE_DESCRIPTION_MAX = 80` em `app.models.enums`.
- **Escrita**:
  - `PhaseWrite.description: str | None`, com `strip_whitespace` e `max_length=80`.
  - `""` ou só espaços vira `None`.
  - **Campo omitido numa fase existente preserva a descrição atual.** Usa `model_fields_set`.
  - Campo omitido numa fase nova resulta em `None`.
  - `null` explícito limpa a descrição.
- **Leitura**: `PhaseRead.description: str | None` (sempre presente, `null` quando vazia).

**Rationale**:

- Preservar quando omitido protege clientes MCP/API já escritos antes da feature. Um `update_phases` que só renomeia não apaga descrições sem querer.
- Atende US5-3, porque gravar sem informar descrição é aceito.
- A UI sempre envia `description` explicitamente, então não depende desse default.

**Alternatives considered**:

- **Omitido = `null` em todas as fases** (substituição pura): rejeitado pelo risco de apagar dados por clientes antigos.
- **`TEXT` sem limite no banco**: rejeitado. O limite vale também no banco, como em `name` (`String(PHASE_NAME_MAX)`).

## R4 — Descrições iniciais (seed)

**Decision**:

- `DEFAULT_PHASES` vira uma tupla de `(key, name, description)` com os textos da spec:

| key | name | description |
|---|---|---|
| `discovery` | Discovery | Requisitos, escopo e critérios de aceite |
| `technical_studies` | Estudos Técnicos | Inspeção do código e provas de viabilidade |
| `technical_decisions` | Decisões Técnicas | Decisões de arquitetura registradas em ADRs |
| `task_breakdown` | Lista de Tarefas | Quebra em tarefas que viram cards no Kanban |
| `execution` | Execução | Implementação das tarefas no Kanban |

- `seed_defaults` grava a descrição dos projetos novos.
- A migração `0012` faz o backfill: um `UPDATE delivery_phases SET description = :d WHERE key = :k AND description IS NULL` por chave padrão. Os textos ficam **literais na migração**, não importados de `app.models`, para que a migração não mude se os padrões mudarem depois.

**Rationale**: os dados são identificados pela chave, que nunca muda. O backfill não sobrescreve nada, porque a coluna é nova e todas as descrições começam `NULL`. Fases padrão renomeadas também ganham a descrição, que o usuário pode trocar.

**Alternatives considered**: preencher só se o nome ainda for o padrão. Rejeitado: a spec identifica as fases padrão pela chave.

## R5 — Modelo de autosave no frontend

**Decision**: um hook `usePhaseAutosave(projectId)` com uma **fila serial de intenções**.

- **Estado exibido** = estado confirmado pelo servidor (cache do TanStack Query: `phases` e `pipeline`) + intenções pendentes aplicadas em ordem (otimismo).
- **Intenções**:
  - `addPhase {tempId, name, description}`
  - `editPhase {key, name, description}`
  - `movePhase {key, toIndex}`
  - `removePhase {key}`
  - `setSteps {phaseKey, steps}`
- **Execução**: um job por vez. No momento de executar, o job monta o corpo a partir do estado **confirmado mais recente** + a intenção:
  - intenções de fase viram `PUT /phases`, com a lista completa e a `version` mais recente;
  - `setSteps` vira `PUT /pipeline`, com `{phases: {key: steps}}`.
  - Assim, ações em sequência não conflitam entre si pela `version` (FR-023).
- **Sucesso**: grava a resposta no cache (`setQueryData`) e remove a intenção.
  - Depois de `PUT /phases`, também invalida `pipeline` e `agents`, como hoje.
- **Erro genérico** (rede, 422, 5xx): remove **só** a intenção que falhou. A tela volta ao confirmado + pendentes restantes, e a mensagem aparece (`role="alert"`). Os jobs seguintes continuam.
- **`phases_locked`**: igual ao erro genérico, mais `setQueryData` de `editable=false`/`active_deliveries` (comportamento atual) e invalidação de `phases`.
- **`phases_changed`**: descarta **todas** as intenções pendentes, invalida `phases` e `pipeline` e mostra o aviso "As fases foram alteradas em outro lugar. A configuração atual foi recarregada." (FR-022). Descartar tudo evita reaplicar intenções baseadas numa versão que o usuário não viu.
- **Indicador**: "Salvando…" enquanto a fila não está vazia; "Salvo" quando esvazia sem erro; nada antes da primeira ação. Fica em `aria-live="polite"`.
- **`addPhase`**:
  - O card aparece na hora, com id temporário.
  - O bloco da grade dessa fase fica desabilitado até a resposta trazer a chave, porque `PUT /pipeline` exige chave conhecida.
  - A chave nova é a única chave da resposta que não existia antes.
  - Intenções seguintes que referenciam `tempId` são reescritas para a chave real.

**Rationale**:

- Intenções (em vez de snapshots) permitem desfazer só a ação que falhou e "rebasear" as seguintes no estado real (edge case "erro no meio de ações rápidas").
- A serialização garante a ordem.
- Não há digitação contínua na aba: título e descrição só são gravados ao confirmar o modal, e passos mudam por clique ou select. Por isso **não há debounce**.

**Alternatives considered**:

- **`useMutation` com `onMutate`/rollback por snapshot**, padrão do TanStack: rejeitado. Com ações concorrentes, o rollback de um snapshot desfaz também as ações posteriores bem-sucedidas.
- **Debounce de 500 ms agrupando ações**: rejeitado. Atrasa o "Salvo" sem ganho, já que as ações são discretas.
- **Endpoint único que grava fases e passos juntos**: rejeitado. Dá trabalho no backend e no MCP sem necessidade, e os dois recursos já têm contratos estáveis.

## R6 — "Salvar pipeline" nas abas Colunas e Discover

**Decision**:

- O rascunho de `PipelineSettings` passa a cobrir só colunas + discover.
- `save` envia `{columns, discover}` **sem `phases`**. Hoje ele envia os passos de todas as fases, e isso sobrescreveria o que o autosave gravou com um rascunho velho.
- O botão e a barra de "Salvar pipeline" só são renderizados quando `tab !== 'phases'`.
- A aba de fases passa a ser um componente próprio, `DeliveryPhasesTab`, sem rascunho.

**Rationale**: FR-004 e o requisito de não regredir colunas/discover. `PUT /pipeline` já é parcial.

**Alternatives considered**: manter o rascunho de fases e sincronizá-lo com o autosave. Rejeitado: são dois estados para a mesma coisa, que é o problema que a feature resolve.

## R7 — Drag and drop dos cards

**Decision**: `@dnd-kit/sortable` com `horizontalListSortingStrategy`, sensores `PointerSensor` + `KeyboardSensor` (`coordinateGetter: sortableKeyboardCoordinates`) . **Nenhuma dependência nova**: o eixo é travado aplicando só o `transform.x` no `style` do card (sem `@dnd-kit/modifiers`).

- O `SortableContext` contém **só as fases livres**. Os cards fixos ficam fora dele, renderizados depois na mesma linha. Por isso não existe alvo de soltura depois deles (FR-010).
- `onDragEnd` com `active.id === over.id` ou `over == null` não gera intenção (edge case "mesma posição").
- A alça (`GripVertical`) é o `activator` (`setActivatorNodeRef` + `listeners`). O resto do card continua clicável, para o lápis e o menu.
- O `aria-label` da alça é `Reordenar <nome>`. O dnd-kit fornece os anúncios de teclado (espaço pega, setas movem, espaço solta, esc cancela), que serão traduzidos para pt-BR via `accessibility.announcements`.
- Com entregas ativas, `useSortable({ disabled: true })`, e a alça fica com `aria-disabled`.

**Rationale**: a constituição (IV) prescreve `@dnd-kit` ou `@hello-pangea/dnd`, e o projeto já usa dnd-kit. `KeyboardSensor` cobre SC-005.

**Alternatives considered**: botões "mover para esquerda/direita". Seriam acessíveis, mas a spec pede arrastar; o teclado do dnd-kit atende SC-005 sem controles extras.

## R8 — Linha de cards e layout

**Decision**:

- `CardRow` com `display: flex; flex-wrap: nowrap; overflow-x: auto; gap`. Cada card tem `flex: 0 0 220px`, título com `text-overflow: ellipsis` e descrição em até 2 linhas (`-webkit-line-clamp`).
- O card mostra: alça (se livre) · título · lápis · ⋯ (se livre) ou cadeado (se fixa). A descrição vai abaixo.
- O menu ⋯ é um botão `aria-haspopup="menu"` com um menu simples de um item "Remover". O item abre o `RemoveDialog` atual, com o texto "A remoção só vale ao salvar" trocado por "A fase é removida ao confirmar".
- A grade (`Grid` atual, `auto-fill minmax(320px, 1fr)`) itera `phases` de `GET /phases` (incluindo `execution`), na ordem exibida (com otimismo):
  - fases não-execução usam `PipelineBox`, com os passos do `pipeline` por chave;
  - `execution` usa um `LockedPhaseBox` com "Os agentes da Execução são configurados nas colunas do Kanban." e um link para a aba Colunas.
- A spec supunha um texto de fase bloqueada já existente, mas não há nenhum no frontend. O texto acima é novo.

**Rationale**: FR-005, FR-009, FR-014 e FR-018. O `Modal` existente (`components/layout/Modal.tsx`) serve aos modais de adicionar/editar e de remoção.

## R9 — Modal de fase (adicionar/editar)

**Decision**:

- Um componente `PhaseFormModal` com dois modos (`add` | `edit`) e os campos "Título" (`maxLength` 60) e "Descrição" (`textarea`, contador `n/80`).
- A validação é local: obrigatório, ≤ 60 e único casefold contra as **outras** fases exibidas. Os erros ficam no campo (`aria-invalid` + texto), e "Salvar" fica desabilitado enquanto houver erro.
- Cancelar ou fechar não gera intenção.
- Na edição sem mudança real, depois do trim, "Salvar" fecha sem gerar intenção.
- Um 422 do servidor volta pelo caminho de erro do autosave (R5).

**Rationale**: FR-011, FR-012, FR-013 e os edge cases de título e descrição. Reaproveita a regra de `nameErrors` atual.

## R10 — Constituição e ADR

**Decision**:

- Emendar o **Princípio III** (MINOR, 1.2.0 → 1.3.0), trocando
  > The phase configuration MUST NOT change while the project has active (non-archived) Deliveries
  
  por
  > While the project has active (non-archived) Deliveries, phases MUST NOT be added, removed or reordered; renaming phases and editing their descriptions remain allowed, because deliveries reference phases by their immutable key.
- Esclarecer que as fases de refinamento podem ser reordenadas.
- Registrar a mudança de esquema (`description`) e a nova regra de bloqueio no **ADR-0014** (`adr-0014-phase-cards-autosave.md`), exigido pela Governança para mudança de esquema.
- A emenda é aplicada via `/speckit-constitution` como primeira tarefa da implementação.

## R11 — MCP

**Decision**:

- `mcp-server/agentic_mcp/tools/config.py::Phase` ganha `description: str | None`, com a descrição do campo em pt-BR ("até 80 caracteres; omitida numa fase existente, mantém a atual; null limpa").
- `update_phases` passa a usar `model_dump(exclude_unset=True)` em vez de `exclude_none=True`, para que `null` explícito chegue à API e o omitido continue omitido.
- A descrição da ferramenta é atualizada:
  - com entregas ativas, só renomear e descrever é aceito;
  - adicionar, remover ou reordenar dá `conflito/phases_locked`;
  - fases livres podem ser reordenadas.
- `get_phases` já devolve o JSON da API, então só ganha o campo.
- Contrato e integração atualizados em `mcp-server/tests/contract/test_tools.py` e `tests/integration/test_flows.py`. O endpoint MCP remoto (`backend/app/main.py`, `McpHttpApp`) usa o mesmo pacote e não precisa de mudança própria.

## R12 — Descrição fora da aba Pipelines

**Decision**:

- O tipo `ProjectPhase` do frontend ganha `description: string | null`.
- `PhaseStepper`, `DeliveriesView`, relatórios e o payload de auditoria de arquivamento **não** usam o campo.
- `PhasePipelineRead` (de `GET /pipeline`) não ganha o campo.

**Rationale**: FR-029. Não há mudança nessas telas.
