import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render, screen } from '@testing-library/react';
import { Link } from 'react-router';
import { RouterHarness } from '../../test/router';
import { theme } from '../../styles/theme';
import {
  CheckboxField,
  ChoiceCard,
  Fieldset,
  FormGrid,
  Input,
  Label,
  RadioField,
  SearchInput,
  Select,
  SwitchField,
  TextArea,
} from './form';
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
    await user.type(screen.getByRole('textbox', { name: 'Nome' }), 'Ana');
    await user.type(screen.getByRole('textbox', { name: 'Prompt' }), 'texto');
    expect(screen.getByRole('textbox', { name: 'Nome' })).toHaveValue('Ana');
    expect(screen.getByRole('textbox', { name: 'Prompt' })).toHaveValue('texto');
  });
});

describe('Select', () => {
  it('shares the field focus contract and the disabled treatment', () => {
    const css = cssOf(<Select aria-label="Modelo" />);
    expect(css).toContain('border-color:#6c8cff');
    expect(css).toContain('opacity:0.5');
    expect(css).toContain('cursor:not-allowed');
  });

  it('compacts with $size="sm" and stretches with $fullWidth', () => {
    const md = cssOf(<Select aria-label="Modelo" />);
    expect(md).toContain('width:auto');
    expect(md).toContain('font-size:14px');

    const sm = cssOf(<Select aria-label="Modelo" $size="sm" />);
    expect(sm).toContain('padding:4px 8px');
    expect(sm).toContain('font-size:12px');

    const full = cssOf(<Select aria-label="Modelo" $fullWidth />);
    expect(full).toContain('width:100%');
  });

  it('applies the touch target only below the sm breakpoint and only when asked', () => {
    const plain = cssOf(<Select aria-label="Modelo" $size="sm" />);
    expect(plain).not.toContain('min-height');

    const touch = cssOf(<Select aria-label="Modelo" $size="sm" $touchTarget />);
    expect(touch).toMatch(/@media \(max-width: ?640px\)\{\.[\w-]+\{min-height:44px;\}\}/);
  });

  it('renders a native combobox and does not forward the style props', () => {
    render(
      <ThemeProvider theme={theme}>
        <Select aria-label="Modelo" $size="sm" $fullWidth $touchTarget defaultValue="a">
          <option value="a">Modelo A</option>
        </Select>
      </ThemeProvider>,
    );
    const select = screen.getByRole('combobox', { name: 'Modelo' });
    expect(select).toHaveValue('a');
    expect(select).not.toHaveAttribute('$size');
    expect(select).not.toHaveAttribute('$fullWidth');
    expect(select).not.toHaveAttribute('$touchTarget');
  });
});

