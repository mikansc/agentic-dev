# US006 - Gerenciar Tokens de Acesso Pessoais por Escopo

## 1. Identificação e Enquadramento
- **ID:** US006
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/settings/tokens`), API REST (`GET /api/v1/tokens`, `POST /api/v1/tokens`, `DELETE /api/v1/tokens/{token_id}`)
- **Casos de Uso Relacionados:** [UC005](../use-cases/UC005%20-%20Gerenciar%20Tokens%20de%20Acesso%20Pessoais.md)

## 2. História de Usuário
> **Como** usuário autenticado (membro ou administrador),
> **Quero** gerar e revogar meus próprios tokens de acesso pessoais escolhendo escopo (`read`, `write` ou `runner`) e expiração,
> **Para que** eu conecte assistentes MCP, automações via API ou meu daemon Local Runner com princípio de privilégio mínimo e revogação instantânea.

## 3. Contexto e Motivação
- Tokens pessoais (`agd_pat_...`) permitem acesso programático fora do navegador (`specs/010`, `specs/011`, `specs/012`, `docs/adr/07dacfbb-D3`).
- Segregar escopos impede que um token de leitura faça mutações ou que um token de máquina Runner acesse a API de negócios e o servidor MCP.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Emissão de token com exibição única
- **Dado** um usuário autenticado por sessão web em `/settings/tokens`,
- **Quando** solicita **Gerar token** informando nome único entre tokens ativos, escopo (`read`, `write` ou `runner`) e validade (`30` dias padrão, `90` dias ou sem expiração),
- **Então** o backend gera `agd_pat_...`, armazena apenas o hash SHA-256 (`token_hash`) e prefixo (`token_prefix`), retorna `201 Created` e o diálogo `TokenRevealDialog` exibe o valor completo **uma única vez** para cópia.

### CA02 - Aplicação estrita do escopo do token
- **Dado** um token válido em uso por cliente REST, MCP ou Local Runner,
- **Quando** um token `read` tenta mutação (POST/PUT/PATCH/DELETE), um token `write` tenta ação administrativa sendo o dono `member`, ou um token `runner` tenta chamar `/api/v1/*` (exceto `/runner/whoami`) ou `/mcp`,
- **Então** o backend recusa com `403` (`403 runner_scope_not_allowed` no caso de escopo `runner` fora de suas rotas dedicadas).

### CA03 - Revogação imediata e desconexão de Runners
- **Dado** um token ativo listado em `/settings/tokens`,
- **Quando** o usuário confirma **Revogar** (`DELETE /api/v1/tokens/{token_id}`),
- **Então** `revoked_at` é preenchido e qualquer sessão WebSocket `/ws/runners` autenticada por aquele token é desconectada imediatamente via `manager.disconnect_token`.

## 5. Regras e Restrições de Negócio
- **RN01:** Rotas `/api/v1/tokens*` só aceitam sessão web por cookie (`CookieAuth`); tokens Bearer nunca podem listar, criar ou revogar outros tokens.
- **RN02:** O segredo completo jamais é salvo em texto claro no banco nem pode ser consultado novamente após fechar o modal de criação.
- **RN03:** Nomes devem ser únicos apenas entre tokens ativos do mesmo usuário (`409 conflict` em colisão).

## 6. Cenários de Borda e Segurança
- **CB01 - Isolamento entre usuários:** Tentar revogar `token_id` de outro usuário retorna `404 not_found` sem vazar existência.
- **CB02 - Revogação idempotente:** Chamar `DELETE` em token já revogado retorna `204 No Content`.
- **CB03 - Expiração durante conexão ativa do Runner:** Runners com token expirado são desconectados automaticamente no próximo ciclo do monitor de heartbeat.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Emissão one-shot, tabela com prefixo/escopo/status, revogação idempotente com derrubada de runner e enforcement de `read`/`write`/`runner`.
- **Referências no Código:** `backend/app/api/v1/tokens.py`, `backend/app/services/personal_tokens.py`, `backend/app/schemas/personal_token.py`, `backend/app/core/auth.py`, `frontend/src/pages/TokensPage.tsx`.
- **Specs e ADRs Associados:** `specs/010-agentic-dev-mcp-server/adr-0007-personal-access-tokens.md`, `specs/011-remote-mcp-endpoint/spec.md`, `docs/adr/07dacfbb-D3-token-de-runner-como-escopo-de-personala.md`.
