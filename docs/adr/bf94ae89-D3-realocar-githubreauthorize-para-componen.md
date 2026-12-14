# ADR: Fronteira entre primitivos agnósticos (`components/ui/`) e componentes de domínio (`components/auth/`)

## Contexto
O diretório legado `components/common/` misturava primitivos puros de interface (`Toast`, `Markdown`, `ConfirmDialog`) com `GitHubReauthorize`, que depende diretamente de `githubLoginUrl` em `services/api` e de `window.location` para compor o fluxo de reautorização GitHub usado por dois domínios distintos (`discover/` e `projects/`).

## Decisão
Mover `GitHubReauthorize` (e seu teste) para `frontend/src/components/auth/` junto a `RequireAuth` e `UserMenu`, e extinguir o diretório `frontend/src/components/common/` para impedir o reaparecimento de uma pasta genérica sem dono claro.

## Consequências
- `components/ui/` permanece estritamente livre de dependências de `services/api` e regras de negócio.
- `discover/` e `projects/` dependem de um módulo de domínio coeso (`components/auth/`) em vez de acoplarem entre si.
- Extinguir `components/common/` reforça a arquitetura modular por domínio + design system.

## Alternativas
- **Manter `components/common/` apenas para utilitários compartilhados entre domínios**: perpetuaria o anti-padrão de diretório "misc" já identificado no PRD.
- **Mover `GitHubReauthorize` para `components/ui/`**: contaminaria o Design System com dependência de serviço de autenticação (`services/api`).