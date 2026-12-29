import { screen } from '@testing-library/react';
import { renderWithProviders, setupUser } from '../../test/utils';
import { Tooltip } from './tooltip';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

describe('Tooltip', () => {
  it('opens on hover and closes on leave', async () => {
    renderWithProviders(<Tooltip content="Dica"><span>alvo</span></Tooltip>, { route: '/' });
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    await user.hover(screen.getByText('alvo'));
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Dica');
    await user.unhover(screen.getByText('alvo'));
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
  });

  it('opens on keyboard focus and closes with Escape', async () => {
    renderWithProviders(<Tooltip content="Dica"><span>alvo</span></Tooltip>, { route: '/' });
    await user.tab();
    expect(await screen.findByRole('tooltip')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
  });

  it('stays out of the tab order and still opens on hover when not focusable', async () => {
    renderWithProviders(<Tooltip content="Dica" focusable={false}><span>alvo</span></Tooltip>, { route: '/' });
    await user.tab();
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    await user.hover(screen.getByText('alvo'));
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Dica');
  });

  it('renders only the children when there is no content', () => {
    renderWithProviders(<Tooltip content={null}><span>alvo</span></Tooltip>, { route: '/' });
    expect(screen.getByText('alvo')).toBeInTheDocument();
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
  });
});
