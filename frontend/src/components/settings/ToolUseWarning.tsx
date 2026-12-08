import { Notice } from '../ui';

/** Shown wherever a non-Anthropic model can be registered; informative only, never blocks saving (D12). */
export const TOOL_USE_WARNING =
  'O desempenho com tool use e MCP depende do modelo. Modelos fora da família Claude podem falhar ao chamar ferramentas ou servidores MCP.';

export function ToolUseWarning() {
  return (
    <Notice $tone="warning" role="status">
      {TOOL_USE_WARNING}
    </Notice>
  );
}
