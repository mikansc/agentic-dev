# Contract: UI de Configurações Globais

## Rota

| Endereço | Elemento | Layout |
|---|---|---|
| `/settings` | `GlobalSettingsPage` | dentro de `AppShell`; sem sidebar de projeto (FR-003) |

- Abrir ou recarregar `/settings` exibe a página (FR-002). O servidor já devolve `index.html` para rotas do SPA (`SpaStaticFiles`).
- As rotas existentes, inclusive `/projects/:id/settings`, não mudam (FR-015).
- Título da aba: `Configurações globais · <nome da instância>` (FR-004).

## Navbar (todas as páginas)

- **Marca**: ícone + `instance_name` em vigor (antes, o texto fixo "Agentic Dev"). Continua levando a `/`.
- **Botão de Configurações globais**: `Link` para `/settings`, ícone de engrenagem, `aria-label` e `title` "Configurações globais", `aria-current="page"` quando a rota está ativa. Fica à direita, depois do `Spacer` (FR-001, SC-001).

## Título das abas (todas as páginas)

- `useDocumentTitle(...partes)` → `partes · <instance_name>`. Enquanto o nome carrega, só `partes` (ou vazio).

## Página

```text
h1  Configurações globais
p   Estas configurações valem para toda a aplicação, não para um projeto específico.
[aviso somente leitura, se não tiver settings.manage]

section  h2 Instância
  label  Nome da instância   [input text, maxLength 60]
  help   Exibido na barra superior e no título das abas.
  erro   (junto ao campo)

section  h2 Novos projetos
  p      Avanço automático padrão das colunas. Vale só para projetos criados depois; projetos existentes não mudam.
  switch Backlog | To Do | Doing | Review | Staging   (role="switch", label = COLUMN_LABELS)

footer  [Restaurar padrões]          [Descartar alterações] [Salvar]
status  role="status" (sucesso) / role="alert" (erro)
```

## Estados

| Estado | Comportamento |
|---|---|
| Carregando | "Carregando…"; formulário não renderizado |
| Erro ao carregar | mensagem de erro (`ErrorText`) |
| Sem alterações | Salvar e Descartar desabilitados |
| Com alterações | Salvar e Descartar habilitados; nova edição apaga a mensagem anterior |
| Salvando | Salvar desabilitado (clique duplo = 1 gravação) |
| Sucesso | "Alterações salvas" (`role="status"`); cache `appSettings` atualizado; marca e título mudam na hora |
| Erro (rede/5xx) | mensagem em `role="alert"`; valores digitados mantidos |
| Erro 422 | mensagem junto ao campo do `loc` |
| Inválido localmente | Salvar bloqueado ao clicar; mensagem junto ao campo; `aria-invalid` |
| Restaurar padrões | abre `Modal` de confirmação; Confirmar → `POST /settings/reset`, formulário reinicia com a resposta e mostra "Padrões restaurados"; Cancelar → nada muda |
| Somente leitura | campos `readOnly`/`disabled` com `aria-readonly`; sem os 3 botões; aviso "Somente administradores podem alterar as configurações globais." |

- Sair da página descarta alterações sem aviso.

## Testes (Vitest + Testing Library)

- `GlobalSettingsForm.test.tsx`: dirty check; validação de nome (vazio, 61 caracteres, espaços); salvar envia o payload com `trim()` e atualiza o cache; erro mantém os valores; 422 mapeado ao campo; descartar; restaurar com confirmar/cancelar; modo somente leitura (sem botões, campos anunciados como somente leitura).
- `Navbar` (novo teste ou em `AppRoutes.test.tsx`): botão "Configurações globais" presente com e sem projeto; marca mostra o `instance_name`.
- `AppRoutes.test.tsx`: `/settings` renderiza a página sem a sidebar; `/projects/:id/settings` continua sendo a página do projeto.
- `useDocumentTitle`: sufixo com o nome da instância.
