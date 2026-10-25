# Research: Descrição do Projeto no Header

Não havia `NEEDS CLARIFICATION` no Technical Context. As decisões abaixo saíram da leitura do código atual.

## R1. Onde fica o header

- **Decision**: alterar só o `<header>` de `frontend/src/components/layout/ProjectLayout.tsx`.
- **Rationale**: é o layout pai (`<Outlet />`) de todas as rotas `/projects/:projectId/*`, então uma única mudança vale para todas as páginas do projeto (FR-006). `Navbar` e `Sidebar` ficam fora do escopo.
- **Alternatives considered**: extrair um componente `ProjectHeader`. Foi descartado por ora, porque o header tem duas linhas e extrair seria indireção sem ganho. Pode ser feito se o teste ficar mais simples assim.

## R2. Atualização sem recarregar (FR-005)

- **Decision**: não precisa de código novo. Basta continuar lendo `useQuery({ queryKey: queryKeys.project(projectId) })`.
- **Rationale**: o `onSuccess` do mutation em `ProjectSettingsForm.tsx` já chama `queryClient.setQueryData(queryKeys.project(project.id), updated)`. Com isso o `ProjectLayout` re-renderiza na hora com a nova descrição (bem abaixo dos 2 s do SC-003).
- **Alternatives considered**: `invalidateQueries` ou evento WebSocket. Seriam redundantes e mais lentos.

## R3. Descrição vazia (FR-003)

- **Decision**: renderizar a descrição só quando `project.description?.trim()` for não vazio.
- **Rationale**: o form de Configurações já normaliza descrição só com espaços para `null`. Mas projetos antigos ou criados por outro caminho podem ter `""` ou espaços. O teste com `trim()` garante que não sobra linha vazia.
- **Alternatives considered**: confiar só em `null`. Descartado, porque deixaria um elemento vazio visível para `""`.

## R4. Texto simples, quebras de linha e texto longo (FR-004, edge cases)

- **Decision**: renderizar `{description}` como filho de texto (o React escapa o conteúdo) num styled component `<p>` com `margin: 0`, `color: theme.colors.textMuted`, `white-space: pre-line` e `overflow-wrap: anywhere`. O texto original é exibido, sem o trim.
- **Rationale**: o escape do React impede interpretar HTML. `pre-line` respeita as quebras de linha digitadas e junta espaços repetidos. `overflow-wrap: anywhere` evita que palavras ou URLs longas estourem a largura. Não há truncamento (premissa da spec).
- **Alternatives considered**: `white-space: pre-wrap`, que preservaria espaços extras e é visualmente pior. Renderizar markdown foi descartado porque contraria FR-004.

## R5. Link do repositório (FR-001, FR-007)

- **Decision**: remover o `<a href={repoWebUrl(...)}>` e o import de `repoWebUrl` de `ProjectLayout.tsx`. Manter `services/repoUrl.ts`.
- **Rationale**: `ProjectSettingsForm.tsx` continua usando `repoWebUrl` para exibir o repositório em Configurações.
