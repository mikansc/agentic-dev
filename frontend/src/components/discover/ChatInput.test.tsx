import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, setupUser } from '../../test/utils';
import { ChatInput } from './ChatInput';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const box = () => screen.getByLabelText('Mensagem para o agente');

describe('ChatInput', () => {
  it('sends on Enter and clears the field', async () => {
    const onSend = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(<ChatInput onSend={onSend} />);
    await user.type(box(), 'Só usuários admin{Enter}');
    expect(onSend).toHaveBeenCalledWith('Só usuários admin');
    expect(box()).toHaveValue('');
  });

  it('breaks the line on Shift+Enter without sending', async () => {
    const onSend = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(<ChatInput onSend={onSend} />);
    await user.type(box(), 'linha 1{Shift>}{Enter}{/Shift}linha 2');
    expect(onSend).not.toHaveBeenCalled();
    expect(box()).toHaveValue('linha 1\nlinha 2');
    await user.click(screen.getByRole('button', { name: /enviar/i }));
    expect(onSend).toHaveBeenCalledWith('linha 1\nlinha 2');
  });

  it('keeps the text when sending fails', async () => {
    const onSend = vi.fn().mockRejectedValue(new Error('409'));
    renderWithProviders(<ChatInput onSend={onSend} />);
    await user.type(box(), 'oi{Enter}');
    expect(onSend).toHaveBeenCalled();
    expect(box()).toHaveValue('oi');
  });

  it('shows why it is blocked and does not send', async () => {
    const onSend = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(<ChatInput onSend={onSend} blockedReason="Aguardando o agente…" />);
    expect(screen.getByTestId('chat-input-blocked')).toHaveTextContent('Aguardando o agente…');
    expect(box()).toBeDisabled();
    expect(screen.getByRole('button', { name: /enviar/i })).toBeDisabled();
  });

  it('does not send blank text', async () => {
    const onSend = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(<ChatInput onSend={onSend} />);
    await user.type(box(), '   {Enter}');
    expect(onSend).not.toHaveBeenCalled();
  });
});
