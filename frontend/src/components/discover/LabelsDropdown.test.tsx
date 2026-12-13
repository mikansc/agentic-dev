import { screen, within } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, setupUser } from '../../test/utils';
import { LabelsDropdown, labelsSummary } from './LabelsDropdown';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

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

  it('uses the shared menu trigger and the 280px popover', async () => {
    renderWithProviders(<Harness />);
    expect(getComputedStyle(trigger()).width).toBe('100%');

    await user.click(trigger());
    expect(getComputedStyle(menu()!).width).toBe('280px');
  });

  it('lists the labels with the selected ones ticked', async () => {
    renderWithProviders(<Harness initial={['melhoria']} />);
    await user.click(trigger());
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
    await user.click(trigger());
    await user.click(screen.getByRole('checkbox', { name: 'bug' }));
    await user.click(screen.getByRole('checkbox', { name: 'ui' }));
    expect(onToggle.mock.calls).toEqual([['bug'], ['ui']]);
    expect(menu()).toBeInTheDocument();
    expect(trigger()).toHaveTextContent('2 labels selecionadas');
    await user.click(screen.getByRole('checkbox', { name: 'bug' }));
    expect(trigger()).toHaveTextContent('1 label selecionada');
  });

  it('moves between the options with the arrows and ticks with space', async () => {
    renderWithProviders(<Harness />);
    await user.click(trigger());
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('checkbox', { name: 'melhoria' })).toHaveFocus();
    await user.keyboard('{ArrowUp}{ArrowUp}');
    expect(screen.getByRole('checkbox', { name: 'ui' })).toHaveFocus();
    await user.keyboard(' ');
    expect(screen.getByRole('checkbox', { name: 'ui' })).toBeChecked();
  });

  it('closes with Escape, giving the focus back, without letting the key reach the page', async () => {
    const onWindowKey = vi.fn();
    window.addEventListener('keydown', onWindowKey);
    renderWithProviders(<Harness />);
    await user.click(trigger());
    await user.keyboard('{Escape}');
    window.removeEventListener('keydown', onWindowKey);
    expect(menu()).not.toBeInTheDocument();
    expect(trigger()).toHaveFocus();
    expect(onWindowKey).not.toHaveBeenCalled();
  });

  it('closes with a click outside or with Tab', async () => {
    renderWithProviders(<Harness />);
    await user.click(trigger());
    await user.click(screen.getByRole('button', { name: 'Fora' }));
    expect(menu()).not.toBeInTheDocument();
    await user.click(trigger());
    await user.tab();
    expect(menu()).not.toBeInTheDocument();
  });

  it('closes when the trigger is clicked again', async () => {
    renderWithProviders(<Harness />);
    await user.click(trigger());
    await user.click(trigger());
    expect(menu()).not.toBeInTheDocument();
  });

  it('disables the labels not selected once the limit is reached', async () => {
    renderWithProviders(<Harness initial={['bug', 'ui']} max={2} />);
    await user.click(trigger());
    expect(screen.getByRole('checkbox', { name: 'melhoria' })).toBeDisabled();
    expect(screen.getByRole('checkbox', { name: 'bug' })).toBeEnabled();
    await user.click(screen.getByRole('checkbox', { name: 'bug' }));
    expect(screen.getByRole('checkbox', { name: 'melhoria' })).toBeEnabled();
  });
});
