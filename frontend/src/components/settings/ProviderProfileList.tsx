import { Pencil, Trash2 } from 'lucide-react';
import { useState } from 'react';
import type { ProviderProfile } from '../../types/api';
import { Button, InlineCode, Muted, Row, Table, TableContainer, Td, Th } from '../ui';
import { ProviderProfileDeleteDialog } from './ProviderProfileDeleteDialog';
import { ProviderProfileFormDialog } from './ProviderProfileFormDialog';
import { providerLabel } from './providerRules';

/** Name, provider, URL and whether a token is set: the token itself is never shown (D1). */
export function ProviderProfileList({ profiles }: { profiles: ProviderProfile[] }) {
  const [editing, setEditing] = useState<ProviderProfile | null>(null);
  const [deleting, setDeleting] = useState<ProviderProfile | null>(null);
  if (profiles.length === 0) {
    return <Muted>Nenhum perfil de provedor cadastrado.</Muted>;
  }
  return (
    <>
      <TableContainer>
        <Table>
          <thead>
            <tr>
              <Th>Nome</Th>
              <Th>Provedor</Th>
              <Th>URL</Th>
              <Th>Token</Th>
              <Th aria-label="Ações" />
            </tr>
          </thead>
          <tbody>
            {profiles.map((profile) => (
              <tr key={profile.id}>
                <Td>{profile.name}</Td>
                <Td>{providerLabel(profile.provider)}</Td>
                <Td>{profile.base_url ? <InlineCode>{profile.base_url}</InlineCode> : <Muted>Padrão oficial</Muted>}</Td>
                <Td>{profile.token_configured ? 'Token configurado' : 'Sem token'}</Td>
                <Td>
                  <Row>
                    <Button type="button" onClick={() => setEditing(profile)} aria-label={`Editar ${profile.name}`}>
                      <Pencil size={14} /> Editar
                    </Button>
                    <Button
                      type="button"
                      $variant="danger"
                      onClick={() => setDeleting(profile)}
                      aria-label={`Excluir ${profile.name}`}
                    >
                      <Trash2 size={14} /> Excluir
                    </Button>
                  </Row>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </TableContainer>
      {editing && <ProviderProfileFormDialog profile={editing} onClose={() => setEditing(null)} />}
      {deleting && <ProviderProfileDeleteDialog profile={deleting} onClose={() => setDeleting(null)} />}
    </>
  );
}
