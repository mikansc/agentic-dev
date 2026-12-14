import { useQueryClient } from '@tanstack/react-query';
import { HelpCircle, LogOut, Settings } from 'lucide-react';
import { useRef, useState } from 'react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { usePermissions } from '../../hooks/usePermissions';
import { LOGIN_PATH, SETTINGS_LABEL, SETTINGS_PATH } from '../../routes/paths';
import { api } from '../../services/api';
import { redirectTo } from '../../services/navigation';
import { Avatar, DropdownItem, DropdownMenu, DropdownSeparator, MenuAnchor, MenuTrigger } from '../ui';

/** Navbar chrome: the avatar anchor must not shrink along with the account name. */
const Anchor = styled(MenuAnchor)`
  flex-shrink: 0;
`;

/** Shared menu trigger reduced to a bare avatar button. */
const AvatarTrigger = styled(MenuTrigger)`
  padding: 0;
  border: 0;
  border-radius: ${({ theme }) => theme.radii.full};
  background: transparent;
  min-height: 0;
  &:hover { border-color: transparent; }
`;

const Who = styled.div`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(0.5)};
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(2.5)}`};
  strong { font-size: ${({ theme }) => theme.fontSize.md}; }
  span { font-size: ${({ theme }) => theme.fontSize.sm}; color: ${({ theme }) => theme.colors.textMuted}; }
`;

/** Avatar of the signed-in user, leading to the account settings and sign out. */
export function UserMenu() {
  const { me } = usePermissions();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);

  if (!me) return null;

  const signOut = async () => {
    try {
      await api.logout();
    } finally {
      queryClient.clear();
      redirectTo(LOGIN_PATH);
    }
  };

  return (
    <Anchor>
      <AvatarTrigger
        ref={triggerRef}
        type="button"
        aria-label={`Conta de ${me.github_login}`}
        title={me.github_login}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <Avatar src={me.avatar_url} alt="" $size="md" />
      </AvatarTrigger>
      <DropdownMenu
        open={open}
        onDismiss={() => setOpen(false)}
        triggerRef={triggerRef}
        label="Conta"
        align="right"
      >
        <Who>
          <strong>{me.name ?? me.github_login}</strong>
          <span>@{me.github_login}</span>
        </Who>
        <DropdownSeparator />
        <DropdownItem as={Link} to={SETTINGS_PATH} onClick={() => setOpen(false)}>
          <Settings size={14} aria-hidden /> {SETTINGS_LABEL}
        </DropdownItem>
        <DropdownItem as="a" href="/docs" target="_blank" rel="noreferrer" onClick={() => setOpen(false)}>
          <HelpCircle size={14} aria-hidden /> Ajuda
        </DropdownItem>
        <DropdownItem type="button" onClick={() => void signOut()}>
          <LogOut size={14} aria-hidden /> Sair
        </DropdownItem>
      </DropdownMenu>
    </Anchor>
  );
}
