import { render, screen } from '@testing-library/react';
import { type ReactElement, type ReactNode } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import { ConfirmDialog as LegacyConfirmDialog } from '../common/ConfirmDialog';
import { Modal as LegacyModal } from '../layout/Modal';
import {
  Backdrop,
  ConfirmDialog,
  Dialog,
  Modal,
  TYPED_CONFIRM_BLOCKED_MESSAGE,
  TypedConfirmDialog,
  type TypedConfirmDialogProps,
} from './modal';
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

const themed = (ui: ReactNode) => <ThemeProvider theme={theme}>{ui}</ThemeProvider>;

const noop = () => undefined;

describe('Backdrop', () => {
  it('centers the content by default and uses the backdrop and modal tokens', () => {
    const css = cssOf(<Backdrop>conteúdo</Backdrop>);

    expect(css).toContain('display:grid');
    expect(css).toContain('place-items:center');
    expect(css).toContain('background:rgba(0, 0, 0, 0.55)');
    expect(css).toContain('z-index:50');
  });

  it('aligns the content to the top when $placement="top"', () => {
    const css = cssOf(<Backdrop $placement="top">conteúdo</Backdrop>);

    expect(css).toContain('display:flex');
    expect(css).toContain('align-items:flex-start');
    expect(css).toContain('justify-content:center');
    expect(css).toContain('padding-top:12vh');
  });

  it('does not leak the transient $placement prop to the DOM', () => {
    render(themed(<Backdrop $placement="top">conteúdo</Backdrop>));

    expect(screen.getByText('conteúdo').parentElement).not.toHaveAttribute('$placement');
  });
});

describe('Dialog', () => {
  it('defaults to the 600px width', () => {
    expect(cssOf(<Dialog>conteúdo</Dialog>)).toContain('width:min(600px, 100%)');
  });

  it.each([
    { size: 'sm' as const, width: '440px' },
    { size: 'md' as const, width: '600px' },
    { size: 'lg' as const, width: '960px' },
  ])('applies the $size=$size width of $width', ({ size, width }) => {
    expect(cssOf(<Dialog $size={size}>conteúdo</Dialog>)).toContain(`width:min(${width}, 100%)`);
  });

  it.each([
    { label: 'numeric', maxWidth: 560, css: 'max-width:560px' },
    { label: 'CSS', maxWidth: '40rem', css: 'max-width:40rem' },
  ])('applies a $label $maxWidth as max-width', ({ maxWidth, css }) => {
    const styles = cssOf(<Dialog $maxWidth={maxWidth}>conteúdo</Dialog>);

    expect(styles).toContain(css);
    expect(styles).toContain('width:min(600px, 100%)');
  });

  it('does not leak the transient style props to the DOM', () => {
    render(
      themed(
        <Dialog $size="sm" $maxWidth={560}>
          conteúdo
        </Dialog>,
      ),
    );

    const dialog = screen.getByText('conteúdo');
    expect(dialog).not.toHaveAttribute('$size');
    expect(dialog).not.toHaveAttribute('$maxWidth');
  });
});

describe('Modal', () => {
  it('defaults to the 960px width and uses the theme backdrop and modal layer', () => {
    const css = cssOf(
      <Modal title="Teste" onClose={noop}>
        conteúdo
      </Modal>,
    );

    expect(css).toContain('width:min(960px, 100%)');
    expect(css).toContain('background:rgba(0, 0, 0, 0.55)');
    expect(css).toContain('z-index:50');
  });

  it.each([
    { size: 'sm' as const, width: '440px' },
    { size: 'md' as const, width: '600px' },
    { size: 'lg' as const, width: '960px' },
  ])('applies the $size=$size width of $width', ({ size, width }) => {
    const css = cssOf(
      <Modal title="Teste" onClose={noop} $size={size}>
        conteúdo
      </Modal>,
    );

    expect(css).toContain(`width:min(${width}, 100%)`);
  });

  it('does not leak the transient $size prop to the DOM', () => {
    render(
      themed(
        <Modal title="Teste" onClose={noop} $size="sm">
          conteúdo
        </Modal>,
      ),
    );

    const dialog = screen.getByRole('dialog', { name: 'Teste' });
    expect(dialog).not.toHaveAttribute('$size');
    expect(dialog.parentElement).not.toHaveAttribute('$size');
  });

  it('keeps a single implementation behind the legacy layout/Modal path', () => {
    expect(LegacyModal).toBe(Modal);
  });
});

