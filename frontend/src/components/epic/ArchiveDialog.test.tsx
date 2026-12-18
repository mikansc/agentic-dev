import { screen } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeEpicSummary } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Epic } from '../../types/api';
import { ArchiveDialog, BUSY_MESSAGE } from './ArchiveDialog';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

function apiError(status: number, body: object): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
    status,
    statusText: '',
    data: body,
    headers,
    config: { headers },
  });
}

describe('ArchiveDialog', () => {
  it('requires a non-blank reason', async () => {
    renderWithProviders(<ArchiveDialog epic={makeEpicSummary()} onClose={() => {}} />);
    const submit = screen.getByRole('button', { name: /arquivar/i });
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText(/motivo/i), '   ');
    expect(submit).toBeDisabled();
    expect(screen.getByText('0/1000')).toBeInTheDocument();
  });

  it('warns that archiving cannot be undone', () => {
    renderWithProviders(<ArchiveDialog epic={makeEpicSummary()} onClose={() => {}} />);
    expect(screen.getByText(/não é possível desarquivar depois/i)).toBeInTheDocument();
  });

  it('archives with the trimmed reason and closes', async () => {
    const archive = vi.spyOn(api, 'archiveEpic').mockResolvedValue({} as Epic);
    const onClose = vi.fn();
    renderWithProviders(<ArchiveDialog epic={makeEpicSummary()} onClose={onClose} />);
    await user.type(screen.getByLabelText(/motivo/i), '  Substituída pela SSO ');
    await user.click(screen.getByRole('button', { name: /arquivar/i }));
    expect(archive).toHaveBeenCalledWith('p1', 'e1', 'Substituída pela SSO');
    expect(onClose).toHaveBeenCalled();
  });

  it('explains when agents are still running', async () => {
    vi.spyOn(api, 'archiveEpic').mockRejectedValue(apiError(409, { detail: 'busy', code: 'epic_busy' }));
    const onClose = vi.fn();
    renderWithProviders(<ArchiveDialog epic={makeEpicSummary()} onClose={onClose} />);
    await user.type(screen.getByLabelText(/motivo/i), 'Done');
    await user.click(screen.getByRole('button', { name: /arquivar/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(BUSY_MESSAGE);
    expect(onClose).not.toHaveBeenCalled();
  });

  it('cancels without calling the API', async () => {
    const archive = vi.spyOn(api, 'archiveEpic');
    const onClose = vi.fn();
    renderWithProviders(<ArchiveDialog epic={makeEpicSummary()} onClose={onClose} />);
    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onClose).toHaveBeenCalled();
    expect(archive).not.toHaveBeenCalled();
  });
});
