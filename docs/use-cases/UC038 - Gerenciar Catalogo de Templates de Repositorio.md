# UC038 - Gerenciar Catálogo de Templates de Repositório

## 1. Visão Geral
- **ID:** UC038
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Manter um catálogo global de templates de repositório definidos em JSON (parâmetros, arquivos e padrões de projeto), permitindo listar, criar, editar e excluir templates reutilizados na criação de repositórios e projetos, com proteção do template embutido `"em branco"` e validação estrita do schema.
- **Superfícies de Acesso:** Interface Web (`/templates`, aba **Gerenciar templates**, com editor híbrido formulário/JSON), API REST (`GET/POST /api/v1/repo-templates`, `GET/PUT/DELETE /api/v1/repo-templates/{template_id}`), MCP (`list_repo_templates`, somente leitura).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado com escopo de escrita (membro ou administrador).
- **Atores Secundários:** Frontend `/templates`, servidor MCP (leitura do catálogo), banco de dados da instância.
- **Pré-condições de Permissão:**
  - Sessão web autenticada ou token pessoal com escopo `write` para criar, editar e excluir; leitura aceita `read` ou `write`.
  - O catálogo é global (não há ACL por projeto) e a gestão não exige papel administrativo: qualquer usuário autenticado com escrita pode alterá-lo (D1, D5, D16).

## 3. Pré-condições
- Usuário autenticado na aplicação.
- No startup do backend, o template embutido e protegido `"em branco"` já foi semeado de forma idempotente em `repo_templates` (D1, D15).
- Ao menos um template existe no catálogo para que a aba **Criar projeto** ofereça opções.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Criação: template persistido em `repo_templates` com `is_builtin = false`, `name` único (comparação sem diferenciar maiúsculas), `definition` validada e resposta `201 Created` (`RepoTemplateRead`).
  - Edição: apenas os campos enviados são alterados (`name`, `description`, `definition`); resposta `200 OK` com o template atualizado.
  - Exclusão: linha removida de `repo_templates` e resposta `204 No Content`; o template deixa de aparecer na aba **Criar projeto**.
  - Listagem: templates ordenados com o embutido primeiro e, dentro de cada grupo, por nome (ordem alfabética sem diferenciar maiúsculas).
- **Em caso de falha:**
  - Nenhuma alteração parcial é persistida: validação e unicidade acontecem antes do `commit`; o template embutido permanece intacto.

## 5. Fluxo Principal
1. O usuário abre **Templates** na navegação do shell ou pela paleta de comandos (`Cmd/Ctrl-K`) e seleciona a aba **Gerenciar templates** em `/templates`.
2. O frontend consulta `GET /api/v1/repo-templates` e lista os templates cadastrados, destacando o embutido com o selo **Embutido** e exibindo descrição e ações **Editar** e **Excluir**.
3. Para criar, o usuário aciona **Novo template**, preenche nome, descrição opcional, parâmetros, arquivos e padrões do projeto no formulário assistido (ou cola o JSON completo na aba **JSON**) e confirma.
4. O frontend valida localmente as regras de formulário e envia `POST /api/v1/repo-templates` com `{name, description, definition}`.
5. O backend valida o payload com Pydantic (`extra = "forbid"`), confirma que o nome não colide com outro template (case-insensitive), persiste a linha e responde `201 Created`.
6. Para editar, o usuário aciona **Editar** em um template, altera os campos desejados e confirma; o frontend envia `PUT /api/v1/repo-templates/{template_id}` com `description` e `definition` completos (`parameters`, `files` e `project_defaults`) e, apenas para templates não embutidos, também `name`; o nome do template embutido é omitido do payload.
7. O backend valida o payload e a unicidade do novo nome (quando alterado), atualiza os campos enviados e responde `200 OK` com o template atualizado.
8. Para excluir, o usuário aciona **Excluir** em um template não embutido, confirma no diálogo `ConfirmDialog` e o frontend envia `DELETE /api/v1/repo-templates/{template_id}`.
9. O backend localiza o template, recusa a exclusão de template embutido com `409 template_protected`, remove a linha e responde `204 No Content`.
10. O frontend invalida a query do catálogo e recarrega a lista; as alterações passam a valer imediatamente na aba **Criar projeto**.

## 6. Fluxos Alternativos
- **FA01 - Editor híbrido formulário/JSON:**
  1. O usuário alterna entre **Formulário** e **JSON** no `TemplateEditor`.
  2. Ao salvar em modo JSON, o payload é convertido para o formato assistido antes da validação; se o JSON for sintaticamente inválido, a troca para o formulário é bloqueada e o erro é exibido inline.
  3. Campos gerenciados pelo servidor (`id`, `is_builtin`, `created_at`, `updated_at`) são descartados ao salvar.
- **FA02 - Template embutido "em branco":**
  1. O catálogo sempre contém o template `"em branco"` com `is_builtin = true`, descrição "Template inicial em branco com estrutura base do repositório." e arquivos base (`README.md`, `AGENTS.md`, `.agents/rules/graphify.md`, `.agents/rules/rtk.md`).
  2. O nome do embutido é somente leitura e a exclusão fica desabilitada; a definição e a descrição ainda podem ser editadas.
