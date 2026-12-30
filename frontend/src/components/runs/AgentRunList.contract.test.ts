import fixtureSource from '../../../../contracts/run-warning-codes.json?raw';
import { WARNING_TEXT, warningText } from './AgentRunList';

// Issue #541: the codes the product emits (contracts/run-warning-codes.json) and the pt-BR text must not drift.
const FIXTURE_CODES = (JSON.parse(fixtureSource) as { codes: string[] }).codes;

describe('RunWarning codes contract', () => {
  it('has pt-BR text for exactly the codes of the fixture', () => {
    expect(Object.keys(WARNING_TEXT).sort()).toEqual([...FIXTURE_CODES].sort());
  });

  it('has a non-empty text that is not the raw code for every code of the fixture', () => {
    for (const code of FIXTURE_CODES) {
      expect(warningText(code)).not.toBe(code);
      expect(warningText(code).trim()).not.toBe('');
    }
  });

  it('keeps an unknown code as is, even one named like an Object.prototype member', () => {
    expect(warningText('codigo_antigo')).toBe('codigo_antigo');
    expect(warningText('constructor')).toBe('constructor');
  });
});
