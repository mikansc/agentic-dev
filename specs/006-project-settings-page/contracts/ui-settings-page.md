# Contract: Página de Configurações (UI)

## Rota

| URL | Página | Título da aba |
|---|---|---|
| `/projects/:projectId/settings` | `SettingsPage` → `ProjectSettingsForm` | `Configurações · <nome do projeto> · Agentic Dev` |

- Filha de `projects/:projectId` (usa o carregamento, o 404 e o `ProjectContext` do `ProjectLayout`).
- `switchProjectPath('/projects/A/settings', 'B') === '/projects/B/settings'`.
- `projectPath(id, 'settings') === '/projects/<id>/settings'`.

## Sidebar

Ordem dos itens: Kanban, Entregas, Pipelines, Agentes, **Configurações**.

| Propriedade | Valor |
|---|---|
| Destino | `projectPath(projectId, 'settings')` |
| Ícone | lucide `Settings` (engrenagem) |
| Rótulo | "Configurações" |
| Recolhida | só o ícone; `title="Configurações"`; `aria-label="Configurações"` |
| Página atual | `aria-current="page"` (via `NavLink`) |

## Formulário (`ProjectSettingsForm`)

Elementos, na ordem do documento:

| Elemento | Rótulo acessível | Comportamento |
|---|---|---|
| Título da página | heading "Configurações do projeto" | — |
| Input de texto | "Nome" | valor inicial `project.name`; `maxLength=200`; com erro: `aria-invalid="true"` e `aria-describedby` apontando para a mensagem |
| Textarea | "Descrição" | valor inicial `project.description ?? ''`; múltiplas linhas |
| Input de texto `readOnly` | "Repositório" | valor `project.repo_url` (como cadastrado); focável e copiável |
| Link com estilo de botão | "Abrir repositório em nova aba" | `href=repoWebUrl(repo_url)`, `target="_blank"`, `rel="noopener noreferrer"`, ícone `ExternalLink` |
| Botão submit | "Salvar" | desabilitado se não houver alterações, se o nome for inválido ou durante a gravação |
| Botão | "Descartar alterações" | desabilitado se não houver alterações ou durante a gravação; restaura os valores salvos |
| Região `role="status"` | — | "Alterações salvas" após sucesso; vazia após nova edição |
| `ErrorText role="alert"` | — | mensagem de erro do salvamento; valores digitados mantidos |

Mensagens de validação do nome (exibidas junto ao campo, depois que o campo foi editado ou numa tentativa de envio):

- vazio/só espaços: "Informe o nome do projeto."
- acima de 200 caracteres: "Use no máximo 200 caracteres."

## `repoWebUrl(repoUrl: string): string`

| Entrada | Saída |
|---|---|
| `https://github.com/acme/demo` | `https://github.com/acme/demo` |
| `https://github.com/acme/demo.git` | `https://github.com/acme/demo` |
| `https://github.com/acme/demo/` | `https://github.com/acme/demo` |
| `git@github.com:acme/demo.git` | `https://github.com/acme/demo` |
| `git@github.com:acme/demo` | `https://github.com/acme/demo` |
| qualquer outra string | inalterada |

## Testes Vitest obrigatórios

- `repoUrl.test.ts`: cada linha da tabela acima.
- `paths.test.ts`: `switchProjectPath` e `parseProjectPath` para `settings`.
- `Sidebar.test.tsx`: item "Configurações" é o último, aponta para `/projects/<id>/settings` e tem `title` quando recolhida.
- `ProjectSettingsForm.test.tsx`:
  1. campos iniciam com os valores do projeto; Salvar e Descartar desabilitados;
  2. editar o nome habilita Salvar; salvar envia exatamente `{ name, description }` com o nome sem espaços nas pontas e mostra "Alterações salvas";
  3. após salvar, `queryKeys.project(id)` e `queryKeys.projects` contêm o novo nome;
  4. nome só com espaços: Salvar desabilitado e mensagem junto ao campo;
  5. descrição apagada é enviada como `null`;
  6. Descartar restaura os valores;
  7. erro da API: mensagem `role="alert"` e valores mantidos;
  8. campo Repositório tem `readOnly` e o link tem `target="_blank"`, `rel` contendo `noopener` e `href` convertido para URL SSH.
