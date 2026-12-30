import { render, screen, within } from '@testing-library/react';
import { type ReactElement, type ReactNode } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import { renderWithProviders, setupUser } from '../../test/utils';
import { useState } from 'react';
import { ListboxOption, MenuAnchor, MenuTrigger, MultiSelectMenu, SelectMenu, summarizeSelection } from './select-menu';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const options = [
  { value: 'a', label: 'Kanban', description: 'padrão' },
  { value: 'b', label: 'Speckit' },
];

const pinnedOptions = [
  { value: '', label: 'Todos os épicos', pinned: true },
  { value: 'a', label: 'Kanban' },
  { value: 'b', label: 'Speckit' },
];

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

describe('SelectMenu', () => {
  it('renders consecutive options sharing a group inside a named group, after the loose ones', async () => {
    const grouped = [
      { value: 'a', label: 'Kanban' },
      { value: 'b', label: 'Speckit', group: 'Concluídos' },
      { value: 'c', label: 'Legado', group: 'Concluídos' },
    ];
    renderWithProviders(<SelectMenu value="a" options={grouped} onChange={() => {}} ariaLabel="Quadro" />);
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    const group = screen.getByRole('group', { name: 'Concluídos' });
    expect(within(group).getAllByRole('option').map((item) => item.textContent?.trim())).toEqual(['Speckit', 'Legado']);
    expect(within(group).getByText('Concluídos')).toHaveAttribute('aria-hidden', 'true');
    expect(within(screen.getByRole('listbox')).getAllByRole('option')).toHaveLength(3);
    expect(screen.getAllByRole('group')).toHaveLength(1);
  });

  it('renders no group when no option declares one', async () => {
    renderWithProviders(<SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Quadro" />);
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    expect(screen.queryByRole('group')).not.toBeInTheDocument();
  });

  it('keeps arrow navigation across the group boundary', async () => {
    const grouped = [
      { value: 'a', label: 'Kanban' },
      { value: 'b', label: 'Speckit', group: 'Concluídos' },
    ];
    renderWithProviders(<SelectMenu value="a" options={grouped} onChange={() => {}} ariaLabel="Quadro" />);
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    expect(screen.getByRole('option', { name: 'Kanban' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: 'Speckit' })).toHaveFocus();
  });

  it('hides a group once the search leaves it without options', async () => {
    const grouped = [
      { value: 'a', label: 'Kanban' },
      { value: 'b', label: 'Speckit', group: 'Concluídos' },
    ];
    renderWithProviders(<SelectMenu value="a" options={grouped} onChange={() => {}} ariaLabel="Quadro" searchable />);
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    await user.type(screen.getByRole('searchbox'), 'kanb');
    expect(screen.queryByRole('group')).not.toBeInTheDocument();
  });

  it('shows the selected label and opens a listbox on click', async () => {
    renderWithProviders(<SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Quadro" />);
    const trigger = screen.getByRole('button', { name: 'Quadro' });
    expect(trigger).toHaveTextContent('Kanban');
    expect(trigger).toHaveAttribute('title', 'Kanban');
    await user.click(trigger);
    const list = screen.getByRole('listbox', { name: 'Quadro' });
    expect(within(list).getByRole('option', { name: /Speckit/ })).toBeInTheDocument();
    expect(within(list).getByText('padrão')).toBeInTheDocument();
  });

  it('selects an option and closes', async () => {
    const onChange = vi.fn();
    renderWithProviders(<SelectMenu value="a" options={options} onChange={onChange} ariaLabel="Quadro" />);
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    await user.click(screen.getByRole('option', { name: /Speckit/ }));
    expect(onChange).toHaveBeenCalledWith('b');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('closes on Escape and restores focus to the trigger', async () => {
    renderWithProviders(<SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Quadro" />);
    const trigger = screen.getByRole('button', { name: 'Quadro' });
    await user.click(trigger);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it('filters options when searchable', async () => {
    renderWithProviders(
      <SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Épico" searchable />,
    );
    await user.click(screen.getByRole('button', { name: 'Épico' }));
    expect(screen.getByPlaceholderText('Buscar…')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Buscar em Épico'), 'speck');
    expect(screen.getByRole('option', { name: /Speckit/ })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: /Kanban/ })).not.toBeInTheDocument();
  });

  it('keeps a pinned option visible while searching, reporting no match as status', async () => {
    const onChange = vi.fn();
    renderWithProviders(
      <SelectMenu
        value=""
        options={pinnedOptions}
        onChange={onChange}
        ariaLabel="Épico"
        searchable
        emptyMessage="Nenhum épico encontrado"
      />,
    );
    await user.click(screen.getByRole('button', { name: 'Épico' }));
    const search = screen.getByRole('searchbox', { name: 'Buscar em Épico' });

    await user.type(search, 'speck');
    expect(screen.getAllByRole('option').map((option) => option.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Speckit',
    ]);
    expect(screen.queryByRole('status')).not.toBeInTheDocument();

    await user.clear(search);
    await user.type(search, 'inexistente');
    expect(screen.getAllByRole('option').map((option) => option.textContent?.trim())).toEqual(['Todos os épicos']);
    expect(screen.getByRole('status')).toHaveTextContent('Nenhum épico encontrado');

    await user.click(screen.getByRole('option', { name: 'Todos os épicos' }));
    expect(onChange).toHaveBeenCalledWith('');
  });

  it('shows the default empty message only when no non-pinned option matches', async () => {
    renderWithProviders(<SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Quadro" searchable />);
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    const search = screen.getByRole('searchbox', { name: 'Buscar em Quadro' });

    await user.type(search, 'inexistente');
    expect(screen.queryByRole('option')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Nada encontrado');

    await user.clear(search);
    await user.type(search, '   ');
    expect(screen.getAllByRole('option')).toHaveLength(2);
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('uses the configured search placeholder', async () => {
    renderWithProviders(
      <SelectMenu
        value="a"
        options={options}
        onChange={() => {}}
        ariaLabel="Épico"
        searchable
        searchPlaceholder="Buscar épico"
      />,
    );
    await user.click(screen.getByRole('button', { name: 'Épico' }));
    expect(screen.getByPlaceholderText('Buscar épico')).toBeInTheDocument();
  });

  it('falls back to the placeholder, in text and title, when the value is no longer an option', () => {
    renderWithProviders(
      <SelectMenu value="gone" options={options} onChange={() => {}} ariaLabel="Quadro" placeholder="Selecionar quadro" />,
    );
    const trigger = screen.getByRole('button', { name: 'Quadro' });
    expect(trigger).toHaveTextContent('Selecionar quadro');
    expect(trigger).toHaveAttribute('title', 'Selecionar quadro');
  });

  it('starts at the first/last option, wraps and returns to the search field', async () => {
    renderWithProviders(<SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Quadro" searchable />);
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    const search = screen.getByRole('searchbox', { name: 'Buscar em Quadro' });
    expect(search).toHaveFocus();

    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: /Kanban/ })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: /Speckit/ })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: /Kanban/ })).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(search).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(screen.getByRole('option', { name: /Speckit/ })).toHaveFocus();
  });
});

describe('MenuAnchor', () => {
  it('positions the anchor and keeps it from overflowing its container', () => {
    const css = cssOf(<MenuAnchor>conteúdo</MenuAnchor>);

    expect(css).toContain('position:relative');
    expect(css).toContain('min-width:0');
  });
});

describe('MenuTrigger', () => {
  it.each([
    { label: 'automatic width', props: {}, width: 'width:auto' },
    { label: 'numeric width', props: { $width: 240 }, width: 'width:240px' },
    { label: 'CSS width', props: { $width: '18rem' }, width: 'width:18rem' },
    { label: 'full width', props: { $fullWidth: true, $width: 240 }, width: 'width:100%' },
  ])('renders the $label', ({ props, width }) => {
    const css = cssOf(<MenuTrigger {...props}>Abrir</MenuTrigger>);

    expect(css).toContain(width);
  });

  it('does not leak the transient width props to the DOM', () => {
    render(
      themed(
        <MenuTrigger $width={240} $fullWidth>
          Abrir
        </MenuTrigger>,
      ),
    );

    const trigger = screen.getByRole('button', { name: 'Abrir' });
    expect(trigger).not.toHaveAttribute('$width');
    expect(trigger).not.toHaveAttribute('$fullWidth');
  });
});

describe('ListboxOption', () => {
  it('is a button by default and highlights only when $active is set', () => {
    const inactive = cssOf(<ListboxOption>Opção</ListboxOption>);
    const active = cssOf(
      <ListboxOption $active>Opção</ListboxOption>,
    );

    expect(inactive).toContain('background:transparent');
    expect(active).toContain('background:rgba(108, 140, 255, 0.14)');
  });

  it('renders as a list item when the listbox is a semantic list', () => {
    render(
      themed(
        <ul>
          <ListboxOption as="li" role="option" aria-selected>
            Opção
          </ListboxOption>
        </ul>,
      ),
    );

    const option = screen.getByRole('option', { name: 'Opção' });
    expect(option.tagName).toBe('LI');
    expect(option).not.toHaveAttribute('type');
  });

  it('does not leak the transient $active prop to the DOM', () => {
    render(themed(<ListboxOption $active>Opção</ListboxOption>));

    expect(screen.getByRole('button', { name: 'Opção' })).not.toHaveAttribute('$active');
  });
});

describe('summarizeSelection', () => {
  it('lists every name that fits the budget', () => {
    expect(summarizeSelection(['Cards', 'Notas'], 32)).toBe('Cards, Notas');
  });

  it('cuts at the budget and counts the hidden names', () => {
    expect(summarizeSelection(['Consulta', 'Movimentação', 'Execução', 'Épicos'], 25)).toBe('Consulta, Movimentação +2');
  });

  it('counts the +N suffix in the budget', () => {
    expect(summarizeSelection(['Consulta', 'Movimentação', 'Execução', 'Épicos'], 24)).toBe('Consulta +3');
  });

  it('always shows the first name, even when it alone passes the budget', () => {
    expect(summarizeSelection(['Movimentação', 'Cards'], 4)).toBe('Movimentação +1');
  });

  it('is empty for no selection', () => {
    expect(summarizeSelection([])).toBe('');
  });
});

describe('MultiSelectMenu', () => {
  const groups = [
    { value: 'q', label: 'Consulta', description: 'get_card', trailing: '2/2' },
    { value: 'c', label: 'Cards' },
    {
      value: 'm',
      label: 'Movimentação',
      partial: true,
      summaryLabel: 'Movimentação · 1/3',
      trailing: <span>1/3</span>,
      secondaryAction: { label: 'Editar ações', onSelect: () => undefined },
    },
    { value: 'e', label: 'Execução' },
  ];

  function Harness({
    initial = [] as string[],
    budget,
    items = groups,
    onSecondary,
    closeOnToggle,
  }: {
    initial?: string[];
    budget?: number;
    items?: typeof groups;
    onSecondary?: () => void;
    closeOnToggle?: boolean;
  }) {
    const [values, setValues] = useState(initial);
    const options = onSecondary
      ? items.map((item) => (item.secondaryAction ? { ...item, secondaryAction: { label: 'Editar ações', onSelect: onSecondary } } : item))
      : items;
    return (
      <MultiSelectMenu
        ariaLabel="Ações"
        placeholder="Nenhuma ação"
        values={values}
        options={options}
        onToggle={(value, { close }) => {
          setValues((current) => (current.includes(value) ? current.filter((v) => v !== value) : [...current, value]));
          if (closeOnToggle) close();
        }}
        labelBudget={budget}
      />
    );
  }

  const menu = () => screen.getByRole('group', { name: 'Ações' });

  it('shows the placeholder with no selection', () => {
    renderWithProviders(<Harness />);

    expect(screen.getByRole('button', { name: 'Ações' })).toHaveTextContent('Nenhuma ação');
  });

  it('keeps the menu open while toggling and updates the trigger label', async () => {
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole('button', { name: 'Ações' }));

    await user.click(within(menu()).getByRole('checkbox', { name: 'Consulta' }));
    await user.click(within(menu()).getByRole('checkbox', { name: 'Cards' }));

    expect(menu()).toBeInTheDocument();
    expect(within(menu()).getByRole('checkbox', { name: 'Consulta' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('button', { name: 'Ações' })).toHaveTextContent('Consulta, Cards');

    await user.click(within(menu()).getByRole('checkbox', { name: 'Consulta' }));
    expect(within(menu()).getByRole('checkbox', { name: 'Consulta' })).toHaveAttribute('aria-checked', 'false');
    expect(screen.getByRole('button', { name: 'Ações' })).toHaveTextContent('Cards');
  });

  it('is a group popover controlled by the trigger, not a listbox', async () => {
    renderWithProviders(<Harness />);
    const trigger = screen.getByRole('button', { name: 'Ações' });
    expect(trigger).not.toHaveAttribute('aria-haspopup');
    await user.click(trigger);

    expect(screen.queryByRole('listbox')).toBeNull();
    expect(trigger).toHaveAttribute('aria-controls', menu().id);
    expect(trigger).toHaveAttribute('aria-expanded', 'true');
  });

  it('summarizes with +N past the budget and uses summaryLabel on the trigger and its title', () => {
    renderWithProviders(<Harness initial={['q', 'c', 'm', 'e']} budget={20} />);

    const trigger = screen.getByRole('button', { name: 'Ações' });
    expect(trigger).toHaveTextContent('Consulta, Cards +2');
    expect(trigger).toHaveAttribute('title', 'Consulta, Cards, Movimentação · 1/3, Execução');
  });

  it('falls back to "(parcial)" for a partial option without summaryLabel', () => {
    renderWithProviders(<Harness initial={['m']} items={[{ value: 'm', label: 'Movimentação', partial: true } as (typeof groups)[number]]} />);

    expect(screen.getByRole('button', { name: 'Ações' })).toHaveTextContent('Movimentação (parcial)');
  });

  it('shows a partial option as mixed and reports the click without deciding the selection', async () => {
    renderWithProviders(<Harness initial={['m']} />);

    await user.click(screen.getByRole('button', { name: 'Ações' }));
    const box = within(menu()).getByRole('checkbox', { name: 'Movimentação' });
    expect(box).toHaveAttribute('aria-checked', 'mixed');
  });

  it('describes the checkbox with the description and trailing content, keeping the name to the label', async () => {
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole('button', { name: 'Ações' }));

    const box = within(menu()).getByRole('checkbox', { name: 'Consulta' });
    expect(box).toHaveAccessibleDescription('get_card 2/2');
  });

  it('close() from onToggle closes the menu and returns focus to the trigger', async () => {
    renderWithProviders(<Harness closeOnToggle />);
    const trigger = screen.getByRole('button', { name: 'Ações' });
    await user.click(trigger);
    await user.click(within(menu()).getByRole('checkbox', { name: 'Cards' }));

    expect(screen.queryByRole('group', { name: 'Ações' })).toBeNull();
    expect(trigger).toHaveFocus();
  });

  it('toggles with the keyboard and closes with Escape returning focus to the trigger', async () => {
    renderWithProviders(<Harness />);
    const trigger = screen.getByRole('button', { name: 'Ações' });
    trigger.focus();
    await user.keyboard('{ArrowDown}');

    expect(within(menu()).getByRole('checkbox', { name: 'Consulta' })).toHaveFocus();
    await user.keyboard('{ArrowDown}{Enter}');
    expect(within(menu()).getByRole('checkbox', { name: 'Cards' })).toHaveAttribute('aria-checked', 'true');
    await user.keyboard(' ');
    expect(within(menu()).getByRole('checkbox', { name: 'Cards' })).toHaveAttribute('aria-checked', 'false');

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('group', { name: 'Ações' })).toBeNull();
    expect(trigger).toHaveFocus();
  });

  it('wraps ArrowUp/ArrowDown across the rows', async () => {
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole('button', { name: 'Ações' }));

    await user.keyboard('{ArrowUp}');
    expect(within(menu()).getByRole('checkbox', { name: 'Execução' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(within(menu()).getByRole('checkbox', { name: 'Consulta' })).toHaveFocus();
  });

  it('moves between the checkbox and the secondary action with Arrow keys and Tab without closing', async () => {
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole('button', { name: 'Ações' }));
    const box = within(menu()).getByRole('checkbox', { name: 'Movimentação' });
    box.focus();

    await user.keyboard('{ArrowRight}');
    const secondary = within(menu()).getByRole('button', { name: 'Editar ações' });
    expect(secondary).toHaveFocus();
    await user.keyboard('{ArrowLeft}');
    expect(box).toHaveFocus();
    await user.keyboard('{Tab}');
    expect(secondary).toHaveFocus();
    await user.keyboard('{Shift>}{Tab}{/Shift}');
    expect(box).toHaveFocus();
    expect(menu()).toBeInTheDocument();
  });

  it('closes on Tab from the last control of the row', async () => {
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole('button', { name: 'Ações' }));
    within(menu()).getByRole('button', { name: 'Editar ações' }).focus();

    await user.keyboard('{Tab}');
    expect(screen.queryByRole('group', { name: 'Ações' })).toBeNull();
  });

  it('runs the secondary action with Enter, closing the menu and returning focus to the trigger', async () => {
    const onSecondary = vi.fn();
    renderWithProviders(<Harness onSecondary={onSecondary} />);
    const trigger = screen.getByRole('button', { name: 'Ações' });
    await user.click(trigger);
    within(menu()).getByRole('button', { name: 'Editar ações' }).focus();

    await user.keyboard('{Enter}');
    expect(onSecondary).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('group', { name: 'Ações' })).toBeNull();
    expect(trigger).toHaveFocus();
  });

  it('does not toggle the row when its secondary action is used', async () => {
    renderWithProviders(<Harness onSecondary={() => undefined} />);
    const trigger = screen.getByRole('button', { name: 'Ações' });
    await user.click(trigger);
    await user.click(within(menu()).getByRole('button', { name: 'Editar ações' }));

    expect(trigger).toHaveTextContent('Nenhuma ação');
  });

  it('renders the option description under the label', async () => {
    renderWithProviders(<Harness />);
    await user.click(screen.getByRole('button', { name: 'Ações' }));

    expect(within(menu()).getByRole('checkbox', { name: 'Consulta' })).toHaveTextContent('get_card');
  });
});
