# ADR: Contrato REST global /api/v1/agent-tags e trava transacional de exclusão em uso

## Contexto
O catálogo de tags é compartilhado por todos os projetos e gerenciável tanto por membros quanto por administradores na interface web e via MCP (`RF-01`, `RF-05`, `RF-18`, `RNF-01`). Tags sem vínculo devem ser excluídas diretamente (`RF-08`), enquanto tags em uso exigem confirmação explícita informando quantos agentes e quantos projetos serão afetados (`RF-07`).

## Decisão
- Montar o recurso global `/api/v1/agent-tags` em `app/main.py` sob a política padrão de autenticação (`AuthMiddleware`: leitura para qualquer credencial autenticada, escrita exigindo sessão web com `Origin` válido ou PAT de escopo `write`, sem `Permission` exclusiva de administrador).
- Incluir em `AgentTagRead` os contadores `agent_count`, `global_agent_count` e `project_count` (igual ao total de projetos da instância se `global_agent_count > 0`, ou ao número de `project_id` distintos entre agentes locais vinculados caso contrário).
- Proteger `DELETE /api/v1/agent-tags/{tag_id}` com o query param `confirm: bool = False`: sem vínculos, responde `204` imediatamente; com vínculos e `confirm=false`, responde `409` (`code='tag_in_use'`) com os contadores atualizados; com `confirm=true`, remove a tag e desvincula os agentes via `ON DELETE CASCADE`.

## Consequências
- Garantia transacional contra condição de corrida (se outro usuário vincular a tag antes do clique de exclusão sem confirmação, a API barra com `409 tag_in_use` e devolve o impacto real).
- Paridade natural entre interface web, clientes REST e tools do servidor MCP.

## Alternativas
- **Rotas sob `/projects/{project_id}/agent-tags`:** rejeitada por acoplar artificialmente um recurso da instância a um `project_id`.
- **Exclusão sempre bloqueada enquanto em uso (como `DELETE /agents/{id}`):** rejeitada por contrariar diretamente `RF-07`, que exige desvinculação automática mediante confirmação.