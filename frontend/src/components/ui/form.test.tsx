import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { theme } from '../../styles/theme';
import { Input, Label, TextArea } from './form';

function cssOf(ui: ReactElement) {
  const sheet = new ServerStyleSheet();
  try {
    renderToString(sheet.collectStyles(<ThemeProvider theme={theme}>{ui}</ThemeProvider>));
    return sheet.getStyleTags();
  } finally {
    sheet.seal();
  }
}

describe('form primitives', () => {
  it('Input shares the recessed field style', () => {
    const css = cssOf(<Input aria-label="nome" />);
    expect(css).toContain('width:100%');
    expect(css).toContain('padding:8px 10px');
    expect(css).toContain('background:#0d1015');
    expect(css).toContain('border:1px solid #272f3a');
    expect(css).toContain('border-color:#6c8cff');
  });

  it('TextArea stays monospace at 13px and resizes vertically', () => {
    const css = cssOf(<TextArea aria-label="prompt" />);
    expect(css).toContain("font-family:'JetBrains Mono','SF Mono',Menlo,monospace");
    expect(css).toContain('font-size:13px');
    expect(css).toContain('resize:vertical');
  });

  it('Input toggles between the interface and monospace families with $mono', () => {
    const body = cssOf(<Input aria-label="nome" />);
    expect(body).toContain("font-family:'Inter',system-ui");

    const mono = cssOf(<Input aria-label="nome" $mono />);
    expect(mono).toContain("font-family:'JetBrains Mono','SF Mono',Menlo,monospace");
  });

  it('TextArea opts out of monospace with $mono={false} while keeping 13px', () => {
    const css = cssOf(<TextArea aria-label="prompt" $mono={false} />);
    expect(css).toContain("font-family:'Inter',system-ui");
    expect(css).not.toContain("font-family:'JetBrains Mono','SF Mono',Menlo,monospace");
    expect(css).toContain('font-size:13px');
  });

  it('fields fade and block the cursor when disabled', () => {
    expect(cssOf(<Input aria-label="nome" disabled />)).toContain('opacity:0.5');
    expect(cssOf(<TextArea aria-label="prompt" disabled />)).toContain('opacity:0.5');
    expect(cssOf(<TextArea aria-label="prompt" disabled />)).toContain('cursor:not-allowed');
  });

  it('does not forward $mono to the DOM', () => {
    const { container } = render(
      <ThemeProvider theme={theme}>
        <Input aria-label="nome" $mono />
        <TextArea aria-label="prompt" $mono={false} />
      </ThemeProvider>,
    );
    expect(container.querySelector('input')).not.toHaveAttribute('$mono');
    expect(container.querySelector('textarea')).not.toHaveAttribute('$mono');
  });

  it('Label is a 12px muted column', () => {
    const css = cssOf(<Label>Nome</Label>);
    expect(css).toContain('display:flex');
    expect(css).toContain('flex-direction:column');
    expect(css).toContain('font-size:12px');
    expect(css).toContain('color:#8b95a5');

    const { container } = render(
      <ThemeProvider theme={theme}>
        <Label>Nome</Label>
      </ThemeProvider>,
    );
    expect(container.firstElementChild?.tagName).toBe('LABEL');
  });

  it('Input and TextArea accept typing', async () => {
    render(
      <ThemeProvider theme={theme}>
        <Label>
          Nome <Input />
        </Label>
        <Label>
          Prompt <TextArea />
        </Label>
      </ThemeProvider>,
    );
    await userEvent.type(screen.getByRole('textbox', { name: 'Nome' }), 'Ana');
    await userEvent.type(screen.getByRole('textbox', { name: 'Prompt' }), 'texto');
    expect(screen.getByRole('textbox', { name: 'Nome' })).toHaveValue('Ana');
    expect(screen.getByRole('textbox', { name: 'Prompt' })).toHaveValue('texto');
  });
});
