# US020 - Descartar Ideia Inviável sem Poluir Backlog

## 1. Identificação e Enquadramento
- **ID:** US020
- **Épico / Domínio:** Discover de Ideias e PRD
- **Prioridade:** P3
- **Superfícies:** Interface Web (`IdeaSideCard` → **Descartar ideia**, `IdeaChatPage`), API REST (`POST /api/v1/ideas/{idea_id}/discard`), MCP (`discard_idea` com `confirm=true`), WebSocket (`DISCOVER_UPDATED`)
- **Casos de Uso Relacionados:** [UC018](../use-cases/UC018%20-%20Descartar%20Ideia%20em%20Refinamento.md)

## 2. História de Usuário
> **Como** membro avaliando ideias no Discover,
> **Quero** descartar explicitamente uma ideia que não seguirá adiante após confirmação, tornando seu chat somente leitura,
> **Para que** o filtro de ideias em andamento fique limpo sem apagar o histórico de raciocínio e tokens já consumidos.

## 3. Contexto e Motivação
- Nem toda exploração vira épico; descartar de forma irreversível preserva rastreabilidade de custo e decisões passadas sem manter a ideia ativa em `refining` (`specs/019`, `docs/adr/a9894e58-D6`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Descarte irreversível com confirmação explícita
- **Dado** uma ideia de produto avulsa (`kind = "product"`, `epic_id IS NULL`) em `status = "awaiting"` (registrada, sem agente acionado) ou `"refining"` e sem turno ativo,
- **Quando** o usuário aciona **Descartar** e confirma (para ideia aguardando, o diálogo informa que ela ainda não foi enviada ao agente; ou chama MCP `discard_idea` com `confirm=true`),
- **Então** o sistema atualiza `status = "discarded"` e `discarded_at`, emite `DISCOVER_UPDATED` e substitui a entrada do chat pelo aviso somente leitura `"Ideia descartada: a conversa fica disponível somente para leitura."`.

### CA02 - Proteção contra bloqueio de épico em revisão de produto
- **Dado** uma ideia vinculada a um épico cujo produto foi reaberto (`epic_id != null`),
- **Quando** o usuário tenta descartá-la,
- **Então** o backend recusa com `409 epic_state` explicando que uma ideia reaberta de um épico precisa ter um novo PRD confirmado.

### CA03 - Descartar na espera, sem acionar o agente
- **Dado** uma ideia em **Aguardando refinamento** (registrada, com ou sem contexto preparado), sem agente de Discover ou Runner configurados ou não,
- **Quando** o usuário aciona **Descartar** e confirma,
- **Então** a ideia é descartada sem criar mensagem nem turno e sem acionar agente ou Runner, o texto e o contexto continuam legíveis somente para leitura, e iniciar, editar ou anexar depois respondem `409 idea_not_refining`; quem estava com a confirmação de **Iniciar refinamento** aberta vê o aviso de que a ideia foi descartada.

## 5. Regras e Restrições de Negócio
- **RN01:** Descarte é permanente e irreversível; todo o histórico de mensagens e `usage_records` permanece preservado somente para leitura.
- **RN02:** Pelo servidor MCP, `discard_idea` só executa quando `confirm=true` é passado explicitamente após confirmação com o usuário.

## 6. Cenários de Borda e Segurança
- **CB01 - Turno ainda em execução (`409 turn_in_progress`):** Exige cancelar ou aguardar o turno antes do descarte.
- **CB02 - Ideia já fechada ou descartada (`409 idea_not_refining`) ou conversa técnica (`409 technical_conversation`):** Operação recusada preservando integridade.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Confirmação UI/MCP, transição para `discarded` somente leitura (inclusive a partir de `awaiting`, `backend/tests/test_discover_api.py::test_discard_an_awaiting_idea`), broadcast `DISCOVER_UPDATED` e proteção para reaberturas de épico.
- **Referências no Código:** `backend/app/api/v1/discover.py`, `backend/app/services/discover.py`, `frontend/src/components/discover/IdeaSideCard.tsx`, `mcp-server/agentic_mcp/tools/discover.py`.
- **Specs e ADRs Associados:** `specs/019-product-discover-flow/spec.md`, `docs/adr/a9894e58-D6-produto-em-revisao-como-coluna-epic-prod.md`, `docs/adr/a3d8de89-D1-estagio-awaiting-e-registro-sem-disparo.md`.
