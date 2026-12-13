import * as legacyUi from '../../styles/ui';
import { ConfirmDialog as LegacyConfirmDialog } from '../common/ConfirmDialog';
import { Modal as LegacyModal } from '../layout/Modal';
import { RouteTabs as LegacyRouteTabs } from '../layout/RouteTabs';
import * as badge from './badge';
import * as button from './button';
import * as dataDisplay from './data-display';
import * as dropdown from './dropdown';
import * as form from './form';
import * as ui from './index';
import * as layout from './layout';
import * as list from './list';
import * as modal from './modal';
import * as notice from './notice';
import * as segmented from './segmented';
import * as table from './table';
import * as tabs from './tabs';
import * as typography from './typography';

const MODULES = {
  layout,
  list,
  typography,
  button,
  form,
  segmented,
  tabs,
  dropdown,
  modal,
  badge,
  notice,
  table,
  'data-display': dataDisplay,
} as const;

const GROUPS: Record<string, readonly string[]> = {
  Layout: ['Stack', 'Row', 'Panel', 'PageHeader', 'SectionHeader', 'PageTitle', 'InsetCard'],
  Tipografia: ['Text', 'Muted', 'InlineCode', 'ErrorText'],
  Botões: ['Button', 'ButtonLink', 'buttonStyles', 'DragHandle', 'ResetButton'],
  Links: ['SmartLink', 'IconLink'],
  Formulários: [
    'Input',
    'TextArea',
    'Select',
    'SearchInput',
    'Label',
    'Fieldset',
    'FormGrid',
    'CheckboxField',
    'SwitchField',
    'ChoiceCard',
    'SegmentedControl',
  ],
  Modais: ['Modal', 'ConfirmDialog', 'TypedConfirmDialog', 'TYPED_CONFIRM_BLOCKED_MESSAGE'],
  Avisos: ['Notice'],
  Selos: ['StatusDotBadge', 'Badge'],
  Abas: ['TabList', 'TabPanel', 'Tabs', 'RouteTabs', 'tabStyles', 'tabElementId'],
  Menus: ['Popover', 'DropdownMenu', 'DropdownItem', 'DropdownSeparator', 'usePopoverDismiss'],
  Tabelas: ['TableContainer', 'Table', 'Th', 'Td', 'SortableTh', 'PaginationBar'],
  'Estados vazios e de carregamento': ['EmptyState', 'LoadingState'],
  'Listas de descrição': ['DescriptionList'],
  'Blocos de código': ['CodeBlock'],
  Avatares: ['Avatar'],
  'Barras de progresso': ['ProgressBar'],
  Listas: ['PlainList', 'BulletList'],
  Disclosures: ['Disclosure'],
  Clipboard: ['CopyButton', 'CopyableCode', 'COPY_FEEDBACK_MS', 'COPY_ERROR_MESSAGE'],
};

describe('components/ui barrel', () => {
  it('reexports all 13 modules without changing identity', () => {
    const barrel = ui as Record<string, unknown>;

    expect(Object.keys(MODULES)).toHaveLength(13);
    for (const [moduleName, moduleExports] of Object.entries(MODULES)) {
      for (const [name, value] of Object.entries(moduleExports)) {
        expect(barrel[name], `${moduleName}.${name}`).toBe(value);
      }
    }
  });

  it.each(Object.entries(GROUPS))('exposes the %s primitives group', (_, symbols) => {
    for (const symbol of symbols) {
      expect(Object.prototype.hasOwnProperty.call(ui, symbol), symbol).toBe(true);
    }
  });

  it('covers the 19 primitive groups', () => {
    expect(Object.keys(GROUPS)).toHaveLength(19);
  });

  it('keeps the four legacy barrels pointing to the single implementation', () => {
    expect(legacyUi.Table).toBe(ui.Table);
    expect(legacyUi.PaginationBar).toBe(ui.PaginationBar);
    expect(legacyUi.EmptyState).toBe(ui.EmptyState);
    expect(LegacyModal).toBe(ui.Modal);
    expect(LegacyRouteTabs).toBe(ui.RouteTabs);
    expect(LegacyConfirmDialog).toBe(ui.ConfirmDialog);
  });
});
