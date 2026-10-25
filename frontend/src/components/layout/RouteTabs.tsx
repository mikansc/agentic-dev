import { useRef, type KeyboardEvent } from 'react';
import { Link, useNavigate } from 'react-router';
import styled from 'styled-components';

const List = styled.div`
  display: flex;
  gap: 4px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
`;

const Tab = styled(Link)`
  display: inline-flex;
  align-items: center;
  padding: 8px 12px;
  margin-bottom: -1px;
  border-bottom: 2px solid transparent;
  color: ${({ theme }) => theme.colors.textMuted};
  text-decoration: none;
  white-space: nowrap;
  &:hover { color: ${({ theme }) => theme.colors.text}; }
  &[aria-selected='true'] {
    border-bottom-color: ${({ theme }) => theme.colors.primary};
    color: ${({ theme }) => theme.colors.text};
  }
`;

export const TabPanel = styled.div.attrs({ role: 'tabpanel' })`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(4)};
`;

export interface RouteTab {
  id: string;
  label: string;
  to: string;
}

interface Props {
  label: string;
  panelId: string;
  tabs: RouteTab[];
  active: string;
}

export const tabElementId = (panelId: string, tabId: string) => `${panelId}-tab-${tabId}`;

/** WAI-ARIA tabs whose selection lives in the URL: each tab is a link to its own address. */
export function RouteTabs({ label, panelId, tabs, active }: Props) {
  const navigate = useNavigate();
  const refs = useRef<(HTMLAnchorElement | null)[]>([]);

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault();
    const index = tabs.findIndex((t) => t.id === active);
    const next = (index + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    void navigate(tabs[next]!.to);
    refs.current[next]?.focus();
  };

  return (
    <List role="tablist" aria-label={label} onKeyDown={onKeyDown}>
      {tabs.map((tab, i) => {
        const selected = tab.id === active;
        return (
          <Tab
            key={tab.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            to={tab.to}
            id={tabElementId(panelId, tab.id)}
            role="tab"
            aria-selected={selected}
            aria-controls={panelId}
            tabIndex={selected ? 0 : -1}
          >
            {tab.label}
          </Tab>
        );
      })}
    </List>
  );
}
