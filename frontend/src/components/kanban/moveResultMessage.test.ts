import { describe, expect, it } from 'vitest';
import { makeCard } from '../../test/factories';
import type { TaskCard } from '../../types/api';
import { moveResultMessage } from './moveResultMessage';

const FINAL_SUFFIX = 'O card será arquivado quando a execução terminar.';

const cases: Array<{ name: string; card: Partial<TaskCard>; columnName: string; archives?: boolean; message: string }> = [
  { name: 'default: an idle card', card: { status: 'idle' }, columnName: 'Doing', message: 'DE-1 movido para Doing.' },
  { name: 'default: a finished run', card: { status: 'success' }, columnName: 'Review', message: 'DE-1 movido para Review.' },
  {
    name: 'running',
    card: { status: 'running', column: 'doing' },
    columnName: 'Doing',
    message: 'DE-1 movido para Doing. Agentes da coluna acionados.',
  },
  {
    name: 'waiting_slot',
    card: { status: 'waiting_slot', column: 'doing' },
    columnName: 'Doing',
    message: 'DE-1 movido para Doing. Aguardando vaga para iniciar os agentes.',
  },
  {
    name: 'waiting_clone',
    card: { status: 'waiting_clone', column: 'doing' },
    columnName: 'Doing',
    message: 'DE-1 movido para Doing. Aguardando o clone do repositório para iniciar os agentes.',
  },
  {
    name: 'queued',
    card: { status: 'queued', column: 'doing' },
    columnName: 'Doing',
    message: 'DE-1 movido para Doing. Na fila: aguardando um runner online para iniciar os agentes.',
  },
  {
    name: 'failed',
    card: { status: 'failed', column: 'doing' },
    columnName: 'Doing',
    message: 'DE-1 movido para Doing. A execução dos agentes falhou.',
  },
  {
    name: 'running in the final column',
    card: { status: 'running', column: 'production' },
    columnName: 'Production',
    archives: true,
    message: `DE-1 movido para Production. Agentes da coluna acionados. ${FINAL_SUFFIX}`,
  },
  {
    name: 'queued in the final column',
    card: { status: 'queued', column: 'production' },
    columnName: 'Production',
    archives: true,
    message: `DE-1 movido para Production. Na fila: aguardando um runner online para iniciar os agentes. ${FINAL_SUFFIX}`,
  },
  {
    name: 'waiting_slot in the final column',
    card: { status: 'waiting_slot', column: 'production' },
    columnName: 'Production',
    archives: true,
    message: `DE-1 movido para Production. Aguardando vaga para iniciar os agentes. ${FINAL_SUFFIX}`,
  },
  {
    name: 'waiting_clone in the final column',
    card: { status: 'waiting_clone', column: 'production' },
    columnName: 'Production',
    archives: true,
    message: `DE-1 movido para Production. Aguardando o clone do repositório para iniciar os agentes. ${FINAL_SUFFIX}`,
  },
  {
    name: 'failed in the final column has no archive note',
    card: { status: 'failed', column: 'production' },
    columnName: 'Production',
    message: 'DE-1 movido para Production. A execução dos agentes falhou.',
  },
  {
    name: 'idle in the final column has no archive note',
    card: { status: 'idle', column: 'production' },
    columnName: 'Production',
    message: 'DE-1 movido para Production.',
  },
  {
    name: 'running in a column named Production that does not archive has no archive note',
    card: { status: 'running', column: 'production' },
    columnName: 'Production',
    message: 'DE-1 movido para Production. Agentes da coluna acionados.',
  },
  {
    name: 'a renamed column is named as given',
    card: { status: 'idle', column: 'c_1a2b3c4d' },
    columnName: 'Homologação',
    message: 'DE-1 movido para Homologação.',
  },
];

describe('moveResultMessage', () => {
  it.each(cases)('$name', ({ card, columnName, archives, message }) => {
    expect(moveResultMessage(makeCard(card), columnName, archives)).toEqual({ message });
  });

  it('tells an archived card was archived and offers Finalizados', () => {
    const archived = makeCard({ project_id: 'p9', column: 'production', status: 'success', is_archived: true });
    expect(moveResultMessage(archived, 'Production')).toEqual({
      message: 'DE-1 movido para Production e arquivado.',
      action: { label: 'Ver Finalizados', to: '/projects/p9/finished' },
    });
  });

  it('puts the archive first even when the status is still active', () => {
    const archived = makeCard({ column: 'production', status: 'running', is_archived: true });
    expect(moveResultMessage(archived, 'Production').message).toBe('DE-1 movido para Production e arquivado.');
  });
});
