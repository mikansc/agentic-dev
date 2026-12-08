import { useQuery } from '@tanstack/react-query';
import { Bot, LogIn } from 'lucide-react';
import { useEffect } from 'react';
import { Navigate, useSearchParams } from 'react-router';
import styled from 'styled-components';
import { Button, ErrorText, Muted } from '../components/ui';
import { queryKeys } from '../hooks/useWebSocket';
import { api, githubLoginUrl } from '../services/api';

/** Reasons of /login?error= sent by the backend callback (contracts/ui.md). */
export const LOGIN_ERRORS: Record<string, string> = {
  email_not_authorized: 'Seu email do GitHub não está autorizado. Peça acesso a um administrador.',
  user_disabled: 'Sua conta está desativada. Fale com um administrador.',
  github_account_mismatch:
    'Este email já está vinculado a outra conta do GitHub. Entre com a conta original ou fale com um administrador.',
  multiple_matches: 'Há mais de um cadastro para esta conta GitHub. Procure um administrador.',
  cancelled: 'Login cancelado.',
  state_invalid: 'O login expirou ou é inválido. Tente de novo.',
  github_error: 'Não foi possível falar com o GitHub agora. Tente de novo em instantes.',
};

const Page = styled.main`
  min-height: 100%;
  display: grid;
  place-items: center;
  padding: ${({ theme }) => theme.space(5)};
`;

const Card = styled.section`
  width: min(380px, 100%);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: ${({ theme }) => theme.space(4)};
  padding: ${({ theme }) => theme.space(8)} ${({ theme }) => theme.space(6)};
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.lg};
  text-align: center;
  h1 {
    margin: 0;
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: ${({ theme }) => theme.fontSize['2xl']};
  }
`;

const GitHubLogin = styled(Button)`
  width: 100%;
  padding: 10px 14px;
  gap: 8px;
`;

function safeNext(raw: string | null): string {
  return raw && raw.startsWith('/') && !raw.startsWith('//') ? raw : '/';
}

// The instance name lives behind the login (GET /settings), so the page uses the product name.
const PRODUCT_NAME = 'Agentic Dev';

export function LoginPage() {
  const [params] = useSearchParams();
  const next = safeNext(params.get('next'));
  const error = params.get('error');
  useEffect(() => {
    document.title = `Entrar · ${PRODUCT_NAME}`;
  }, []);
  const me = useQuery({ queryKey: queryKeys.me, queryFn: api.getMe, staleTime: Infinity, retry: false });
  if (me.data) return <Navigate replace to={next} />;
  return (
    <Page>
      <Card>
        <h1>
          <Bot size={22} aria-hidden /> {PRODUCT_NAME}
        </h1>
        <Muted>Entre com a conta do GitHub cadastrada por um administrador.</Muted>
        {error && <ErrorText role="alert">{LOGIN_ERRORS[error] ?? LOGIN_ERRORS.state_invalid}</ErrorText>}
        <GitHubLogin as="a" href={githubLoginUrl(next)} $variant="primary">
          <LogIn size={16} aria-hidden /> Entrar com GitHub
        </GitHubLogin>
      </Card>
    </Page>
  );
}
