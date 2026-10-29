import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ThemeProvider } from 'styled-components';
import { describe, expect, it, vi } from 'vitest';
import { theme } from '../../styles/theme';
import { PhaseFormModal } from './PhaseFormModal';

function setup(props: Partial<Parameters<typeof PhaseFormModal>[0]> = {}) {
  const onSubmit = vi.fn();
  const onClose = vi.fn();
  render(
    <ThemeProvider theme={theme}>
      <PhaseFormModal mode="add" otherNames={['Discovery', 'Lista de Tarefas']} onSubmit={onSubmit} onClose={onClose} {...props} />
    </ThemeProvider>,
  );
  return { onSubmit, onClose };
}

const title = () => screen.getByRole('textbox', { name: 'Título' });
const description = () => screen.getByRole('textbox', { name: 'Descrição' });

describe('PhaseFormModal', () => {
  it('adds a phase with trimmed values and a blank description as null', async () => {
    const { onSubmit } = setup();
    expect(screen.getByRole('dialog', { name: 'Adicionar fase' })).toBeInTheDocument();
    await userEvent.type(title(), '  Revisão  ');
    await userEvent.type(description(), '   ');
    await userEvent.click(screen.getByRole('button', { name: 'Adicionar' }));
    expect(onSubmit).toHaveBeenCalledWith({ name: 'Revisão', description: null });
  });

  it.each([
    ['', 'Informe um título.'],
    ['   ', 'Informe um título.'],
    ['x'.repeat(61), 'Use no máximo 60 caracteres.'],
    ['discovery', 'Já existe uma fase com esse nome.'],
    [' LISTA DE TAREFAS ', 'Já existe uma fase com esse nome.'],
  ])('blocks the title %j', async (value, message) => {
    const { onSubmit } = setup();
    // Pasting bypasses maxLength, so the length rule still matters.
    fireEvent.change(title(), { target: { value } });
    fireEvent.blur(title());
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(title()).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('button', { name: 'Adicionar' })).toBeDisabled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('always shows the description counter and blocks above 80 characters', async () => {
    setup();
    expect(screen.getByText('0/80')).toBeInTheDocument();
    await userEvent.type(title(), 'Nova');
    fireEvent.change(description(), { target: { value: 'x'.repeat(81) } });
    expect(screen.getByText(/81\/80/)).toBeInTheDocument();
    expect(description()).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('button', { name: 'Adicionar' })).toBeDisabled();
  });

  it('closes without submitting on cancel', async () => {
    const { onSubmit, onClose } = setup();
    await userEvent.type(title(), 'Nova');
    await userEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onClose).toHaveBeenCalled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('edits with the fields filled in and closes when nothing really changed', async () => {
    const { onSubmit, onClose } = setup({ mode: 'edit', initial: { name: 'Discovery', description: 'Escopo' }, otherNames: ['Outra'] });
    expect(screen.getByRole('dialog', { name: 'Editar fase' })).toBeInTheDocument();
    expect(title()).toHaveValue('Discovery');
    expect(description()).toHaveValue('Escopo');
    await userEvent.type(title(), '  ');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(onClose).toHaveBeenCalled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('submits an edit', async () => {
    const { onSubmit } = setup({ mode: 'edit', initial: { name: 'Discovery', description: null }, otherNames: ['Outra'] });
    await userEvent.clear(title());
    await userEvent.type(title(), 'Descoberta');
    await userEvent.type(description(), 'Escopo');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(onSubmit).toHaveBeenCalledWith({ name: 'Descoberta', description: 'Escopo' });
  });
});
