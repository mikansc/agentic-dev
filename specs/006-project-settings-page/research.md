# Research: Página de Configurações do Projeto

Não havia itens NEEDS CLARIFICATION no Technical Context: a stack, o roteamento e o endpoint de atualização já existem. As decisões abaixo resolvem como encaixar a feature no código atual.

## R1 — Rota e seção

- **Decision**: adicionar `'settings'` ao tipo `Section` e a `SECTION_LABELS` (`'Configurações'`) em `frontend/src/routes/paths.ts`, e uma rota `settings` filha de `projects/:projectId` em `AppRoutes.tsx`. URL: `/projects/:projectId/settings`.
- **Rationale**: `parseProjectPath` e `switchProjectPath` já operam sobre `SECTIONS`, então a troca de projeto mantém a página (FR-003) e uma URL desconhecida continua indo para o Kanban, sem código novo. O título da aba usa `useDocumentTitle(SECTION_LABELS.settings, project.name)`, como as outras páginas (FR-004).
- **Alternatives considered**: rota fora de `ProjectLayout` (perderia o carregamento do projeto, o 404 e o WebSocket compartilhados); modal em vez de página (contraria o pedido: "Deve ser uma página").

## R2 — Estado do formulário

- **Decision**: estado local (`useState`) em `ProjectSettingsForm`, inicializado a partir do `project` do `ProjectContext`.
- **Rationale**: `ProjectLayout` só renderiza as páginas depois que o projeto carregou, então o formulário nunca começa vazio (edge case "dados carregando"). O layout é remontado por `key={projectId}`, o que reinicia o formulário na troca de projeto. Atualizações de `runner_online` via WebSocket mudam o objeto `project`, mas não devem sobrescrever o que o usuário está digitando. Por isso o formulário não sincroniza por efeito.
- **Alternatives considered**: biblioteca de formulários (desnecessária para 2 campos; não existe no projeto); sincronizar por `useEffect` com `project` (apagaria edições em andamento a cada evento do runner).

## R3 — Salvar e propagar o novo nome

- **Decision**: `useMutation` com `api.updateProject(id, { name, description })` → `PATCH /api/v1/projects/{id}`. No `onSuccess`: `setQueryData(queryKeys.project(id), updated)`, atualizar o item correspondente em `queryKeys.projects` e invalidar `projects`.
- **Rationale**: o cabeçalho do projeto e o `ShellContext` (navbar, botão de status) leem `queryKeys.project(id)` via `ProjectLayout`. Seletor, recentes e tabela de todos os projetos leem `queryKeys.projects`. Atualizar os dois caches propaga o nome imediatamente (FR-010, SC-003), e a invalidação garante consistência com o servidor.
- **Alternatives considered**: só invalidar (gera um intervalo visível com o nome antigo); evento WebSocket de projeto atualizado (fora do escopo; para outros usuários vale a última gravação, como diz a spec).

## R4 — Validação no backend

- **Decision**: endurecer os schemas em `backend/app/schemas/project.py`:
  - `ProjectUpdate.name`: remover espaços das pontas; rejeitar string vazia após o strip e rejeitar `null` explícito (422).
  - `ProjectCreate.name`: mesmo strip e mesma rejeição de vazio.
  - `description` (create e update): string em branco (vazia ou só espaços) vira `None`; outros textos são preservados como vieram (incluindo quebras de linha).
- **Rationale**: hoje `"   "` passa por `min_length=1`, e `{"name": null}` passa na validação mas falha ao gravar (coluna `NOT NULL` → erro 500). A spec exige nome obrigatório, sem espaços nas pontas, e descrição vazia significando "sem descrição". Validar no servidor garante isso para qualquer cliente. A constituição (V) exige testes pytest do comportamento REST alterado.
- **Alternatives considered**: validar só no frontend (deixa a API inconsistente e o erro 500 latente); `str_strip_whitespace` global no modelo (afetaria `repo_url`/`default_branch` sem necessidade).

## R5 — URL web do repositório

- **Decision**: função pura `repoWebUrl(repoUrl)` em `frontend/src/services/repoUrl.ts`:
  - `git@github.com:dono/repo(.git)` → `https://github.com/dono/repo`;
  - `https://github.com/dono/repo(.git)(/)` → `https://github.com/dono/repo`;
  - qualquer outro formato → devolvido sem alteração.
  
  Usar também no link do cabeçalho do `ProjectLayout`, que hoje gera um `href` inválido para URLs SSH.
- **Rationale**: o backend só aceita URLs do GitHub nesses dois formatos (`GITHUB_URL_RE`), então a conversão é determinística (FR-015, SC-007).
- **Alternatives considered**: guardar uma URL web separada no backend (exige migração sem ganho).

## R6 — Campo bloqueado e botão de link

- **Decision**: `<Input readOnly>` com rótulo "Repositório" e `<a target="_blank" rel="noopener noreferrer">` com estilo de botão, ícone `ExternalLink` e `aria-label="Abrir repositório em nova aba"` (e `title` igual).
- **Rationale**: `readOnly` mantém o campo focável, selecionável e anunciado como somente leitura (FR-013, FR-016). Um campo `disabled` não recebe foco e, em alguns navegadores, não permite selecionar o texto. `noopener` impede que a página aberta acesse a aba da aplicação (FR-014). Um link, e não um botão com `window.open`, preserva o comportamento nativo (abrir com o botão do meio, copiar o link).
- **Alternatives considered**: `disabled` (pior para cópia e acessibilidade); `window.open` (perde a semântica de link).

## R7 — Feedback de sucesso e erro

- **Decision**: mensagem inline "Alterações salvas" em `role="status"`, ao lado dos botões, apagada na próxima edição. Erros de salvamento em `ErrorText` com `role="alert"`, usando `errorMessage()`. A validação do nome é exibida junto ao campo, com `aria-invalid` e `aria-describedby`.
- **Rationale**: o projeto não tem sistema de toasts. A mensagem inline segue o padrão de feedback existente e é anunciada por leitores de tela (FR-010, FR-011, FR-016).
- **Alternatives considered**: introduzir toasts (fora do escopo, componente novo para um uso).

## R8 — Item da sidebar e ícone

- **Decision**: incluir `{ section: 'settings', icon: Settings }` (lucide `Settings`, engrenagem) como último item de `ITEMS` em `Sidebar.tsx`.
- **Rationale**: Pipelines já usa `Settings2` (controles deslizantes). A engrenagem `Settings` é distinta e é o símbolo convencional de configurações. O item herda o destaque, o modo recolhido com `title` e o `aria-label` dos demais (FR-001).
- **Alternatives considered**: colocar o item fixo no rodapé, perto do botão de recolher (separaria a navegação em dois grupos sem pedido do usuário).