- **FA03 - Gestão por API REST ou leitura via MCP:**
  1. Clientes autenticados podem executar o CRUD diretamente em `/api/v1/repo-templates`.
  2. O MCP expõe apenas `list_repo_templates` (leitura), com nome, descrição, `is_builtin`, `parameters`, `project_defaults` e caminhos de `files` (sem conteúdo); criação e edição continuam restritas à web ou à API REST (D7).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `401 unauthenticated` | Ausência de sessão ou token válido | Recusa a requisição; o frontend redireciona para `/login`. |
| `403 forbidden` / `token_read_only` | Token de escopo `read` tentando criar, editar ou excluir | Recusa a escrita informando falta de permissão; leitura continua permitida. |
| `404 not_found` | `template_id` inexistente em `GET`, `PUT` ou `DELETE` | Retorna "Repository template not found" sem alterar o catálogo. |
| `409 conflict` | Nome já usado por outro template (case-insensitive) | Recusa criação/renomeação com "Repository template name already in use". |
| `409 template_protected` | Tentativa de renomear ou excluir o template embutido | Recusa a operação e preserva o template; a UI informa "Template embutido protegido". |
| `422 validation_error` | Payload inválido: nome vazio, `definition` fora do schema, arquivo com caminho inválido, parâmetro duplicado, tipo/opção inválida ou limite de tamanho excedido | Retorna os erros de validação por campo (`loc`/`msg`) e não persiste nada. |

## 8. Regras de Negócio
- **RN01:** O catálogo é global à instância: um template cadastrado fica disponível para todos os projetos, sem vínculo de propriedade ou ACL por projeto.
- **RN02:** O template embutido `"em branco"` (`is_builtin = true`) não pode ser renomeado nem excluído; sua `definition` e `description` podem ser atualizadas. A remoção do nome ou da linha é bloqueada com `template_protected`.
- **RN03:** O `name` é único no catálogo, comparado sem diferenciar maiúsculas/minúsculas, tem entre 1 e 200 caracteres e não aceita caracteres de controle.
- **RN04:** A `definition` aceita apenas `parameters`, `files` e `project_defaults` (`extra = "forbid"`). Limites: até 100 arquivos, 256 KiB por arquivo e 1 MiB no total, sempre UTF-8.
- **RN05:** Caminhos em `files` são relativos e POSIX: não podem ser vazios nem ter espaços nas extremidades, não podem conter caracteres de controle, `\`, `//` ou terminar em `/`, não podem começar com `/` ou `~`, não podem ter segmentos vazios, `.` ou `..`, e o primeiro segmento não pode ser `.git` (comparação sem diferenciar maiúsculas). Caminhos são normalizados e não podem se repetir (D1, RNF-05).
- **RN06:** Parâmetros declaram `name` (identificador `[a-zA-Z_][a-zA-Z0-9_]*`), `type` (`string`, `boolean` ou `select`), `label`, `description`, `required`, `default` e `options`. O nome não pode colidir com as variáveis embutidas `repo_name`, `owner`, `project_name`, `description` e `default_branch`; `select` exige `options` não vazias e `default` entre elas.
- **RN07:** A interpolação usa substituição lexical de `{{variavel}}` (sem condicionais ou loops) e ocorre na instanciação do template, não no cadastro (D1).
- **RN08:** A listagem ordena o template embutido primeiro (`is_builtin DESC`) e os demais por `name` em ordem alfabética case-insensitive.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/repo-templates`, `POST /api/v1/repo-templates`, `GET /api/v1/repo-templates/{template_id}`, `PUT /api/v1/repo-templates/{template_id}`, `DELETE /api/v1/repo-templates/{template_id}`, MCP `list_repo_templates`.
- **Modelos / Tabelas Principais:** `repo_templates` (`id`, `name` único, `description`, `is_builtin`, `definition` JSON com `parameters`, `files`, `project_defaults`, `created_at`, `updated_at`).
- **Arquivos de Referência no Código:** `backend/app/api/v1/repo_templates.py`, `backend/app/services/repo_templates.py`, `backend/app/schemas/repo_template.py`, `backend/app/models/repo_template.py`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/templates/TemplateManage.tsx`, `frontend/src/components/templates/TemplateEditor.tsx`, `frontend/src/components/templates/templateDraft.ts`, `frontend/src/hooks/useRepoTemplates.ts`, `mcp-server/agentic_mcp/tools/templates.py`.
- **Specs e ADRs Relacionados:** `docs/adr/449a84ee-D1-schema-json-tabela-global-repo-templates.md`, `docs/adr/449a84ee-D5-contrato-rest-de-templates-instanciacao.md`, `docs/adr/449a84ee-D6-pagina-dedicada-templates-com-editor-hib.md`, `docs/adr/449a84ee-D7-novas-tools-mcp-list-repo-templates-e-cr.md`.
