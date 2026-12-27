import contractSource from '../../../../contracts/idea-context-file-cases.json?raw';
import type { IdeaFileInput } from '../../types/api';
import { nameKey, validateContextFiles } from './ideaContextFiles';

interface ContractFile {
  name: string;
  content?: string;
  repeat?: { text: string; times: number };
}

interface ContractCase {
  id: string;
  existing: { name: string; chars: number }[];
  files: ContractFile[];
  accepted: { name: string; char_count: number }[];
  rejected: { name: string; code: string; message: string }[];
}

const CASES = JSON.parse(contractSource) as ContractCase[];

function contentOf(file: ContractFile): string {
  return file.repeat ? file.repeat.text.repeat(file.repeat.times) : (file.content ?? '');
}

describe('idea context files contract parity', () => {
  for (const contractCase of CASES) {
    it(`matches the backend for ${contractCase.id}`, () => {
      const files: IdeaFileInput[] = contractCase.files.map((file) => ({ name: file.name, content: contentOf(file) }));
      const usage = {
        nameKeys: new Set(contractCase.existing.map((existing) => nameKey(existing.name))),
        files: contractCase.existing.length,
        chars: contractCase.existing.reduce((sum, existing) => sum + existing.chars, 0),
      };

      const { accepted, rejected } = validateContextFiles(files, usage);

      expect(accepted.map((file) => ({ name: file.name, char_count: file.charCount }))).toEqual(contractCase.accepted);
      expect(rejected).toEqual(contractCase.rejected);
    });
  }
});
