# Research: Configuração Global do Aplicativo

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

Não há `NEEDS CLARIFICATION` no Technical Context; as decisões abaixo cobrem as escolhas de design que a spec deixou em aberto.

## R1. Armazenamento: tabela de linha única com colunas tipadas

- **Decision**: nova tabela `app_settings` com uma única linha (`id SMALLINT PRIMARY KEY CHECK (id = 1)`), colunas `instance_name VARCHAR(60) NULL` e `new_project_auto_advance JSONB NOT NULL`. A linha é criada pela migração `0005` com os valores padrão.
- **Rationale**: são 2 configurações com tipos diferentes e validação própria. Colunas tipadas mantêm o banco honesto e deixam o Pydantic validar o resto. O `CHECK` garante o "conjunto único para a instância" (FR-009) no próprio banco.
- **Alternatives considered**:
  - Tabela chave-valor (`key`, `value JSONB`): mais flexível para crescer, mas sem tipo no banco, com validação espalhada e precisando de seed por chave. Não compensa com 2 configurações.
  - 5 colunas booleanas para o avanço automático: amarra o schema à lista de colunas do Kanban; uma mudança no Kanban passaria a exigir migração em dois lugares.
  - Arquivo/variável de ambiente: não atende SC-006 nem a edição pela tela.

## R2. Precedência entre tela e ambiente (FR-012)

- **Decision**: `instance_name = NULL` significa "usar o padrão", que é `AGENTIC_APP_NAME` (padrão do código: "Agentic Dev Control Plane"). Ao salvar pela tela, grava-se o valor explícito, que passa a prevalecer. "Restaurar padrões" volta a gravar `NULL`. A API sempre devolve o **valor em vigor** já resolvido.
- **Rationale**: o ambiente define só o valor inicial, como pede FR-012, e uma instância que nunca usou a tela continua seguindo `AGENTIC_APP_NAME` sem precisar de seed dependente do ambiente na migração.
- **Alternatives considered**: copiar `AGENTIC_APP_NAME` para o banco na migração. Rejeitado porque a migração dependeria do ambiente de quem a roda, e uma troca posterior da variável seria ignorada mesmo sem ninguém ter usado a tela.
- **Consequência visível**: hoje a marca da navbar e o sufixo do título estão fixos como "Agentic Dev". Com esta feature passam a mostrar o nome da instância, cujo padrão é "Agentic Dev Control Plane". Instâncias que queiram manter o texto curto definem `AGENTIC_APP_NAME="Agentic Dev"` ou alteram pela tela. O título do OpenAPI (`FastAPI(title=...)`) continua vindo do ambiente.

## R3. Formato do avanço automático padrão

- **Decision**: objeto JSON `{coluna: bool}` com exatamente as colunas que têm próxima coluna (`KanbanColumn.next() is not None`: backlog, todo, doing, review, staging). Na leitura, chaves ausentes valem `false` e chaves desconhecidas são ignoradas. Na escrita, o schema estrito exige exatamente essas 5 chaves com valores booleanos (422 caso contrário).
- **Rationale**: a leitura tolerante sobrevive a mudanças futuras no Kanban sem quebrar a página; a escrita estrita atende FR-007. A lista de colunas vem do enum, sem duplicação.
- **Alternatives considered**: lista de colunas ligadas (`["todo", "review"]`). Funciona, mas é menos direto de mapear para os 5 interruptores e para o contrato.

## R4. Aplicação na criação de projeto (FR-012, SC-005)

- **Decision**: `create_project` lê as configurações na mesma sessão e usa `new_project_auto_advance.get(col, False)` em cada `ColumnConfig`; `production` é sempre `false`. Nada é escrito em projetos existentes. A criação sob demanda de `ColumnConfig` ausente (`projects.py`, `auto_advance=False`) continua igual, como diz a spec (Edge Cases).
- **Rationale**: é o único ponto em que projetos nascem. A leitura é um `session.get(AppSettings, 1)`, sem custo relevante.

## R5. API REST

- **Decision**: `GET /api/v1/settings` (qualquer usuário autenticado), `PUT /api/v1/settings` (substituição completa, exige `settings.manage`) e `POST /api/v1/settings/reset` (exige `settings.manage`). As três respostas têm o mesmo corpo `AppSettingsRead`. Detalhes em [contracts/settings-api.md](contracts/settings-api.md).
- **Rationale**: a página salva tudo de uma vez (FR-008), então `PUT` com o documento inteiro é o encaixe natural e dá "última gravação vale" sem esforço extra. Um endpoint de reset separado mantém a regra do padrão (R2: `NULL` no nome) no servidor, em vez de o cliente precisar conhecer o valor do ambiente.
- **Alternatives considered**:
  - `PATCH` parcial: não há caso de uso; acrescentaria a semântica de "campo ausente".
  - Devolver `defaults` no `GET` e o cliente fazer `PUT` com eles: gravaria o nome padrão como valor explícito e ele deixaria de acompanhar `AGENTIC_APP_NAME`.
  - Controle otimista de versão: a spec define "última gravação vale" (Edge Cases).

