import { useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router';
import styled, { css } from 'styled-components';

/**
 * Estilos compartilhados por abas locais (`Tabs`, `<button>`) e por abas
 * ligadas à URL (`RouteTabs`, `<Link>`).
 *
 * A aba selecionada usa o sublinhado de `2px solid primary`, exatamente como
 * nas abas de navegação já existentes. A margem negativa de `-1px` sobrepõe o
 * sublinhado da lista sem deslocar o layout.
 */
export const tabStyles = css`
  display: inline-flex;
  align-items: center;
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(3)}`};
  margin-bottom: ${({ theme }) => theme.space(-0.25)};
  border: none;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: ${({ theme }) => theme.colors.textMuted};
  font: inherit;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
  &:hover { color: ${({ theme }) => theme.colors.text}; }
  &[aria-selected='true'] {
    border-bottom-color: ${({ theme }) => theme.colors.primary};
    color: ${({ theme }) => theme.colors.text};
  }
`;

/** Lista horizontal de abas com o divisor inferior do Design System. */
export const TabList = styled.div`
  display: flex;
  gap: ${({ theme }) => theme.space(1)};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
`;

const TabButton = styled.button`${tabStyles}`;

const RouteTabLink = styled(Link)`${tabStyles}`;

/** Painel de conteúdo controlado pela aba selecionada. */
export const TabPanel = styled.div.attrs({ role: 'tabpanel' })`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(4)};
`;

/** Id estável do elemento de aba, usado por `aria-controls` e `aria-labelledby`. */
export const tabElementId = (panelId: string, tabId: string) => `${panelId}-tab-${tabId}`;

/**
 * Calcula o próximo índice a partir das teclas de navegação WAI-ARIA.
 *
 * `ArrowRight` e `ArrowLeft` são circulares; `Home` e `End` vão para as pontas.
 * Teclas não tratadas devolvem `null`.
 */
function nextTabIndex(key: string, index: number, count: number): number | null {
  if (count === 0) return null;
  switch (key) {
    case 'ArrowRight':
      return (index + 1 + count) % count;
    case 'ArrowLeft':
      return (index - 1 + count) % count;
    case 'Home':
      return 0;
    case 'End':
      return count - 1;
    default:
      return null;
  }
}

/** Uma aba de `Tabs`, com o conteúdo exibido quando ela está selecionada. */
export interface TabItem {
  /** Id estável da aba dentro do grupo. */
  id: string;
  /** Conteúdo visível na lista de abas. */
  label: ReactNode;
  /** Conteúdo do painel correspondente. */
  content: ReactNode;
}

/** Props de `Tabs`. */
export interface TabsProps {
  /** Nome acessível do grupo de abas (`aria-label`). */
  label: string;
  /** Id do painel compartilhado; as abas recebem `tabElementId(panelId, id)`. */
  panelId: string;
  /** Abas na ordem exibida e navegada pelas setas. */
  tabs: readonly TabItem[];
  /** Aba inicial no modo não controlado. Padrão: a primeira. */
  defaultActive?: string;
  /**
   * Aba selecionada no modo controlado. Quando informada, o componente não
   * guarda estado: a seleção só muda quando o chamador atualizar este valor.
   */
  active?: string;
  /** Recebe o id da aba escolhida por clique, `ArrowLeft`/`ArrowRight`, `Home` ou `End`. */
  onChange?: (id: string) => void;
}

/**
 * Abas locais cuja seleção vive no estado do componente.
 *
 * Cada aba é um `<button type="button">` com `role="tab"`. O grupo aplica
 * roving `tabIndex` (somente a aba selecionada entra na ordem de tabulação) e
 * navegação automática: as setas movem o foco e selecionam a aba. `Home` e
 * `End` vão para a primeira e a última aba, respectivamente.
 *
 * `Tabs` também aceita modo controlado opcional via `active` + `onChange`;
 * sem `active`, a seleção é conservada internamente a partir de
 * `defaultActive`.
 */
export function Tabs({ label, panelId, tabs, defaultActive, active, onChange }: TabsProps) {
  const refs = useRef<Array<HTMLButtonElement | null>>([]);
  const [internalActive, setInternalActive] = useState(defaultActive ?? tabs[0]?.id ?? '');
  const selectedId = active ?? internalActive;
  const foundIndex = tabs.findIndex((tab) => tab.id === selectedId);
  const selectedIndex = foundIndex === -1 ? 0 : foundIndex;
  const selected = tabs[selectedIndex];

  function select(index: number) {
    const tab = tabs[index];
    if (!tab) return;
    if (active === undefined) setInternalActive(tab.id);
    onChange?.(tab.id);
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const next = nextTabIndex(event.key, selectedIndex, tabs.length);
    if (next === null) return;
    event.preventDefault();
    refs.current[next]?.focus();
    select(next);
  }

  if (!selected) return null;

  return (
    <>
      <TabList role="tablist" aria-label={label} onKeyDown={onKeyDown}>
        {tabs.map((tab, index) => (
          <TabButton
            key={tab.id}
            ref={(element) => {
              refs.current[index] = element;
            }}
            type="button"
            id={tabElementId(panelId, tab.id)}
            role="tab"
            aria-selected={index === selectedIndex}
            aria-controls={panelId}
            tabIndex={index === selectedIndex ? 0 : -1}
            onClick={() => select(index)}
          >
            {tab.label}
          </TabButton>
        ))}
      </TabList>
      <TabPanel id={panelId} aria-labelledby={tabElementId(panelId, selected.id)}>
        {selected.content}
      </TabPanel>
    </>
  );
}

/** Uma aba de `RouteTabs`: o destino da navegação e o id que a identifica na URL. */
export interface RouteTab {
  /** Id estável da aba, comparado com a prop `active`. */
  id: string;
  /** Conteúdo visível na lista de abas. */
  label: string;
  /** Rota interna para a qual a aba navega ao ser escolhida. */
  to: string;
}

/** Props de `RouteTabs`. */
export interface RouteTabsProps {
  /** Nome acessível do grupo de abas (`aria-label`). */
  label: string;
  /** Id do painel externo, associado por `aria-controls` e `aria-labelledby`. */
  panelId: string;
  /** Abas na ordem exibida e navegada pelas setas. */
  tabs: readonly RouteTab[];
  /** Id da aba correspondente à rota atual. */
  active: string;
}

/**
 * Abas WAI-ARIA cuja seleção vive na URL: cada aba é um `<Link>` para o
 * próprio endereço.
 *
 * Compartilha `tabStyles`, `TabList`, `TabPanel` e `tabElementId` com `Tabs`,
 * inclusive o roving `tabIndex` e a navegação circular por
 * `ArrowLeft`/`ArrowRight` e `Home`/`End`. O painel é renderizado pelo
 * chamador, já que cada rota pode ter seu próprio conteúdo.
 */
export function RouteTabs({ label, panelId, tabs, active }: RouteTabsProps) {
  const navigate = useNavigate();
  const refs = useRef<Array<HTMLAnchorElement | null>>([]);
  const activeIndex = tabs.findIndex((tab) => tab.id === active);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const next = nextTabIndex(event.key, activeIndex, tabs.length);
    if (next === null) return;
    event.preventDefault();
    const tab = tabs[next];
    if (!tab) return;
    void navigate(tab.to);
    refs.current[next]?.focus();
  }

  return (
    <TabList role="tablist" aria-label={label} onKeyDown={onKeyDown}>
      {tabs.map((tab, index) => {
        const isSelected = tab.id === active;
        return (
          <RouteTabLink
            key={tab.id}
            ref={(element) => {
              refs.current[index] = element;
            }}
            to={tab.to}
            id={tabElementId(panelId, tab.id)}
            role="tab"
            aria-selected={isSelected}
            aria-controls={panelId}
            tabIndex={isSelected ? 0 : -1}
          >
            {tab.label}
          </RouteTabLink>
        );
      })}
    </TabList>
  );
}
