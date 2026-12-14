import { screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { renderWithProviders } from '../../test/utils';
import { GitHubReauthorize } from './GitHubReauthorize';

describe('GitHubReauthorize', () => {
  afterEach(() => window.history.replaceState(null, '', '/'));

  it('shows the message and comes back to the current URL after signing in', () => {
    window.history.replaceState(null, '', '/projects/p1/discover?idea=7');
    renderWithProviders(<GitHubReauthorize message="Para listar, reautorize o GitHub." />);
    expect(screen.getByText('Para listar, reautorize o GitHub.')).toBeInTheDocument();
    const href = screen.getByRole('link', { name: 'Reautorize o GitHub' }).getAttribute('href') ?? '';
    expect(href).toContain(`/api/v1/auth/github/login?next=${encodeURIComponent('/projects/p1/discover?idea=7')}`);
  });
});
