import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StrictMode, useState, type ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import { Modal } from './Modal';

const themed = (ui: ReactNode) => <ThemeProvider theme={theme}>{ui}</ThemeProvider>;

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
  await userEvent.click(screen.getByRole('button', { name: 'Abrir' }));
}

const dialog = (name = 'Teste') => screen.getByRole('dialog', { name });
const opener = () => screen.getByRole('button', { name: 'Abrir' });

describe('Modal', () => {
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
    await userEvent.keyboard('abc');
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
      await userEvent.tab();
      expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
    });

    it('goes from the first focusable to the last with Shift', async () => {
      await openPage(fields);
      screen.getByRole('button', { name: 'Fechar' }).focus();
      await userEvent.tab({ shift: true });
      expect(screen.getByRole('button', { name: 'Último' })).toHaveFocus();
    });

    it('goes to the last focusable with Shift from the dialog itself', async () => {
      await openPage(fields);
      expect(dialog()).toHaveFocus();
      await userEvent.tab({ shift: true });
      expect(screen.getByRole('button', { name: 'Último' })).toHaveFocus();
    });

    it('leaves the middle of the dialog to the browser', async () => {
      await openPage(fields);
      screen.getByRole('button', { name: 'Fechar' }).focus();
      await userEvent.tab();
      expect(screen.getByRole('textbox', { name: 'Primeiro' })).toHaveFocus();
    });

    it('brings back a focus that escaped the dialog', async () => {
      await openPage(fields);
      screen.getByRole('button', { name: 'Depois' }).focus();
      await userEvent.tab();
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
      await userEvent.tab();
      expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();

      await userEvent.click(release);
      await userEvent.tab();
      expect(screen.getByRole('button', { name: 'Salvar' })).toHaveFocus();
      await userEvent.tab();
      expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
    });
  });

  describe('closing', () => {
    it('closes on Escape and returns the focus to the opener', async () => {
      await openPage();
      await userEvent.keyboard('{Escape}');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(opener()).toHaveFocus();
    });

    it('closes on a backdrop click and returns the focus to the opener', async () => {
      await openPage();
      await userEvent.click(dialog().parentElement!);
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(opener()).toHaveFocus();
    });

    it('stays open on a click inside the dialog', async () => {
      const onClose = vi.fn();
      await openPage(<Page onClose={onClose} />);
      await userEvent.click(dialog());
      expect(onClose).not.toHaveBeenCalled();
    });

    it('closes on the close button and returns the focus to the opener', async () => {
      await openPage();
      await userEvent.click(screen.getByRole('button', { name: 'Fechar' }));
      expect(opener()).toHaveFocus();
    });

    it('returns the focus past an autoFocus field', async () => {
      await openPage(
        <Page>
          <input aria-label="Nome" autoFocus />
        </Page>,
      );
      await userEvent.keyboard('{Escape}');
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
      await userEvent.keyboard('{Escape}');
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
      await userEvent.click(screen.getByRole('button', { name: 'Remover' }));
      await userEvent.keyboard('{Escape}');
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
      await userEvent.tab({ shift: true });
      expect(screen.getByRole('button', { name: 'Fechar' })).toHaveFocus();
      await userEvent.keyboard('{Escape}');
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
      await userEvent.click(screen.getByRole('button', { name: 'Abrir dentro' }));
    }

    it('keeps Tab inside the top modal', async () => {
      await openNested();
      expect(dialog('Dentro')).toHaveFocus();
      screen.getByRole('button', { name: 'Fechar tudo' }).focus();
      await userEvent.tab();
      expect(dialog('Dentro')).toContainElement(document.activeElement as HTMLElement);
    });

    it('closes only the top modal on Escape, returning the focus inside the one below', async () => {
      await openNested();
      await userEvent.keyboard('{Escape}');
      expect(screen.queryByRole('dialog', { name: 'Dentro' })).not.toBeInTheDocument();
      expect(dialog('Fora')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Abrir dentro' })).toHaveFocus();
      await userEvent.keyboard('{Escape}');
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
        await userEvent.click(screen.getByRole('button', { name: 'Abrir dentro' }));
        // A new onClose moves the outer listener behind the inner one.
        if (outerListener === 'last') fireEvent.click(screen.getByRole('button', { name: 'Renderizar' }));
        fireEvent.keyDown(window, { key: 'Escape' });
        expect(screen.queryByRole('dialog', { name: 'Dentro' })).not.toBeInTheDocument();
        expect(onOuterClose).not.toHaveBeenCalled();
      },
    );

    it('falls back to the modal below when the opener inside it is gone', async () => {
      await openNested(<Nested removeOpener />);
      await userEvent.keyboard('{Escape}');
      expect(dialog('Fora')).toHaveFocus();
    });

    it('returns the focus to the first opener when both close at once', async () => {
      await openNested();
      await userEvent.click(screen.getByRole('button', { name: 'Fechar tudo' }));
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
      await userEvent.click(screen.getByRole('button', { name: 'Avançar' }));
      expect(screen.getByRole('textbox', { name: 'Nome' })).toHaveFocus();
      await userEvent.keyboard('{Escape}');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(opener()).toHaveFocus();
    },
  );
});
