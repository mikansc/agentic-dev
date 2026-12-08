import { useState, type ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { MemoryRouter, useLocation } from 'react-router';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { theme } from '../../styles/theme';
import * as legacyTabs from '../layout/RouteTabs';
import {
  RouteTabs,
  TabPanel,
  Tabs,
  tabElementId,
  type RouteTab,
  type TabItem,
} from './tabs';

const TABS: readonly TabItem[] = [
  { id: 'produto', label: 'Produto', content: <p>Conteúdo do produto</p> },
  { id: 'tecnico', label: 'Técnico', content: <p>Conteúdo técnico</p> },
  { id: 'tarefas', label: 'Tarefas', content: <p>Conteúdo das tarefas</p> },
];

const ROUTE_TABS: readonly RouteTab[] = [
  { id: 'a', label: 'A', to: '/a' },
  { id: 'b', label: 'B', to: '/b' },
  { id: 'c', label: 'C', to: '/c' },
];

function cssOf(ui: ReactElement) {
  const sheet = new ServerStyleSheet();
  try {
    renderToString(sheet.collectStyles(<ThemeProvider theme={theme}>{ui}</ThemeProvider>));
    return sheet.getStyleTags();
  } finally {
    sheet.seal();
  }
}

function TabsHarness({ onChange }: { onChange?: (id: string) => void }) {
  return (
    <ThemeProvider theme={theme}>
      <Tabs label="Épico" panelId="epic-panel" tabs={TABS} onChange={onChange} />
    </ThemeProvider>
  );
}

function ControlledTabsHarness() {
  const [active, setActive] = useState('produto');
  return (
    <ThemeProvider theme={theme}>
      <Tabs label="Épico" panelId="epic-panel" tabs={TABS} active={active} onChange={setActive} />
    </ThemeProvider>
  );
}

function RouteTabsHarness() {
  const { pathname } = useLocation();
  const active = pathname.slice(1) || 'a';
  return (
    <>
      <RouteTabs label="Épico" panelId="epic-panel" tabs={ROUTE_TABS} active={active} />
      <TabPanel id="epic-panel" aria-labelledby={tabElementId('epic-panel', active)}>
        {active}
      </TabPanel>
      <output data-testid="location">{pathname}</output>
    </>
  );
}

function renderRouteTabs() {
  return render(
    <MemoryRouter initialEntries={['/a']}>
      <ThemeProvider theme={theme}>
        <RouteTabsHarness />
      </ThemeProvider>
    </MemoryRouter>,
  );
}

describe('tabs', () => {
  it('shares the 2px primary underline between Tabs and RouteTabs', () => {
    const css = cssOf(<Tabs label="Épico" panelId="epic-panel" tabs={TABS} />);
    expect(css).toContain('border-bottom:2px solid transparent');
    expect(css).toContain("[aria-selected='true']");
    expect(css).toContain('border-bottom-color:#6c8cff');
  });

  it('lays out the tab list with a single bottom border', () => {
    const css = cssOf(<Tabs label="Épico" panelId="epic-panel" tabs={TABS} />);
    expect(css).toContain('display:flex');
    expect(css).toContain('gap:4px');
    expect(css).toContain('border-bottom:1px solid #272f3a');
  });

  it('keeps the public layout/RouteTabs contract re-exported from components/ui/tabs', () => {
    expect(legacyTabs.RouteTabs).toBe(RouteTabs);
    expect(legacyTabs.TabPanel).toBe(TabPanel);
    expect(legacyTabs.tabElementId).toBe(tabElementId);
  });

  it('exposes tabs and one labelled panel with roving tabIndex', () => {
    render(<TabsHarness />);

    expect(screen.getByRole('tablist', { name: 'Épico' })).toBeInTheDocument();
    const tabs = screen.getAllByRole('tab');
    expect(tabs).toHaveLength(3);
    expect(screen.getByRole('tab', { name: 'Produto' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Produto' })).toHaveAttribute('tabindex', '0');
    expect(screen.getByRole('tab', { name: 'Técnico' })).toHaveAttribute('tabindex', '-1');

    const panel = screen.getByRole('tabpanel');
    expect(panel).toHaveAttribute('id', 'epic-panel');
    expect(panel).toHaveAttribute('aria-labelledby', tabElementId('epic-panel', 'produto'));
    expect(screen.getByText('Conteúdo do produto')).toBeInTheDocument();
  });

  it('selects a tab on click and reports it through onChange', async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<TabsHarness onChange={onChange} />);

    await user.click(screen.getByRole('tab', { name: 'Técnico' }));

    expect(onChange).toHaveBeenCalledWith('tecnico');
    expect(screen.getByRole('tab', { name: 'Técnico' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Técnico' })).toHaveAttribute('tabindex', '0');
    expect(screen.getByText('Conteúdo técnico')).toBeInTheDocument();
    expect(screen.queryByText('Conteúdo do produto')).not.toBeInTheDocument();
  });

  it('navigates with ArrowRight and ArrowLeft, wrapping around', async () => {
    const user = userEvent.setup();
    render(<TabsHarness />);
    const produto = screen.getByRole('tab', { name: 'Produto' });
    const tecnico = screen.getByRole('tab', { name: 'Técnico' });
    const tarefas = screen.getByRole('tab', { name: 'Tarefas' });

    produto.focus();
    await user.keyboard('{ArrowRight}');
    expect(tecnico).toHaveFocus();
    expect(tecnico).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{ArrowRight}');
    expect(tarefas).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{ArrowRight}');
    expect(produto).toHaveFocus();
    expect(produto).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{ArrowLeft}');
    expect(tarefas).toHaveFocus();
    expect(tarefas).toHaveAttribute('aria-selected', 'true');
  });

  it('jumps to the first and last tabs with Home and End', async () => {
    const user = userEvent.setup();
    render(<TabsHarness />);
    const produto = screen.getByRole('tab', { name: 'Produto' });
    const tarefas = screen.getByRole('tab', { name: 'Tarefas' });

    produto.focus();
    await user.keyboard('{End}');
    expect(tarefas).toHaveFocus();
    expect(tarefas).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{Home}');
    expect(produto).toHaveFocus();
    expect(produto).toHaveAttribute('aria-selected', 'true');
  });

  it('supports controlled selection', async () => {
    const user = userEvent.setup();
    render(<ControlledTabsHarness />);

    await user.click(screen.getByRole('tab', { name: 'Tarefas' }));

    expect(screen.getByRole('tab', { name: 'Tarefas' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText('Conteúdo das tarefas')).toBeInTheDocument();
  });

  it('keeps RouteTabs selection in the URL and roving tabIndex', async () => {
    const user = userEvent.setup();
    renderRouteTabs();

    const a = screen.getByRole('tab', { name: 'A' });
    const b = screen.getByRole('tab', { name: 'B' });
    expect(a).toHaveAttribute('aria-selected', 'true');
    expect(a).toHaveAttribute('tabindex', '0');
    expect(b).toHaveAttribute('tabindex', '-1');
    expect(screen.getByTestId('location')).toHaveTextContent('/a');
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', tabElementId('epic-panel', 'a'));

    await user.click(b);
    expect(screen.getByTestId('location')).toHaveTextContent('/b');
    expect(b).toHaveAttribute('aria-selected', 'true');
    expect(b).toHaveAttribute('tabindex', '0');
    expect(a).toHaveAttribute('tabindex', '-1');
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', tabElementId('epic-panel', 'b'));
  });

  it('navigates RouteTabs with arrows, Home and End', async () => {
    const user = userEvent.setup();
    renderRouteTabs();

    screen.getByRole('tab', { name: 'A' }).focus();
    await user.keyboard('{ArrowRight}');
    expect(screen.getByTestId('location')).toHaveTextContent('/b');
    expect(screen.getByRole('tab', { name: 'B' })).toHaveFocus();
    expect(screen.getByRole('tab', { name: 'B' })).toHaveAttribute('aria-selected', 'true');

    await user.keyboard('{ArrowLeft}');
    expect(screen.getByTestId('location')).toHaveTextContent('/a');
    expect(screen.getByRole('tab', { name: 'A' })).toHaveFocus();

    await user.keyboard('{ArrowLeft}');
    expect(screen.getByTestId('location')).toHaveTextContent('/c');
    expect(screen.getByRole('tab', { name: 'C' })).toHaveFocus();

    await user.keyboard('{Home}');
    expect(screen.getByTestId('location')).toHaveTextContent('/a');
    expect(screen.getByRole('tab', { name: 'A' })).toHaveFocus();

    await user.keyboard('{End}');
    expect(screen.getByTestId('location')).toHaveTextContent('/c');
    expect(screen.getByRole('tab', { name: 'C' })).toHaveFocus();
  });
});
