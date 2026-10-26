import { useQueryClient } from '@tanstack/react-query';
import { LogOut, UserRound, Users } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { usePermissions } from '../../hooks/usePermissions';
import { LOGIN_PATH, USERS_LABEL, USERS_PATH } from '../../routes/paths';
import { api } from '../../services/api';

const Wrapper = styled.div`
  position: relative;
  flex-shrink: 0;
`;

const Trigger = styled.button`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border-radius: 50%;
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.textMuted};
  cursor: pointer;
  overflow: hidden;
  img { width: 100%; height: 100%; object-fit: cover; }
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; }
`;

const Menu = styled.div`
  position: absolute;
  right: 0;
  top: calc(100% + 6px);
  min-width: 220px;
  display: flex;
  flex-direction: column;
  padding: ${({ theme }) => theme.space(1)};
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  box-shadow: ${({ theme }) => theme.shadow};
  z-index: 40;
`;

const Who = styled.div`
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  margin-bottom: 4px;
  strong { font-size: 13px; }
  span { font-size: 12px; color: ${({ theme }) => theme.colors.textMuted}; }
`;

const itemStyle = `
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 6px;
  font-size: 13px;
  text-align: left;
  text-decoration: none;
  background: transparent;
  border: none;
  cursor: pointer;
`;

const ItemLink = styled(Link)`
  ${itemStyle}
  color: ${({ theme }) => theme.colors.text};
  &:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; }
`;

const ItemButton = styled.button`
  ${itemStyle}
  color: ${({ theme }) => theme.colors.text};
  &:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; }
`;

/** Avatar of the signed-in user, with user management (admins) and sign out. */
export function UserMenu() {
  const { me, can } = usePermissions();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);

  if (!me) return null;

  const signOut = async () => {
    try {
      await api.logout();
    } finally {
      queryClient.clear();
      window.location.assign(LOGIN_PATH);
    }
  };

  return (
    <Wrapper ref={ref}>
      <Trigger
        type="button"
        aria-label={`Conta de ${me.github_login}`}
        title={me.github_login}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        {me.avatar_url ? <img src={me.avatar_url} alt="" /> : <UserRound size={16} aria-hidden />}
      </Trigger>
      {open && (
        <Menu role="menu">
          <Who>
            <strong>{me.name ?? me.github_login}</strong>
            <span>@{me.github_login}</span>
          </Who>
          {can('users.manage') && (
            <ItemLink role="menuitem" to={USERS_PATH} onClick={() => setOpen(false)}>
              <Users size={14} aria-hidden /> {USERS_LABEL}
            </ItemLink>
          )}
          <ItemButton role="menuitem" type="button" onClick={signOut}>
            <LogOut size={14} aria-hidden /> Sair
          </ItemButton>
        </Menu>
      )}
    </Wrapper>
  );
}
