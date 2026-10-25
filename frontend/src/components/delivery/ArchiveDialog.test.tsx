import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeDelivery, renderWithProviders } from '../../test/utils';
import type { Delivery } from '../../types/api';
import { ArchiveDialog, BUSY_MESSAGE } from './ArchiveDialog';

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
    renderWithProviders(<ArchiveDialog delivery={makeDelivery()} onClose={() => {}} />);
    const submit = screen.getByRole('button', { name: /arquivar/i });
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/motivo/i), '   ');
    expect(submit).toBeDisabled();
    expect(screen.getByText('0/1000')).toBeInTheDocument();
  });

  it('warns that archiving cannot be undone', () => {
    renderWithProviders(<ArchiveDialog delivery={makeDelivery()} onClose={() => {}} />);
    expect(screen.getByText(/não é possível desarquivar depois/i)).toBeInTheDocument();
  });

  it('archives with the trimmed reason and closes', async () => {
    const archive = vi.spyOn(api, 'archiveDelivery').mockResolvedValue({} as Delivery);
    const onClose = vi.fn();
    renderWithProviders(<ArchiveDialog delivery={makeDelivery()} onClose={onClose} />);
    await userEvent.type(screen.getByLabelText(/motivo/i), '  Substituída pela SSO ');
    await userEvent.click(screen.getByRole('button', { name: /arquivar/i }));
    expect(archive).toHaveBeenCalledWith('p1', 'd1', 'Substituída pela SSO');
    expect(onClose).toHaveBeenCalled();
  });

  it('explains when agents are still running', async () => {
    vi.spyOn(api, 'archiveDelivery').mockRejectedValue(apiError(409, { detail: 'busy', code: 'delivery_busy' }));
    const onClose = vi.fn();
    renderWithProviders(<ArchiveDialog delivery={makeDelivery()} onClose={onClose} />);
    await userEvent.type(screen.getByLabelText(/motivo/i), 'Done');
    await userEvent.click(screen.getByRole('button', { name: /arquivar/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(BUSY_MESSAGE);
    expect(onClose).not.toHaveBeenCalled();
  });

  it('cancels without calling the API', async () => {
    const archive = vi.spyOn(api, 'archiveDelivery');
    const onClose = vi.fn();
    renderWithProviders(<ArchiveDialog delivery={makeDelivery()} onClose={onClose} />);
    await userEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onClose).toHaveBeenCalled();
    expect(archive).not.toHaveBeenCalled();
  });
});
