# US018 - Recomeçar Conversa ou Recuperar Turno Interrompido

## 1. Identificação e Enquadramento
- **ID:** US018
- **Épico / Domínio:** Discover de Ideias e PRD
- **Prioridade:** P2
- **Superfícies:** Interface Web (`IdeaChatPage`, `TechnicalTab`/`TechnicalChat` → `RestartDialog`), API REST (`POST /api/v1/ideas/{idea_id}/turns/{turn_id}/retry`, `POST /api/v1/ideas/{idea_id}/messages/{message_id}/retry`, `GET /api/v1/ideas/{idea_id}/messages/{message_id}/restart-preview`, `POST /api/v1/ideas/{idea_id}/messages/{message_id}/restart`), WebSocket (`DISCOVER_DISPATCH`, `DISCOVER_UPDATED`, `EPIC_UPDATED`)
- **Casos de Uso Relacionados:** [UC015](../use-cases/UC015%20-%20Refinar%20Ideia%20em%20Conversa%20com%20Perguntas%20Estruturadas.md), [UC016](../use-cases/UC016%20-%20Recomecar%20Conversa%20de%20Ideia%20ou%20Refinamento%20Tecnico.md)

## 2. História de Usuário
> **Como** membro conduzindo uma conversa de Discover ou de Refinamento Técnico,
> **Quero** reenviar o último turno interrompido/falho sem duplicar mensagens ou retroceder a conversa até uma resposta anterior após inspecionar seu impacto,
> **Para que** eu recupere falhas transitórias e corrija rumos errados do agente preservando histórico auditável de consumo e decisões.

## 3. Contexto e Motivação
- Conversas exploratórias podem tomar direções ruins ou sofrer falhas de execução; permitir retry limpo e retrocesso controlado com arquivamento lógico (`archived_at`) mantém a linha do tempo coerente sem perder auditoria (`docs/adr/a9894e58-*`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Retry do último turno falho ou interrompido
- **Dado** uma conversa cujo último turno `chat` terminou com falha ou cancelamento (mensagem em estado `failed`/`interrupted`),
- **Quando** o usuário aciona tentar novamente (`retry_turn` ou `retry_message`),
- **Então** o sistema arquiva eventual mensagem de erro anterior e redispara o turno sem duplicar a mensagem do usuário no histórico visível.

### CA01b - Nova tentativa do primeiro turno depois do início
- **Dado** uma ideia iniciada cujo primeiro turno falhou ao ser enviado ao Runner (a ideia fica `refining` com o texto, a linha de contexto e o turno em falha),
- **Quando** o usuário aciona **Tentar novamente** (`retry_turn_id` → `POST .../turns/{turn_id}/retry`),
- **Então** o mesmo turno de chat roda de novo sobre a mesma mensagem, no Runner de quem o disparou, com o `idea_context` da ideia, sem duplicar a linha de contexto lido nem a mensagem do usuário.

### CA02 - Preview exato de impacto antes de recomeçar (`RestartDialog`)
- **Dado** uma mensagem ativa de autor `agent` (`text` ou `questions`) e nenhum turno em andamento (`active_turn_id IS NULL`),
- **Quando** o usuário clica em **Recomeçar daqui**,
- **Então** `GET .../restart-preview` calcula e exibe quantas mensagens serão arquivadas (`messages_count`), se um rascunho de PRD será descartado (`draft_discarded`), se reabrirá o produto de um épico (`reopens_product`) e quantas rodadas/decisões técnicas serão revertidas (`rounds_reverted`, `decisions_reverted`).

### CA03 - Execução atômica do recomeço (Discover, Produto reaberto ou Técnico)
- **Dado** a confirmação do usuário em **Recomeçar**,
- **Quando** `POST .../restart` executa com Runner e acesso válidos,
- **Então** o sistema cria registro em `discover_restarts`, arquiva logicamente (`archived_at` + `restart_id`) a mensagem alvo e posteriores, zera `agent_session_id`, descarta rascunho/reverte rodadas conforme o escopo (ou marca `epic.product_review_at` mantendo PRD anterior visível) e despacha o novo turno a partir do gatilho original.

## 5. Regras e Restrições de Negócio
- **RN01:** Mensagens e rodadas descartadas nunca são apagadas fisicamente; são marcadas com `archived_at`, preservando todos os turnos e `usage_records`.
- **RN02:** Enquanto um épico está com `product_in_review = true`, o PRD aprovado atual permanece visível na aba Produto, mas ações técnicas e o arquivamento do épico ficam bloqueados até confirmação do novo PRD.
- **RN04:** A linha de contexto lido (`system`/`context`) não é arquivada por recomeço, reabertura do épico nem nova tentativa, e o `idea_context` volta ao agente em todo turno novo (`docs/adr/a3d8de89-D8`, `D9`).
- **RN03:** Recomeço não é permitido se o épico estiver arquivado, fora de `planning` ou com turno ativo (`409 epic_state` / `409 epic_archived` / `409 turn_in_progress`).

## 6. Cenários de Borda e Segurança
- **CB01 - Sem Runner online no momento do recomeço (`409 runner_offline`) ou Runner desatualizado numa ideia com contexto (`409 runner_outdated`):** A checagem ocorre antes de qualquer gravação, impedindo arquivamento órfão de mensagens; o mesmo vale para a nova tentativa.
- **CB03 - Ideia ainda aguardando (`409 idea_not_started`):** Não há resposta do agente nem turno a tentar de novo: reenvio, nova tentativa, preview e recomeço são recusados.
- **CB02 - Recomeço sobre resposta a mensagem de sistema técnica (`REVIEW_SCOPE`):** O gatilho reconstruído reutiliza exatamente a mensagem de sistema correspondente.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Retry sem duplicação, diálogo de preview fiel ao impacto real, arquivamento lógico via `discover_restarts`, reversão técnica e estado `product_in_review`.
- **Referências no Código:** `backend/app/api/v1/discover.py`, `backend/app/services/discover.py`, `backend/app/services/epic_technical.py`, `backend/app/models/discover_restart.py`, `frontend/src/components/discover/RestartDialog.tsx`, `backend/tests/test_discover_orchestration.py`.
- **Specs e ADRs Associados:** `docs/adr/a9894e58-D1-arquivamento-logico-por-archived-at-rest.md`, `docs/adr/a9894e58-D6-produto-em-revisao-como-coluna-epic-prod.md`, `docs/adr/a9894e58-D8-arquivar-o-tecnico-preservando-a-unicida.md`, `docs/adr/a3d8de89-D8-contexto-entregue-ao-agente-pelo-campo-i.md`, `docs/adr/a3d8de89-D9-mensagem-discreta-de-contexto-lido-como.md`.
