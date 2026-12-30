# Repository Guidelines

## 1. Graphify para Consultas no Repositório
- Sempre utilize o `graphify` para entender a arquitetura, relacionamentos e componentes da base de código:
  - `graphify query "<pergunta>"`: Busca contextual no grafo de conhecimento.
  - `graphify path "<A>" "<B>"`: Caminho e conexões entre nós/componentes.
  - `graphify explain "<conceito>"`: Explicação focada de um nó e suas dependências.
  - `graphify affected "<nó>"`: Análise de impacto e nós afetados reversamente.
  - `graphify god-nodes`: Principais hubs arquiteturais.

## 2. RTK para Comandos no Repositório
- Sempre execute os comandos de terminal envelopados pelo `rtk` para otimização e redução de tokens:
  - Git: `rtk git status`, `rtk git diff`, `rtk git log`, `rtk git branch`
  - Busca: `rtk rg <pattern>`, `rtk grep <pattern>`
  - Listagem e arquivos: `rtk ls`, `rtk tree`, `rtk find`, `rtk read <file>`
  - Testes e linters: `rtk test`, `rtk pytest`, `rtk vitest`, `rtk lint`, `rtk tsc`
  - Gerenciadores de pacote: `rtk pnpm`, `rtk npm`, `rtk bun`, `rtk cargo`
  - Containers e infra: `rtk docker`, `rtk kubectl`
  - Use `rtk bypass <comando>` apenas se a saída crua for estritamente necessária.

## 3. Design System do Frontend (`frontend/`)
- É obrigatório reutilizar os primitivos de `frontend/src/components/ui/` e os tokens de `frontend/src/styles/theme.ts` antes de criar qualquer componente visual ou estilo; siga a ordem **consultar → compor/estender → validar** (`npm run lint`).
- É proibido criar `styled-components` redundantes fora de `frontend/src/components/ui/` ou usar valores CSS brutos (cores, `px` literais, `@media` com largura hardcoded) fora de `frontend/src/styles/theme.ts`.
- Consulte as diretrizes completas em [.agents/rules/frontend-design-system.md](./.agents/rules/frontend-design-system.md).

## 4. Hooks, efeitos de reset e queries paginadas (`frontend/`)
- Efeitos que resetam estado local DEVEM depender de uma chave estável (não da identidade de objeto/array) e ler o snapshot atual via `useEffectEvent`; siga [.agents/rules/frontend-hooks.md](./.agents/rules/frontend-hooks.md) e o gate `hooks/no-identity-dep-reset`.
- Toda factory de `queryKeys` declara em `queryKeyInvalidationMatrix` (`frontend/src/hooks/useWebSocket.ts`) as entidades-fonte e os eventos WebSocket que a invalidam/removem/atualizam; chaves derivadas cobrem os eventos de todas as entidades-fonte. Siga a seção **Chaves de cache derivadas de entidades** de [.agents/rules/frontend-hooks.md](./.agents/rules/frontend-hooks.md), validada por `frontend/src/hooks/useWebSocket.contract.test.ts`.
- É proibido passar `queryKey: [...]` literal ao TanStack Query fora de `frontend/src/hooks/useWebSocket.ts` e dos testes: use `queryKeys` (chave completa) ou `queryKeyPrefixes` (invalidação parcial); o gate `no-restricted-syntax` (`npm run lint`) bloqueia. Siga a seção "`queryKey` literal é proibida" de [.agents/rules/frontend-hooks.md](./.agents/rules/frontend-hooks.md).
- Com `useInfiniteQuery`, erro de tela cheia só quando não há dados (`isError && data === undefined`); com dados, mantenha a lista e mostre o erro em `Notice` inline, com retry `isFetchNextPageError ? fetchNextPage() : refetch()` desabilitado durante `isFetching`; siga a seção "Erro de próxima página em `useInfiniteQuery`" de [.agents/rules/frontend-hooks.md](./.agents/rules/frontend-hooks.md).
- Em filtros sincronizados na URL, efeitos com `setTimeout`/`setInterval` NÃO DEVEM depender de setters instáveis de `useSearchParams`/`useNavigate` (gate `hooks/no-router-setter-in-timer-effect`); e ao trocar a chave normalizada de `useInfiniteQuery` filtrado, descarte a variante anterior do cache (`removeQueries({ queryKey: previous, exact: true })`). Siga a seção "Filtros sincronizados na URL" de [.agents/rules/frontend-hooks.md](./.agents/rules/frontend-hooks.md).

## 5. Testes do Frontend (`frontend/`)
- Siga as convenções de testes (timers, user-event, imports, escopo, `waitFor` e regressão) em [.agents/rules/frontend-tests.md](./.agents/rules/frontend-tests.md), incluindo expectativa independente da implementação, asserção no estado que renderiza e verificação negativa para correções e guardas de UI; o gate `tests/no-tautological-expect` (`npm run lint`) bloqueia chamadas idênticas nos dois lados de `expect`/`expect.soft`.

