import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithProviders } from '../../test/utils';
import { Tooltip } from './tooltip';

describe('Tooltip', () => {
  it('opens on hover and closes on leave', async () => {
    renderWithProviders(<Tooltip content="Dica"><span>alvo</span></Tooltip>, { route: '/' });
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    await userEvent.hover(screen.getByText('alvo'));
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Dica');
    await userEvent.unhover(screen.getByText('alvo'));
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
  });

  it('opens on keyboard focus and closes with Escape', async () => {
    renderWithProviders(<Tooltip content="Dica"><span>alvo</span></Tooltip>, { route: '/' });
    await userEvent.tab();
    expect(await screen.findByRole('tooltip')).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
  });

  it('renders only the children when there is no content', () => {
    renderWithProviders(<Tooltip content={null}><span>alvo</span></Tooltip>, { route: '/' });
    expect(screen.getByText('alvo')).toBeInTheDocument();
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
  });
});
