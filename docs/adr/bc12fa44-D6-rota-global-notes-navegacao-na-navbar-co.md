# ADR: Rota global /notes e integração ao AppShell

## Contexto

O PRD exige uma página global de notas acessível pela navegação global da aplicação (`RF-05`), seguindo integralmente o Design System (`RNF-02`). O app já possui uma página de nível de aplicação fora de projetos (`/runner`), que fica em `AppRoutes.tsx` dentro de `AppShell`, é alcançada pela `Navbar` (`RunnerStatusButton`) e pela `CommandPalette`, e mantém a `ProjectSidebar` do último projeto selecionado.

## Decisão

Adotar o mesmo padrão arquitetural de `/runner` para `/notes`:

1. Definir `NOTES_PATH = '/notes'`, `NOTES_LABEL = 'Notas'` e `isNotesPath()` em `frontend/src/routes/paths.ts` e registrar `<Route path={NOTES_PATH} element={<NotesPage />} />` em `AppRoutes.tsx`.
2. Adicionar um `ButtonLink` para `NOTES_PATH` na `Navbar` (com rótulo oculto em `down('lg')` via helper do tema) e entrada `nav-notes` em `NAV_ITEMS` da `CommandPalette`.
3. Em `AppShell.tsx`, incluir `isNotesPath(pathname)` ao lado de `isRunnerPath(pathname)` para manter a `ProjectSidebar` do último projeto selecionado quando existir.
4. Construir `NotesPage` e os subcomponentes em `frontend/src/components/notes/` exclusivamente sobre os primitivos de `frontend/src/components/ui/` (`Panel`, `InsetCard`, `Stack`, `Row`, `Text`, `Muted`, `Button`, `TextArea`, `Select`, `Segmented`, `Badge`, `ErrorText`, `Notice`, `PlainList`) e tokens de `frontend/src/styles/theme.ts`.

## Consequências

- Acesso em 1 clique a partir de qualquer tela (Home, Kanban, Discover, Épicos, Configurações) e via atalho de teclado `Cmd/Ctrl+K`.
- Zero violações nas 6 regras ESLint do Design System (`npm run lint`).
- Consistência visual e comportamental com `/runner`.

## Alternativas

- **Link apenas no `UserMenu` ou em `/settings`**: menor destaque visual para um recurso de captura frequente.
- **Layout sem sidebar em `/notes`**: quebra a simetria com `/runner` e aumenta o esforço para voltar ao projeto corrente.