import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { DiscoverQuestion } from '../../types/api';
import { QuestionCard } from './QuestionCard';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const questions: DiscoverQuestion[] = [
  {
    header: 'Formato',
    question: 'Qual formato de exportação?',
    multiSelect: false,
    options: [
      { label: 'PDF', description: 'Documento pronto para impressão', recommended: true },
      { label: 'CSV', description: 'Planilha' },
    ],
  },
  {
    header: 'Público',
    question: 'Quem pode exportar?',
    multiSelect: true,
    options: [
      { label: 'Admins', description: '' },
      { label: 'Membros', description: '' },
    ],
  },
];

const submit = () => screen.getByRole('button', { name: /enviar respostas/i });

describe('QuestionCard', () => {
  it('uses radios for single choice and checkboxes for multiple choice', () => {
    renderWithProviders(<QuestionCard questions={questions} onSubmit={vi.fn()} />);
    expect(screen.getByRole('radio', { name: 'PDF' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'CSV' })).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Admins' })).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Membros' })).toBeInTheDocument();
    expect(screen.getByText('Formato')).toBeInTheDocument();
  });

  it('flags the recommended option', () => {
    renderWithProviders(<QuestionCard questions={questions} onSubmit={vi.fn()} />);
    expect(screen.getAllByText('Recomendada')).toHaveLength(1);
  });

  it('enables sending only when every question is answered, counting "Outro"', async () => {
    const onSubmit = vi.fn();
    renderWithProviders(<QuestionCard questions={questions} onSubmit={onSubmit} />);
    expect(submit()).toBeDisabled();

    await user.click(screen.getByRole('radio', { name: 'PDF' }));
    expect(submit()).toBeDisabled();
    await user.type(screen.getByLabelText('Outro — Público'), '  Convidados ');
    expect(submit()).toBeEnabled();

    await user.click(screen.getByRole('checkbox', { name: 'Admins' }));
    await user.click(submit());
    expect(onSubmit).toHaveBeenCalledWith([
      { index: 0, selected: ['PDF'], other: null },
      { index: 1, selected: ['Admins'], other: 'Convidados' },
    ]);
  });

  it('keeps a single answer on single-choice questions', async () => {
    const onSubmit = vi.fn();
    renderWithProviders(<QuestionCard questions={[questions[0]!]} onSubmit={onSubmit} />);
    await user.click(screen.getByRole('radio', { name: 'PDF' }));
    await user.click(screen.getByRole('radio', { name: 'CSV' }));
    await user.click(submit());
    expect(onSubmit).toHaveBeenCalledWith([{ index: 0, selected: ['CSV'], other: null }]);
  });

  it('does not count blank "Outro" as an answer', async () => {
    renderWithProviders(<QuestionCard questions={[questions[0]!]} onSubmit={vi.fn()} />);
    await user.type(screen.getByLabelText('Outro — Formato'), '   ');
    expect(submit()).toBeDisabled();
  });

  it('shows the choices in read mode', () => {
    renderWithProviders(
      <QuestionCard
        questions={questions}
        answered
        answers={[
          { index: 0, selected: ['CSV'], other: null },
          { index: 1, selected: ['Membros'], other: 'Convidados' },
        ]}
      />,
    );
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /enviar respostas/i })).not.toBeInTheDocument();
    expect(screen.getByText('CSV')).toBeInTheDocument();
    expect(screen.getByText('Membros')).toBeInTheDocument();
    expect(screen.getByText('Outro: Convidados')).toBeInTheDocument();
  });
});
