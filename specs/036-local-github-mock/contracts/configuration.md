# Contract: Configuração e Variáveis de Ambiente

**Feature**: [spec.md](../spec.md) | **Research**: [research.md](../research.md)

## 1. Novas Variáveis em `Settings` (`backend/app/core/config.py`)

Todas as variáveis utilizam o prefixo `AGENTIC_` existente:

- **`AGENTIC_MOCK_GITHUB`** (`bool`, padrão: `false`)
  - Habilita o simulador local do GitHub em `/_mock/github` e redireciona `github_client.py` para ele.
  - **Regra de segurança obrigatória**: quando `true`, `urlsplit(AGENTIC_PUBLIC_URL).hostname` **deve** pertencer a `{"localhost", "127.0.0.1", "::1"}`. Qualquer outro host (como `https://minha-app.onrender.com`, `192.168.1.10`, `0.0.0.0` ou domínio de túnel) levanta `ValidationError` na inicialização da aplicação.
- **`AGENTIC_MOCK_GITHUB_EMAIL`** (`str | None`, padrão: `None`)
  - Opcional. Quando informado, é normalizado (`strip().lower()`) e validado como endereço contendo `@`. Define qual email será retornado por `GET /user/emails` no simulador (permitindo autenticar-se localmente como um usuário `member` ou testar recusas). Quando omitido, o simulador representa o administrador raiz (`User.is_root == True`, com fallback para `AGENTIC_ROOT_ADMIN_EMAIL`).
- **`AGENTIC_MOCK_GITHUB_FIXTURE`** (`str | None`, padrão: `None`)
  - Opcional. Caminho para um arquivo JSON local seguindo o schema `MockGitHubFixture` ([data-model.md](../data-model.md)).
  - Quando `AGENTIC_MOCK_GITHUB=true` e `AGENTIC_MOCK_GITHUB_FIXTURE` estiver preenchido, o arquivo é lido e validado na inicialização das `Settings`; arquivo inexistente, JSON inválido ou schema inválido aborta a subida com mensagem explícita. Quando `AGENTIC_MOCK_GITHUB=false`, a variável é ignorada.

## 2. Variáveis Existentes

- **Nenhuma variável atual deixa de ser obrigatória**: `AGENTIC_PUBLIC_URL`, `AGENTIC_ROOT_ADMIN_EMAIL`, `AGENTIC_GITHUB_CLIENT_ID`, `AGENTIC_GITHUB_CLIENT_SECRET`, `AGENTIC_GITHUB_APP_SLUG` e `AGENTIC_TOKEN_ENCRYPTION_KEY` mantêm exatamente suas validações atuais.
- **`render.yaml`**: não recebe `AGENTIC_MOCK_GITHUB` (permanece `false` por padrão em produção e protegido pela trava de `AGENTIC_PUBLIC_URL`).
- **`backend/.env.example`**: documenta `# AGENTIC_MOCK_GITHUB=true`, `# AGENTIC_MOCK_GITHUB_EMAIL=` e `# AGENTIC_MOCK_GITHUB_FIXTURE=` comentados na seção de desenvolvimento local.

## 3. Proxy de Desenvolvimento Frontend (`frontend/vite.config.ts`)

- Adiciona `'/_mock': 'http://localhost:8000'` em `server.proxy`, mantendo o redirecionamento `http://localhost:5173/_mock/github/login/oauth/authorize` na mesma origem local durante o `pnpm dev`.

## 4. Observabilidade e Logs

- Na criação da aplicação (`create_app()`), quando `settings.mock_github` for `True`, emite log `WARNING`:
  `"Local GitHub mock is ENABLED at /_mock/github (for local development/AI automation only)"`.
- `RedactOAuthCallback` redige query strings tanto em `/api/v1/auth/github/callback?` quanto em `/_mock/github/login/oauth/authorize?`.
