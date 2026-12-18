# UC040 - Gerenciar Token Pessoal do GitHub do Usuário

## 1. Visão Geral
- **ID:** UC040
- **Domínio:** Autenticação, Usuários e Auditoria
- **Objetivo:** Permitir que cada usuário cadastre, substitua, consulte o status e remova seu Personal Access Token (PAT) do GitHub, usado para criar repositórios na própria conta durante a criação de projetos por template, mantendo o valor cifrado em repouso e nunca o exibindo após salvo.
- **Superfícies de Acesso:** Interface Web (`/settings/tokens#github-pat`, seção **Token pessoal do GitHub**), API REST (`GET/PUT/DELETE /api/v1/me/github-pat`). Não exposto no MCP.

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador) que precise criar repositórios na conta pessoal.
- **Atores Secundários:** API do GitHub (`GET /user` para validar identidade, tipo de token e escopos), cifra Fernet (`app.core.crypto`), banco de dados da instância.
- **Pré-condições de Permissão:**
  - As rotas `/api/v1/me/github-pat` exigem **exclusivamente sessão web por cookie**; o `AuthMiddleware` recusa `Authorization: Bearer` nesse caminho.
  - Tokens pessoais do Agentic Dev (`agd_pat_...`) e tokens de runner não gerenciam nem leem o PAT do GitHub.
  - O PAT pertence ao próprio usuário: a validação exige que a identidade retornada pelo GitHub coincida com a conta autenticada.

## 3. Pré-condições
- Usuário autenticado via sessão web em `/settings/tokens`.
- O usuário possui um PAT Classic com os escopos `repo` e `delete_repo` (o primeiro cria o repositório; o segundo permite remover automaticamente um repositório cujo projeto não pôde ser cadastrado) ou um PAT Fine-grained com permissão **Administration (Read and write)** nos repositórios desejados.
- Para substituir ou remover, pode existir um PAT previamente configurado.

## 4. Pós-condições
- **Em caso de sucesso:**
  - `PUT`: token validado no GitHub, cifrado com Fernet e persistido na coluna `token_encrypted` de `user_github_pats` (`user_id`, `token_encrypted`, `token_type`, `github_login`, `scopes`, `updated_at`), substituindo o anterior quando existir.
  - `GET`: retorna apenas metadados (`configured`, `token_type`, `github_login`, `scopes`, `updated_at`), nunca o valor do token.
  - `DELETE`: linha removida (ou ausente) e resposta `204 No Content`; a criação de repositórios na conta pessoal deixa de funcionar até novo cadastro.
- **Em caso de falha:**
  - Nenhuma alteração no PAT armazenado: validação, identidade e escopo são verificados antes da escrita.
  - Mensagens de erro nunca repetem o valor do token.

## 5. Fluxo Principal
1. O usuário abre **Configurações → Tokens de acesso** (`/settings/tokens`) e localiza a seção **Token pessoal do GitHub** (`#github-pat`).
2. O frontend consulta `GET /api/v1/me/github-pat` e exibe o status: **Configurado** (com tipo Classic/Fine-grained, conta do GitHub, escopos e data de atualização) ou **Não configurado**.
3. O usuário cola o token no campo do tipo senha e aciona **Salvar token** (ou **Substituir token** quando já existe).
4. O frontend envia `PUT /api/v1/me/github-pat` com `{token}` (1 a 500 caracteres, sem espaços nas extremidades).
5. O backend chama `GET /user` no GitHub com o token informado para obter a identidade, o tipo (`classic`/`fine-grained`) e os escopos declarados.
6. O backend confirma que o token pertence à mesma conta GitHub do usuário autenticado (`github_id` ou `github_login`) e, para token Classic, que os escopos `repo` e `delete_repo` estão presentes.
7. O backend cifra o valor com Fernet, grava/substitui a linha em `user_github_pats`, atualiza `updated_at` e responde `200 OK` com os metadados.
8. O frontend limpa o campo e recarrega o status; a conta pessoal passa a aparecer com o selo **PAT configurado** no seletor de donos da criação por template.
9. Para remover, o usuário aciona **Remover token**, confirma no diálogo e o frontend envia `DELETE /api/v1/me/github-pat`; o backend remove a linha e responde `204 No Content`.

