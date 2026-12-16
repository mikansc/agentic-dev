# UC005 - Gerenciar Tokens de Acesso Pessoais

## 1. Visão Geral
- **ID:** UC005
- **Domínio:** Autenticação, Usuários e Auditoria
- **Objetivo:** Permitir que cada usuário autenticado emita, liste e revogue seus próprios Tokens de Acesso Pessoais (`agd_pat_...`) com escopo mínimo (`read`, `write` ou `runner`) para integração via API/Swagger, servidor MCP ou Local Runner. A gestão do token pessoal do GitHub usada na criação de repositórios da conta pessoal é um fluxo separado, coberto por [UC040](./UC040%20-%20Gerenciar%20Token%20Pessoal%20do%20GitHub%20do%20Usuario.md).
- **Superfícies de Acesso:** Interface Web (`/settings/tokens`), API REST (`GET /api/v1/tokens`, `POST /api/v1/tokens`, `DELETE /api/v1/tokens/{token_id}`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (qualquer papel ativo).
- **Atores Secundários:** ConnectionManager WebSocket (para desconexão imediata de runners ligados a token revogado).
- **Pré-condições de Permissão:** As rotas `/api/v1/tokens*` exigem exclusivamente sessão web autenticada (`CookieAuth`); tokens pessoais nunca podem listar, criar ou revogar outros tokens.

## 3. Pré-condições
- Usuário está autenticado via sessão web em `/settings/tokens`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Na emissão: token gerado com prefixo `agd_pat_...`, hash salvo em `personal_access_tokens` e valor em texto claro retornado **uma única vez** na resposta `201 Created`.
  - Na revogação: `revoked_at` preenchido; se o token tiver escopo `runner`, qualquer sessão `/ws/runners` conectada com ele é imediatamente desconectada.
- **Em caso de falha:**
  - Nenhuma alteração persistida no banco.

## 5. Fluxo Principal
1. O usuário abre **Configurações → Tokens de acesso** (`/settings/tokens`), que lista todos os tokens do próprio usuário (ativos, revogados e expirados, mais recentes primeiro) via `GET /api/v1/tokens`.
2. O usuário clica em **Gerar token**, preenche nome único entre tokens ativos, escolhe o escopo (`read`, `write` ou `runner`) e a validade (`30` dias padrão, `90` dias ou sem expiração) e confirma.
3. O frontend envia `POST /api/v1/tokens`.
4. O backend verifica unicidade do nome entre tokens ativos do usuário, gera token `agd_pat_...`, calcula hash SHA-256 (`token_hash`) e prefixo visível (`token_prefix`), grava em `personal_access_tokens` e retorna `201 Created` (`PersonalTokenIssued`) contendo o segredo em texto claro.
5. O frontend abre `TokenRevealDialog` exibindo o token uma única vez com opção de cópia; ao fechar o diálogo, a cópia em memória é descartada.
6. Para revogar um token, o usuário aciona **Revogar** no item desejado e confirma em `RevokeTokenDialog`, disparando `DELETE /api/v1/tokens/{token_id}`.
7. O backend confirma que `token.owner_id == user.id`, grava `revoked_at = utcnow()` (idempotente), desconecta runners que estejam utilizando o token (`manager.disconnect_token`) e responde `204 No Content`.

## 6. Fluxos Alternativos
- **FA01 - Revogação idempotente:**
  1. Chamar `DELETE /api/v1/tokens/{token_id}` em um token já revogado do mesmo usuário retorna `204 No Content` sem erro.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `401 / 403` | Tentativa de chamar `/api/v1/tokens*` usando token Bearer em vez de sessão web | Recusado pelo `AuthMiddleware`; tokens não gerenciam tokens. |
| `404 not_found` | `token_id` inexistente ou pertencente a outro usuário | Retorna `404` sem revelar existência de tokens de terceiros. |
| `409 conflict` | Nome já usado por outro token ativo do mesmo usuário | Recusa emissão indicando conflito no campo `name`. |
| `422 validation_error` | Nome vazio, escopo inválido ou validade inválida | Retorna erro de validação do schema. |

## 8. Regras de Negócio
- **RN01:** O valor completo do token (`agd_pat_...`) nunca é armazenado em texto claro no banco de dados nem reexibido após o modal de criação.
- **RN02:** Token de escopo `read` só executa métodos `GET`, `HEAD` e `OPTIONS` na API REST e leituras no MCP; alterações retornam erro de permissão.
- **RN03:** Token de escopo `write` herda exatamente as permissões do usuário dono (nunca concede acesso administrativo a membros).
- **RN04:** Token de escopo `runner` é aceito apenas em `GET /api/v1/runner/whoami` e `/ws/runners`; qualquer outra rota REST ou `/mcp` recusa com `403 runner_scope_not_allowed`.
- **RN05:** Tokens expirados não podem autenticar e runners conectados com tokens que expiram são desconectados no próximo ciclo de `heartbeat_monitor`.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/tokens`, `POST /api/v1/tokens`, `DELETE /api/v1/tokens/{token_id}`, `GET /api/v1/runner/whoami`.
- **Modelos / Tabelas Principais:** `personal_access_tokens` (`TokenScope`).
- **Arquivos de Referência no Código:** `backend/app/api/v1/tokens.py`, `backend/app/services/personal_tokens.py`, `backend/app/schemas/personal_token.py`, `backend/app/core/auth.py`, `frontend/src/pages/TokensPage.tsx`, `frontend/src/components/tokens/`.
- **Specs e ADRs Relacionados:** `specs/010-agentic-dev-mcp-server/spec.md`, `specs/010-agentic-dev-mcp-server/adr-0007-personal-access-tokens.md`, `docs/adr/07dacfbb-D3-token-de-runner-como-escopo-de-personala.md`, `docs/adr/449a84ee-D2-tabela-dedicada-user-github-pats-rota-se.md`.
