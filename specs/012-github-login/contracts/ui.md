# Contrato: interface

**Feature**: [../spec.md](../spec.md)

## Rotas

| Rota | Quem | Conteúdo |
|---|---|---|
| `/login` | público | logo/nome da instância, botão "Entrar com GitHub" (→ `/api/v1/auth/github/login?next=<from>`), mensagem de erro por `?error=` |
| `/settings/users` | `users.manage` | lista de usuários, formulário de cadastro, ações por linha, aba "Auditoria" |
| demais | sessão válida | inalteradas |

**Guarda de rota**: o app consulta `/me`. 401 → `navigate('/login?next=<rota atual>')`. Um interceptor do axios
faz o mesmo para qualquer 401 durante o uso (sessão expirada no meio do uso). Em `/login`, com sessão válida →
redireciona para `next` ou `/`.

## Mensagens de `/login?error=`

| `error` | Mensagem |
|---|---|
| `email_not_authorized` | Seu email do GitHub não está autorizado. Peça acesso a um administrador. |
| `user_disabled` | Sua conta está desativada. Fale com um administrador. |
| `github_account_mismatch` | Este email já está vinculado a outra conta do GitHub. Entre com a conta original ou fale com um administrador. |
| `multiple_matches` | Há mais de um cadastro para esta conta GitHub. Procure um administrador. |
| `cancelled` | Login cancelado. |
| `state_invalid` | O login expirou ou é inválido. Tente de novo. |
| `github_error` | Não foi possível falar com o GitHub agora. Tente de novo em instantes. |

## Barra superior

Avatar e login do GitHub do usuário; menu com "Tokens de acesso", "Usuários" (se `users.manage`) e "Sair"
(`POST /auth/logout` → `/login`).

## `/settings/users`

- Tabela: avatar, nome/login, email, papel, status (badge: Pendente/Ativo/Desativado), cadastrado por, último
  login. Root marcado com "root".
- "Cadastrar usuário": email + papel. Erro de duplicidade inline.
- Ações por linha: alterar papel (oculto para o root), editar email (só pendentes), desativar (com confirmação;
  oculto para o root e para si mesmo), reativar.
- Aba "Auditoria": lista paginada (data, tipo em português, ator, alvo, conta GitHub e motivo nas recusas).
- Texto de ajuda: "O sistema não envia email. Avise a pessoa para entrar com o GitHub usando este email."

## Criação de projeto (`ProjectForm`) e configurações do projeto

- O campo de texto "URL do repositório" é substituído por **RepoPicker**: lista com busca por nome, badge
  privado, botão "Atualizar" e link "Não encontrou? Instale ou configure o app no GitHub" (`install_url`, nova
  aba).
- Escolher um repositório preenche também a branch padrão (editável).
- `409 github_authorization_required` → estado "Reautorize o GitHub" com botão (→ login com `next` = página
  atual). `503` → erro com "Tentar de novo".
- Nas configurações do projeto o repositório continua **somente leitura** (como hoje); a verificação de
  `PATCH /projects/{id}` com `repo_url` protege apenas a API/MCP.

## Aviso de acesso no projeto

`ProjectLayout` consulta `/projects/{id}/repository-access`; com `denied`, mostra um banner não bloqueante:
"Você não tem acesso a este repositório no GitHub." `granted` e `unknown` não mostram nada.

## Autoria legada

Onde a interface mostra quem arquivou/excluiu uma entrega: `legacy: true` → `"<nome> (legado)"`.