## 6. Fluxos Alternativos
- **FA01 - Substituição de token:**
  1. Com um PAT já configurado, o formulário exibe **Novo token pessoal do GitHub** e **Substituir token**; o novo valor passa pelas mesmas validações e sobrescreve o anterior.
- **FA02 - PAT Fine-grained sem cabeçalho de escopos:**
  1. Tokens Fine-grained não enviam `X-OAuth-Scopes`; o backend registra a lista de escopos vazia e a validação de permissões ocorre apenas no uso do token pelo GitHub (D2).
- **FA03 - Remoção idempotente:**
  1. Chamar `DELETE /api/v1/me/github-pat` sem PAT configurado retorna `204 No Content`, sem erro.
- **FA04 - Estado no seletor de donos:**
  1. `GET /api/v1/github/owners` lê o status do PAT e devolve `personal.pat_configured`/`pat_updated_at`, exibindo **PAT configurado** ou **PAT não configurado** na criação por template (UC039).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `401 unauthenticated` | Tentativa de acessar `/api/v1/me/github-pat` com token Bearer ou cookie inválido | Recusado pelo `AuthMiddleware`; a rota só aceita sessão web por cookie e não há cenário de `403` nessa fronteira. |
| `422 github_pat_invalid` | Token inexistente/expirado, copiado incompleto, de outra conta GitHub ou Classic sem os escopos obrigatórios `repo` e `delete_repo` | Retorna mensagem acionável sem repetir o valor e preserva o PAT anterior. |
| `422 validation_error` | Token vazio, com mais de 500 caracteres ou campo extra no corpo | Rejeita o payload pelo schema (`extra = "forbid"`). |
| `404 not_found` | Usuário autenticado não encontrado na base | Retorna "User not found" sem gravar token. |
| `503 github_unavailable` | Falha ou rate limit ao validar o token em `GET /user` | Informa indisponibilidade temporária e não altera o PAT armazenado. |

## 8. Regras de Negócio
- **RN01:** O valor do PAT é write-only: nunca é retornado pela API, nunca aparece em logs e nunca é repetido em mensagens de erro; apenas metadados são expostos.
- **RN02:** O PAT é armazenado cifrado em repouso com Fernet (`app.core.crypto`), em tabela dedicada `user_github_pats`, desacoplada do ciclo de vida de `github_authorizations` (D2).
- **RN03:** O token precisa pertencer à conta GitHub do usuário autenticado; a comparação usa `users.github_id` e, quando ausente, `users.github_login` (case-insensitive).
- **RN04:** PAT Classic precisa declarar os escopos `repo` e `delete_repo`; PAT Fine-grained é aceito sem escopos no cabeçalho, cabendo ao GitHub aplicar as permissões no momento do uso.
- **RN05:** A gestão do PAT é session-only: `Authorization: Bearer` é recusado no caminho `/api/v1/me/github-pat`, impedindo que tokens `agd_pat_` ou clientes MCP manipulem o segredo.
- **RN06:** A remoção é idempotente e a desativação do usuário limpa o PAT (`users.deactivate()`).
- **RN07:** O PAT do GitHub é distinto dos Tokens de Acesso Pessoais do Agentic Dev (`agd_pat_...`) gerenciados em UC005; os dois fluxos não compartilham tabela, rota ou escopo.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/me/github-pat`, `PUT /api/v1/me/github-pat`, `DELETE /api/v1/me/github-pat`, `GET /api/v1/github/owners`.
- **Modelos / Tabelas Principais:** `user_github_pats` (`user_id` PK/FK, `token_encrypted`, `token_type`, `github_login`, `scopes`, `updated_at`; o atributo `token_enc` do modelo mapeia a coluna física `token_encrypted`), `users`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/github_pat.py`, `backend/app/services/github_pat.py`, `backend/app/schemas/github_pat.py`, `backend/app/models/github_pat.py`, `backend/app/core/crypto.py`, `backend/app/services/github_auth.py`, `frontend/src/components/tokens/GitHubPatSection.tsx`, `frontend/src/hooks/useGitHubPat.ts`, `frontend/src/pages/TokensPage.tsx`.
- **Specs e ADRs Relacionados:** `docs/adr/449a84ee-D2-tabela-dedicada-user-github-pats-rota-se.md`, `docs/adr/449a84ee-D3-endpoint-unificado-de-donos-get-api-v1-g.md`.