describe('ConfirmDialog', () => {
  it('keeps the historical props and renders the 440px dialog', () => {
    const css = cssOf(
      <ConfirmDialog
        title="Tornar padrão"
        message="Mensagem"
        confirmLabel="Tornar padrão"
        onConfirm={noop}
        onCancel={noop}
      />,
    );

    expect(css).toContain('width:min(440px, 100%)');
  });

  it('renders children, the confirm icon and the action error', () => {
    render(
      themed(
        <ConfirmDialog
          title="Excluir"
          message="Mensagem"
          confirmLabel="Excluir"
          confirmIcon={<span data-testid="icone" />}
          error="Falhou"
          danger
          onConfirm={noop}
          onCancel={noop}
        >
          <p>Detalhe</p>
        </ConfirmDialog>,
      ),
    );

    expect(screen.getByText('Mensagem')).toBeInTheDocument();
    expect(screen.getByText('Detalhe')).toBeInTheDocument();
    expect(screen.getByTestId('icone')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Falhou');
  });

  it('confirms, cancels and disables the confirmation while pending', async () => {
    const user = setupUser();
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    const { rerender } = render(
      themed(
        <ConfirmDialog title="Título" message="Mensagem" confirmLabel="Confirmar" onConfirm={onConfirm} onCancel={onCancel} />,
      ),
    );

    await user.click(screen.getByRole('button', { name: 'Confirmar' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onCancel).toHaveBeenCalledTimes(1);

    rerender(
      themed(
        <ConfirmDialog
          title="Título"
          message="Mensagem"
          confirmLabel="Confirmar"
          pending
          onConfirm={onConfirm}
          onCancel={onCancel}
        />,
      ),
    );
    expect(screen.getByRole('button', { name: 'Confirmar' })).toBeDisabled();
  });

  it('keeps a single implementation behind the legacy common/ConfirmDialog path', () => {
    expect(LegacyConfirmDialog).toBe(ConfirmDialog);
  });
});

function TypedHarness({
  onConfirm,
  onCancel,
  ...props
}: Partial<TypedConfirmDialogProps> & { onConfirm: (typed: string) => void }) {
  return (
    <TypedConfirmDialog
      title="Excluir"
      description="Esta ação não pode ser desfeita."
      expectedText="excluir"
      inputLabel="Digite excluir para confirmar"
      confirmLabel="Excluir"
      {...props}
      onConfirm={onConfirm}
      onCancel={onCancel ?? noop}
    />
  );
}

describe('TypedConfirmDialog', () => {
  it('renders the 440px dialog and focuses the field', () => {
    render(themed(<TypedHarness onConfirm={noop} />));

    expect(screen.getByRole('textbox', { name: 'Digite excluir para confirmar' })).toHaveFocus();
  });

  it('only enables the confirmation when the typed text matches exactly after trim', async () => {
    const user = setupUser();
    const onConfirm = vi.fn();
    render(themed(<TypedHarness onConfirm={onConfirm} />));

    const field = screen.getByRole('textbox', { name: 'Digite excluir para confirmar' });
    const confirm = screen.getByRole('button', { name: 'Excluir' });

    expect(confirm).toBeDisabled();

    await user.type(field, 'exclu');
    expect(confirm).toBeDisabled();

    await user.type(field, 'ir');
    expect(confirm).toBeEnabled();

    await user.clear(field);
    await user.type(field, '  excluir  ');
    expect(confirm).toBeEnabled();

    await user.click(confirm);
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onConfirm).toHaveBeenCalledWith('  excluir  ');
  });

  it('also trims the expected text', async () => {
    const user = setupUser();
    render(themed(<TypedHarness expectedText="  excluir  " onConfirm={noop} />));

    const confirm = screen.getByRole('button', { name: 'Excluir' });
    await user.type(screen.getByRole('textbox'), 'excluir');
    expect(confirm).toBeEnabled();
  });

  it('blocks the confirmation and announces the reason when expectedText is null', () => {
    render(themed(<TypedHarness expectedText={null} onConfirm={noop} />));

    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent(TYPED_CONFIRM_BLOCKED_MESSAGE);
    expect(screen.getByRole('button', { name: 'Excluir' })).toBeDisabled();
  });

  it('renders a custom blockedMessage in role="status" even with an expected text', () => {
    render(
      themed(
        <TypedHarness expectedText="excluir" blockedMessage="Existem jobs ativos nesta máquina." onConfirm={noop} />,
      ),
    );

    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Existem jobs ativos nesta máquina.');
    expect(screen.getByRole('button', { name: 'Excluir' })).toBeDisabled();
  });

  it('announces the action error and the confirm icon', () => {
    render(
      themed(
        <TypedHarness
          error="Falha ao excluir"
          confirmIcon={<span data-testid="icone" />}
          onConfirm={noop}
        />,
      ),
    );

    expect(screen.getByRole('alert')).toHaveTextContent('Falha ao excluir');
    expect(screen.getByTestId('icone')).toBeInTheDocument();
  });

  it('cancels through the button', async () => {
    const user = setupUser();
    const onCancel = vi.fn();
    render(themed(<TypedHarness onConfirm={noop} onCancel={onCancel} />));

    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it('uses the 440px width', () => {
    const css = cssOf(<TypedHarness onConfirm={noop} />);
    expect(css).toContain('width:min(440px, 100%)');
  });
});
