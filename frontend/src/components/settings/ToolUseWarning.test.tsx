import { render, screen } from '@testing-library/react';
import { ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import { TOOL_USE_WARNING, ToolUseWarning } from './ToolUseWarning';

describe('ToolUseWarning', () => {
  it('shows the shared text as a note', () => {
    render(
      <ThemeProvider theme={theme}>
        <ToolUseWarning />
      </ThemeProvider>,
    );
    expect(screen.getByRole('status')).toHaveTextContent(TOOL_USE_WARNING);
    expect(TOOL_USE_WARNING).toMatch(/tool use e MCP/);
  });
});
