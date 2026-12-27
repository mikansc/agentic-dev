import { screen } from '@testing-library/react';
import { Route, Routes } from 'react-router';
import { api } from '../../services/api';
import { renderWithProviders } from '../../test/utils';
import { makeMe } from '../../test/factories';
import { unauthorized } from '../../test/errors';
import { RequireAuth } from './RequireAuth';

function renderGuarded(route: string) {
  return renderWithProviders(
    <Routes>
      <Route path="/login" element={<p>login</p>} />
      <Route
        path="*"
        element={
          <RequireAuth>
            <p>app</p>
          </RequireAuth>
        }
      />
    </Routes>,
    { route },
  );
}

describe('RequireAuth', () => {
  afterEach(() => vi.restoreAllMocks());

  it('renders the app for a signed-in user', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    renderGuarded('/projects/p1/board');
    expect(await screen.findByText('app')).toBeInTheDocument();
  });

  it('sends anonymous visitors to /login, remembering the page', async () => {
    vi.spyOn(api, 'getMe').mockRejectedValue(unauthorized());
    renderGuarded('/projects/p1/board?card=DE-1');
    expect(await screen.findByText('login')).toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/login');
  });

  it('renders nothing while checking', () => {
    vi.spyOn(api, 'getMe').mockReturnValue(new Promise(() => {}));
    renderGuarded('/');
    expect(screen.queryByText('app')).not.toBeInTheDocument();
    expect(screen.queryByText('login')).not.toBeInTheDocument();
  });

  it('keeps the app on other failures', async () => {
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('network down'));
    renderGuarded('/');
    expect(await screen.findByText('app')).toBeInTheDocument();
  });
});
