import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { makeCard } from '../../test/factories';
import { renderWithProviders } from '../../test/utils';
import { CardRefs } from './CardRefs';

describe('CardRefs (feature 029)', () => {
  it('lists the requirements and links the decisions to the Técnico tab', () => {
    renderWithProviders(<CardRefs card={makeCard({ requirement_refs: ['RF-03', 'US-01'], decision_keys: ['D2'] })} />, {
      route: '/',
    });
    expect(screen.getByText('RF-03')).toBeInTheDocument();
    expect(screen.getByText('US-01')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'D2' })).toHaveAttribute('href', '/projects/p1/epics/e1/tecnico#D2');
  });

  it('works outside a router and renders nothing without refs', () => {
    const { container, rerender } = renderWithProviders(<CardRefs card={makeCard({ decision_keys: ['D1'] })} />);
    expect(screen.getByRole('link', { name: 'D1' })).toHaveAttribute('href', '/projects/p1/epics/e1/tecnico#D1');
    rerender(<CardRefs card={makeCard()} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe('CardRefs removed decisions (AD-510)', () => {
  it('keeps a removed decision as history with the removida seal and no link', () => {
    renderWithProviders(
      <CardRefs card={makeCard({ decision_keys: ['D1', 'D7'] })} removedDecisionKeys={['D7']} />,
      { route: '/' },
    );

    expect(screen.getByRole('link', { name: 'D1' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'D7' })).not.toBeInTheDocument();
    const group = screen.getByRole('group', { name: 'Rastreabilidade' });
    expect(group).toHaveTextContent('D7 removida');
    expect(group).not.toHaveTextContent('D1 removida');
  });
});
