import styled from 'styled-components';

/** Shown wherever a non-Anthropic model can be registered; informative only, never blocks saving (D12). */
export const TOOL_USE_WARNING =
  'O desempenho com tool use e MCP depende do modelo. Modelos fora da família Claude podem falhar ao chamar ferramentas ou servidores MCP.';

const Note = styled.p`
  margin: 0;
  padding: 8px 10px;
  font-size: 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.warning};
  color: ${({ theme }) => theme.colors.text};
`;

export function ToolUseWarning() {
  return <Note role="note">{TOOL_USE_WARNING}</Note>;
}
