# Quickstart: Login via GitHub

**Feature**: [spec.md](spec.md) | Contratos: [contracts/](contracts/) | Data model: [data-model.md](data-model.md)

## 1. Criar os GitHub Apps

Em *GitHub → Settings → Developer settings → GitHub Apps → New GitHub App* (na conta ou na organização dona):

| Campo | Prod | Dev |
|---|---|---|
| Nome | `agentic-dev` | `agentic-dev (dev)` |
| Callback URL | `https://<instancia>.onrender.com/api/v1/auth/github/callback` | `http://localhost:5173/api/v1/auth/github/callback` |
| Expire user authorization tokens | ligado | ligado |
| Request user authorization during installation | desligado | desligado |
| Webhook | desligado | desligado |
| Permissões | Account → Email addresses: **Read**; Repository → Metadata: **Read**; Repository → Issues: **Read** | idem |

Anote o **Client ID**, gere um **Client secret** e anote o **slug** (`github.com/apps/<slug>`). Não é preciso
gerar private key. Instale o App nas contas/organizações cujos repositórios os projetos usarão.

Em um App que já existe, acrescente **Repository → Issues: Read**: cada instalação precisa aprovar a permissão
nova, e quem aprova é um administrador da instalação. O deploy não depende dessas aprovações; até lá, a modal
**Importar ideias** do Discover explica o que falta.

## 2. Variáveis de ambiente

```bash
AGENTIC_PUBLIC_URL=http://localhost:5173            # prod: https://<instancia>.onrender.com
AGENTIC_ROOT_ADMIN_EMAIL=voce@exemplo.com            # um email verificado da sua conta GitHub
AGENTIC_GITHUB_CLIENT_ID=Iv23...
AGENTIC_GITHUB_CLIENT_SECRET=...
AGENTIC_GITHUB_APP_SLUG=agentic-dev-dev
AGENTIC_TOKEN_ENCRYPTION_KEY=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
```

Remova `AGENTIC_BASIC_AUTH_USER`, `AGENTIC_BASIC_AUTH_PASSWORD`, `AGENTIC_ADMIN_USERS` e
`AGENTIC_LOCAL_USERNAME`.

## 3. Rodar localmente

```bash
cd backend && uv run alembic upgrade head && uv run uvicorn app.main:app --reload
cd frontend && npm run dev     # proxy de /api e /ws para :8000
```

Abra `http://localhost:5173`.

## Cenários de validação

| # | Passo | Esperado | Spec |
|---|---|---|---|
| 1 | Subir o backend sem `AGENTIC_ROOT_ADMIN_EMAIL` | processo não sobe; mensagem cita a variável | FR-007 |
| 2 | Subir com tudo configurado e banco vazio | `users` tem o root `admin`/`pending`; reiniciar não duplica | FR-005 |
| 3 | Abrir `/projects/...` sem sessão | vai para `/login?next=...` | FR-008 |
| 4 | Entrar com GitHub (conta do root) | volta à página pedida; root `active`; auditoria tem `account_linked` e `login` | US1, US3 |
| 5 | `curl -i $URL/api/v1/projects` | 401 `unauthenticated`, sem diálogo Basic | FR-035 |
| 6 | Em `/settings/users`, cadastrar o email de uma 2ª conta como `member` | aparece `Pendente` | US2 |
| 7 | Corrigir o email do pendente | aceita; após o 1º login da conta, email não é mais editável | FR-019a |
| 8 | Entrar com uma conta não cadastrada | mensagem "Seu email do GitHub não está autorizado…"; auditoria `login_refused` | FR-012 |
| 9 | Com a 2ª conta: abrir `/settings/users` e chamar `GET /api/v1/users` | página não aparece; API 403 | FR-024 |
| 10 | Como 2ª conta, gerar PAT e chamar `GET /api/v1/me` com ele | identidade da 2ª conta | US6 |
| 11 | Como root, desativar a 2ª conta | a aba dela cai no login na próxima ação; o PAT dá 401 | FR-021, SC-003 |
| 12 | Tentar desativar o root / a si mesmo | recusado | FR-006, FR-023 |
| 13 | Criar projeto | seletor lista os repos das instalações; sem campo de URL; projeto criado com URL canônica | US4 |
| 14 | `POST /api/v1/projects` (PAT) com repo fora das instalações | 403 `repo_access_denied` | FR-028 |
| 15 | Revogar o App em *GitHub → Settings → Applications* e abrir a criação de projeto | "Reautorize o GitHub"; sessão continua | FR-026, SC-008 |
| 16 | Abrir projeto cujo repo a conta não acessa | banner de aviso; projeto usável | US5 |
| 17 | `POST /api/v1/projects` com sessão e `Origin: https://evil.example` | 403 `origin_not_allowed` | FR-017 |
| 18 | Runner existente conectado | continua online após o deploy | FR-033 |
| 19 | Entrega arquivada antes da migração | autor exibido como "<nome> (legado)" | FR-033a |

## Testes automatizados

```bash
cd backend && uv run pytest && uv run mypy app
cd frontend && npm test && npm run typecheck
```

## Virada em produção (Render)

1. Criar o App de prod (passo 1) e instalá-lo.
2. Na Render: adicionar as variáveis novas e remover as antigas (o `render.yaml` atualizado já não as declara).
3. Deploy. A migração 0007 roda no boot e apaga os PATs antigos.
4. O root entra primeiro (cenário 4), cadastra os demais e avisa para regerarem os PATs do MCP.
