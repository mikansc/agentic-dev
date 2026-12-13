import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import userEvent, { type Options } from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { ThemeProvider } from 'styled-components';
import { ToastProvider } from '../components/common/Toast';
import { ProjectContext } from '../components/layout/ProjectContext';
import { theme } from '../styles/theme';
import type { Project, TaskCard } from '../types/api';
import { makeProject } from './factories';
import { LocationProbe } from './location';

/**
 * `userEvent.setup` with the inter-event delay removed: the default delay schedules a `setTimeout` per
 * event, which turns typing and clicking into real wall-clock time. Tests that depend on component
 * timers pass `advanceTimers` (e.g. `vi.advanceTimersByTime`) alongside fake timers.
 */
export function setupUser(options: Options = {}) {
  return userEvent.setup({ delay: null, ...options });
}

interface RenderOptions {
  client?: QueryClient;
  /** Wraps the tree in a MemoryRouter starting at this URL or location entry. */
  route?: string | { pathname: string; state?: unknown };
  /** Renders `ui` as the element of a route with this pattern (needs `route`). */
  path?: string;
}

export function renderWithProviders(ui: ReactElement, options: QueryClient | RenderOptions = {}) {
  const opts = options instanceof QueryClient ? { client: options } : options;
  const client = opts.client ?? new QueryClient({ defaultOptions: { queries: { retry: false } } });
  let tree = ui;
  if (opts.path) {
    tree = (
      <Routes>
        <Route path={opts.path} element={ui} />
        <Route path="*" element={null} />
      </Routes>
    );
  }
  if (opts.route) {
    tree = (
      <MemoryRouter initialEntries={[opts.route]}>
        {tree}
        <LocationProbe />
      </MemoryRouter>
    );
  }
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <ThemeProvider theme={theme}>
          <ToastProvider>{tree}</ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    ),
  };
}

/** Provides the project layout context that pages read. */
export function withProject(ui: ReactElement, project: Project = makeProject(), openCard: (card: TaskCard) => void = () => {}) {
  return <ProjectContext.Provider value={{ project, connected: true, openCard }}>{ui}</ProjectContext.Provider>;
}

// Compatibility: tests may keep importing factories, LocationProbe and unauthorized from here.
export * from './factories';
export * from './location';
export * from './errors';
