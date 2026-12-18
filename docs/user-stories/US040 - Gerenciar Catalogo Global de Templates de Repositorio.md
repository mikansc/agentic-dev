# US040 - Gerenciar Catálogo Global de Templates de Repositório

## 1. Identificação e Enquadramento
- **ID:** US040
- **Épico / Domínio:** Portfólio, Projetos, Pipelines e Agentes
- **Prioridade:** P2
- **Superfícies:** Interface Web (`/templates`, aba **Gerenciar templates**, editor híbrido formulário/JSON), API REST (`GET/POST /api/v1/repo-templates`, `GET/PUT/DELETE /api/v1/repo-templates/{template_id}`), MCP (`list_repo_templates`, somente leitura)
- **Casos de Uso Relacionados:** [UC038](../use-cases/UC038%20-%20Gerenciar%20Catalogo%20de%20Templates%20de%20Repositorio.md)

## 2. História de Usuário
> **Como** membro ou administrador da plataforma,
> **Quero** manter um catálogo global de templates de repositório definidos em JSON, com parâmetros, arquivos e padrões de projeto,
> **Para que** qualquer projeto da instância possa ser criado a partir de uma estrutura padronizada, sem repetir configuração manual e sem permitir que o template embutido seja removido ou renomeado.

## 3. Contexto e Motivação
- A criação de repositórios por template precisa de um catálogo persistido e reutilizável, em vez de arquivos fixos no código; o template `"em branco"` é semeado no startup e serve como padrão seguro (D1, D15).
- O catálogo é global e editável por qualquer usuário com escopo de escrita, atendendo ao fluxo de plataforma sem exigir papel administrativo (D5, D16).
- O editor híbrido (formulário + JSON) permite editar conteúdo multilinha de Markdown/regras sem escapar `\n`, mantendo a validação estrita do schema (D6).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Listar o catálogo e destacar o template embutido
- **Dado** um usuário autenticado acessando `/templates` e a aba **Gerenciar templates**,
- **Quando** a página carrega,
- **Então** a lista exibe todos os templates com nome, descrição e selo **Embutido** no protegido, ordenados com o embutido primeiro e os demais por nome; o template `"em branco"` aparece como padrão da criação.

### CA02 - Criar e editar template com editor híbrido
- **Dado** um usuário com escopo de escrita,
- **Quando** aciona **Novo template** (ou **Editar** em um existente), preenche nome, descrição, parâmetros, arquivos e padrões do projeto no formulário ou cola o JSON completo e salva,
- **Então** o frontend envia `POST /api/v1/repo-templates` (ou `PUT /api/v1/repo-templates/{template_id}`), o backend valida o schema, persiste a alteração e responde `201`/`200`; o catálogo é recarregado e a mudança passa a valer na aba **Criar projeto**.

### CA03 - Excluir template não embutido com confirmação
- **Dado** um template `is_builtin = false`,
- **Quando** o usuário aciona **Excluir** e confirma no diálogo,
- **Então** o frontend envia `DELETE /api/v1/repo-templates/{template_id}`, o backend remove a linha e responde `204`, e o template deixa de aparecer no catálogo.

### CA04 - Proteção do template embutido e validação do schema
- **Dado** o template `"em branco"` (`is_builtin = true`) ou um payload inválido,
- **Quando** o usuário tenta renomeá-lo/excluí-lo ou salva arquivos/parâmetros fora das regras,
- **Então** o backend recusa com `409 template_protected` ou `422 validation_error`, a UI exibe a mensagem correspondente e nenhuma alteração parcial é persistida.

## 5. Regras e Restrições de Negócio
- **RN01:** O catálogo é global à instância, sem ACL por projeto; leitura exige `read` ou `write`, e escrita exige `write`.
- **RN02:** O nome é único sem diferenciar maiúsculas, tem 1–200 caracteres e não aceita caracteres de controle.
- **RN03:** O template embutido `"em branco"` não pode ser renomeado nem excluído; `definition` e `description` continuam editáveis.
- **RN04:** A `definition` aceita somente `parameters`, `files` e `project_defaults`; limites de 100 arquivos, 256 KiB por arquivo e 1 MiB no total, em UTF-8.
- **RN05:** Caminhos de arquivo são relativos e POSIX: sem espaços nas extremidades, caracteres de controle, `\`, `//`, `/` inicial ou final, `~` inicial, segmentos vazios, `.` ou `..`; o primeiro segmento não pode ser `.git` (sem diferenciar maiúsculas) e caminhos normalizados não podem se repetir. A interpolação `{{variavel}}` é lexical e ocorre na instanciação, não no cadastro.

## 6. Cenários de Borda e Segurança
- **CB01 - Nome duplicado:** Criação ou renomeação com nome já usado retorna `409 conflict` ("Repository template name already in use") sem alterar o catálogo.
- **CB02 - JSON inválido durante a edição:** A troca do modo JSON para o formulário é bloqueada enquanto houver erro de sintaxe, com o erro exibido inline; campos gerenciados pelo servidor são descartados ao salvar.
- **CB03 - Token de leitura tentando escrever:** Requisições `POST`/`PUT`/`DELETE` com token `read` são recusadas com `403`; a listagem continua disponível.
- **CB04 - Template removido em uso:** A exclusão remove o template do catálogo; projetos já criados a partir dele não são afetados, pois os arquivos e padrões foram materializados na criação.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** CRUD completo no catálogo global, template embutido protegido contra renomeação/exclusão, validação de schema e limites, editor híbrido funcional e `list_repo_templates` disponível no MCP.
- **Referências no Código:** `backend/app/api/v1/repo_templates.py`, `backend/app/services/repo_templates.py`, `backend/app/schemas/repo_template.py`, `backend/app/models/repo_template.py`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/templates/TemplateManage.tsx`, `frontend/src/components/templates/TemplateEditor.tsx`, `frontend/src/components/templates/templateDraft.ts`, `frontend/src/hooks/useRepoTemplates.ts`, `mcp-server/agentic_mcp/tools/templates.py`.
- **Specs e ADRs Associados:** `docs/adr/449a84ee-D1-schema-json-tabela-global-repo-templates.md`, `docs/adr/449a84ee-D5-contrato-rest-de-templates-instanciacao.md`, `docs/adr/449a84ee-D6-pagina-dedicada-templates-com-editor-hib.md`, `docs/adr/449a84ee-D7-novas-tools-mcp-list-repo-templates-e-cr.md`.
