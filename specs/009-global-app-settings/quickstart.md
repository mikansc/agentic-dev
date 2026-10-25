# Quickstart: Configuração Global do Aplicativo

Guia de validação ponta a ponta. Contratos: [settings-api.md](contracts/settings-api.md), [ui-global-settings.md](contracts/ui-global-settings.md).

## Pré-requisitos

- PostgreSQL de desenvolvimento (`docker compose up -d postgres`).
- `backend/.env` com `AGENTIC_ADMIN_USERS='["local"]'` para o usuário local ser administrador.

## Setup

```bash
cd backend && uv run alembic upgrade head      # aplica 0005_app_settings
uv run uvicorn app.main:app --reload
cd ../frontend && npm run dev                   # http://localhost:5173
```

## Testes automatizados

```bash
cd backend && uv run pytest tests/test_app_settings.py tests/test_migrations.py tests/test_permissions.py tests/test_projects.py
uv run mypy app
cd ../frontend && npm test && npm run typecheck
```

Esperado: tudo verde.

## Cenários manuais

| # | Passos | Resultado esperado | Requisitos |
|---|---|---|---|
| 1 | Em qualquer página (com e sem projeto), clicar na engrenagem "Configurações globais" | Abre `/settings`, sem sidebar; título "Configurações globais · Agentic Dev Control Plane" | FR-001–004, SC-001 |
| 2 | Recarregar `/settings` e abrir em outra aba | Mesma página | FR-002 |
| 3 | Clicar na marca | Volta ao último projeto aberto | US1-5 |
| 4 | Sem alterar nada | Salvar e Descartar desabilitados | FR-008, FR-013 |
| 5 | Nome = `"  Meu Agentic  "`, salvar | "Alterações salvas"; marca e título mostram "Meu Agentic" sem recarregar; recarregar e reiniciar o servidor mantêm o valor | FR-010, SC-003, SC-006 |
| 6 | Nome vazio ou com 61 caracteres, salvar | Bloqueado, mensagem junto ao campo | FR-007, SC-004 |
| 7 | Alterar, depois "Descartar alterações" | Volta aos valores salvos | FR-013 |
| 8 | Ligar To Do e Review, salvar; criar um projeto; abrir Pipelines → Colunas do novo e de um antigo | Novo: To Do e Review com avanço automático; antigo: inalterado | FR-012, SC-005 |
| 9 | "Restaurar padrões" → Cancelar; depois → Confirmar | Cancelar: nada muda. Confirmar: nome padrão, colunas desligadas, salvo | US3 |
| 10 | Com `AGENTIC_APP_NAME="Outro"` e após restaurar padrões, reiniciar | Nome em vigor "Outro"; após salvar um nome pela tela, ele prevalece | FR-012 |
| 11 | Remover `local` de `AGENTIC_ADMIN_USERS`, reiniciar, abrir `/settings` | Campos somente leitura, sem botões, aviso de administradores | FR-009, FR-014 |
| 12 | Usuário sem permissão: `curl -X PUT .../api/v1/settings -d '{...}'` | 403 `settings.manage`, nada gravado | FR-009 |
| 13 | Simular backend fora do ar e salvar | Mensagem de erro; valores digitados mantidos | FR-011 |
| 14 | Navegar pelas páginas do projeto, incluindo `/projects/:id/settings` e Runner | Endereços, ordem e comportamento iguais | FR-015 |

## Resultado da validação (2026-10-25)

Servidor local em SQLite temporário (`alembic upgrade head` até `0005`), via `curl`:

| # | Resultado |
|---|---|
| 5 | ✅ `"  Meu Agentic  "` gravado como `"Meu Agentic"`; mantido após reiniciar o servidor |
| 6 | ✅ 61 caracteres → 422 |
| 8 | ✅ Projeto novo com To Do e Review em `auto_advance=true`, demais (inclusive Production) `false` |
| 9 | ✅ `reset` volta ao nome padrão e desliga as colunas |
| 10 | ✅ Com `AGENTIC_APP_NAME=Outro` após restaurar: "Outro"; nome salvo pela tela prevalece |
| 11 | ✅ Sem admins, `/me` não tem `settings.manage` |
| 12 | ✅ `PUT` e `reset` sem permissão → 403 `settings.manage`, nada gravado |
| 14 | ✅ Rotas de projeto (`/projects/:id`, `/pipeline`, `/phases`) respondem como antes |

Os cenários de interface (1–4, 6, 7, 9 Cancelar/Confirmar, 11 somente leitura, 13 e a navegação do 14) foram
validados pelos testes Vitest (`AppRoutes`, `Navbar`, `useDocumentTitle`, `GlobalSettingsForm`), não num navegador.
