import { useState } from 'react';
import { screen, within } from '@testing-library/react';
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

  it('keeps only the radios focusable inside the radiogroup and links hints via aria-describedby', () => {
    renderSelector(
      makeGitHubOwnerList({
        organizations: [
          { login: 'blocked', avatar_url: null, repository_selection: 'selected', can_create_repositories: false },
          { login: 'unknown', avatar_url: null, repository_selection: null, can_create_repositories: null },
          { login: 'acme', avatar_url: null, repository_selection: 'all', can_create_repositories: true },
        ],
      }),
    );
    const group = screen.getByRole('radiogroup', { name: 'Dono do repositório' });
    const radios = within(group).getAllByRole('radio');
    const focusables = group.querySelectorAll('a[href], button, input, select, textarea, [tabindex]');

    expect(radios).toHaveLength(4);
    expect(Array.from(focusables)).toEqual(radios);
    expect(within(group).queryByRole('link')).not.toBeInTheDocument();
    expect(within(group).queryByText(/configurar token pessoal/i)).not.toBeInTheDocument();
    expect(within(group).queryByText(/o app está instalado/i)).not.toBeInTheDocument();
    expect(within(group).queryByText(/o github não informou/i)).not.toBeInTheDocument();

    const tokenLink = screen.getByRole('link', { name: /configurar token pessoal/i });
    expect(group).not.toContainElement(tokenLink);

    const blocked = screen.getByRole('radio', { name: /@blocked/i });
    const blockedHint = document.getElementById(blocked.getAttribute('aria-describedby') ?? '');
    expect(blockedHint).toHaveTextContent(/sem permissão para criar repositórios/i);

    const unknown = screen.getByRole('radio', { name: /@unknown/i });
    const unknownHint = document.getElementById(unknown.getAttribute('aria-describedby') ?? '');
    expect(unknownHint).toHaveTextContent(/não informou as permissões/i);

    expect(screen.getByRole('radio', { name: /@acme/i })).not.toHaveAttribute('aria-describedby');
  });

  it('keeps the empty-organizations message outside the radiogroup', () => {
    renderSelector(makeGitHubOwnerList({ organizations: [] }));
    const group = screen.getByRole('radiogroup', { name: 'Dono do repositório' });

    expect(within(group).queryByText(/nenhuma organização/i)).not.toBeInTheDocument();
    expect(screen.getByText(/nenhuma organização com o app instalado/i)).toBeInTheDocument();
  });

  it('still selects an owner on click', async () => {
    const user = setupUser();
    renderSelector();

    await user.click(screen.getByRole('radio', { name: /@acme/i }));

    expect(screen.getByRole('radio', { name: /@acme/i })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('radio', { name: /@alice/i })).toHaveAttribute('aria-checked', 'false');
  });
});
