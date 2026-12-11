import { describe, expect, it } from 'vitest';
import { makeAgent, makeModel } from '../../test/factories';
import { filterAgents } from './agentSearch';

const opus = makeModel({ id: 'opus', title: 'Opus Principal', identifier: 'claude-opus-5-5' });
const sonnet = makeModel({ id: 'sonnet', title: 'Sonnet Rápido', identifier: 'claude-sonnet-5-5' });

const agents = [
  makeAgent({ id: 'a', name: 'Revisor', skills: [] }),
  makeAgent({ id: 'b', name: 'Implementador', skills: [] }),
  makeAgent({ id: 'c', name: 'Testador', skills: [] }),
];

const names = (list: ReturnType<typeof filterAgents>) => list.map((a) => a.name);

describe('filterAgents', () => {
  describe('by name', () => {
    it('keeps only the agents whose name contains the term', () => {
      expect(names(filterAgents(agents, 'rev'))).toEqual(['Revisor']);
    });

    it('ignores case', () => {
      expect(filterAgents(agents, 'REVISOR')).toEqual(filterAgents(agents, 'revisor'));
      expect(names(filterAgents(agents, 'REVISOR'))).toEqual(['Revisor']);
    });

    it('ignores accents', () => {
      const list = [makeAgent({ id: 'r', name: 'Revisão', skills: [] }), ...agents.slice(1)];
      expect(names(filterAgents(list, 'revisao'))).toEqual(['Revisão']);
    });

    it('returns the same array when the term is empty or only spaces', () => {
      expect(filterAgents(agents, '')).toBe(agents);
      expect(filterAgents(agents, '   ')).toBe(agents);
    });

    it('trims the term', () => {
      expect(filterAgents(agents, '  rev  ')).toEqual(filterAgents(agents, 'rev'));
    });

    it('preserves the original order', () => {
      expect(names(filterAgents(agents, 'dor'))).toEqual(['Implementador', 'Testador']);
    });

    it('does not match across the boundary between fields', () => {
      const list = [makeAgent({ name: 'Abc', description: 'def', skills: [] })];
      expect(filterAgents(list, 'cde')).toEqual([]);
    });
  });

  describe('by description, model and skills', () => {
    it('matches a skill', () => {
      const list = [makeAgent({ id: 'a', name: 'A', skills: ['speckit-plan'] }), makeAgent({ id: 'b', name: 'B', skills: ['review'] })];
      expect(names(filterAgents(list, 'plan'))).toEqual(['A']);
    });

    it('matches the description', () => {
      const list = [makeAgent({ id: 'a', name: 'A', description: 'revisa pull requests' }), makeAgent({ id: 'b', name: 'B' })];
      expect(names(filterAgents(list, 'pull'))).toEqual(['A']);
    });

    it('matches the model title', () => {
      const list = [makeAgent({ id: 'a', name: 'A', model: sonnet }), makeAgent({ id: 'b', name: 'B', model: opus })];
      expect(names(filterAgents(list, 'rapido'))).toEqual(['A']);
    });

    it('does not search the model identifier', () => {
      const list = [makeAgent({ name: 'A', model: sonnet })];
      expect(filterAgents(list, 'claude-sonnet')).toEqual([]);
    });

    it('matches the displayed label of the default model', () => {
      const list = [makeAgent({ id: 'a', name: 'A', model: null }), makeAgent({ id: 'b', name: 'B', model: opus })];
      expect(names(filterAgents(list, 'padrão'))).toEqual(['A']);
      expect(names(filterAgents(list, 'padrao'))).toEqual(['A']);
    });

    it('does not search the prompt or the command', () => {
      const list = [makeAgent({ name: 'A', prompt: 'segredo no prompt', command: 'run-xyz', skills: [] })];
      expect(filterAgents(list, 'segredo')).toEqual([]);
      expect(filterAgents(list, 'xyz')).toEqual([]);
    });

    it('compares each skill on its own', () => {
      const list = [makeAgent({ name: 'A', skills: ['ab', 'cd'] })];
      expect(filterAgents(list, 'bc')).toEqual([]);
    });
  });
});
