# US015 - Gerenciar Catálogo de Agentes do Projeto com Isolamento de Escrita

## 1. Identificação e Enquadramento
- **ID:** US015
- **Épico / Domínio:** Portfólio, Projetos, Pipelines e Agentes
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/settings/agents`), API REST (`GET/POST /api/v1/projects/{project_id}/agents`, `POST /api/v1/projects/{project_id}/agents/presets/pr-writer`, `GET/PATCH/DELETE /api/v1/projects/{project_id}/agents/{agent_id}`), MCP (`list_agents`, `get_agent`, `create_agent`, `update_agent`, `delete_agent`, `list_agent_actions`), API de catálogo (`GET /api/v1/agent-actions`), WebSocket (`AGENTS_CHANGED`)
- **Casos de Uso Relacionados:** [UC013](../use-cases/UC013%20-%20Gerenciar%20Catalogo%20de%20Agentes%20do%20Projeto.md)

## 2. História de Usuário
> **Como** membro gerenciando um projeto,
> **Quero** criar, buscar, duplicar, versionar, restringir permissão de escrita e excluir agentes do projeto (incluindo o preset `PR writer`),
> **Para que** cada etapa do Kanban e dos estágios tenha prompts, skills e modelos CLI especializados sem risco de gravação acidental por agentes analíticos.

## 3. Contexto e Motivação
- Agentes reutilizáveis evitam duplicação de prompts em colunas e garantem segurança por padrão (`can_write = false`), versionando execuções históricas via `agent_snapshot` (`specs/002`, `specs/003`, `specs/018`, `specs/030`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Criação, busca e duplicação segura
- **Dado** um usuário em **Propriedades → Agentes**,
- **Quando** filtra por nome/descrição/skills/modelo na barra de busca (`agentSearch`) ou cria/duplica um agente informando nome único, modelo CLI opcional (`claude` ou `agy`), nível de **Esforço** opcional (`effort`, dentre os `available_efforts` do modelo escolhido), prompt, skills únicas (até 200 chars cada) e deixando `can_write = false` por padrão,
- **Então** o agente nasce em `version = 1` (exibindo eventual badge de esforço em `AgentCatalog`; na duplicação, `duplicateEffort` copia `effort` apenas se ainda oferecido pelo modelo), recusa modelos exclusivos da plataforma (`litellm` -> `422 validation_error`) ou `effort` incompatível e emite `AGENTS_CHANGED`.

### CA02 - Versionamento automático em mudanças de execução
- **Dado** um agente existente editado pelo usuário,
- **Quando** altera qualquer campo em `EXECUTION_FIELDS` (`model_id`, `prompt`, `skills`, `command`, `can_write`, `effort`, `fallback_model_id`, `fallback_effort`, `actions`),
- **Então** `agent.version` é incrementado em `+1`, preservando execuções antigas que carregam o `agent_snapshot` anterior (inclusive o `effort` da época) e permitindo reiniciar cards na versão mais nova; se `model_id` mudar sem envio de `effort` compatível, o campo derivado `effort` é limpo automaticamente para `null`.

### CA03 - Instanciação do preset `PR writer` e trava de exclusão em uso
- **Dado** necessidade de um agente redator de PR ou tentativa de excluir um agente referenciado em algum `PipelineStep`,
- **Quando** aciona `POST .../presets/pr-writer` ou tenta `DELETE .../agents/{id}`,
- **Então** o preset `"PR writer"` (`can_write = true`) é criado de forma idempotente sem modificar pipelines existentes, enquanto a exclusão de agente em uso é recusada com `409 conflict` listando onde está referenciado (`usages`).

### CA04 - Ações por grupos, bloqueios fixos e skills como regra
- **Dado** um usuário (ou assistente via MCP) editando um agente,
- **Quando** marca ações por grupo em **Ações do agente** (ou envia `actions` em `create_agent`/`update_agent`, após `list_agent_actions`),
- **Então** a lista de operações é gravada exatamente como escolhida (grupo marcado grava as ações atuais dele, grupo parcial quando só parte está marcada, ação nova nunca entra sozinha), as operações bloqueadas aparecem em **Sempre bloqueadas** com o motivo e nome desconhecido ou bloqueado é recusado com `422 validation_error`; no Claude, o runner nega o que não foi selecionado e as skills fora da lista, e `HARNESS_NOTICE` permanece exclusivo do cadastro/listagem de agentes para avisar quando o agente usa modelo (principal ou fallback) fora do Claude ou comando personalizado, onde só os bloqueios fixos (ou nada) valem.

### CA05 - Virada com resumo visível
- **Dado** um agente de coluna existente quando a migração `0063` rodou,
- **Quando** o usuário abre o agente enquanto a `version` é a da virada,
- **Então** vê o resumo (`rollout_summary`) com as ações e skills preenchidas pelos últimos 90 dias de uso, as retiradas por serem proibidas e as skills anteriores, ou a marca de agente sem histórico com ações e skills vazias; a primeira edição de execução esconde a nota.

### CA06 - Filtro combinável por tags e persistência na URL
- **Dado** um usuário em **Propriedades → Agentes** (ou consultando `GET /api/v1/projects/{project_id}/agents`),
- **Quando** filtra por múltiplas tags (alternando entre **Todas as tags (E)** e **Qualquer uma (OU)**), ativa a opção exclusiva **Sem tag** ou combina com escopo (`scope`) e busca textual (`q`, restrita a nome, descrição, modelo e skills, sem pesquisar tags),
- **Então** os filtros combinam-se em **E** com resposta imediata em memória na UI e persistem na URL via `useAgentFilters` (`q` com debounce de 300 ms, `scope`, `tag`, `match` e `untagged`, gravados com `replace: true`). Trocar de projeto limpa a query string; `untagged=1` com `tag=<uuid>` prioriza `untagged`; tags inexistentes no catálogo carregado são removidas da URL com `Notice` dispensável (`role="status"`); na API, combinar `untagged=true` com `tag_ids` retorna `422 validation_error`.

### CA07 - Edição controlada pela URL, aviso de agente inexistente e confirmação de descarte
- **Dado** um usuário em **Propriedades → Agentes** ou chegando por link de outra tela (Kanban, Pipelines, Consumo),
- **Quando** abre ou recarrega `/projects/:projectId/settings/agents?agent=<uuid>`, usa Voltar/Avançar ou tenta sair do modal com alterações não salvas,
- **Então** o modal de edição abre para o agente da URL (filtros na query são preservados); um `agent` sem correspondência no catálogo mostra **Agente não encontrado** e limpa o parâmetro; e sair com alterações pendentes pede **Descartar alterações?**, mantendo URL e histórico se cancelar.

## 5. Regras e Restrições de Negócio
- **RN01:** `can_write` inicia sempre `false`; habilitar exige consentimento explícito em **Pode gravar no repositório**.
- **RN02:** Exclusão de agente não referenciado preserva registros históricos de `agent_runs` e `usage_records`.
- **RN03:** Via MCP `update_agent`, omitir `model_id` mantém o modelo atual; enviar `clear_model = true` limpa `model_id` voltando ao modelo padrão (e limpando eventual `effort` associado).
- **RN04:** `effort` só é válido com `model_id` definido e pertencente a `model.available_efforts` (`422` caso contrário); `effort = null` delega ao padrão da CLI.
- **RN05:** O modelo de fallback (`fallback_model_id`, harness CLI, podendo ser de outro provedor, diferente do principal) e o esforço dele (`fallback_effort`, entre os `available_efforts` do modelo de fallback) são opcionais, incompatíveis com comando customizado e validados pela API (`422 validation_error`); atuam em **cards do Kanban**, **Discover**, **refinamento técnico** e **geração de cards** (nunca em etapas sem IA), como informa o texto de ajuda `fallbackHelpId` em `AgentForm.tsx`, e suas mudanças incrementam `version` (`backend/tests/test_agents.py`).
- **RN07:** `actions` é lista explícita validada contra `contracts/agent-actions.json`; agentes novos e ações novas começam desligados, e os bloqueios fixos (`irreversivel`, `configuracao`, `aprovacao`) valem em todo job de card, em qualquer harness. A garantia é do cliente (runner), então num agente com escrita é defesa em profundidade.
- **RN08:** A lista de `skills` é regra no Claude (desliga as não listadas; lista vazia desliga todas) e uma skill listada que não existe gera o aviso `skill_not_found` sem falhar o passo; `rollout_summary` é somente leitura.
- **RN06:** Via MCP, `create_agent` aceita `fallback_model_id` e `fallback_effort`, e `update_agent` aceita também `clear_fallback_model = true` e `clear_fallback_effort = true` (enviando `null`); cada flag combinada com o próprio campo é recusada com `validacao` sem chamar a API (`mcp-server/tests/contract/test_tools.py`).

## 6. Cenários de Borda e Segurança
- **CB01 - Colisão de nome no projeto:** Criar ou renomear agente para nome já usado no projeto retorna `409 conflict`.
- **CB02 - Busca sem correspondência:** `AgentCatalog` exibe estado vazio claro sem quebrar a listagem.
- **CB03 - Alteração nas instruções dos agentes padrão:** Customizações feitas pelo usuário em `Discover`, `Arquiteto técnico` ou `Gerador de cards` nunca são sobrescritas automaticamente.
- **CB04 - Catálogo indisponível ou esforço órfão no formulário:** `AgentForm` mantém um `effort` salvo não listado pelo catálogo como opção órfã selecionável para evitar limpeza acidental ao editar outros campos; ao trocar de modelo no formulário, o campo é limpo se incompatível.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** CRUD completo + duplicação + busca, seleção e validação de `effort`, bump automático de `version` em `EXECUTION_FIELDS`, bloqueio de `litellm`, `409` em exclusão em uso e preset `PR writer`.
- **Referências no Código:** `backend/app/api/v1/agent_actions.py`, `contracts/agent-actions.json`, `backend/tests/test_agent_actions_catalog.py`, `frontend/src/components/agents/AgentActionsField.tsx`, `frontend/src/components/agents/RolloutNote.tsx`, `backend/app/api/v1/agents.py`, `backend/app/services/agents.py`, `backend/app/services/agent_presets.py`, `backend/app/schemas/agents.py`, `frontend/src/pages/AgentsPage.tsx`, `frontend/src/components/agents/AgentCatalog.tsx`, `frontend/src/components/agents/agentSearch.ts`, `frontend/src/hooks/useAgentFilters.ts`, `frontend/src/hooks/useAgentFilters.test.tsx`, `frontend/src/components/agents/AgentForm.tsx`, `frontend/src/components/agents/agentDuplicate.ts`, `mcp-server/agentic_mcp/tools/config.py`, `backend/tests/test_agents.py`, `mcp-server/tests/integration/test_flows.py`.
- **Specs e ADRs Associados:** `docs/adr/1cc2aba3-D2-catalogo-unico-das-acoes-em-contracts-ag.md`, `docs/adr/1cc2aba3-D4-selecao-guardada-como-lista-explicita-de.md`, `docs/adr/1cc2aba3-D7-skills-como-regra-desligar-as-nao-listad.md`, `docs/adr/1cc2aba3-D9-virada-por-migracao-de-dados-com-acoes-e.md`, `specs/002-agent-catalog/spec.md`, `specs/002-agent-catalog/adr-0001-agent-catalog-readonly-runs.md`, `specs/003-write-agent-permissions/spec.md`, `specs/018-agent-search-field/spec.md`, `docs/adr/f3dacad3-D2-agente-referencia-o-catalogo-por-fk-e-o.md`, `docs/adr/f075e931-D2-colunas-de-esforco-no-modelo-e-no-agente.md`, `docs/adr/f075e931-D6-esforco-do-agente-validado-contra-o-mode.md`.
