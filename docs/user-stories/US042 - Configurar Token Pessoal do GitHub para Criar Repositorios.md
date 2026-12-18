# US042 - Configurar Token Pessoal do GitHub para Criar Repositórios

## 1. Identificação e Enquadramento
- **ID:** US042
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/settings/tokens#github-pat`, seção **Token pessoal do GitHub**), API REST (`GET/PUT/DELETE /api/v1/me/github-pat`)
- **Casos de Uso Relacionados:** [UC040](../use-cases/UC040%20-%20Gerenciar%20Token%20Pessoal%20do%20GitHub%20do%20Usuario.md), [UC005](../use-cases/UC005%20-%20Gerenciar%20Tokens%20de%20Acesso%20Pessoais.md)

## 2. História de Usuário
> **Como** usuário autenticado que quer criar repositórios na própria conta GitHub,
> **Quero** cadastrar, substituir, consultar o status e remover meu Personal Access Token do GitHub,
> **Para que** a criação de projetos por template funcione na minha conta pessoal com o token armazenado de forma segura, sem nunca reexibir o segredo e sem expô-lo a clientes MCP ou tokens da plataforma.

## 3. Contexto e Motivação
- A criação de repositórios na conta pessoal usa um PAT do usuário, separado do OAuth do GitHub App e dos Tokens de Acesso Pessoais do Agentic Dev (`agd_pat_...`) (D2, UC005).
- O token precisa ser write-only e cifrado em repouso, com validação de identidade e escopo no momento do cadastro, porque o mesmo token também pode ser usado por um GitHub App ou por outra conta (D2).
- Tokens Fine-grained permitem validar a identidade na hora do cadastro, mas só têm as permissões aplicadas pelo GitHub no uso; por isso a UI orienta a permissão **Administration (Read and write)**.
- O cadastro de um PAT Classic exige os escopos `repo` e `delete_repo`: o primeiro cria o repositório e o segundo permite que o rollback de uma criação que falhou execute `DELETE /repos/{owner}/{repo}`. Quando a compensação não é possível (por exemplo, PAT Fine-grained sem permissão de administração), ela é best effort e a resposta original informa o repositório remanescente (`repository_leftover`), em vez de esconder o órfão.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Cadastrar um PAT Classic válido
- **Dado** um usuário autenticado por sessão web e um PAT Classic com os escopos `repo` e `delete_repo` da própria conta,
- **Quando** cola o token na seção **Token pessoal do GitHub** e aciona **Salvar token**,
- **Então** o backend valida o token em `GET /user`, confirma a identidade e os escopos, cifra o valor, persiste em `user_github_pats` e responde `200` com os metadados; a UI passa a exibir **Configurado**, tipo `Classic`, conta e escopos, e o campo é limpo.

### CA02 - Cadastrar um PAT Fine-grained
- **Dado** um PAT Fine-grained com permissão **Administration (Read and write)** nos repositórios desejados,
- **Quando** o usuário o salva,
- **Então** o backend aceita o token sem escopos declarados no cabeçalho, registra a conta e o tipo `fine-grained` e a UI exibe os escopos como "Nenhum escopo declarado"; as permissões são aplicadas pelo GitHub no momento da criação do repositório.

### CA03 - Substituir e remover o token com segurança
- **Dado** um PAT já configurado,
- **Quando** o usuário envia um novo token (substituição) ou confirma **Remover token**,
- **Então** a substituição sobrescreve o valor anterior após as mesmas validações e a remoção executa `DELETE /api/v1/me/github-pat` (idempotente, `204`) e volta o status para **Não configurado**, deixando claro que a criação na conta pessoal deixa de funcionar até novo cadastro.

### CA04 - Recusar token inválido, de outra conta ou sem escopo
- **Dado** um token inexistente/expirado, pertencente a outra conta GitHub ou Classic sem os escopos obrigatórios (`repo` e `delete_repo`),
- **Quando** o usuário tenta salvá-lo,
- **Então** o backend responde `422 github_pat_invalid` com mensagem acionável, não altera o PAT anterior e nunca repete o valor do token na resposta.

## 5. Regras e Restrições de Negócio
- **RN01:** O PAT é write-only e cifrado em repouso com Fernet; a API retorna apenas `configured`, `token_type`, `github_login`, `scopes` e `updated_at`.
- **RN02:** A gestão é session-only: `Authorization: Bearer` é recusado em `/api/v1/me/github-pat`; tokens `agd_pat_` e clientes MCP não leem nem alteram o PAT.
- **RN03:** O token precisa pertencer à conta GitHub do usuário autenticado; PAT Classic exige os escopos `repo` e `delete_repo` (criação e remoção automática de um repositório órfão) e Fine-grained é aceito sem escopos declarados.
- **RN04:** A remoção é idempotente e a desativação do usuário limpa o PAT armazenado.
- **RN05:** O PAT do GitHub é distinto dos Tokens de Acesso Pessoais do Agentic Dev (UC005); não compartilham tabela, rota ou escopo.

## 6. Cenários de Borda e Segurança
- **CB01 - Acesso por token Bearer:** Requisições com `Authorization: Bearer` são recusadas com `401 unauthenticated`, reproduzindo a fronteira session-only (não há `403` nessa rota).
- **CB02 - GitHub indisponível:** `503 github_unavailable` informa a indisponibilidade e preserva o token anterior.
- **CB03 - Remoção sem token:** A segunda chamada de `DELETE` continua `204`, sem erro.
- **CB04 - Criação sem PAT:** Ao tentar criar um projeto na conta pessoal sem token, a criação retorna `409 github_pat_required` e a UI oferece o atalho **Configurar token pessoal** para esta seção.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Cadastro/substituição/remoção do PAT com validação de identidade e escopo, armazenamento cifrado, respostas somente com metadados, fronteira session-only e status refletido no seletor de donos.
- **Referências no Código:** `backend/app/api/v1/github_pat.py`, `backend/app/services/github_pat.py`, `backend/app/schemas/github_pat.py`, `backend/app/models/github_pat.py`, `backend/app/core/crypto.py`, `backend/app/services/github_auth.py`, `frontend/src/components/tokens/GitHubPatSection.tsx`, `frontend/src/hooks/useGitHubPat.ts`, `frontend/src/pages/TokensPage.tsx`, `frontend/src/components/templates/OwnerSelector.tsx`.
- **Specs e ADRs Associados:** `docs/adr/449a84ee-D2-tabela-dedicada-user-github-pats-rota-se.md`, `docs/adr/449a84ee-D3-endpoint-unificado-de-donos-get-api-v1-g.md`.
