# ADR: Vínculo declarativo via tag_ids e filtragem por tags em /projects/{project_id}/agents

## Contexto
Os agentes precisam receber e remover tags tanto pelo formulário completo (criação, edição e duplicação) quanto pelo atalho rápido na listagem (`RF-04`, `RF-09`, `RF-16`), sem incrementar `Agent.version` (`RF-17`), além de oferecer filtragem por múltiplas tags (`E`/`OU`), `Sem tag`, escopo e busca textual com paridade para assistentes externos via MCP (`RF-11` a `RF-14`, `RF-18`).

## Decisão
- Incluir `tags: list[AgentTagRef]` em `AgentRead` e `AgentDetail`, mantendo `AgentSummary` e `StepSpec` sem tags.
- Aceitar `tag_ids: list[uuid.UUID]` em `AgentCreate` (padrão `[]`) e `AgentUpdate` (opcional; quando enviado, substitui os vínculos do agente sem tocar em `Agent.version`). Validar unicidade na lista, teto de 20 tags e existência de todos os IDs (`422 validation_error`).
- Suportar em `GET /api/v1/projects/{project_id}/agents` os parâmetros opcionais `scope` (`all`|`project`|`global`), `q` (restrito a nome, descrição, modelo e skills), `tag_ids` (lista de UUIDs), `tag_mode` (`and`|`or`, padrão `and`) e `untagged` (`bool`, mutuamente exclusivo com `tag_ids` sob `422`), combinando dimensões distintas sempre em `AND`.

## Consequências
- Um único contrato `PATCH` atende edição completa, atalho rápido na listagem e `update_agent` no MCP.
- O backend permanece a fonte única das regras de validação e filtragem para clientes REST e MCP, mantendo chamadas sem parâmetros 100% retrocompatíveis.

## Alternativas
- **Endpoints granulares `POST/DELETE /agents/{id}/tags/{tag_id}`:** rejeitados por duplicar superfície de API e tools MCP para uma lista pequena (máx. 20 itens).
- **Filtragem implementada apenas no MCP e no React:** rejeitada por duplicar a lógica de combinação `scope + q + tags (E/OU) + untagged` em Python (MCP) e TypeScript.