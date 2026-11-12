import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders } from '../../test/utils';
import { LabelsDropdown, labelsSummary } from './LabelsDropdown';

function Harness({ initial = [], max = 10, onToggle = vi.fn() }: { initial?: string[]; max?: number; onToggle?: (name: string) => void }) {
  const [selected, setSelected] = useState(initial);
  return (
    <>
      <LabelsDropdown
        options={['bug', 'melhoria', 'ui']}
        selected={selected}
        max={max}
        onToggle={(name) => {
          onToggle(name);
          setSelected((s) => (s.includes(name) ? s.filter((l) => l !== name) : [...s, name]));
        }}
      />
      <button type="button">Fora</button>
    </>
  );
}

const trigger = () => screen.getByRole('button', { name: /^Labels:/ });
const menu = () => screen.queryByRole('group', { name: 'Labels' });

describe('labelsSummary', () => {
  it('counts the selected labels', () => {
    expect(labelsSummary(0)).toBe('Nenhuma label selecionada');
    expect(labelsSummary(1)).toBe('1 label selecionada');
    expect(labelsSummary(3)).toBe('3 labels selecionadas');
  });
});

describe('LabelsDropdown', () => {
  it('starts closed and shows how many labels are selected', () => {
    renderWithProviders(<Harness initial={['bug', 'ui']} />);
    expect(trigger()).toHaveTextContent('2 labels selecionadas');
    expect(trigger()).toHaveAttribute('aria-expanded', 'false');
    expect(menu()).not.toBeInTheDocument();
  });

  it('lists the labels with the selected ones ticked', async () => {
    renderWithProviders(<Harness initial={['melhoria']} />);
    await userEvent.click(trigger());
    expect(trigger()).toHaveAttribute('aria-expanded', 'true');
    const group = within(menu()!);
    expect(group.getAllByRole('checkbox').map((box) => box.parentElement?.textContent)).toEqual(['bug', 'melhoria', 'ui']);
    expect(group.getByRole('checkbox', { name: 'melhoria' })).toBeChecked();
    expect(group.getByRole('checkbox', { name: 'bug' })).not.toBeChecked();
    expect(group.getByRole('checkbox', { name: 'bug' })).toHaveFocus();
  });

  it('stays open while labels are ticked and updates the count', async () => {
    const onToggle = vi.fn();
    renderWithProviders(<Harness onToggle={onToggle} />);
    await userEvent.click(trigger());
    await userEvent.click(screen.getByRole('checkbox', { name: 'bug' }));
    await userEvent.click(screen.getByRole('checkbox', { name: 'ui' }));
    expect(onToggle.mock.calls).toEqual([['bug'], ['ui']]);
    expect(menu()).toBeInTheDocument();
    expect(trigger()).toHaveTextContent('2 labels selecionadas');
    await userEvent.click(screen.getByRole('checkbox', { name: 'bug' }));
    expect(trigger()).toHaveTextContent('1 label selecionada');
  });

  it('moves between the options with the arrows and ticks with space', async () => {
    renderWithProviders(<Harness />);
    await userEvent.click(trigger());
    await userEvent.keyboard('{ArrowDown}');
    expect(screen.getByRole('checkbox', { name: 'melhoria' })).toHaveFocus();
    await userEvent.keyboard('{ArrowUp}{ArrowUp}');
    expect(screen.getByRole('checkbox', { name: 'ui' })).toHaveFocus();
    await userEvent.keyboard(' ');
    expect(screen.getByRole('checkbox', { name: 'ui' })).toBeChecked();
  });

  it('closes with Escape, giving the focus back, without letting the key reach the page', async () => {
    const onWindowKey = vi.fn();
    window.addEventListener('keydown', onWindowKey);
    renderWithProviders(<Harness />);
    await userEvent.click(trigger());
    await userEvent.keyboard('{Escape}');
    window.removeEventListener('keydown', onWindowKey);
    expect(menu()).not.toBeInTheDocument();
    expect(trigger()).toHaveFocus();
    expect(onWindowKey).not.toHaveBeenCalled();
  });

  it('closes with a click outside or with Tab', async () => {
    renderWithProviders(<Harness />);
    await userEvent.click(trigger());
    await userEvent.click(screen.getByRole('button', { name: 'Fora' }));
    expect(menu()).not.toBeInTheDocument();
    await userEvent.click(trigger());
    await userEvent.tab();
    expect(menu()).not.toBeInTheDocument();
  });

  it('closes when the trigger is clicked again', async () => {
    renderWithProviders(<Harness />);
    await userEvent.click(trigger());
    await userEvent.click(trigger());
    expect(menu()).not.toBeInTheDocument();
  });

  it('disables the labels not selected once the limit is reached', async () => {
    renderWithProviders(<Harness initial={['bug', 'ui']} max={2} />);
    await userEvent.click(trigger());
    expect(screen.getByRole('checkbox', { name: 'melhoria' })).toBeDisabled();
    expect(screen.getByRole('checkbox', { name: 'bug' })).toBeEnabled();
    await userEvent.click(screen.getByRole('checkbox', { name: 'bug' }));
    expect(screen.getByRole('checkbox', { name: 'melhoria' })).toBeEnabled();
  });
});
