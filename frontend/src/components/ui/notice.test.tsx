import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { render, screen } from '@testing-library/react';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import { Notice, type NoticeTone } from './notice';
import { setupUser } from '../../test/utils';

function cssOf(ui: ReactElement) {
  const sheet = new ServerStyleSheet();
  try {
    renderToString(sheet.collectStyles(<ThemeProvider theme={theme}>{ui}</ThemeProvider>));
    return sheet.getStyleTags();
  } finally {
    sheet.seal();
  }
}

const themed = (ui: ReactElement) => <ThemeProvider theme={theme}>{ui}</ThemeProvider>;

describe('Notice', () => {
  it('defaults to the neutral tone and the status role', () => {
    render(themed(<Notice>Mensagem informativa</Notice>));

    const notice = screen.getByRole('status');
    expect(notice).toHaveTextContent('Mensagem informativa');
  });

  it.each<{ tone: NoticeTone; color: string; border: string; background: string }>([
    { tone: 'neutral', color: '#8b95a5', border: '#272f3a', background: '#1c222b' },
    { tone: 'info', color: '#4fb3d9', border: '#4fb3d9', background: 'rgba(79, 179, 217, 0.1)' },
    { tone: 'success', color: '#3fbf7f', border: '#3fbf7f', background: 'rgba(63, 191, 127, 0.1)' },
    { tone: 'warning', color: '#e3a940', border: '#e3a940', background: 'rgba(227, 169, 64, 0.1)' },
    { tone: 'danger', color: '#ef5f5f', border: '#ef5f5f', background: 'rgba(239, 95, 95, 0.1)' },
  ])('applies the $tone=$tone color, border and tint', ({ tone, color, border, background }) => {
    const css = cssOf(<Notice $tone={tone}>Mensagem</Notice>);

    expect(css).toContain(`color:${color}`);
    expect(css).toContain(`border:1px solid ${border}`);
    expect(css).toContain(`background:${background}`);
  });

  it('uses role="alert" for danger and keeps role="status" for the other tones', () => {
    const danger = render(themed(<Notice $tone="danger">Falhou</Notice>));
    expect(screen.getByRole('alert')).toHaveTextContent('Falhou');
    danger.unmount();

    render(themed(<Notice $tone="info">Aviso</Notice>));
    expect(screen.getByRole('status')).toHaveTextContent('Aviso');
  });

  it('allows the role to be overridden', () => {
    const first = render(themed(<Notice $tone="danger" role="status">Falhou</Notice>));
    expect(screen.getByRole('status')).toHaveTextContent('Falhou');
    first.unmount();

    render(themed(<Notice $tone="info" role="alert">Aviso</Notice>));
    expect(screen.getByRole('alert')).toHaveTextContent('Aviso');
  });

  it('applies the dashed border on demand', () => {
    const css = cssOf(
      <Notice $tone="warning" $dashed>
        Pendente
      </Notice>,
    );

    expect(css).toContain('border:1px dashed #e3a940');
  });

  it('renders the optional icon and action', () => {
    render(
      themed(
        <Notice
          $tone="warning"
          icon={<span data-testid="icone" />}
          action={<a href="#configurar">Configurar</a>}
        >
          Projeto sem agente
        </Notice>,
      ),
    );

    expect(screen.getByTestId('icone')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Configurar' })).toBeInTheDocument();
  });

  it('does not render the icon or action when they are omitted', () => {
    const { container } = render(themed(<Notice>Somente texto</Notice>));

    expect(container.querySelector('a')).toBeNull();
    expect(container.querySelector('[data-testid="icone"]')).toBeNull();
    expect(container.querySelector('button')).toBeNull();
  });

  it('renders an accessible pt-BR dismiss button and reports the dismissal', async () => {
    const user = setupUser();
    const onDismiss = vi.fn();
    render(
      themed(
        <Notice $tone="warning" onDismiss={onDismiss}>
          Projeto sem agente
        </Notice>,
      ),
    );

    const dismiss = screen.getByRole('button', { name: 'Fechar aviso' });
    expect(dismiss).toHaveAttribute('type', 'button');

    await user.click(dismiss);

    expect(onDismiss).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('status')).toHaveTextContent('Projeto sem agente');
  });

  it('accepts a custom dismiss label and shares the action slot with the action', () => {
    render(
      themed(
        <Notice
          $tone="warning"
          action={<a href="#configurar">Configurar</a>}
          onDismiss={() => {}}
          dismissLabel="Dispensar aviso"
        >
          Projeto sem agente
        </Notice>,
      ),
    );

    const dismiss = screen.getByRole('button', { name: 'Dispensar aviso' });
    const action = screen.getByRole('link', { name: 'Configurar' });
    expect(dismiss.parentElement).toContainElement(action);
  });

  it('keeps role="alert" for danger and styles a visible focus ring on dismiss', () => {
    const css = cssOf(<Notice onDismiss={() => {}}>Aviso</Notice>);
    expect(css).toContain(':focus-visible');
    expect(css).toContain('outline:2px solid currentColor');

    render(
      themed(
        <Notice $tone="danger" onDismiss={() => {}}>
          Falhou
        </Notice>,
      ),
    );

    expect(screen.getByRole('alert')).toHaveTextContent('Falhou');
    expect(screen.getByRole('button', { name: 'Fechar aviso' })).toBeInTheDocument();
  });

  it('does not leak the dismiss handler to the DOM', () => {
    const { container } = render(
      themed(
        <Notice data-testid="aviso" $tone="warning" onDismiss={() => {}}>
          Aviso
        </Notice>,
      ),
    );

    const notice = screen.getByTestId('aviso');
    expect(notice).not.toHaveAttribute('onDismiss');
    expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
  });

  it('stays flat at rest without box-shadow', () => {
    const css = cssOf(
      <Notice $tone="danger" $dashed>
        Falhou
      </Notice>,
    );

    expect(css).not.toContain('box-shadow');
    expect(css).not.toContain('0 8px 24px');
  });

  it('does not leak the style props to the DOM', () => {
    render(
      themed(
        <Notice data-testid="aviso" $tone="danger" $dashed>
          Falhou
        </Notice>,
      ),
    );

    const notice = screen.getByTestId('aviso');
    expect(notice).toHaveAttribute('role', 'alert');
    expect(notice).not.toHaveAttribute('$tone');
    expect(notice).not.toHaveAttribute('$dashed');
  });
});