## R6. Permissão `settings.manage`

- **Decision**: novo membro `Permission.SETTINGS_MANAGE = "settings.manage"`. `permissions_for` não muda (administradores recebem todas as permissões). `PUT` e `reset` usam `Depends(require(Permission.SETTINGS_MANAGE))`. O frontend usa `can('settings.manage')`.
- **Rationale**: segue o padrão documentado em `core/permissions.py` ("rotas e frontend só perguntam por permissões"). Com `AGENTIC_ADMIN_USERS` vazio, ninguém tem a permissão e a página fica somente leitura para todos (FR-009).

## R7. Frontend: rota e layout

- **Decision**: rota `/settings` dentro de `AppShell`, fora de `projects/:projectId`. Como `parseProjectPath` devolve `null` para ela, o `AppShell` já não mostra a sidebar do projeto e a navbar não mostra o botão do runner (sem projeto). O botão de engrenagem na navbar (`lucide-react` `Settings`, `aria-label="Configurações globais"`) é um `Link` para `/settings`, com `aria-current="page"` quando ativo. O constante `GLOBAL_SETTINGS_PATH` fica em `routes/paths.ts`.
- **Rationale**: FR-002/FR-003 saem quase de graça da estrutura de rotas da feature 005. Voltar ao projeto: a marca leva a `/`, e `HomeRedirect` abre o projeto mais recente (US1-5); o seletor de projeto e o voltar do navegador também funcionam.
- **Alternatives considered**: modal sobre a página atual. Rejeitado: FR-002 pede endereço próprio que sobrevive ao recarregar.
- **Nota**: o ícone `Settings` hoje é usado pelo item "Configurações" da sidebar do projeto. Como a sidebar não aparece na página global e o botão da navbar tem nome acessível próprio, não há ambiguidade; ainda assim, o botão usa o tooltip "Configurações globais" para diferenciá-lo visualmente (FR-001).

## R8. Frontend: estado, nome da instância e título

- **Decision**:
  - Hook `useAppSettings()` com React Query (`queryKeys.appSettings = ['appSettings']`, `staleTime: Infinity`), usado pela navbar, pelo `useDocumentTitle` e pela página.
  - `useDocumentTitle` passa a usar `instance_name` do cache como sufixo; enquanto carrega, o título mostra só as partes (sem sufixo), sem piscar um nome errado.
  - Ao salvar ou restaurar com sucesso: `queryClient.setQueryData(queryKeys.appSettings, resposta)`. A marca e o título mudam na hora (FR-010, SC-003).
  - Outras abas veem o valor novo ao recarregar (Edge Cases). Não há evento WebSocket, porque o canal atual é por projeto e a spec não pede propagação em tempo real entre abas.
- **Rationale**: mesmo padrão do `usePermissions` e da feature 006 (atualizar o cache em vez de recarregar).

## R9. Formulário

- **Decision**: componente `GlobalSettingsForm` no padrão de `ProjectSettingsForm`/`PipelineSettings`:
  - estado local inicializado da query, montado só depois do carregamento (Edge Case "dados carregando");
  - dirty check comparando `instanceName.trim()` e o mapa de colunas com os valores salvos;
  - validação local (1–60 caracteres após `trim`) com mensagem junto ao campo (`aria-describedby`, `aria-invalid`); os erros 422 do servidor são mapeados para o campo pelo `loc`;
  - Salvar desabilitado sem alterações e durante a gravação (`isPending`), o que cobre o clique duplo;
  - mensagens em `role="status"` (sucesso) e `role="alert"` (erro), mantendo os valores digitados em caso de erro (FR-011, FR-014);
  - "Restaurar padrões" abre o `Modal` existente para confirmar.
- **Somente leitura**: sem `settings.manage`, os campos ficam `readOnly`/`disabled` com `aria-readonly`, os 3 botões não são renderizados e aparece o aviso "Somente administradores podem alterar as configurações globais."
- **Interruptores**: `<input type="checkbox" role="switch">` com `<label>` por coluna, usando os rótulos já exibidos no Kanban (Backlog, To Do, Doing, Review, Staging).

## R10. ADR

- **Decision**: [ADR-0006](adr-0006-global-app-settings.md) registra a tabela `app_settings`, a regra de precedência com o ambiente e a nova permissão, como exige a governança da constituição para mudanças de schema.
