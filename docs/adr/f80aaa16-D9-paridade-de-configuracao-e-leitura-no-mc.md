# ADR: Paridade de configuração e leitura de fallback no MCP Server

## Contexto
Em `mcp-server/agentic_mcp/tools/config.py`, `create_agent` e `update_agent` não expõem campos de fallback (e ainda descrevem `model_id` como restrito a `harness="claude"`, embora o backend já aceite qualquer harness com `kind="cli"`, como `agy`). Em `mcp-server/agentic_mcp/tools/read.py`, `MODEL_FIELDS` filtra `list_models` para `("id", "title", "identifier", "harness", "instructor_mode")`, omitindo `available_efforts`. O PRD exige que assistentes externos tenham a mesma capacidade de leitura e configuração de fallback e seu esforço com as mesmas validações da interface web (`US-05`, `RF-22`).

## Decisão
1. **`create_agent` (`tools/config.py`):** adicionar parâmetros opcionais `fallback_model_id: str | None = None` e `fallback_effort: str | None = None` no payload de `POST /projects/{project_id}/agents`.
2. **`update_agent` (`tools/config.py`):** adicionar `fallback_model_id`, `clear_fallback_model: bool = False`, `fallback_effort` e `clear_fallback_effort: bool = False`:
   - validar mutuamente exclusivos (`clear_fallback_model` com `fallback_model_id`; `clear_fallback_effort` com `fallback_effort`) retornando `ToolError("validacao", ...)`;
   - incluir `"fallback_model_id"` e/ou `"fallback_effort"` em `keep_null` conforme as flags `clear_*`, seguindo exatamente o padrão de `clear_model`.
3. **`list_models` (`tools/read.py`):** adicionar `"available_efforts"` a `MODEL_FIELDS` e atualizar a descrição para explicar modelos compatíveis com harnesses CLI (`claude`, `agy`, etc.) vs `litellm`.
4. **`list_agents`, `get_agent` e `_run_view` (`tools/read.py`):** atualizar descrições de `list_agents`/`get_agent` (que já repassam `fallback_model_id`, `fallback_model` e `fallback_effort` da API REST) e incluir o objeto compacto `fallback` (sem logs brutos) em `_run_view` (`list_card_runs` e `get_card_chain`).
5. Todas as validações de negócio (harness CLI, esforço válido, diferença do principal, bloqueio com comando customizado) permanecem centralizadas na API REST do backend.

## Consequências
- **Positivas:** paridade completa entre interface web e assistentes externos; zero duplicação de regras de negócio no MCP; descoberta autônoma de esforços suportados via `list_models`.
- **Negativas / Riscos:** aumento moderado do número de parâmetros em `update_agent`, mitigado por nomes simétricos ao padrão existente (`clear_model` / `clear_fallback_model` / `clear_fallback_effort`).

## Alternativas
- **Usar string vazia `""` como sentinela de limpeza em `update_agent`:** rejeitada por divergir da convenção existente (`clear_model`) e ser menos clara em schemas JSON gerados para LLMs.
- **Criar tool dedicada `set_agent_fallback`:** rejeitada para não inflar o catálogo de tools MCP e manter edição atômica do agente em uma chamada.