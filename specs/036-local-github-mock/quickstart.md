# Quickstart: Validação do Simulador Local do GitHub

**Feature**: [spec.md](./spec.md) | **Contracts**: [mock-github-http.md](./contracts/mock-github-http.md), [configuration.md](./contracts/configuration.md)

## Pré-requisitos

- PostgreSQL local em execução (`docker compose up -d postgres`).
- Arquivo `backend/.env` configurado a partir de `backend/.env.example`, com `AGENTIC_PUBLIC_URL=http://localhost:5173`.

---

## Cenário 1: Login em 1 clique por Ferramenta de IA / Navegador Limpo

1. No `backend/.env`, habilite o simulador:
   ```dotenv
   AGENTIC_MOCK_GITHUB=true
   ```
2. Suba o backend e o frontend:
   ```bash
   cd backend && uv run alembic upgrade head && uv run uvicorn app.main:app --reload
   cd frontend && pnpm dev
   ```
3. Confirme no terminal do backend o aviso `WARNING` informando que o simulador local está ativo em `/_mock/github`.
4. Abra `http://localhost:5173` em uma janela anônima (ou via agente de navegador / Playwright):
   - A aplicação abre `/login`.
   - Clique em **"Entrar com GitHub"**.
   - **Resultado esperado**: redirecionamento imediato sem sair de `localhost:5173`, entrando na tela principal autenticado como o administrador raiz (ou como seu usuário já existente, preservando seus Local Runners e tokens).

---

## Cenário 2: Operação de Projetos, Agentes e Issues sem GitHub Externo

1. Autenticado pelo Cenário 1, abra um projeto já cadastrado:
   - Crie ou mova um card para disparar um agente (ou inicie uma conversa no Discover): a checagem de acesso ao repositório passa sem erro `github_authorization_required`.
   - Abra a busca de issues do GitHub no projeto: a tela carrega limpa (vazia por padrão, ou exibindo os itens caso `AGENTIC_MOCK_GITHUB_FIXTURE` esteja configurado).
2. Abra o modal **"Novo projeto"**:
   - **Resultado esperado**: o `RepoPicker` lista automaticamente os repositórios derivados dos projetos já cadastrados no banco local, sem erro de autorização.

---

## Cenário 3: Trava de Segurança contra Endereço Não Local

1. Execute o backend sobrescrevendo `AGENTIC_PUBLIC_URL` para um endereço externo com o simulador ativo:
   ```bash
   cd backend && AGENTIC_MOCK_GITHUB=true AGENTIC_PUBLIC_URL=https://app.exemplo.com uv run python -c "from app.core.config import Settings; Settings()"
   ```
2. **Resultado esperado**: falha imediata de validação (`ValidationError`) recusando habilitar `mock_github` fora de `localhost`, `127.0.0.1` ou `::1`.

---

## Cenário 4: Suíte Automatizada de Testes

```bash
cd backend && uv run pytest tests/test_mock_github.py tests/test_auth_github.py
cd backend && uv run mypy app tests
cd frontend && pnpm test -- --run
```

**Resultado esperado**: 100% dos testes passando e tipagem estrita limpa, cobrindo fluxo OAuth + PKCE simulado, refresh de token, reutilização de `github_id` existente, limpeza de `github_id < 0` ao desligar o mock, listagem de repositórios/issues com e sem fixture, e bloqueio em `public_url` não local.
