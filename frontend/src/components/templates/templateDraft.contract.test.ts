import contractSource from '../../../../contracts/repo-template-cases.json?raw';
import { parseTemplateJson } from './templateDraft';

interface RepoTemplateContractCase {
  id: string;
  payload: object;
  valid: boolean;
}

const CASES = JSON.parse(contractSource) as RepoTemplateContractCase[];

describe('template JSON editor contract parity', () => {
  for (const contractCase of CASES) {
    it(`matches the backend schema for ${contractCase.id}`, () => {
      const parsed = parseTemplateJson(JSON.stringify(contractCase.payload));
      expect(parsed.ok, parsed.ok ? undefined : parsed.error).toBe(contractCase.valid);
      if (!contractCase.valid && !parsed.ok) {
        expect(parsed.error).toBeTruthy();
      }
    });
  }
});
