import { createContext, useContext, useState, type ReactElement, type ReactNode } from 'react';
import { createMemoryRouter, Outlet, RouterProvider } from 'react-router';
import { ToastProvider } from '../components/ui';
import { LocationProbe } from './location';

export type RouteEntry = string | { pathname: string; state?: unknown };

interface HarnessOptions {
  /** Renders the content as the element of a route with this pattern; other URLs render nothing. */
  path?: string;
  /** Mounts the ToastProvider inside the router (its toast action is a router link), as the AppShell does. */
  toasts?: boolean;
  /** Mounts a LocationProbe next to the content. */
  probe?: boolean;
}

/** The content travels by context, so `rerender` and `renderHook` update it without recreating the router. */
const ContentContext = createContext<ReactNode>(null);

function Content() {
  return useContext(ContentContext);
}

function Root({ toasts, probe }: Pick<HarnessOptions, 'toasts' | 'probe'>) {
  const outlet = (
    <>
      <Outlet />
      {probe ? <LocationProbe /> : null}
    </>
  );
  return toasts ? <ToastProvider>{outlet}</ToastProvider> : outlet;
}

/** Mounts `children` under a data router (`createMemoryRouter`), which is what `useBlocker` requires. */
export function RouterHarness({ children, route = '/', path, toasts, probe }: HarnessOptions & { children?: ReactNode; route?: RouteEntry }) {
  const [router] = useState(() =>
    createMemoryRouter(
      [
        {
          element: <Root toasts={toasts} probe={probe} />,
          children: path
            ? [
                { path, element: <Content /> },
                { path: '*', element: null },
              ]
            : [{ path: '*', element: <Content /> }],
        },
      ],
      { initialEntries: [route] },
    ),
  );
  return (
    <ContentContext.Provider value={children}>
      <RouterProvider router={router} />
    </ContentContext.Provider>
  );
}

/** Wraps `ui` in a data router starting at `route`. */
export function inRouter(ui: ReactElement, route: RouteEntry = '/', options: HarnessOptions = {}) {
  return (
    <RouterHarness route={route} {...options}>
      {ui}
    </RouterHarness>
  );
}

/** A `wrapper` for `render`/`renderHook` that keeps one router across rerenders. */
export function createRouterWrapper(route: RouteEntry = '/', options: HarnessOptions = {}) {
  return function RouterWrapper({ children }: { children?: ReactNode }) {
    return (
      <RouterHarness route={route} {...options}>
        {children}
      </RouterHarness>
    );
  };
}
