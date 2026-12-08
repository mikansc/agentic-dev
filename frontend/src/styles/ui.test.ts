import * as legacy from './ui';
import * as ui from '../components/ui';

const PRIMITIVES = [
  'Button',
  'Input',
  'TextArea',
  'Label',
  'Stack',
  'Panel',
  'Row',
  'PageHeader',
  'SectionHeader',
  'Text',
  'Muted',
  'InlineCode',
  'ErrorText',
] as const;

describe('styles/ui retrocompatibility barrel', () => {
  it.each(PRIMITIVES)('re-exports %s from components/ui without changing identity', (name) => {
    expect(legacy[name]).toBe(ui[name]);
  });
});
