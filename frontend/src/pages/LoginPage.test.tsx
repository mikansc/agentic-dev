import { screen } from '@testing-library/react';
import { Route, Routes } from 'react-router';
import { api } from '../services/api';
import { unauthorized } from '../test/errors';
import { makeMe } from '../test/factories';
import { renderWithProviders } from '../test/utils';
import { LOGIN_ERRORS, LoginPage } from './LoginPage';

function renderLogin(route: string) {
  return renderWithProviders(
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="*" element={<p>app</p>} />
    </Routes>,
    { route },
  );
}

describe('LoginPage', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getMe').mockRejectedValue(unauthorized());
  });
  afterEach(() => vi.restoreAllMocks());

  it('sends the browser to GitHub and back to the page asked for', async () => {
    renderLogin('/login?next=%2Fprojects%2Fp1%2Fboard');
    const link = await screen.findByRole('link', { name: /Entrar com GitHub/ });
    expect(screen.getByRole('heading', { level: 1, name: /Agentic Dev/ })).toBeInTheDocument();
    expect(link.getAttribute('href')).toMatch(/\/api\/v1\/auth\/github\/login\?next=%2Fprojects%2Fp1%2Fboard$/);
  });

  it.each(['//evil.example', 'https://evil.example'])('ignores an unsafe next (%s)', async (next) => {
    renderLogin(`/login?next=${encodeURIComponent(next)}`);
    const link = await screen.findByRole('link', { name: /Entrar com GitHub/ });
    expect(link.getAttribute('href')).toMatch(/next=%2F$/);
  });

  it.each(Object.entries(LOGIN_ERRORS))('explains the %s refusal', async (code, message) => {
    renderLogin(`/login?error=${code}`);
    expect(await screen.findByRole('alert')).toHaveTextContent(message);
  });

  it('shows no error without one', async () => {
    renderLogin('/login');
    await screen.findByRole('link', { name: /Entrar com GitHub/ });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('goes straight to the app when already signed in', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    renderLogin('/login?next=%2Fprojects%2Fp1%2Fboard');
    expect(await screen.findByText('app')).toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/board');
  });
});
