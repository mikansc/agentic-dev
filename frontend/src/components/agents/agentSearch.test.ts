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

  describe('by scope', () => {
    const scoped = [
      makeAgent({ id: 'l1', name: 'Alpha', is_global: false, description: 'local agent', model: sonnet, skills: ['code'] }),
      makeAgent({ id: 'g1', name: 'Alpha', is_global: true, project_id: null, description: 'global agent', model: opus, skills: ['review'] }),
      makeAgent({ id: 'l2', name: 'Beta', is_global: false, description: 'build helper', model: opus, skills: ['build'] }),
      makeAgent({ id: 'g2', name: 'Gamma', is_global: true, project_id: null, description: 'security audit', model: sonnet, skills: ['audit'] }),
    ];

    it('returns the same reference when query is empty and scope is all', () => {
      expect(filterAgents(scoped, '', 'all')).toBe(scoped);
      expect(filterAgents(scoped, '   ', 'all')).toBe(scoped);
    });

    it('keeps all agents for scope all and applies text search', () => {
      expect(filterAgents(scoped, 'alpha', 'all').map((a) => a.id)).toEqual(['l1', 'g1']);
    });

    it('keeps only project agents when scope is project', () => {
      expect(filterAgents(scoped, '', 'project').map((a) => a.id)).toEqual(['l1', 'l2']);
    });

    it('keeps only global agents when scope is global', () => {
      expect(filterAgents(scoped, '', 'global').map((a) => a.id)).toEqual(['g1', 'g2']);
    });

    it('combines scope filter with search across name, description, model and skills', () => {
      expect(filterAgents(scoped, 'alpha', 'project').map((a) => a.id)).toEqual(['l1']);
      expect(filterAgents(scoped, 'alpha', 'global').map((a) => a.id)).toEqual(['g1']);
      expect(filterAgents(scoped, 'opus', 'project').map((a) => a.id)).toEqual(['l2']);
      expect(filterAgents(scoped, 'review', 'global').map((a) => a.id)).toEqual(['g1']);
      expect(filterAgents(scoped, 'security', 'global').map((a) => a.id)).toEqual(['g2']);
      expect(filterAgents(scoped, 'security', 'project')).toEqual([]);
    });

    it('preserves original API order including homonymous local and global agents', () => {
      const ordered = [
        makeAgent({ id: 'g-first', name: 'Reviewer', is_global: true, project_id: null }),
        makeAgent({ id: 'l-second', name: 'Reviewer', is_global: false }),
      ];
      expect(filterAgents(ordered, 'reviewer', 'all').map((a) => a.id)).toEqual(['g-first', 'l-second']);
    });
  });
});
