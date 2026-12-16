# ADR: Ferramentas MCP para notas pessoais e ferramenta reopen_note dedicada

## Contexto

O MCP Server (`agentic_mcp`) segue a convenção de uma operação por ação do Agentic Dev, atuando como cliente fino sobre `/api/v1` com o token pessoal do chamador, descrições/erros em português, anotações `READ_ONLY`/`WRITE`/`DESTRUCTIVE` e paginação `limit`/`offset`. Restava decidir (QA-03) se a reabertura de notas seria uma ferramenta própria ou um parâmetro em `update_note`.

## Decisão

Adicionar o módulo `mcp-server/agentic_mcp/tools/notes.py` registrado em `build_server()` com:

- `list_notes` (`READ_ONLY`): `GET /notes` com `status` (padrão `"active"`; aceita `"active"`, `"archived"` ou `"all"`, omitindo o query param quando `"all"`), `project_id`, `unassigned_only`, `include_unassigned`, `limit`, `offset`.
- `get_note` (`READ_ONLY`): `GET /notes/{note_id}`.
- `create_note` (`WRITE`): `POST /notes` com `text` e `project_id` opcional.
- `update_note` (`WRITE`): `PATCH /notes/{note_id}` com `text`, `project_id` e `clear_project: bool = False` (rejeita combinação `project_id` + `clear_project=true` e payload vazio; usa `keep_null=["project_id"]`).
- `archive_note` (`WRITE`): `POST /notes/{note_id}/archive` (reversível, sem `confirm=true`).
- `reopen_note` (`WRITE`): `POST /notes/{note_id}/reopen`.

Atualizar `INSTRUCTIONS` em `server.py` explicando que notas são pessoais, não têm exclusão definitiva e são levadas ao Discover lendo o texto e invocando `create_idea`.

## Consequências

- Simetria 1:1 entre ferramentas MCP e rotas REST.
- Assistentes externos podem arquivar e reabrir notas com intenções explícitas e sem prompts de confirmação desnecessários.
- `delete_note` entra explicitamente na lista `OUT_OF_SCOPE` de `tests/contract/test_tools.py` para blindar `RF-04`.

## Alternativas

- **Parâmetro `status` em `update_note`**: menos uma ferramenta, mas acopla edição de conteúdo a transições de ciclo de vida e quebra a simetria com `archive_note`.
- **`archive_note` com `DESTRUCTIVE` + `confirm=true`**: contradiz o padrão do catálogo, que reserva `confirm=true` para ações irreversíveis.