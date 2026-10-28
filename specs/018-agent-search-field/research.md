# Research: Campo de busca de agentes

**Feature**: `specs/018-agent-search-field` | **Date**: 2026-10-27

Nenhum item do Technical Context ficou como NEEDS CLARIFICATION. As decisões abaixo registram as
escolhas de implementação feitas a partir da inspeção do código atual.

## R1. Onde aplicar o filtro

- **Decision**: Filtrar no próprio `AgentCatalog` (`frontend/src/components/agents/AgentCatalog.tsx`),
  sobre `agents.data` da query `queryKeys.agents(projectId)`, com `useMemo([agents.data, query])`.
- **Rationale**: A lista já é carregada inteira por `api.listAgents(projectId)` (sem paginação). Derivar
  a lista filtrada no render não dispara nenhuma requisição (FR-002, SC-002). Criar, editar e excluir
  já invalidam a mesma query, então o filtro é reaplicado automaticamente sobre a lista atualizada
  (edge cases de edição/exclusão com termo ativo).
- **Alternatives considered**:
  - Parâmetro `?q=` no endpoint de listagem: contraria o requisito "em memória" e exige mudança de backend.
  - Usar `select` do TanStack Query com o termo: mistura estado de UI com cache e cria uma nova
    instância de observer por termo, sem ganho.

## R2. Normalização (maiúsculas e acentos)

- **Decision**: Reutilizar o helper `normalize` que já existe em
  `frontend/src/components/projects/AllProjectsModal.tsx`
  (`s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()`). Ele passa para um módulo
  compartilhado, `frontend/src/utils/text.ts`, e o `AllProjectsModal` passa a importá-lo de lá.
- **Rationale**: É exatamente a regra pedida no FR-004 e já está em uso na busca de projetos. Um módulo
  neutro evita que o catálogo de agentes importe de um modal de projetos. Hoje nada mais importa
  `normalize` desse modal.
- **Alternatives considered**: `Intl.Collator` com `sensitivity: 'base'` só compara strings inteiras e
  não serve para busca por trecho. Uma biblioteca de busca difusa (Fuse.js etc.) está fora do escopo
  (Assumptions) e traria uma dependência nova.

## R3. Função de correspondência

- **Decision**: Função pura `filterAgents(agents, query)` em
  `frontend/src/components/agents/agentSearch.ts`:
  1. `needle = normalize(query.trim())`; se `needle === ''`, devolve `agents` sem alterar (FR-005).
  2. Monta o texto pesquisável de cada agente com `name`, `description`, o modelo **como exibido**
     (`model ?? 'modelo padrão'`) e cada item de `skills`.
  3. Mantém o agente se algum campo normalizado contiver `needle` (`includes`).
  A ordem original da lista é preservada.
- **Rationale**: Uma função pura é testável sem renderizar o componente. Comparar campo a campo, em vez
  de concatenar tudo numa string, evita falsos positivos na junção entre campos (ex.: fim do nome mais
  início da descrição). Usar o rótulo exibido do modelo faz "padrão" encontrar agentes sem modelo
  explícito, ou seja, a busca acha o que o usuário vê na tela.
- **Alternatives considered**: Buscar só no valor bruto de `model`. Foi descartado porque o usuário vê
  "modelo padrão" na lista e não conseguiria buscar por isso. `prompt` e `command` ficam de fora, como
  diz a seção Assumptions do spec.

## R4. Campo de busca e ação de limpar

- **Decision**: Usar o `Input` de `styles/ui` com `type="search"`, `aria-label="Buscar agentes"` e
  placeholder "Buscar por nome, descrição, modelo ou skill…". Ele fica entre o cabeçalho
  ("Agentes do projeto" / "Novo agente") e a lista, e só é renderizado quando `list.length > 0`.
  Para limpar (FR-008): o usuário pode apagar o texto, usar o botão nativo de limpar do
  `type="search"` ou pressionar **Esc** (`onKeyDown` chama `setQuery('')`, garantindo o comportamento
  em navegadores que não fazem isso nativamente).
- **Rationale**: Segue o padrão da busca do `AllProjectsModal` (mesmo componente `Input`, mesmo
  `type="search"`), sem estilos ou dependências novos (Princípio IV).
- **Alternatives considered**: Um botão "×" customizado dentro do campo. Ele duplicaria o controle
  nativo e exigiria um wrapper posicionado. Fica para depois, se o design pedir.

## R5. Mensagem de nenhum resultado

- **Decision**: Quando `list.length > 0` e `filtered.length === 0`, mostrar
  `<Muted role="status">Nenhum agente encontrado para "{query.trim()}"</Muted>` no lugar da `List`.
  O caso `list.length === 0` mantém "Nenhum agente cadastrado ainda." e não mostra o campo.
- **Rationale**: Atende o FR-006 e a US3. Com `role="status"`, leitores de tela anunciam a mudança.
  O termo aparece aparado (trim) para não exibir espaços sobrando.

## R6. Reiniciar o termo ao trocar de projeto

- **Decision**: Nenhum código extra. `ProjectLayoutKeyed` (`frontend/src/routes/AppRoutes.tsx`)
  renderiza `<ProjectLayout key={projectId} />`, então trocar de projeto remonta toda a subárvore,
  `AgentCatalog` incluído, e o `useState('')` do termo volta ao valor inicial (FR-010).
- **Rationale**: É o mecanismo que o app já usa. Um teste de componente cobre o comportamento
  remontando com outro `projectId`.
- **Alternatives considered**: `useEffect` que limpa o termo quando `projectId` muda. Seria redundante
  com o `key` atual.

## R7. Alerta de exclusão bloqueada com filtro ativo

- **Decision**: Não mudar o estado `blocked` (`{ id, usages }`). O alerta é renderizado no `AgentItem`
  cujo `id` corresponde. Se o agente for escondido pelo filtro, o alerta some junto e volta quando o
  agente reaparece.
- **Rationale**: Atende o edge case "continua sendo exibida no item correspondente quando ele está
  visível" sem estado adicional.

## R8. Desempenho

- **Decision**: Sem debounce e sem `useDeferredValue`.
- **Rationale**: Para 500 agentes, o filtro faz cerca de 2–4 mil `normalize` + `includes` por tecla,
  bem abaixo de 100 ms (SC-001). Debounce atrasaria o feedback sem necessidade.
- **Alternatives considered**: Pré-normalizar os campos num `useMemo` que depende só de `agents.data`.
  É uma otimização barata e pode ser aplicada se a medição mostrar necessidade. Não é obrigatória.
