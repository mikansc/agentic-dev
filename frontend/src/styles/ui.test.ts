import * as legacy from './ui';
import * as ui from '../components/ui';

const PRIMITIVES = ['Button', 'Input', 'TextArea', 'Label', 'Panel', 'Row', 'Muted', 'ErrorText'] as const;

describe('styles/ui retrocompatibility barrel', () => {
  it.each(PRIMITIVES)('re-exports %s from components/ui without changing identity', (name) => {
    expect(legacy[name]).toBe(ui[name]);
  });
});
