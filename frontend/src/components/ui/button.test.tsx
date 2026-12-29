import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { RouterHarness } from '../../test/router';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { theme } from '../../styles/theme';
import {
  Button,
  ButtonLink,
  COPY_ERROR_MESSAGE,
  COPY_FEEDBACK_MS,
  CopyButton,
  CopyableCode,
  DragHandle,
  IconLink,
  ResetButton,
  SmartLink,
} from './button';
import { setupUser } from '../../test/utils';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

function cssOf(ui: ReactElement) {
  const sheet = new ServerStyleSheet();
  try {
    renderToString(sheet.collectStyles(<ThemeProvider theme={theme}>{ui}</ThemeProvider>));
    return sheet.getStyleTags();
  } finally {
    sheet.seal();
  }
}

/**
 * The generated class name and the styled-components registry id differ per
 * component; the actual declarations must not.
 */
function normalizedCss(ui: ReactElement) {
  const declarations: string[] = [];
  for (const match of cssOf(ui).matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const selector = match[1];
    const body = match[2];
    if (!selector || !body || body.includes('content:"')) continue;
    declarations.push(`${selector.replace(/\.[a-zA-Z][\w-]*/g, '.c')}{${body}}`);
  }
  return declarations.join('\n');
}

function renderUi(ui: ReactElement) {
  return render(<ThemeProvider theme={theme}>{ui}</ThemeProvider>);
}

