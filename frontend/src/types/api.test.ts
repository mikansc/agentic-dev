import { describe, expect, it } from 'vitest';
import { makeAgentUsage } from '../test/factories';
import { usageLabel } from './api';

describe('usageLabel', () => {
  it('omits the project prefix when usage belongs to currentProjectId', () => {
    const columnUsage = makeAgentUsage({
      project_id: 'p1',
      project_name: 'Demo',
      scope: 'column',
      target: 'review',
      target_name: 'Review',
      position: 1,
      board_name: 'Speckit',
    });
    const projectUsage = makeAgentUsage({
      project_id: 'p1',
      project_name: 'Demo',
      scope: 'technical',
      target: 'technical',
      target_name: 'Refinamento técnico',
      position: 0,
    });

    expect(usageLabel(columnUsage, 'p1')).toBe('Speckit · Review #2');
    expect(usageLabel(projectUsage, 'p1')).toBe('Refinamento técnico');
  });

  it('prefixes project_name when usage belongs to another project', () => {
    const technicalUsage = makeAgentUsage({
      project_id: 'p2',
      project_name: 'Outro Projeto',
      scope: 'technical',
      target: 'technical',
      target_name: 'Refinamento técnico',
      position: 0,
    });
    const columnWithoutBoard = makeAgentUsage({
      project_id: 'p2',
      project_name: 'Outro Projeto',
      scope: 'column',
      target: 'doing',
      target_name: 'Doing',
      position: 0,
      board_name: null,
    });
    const columnWithBoard = makeAgentUsage({
      project_id: 'p2',
      project_name: 'Outro Projeto',
      scope: 'column',
      target: 'review',
      target_name: 'Review',
      position: 2,
      board_name: 'Kanban',
    });

    expect(usageLabel(technicalUsage, 'p1')).toBe('Outro Projeto · Refinamento técnico');
    expect(usageLabel(columnWithoutBoard, 'p1')).toBe('Outro Projeto · Doing #1');
    expect(usageLabel(columnWithBoard, 'p1')).toBe('Outro Projeto · Kanban · Review #3');
  });

  it('prefixes project_name when currentProjectId is omitted', () => {
    const usage = makeAgentUsage({
      project_id: 'p1',
      project_name: 'Demo',
      scope: 'column',
      target: 'review',
      target_name: 'Review',
      position: 0,
    });

    expect(usageLabel(usage)).toBe('Demo · Review #1');
  });

  it('does not prepend a separator when project_name is empty', () => {
    const usage = makeAgentUsage({
      project_id: 'p2',
      project_name: '',
      scope: 'column',
      target: 'doing',
      target_name: '',
      position: 0,
    });

    expect(usageLabel(usage, 'p1')).toBe('doing #1');
  });
});
