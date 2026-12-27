import { screen } from '@testing-library/react';
import type { TechDecisionVersion } from '../../types/api';
import { renderWithProviders } from '../../test/utils';
import { DecisionDiff } from './DecisionDiff';

const version = (overrides: Partial<TechDecisionVersion> = {}): TechDecisionVersion => ({
  version: 1,
  round_id: 'round-1',
  title: 'Decisão de arquitetura',
  description: 'Texto original',
  requirement_refs: ['RF-05'],
  repositories: [{ id: 'repo-1', label: 'api', unlinked: false }],
  cross_cutting: false,
  tradeoffs: 'Trade-offs originais',
  impacts: 'Impactos originais',
  adr: null,
  created_at: '2026-01-01T00:00:00Z',
  ...overrides,
});

describe('DecisionDiff', () => {
  it('renders the diff line by line inside a wrapping code block', () => {
    const previous = version({ version: 2 });
    const current = version({ version: 3, description: 'Texto atualizado' });
    renderWithProviders(<DecisionDiff previous={previous} current={current} />);

    const block = screen.getByLabelText('Diferenças entre v2 e v3');
    expect(block.tagName).toBe('PRE');
    expect(block).toHaveTextContent('# Decisão de arquitetura');

    const removed = Array.from(block.querySelectorAll('[data-diff="del"]'));
    const added = Array.from(block.querySelectorAll('[data-diff="add"]'));
    expect(removed).toHaveLength(1);
    expect(removed[0]).toHaveTextContent('- Texto original');
    expect(added).toHaveLength(1);
    expect(added[0]).toHaveTextContent('+ Texto atualizado');
  });

  it('keeps the unchanged lines marked as same', () => {
    const previous = version({ version: 1 });
    const current = version({ version: 2, impacts: 'Impactos revisados' });
    renderWithProviders(<DecisionDiff previous={previous} current={current} />);

    const block = screen.getByLabelText('Diferenças entre v1 e v2');
    expect(block.querySelectorAll('[data-diff="same"]').length).toBeGreaterThan(0);
    expect(block.querySelectorAll('[data-diff="add"]')).toHaveLength(1);
    expect(block.querySelectorAll('[data-diff="del"]')).toHaveLength(1);
  });

  it('diffs impacted repositories including unlinked and project-level decisions', () => {
    const previous = version({ version: 1, repositories: [] });
    const current = version({
      version: 2,
      repositories: [
        { id: 'repo-1', label: 'Backend', unlinked: false },
        { id: 'repo-2', label: 'acme/old', unlinked: true },
      ],
    });
    renderWithProviders(<DecisionDiff previous={previous} current={current} />);

    const block = screen.getByLabelText('Diferenças entre v1 e v2');
    expect(block.querySelector('[data-diff="del"]')).toHaveTextContent('- Repositórios: Projeto');
    expect(block.querySelector('[data-diff="add"]')).toHaveTextContent(
      '+ Repositórios: Backend, acme/old (desvinculado)',
    );
  });
});