describe('Button', () => {
  it('defaults to the raised surface style', () => {
    const css = cssOf(<Button>Salvar</Button>);
    expect(css).toContain('background:#1c222b');
    expect(css).toContain('border:1px solid #272f3a');
    expect(css).toContain('transition:border-color 150ms ease,background 150ms ease');
  });

  it('primary variant uses onPrimary for the text color', () => {
    const css = cssOf(<Button $variant="primary">Salvar</Button>);
    expect(css).toContain('background:#6c8cff');
    expect(css).toContain('color:#0d1015');
    expect(css).toContain('font-weight:600');
  });

  it('ghost and danger variants keep their previous colors', () => {
    const ghost = cssOf(<Button $variant="ghost">Cancelar</Button>);
    expect(ghost).toContain('background:transparent');
    expect(ghost).toContain('color:#8b95a5');

    const danger = cssOf(<Button $variant="danger">Excluir</Button>);
    expect(danger).toContain('color:#ef5f5f');
  });

  it('keeps button ink and removes the link underline when rendered as an anchor', () => {
    const css = cssOf(
      <Button as="a" href="#destino">
        Ir
      </Button>,
    );
    expect(css).toContain('color:#e6e9ef');
    expect(css).toContain('text-decoration:none');
  });

  it('primary rendered as an anchor keeps onPrimary instead of the link blue', () => {
    const css = cssOf(
      <Button as="a" href="#destino" $variant="primary">
        Ir
      </Button>,
    );
    expect(css).toContain('color:#0d1015');
    expect(css).not.toContain('color:#6c8cff;text-decoration');
  });

  it('applies proportional dimensions for each size', () => {
    const md = cssOf(<Button>Salvar</Button>);
    expect(md).toContain('padding:6px 12px');
    expect(md).toContain('font-size:14px');

    const sm = cssOf(<Button $size="sm">Salvar</Button>);
    expect(sm).toContain('padding:2px 8px');
    expect(sm).toContain('font-size:12px');

    const icon = cssOf(
      <Button $size="icon" aria-label="Fechar">
        ×
      </Button>,
    );
    expect(icon).toContain('width:28px');
    expect(icon).toContain('height:28px');
    expect(icon).toContain('padding:0');
  });

  it('$block stretches the control to the full width and wins over the icon size', () => {
    expect(cssOf(<Button $block>Salvar</Button>)).toContain('width:100%');

    const iconBlock = cssOf(
      <Button $block $size="icon" aria-label="Fechar">
        ×
      </Button>,
    );
    expect(iconBlock).toContain('width:28px');
    expect(iconBlock).toContain('width:100%');
    expect(iconBlock.indexOf('width:100%')).toBeGreaterThan(iconBlock.indexOf('width:28px'));
  });

  it('does not forward $variant, $size or $block to the DOM and still fires clicks', async () => {
    const onClick = vi.fn();
    renderUi(
      <Button $variant="primary" $size="sm" $block onClick={onClick}>
        Salvar
      </Button>,
    );
    const button = screen.getByRole('button', { name: 'Salvar' });
    expect(button).not.toHaveAttribute('$variant');
    expect(button).not.toHaveAttribute('$size');
    expect(button).not.toHaveAttribute('$block');
    await user.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('renders an anchor when polymorphic', () => {
    renderUi(
      <Button as="a" href="#destino">
        Ir
      </Button>,
    );
    expect(screen.getByRole('link', { name: 'Ir' })).toHaveAttribute('href', '#destino');
  });
});

const VARIANTS = ['primary', 'ghost', 'danger'] as const;
const SIZES = ['sm', 'md', 'icon'] as const;

describe('ButtonLink', () => {
  for (const $variant of VARIANTS) {
    for (const $size of SIZES) {
      it(`shares Button's exact CSS for $variant=${$variant} and $size=${$size}`, () => {
        const button = normalizedCss(
          <Button $variant={$variant} $size={$size}>
            Ação
          </Button>,
        );
        const link = normalizedCss(
          <RouterHarness>
            <ButtonLink to="/destino" $variant={$variant} $size={$size}>
              Ação
            </ButtonLink>
          </RouterHarness>,
        );
        expect(link).toBe(button);
      });
    }
  }

  it('applies $block width on ButtonLink too', () => {
    const css = cssOf(
      <RouterHarness>
        <ButtonLink to="/destino" $block>
          Ação
        </ButtonLink>
      </RouterHarness>,
    );
    expect(css).toContain('width:100%');
  });

  it('renders a router link with the Button visual', () => {
    renderUi(
      <RouterHarness>
        <ButtonLink to="/projetos">Projetos</ButtonLink>
      </RouterHarness>,
    );
    expect(screen.getByRole('link', { name: 'Projetos' })).toHaveAttribute('href', '/projetos');
  });
});

describe('SmartLink', () => {
  it('uses a plain anchor for internal routes outside a Router', () => {
    renderUi(<SmartLink to="/projetos">Projetos</SmartLink>);
    const link = screen.getByRole('link', { name: 'Projetos' });
    expect(link).toHaveAttribute('href', '/projetos');
    expect(link).not.toHaveAttribute('target');
    expect(link).not.toHaveAttribute('rel');
  });

  it('uses the Router Link for internal routes inside a Router', () => {
    renderUi(
      <RouterHarness>
        <SmartLink to="/projetos">Projetos</SmartLink>
      </RouterHarness>,
    );
    const link = screen.getByRole('link', { name: 'Projetos' });
    expect(link).toHaveAttribute('href', '/projetos');
    expect(link).not.toHaveAttribute('target');
  });

  it('opens http(s) URLs in a new tab with a safe rel', () => {
    renderUi(
      <RouterHarness>
        <SmartLink href="https://example.com/docs">Documentação</SmartLink>
      </RouterHarness>,
    );
    const link = screen.getByRole('link', { name: 'Documentação' });
    expect(link).toHaveAttribute('href', 'https://example.com/docs');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('treats mailto: as external', () => {
    renderUi(<SmartLink href="mailto:dev@example.com">Fale conosco</SmartLink>);
    const link = screen.getByRole('link', { name: 'Fale conosco' });
    expect(link).toHaveAttribute('href', 'mailto:dev@example.com');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('honors external={true} for internal-looking destinations', () => {
    renderUi(
      <RouterHarness>
        <SmartLink to="/projetos" external>
          Projetos
        </SmartLink>
      </RouterHarness>,
    );
    const link = screen.getByRole('link', { name: 'Projetos' });
    expect(link).toHaveAttribute('href', '/projetos');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('honors external={false} for an http URL outside a Router', () => {
    renderUi(
      <SmartLink href="https://example.com" external={false}>
        Exemplo
      </SmartLink>,
    );
    const link = screen.getByRole('link', { name: 'Exemplo' });
    expect(link).toHaveAttribute('href', 'https://example.com');
    expect(link).not.toHaveAttribute('target');
  });

  it('accepts href as an alias and resolves to before href', () => {
    renderUi(<SmartLink href="/alias">Alias</SmartLink>);
    expect(screen.getByRole('link', { name: 'Alias' })).toHaveAttribute('href', '/alias');

    renderUi(<SmartLink to="/vence" href="/perde">Prioridade</SmartLink>);
    expect(screen.getByRole('link', { name: 'Prioridade' })).toHaveAttribute('href', '/vence');
  });
});

describe('IconLink', () => {
  it('keeps internal navigation working and removes the underline', () => {
    renderUi(<IconLink to="/projetos">Projetos</IconLink>);
    const link = screen.getByRole('link', { name: 'Projetos' });
    expect(link).toHaveAttribute('href', '/projetos');
    expect(link).not.toHaveAttribute('target');

    const css = cssOf(<IconLink to="/projetos">Projetos</IconLink>);
    expect(css).toContain('display:inline-flex');
    expect(css).toContain('align-items:center');
    expect(css).toContain('gap:4px');
    expect(css).toContain('text-decoration:none');
  });

  it('uses the Router Link for internal routes inside a Router', () => {
    renderUi(
      <RouterHarness>
        <IconLink to="/projetos">Projetos</IconLink>
      </RouterHarness>,
    );
    expect(screen.getByRole('link', { name: 'Projetos' })).toHaveAttribute('href', '/projetos');
  });

  it('keeps external links opening in a new tab with a safe rel', () => {
    renderUi(<IconLink href="https://example.com/docs">Documentação</IconLink>);
    const link = screen.getByRole('link', { name: 'Documentação' });
    expect(link).toHaveAttribute('href', 'https://example.com/docs');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('defaults to the primary tone and the sm size', () => {
    const css = cssOf(<IconLink to="/projetos">Projetos</IconLink>);
    expect(css).toContain('color:#6c8cff');
    expect(css).toContain('font-size:12px');
  });

  it('applies the muted tone and the md size', () => {
    const mutedCss = cssOf(
      <IconLink to="/projetos" $tone="muted">
        Projetos
      </IconLink>,
    );
    expect(mutedCss).toContain('color:#8b95a5');

    const mdCss = cssOf(
      <IconLink to="/projetos" $size="md">
        Projetos
      </IconLink>,
    );
    expect(mdCss).toContain('font-size:14px');
  });

  it('does not forward $tone or $size to the DOM', () => {
    renderUi(
      <IconLink to="/projetos" $tone="primary" $size="md">
        Projetos
      </IconLink>,
    );
    const link = screen.getByRole('link', { name: 'Projetos' });
    expect(link).not.toHaveAttribute('$tone');
    expect(link).not.toHaveAttribute('$size');
  });
});

describe('DragHandle', () => {
  it('uses grab cursor, muted ink and transparent chrome', () => {
    const css = cssOf(<DragHandle aria-label="Reordenar" />);
    expect(css).toContain('display:inline-flex');
    expect(css).toContain('align-items:center');
    expect(css).toContain('padding:2px');
    expect(css).toContain('border:0');
    expect(css).toContain('background:transparent');
    expect(css).toContain('color:#8b95a5');
    expect(css).toContain('cursor:grab');
    expect(css).toContain('touch-action:none');
  });

  it('defaults to a button with type="button"', () => {
    renderUi(<DragHandle aria-label="Reordenar" />);
    const handle = screen.getByRole('button', { name: 'Reordenar' });
    expect(handle.tagName).toBe('BUTTON');
    expect(handle).toHaveAttribute('type', 'button');
  });

  it('forwards dnd-kit attributes and listeners to the native button', () => {
    const onPointerDown = vi.fn();
    renderUi(
      <DragHandle
        role="button"
        tabIndex={0}
        aria-roledescription="sortable item"
        aria-describedby="dnd-instructions"
        onPointerDown={onPointerDown}
      />,
    );
    const handle = screen.getByRole('button');
    expect(handle).toHaveAttribute('aria-roledescription', 'sortable item');
    expect(handle).toHaveAttribute('aria-describedby', 'dnd-instructions');
    expect(handle).toHaveAttribute('tabindex', '0');

    fireEvent.pointerDown(handle);
    expect(onPointerDown).toHaveBeenCalledTimes(1);
  });

  it('exposes the disabled state through aria-disabled and its CSS', () => {
    renderUi(<DragHandle aria-label="Reordenar" aria-disabled="true" />);
    expect(screen.getByRole('button', { name: 'Reordenar' })).toHaveAttribute('aria-disabled', 'true');

    const css = cssOf(<DragHandle aria-label="Reordenar" />);
    expect(css).toContain("[aria-disabled='true']");
    expect(css).toContain('cursor:not-allowed');
    expect(css).toContain('opacity:0.5');
  });

  it('renders as a span without leaking type when as="span"', () => {
    const { container } = renderUi(<DragHandle as="span" aria-label="Reordenar" />);
    const handle = screen.getByLabelText('Reordenar');
    expect(handle.tagName).toBe('SPAN');
    expect(handle).not.toHaveAttribute('type');
    expect(container.querySelector('button')).toBeNull();
  });
});

describe('ResetButton', () => {
  it('removes the native chrome and keeps the focus ring in primary', () => {
    const css = cssOf(<ResetButton>Salvar</ResetButton>);
    expect(css).toContain('padding:0');
    expect(css).toContain('border:0');
    expect(css).toContain('background:transparent');
    expect(css).toContain('font:inherit');
    expect(css).toContain('cursor:pointer');
    expect(css).toContain(':focus-visible{outline:2px solid #6c8cff;outline-offset:2px;}');
  });

  it('defaults to a button with type="button"', () => {
    renderUi(<ResetButton>Salvar</ResetButton>);
    const button = screen.getByRole('button', { name: 'Salvar' });
    expect(button.tagName).toBe('BUTTON');
    expect(button).toHaveAttribute('type', 'button');
  });

  it('keeps clicks and does not forward $tone to the DOM', async () => {
    const onClick = vi.fn();
    renderUi(
      <ResetButton $tone="primary" onClick={onClick}>
        Salvar
      </ResetButton>,
    );
    const button = screen.getByRole('button', { name: 'Salvar' });
    expect(button).not.toHaveAttribute('$tone');
    await user.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('defaults to inheriting the text color', () => {
    expect(cssOf(<ResetButton>Salvar</ResetButton>)).toContain('color:inherit');
  });

  it('applies the primary and muted tones', () => {
    expect(cssOf(<ResetButton $tone="primary">Salvar</ResetButton>)).toContain('color:#6c8cff');
    expect(cssOf(<ResetButton $tone="muted">Salvar</ResetButton>)).toContain('color:#8b95a5');
  });

  it('renders as an anchor through as without leaking type', () => {
    renderUi(
      <ResetButton as="a" href="#destino">
        Ir
      </ResetButton>,
    );
    const link = screen.getByRole('link', { name: 'Ir' });
    expect(link.tagName).toBe('A');
    expect(link).toHaveAttribute('href', '#destino');
    expect(link).not.toHaveAttribute('type');
  });
});

function mockClipboard(value: unknown) {
  Object.defineProperty(navigator, 'clipboard', { value, configurable: true });
}

describe('clipboard primitives', () => {
  let writeText: ReturnType<typeof vi.fn>;
  let clipboard: unknown;
  const original = Object.getOwnPropertyDescriptor(navigator, 'clipboard');

  // user-event installs its own clipboard stub on setup, so the mock goes in afterwards.
  function setupClipboardUser(options?: Parameters<typeof setupUser>[0]) {
    const user = setupUser(options);
    mockClipboard(clipboard);
    return user;
  }

  beforeEach(() => {
    writeText = vi.fn().mockResolvedValue(undefined);
    clipboard = { writeText };
    mockClipboard(clipboard);
  });

  afterEach(() => {
    vi.useRealTimers();
    if (original) Object.defineProperty(navigator, 'clipboard', original);
    else delete (navigator as { clipboard?: unknown }).clipboard;
  });

  describe('CopyButton', () => {
    const RAW_MARKDOWN = '# Título\n\n- item  com espaços duplos\n- **negrito**\n\n';

    it('copies the exact value once and announces success', async () => {
      const user = setupClipboardUser();
      renderUi(<CopyButton value="npm run build" />);
      const button = screen.getByRole('button', { name: 'Copiar' });

      await user.click(button);

      expect(writeText).toHaveBeenCalledTimes(1);
      expect(writeText).toHaveBeenCalledWith('npm run build');
      expect(button).toHaveTextContent('Copiado!');
      expect(screen.getByRole('status')).toHaveTextContent('Copiado!');
    });

    it('accepts custom labels and an accessible name', async () => {
      const user = setupClipboardUser();
      renderUi(
        <CopyButton
          value="agentic-runner start"
          label="Copiar comando"
          copiedLabel="Comando copiado"
          ariaLabel="Copiar o comando de inicialização"
        />,
      );
      const button = screen.getByRole('button', { name: 'Copiar o comando de inicialização' });
      expect(button).toHaveTextContent('Copiar comando');

      await user.click(button);
      expect(screen.getByRole('status')).toHaveTextContent('Comando copiado');
    });

    it('returns to the initial state after COPY_FEEDBACK_MS', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      const user = setupClipboardUser({ advanceTimers: vi.advanceTimersByTime });
      renderUi(<CopyButton value="x" />);
      const button = screen.getByRole('button');

      await user.click(button);
      expect(screen.getByRole('status')).toHaveTextContent('Copiado!');

      act(() => {
        vi.advanceTimersByTime(COPY_FEEDBACK_MS);
      });

      expect(button).toHaveTextContent('Copiar');
      expect(screen.queryByRole('status')).not.toBeInTheDocument();
    });

    it('announces an error when writeText rejects', async () => {
      writeText.mockRejectedValue(new Error('denied'));
      const user = setupClipboardUser();
      renderUi(<CopyButton value="x" />);
      const button = screen.getByRole('button');

      await user.click(button);

      expect(screen.getByRole('status')).toHaveTextContent(COPY_ERROR_MESSAGE);
      expect(button).toHaveTextContent('Copiar');
      expect(screen.queryByText('Copiado!')).not.toBeInTheDocument();
    });

    it('announces an error without throwing when the clipboard API is missing', async () => {
      clipboard = undefined;
      const user = setupClipboardUser();
      renderUi(<CopyButton value="x" />);

      await user.click(screen.getByRole('button'));

      expect(screen.getByRole('status')).toHaveTextContent(COPY_ERROR_MESSAGE);
    });

    it('clears the error after COPY_FEEDBACK_MS', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      writeText.mockRejectedValue(new Error('denied'));
      const user = setupClipboardUser({ advanceTimers: vi.advanceTimersByTime });
      renderUi(<CopyButton value="x" />);

      await user.click(screen.getByRole('button'));
      expect(screen.getByRole('status')).toHaveTextContent(COPY_ERROR_MESSAGE);

      act(() => {
        vi.advanceTimersByTime(COPY_FEEDBACK_MS);
      });

      expect(screen.queryByRole('status')).not.toBeInTheDocument();
    });

    it('clears the feedback timer on unmount', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      const clearTimeoutSpy = vi.spyOn(globalThis, 'clearTimeout');
      const user = setupClipboardUser({ advanceTimers: vi.advanceTimersByTime });
      const { unmount } = renderUi(<CopyButton value="x" />);

      await user.click(screen.getByRole('button'));
      clearTimeoutSpy.mockClear();
      unmount();

      expect(clearTimeoutSpy).toHaveBeenCalled();
    });

    it('keeps a single notice and restarts the delay on a second click', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      const user = setupClipboardUser({ advanceTimers: vi.advanceTimersByTime });
      renderUi(<CopyButton value={RAW_MARKDOWN} />);
      const button = screen.getByRole('button');

      await user.click(button);
      act(() => {
        vi.advanceTimersByTime(1000);
      });
      await user.click(button);
      expect(await screen.findAllByRole('status')).toHaveLength(1);

      act(() => {
        vi.advanceTimersByTime(COPY_FEEDBACK_MS - 500);
      });
      expect(screen.getByRole('status')).toHaveTextContent('Copiado!');
      act(() => {
        vi.advanceTimersByTime(500);
      });
      expect(screen.queryByText('Copiado!')).not.toBeInTheDocument();
    });

    it('copies with the keyboard', async () => {
      const user = setupClipboardUser();
      renderUi(<CopyButton value={RAW_MARKDOWN} />);

      await user.tab();
      const button = screen.getByRole('button');
      expect(button).toHaveFocus();
      await user.keyboard('{Enter}');

      expect(writeText).toHaveBeenCalledWith(RAW_MARKDOWN);
      expect(screen.getByRole('status')).toHaveTextContent('Copiado!');
    });
  });

  describe('CopyableCode', () => {
    it('renders the value in a monospace block and copies the same content', async () => {
      const value = 'npm run dev\nnpm test';
      const user = setupClipboardUser();
      renderUi(<CopyableCode value={value} />);

      const block = screen.getByText(/npm run dev/);
      expect(block.tagName).toBe('PRE');
      expect(block).toHaveTextContent(/npm test/);

      await user.click(screen.getByRole('button', { name: 'Copiar código' }));

      expect(writeText).toHaveBeenCalledWith(value);
      expect(screen.getByRole('status')).toHaveTextContent('Copiado!');
    });

    it('forwards custom labels to the integrated CopyButton', async () => {
      const user = setupClipboardUser();
      renderUi(<CopyableCode value="x" label="Copiar trecho" copiedLabel="Trecho copiado" ariaLabel="Copiar o trecho" />);
      const button = screen.getByRole('button', { name: 'Copiar o trecho' });

      await user.click(button);

      expect(button).toHaveTextContent('Trecho copiado');
      expect(screen.getByRole('status')).toHaveTextContent('Trecho copiado');
    });
  });
});
