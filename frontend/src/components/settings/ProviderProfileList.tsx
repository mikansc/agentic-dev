import { Pencil, Trash2 } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { Button, Muted, Row } from '../../styles/ui';
import type { ProviderProfile } from '../../types/api';
import { ProviderProfileDeleteDialog } from './ProviderProfileDeleteDialog';
import { ProviderProfileFormDialog } from './ProviderProfileFormDialog';
import { providerLabel } from './providerRules';

const Table = styled.table`
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  th, td {
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid ${({ theme }) => theme.colors.border};
    vertical-align: middle;
  }
  th { color: ${({ theme }) => theme.colors.textMuted}; font-weight: 500; font-size: 12px; }
  code { font-family: ${({ theme }) => theme.font.mono}; font-size: 12px; word-break: break-all; }
`;

/** Name, provider, URL and whether a token is set: the token itself is never shown (D1). */
export function ProviderProfileList({ profiles }: { profiles: ProviderProfile[] }) {
  const [editing, setEditing] = useState<ProviderProfile | null>(null);
  const [deleting, setDeleting] = useState<ProviderProfile | null>(null);
  if (profiles.length === 0) {
    return <Muted>Nenhum perfil de provedor cadastrado.</Muted>;
  }
  return (
    <>
      <Table>
        <thead>
          <tr>
            <th>Nome</th>
            <th>Provedor</th>
            <th>URL</th>
            <th>Token</th>
            <th aria-label="Ações" />
          </tr>
        </thead>
        <tbody>
          {profiles.map((profile) => (
            <tr key={profile.id}>
              <td>{profile.name}</td>
              <td>{providerLabel(profile.provider)}</td>
              <td>{profile.base_url ? <code>{profile.base_url}</code> : <Muted>Padrão oficial</Muted>}</td>
              <td>{profile.token_configured ? 'Token configurado' : 'Sem token'}</td>
              <td>
                <Row>
                  <Button type="button" onClick={() => setEditing(profile)} aria-label={`Editar ${profile.name}`}>
                    <Pencil size={14} /> Editar
                  </Button>
                  <Button type="button" $variant="danger" onClick={() => setDeleting(profile)} aria-label={`Excluir ${profile.name}`}>
                    <Trash2 size={14} /> Excluir
                  </Button>
                </Row>
              </td>
            </tr>
          ))}
        </tbody>
      </Table>
      {editing && <ProviderProfileFormDialog profile={editing} onClose={() => setEditing(null)} />}
      {deleting && <ProviderProfileDeleteDialog profile={deleting} onClose={() => setDeleting(null)} />}
    </>
  );
}
