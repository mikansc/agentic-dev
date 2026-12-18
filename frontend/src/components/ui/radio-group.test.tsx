import { useState } from 'react';
import { render, screen, within } from '@testing-library/react';
import { ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import { setupUser } from '../../test/utils';
import { RadioGroup, type RadioGroupOption } from './radio-group';

const OPTIONS: readonly RadioGroupOption<string>[] = [
  { value: 'personal', label: 'Conta pessoal' },
  { value: 'acme', label: 'Organização acme' },
  { value: 'blocked', label: 'Organização bloqueada' },
];

function Harness({
  options = OPTIONS,
  initial = 'personal',
  onChange,
}: {
  options?: readonly RadioGroupOption<string>[];
  initial?: string;
  onChange?: (value: string) => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <ThemeProvider theme={theme}>
      <RadioGroup
        aria-label="Dono do repositório"
        options={options}
        value={value}
        onChange={(next) => {
          setValue(next);
          onChange?.(next);
        }}
      />
      <p id="hint-blocked">Sem permissão de criação</p>
    </ThemeProvider>
  );
}

describe('RadioGroup', () => {
  it('exposes only radios inside the group and links hints via aria-describedby', () => {
    render(
      <Harness
        options={[
          { value: 'personal', label: 'Conta pessoal' },
          { value: 'acme', label: 'Organização acme', describedBy: 'hint-blocked' },
          { value: 'blocked', label: 'Organização bloqueada', disabled: true },
        ]}
      />,
    );
    const group = screen.getByRole('radiogroup', { name: 'Dono do repositório' });
    const radios = within(group).getAllByRole('radio');
    const focusables = group.querySelectorAll('a[href], button, input, select, textarea, [tabindex]');

    expect(radios).toHaveLength(3);
    expect(Array.from(focusables)).toEqual(radios);
    expect(within(group).queryByText(/sem permissão/i)).not.toBeInTheDocument();

    const personal = screen.getByRole('radio', { name: 'Conta pessoal' });
    const acme = screen.getByRole('radio', { name: 'Organização acme' });
    const blocked = screen.getByRole('radio', { name: 'Organização bloqueada' });

    expect(personal).toHaveAttribute('aria-checked', 'true');
    expect(personal).toHaveAttribute('tabindex', '0');
    expect(acme).toHaveAttribute('tabindex', '-1');
    expect(blocked).toBeDisabled();
    expect(blocked).toHaveAttribute('tabindex', '-1');
    expect(document.getElementById(acme.getAttribute('aria-describedby') ?? '')).toHaveTextContent(
      'Sem permissão de criação',
    );
  });

  it('moves focus and selection with arrows, Home and End, skipping disabled options', async () => {
    const user = setupUser();
    render(
      <Harness
        options={[
          { value: 'personal', label: 'Conta pessoal' },
          { value: 'blocked', label: 'Organização bloqueada', disabled: true },
          { value: 'acme', label: 'Organização acme' },
        ]}
      />,
    );
    const personal = screen.getByRole('radio', { name: 'Conta pessoal' });
    const blocked = screen.getByRole('radio', { name: 'Organização bloqueada' });
    const acme = screen.getByRole('radio', { name: 'Organização acme' });

    personal.focus();
    await user.keyboard('{ArrowDown}');
    expect(acme).toHaveFocus();
    expect(acme).toHaveAttribute('aria-checked', 'true');
    expect(acme).toHaveAttribute('tabindex', '0');
    expect(blocked).toHaveAttribute('aria-checked', 'false');

    await user.keyboard('{ArrowDown}');
    expect(personal).toHaveFocus();
    expect(personal).toHaveAttribute('aria-checked', 'true');

    await user.keyboard('{End}');
    expect(acme).toHaveFocus();
    expect(acme).toHaveAttribute('aria-checked', 'true');

    await user.keyboard('{Home}');
    expect(personal).toHaveFocus();
    expect(personal).toHaveAttribute('aria-checked', 'true');
  });

  it('selects on click and reports the chosen value', async () => {
    const user = setupUser();
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    await user.click(screen.getByRole('radio', { name: 'Organização acme' }));

    expect(onChange).toHaveBeenCalledWith('acme');
    expect(screen.getByRole('radio', { name: 'Organização acme' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('radio', { name: 'Conta pessoal' })).toHaveAttribute('aria-checked', 'false');
  });
});
