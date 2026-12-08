/**
 * Barrel retrocompatível das abas de navegação por URL.
 *
 * A implementação única vive em `components/ui/tabs.tsx`; este módulo existe
 * apenas para manter os imports de `components/layout/RouteTabs` funcionando.
 */
export { RouteTabs, TabPanel, tabElementId, type RouteTab, type RouteTabsProps } from '../ui/tabs';
