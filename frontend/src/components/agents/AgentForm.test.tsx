import { screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeAgent, makeModel, renderWithProviders, setupUser } from '../../test/utils';
import { DEFAULT_HARNESSES } from '../settings/modelRules';
import { AgentForm } from './AgentForm';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

describe('AgentForm', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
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

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update).not.toHaveBeenCalled();
      expect(create).toHaveBeenCalledWith('p1', {
        name: '[downstream] Desenvolvedor - duplicado',
        description: 'Implementa a tarefa',
        model_id: 'opus',
        prompt: 'Implemente a tarefa do card',
        skills: ['code', 'git'],
        command: null,
        can_write: true,
        effort: null,
      });
      expect(onClose).toHaveBeenCalled();
    });

    it('copies the effort while the model still offers it', async () => {
      const effortAgent = makeAgent({
        model: makeModel({ id: 'opus', title: 'Opus Principal', available_efforts: ['low', 'high'] }),
        effort: 'high',
      });
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={effortAgent} duplicate onClose={vi.fn()} />);

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ effort: 'high' });
    });

    it('drops an effort the copied model does not offer', async () => {
      const effortAgent = makeAgent({
        model: makeModel({ id: 'opus', title: 'Opus Principal', available_efforts: ['low', 'high'] }),
        effort: 'max',
      });
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={effortAgent} duplicate onClose={vi.fn()} />);

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ effort: null });
    });

    it('lets the user rename the copy before saving', async () => {
      const { create } = renderDuplicate();

      const name = screen.getByLabelText('Nome');
      await user.clear(name);
      await user.type(name, 'Outro nome');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create.mock.calls[0]![1]).toMatchObject({ name: 'Outro nome' });
    });

    it('keeps the edit form for the original agent', async () => {
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={agent} onClose={vi.fn()} />);

      expect(screen.getByRole('dialog', { name: 'Editar agente — [downstream] Desenvolvedor' })).toBeInTheDocument();
      expect(screen.getByLabelText('Nome')).toHaveValue('[downstream] Desenvolvedor');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));
      expect(update.mock.calls[0]![1]).toBe('a');
    });

    it('keeps the saved effort when editing', async () => {
      const effortAgent = makeAgent({
        model: makeModel({ id: 'opus', title: 'Opus Principal', available_efforts: ['low', 'high'] }),
        effort: 'high',
      });
      const update = vi.spyOn(api, 'updateAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      renderWithProviders(<AgentForm projectId="p1" agent={effortAgent} onClose={vi.fn()} />);

      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(update.mock.calls[0]![2]).toMatchObject({ effort: 'high' });
    });
  });

  describe('seletor de modelos (FR-011)', () => {
    it('excludes litellm platform-only models, lists cli harnesses (claude and agy) with harness suffix, and saves agy without online runners', async () => {
      vi.spyOn(api, 'listModels').mockResolvedValue([
        makeModel({ id: 'sonnet', title: 'Claude Sonnet', identifier: 'claude-sonnet-5', harness: 'claude' }),
        makeModel({ id: 'neon', title: 'Gemini 4 Neon', identifier: 'gemini-4-neon', harness: 'agy' }),
        makeModel({
          id: 'gpt-mini',
          title: 'GPT-4o Mini',
          identifier: 'gpt-4o-mini',
          harness: 'litellm',
          provider_profile_id: 'pp1',
        }),
        makeModel({
          id: 'gemini-flash',
          title: 'Gemini Flash',
          identifier: 'gemini-2.5-flash',
          harness: 'litellm',
          provider_profile_id: 'pp2',
        }),
        makeModel({ id: 'opus', title: 'Claude Opus', identifier: 'claude-opus-4', harness: 'claude' }),
      ]);
      const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
      const onClose = vi.fn();
      renderWithProviders(<AgentForm projectId="p1" agent={null} onClose={onClose} />);

      await screen.findByRole('option', { name: 'Claude Sonnet · claude' });
      const select = screen.getByLabelText('Modelo') as HTMLSelectElement;
      expect(Array.from(select.options).map((o) => o.text)).toEqual([
        'modelo padrão',
        'Claude Sonnet · claude',
        'Gemini 4 Neon · agy',
        'Claude Opus · claude',
      ]);
      expect(screen.queryByRole('option', { name: /GPT-4o Mini/ })).not.toBeInTheDocument();
      expect(screen.queryByRole('option', { name: /Gemini Flash/ })).not.toBeInTheDocument();

      await user.type(screen.getByLabelText('Nome'), 'Coder Agy');
      await user.type(screen.getByLabelText('Prompt'), 'Implemente o card');
      await user.selectOptions(select, 'neon');
      await user.click(screen.getByRole('button', { name: /salvar agente/i }));

      expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({ name: 'Coder Agy', model_id: 'neon' }));
      expect(onClose).toHaveBeenCalled();
    });
  });
});
