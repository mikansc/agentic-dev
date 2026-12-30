import { fireEvent, render, screen } from '@testing-library/react';
import { StrictMode, useState, type ReactElement, type ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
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
  let user: ReturnType<typeof setupUser>;

  beforeEach(() => {
    user = setupUser();
  });

  /** A page button that opens a modal, which is how every modal of the product starts. */
  function Page({ children, onClose }: { children?: ReactNode; onClose?: () => void }) {
    const [open, setOpen] = useState(false);
    return (
      <>
        <button onClick={() => setOpen(true)}>Abrir</button>
        <button>Depois</button>
        {open && (
          <Modal
            title="Teste"
            onClose={() => {
              onClose?.();
              setOpen(false);
            }}
          >
            {children}
          </Modal>
        )}
      </>
    );
  }

  async function openPage(ui: ReactNode = <Page />) {
    render(themed(ui));
    await user.click(screen.getByRole('button', { name: 'Abrir' }));
  }

  const dialog = (name = 'Teste') => screen.getByRole('dialog', { name });
  const opener = () => screen.getByRole('button', { name: 'Abrir' });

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

  it('exposes a modal dialog', async () => {
    await openPage();
    expect(dialog()).toHaveAttribute('aria-modal', 'true');
  });

  it('focuses the dialog when no child took the focus', async () => {
    await openPage();
    expect(dialog()).toHaveFocus();
  });

  it('keeps the focus on a child with autoFocus', async () => {
    await openPage(
      <Page>
        <button>Antes</button>
        <input aria-label="Nome" autoFocus />
      </Page>,
    );
    expect(screen.getByRole('textbox', { name: 'Nome' })).toHaveFocus();
  });

  it('keeps the focus on the field while each keystroke rerenders with a new onClose', async () => {
    function Typing() {
      const [text, setText] = useState('');
      return (
        <Modal title="Teste" onClose={() => undefined}>
          <input aria-label="Nome" value={text} onChange={(e) => setText(e.target.value)} autoFocus />
        </Modal>
      );
    }
    render(themed(<Typing />));
    await user.keyboard('abc');
    const input = screen.getByRole('textbox', { name: 'Nome' });
    expect(input).toHaveValue('abc');
    expect(input).toHaveFocus();
  });

  describe('Tab', () => {
    const fields = (
      <Page>
        <input aria-label="Primeiro" />
        <button>Último</button>
      </Page>
    );

    it('goes from the last focusable back to the first', async () => {
      await openPage(fields);
      screen.getByRole('button', { name: 'Último' }).focus();
      await user.tab();
      expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
    });

    it('goes from the first focusable to the last with Shift', async () => {
      await openPage(fields);
      screen.getByRole('button', { name: 'Fechar' }).focus();
      await user.tab({ shift: true });
      expect(screen.getByRole('button', { name: 'Último' })).toHaveFocus();
    });

    it('goes to the last focusable with Shift from the dialog itself', async () => {
      await openPage(fields);
      expect(dialog()).toHaveFocus();
      await user.tab({ shift: true });
      expect(screen.getByRole('button', { name: 'Último' })).toHaveFocus();
    });

    it('leaves the middle of the dialog to the browser', async () => {
      await openPage(fields);
      screen.getByRole('button', { name: 'Fechar' }).focus();
      await user.tab();
      expect(screen.getByRole('textbox', { name: 'Primeiro' })).toHaveFocus();
    });

    it('brings back a focus that escaped the dialog', async () => {
      await openPage(fields);
      screen.getByRole('button', { name: 'Depois' }).focus();
      await user.tab();
      expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
    });

    it('skips disabled fields and those out of the tab order, recalculating on each press', async () => {
      function Fields() {
        const [enabled, setEnabled] = useState(false);
        return (
          <>
            <button onClick={() => setEnabled(true)}>Liberar</button>
            <button disabled={!enabled}>Salvar</button>
            <button tabIndex={-1}>Fora</button>
          </>
        );
      }
      await openPage(
        <Page>
          <Fields />
        </Page>,
      );
      const release = screen.getByRole('button', { name: 'Liberar' });
      release.focus();
      await user.tab();
      expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();

      await user.click(release);
      await user.tab();
      expect(screen.getByRole('button', { name: 'Salvar' })).toHaveFocus();
      await user.tab();
      expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
    });
  });

  describe('closing', () => {
    it('closes on Escape and returns the focus to the opener', async () => {
      await openPage();
      await user.keyboard('{Escape}');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(opener()).toHaveFocus();
    });

    it('closes on a backdrop click and returns the focus to the opener', async () => {
      await openPage();
      await user.click(dialog().parentElement!);
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(opener()).toHaveFocus();
    });

    it('stays open on a click inside the dialog', async () => {
      const onClose = vi.fn();
      await openPage(<Page onClose={onClose} />);
      await user.click(dialog());
      expect(onClose).not.toHaveBeenCalled();
    });

    it('closes on the close button and returns the focus to the opener', async () => {
      await openPage();
      await user.click(screen.getByRole('button', { name: 'Fechar' }));
      expect(opener()).toHaveFocus();
    });

    it('returns the focus past an autoFocus field', async () => {
      await openPage(
        <Page>
          <input aria-label="Nome" autoFocus />
        </Page>,
      );
      await user.keyboard('{Escape}');
      expect(opener()).toHaveFocus();
    });

    it('leaves alone a focus taken on purpose while closing', async () => {
      function Redirecting() {
        const [open, setOpen] = useState(false);
        const target = () => screen.getByRole('button', { name: 'Destino' });
        return (
          <>
            <button onClick={() => setOpen(true)}>Abrir</button>
            <button>Destino</button>
            {open && (
              <Modal
                title="Teste"
                onClose={() => {
                  target().focus();
                  setOpen(false);
                }}
              >
                Conteúdo
              </Modal>
            )}
          </>
        );
      }
      await openPage(<Redirecting />);
      await user.keyboard('{Escape}');
      expect(screen.getByRole('button', { name: 'Destino' })).toHaveFocus();
    });

    it('survives an opener that left the page', async () => {
      function Vanishing() {
        const [open, setOpen] = useState(false);
        const [gone, setGone] = useState(false);
        return (
          <>
            {!gone && <button onClick={() => setOpen(true)}>Abrir</button>}
            {open && (
              <Modal title="Teste" onClose={() => setOpen(false)}>
                <button onClick={() => setGone(true)}>Remover</button>
              </Modal>
            )}
          </>
        );
      }
      await openPage(<Vanishing />);
      await user.click(screen.getByRole('button', { name: 'Remover' }));
      await user.keyboard('{Escape}');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(document.body).toHaveFocus();
    });

    it('works under StrictMode, which replays the effects on mount', async () => {
      await openPage(
        <StrictMode>
          <Page />
        </StrictMode>,
      );
      expect(dialog()).toHaveFocus();
      await user.tab({ shift: true });
      expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
      await user.keyboard('{Escape}');
      expect(opener()).toHaveFocus();
    });
  });

  describe('nested modals', () => {
    function Nested({ removeOpener = false }: { removeOpener?: boolean }) {
      const [outer, setOuter] = useState(false);
      const [inner, setInner] = useState(false);
      return (
        <>
          <button onClick={() => setOuter(true)}>Abrir</button>
          {outer && (
            <Modal title="Fora" onClose={() => setOuter(false)}>
              {!(removeOpener && inner) && <button onClick={() => setInner(true)}>Abrir dentro</button>}
              {inner && (
                <Modal title="Dentro" onClose={() => setInner(false)}>
                  <button onClick={() => setOuter(false)}>Fechar tudo</button>
                </Modal>
              )}
            </Modal>
          )}
        </>
      );
    }

    async function openNested(ui: ReactNode = <Nested />) {
      await openPage(ui);
      await user.click(screen.getByRole('button', { name: 'Abrir dentro' }));
    }

    it('keeps Tab inside the top modal', async () => {
      await openNested();
      expect(dialog('Dentro')).toHaveFocus();
      screen.getByRole('button', { name: 'Fechar tudo' }).focus();
      await user.tab();
      expect(dialog('Dentro')).toContainElement(document.activeElement as HTMLElement);
    });

    it('closes only the top modal on Escape, returning the focus inside the one below', async () => {
      await openNested();
      await user.keyboard('{Escape}');
      expect(screen.queryByRole('dialog', { name: 'Dentro' })).not.toBeInTheDocument();
      expect(dialog('Fora')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Abrir dentro' })).toHaveFocus();
      await user.keyboard('{Escape}');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(opener()).toHaveFocus();
    });

    /** The inner modal owns its state, as in LogViewer: closing it leaves the outer listener subscribed. */
    function OwnState() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button onClick={() => setOpen(true)}>Abrir dentro</button>
          {open && (
            // flushSync stands in for the browser, which flushes React between two listeners of a real keypress.
            <Modal title="Dentro" onClose={() => flushSync(() => setOpen(false))}>
              Conteúdo
            </Modal>
          )}
        </>
      );
    }

    function Outer({ onClose }: { onClose: () => void }) {
      const [, setRenders] = useState(0);
      return (
        <>
          <button onClick={() => setRenders((n) => n + 1)}>Renderizar</button>
          <Modal title="Fora" onClose={() => onClose()}>
            <OwnState />
          </Modal>
        </>
      );
    }

    it.each([{ outerListener: 'first' }, { outerListener: 'last' }])(
      'closes one modal per Escape with the outer listener $outerListener',
      async ({ outerListener }) => {
        const onOuterClose = vi.fn();
        render(themed(<Outer onClose={onOuterClose} />));
        await user.click(screen.getByRole('button', { name: 'Abrir dentro' }));
        // A new onClose moves the outer listener behind the inner one.
        if (outerListener === 'last') fireEvent.click(screen.getByRole('button', { name: 'Renderizar' }));
        fireEvent.keyDown(window, { key: 'Escape' });
        expect(screen.queryByRole('dialog', { name: 'Dentro' })).not.toBeInTheDocument();
        expect(onOuterClose).not.toHaveBeenCalled();
      },
    );

    it('falls back to the modal below when the opener inside it is gone', async () => {
      await openNested(<Nested removeOpener />);
      await user.keyboard('{Escape}');
      expect(dialog('Fora')).toHaveFocus();
    });

    it('returns the focus to the first opener when both close at once', async () => {
      await openNested();
      await user.click(screen.getByRole('button', { name: 'Fechar tudo' }));
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(opener()).toHaveFocus();
    });
  });

  it.each([{ focus: 'on the button' }, { focus: 'dropped to the body' }])(
    'returns the focus to the first opener after one modal replaces another, with the focus $focus',
    async ({ focus }) => {
      function Swap() {
        const [step, setStep] = useState<'first' | 'second' | null>(null);
        return (
          <>
            <button onClick={() => setStep('first')}>Abrir</button>
            {step === 'first' && (
              <Modal title="Primeira" onClose={() => setStep(null)}>
                <button
                  onClick={(e) => {
                    // A browser does this to a submit button disabled while the request runs.
                    if (focus !== 'on the button') e.currentTarget.blur();
                    setStep('second');
                  }}
                >
                  Avançar
                </button>
              </Modal>
            )}
            {step === 'second' && (
              <Modal title="Segunda" onClose={() => setStep(null)}>
                <input aria-label="Nome" autoFocus />
              </Modal>
            )}
          </>
        );
      }
      await openPage(<Swap />);
      await user.click(screen.getByRole('button', { name: 'Avançar' }));
      expect(screen.getByRole('textbox', { name: 'Nome' })).toHaveFocus();
      await user.keyboard('{Escape}');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(opener()).toHaveFocus();
    },
  );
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

  it('renders the secondary option between Cancelar and the confirmation, and only it calls onSecondary', async () => {
    const user = setupUser();
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    const onSecondary = vi.fn();
    render(
      themed(
        <ConfirmDialog
          title="Completar o grupo Cards?"
          message="2 ações desligadas serão religadas."
          confirmLabel="Completar grupo"
          secondaryLabel="Editar ações"
          onSecondary={onSecondary}
          onConfirm={onConfirm}
          onCancel={onCancel}
        />,
      ),
    );

    const labels = screen.getAllByRole('button').map((button) => button.textContent);
    expect(labels.slice(-3)).toEqual(['Cancelar', 'Editar ações', 'Completar grupo']);
    await user.click(screen.getByRole('button', { name: 'Editar ações' }));
    expect(onSecondary).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
    expect(onCancel).not.toHaveBeenCalled();
  });

  it('shows no secondary option without secondaryLabel and onSecondary', () => {
    render(themed(<ConfirmDialog title="T" message="M" confirmLabel="Ok" secondaryLabel="Outra" onConfirm={noop} onCancel={noop} />));
    expect(screen.queryByRole('button', { name: 'Outra' })).not.toBeInTheDocument();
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
