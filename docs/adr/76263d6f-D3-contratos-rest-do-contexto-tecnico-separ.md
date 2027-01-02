# ADR: Contratos REST, autorização e controle de concorrência do contexto técnico do épico

## Contexto
O preparo de contexto pré-refinamento técnico precisa permitir que qualquer membro ou administrador autenticado — mesmo sem acesso aos repositórios GitHub do projeto e sem Local Runner conectado — edite notas, anexe/remova arquivos Markdown e gerencie links em lote. Em contrapartida, o início do refinamento técnico dispara execução no runner e congela permanentemente o contexto, devendo ser restrito a quem possui acesso aos repositórios e protegido contra sobrescritas concorrentes ou mudanças de última hora enquanto o diálogo de confirmação está aberto.

## Decisão
1. Incluir `technical_context_revision` e `technical_context` (notas, metadados de arquivos sem `content`, links e `limits`) em `EpicRead`, deixando `EpicSummary` inalterado.
2. Criar sub-rotas dedicadas em `/api/v1/projects/{project_id}/epics/{epic_id}/technical/context` (`PUT /notes`, `POST /files`, `GET /files/{file_id}`, `DELETE /files/{file_id}`, `POST /links`, `DELETE /links/{link_id}`) autenticadas via `CurrentUserDep`, sem `repo_access.require_dispatch_access`.
3. Exigir `expected_revision` em `PUT /notes` e `expected_context_revision` em `POST /api/v1/projects/{project_id}/epics/{epic_id}/technical/start` (este último mantendo `repo_access.require_dispatch_access`).
4. Executar todas as mutações e `start_technical` sob `SELECT ... FOR UPDATE` da linha `Epic`, validando estado, concorrência (`409 technical_context_changed`, `409 technical_started`), agente e runner antes de persistir `DiscoverIdea` e `TechRound`, e emitindo `EPIC_UPDATED` após o `commit`.

## Consequências
- Separação limpa de permissões (`RNF-01`) e falha atômica segura (`RNF-05`): qualquer erro pré-despacho mantém o contexto intacto e editável.
- `GET .../files/{file_id}` carrega o conteúdo Markdown sob demanda em qualquer estágio do épico sem sobrecarregar `GET /epics/{id}` (`RNF-06`).
- `POST .../technical/start` passa a recusar chamadas sem `expected_context_revision` (`422`) ou com revisão defasada (`409 technical_context_changed`).

## Alternativas
- **Embutir notas em `PATCH /epics/{id}`:** rejeitada por misturar campos com regras de ciclo de vida e concorrência distintas.
- **Aceitar `POST .../technical/start` sem revisão quando o body vier vazio:** rejeitada por anular a confirmação obrigatória exigida em `RF-09` e `RF-15`.