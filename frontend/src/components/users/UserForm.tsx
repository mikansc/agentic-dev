import { UserPlus } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { useUserMutations } from '../../hooks/useUsers';
import { errorCode, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted } from '../../components/ui';
import type { UserRole } from '../../types/api';

export const ROLE_LABELS: Record<UserRole, string> = { admin: 'Administrador', member: 'Membro' };

const Form = styled.form`
  display: grid;
  grid-template-columns: minmax(200px, 2fr) minmax(140px, 1fr) auto;
  gap: ${({ theme }) => theme.space(3)};
  align-items: end;
  @media (max-width: 640px) { grid-template-columns: 1fr; }
  select {
    padding: 8px 10px;
    border-radius: ${({ theme }) => theme.radii.sm};
    border: 1px solid ${({ theme }) => theme.colors.border};
    background: ${({ theme }) => theme.colors.bg};
  }
`;

/** Pre-registers a person by the email they use on GitHub; no email is sent (FR-020). */
export function UserForm() {
  const { create } = useUserMutations();
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<UserRole>('member');

  const submit = (event: FormEvent) => {
    event.preventDefault();
    create.mutate(
      { email, role },
      {
        onSuccess: () => {
          setEmail('');
          setRole('member');
        },
      },
    );
  };

  const duplicate = errorCode(create.error) === 'conflict';
  return (
    <>
      <Form onSubmit={submit} aria-label="Cadastrar usuário">
        <Label>
          Email do GitHub
          <Input
            type="email"
            required
            value={email}
            placeholder="pessoa@exemplo.com"
            onChange={(event) => setEmail(event.target.value)}
          />
        </Label>
        <Label>
          Papel
          <select value={role} onChange={(event) => setRole(event.target.value as UserRole)}>
            <option value="member">{ROLE_LABELS.member}</option>
            <option value="admin">{ROLE_LABELS.admin}</option>
          </select>
        </Label>
        <Button type="submit" $variant="primary" disabled={create.isPending || !email.trim()}>
          <UserPlus size={14} /> Cadastrar
        </Button>
      </Form>
      {create.error && (
        <ErrorText role="alert">
          {duplicate ? 'Já existe um usuário com este email.' : errorMessage(create.error)}
        </ErrorText>
      )}
      <Muted>O sistema não envia email. Avise a pessoa para entrar com o GitHub usando este email.</Muted>
    </>
  );
}