describe('SearchInput', () => {
  it('reserves room for the search icon and the clear button', () => {
    const css = cssOf(<SearchInput aria-label="Buscar" defaultValue="x" />);
    expect(css).toContain('padding-left:34px');
    expect(css).toContain('padding-right:34px');
  });

  it('clears the value with Escape without submitting the form', async () => {
    const user = setupUser();
    const onSubmit = vi.fn((event: { preventDefault: () => void }) => event.preventDefault());
    render(
      <ThemeProvider theme={theme}>
        <form onSubmit={onSubmit}>
          <SearchInput aria-label="Buscar" defaultValue="kanban" />
          <button type="submit">Enviar</button>
        </form>
      </ThemeProvider>,
    );
    const input = screen.getByRole('searchbox', { name: 'Buscar' });
    expect(input).toHaveValue('kanban');

    await user.click(input);
    await user.keyboard('{Escape}');

    expect(input).toHaveValue('');
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('exposes an accessible clear button that clears and restores focus', async () => {
    const user = setupUser();
    const onValueChange = vi.fn();
    const onClear = vi.fn();
    render(
      <ThemeProvider theme={theme}>
        <SearchInput
          aria-label="Buscar"
          defaultValue="abc"
          onValueChange={onValueChange}
          onClear={onClear}
        />
      </ThemeProvider>,
    );
    const input = screen.getByRole('searchbox', { name: 'Buscar' });
    const clear = screen.getByRole('button', { name: 'Limpar busca' });

    await user.click(clear);

    expect(input).toHaveValue('');
    expect(input).toHaveFocus();
    expect(onValueChange).toHaveBeenLastCalledWith('');
    expect(onClear).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('button', { name: 'Limpar busca' })).not.toBeInTheDocument();
  });

  it('supports the controlled mode and reports the cleared value', async () => {
    const user = setupUser();
    const onValueChange = vi.fn();
    render(
      <ThemeProvider theme={theme}>
        <SearchInput aria-label="Buscar" value="filtro" onValueChange={onValueChange} />
      </ThemeProvider>,
    );
    const input = screen.getByRole('searchbox', { name: 'Buscar' });
    expect(input).toHaveValue('filtro');

    await user.click(input);
    await user.keyboard('{Escape}');

    expect(input).toHaveValue('filtro');
    expect(onValueChange).toHaveBeenLastCalledWith('');
  });

  it('can hide the clear button', () => {
    render(
      <ThemeProvider theme={theme}>
        <SearchInput aria-label="Buscar" defaultValue="abc" showClearButton={false} />
      </ThemeProvider>,
    );
    expect(screen.queryByRole('button', { name: 'Limpar busca' })).not.toBeInTheDocument();
  });
});

describe('Fieldset', () => {
  it('removes the native frame and styles the legend in 12px muted text', () => {
    const css = cssOf(
      <Fieldset>
        <legend>Dados</legend>
        <Input aria-label="nome" />
      </Fieldset>,
    );
    expect(css).toContain('border:none');
    expect(css).toContain('font-size:12px');
    expect(css).toContain('color:#8b95a5');

    render(
      <ThemeProvider theme={theme}>
        <Fieldset>
          <legend>Dados</legend>
        </Fieldset>
      </ThemeProvider>,
    );
    expect(screen.getByText('Dados').tagName).toBe('LEGEND');
  });
});

describe('FormGrid', () => {
  it('defaults to two columns and collapses to one column at 640px', () => {
    const css = cssOf(
      <FormGrid>
        <div />
      </FormGrid>,
    );
    expect(css).toContain('grid-template-columns:repeat(2, minmax(0, 1fr))');
    expect(css).toContain('@media (max-width: 640px)');
    expect(css).toContain('grid-template-columns:1fr');
  });

  it('supports three columns', () => {
    const css = cssOf(
      <FormGrid $columns={3}>
        <div />
      </FormGrid>,
    );
    expect(css).toContain('grid-template-columns:repeat(3, minmax(0, 1fr))');
    expect(css).not.toContain('repeat(2, minmax(0, 1fr))');
  });
});

describe('CheckboxField', () => {
  it('toggles with a click and with Space through the native checkbox', async () => {
    const user = setupUser();
    render(
      <ThemeProvider theme={theme}>
        <CheckboxField label="Notificar" description="Envia um e-mail ao concluir" />
      </ThemeProvider>,
    );
    const checkbox = screen.getByRole('checkbox', { name: /Notificar/ });
    expect(checkbox).not.toBeChecked();

    await user.click(checkbox);
    expect(checkbox).toBeChecked();

    await user.keyboard(' ');
    expect(checkbox).not.toBeChecked();
  });
});

describe('CheckboxField indeterminate', () => {
  it('shows the partial state until the box is checked', () => {
    const wrap = (checked: boolean, indeterminate: boolean) => (
      <ThemeProvider theme={theme}>
        <CheckboxField label="Cards" checked={checked} indeterminate={indeterminate} onChange={() => {}} />
      </ThemeProvider>
    );
    const { rerender } = render(wrap(false, true));
    expect(screen.getByRole('checkbox', { name: 'Cards' })).toBePartiallyChecked();

    rerender(wrap(false, false));
    expect(screen.getByRole('checkbox', { name: 'Cards' })).not.toBePartiallyChecked();

    rerender(wrap(true, true));
    expect(screen.getByRole('checkbox', { name: 'Cards' })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: 'Cards' })).not.toBePartiallyChecked();
  });
});

