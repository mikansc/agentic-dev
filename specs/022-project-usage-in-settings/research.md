# Research: Consumo dentro das Propriedades do projeto

Não havia itens NEEDS CLARIFICATION no contexto técnico; as decisões abaixo resolvem as escolhas de design.

## R1. Endereço das abas de Propriedades

- **Decision**: rota `settings/:tab?` (um só elemento, como `deliveries/:tab?` e `pipelines/:tab?`). Abas `general`
  (padrão, fora do endereço: `/projects/:id/settings`) e `usage` (`/projects/:id/settings/usage`). `'general'` entra
  em `DEFAULT_TABS` de `paths.ts`; `parseSettingsTab` devolve `'general'` para qualquer valor desconhecido, e a página
  faz `<Navigate replace>` para `/projects/:id/settings` quando o segmento é inválido (mesmo padrão de Entregas/Pipelines).
- **Rationale**: consistência com as páginas com abas existentes; `RouteTabs` usa `<Link>` sem `replace`, então
  voltar/avançar do navegador alterna entre abas (US3-2); `parseProjectPath` já lê o terceiro segmento como `tab`.
- **Alternatives**: aba em query string (`?tab=usage`) — rejeitada: mistura com os filtros e foge do padrão;
  rotas separadas por aba — rejeitada: desmontaria o formulário Geral ao trocar de aba.

## R2. Não perder edições do formulário Geral ao trocar de aba

- **Decision**: `SettingsPage` mantém `ProjectSettingsForm` sempre montado; quando a aba Consumo está ativa, o painel
  Geral recebe `hidden`. O `ProjectUsagePanel` só é montado com a aba Consumo ativa.
- **Rationale**: o estado do formulário é local ao componente; esconder em vez de desmontar preserva as edições sem
  levantar estado. Montar o painel de consumo só quando visível evita buscas e o carregamento do Recharts para quem só
  edita o projeto.
- **Alternatives**: levantar o estado do formulário para a página — mais código sem ganho; desmontar e avisar sobre
  alterações não salvas — diverge do comportamento das outras abas.

## R3. Restringir o painel ao projeto

- **Decision**: `useUsageFilters(projectId)` deixa de ler/escrever `project` no endereço e sempre envia
  `project_id: projectId` em `UsageQuery`. As opções de agente vêm de `api.getUsageAgents(projectId)` (endpoint já aceita
  `project_id`), com chave `queryKeys.usageAgents(projectId)`. `UsageFilters` perde o select "Projeto" e as props
  `projects`/`onProjectChange`; o filtro local por `project_id` some (a API já devolve só os do projeto).
- **Rationale**: FR-003/FR-011 — mesmos números que a página global filtrada pelo projeto, porque é a mesma chamada
  com o mesmo `project_id`. Nenhuma mudança no backend.
- **Alternatives**: continuar buscando todos os agentes e filtrar no cliente — tráfego desnecessário e chave de cache global.

## R4. Redirecionamento de `/usage`

- **Decision**: a rota `usage` (fora de `SettingsLayout`) renderiza `LegacyUsageRedirect`:
  1. espera `listProjects` e o usuário atual (para ler os recentes);
  2. destino = `?project=` se existir na lista; senão o projeto recente mais novo que ainda existe; senão `/`
     (a página inicial aplica a regra dela, incluindo o primeiro projeto ou a mensagem de "crie um projeto");
  3. preserva `period`, `from`, `to`, `source`, `status`; preserva `agent` só quando o destino veio do `?project=` do
     link (com projeto escolhido no link, a 020 já garantia que o agente era desse projeto); remove `project`;
  4. `<Navigate replace>` para `/projects/:id/settings/usage?<filtros>`.
  Subcaminhos `/usage/*` caem no `*` global (→ `/`), como hoje.
- **Rationale**: FR-006 e SC-004 (nunca página de erro). `replace` evita que o voltar do navegador caia no
  redirecionamento de novo. Descartar o agente quando o projeto vem do fallback evita um filtro de agente de outro projeto
  (que daria zero e não apareceria na lista).
- **Alternatives**: manter `/usage` como página com aviso — contraria "mover"; redirecionar sempre para `/` — perde o
  contexto do link.

## R5. Trocar de projeto estando na aba Consumo

- **Decision**: nada novo: `switchProjectPath` já preserva seção e aba, então `/projects/a/settings/usage` →
  `/projects/b/settings/usage`. A query string (filtros) não é levada, como nas outras seções.
- **Rationale**: FR-008 atendido pelo mecanismo existente; o filtro de agente é por projeto, então levá-lo seria errado,
  e voltar aos padrões é previsível. Teste novo em `paths.test.ts` documenta o caso.
- **Alternatives**: carregar período/origem/status para o novo projeto — possível depois, não pedido.

## R6. Título, cabeçalho e navegação

- **Decision**: título do documento continua `Propriedades · <projeto>` nas duas abas (como Entregas/Pipelines, que não
  mudam o título por aba). As abas ficam em `RouteTabs` com `label="Propriedades"`; o painel de consumo mantém o subtítulo
  explicativo da 020 sem o `<h1>Consumo</h1>` (a aba já nomeia a seção). `ProjectSidebar` volta a ser só `PROJECT_ITEMS`
  (Propriedades por último); `UsageSidebar`, `USAGE_PATH`, `usagePath`, `isUsagePath` e o ramo do `AppShell` são removidos.
  `USAGE_LABEL` ('Consumo') fica como rótulo da aba.
- **Rationale**: FR-004/FR-005; menos código morto.

## R7. Tempo real e permissões

- **Decision**: sem mudança. O painel da 020 não era invalidado por WebSocket e continua assim (os dados atualizam ao
  reabrir/refocar, como hoje). Quem acessa Propriedades acessa a aba (FR-009); os endpoints `/usage` seguem exigindo
  só autenticação.
