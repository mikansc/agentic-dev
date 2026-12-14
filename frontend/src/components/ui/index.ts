/**
 * Barrel público dos primitivos do Design System.
 *
 * Agrupa os 16 módulos por responsabilidade e expõe os 19 grupos de
 * primitivos consumidos pela aplicação: layout, tipografia, botões, links,
 * formulários, modais, avisos, selos, abas, menus, tabelas, estados vazios e
 * de carregamento, listas de descrição, blocos de código, avatares, barras de
 * progresso, listas, disclosures e clipboard. Os caminhos legados (`styles/ui`,
 * `components/layout/Modal`, `components/layout/RouteTabs` e
 * `components/common/ConfirmDialog`) reexportam este barrel sem alterar as
 * assinaturas públicas.
 */
export * from './layout';
export * from './list';
export * from './typography';
export * from './button';
export * from './form';
export * from './segmented';
export * from './tabs';
export * from './dropdown';
export * from './select-menu';
export * from './modal';
export * from './badge';
export * from './notice';
export * from './toast';
export * from './table';
export * from './data-display';
export * from './tooltip';