describe('RadioField', () => {
  it('renders a native radio with the Cobalt accent and focus ring', () => {
    const css = cssOf(<RadioField label="Plano A" description="Mensal" />);
    expect(css).toContain('accent-color:#6c8cff');
    expect(css).toContain('outline:2px solid #6c8cff');
    expect(css).toContain('font-size:12px');
  });

  it('groups by name and selects with a click', async () => {
    render(
      <ThemeProvider theme={theme}>
        <RadioField name="plano" value="a" label="Plano A" description="Mensal" />
        <RadioField name="plano" value="b" label="Plano B" />
      </ThemeProvider>,
    );
    const planA = screen.getByRole('radio', { name: /Plano A/ });
    const planB = screen.getByRole('radio', { name: 'Plano B' });
    expect(planA).not.toBeChecked();

    await user.click(planA);
    expect(planA).toBeChecked();
    expect(planB).not.toBeChecked();

    await user.click(planB);
    expect(planB).toBeChecked();
    expect(planA).not.toBeChecked();
  });

  it('selects the focused radio with Space', async () => {
    render(
      <ThemeProvider theme={theme}>
        <RadioField name="plano" value="a" label="Plano A" />
      </ThemeProvider>,
    );
    const planA = screen.getByRole('radio', { name: 'Plano A' });
    planA.focus();
    expect(planA).toHaveFocus();

    await user.keyboard(' ');
    expect(planA).toBeChecked();
  });

  it('$selected paints the option border and never reaches the DOM', () => {
    expect(cssOf(<RadioField $selected label="Plano A" />)).toContain('border:1px solid #6c8cff');
    expect(cssOf(<RadioField $selected={false} label="Plano A" />)).toContain(
      'border:1px solid transparent',
    );

    const { container } = render(
      <ThemeProvider theme={theme}>
        <RadioField $selected label="Plano A" />
      </ThemeProvider>,
    );
    const radio = screen.getByRole('radio', { name: 'Plano A' });
    expect(radio).not.toHaveAttribute('$selected');
    expect(container.querySelector('label')).not.toHaveAttribute('$selected');
  });
});

describe('SwitchField', () => {  it('renders a native switch for click and Space', async () => {
    const user = setupUser();
    render(
      <ThemeProvider theme={theme}>
        <SwitchField label="Avanço automático" />
      </ThemeProvider>,
    );
    const toggle = screen.getByRole('switch', { name: 'Avanço automático' });
    expect(toggle).not.toBeChecked();

    await user.click(toggle);
    expect(toggle).toBeChecked();

    await user.keyboard(' ');
    expect(toggle).not.toBeChecked();
  });

  it('draws a track and knob and keeps the Cobalt focus ring', () => {
    const css = cssOf(<SwitchField label="Avanço automático" />);
    expect(css).toContain('appearance:none');
    expect(css).toContain('border-radius:999px');
    expect(css).toContain('outline:2px solid #6c8cff');
  });
});

describe('ChoiceCard', () => {
  it('reflects $selected and $tone without a solid CTA fill', () => {
    const selected = cssOf(<ChoiceCard $selected>Plano A</ChoiceCard>);
    expect(selected).toContain('background:rgba(108, 140, 255, 0.14)');
    expect(selected).toContain('border-color:#6c8cff');
    expect(selected).not.toContain('background:#6c8cff');

    const danger = cssOf(<ChoiceCard $tone="danger">Plano B</ChoiceCard>);
    expect(danger).toContain('border-color:#ef5f5f');
    expect(danger).toContain('background:#151a21');
  });

  it('fires clicks and does not forward the style props to the DOM', async () => {
    const user = setupUser();
    const onClick = vi.fn();
    render(
      <ThemeProvider theme={theme}>
        <ChoiceCard $selected $tone="success" onClick={onClick}>
          Cartão
        </ChoiceCard>
      </ThemeProvider>,
    );
    const card = screen.getByRole('button', { name: 'Cartão' });
    expect(card).not.toHaveAttribute('$selected');
    expect(card).not.toHaveAttribute('$tone');

    await user.click(card);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('removes the underline so it can be used as a router Link', () => {
    expect(cssOf(<ChoiceCard>Plano</ChoiceCard>)).toContain('text-decoration:none');

    render(
      <RouterHarness>
        <ThemeProvider theme={theme}>
          <ChoiceCard as={Link} to="/planos">
            Planos
          </ChoiceCard>
        </ThemeProvider>
      </RouterHarness>,
    );
    const link = screen.getByRole('link', { name: 'Planos' });
    expect(link.tagName).toBe('A');
    expect(link).toHaveAttribute('href', '/planos');
  });

  it('supports $disabled for polymorphic elements like label without forwarding it to the DOM', () => {
    const disabledCss = cssOf(<ChoiceCard as="label" $disabled>Global</ChoiceCard>);
    expect(disabledCss).toContain('opacity:0.5');
    expect(disabledCss).toContain('cursor:not-allowed');
    expect(disabledCss).not.toContain(':hover');

    render(
      <ThemeProvider theme={theme}>
        <ChoiceCard as="label" $disabled data-testid="disabled-choice">
          <input type="checkbox" disabled /> Global
        </ChoiceCard>
      </ThemeProvider>,
    );
    const label = screen.getByTestId('disabled-choice');
    expect(label.tagName).toBe('LABEL');
    expect(label).not.toHaveAttribute('$disabled');
  });
});
