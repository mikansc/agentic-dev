# ADR: Conector de Notas pessoais no ImportIdeasModal (IDEA_SOURCES)

## Contexto

O Discover já possui um ponto de extensão desacoplado em `frontend/src/components/discover/ideaSources.ts` (`IDEA_SOURCES` + `IdeaSourceScreenProps { projectId, onImport }`), consumido por `ImportIdeasModal.tsx` e `IdeaComposer.tsx`. Faltava definir (QA-02) quais notas ativas aparecem por padrão ao abrir a fonte no Discover de um projeto específico.

## Decisão

Registrar `NotesSourceScreen` em `IDEA_SOURCES` com:

- Escopo padrão: notas `active` do projeto atual + notas globais (`project_id IS NULL`), via `status=active&project_id={projectId}&include_unassigned=true`.
- Alternador `Segmented` na própria tela da fonte: `Projeto e globais` (padrão) vs. `Todas as ativas` (`status=active`).
- Paginação incremental via `useInfiniteQuery` (`next_offset`, botão "Carregar mais") seguindo `IssuesSourceScreen.tsx`.
- Ação `Importar` invoca `onImport(note.text)` diretamente, sem nenhuma mutação na nota (permanece `active`) e sem iniciar turno do agente.

## Consequências

- Capturas rápidas feitas sem projeto (ex.: por voz via MCP) aparecem imediatamente no Discover de qualquer projeto, enquanto notas dedicadas a outros projetos ficam fora do caminho até o usuário alternar o filtro.
- Reutilização total de `ImportIdeasModal` e `IdeaComposer` sem alteração de props ou estado.

## Alternativas

- **Sempre listar todas as notas ativas**: gera ruído em usuários com muitos projetos.
- **Bloquear notas de outros projetos**: reduz flexibilidade caso o usuário decida levar uma anotação para outro repositório.