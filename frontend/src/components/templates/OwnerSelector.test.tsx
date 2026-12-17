import { useState } from 'react';
import { screen } from '@testing-library/react';
import type { GitHubOwnerList } from '../../types/api';
import { makeGitHubOwnerList } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { OwnerSelector } from './OwnerSelector';

function Harness({ owners }: { owners: GitHubOwnerList }) {
  const [value, setValue] = useState<string | null>(null);
  return <OwnerSelector owners={owners} value={value} onChange={setValue} />;
}

function renderSelector(owners: GitHubOwnerList = makeGitHubOwnerList()) {
  return renderWithProviders(<Harness owners={owners} />, { route: '/templates' });
}

describe('OwnerSelector', () => {
  it('exposes a labelled radiogroup with one tab stop', () => {
    renderSelector();

    expect(screen.getByRole('radiogroup', { name: 'Dono do repositório' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /@alice/i })).toHaveAttribute('tabindex', '0');
    expect(screen.getByRole('radio', { name: /@acme/i })).toHaveAttribute('tabindex', '-1');
  });

  it('moves the selection with ArrowDown/ArrowUp and wraps around', async () => {
    const user = setupUser();
    renderSelector();
    const personal = screen.getByRole('radio', { name: /@alice/i });
    const acme = screen.getByRole('radio', { name: /@acme/i });

    personal.focus();
    await user.keyboard('{ArrowDown}');
    expect(acme).toHaveFocus();
    expect(acme).toHaveAttribute('aria-checked', 'true');
    expect(acme).toHaveAttribute('tabindex', '0');
    expect(personal).toHaveAttribute('tabindex', '-1');

    await user.keyboard('{ArrowDown}');
    expect(personal).toHaveFocus();
    expect(personal).toHaveAttribute('aria-checked', 'true');

    await user.keyboard('{ArrowUp}');
    expect(acme).toHaveFocus();
    expect(acme).toHaveAttribute('aria-checked', 'true');
  });

  it('jumps to the first and last enabled owners with Home and End', async () => {
    const user = setupUser();
    renderSelector();
    const personal = screen.getByRole('radio', { name: /@alice/i });
    const acme = screen.getByRole('radio', { name: /@acme/i });

    personal.focus();
    await user.keyboard('{End}');
    expect(acme).toHaveFocus();
    expect(acme).toHaveAttribute('aria-checked', 'true');

    await user.keyboard('{Home}');
    expect(personal).toHaveFocus();
    expect(personal).toHaveAttribute('aria-checked', 'true');
  });

  it('skips organizations without creation permission', async () => {
    const user = setupUser();
    renderSelector(
      makeGitHubOwnerList({
        organizations: [
          { login: 'blocked', avatar_url: null, repository_selection: 'selected', can_create_repositories: false },
          { login: 'acme', avatar_url: null, repository_selection: 'all', can_create_repositories: true },
        ],
      }),
    );
    const personal = screen.getByRole('radio', { name: /@alice/i });
    const blocked = screen.getByRole('radio', { name: /@blocked/i });
    const acme = screen.getByRole('radio', { name: /@acme/i });

    expect(blocked).toBeDisabled();
    personal.focus();
    await user.keyboard('{ArrowDown}');
    expect(acme).toHaveFocus();
    expect(acme).toHaveAttribute('aria-checked', 'true');
  });

  it('still selects an owner on click', async () => {
    const user = setupUser();
    renderSelector();

    await user.click(screen.getByRole('radio', { name: /@acme/i }));

    expect(screen.getByRole('radio', { name: /@acme/i })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('radio', { name: /@alice/i })).toHaveAttribute('aria-checked', 'false');
  });
});
