# US014 - Configurar Pipelines de Estágios do Projeto com Salvamento Automático

## 1. Identificação e Enquadramento
- **ID:** US014
- **Épico / Domínio:** Portfólio, Projetos, Pipelines e Agentes
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/settings/pipelines/:tab?`), API REST (`GET/PUT /api/v1/projects/{project_id}/pipeline`), MCP (`get_pipeline`, `set_pipeline`), WebSocket (`AGENTS_CHANGED`)
- **Casos de Uso Relacionados:** [UC012](../use-cases/UC012%20-%20Configurar%20Propriedades%20Gerais%20e%20Pipelines%20de%20Estagio%20do%20Projeto.md)

## 2. História de Usuário
> **Como** membro responsável pela orquestração do projeto,
> **Quero** associar e trocar os agentes responsáveis pelos estágios de projeto (`Discover`, `Refinamento técnico` e `Geração de cards`),
> **Para que** cada etapa automática do fluxo de produto e engenharia utilize o agente e modelo adequados com validação imediata e feedback claro.

## 3. Contexto e Motivação
- Após a transição para Épicos (`specs/029`, `specs/030`) e a refatoração das telas de pipeline (`specs/023`, `specs/024`), as antigas fases fixas foram substituídas por três escopos configuráveis em nível de projeto (`discover`, `technical`, `card_generation`), mantendo runs legados apenas em histórico.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Configuração por aba de estágio na UI
- **Dado** o usuário em **Propriedades → Pipelines** (`/projects/:id/settings/pipelines`),
- **Quando** alterna entre as abas **Discover**, **Refinamento técnico** e **Geração de cards** e seleciona/altera o agente vinculado,
- **Então** o sistema persiste via `PUT /api/v1/projects/{project_id}/pipeline`, emite `AGENTS_CHANGED` em `/ws/clients` para o projeto e exibe feedback claro de salvamento.

### CA02 - Bloqueio de agentes incompatíveis com o estágio
- **Dado** tentativa de configurar um agente com `can_write = true` em qualquer um dos três estágios de projeto, ou com `command` customizado em `discover` ou `technical`,
- **Quando** o usuário ou cliente MCP (`set_pipeline`) submete a alteração,
- **Então** o backend rejeita com `422 validation_error` explicando que esses estágios exigem agentes somente leitura (e sem comando customizado no caso de sessões `--resume`).

### CA03 - Auto-semeadura resiliente de agente padrão
- **Dado** um projeto sem passo configurado em um estágio (por exemplo, após remoção manual) no momento em que o fluxo precisa executá-lo,
- **Quando** o serviço é acionado,
- **Então** o sistema busca vincular automaticamente o preset padrão compatível (`Discover`, `Arquiteto técnico` ou `Gerador de cards`), evitando quebra de fluxo.

### CA04 - Atalho direto para o agente do passo
- **Dado** um estágio com agente configurado em **Propriedades → Pipelines**,
- **Quando** o usuário aciona o atalho de edição do passo,
- **Então** navega para `?agent=<uuid>` em Propriedades → Agentes com o modal do agente aberto; sem agente válido o atalho fica desabilitado com dica.

## 5. Regras e Restrições de Negócio
- **RN01:** Cada estágio (`discover`, `technical`, `card_generation`) aceita no máximo 1 passo com `can_write = false`.
- **RN02:** `discover` e `technical` não aceitam agentes com `command` próprio porque dependem da retomada contínua de sessão (`--resume`).
- **RN03:** `LEGACY_PHASE` permanece imutável no enum exclusivamente para preservação histórica de `usage_records` e relatórios antigos.

## 6. Cenários de Borda e Segurança
- **CB01 - Agente inexistente ou de outro projeto:** Enviar `agent_id` de outro projeto é recusado sem vincular passo.
- **CB02 - Conflito ou falha ao salvar:** Erros na requisição mantêm estado coerente e informam o usuário para tentar novamente.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Abas funcionais por estágio, validação de `can_write`/`command`, auto-semeadura e emissão de `AGENTS_CHANGED`.
- **Referências no Código:** `backend/app/api/v1/projects.py`, `backend/app/services/projects.py`, `backend/app/schemas/pipeline.py`, `backend/app/models/enums.py`, `frontend/src/pages/PipelinesPage.tsx`, `frontend/src/components/settings/PipelineSettings.tsx`.
- **Specs e ADRs Associados:** `specs/023-phase-cards-autosave/spec.md`, `specs/024-unified-phase-cards/spec.md`, `specs/029-epics-replace-deliveries/spec.md`, `specs/030-default-epic-agents/spec.md`.
