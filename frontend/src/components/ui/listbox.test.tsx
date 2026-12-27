import { useState } from 'react';
import { render, screen, within } from '@testing-library/react';
import { ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import { setupUser } from '../../test/utils';
import { Listbox, type ListboxItem } from './listbox';

const OPTIONS: readonly ListboxItem[] = [
  { value: 'a', content: 'Template A' },
  { value: 'b', content: 'Template B' },
  { value: 'c', content: 'Template C' },
];

function Harness({
  options = OPTIONS,
  initial = 'a',
  onChange,
}: {
  options?: readonly ListboxItem[];
  initial?: string;
  onChange?: (value: string) => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <ThemeProvider theme={theme}>
      <Listbox
        aria-label="Templates"
        options={options}
        value={value}
        onChange={(next) => {
          setValue(next);
          onChange?.(next);
        }}
      />
      <p id="hint-b">Dica fora da lista</p>
    </ThemeProvider>
  );
}

describe('Listbox', () => {
  it('exposes only options inside the listbox and links hints via aria-describedby', () => {
    render(
      <Harness
        options={[
          { value: 'a', content: 'Template A' },
          { value: 'b', content: 'Template B', describedBy: 'hint-b' },
          { value: 'c', content: 'Template C', disabled: true },
        ]}
      />,
    );
    const listbox = screen.getByRole('listbox', { name: 'Templates' });
    const options = within(listbox).getAllByRole('option');
    const focusables = listbox.querySelectorAll('a[href], button, input, select, textarea, [tabindex]');

    expect(options).toHaveLength(3);
    expect(Array.from(focusables)).toEqual(options);
    expect(within(listbox).queryByText(/dica fora/i)).not.toBeInTheDocument();

    const a = screen.getByRole('option', { name: 'Template A' });
    const b = screen.getByRole('option', { name: 'Template B' });
    const c = screen.getByRole('option', { name: 'Template C' });

    expect(a).toHaveAttribute('aria-selected', 'true');
    expect(a).toHaveAttribute('tabindex', '0');
    expect(b).toHaveAttribute('tabindex', '-1');
    expect(b).toHaveAttribute('aria-describedby', 'hint-b');
    expect(c).toBeDisabled();
    expect(c).toHaveAttribute('tabindex', '-1');
  });

  it('moves focus and selection with arrows, Home and End, skipping disabled options', async () => {
    const user = setupUser();
    render(
      <Harness
        options={[
          { value: 'a', content: 'Template A' },
          { value: 'b', content: 'Template B', disabled: true },
          { value: 'c', content: 'Template C' },
        ]}
      />,
    );
    const a = screen.getByRole('option', { name: 'Template A' });
    const b = screen.getByRole('option', { name: 'Template B' });
    const c = screen.getByRole('option', { name: 'Template C' });

    await user.tab();
    expect(a).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(c).toHaveFocus();
    expect(c).toHaveAttribute('aria-selected', 'true');
    expect(b).toHaveAttribute('aria-selected', 'false');

    await user.keyboard('{ArrowDown}');
    expect(a).toHaveFocus();
    expect(a).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{End}');
    expect(c).toHaveFocus();
    expect(c).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{Home}');
    expect(a).toHaveFocus();
    expect(a).toHaveAttribute('aria-selected', 'true');
  });

  it('exposes multiple selection with aria-multiselectable when selectedValues is given', async () => {
    const user = setupUser();
    function MultiHarness() {
      const [selected, setSelected] = useState<string[]>(['b']);
      return (
        <ThemeProvider theme={theme}>
          <Listbox
            aria-label="Templates"
            options={OPTIONS}
            value={null}
            selectedValues={selected}
            onChange={(next) => setSelected((current) => (current.includes(next) ? current.filter((v) => v !== next) : [...current, next]))}
          />
        </ThemeProvider>
      );
    }
    render(<MultiHarness />);
    const listbox = screen.getByRole('listbox', { name: 'Templates' });
    expect(listbox).toHaveAttribute('aria-multiselectable', 'true');
    expect(screen.getByRole('option', { name: 'Template B' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('option', { name: 'Template A' })).toHaveAttribute('aria-selected', 'false');

    await user.click(screen.getByRole('option', { name: 'Template A' }));
    expect(screen.getByRole('option', { name: 'Template A' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('option', { name: 'Template B' })).toHaveAttribute('aria-selected', 'true');

    await user.click(screen.getByRole('option', { name: 'Template B' }));
    expect(screen.getByRole('option', { name: 'Template B' })).toHaveAttribute('aria-selected', 'false');
  });

  it('moves focus without toggling selection on arrows, Home and End in multiselect mode', async () => {
    const user = setupUser();
    const onChange = vi.fn();
    function MultiKeyboardHarness() {
      const [selected, setSelected] = useState<string[]>(['a']);
      return (
        <ThemeProvider theme={theme}>
          <Listbox
            aria-label="Templates"
            options={[
              { value: 'a', content: 'Template A' },
              { value: 'b', content: 'Template B', disabled: true },
              { value: 'c', content: 'Template C' },
              { value: 'd', content: 'Template D' },
            ]}
            value={null}
            selectedValues={selected}
            onChange={(next) => {
              onChange(next);
              setSelected((current) =>
                current.includes(next) ? current.filter((v) => v !== next) : [...current, next],
              );
            }}
          />
        </ThemeProvider>
      );
    }
    render(<MultiKeyboardHarness />);

    const a = screen.getByRole('option', { name: 'Template A' });
    const c = screen.getByRole('option', { name: 'Template C' });
    const d = screen.getByRole('option', { name: 'Template D' });

    expect(a).toHaveAttribute('tabindex', '0');
    expect(c).toHaveAttribute('tabindex', '-1');

    await user.tab();
    expect(a).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(c).toHaveFocus();
    expect(c).toHaveAttribute('tabindex', '0');
    expect(a).toHaveAttribute('tabindex', '-1');
    expect(onChange).not.toHaveBeenCalled();
    expect(a).toHaveAttribute('aria-selected', 'true');
    expect(c).toHaveAttribute('aria-selected', 'false');

    // Space toggles the focused item and keeps tabIndex=0 on it instead of snapping back to the first selected item.
    await user.keyboard(' ');
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenLastCalledWith('c');
    expect(c).toHaveAttribute('aria-selected', 'true');
    expect(c).toHaveAttribute('tabindex', '0');
    expect(a).toHaveAttribute('tabindex', '-1');

    // End/Home only move focus and update tabIndex.
    await user.keyboard('{End}');
    expect(d).toHaveFocus();
    expect(d).toHaveAttribute('tabindex', '0');
    expect(d).toHaveAttribute('aria-selected', 'false');
    expect(onChange).toHaveBeenCalledTimes(1);

    await user.keyboard('{Enter}');
    expect(onChange).toHaveBeenCalledTimes(2);
    expect(onChange).toHaveBeenLastCalledWith('d');
    expect(d).toHaveAttribute('aria-selected', 'true');
    expect(d).toHaveAttribute('tabindex', '0');

    await user.keyboard('{Home}');
    expect(a).toHaveFocus();
    expect(a).toHaveAttribute('tabindex', '0');
    expect(onChange).toHaveBeenCalledTimes(2);
  });

  it('selects an option on click', async () => {
    const user = setupUser();
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    await user.click(screen.getByRole('option', { name: 'Template B' }));

    expect(onChange).toHaveBeenCalledWith('b');
    expect(screen.getByRole('option', { name: 'Template B' })).toHaveAttribute('aria-selected', 'true');
  });

  it('supports the active-descendant menu mode with li options and no roving tab stops', async () => {
    const user = setupUser();
    const onChange = vi.fn();
    const items: ListboxItem[] = [
      { value: 'a', id: 'option-0', content: 'Alpha' },
      { value: 'b', id: 'option-1', content: 'Beta' },
    ];
    function ActiveHarness() {
      const [active, setActive] = useState(0);
      return (
        <ThemeProvider theme={theme}>
          <Listbox
            aria-label="Resultados"
            variant="menu"
            options={items}
            activeIndex={active}
            onActiveIndexChange={setActive}
            onChange={onChange}
          />
        </ThemeProvider>
      );
    }
    render(<ActiveHarness />);
    const listbox = screen.getByRole('listbox', { name: 'Resultados' });
    const options = within(listbox).getAllByRole('option');

    expect(options.map((option) => option.tagName)).toEqual(['LI', 'LI']);
    expect(options.map((option) => option.id)).toEqual(['option-0', 'option-1']);
    expect(options[0]).toHaveAttribute('aria-selected', 'true');
    expect(options[1]).toHaveAttribute('aria-selected', 'false');
    expect(options.every((option) => option.getAttribute('tabindex') === '-1')).toBe(true);

    await user.hover(options[1]!);
    expect(options[1]).toHaveAttribute('aria-selected', 'true');
    expect(options[0]).toHaveAttribute('aria-selected', 'false');

    await user.click(options[0]!);
    expect(onChange).toHaveBeenCalledWith('a');
  });
});
