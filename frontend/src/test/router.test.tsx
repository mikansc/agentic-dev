import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, useBlocker, useNavigate } from 'react-router';
import { describe, expect, it } from 'vitest';
import { createRouterWrapper, inRouter } from './router';
import { setupUser } from './utils';

function Guarded() {
  const navigate = useNavigate();
  const blocker = useBlocker(true);
  return (
    <>
      <button type="button" onClick={() => void navigate('/other')}>
        go
      </button>
      <output data-testid="blocker">{blocker.state}</output>
    </>
  );
}

describe('router test helpers', () => {
  it('inRouter runs under a data router: useBlocker blocks a navigation', async () => {
    const user = setupUser();
    render(inRouter(<Guarded />, '/', { probe: true }));
    await user.click(screen.getByRole('button', { name: 'go' }));
    await waitFor(() => expect(screen.getByTestId('blocker').textContent).toBe('blocked'));
    expect(screen.getByTestId('location').textContent).toBe('/');
  });

  it('negative check: a MemoryRouter is not a data router, so useBlocker throws', () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {});
    expect(() =>
      render(
        <MemoryRouter>
          <Guarded />
        </MemoryRouter>,
      ),
    ).toThrow(/data router/i);
    quiet.mockRestore();
  });

  it('rerender updates the content without recreating the router', () => {
    const wrapper = createRouterWrapper('/a', { probe: true });
    const { rerender } = render(<p>one</p>, { wrapper });
    expect(screen.getByText('one')).toBeInTheDocument();
    rerender(<p>two</p>);
    expect(screen.getByText('two')).toBeInTheDocument();
    expect(screen.getByTestId('location').textContent).toBe('/a');
  });
});
