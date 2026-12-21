import * as badge from './badge';
import * as button from './button';
import * as dataDisplay from './data-display';
import * as dropdown from './dropdown';
import * as form from './form';
import * as ui from './index';
import * as layout from './layout';
import * as list from './list';
import * as listbox from './listbox';
import * as markdown from './markdown';
import * as modal from './modal';
import * as notice from './notice';
import * as radioGroup from './radio-group';
import * as segmented from './segmented';
import * as selectMenu from './select-menu';
import * as table from './table';
import * as tabs from './tabs';
import * as toast from './toast';
import * as tooltip from './tooltip';
import * as typography from './typography';

const MODULES = {
  layout,
  list,
  typography,
  markdown,
  button,
  form,
  'radio-group': radioGroup,
  segmented,
  tabs,
  dropdown,
  'select-menu': selectMenu,
  listbox,
  modal,
  badge,
  notice,
  toast,
  table,
  'data-display': dataDisplay,
  tooltip,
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
    'RadioGroup',
    'SegmentedControl',
  ],
  Modais: [
    'Modal',
    'ConfirmDialog',
    'TypedConfirmDialog',
    'TYPED_CONFIRM_BLOCKED_MESSAGE',
    'Backdrop',
    'Dialog',
  ],
  Avisos: ['Notice'],
  Selos: ['StatusDotBadge', 'Badge'],
  Abas: ['TabList', 'TabPanel', 'Tabs', 'RouteTabs', 'tabStyles', 'tabElementId'],
  Menus: [
    'Popover',
    'DropdownMenu',
    'DropdownItem',
    'DropdownSeparator',
    'usePopoverDismiss',
    'SelectMenu',
    'MenuAnchor',
    'MenuTrigger',
    'ListboxOption',
    'Listbox',
  ],
  Tabelas: ['TableContainer', 'Table', 'Th', 'Td', 'SortableTh', 'PaginationBar'],
  'Estados vazios e de carregamento': ['EmptyState', 'LoadingState'],
  'Listas de descrição': ['DescriptionList'],
  'Blocos de código': ['CodeBlock'],
  Avatares: ['Avatar'],
  'Barras de progresso': ['ProgressBar'],
  Listas: ['PlainList', 'CardGrid', 'BulletList'],
  Disclosures: ['Disclosure'],
  Clipboard: ['CopyButton', 'CopyableCode', 'COPY_FEEDBACK_MS', 'COPY_ERROR_MESSAGE'],
  Toasts: ['Toast', 'ToastProvider', 'useToast'],
  Markdown: ['Markdown'],
};

describe('components/ui barrel', () => {
  it('reexports all 19 modules without changing identity', () => {
    const barrel = ui as Record<string, unknown>;

    expect(Object.keys(MODULES)).toHaveLength(19);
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

  it('covers the 21 primitive groups', () => {
    expect(Object.keys(GROUPS)).toHaveLength(21);
  });
});
