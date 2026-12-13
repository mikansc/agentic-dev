# US003 - Encerrar Sessão de Acesso com Segurança

## 1. Identificação e Enquadramento
- **ID:** US003
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P1
- **Superfícies:** Interface Web (menu `UserMenu` na barra superior → **Sair**), API REST (`POST /api/v1/auth/logout`)
- **Casos de Uso Relacionados:** [UC002](../use-cases/UC002%20-%20Encerrar%20Sessao%20de%20Usuario.md)

## 2. História de Usuário
> **Como** usuário autenticado na interface web,
> **Quero** encerrar minha sessão de navegação de forma explícita e segura,
> **Para que** meu cookie deixe de conceder acesso naquele navegador sem interromper meus tokens de automação ou máquinas de Runner.

## 3. Contexto e Motivação
- Em ambientes compartilhados ou alternância de contas durante testes, o usuário precisa encerrar a sessão web imediatamente com garantia de invalidação no servidor e proteção contra CSRF (`specs/012-github-login`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Logout bem-sucedido pelo menu do usuário
- **Dado** que o usuário está autenticado na interface web,
- **Quando** abre o menu do avatar na barra superior e clica em **Sair**,
- **Então** o frontend envia `POST /api/v1/auth/logout` com cabeçalho `Origin`, o servidor invalida o registro em `sessions`, grava o evento `logout` em `audit_events`, limpa o cookie de sessão via `Set-Cookie`, limpa o cache do cliente e redireciona para `/login`.

### CA02 - Proteção contra logout forçado por origem externa (CSRF)
- **Dado** uma requisição `POST /api/v1/auth/logout` autenticada por cookie com cabeçalho `Origin` ausente ou fora de `settings.allowed_origins`,
- **Quando** o middleware/endpoint valida a origem,
- **Então** a requisição é recusada com `403 forbidden` e a sessão permanece intacta.

### CA03 - Isolamento frente a tokens pessoais e Local Runners
- **Dado** que o usuário possui Personal Access Tokens ativos ou máquinas de Runner conectadas,
- **Quando** encerra a sessão do navegador,
- **Então** tokens pessoais e conexões `/ws/runners` permanecem ativos normalmente.

## 5. Regras e Restrições de Negócio
- **RN01:** O endpoint de logout é idempotente: se o cookie já tiver expirado ou sido removido, ainda retorna `204 No Content` limpando o cookie no cliente.
- **RN02:** Toda escrita autenticada por cookie exige cabeçalho `Origin` compatível com `AGENTIC_PUBLIC_URL` ou `AGENTIC_CORS_ORIGINS`.

## 6. Cenários de Borda e Segurança
- **CB01 - Falha transitória após disparo no frontend:** Mesmo se a resposta de rede falhar após tentativa de logout, a SPA limpa cache/queryClient local e redireciona para `/login`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Remoção do registro em `sessions`, auditoria `logout`, expiração de cookie e bloqueio de `Origin` inválida.
- **Referências no Código:** `backend/app/api/v1/auth.py`, `backend/app/services/auth_login.py`, `backend/app/services/sessions.py`, `backend/app/core/cookies.py`, `frontend/src/components/auth/UserMenu.tsx`.
- **Specs e ADRs Associados:** `specs/012-github-login/spec.md`, `specs/012-github-login/adr-0009-github-login.md`.
