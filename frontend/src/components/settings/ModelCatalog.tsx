import { Pencil, Plus, Trash2 } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { usePermissions } from '../../hooks/usePermissions';
import { Button, Muted, Row } from '../../styles/ui';
import type { CatalogModel } from '../../types/api';
import { ModelDeleteDialog } from './ModelDeleteDialog';
import { ModelFormDialog } from './ModelFormDialog';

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
  code { font-family: ${({ theme }) => theme.font.mono}; font-size: 12px; }
`;

/** The catalog as a table, read-only without `settings.manage`. */
export function ModelCatalog({ models }: { models: CatalogModel[] }) {
  const canEdit = usePermissions().can('settings.manage');
  const [editing, setEditing] = useState<CatalogModel | 'new' | null>(null);
  const [deleting, setDeleting] = useState<CatalogModel | null>(null);
  return (
    <>
      {canEdit ? (
        <Row $justify="flex-end">
          <Button type="button" $variant="primary" onClick={() => setEditing('new')}>
            <Plus size={14} /> Novo modelo
          </Button>
        </Row>
      ) : (
        <Muted>Somente administradores podem alterar o catálogo de modelos.</Muted>
      )}
      {models.length === 0 ? (
        <Muted>
          {canEdit
            ? 'Nenhum modelo cadastrado. Cadastre o primeiro modelo para disponibilizá-lo aos agentes de todos os projetos.'
            : 'Nenhum modelo cadastrado. Um administrador precisa cadastrar o primeiro modelo.'}
        </Muted>
      ) : (
        <Table>
          <thead>
            <tr>
              <th>Título</th>
              <th>Identificador</th>
              <th>Harness</th>
              <th>Agentes</th>
              {canEdit && <th aria-label="Ações" />}
            </tr>
          </thead>
          <tbody>
            {models.map((model) => (
              <tr key={model.id}>
                <td>{model.title}</td>
                <td>
                  <code>{model.identifier}</code>
                </td>
                <td>{model.harness}</td>
                <td>{model.usage_count}</td>
                {canEdit && (
                  <td>
                    <Row>
                      <Button type="button" onClick={() => setEditing(model)} aria-label={`Editar ${model.title}`}>
                        <Pencil size={14} /> Editar
                      </Button>
                      <Button
                        type="button"
                        $variant="danger"
                        onClick={() => setDeleting(model)}
                        aria-label={`Excluir ${model.title}`}
                      >
                        <Trash2 size={14} /> Excluir
                      </Button>
                    </Row>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      {editing && <ModelFormDialog model={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
      {deleting && <ModelDeleteDialog model={deleting} onClose={() => setDeleting(null)} />}
    </>
  );
}