## 6. Testes do Backend (`backend/`)
- Siga as convenções de testes (banco compartilhado pelo worker, clientes extras, trabalho em segundo plano, paralelismo e regressão) em [.agents/rules/backend-tests.md](./.agents/rules/backend-tests.md); `backend/tests/test_conventions.py` trava as que quebram outros testes.
- Schemas Pydantic de entrada em `backend/app/schemas/`: campo `str` obrigatório com `min_length>=1` DEVE rejeitar texto em branco (`strip_whitespace=True` ou `@field_validator`); siga [.agents/rules/backend-schemas.md](./.agents/rules/backend-schemas.md); o gate `backend/tests/test_schema_conventions.py` trava a regra; o mesmo gate impede que response models usem modelos ligados a `contracts/context-limits.json` (campos de resposta com JSON persistido são `dict[str, Any] | None`).
- Testes de regressão DEVEM ser validados pela verificação negativa (falham sem a correção), registrada na seção `## Verificação negativa` do corpo do PR desde a abertura (a resposta em thread de review fica restrita aos testes adicionados durante a correção da revisão; gate `PR evidence`: `.github/workflows/pr-evidence.yml`), e observar diretamente o estado/cache real quando a UI o mascara.
- Toda rota/parser com `from`/`to`/`tz` DEVE usar a conversão de dias locais de `backend/app/services/local_days.py` e ter teste de datas extremas devolvendo 422 (nunca 500); o gate de convenção em `backend/tests/test_conventions.py` exige essa cobertura. O mesmo vale para linhas de comando com `--from`/`--to`/`--tz` (`COVERED_CLIS` em `backend/tests/test_extreme_dates.py`).
- Não crie testes de migration do Alembic (upgrade/downgrade, `alembic check`, conteúdo de revisão): nenhum arquivo em `backend/tests/` importa `alembic` nem leva `migration` no nome; o gate `test_no_test_module_tests_migrations` em `backend/tests/test_conventions.py` reprova.

## 7. Contratos JSON compartilhados (templates e fallback)
- `parseTemplateJson`/`parseParameterJson` em `frontend/src/components/templates/templateDraft.ts` espelham os schemas Pydantic de `backend/app/schemas/repo_template.py` (`RepoTemplateCreate`, `TemplateDefinition`, `TemplateParameterSpec`). Qualquer alteração nesses schemas ou no parser exige atualizar `contracts/repo-template-cases.json` e rodar as duas suítes; consulte [.agents/rules/template-contract-parity.md](./.agents/rules/template-contract-parity.md).
- `runner/agentic_runner/fallback.py` é a fonte de verdade de `strip_untrusted_agent_output`, `_sanitize_summary` e da redação de segredos (`verdict.py`); `backend/app/services/fallback_errors.py` os espelha. Alterações em qualquer lado exigem atualizar `contracts/fallback-cases.json`/`contracts/fallback-mirror-cases.json` (valores com formato de credencial como `{{NOME}}`, nunca literais) e rodar `test_fallback_contract_coverage.py` no runner e no backend; consulte [.agents/rules/fallback-classifier-parity.md](./.agents/rules/fallback-classifier-parity.md).
- A regra de pasta de workspace (`_safe_folder`/`workspace_folders` no backend e `safe_folder`/`FOLDER_PATTERN`/`valid_folder` no runner) é travada por `contracts/workspace-folder-cases.json`; qualquer alteração exige atualizar o fixture e rodar as duas suítes de contrato. Consulte [.agents/rules/workspace-folder-contract.md](./.agents/rules/workspace-folder-contract.md).
- Os códigos de `RunWarning` (emitidos pelo runner e pela plataforma) são travados por `contracts/run-warning-codes.json`: `Literal` de `RunWarning.code` no backend, `RunWarningCode`/`WARNING_TEXT` (pt-BR) no frontend e o scan do runner. Novo código exige atualizar o fixture, o `Literal`, o tipo e o texto e rodar as três suítes de contrato; consulte [.agents/rules/run-warning-contract.md](./.agents/rules/run-warning-contract.md).

## 8. Contratos de Documentação (UCs/USs, README/PRODUCT e specs)
- Status HTTP, códigos de erro, campos de payload, colunas físicas, regras de validação e semântica de falha documentados em UCs/USs, `README.md`, `PRODUCT.md` e `specs/**/contracts/` devem ser derivados do código e dos testes correspondentes; consulte [.agents/rules/docs-contracts.md](./.agents/rules/docs-contracts.md). Os gates em `mcp-server/tests/contract/test_docs_contracts*.py` validam que os caminhos citados existem e que códigos de erro explícitos existem no backend. O gate `test_living_docs_cite_only_existing_mcp_tools` (`mcp-server/tests/contract/test_tools.py`) valida que tools MCP citadas em docs vivos existem no catálogo. Ao documentar um 422, distinga `validation_error` (`ValidationFailed`, com `code`) do 422 nativo do FastAPI (`RequestValidationError`, `{"detail": [...]}` sem `code`).

## 9. Evidências exigidas em critérios de aceite
- Evidência exigida por critério de aceite (EXPLAIN, benchmark, medições, contagens ou saídas solicitadas) é entregável do PR: publique a saída relevante no corpo ou em comentário do PR, com o comando e o ambiente usados, e nunca cite um caminho em `.agentic-tmp/` como local da evidência. Arquivos em `.agentic-tmp/` são temporários e não são entregáveis; consulte [.agents/rules/docs-contracts.md](./.agents/rules/docs-contracts.md).

## 10. Migrações Alembic (`backend/alembic/versions/`)
- Nunca faça bind de `json.dumps(...)` em `sa.text(...)` sem `sa.bindparam(..., type_=JSON/JSONB)`; siga [.agents/rules/backend-migrations.md](./.agents/rules/backend-migrations.md), travado por `backend/tests/test_revision_conventions.py`.
