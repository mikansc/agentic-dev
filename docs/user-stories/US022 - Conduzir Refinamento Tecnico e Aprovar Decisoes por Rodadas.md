# US022 - Conduzir Refinamento Técnico e Aprovar Decisões por Rodadas

## 1. Identificação e Enquadramento
- **ID:** US022
- **Épico / Domínio:** Ciclo de Vida de Épicos
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/epics/:epicId/tecnico`, `TechnicalTab`, `TechnicalChat`, `DecisionList`, `DecisionRow`, `DecisionDiff`), API REST (`POST .../technical/start`, `POST .../technical/close`, `POST .../technical/review`, `GET .../decisions/{key}/versions`, `GET /api/v1/ideas/{idea_id}/turn-fallbacks`, `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs`, `/api/v1/ideas/{tech_id}/*`), MCP (`start_technical_refinement`, `send_technical_message`, `answer_technical_questions`, `close_technical_refinement`, `submit_technical_review`), WebSocket (`DISCOVER_DISPATCH`, `DISCOVER_FINISHED`, `EPIC_UPDATED`)
- **Casos de Uso Relacionados:** [UC020](../use-cases/UC020%20-%20Conduzir%20Refinamento%20Tecnico%20e%20Rodadas%20de%20Revisao%20do%20Epico.md), [UC016](../use-cases/UC016%20-%20Recomecar%20Conversa%20de%20Ideia%20ou%20Refinamento%20Tecnico.md)

## 2. História de Usuário
> **Como** membro responsável pela arquitetura do épico,
> **Quero** conduzir um refinamento técnico em conversa com o Arquiteto Técnico sobre o código real e avaliar individualmente as decisões numeradas (`D1`, `D2`…) por rodadas de revisão com histórico e diff,
> **Para que** cada decisão arquitetural tenha tradeoffs claros, vínculo explícito com requisitos do PRD e ciência visível caso o agente modifique algo fora do escopo solicitado.

## 3. Contexto e Motivação
- Substituir especificações técnicas monolíticas por decisões numeradas versionáveis e revisáveis garante governança granular, ADRs rastreáveis e controle contra alterações inesperadas durante revisões (`specs/029`, `specs/030`, `docs/adr/a9894e58-D8`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Conversa técnica e fechamento com decisões numeradas
- **Dado** um épico ativo em `planning` sem `product_in_review` e sem conversa técnica prévia,
- **Quando** o usuário inicia o refinamento (`POST .../technical/start`), conversa por mensagens/perguntas estruturadas sobre todos os repositórios ativos do projeto (no workspace `<data-dir>/workspaces/<project_id>/discover/`, acompanhando `ThinkingIndicator` com eventual badge de `effort` do snapshot e `DISCOVER_LOG`, preservando `--resume` se apenas `effort` mudar e recuperando via `session_reset` caso a sessão estivesse na worktree legada) e clica em **Fechar refinamento** (`POST .../technical/close`),
- **Então** o sistema gera `technical_summary` e decisões (`D1`, `D2`…) com `requirement_refs` (ou `cross_cutting = true`), `repositories` impactados (ou vazio para decisão conceitual de nível do projeto, exibida como chip `"Projeto"`), `tradeoffs`, `impacts` e `adr` opcional (com fallback via `Instructor`/`LiteLLM` se necessário), incrementando `technical_revision` e fechando a rodada inicial. Referências desconhecidas ou desvinculadas falham o fechamento atomicamente com `"Resposta de fechamento cita repositório desconhecido: <ref>"` sem fechar a rodada.

### CA02 - Avaliação individual (`Aprovado | Revisar`) e rodadas de revisão focadas
- **Dado** a lista de decisões com a rodada fechada (padrão `Aprovado`),
- **Quando** o usuário marca uma ou mais decisões como **Revisar** (com comentário opcional) e aciona **Enviar N para revisão** (`POST .../technical/review` enviando `revision` atual),
- **Então** o backend valida concorrência otimista (`409 technical_changed` se desatualizada), abre nova rodada `review` com mensagem `REVIEW_SCOPE` apenas para aquelas chaves e invalida aprovação anterior voltando o épico para `planning` (se já aprovado/executando) sem apagar cards existentes.

### CA03 - Detecção de alterações fora do escopo e consulta de versões
- **Dado** o fechamento de uma rodada de revisão em que o agente alterou uma decisão que não estava marcada para revisão,
- **Quando** a resposta é aplicada,
- **Então** essa decisão exibe o marcador `"alterada nesta rodada"` e o diff comparativo (`DecisionDiff`), além de manter todo o histórico de versões acessível em `GET .../decisions/{key}/versions`.

## 5. Regras e Restrições de Negócio
- **RN01:** Toda decisão técnica ativa deve referenciar ao menos um requisito (`RF-NN`/`RNF-NN`/`US-NN`) ou marcar `cross_cutting = true`.
- **RN02:** O agente do estágio `technical` deve ser estritamente somente leitura (`can_write = false`) e sem comando customizado para preservar `--resume`.
- **RN03:** Em caso de reconfirmação de PRD (`US018`/`US019`), o técnico anterior é arquivado logicamente (`archived_at`) preservando unicidade e histórico crescente de `technical_revision`.
- **RN04:** Os repositórios impactados ficam gravados por versão em `tech_decision_versions.repository_ids` (preservando o histórico entre rodadas). Na interface, cada decisão, versão do histórico e diff exibe chips com o rótulo do repositório, `"<rótulo> (desvinculado)"` quando o vínculo foi removido depois, ou `"Projeto"` quando a decisão é conceitual (lista vazia).

## 6. Cenários de Borda e Segurança
- **CB01 - Concorrência otimista em revisão (`409 technical_changed`):** Evita sobrescrever decisões baseando-se em revisão antiga e oferece botão **Recarregar** na UI.
- **CB02 - Produto em revisão (`409 product_in_review`):** Bloqueia ações técnicas até a confirmação do novo PRD.
- **CB03 - Máquina de estados da rodada (`409 round_open` / `409 round_not_open` / `409 technical_started`):** Garante apenas uma rodada aberta por vez.
- **CB04 - Fallback automático no refinamento técnico (protocolo v22):** Turnos técnicos (`chat` e `tech_close`) seguem o mesmo contrato de `DISCOVER_DISPATCH` no protocolo 22, com aviso compacto via `GET /api/v1/ideas/{idea_id}/turn-fallbacks` e logs redigidos sob demanda via `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs` (sem alterar o MCP nem o Relatório do épico).

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Start/chat/close/review ponta a ponta, avaliação por decisão, flag fora de escopo com `DecisionDiff`, retorno a `planning` preservando cards e controle de concorrência.
- **Referências no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epic_technical.py`, `backend/app/models/tech_decision.py`, `backend/alembic/versions/0052_tech_decision_repositories.py`, `runner/agentic_runner/executor.py`, `frontend/src/components/epic/TechnicalTab.tsx`, `frontend/src/components/epic/DecisionRow.tsx`, `frontend/src/components/epic/DecisionDiff.tsx`, `frontend/src/components/epic/RepositoryChips.tsx`.
- **Specs e ADRs Associados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/a9894e58-D8-arquivar-o-tecnico-preservando-a-unicida.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/3d2a411e-D2-execucao-do-fallback-em-discover-e-refin.md`, `docs/adr/3d2a411e-D6-endpoints-rest-dedicados-de-fallback-e-l.md`.
