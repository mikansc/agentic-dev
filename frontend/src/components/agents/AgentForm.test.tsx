import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeAgent, makeModel, renderWithProviders } from '../../test/utils';
import { AgentForm } from './AgentForm';

describe('AgentForm', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listModels').mockResolvedValue([]);
  });

  describe('duplicando um agente', () => {
    const model = makeModel({ id: 'opus', title: 'Opus Principal', identifier: 'claude-opus-5-5' });
    const agent = makeAgent({
      id: 'a',
      name: '[downstream] Desenvolvedor',
      description: 'Implementa a tarefa',
      model,
      prompt: 'Implemente a tarefa do card',
      skills: ['code', 'git'],
      can_write: true,
    });

    function renderDuplicate() {
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={agent} duplicate onClose={onClose} />);
      return { create, update, onClose };
    }

    it('opens with every field of the original and the suffixed name', () => {
      renderDuplicate();

      expect(screen.getByRole('dialog', { name: 'Duplicar agente — [downstream] Desenvolvedor' })).toBeInTheDocument();
      expect(screen.getByLabelText('Nome')).toHaveValue('[downstream] Desenvolvedor - duplicado');
      expect(screen.getByLabelText('Descrição')).toHaveValue('Implementa a tarefa');
      expect(screen.getByLabelText('Prompt')).toHaveValue('Implemente a tarefa do card');
      expect(screen.getByLabelText(/skills/i)).toHaveValue('code, git');
      expect(screen.getByLabelText('Modelo')).toHaveValue('opus');
      expect(screen.getByLabelText('Pode gravar no repositório')).toBeChecked();
    });

    it('creates a new agent instead of updating the original', async () => {
      const { create, update, onClose } = renderDuplicate();

      await userEvent.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).not.toHaveBeenCalled();
      expect(create).toHaveBeenCalledWith('p1', {
        name: '[downstream] Desenvolvedor - duplicado',
        description: 'Implementa a tarefa',
        model_id: 'opus',
        prompt: 'Implemente a tarefa do card',
        skills: ['code', 'git'],
        command: null,
        can_write: true,
      });
      expect(onClose).toHaveBeenCalled();
    });

    it('lets the user rename the copy before saving', async () => {
      const { create } = renderDuplicate();

      const name = screen.getByLabelText('Nome');
      await userEvent.clear(name);
      await userEvent.type(name, 'Outro nome');
      await userEvent.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ name: 'Outro nome' });
    });

    it('keeps the edit form for the original agent', async () => {
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={agent} onClose={vi.fn()} />);

      expect(screen.getByRole('dialog', { name: 'Editar agente — [downstream] Desenvolvedor' })).toBeInTheDocument();
      expect(screen.getByLabelText('Nome')).toHaveValue('[downstream] Desenvolvedor');
      await userEvent.click(screen.getByRole('button', { name: /salvar agente/i }));
      expect(update.mock.calls[0]![1]).toBe('a');
    });
  });
});
