import { describe, expect, it } from 'vitest';
import limitsSource from '../../../../contracts/context-limits.json?raw';
import { contextLimits, parseContextLimits } from './contextLimits';
import { defaultManifest, formatManifestSummary, manifestErrors, newExtra } from './contextManifest';

describe('contextLimits', () => {
  it('reads the ceilings from the shared contract', () => {
    const limits = parseContextLimits(limitsSource);
    expect(limits).toEqual(contextLimits);
    expect(limits.maxCharsMin).toBe(1);
    expect(limits.maxCharsMax).toBe(6000);
    expect(limits.maxCharsDefault).toBe(2000);
    expect(limits.maxCount).toBe(8);
    expect([limits.keyMinLength, limits.keyMaxLength]).toEqual([2, 40]);
    expect(limits.extrasTotalMaxChars).toBe(24000);
  });

  it('follows a changed contract instead of hardcoded numbers', () => {
    const changed = JSON.stringify({ ...JSON.parse(limitsSource), delivery: { extras_total_max_chars: 12345 } });
    expect(parseContextLimits(changed).extrasTotalMaxChars).toBe(12345);
  });
});

describe('manifestErrors', () => {
  const withExtras = (extras: { key: string; description?: string; max_chars?: number }[]) => ({
    ...defaultManifest(),
    produce: {
      default_fields: [],
      extras: extras.map((e) => ({ ...newExtra(), ...e, description: e.description ?? '' })),
    },
  });

  it('accepts the default manifest and a valid extra', () => {
    expect(manifestErrors(defaultManifest())).toEqual([]);
    expect(manifestErrors(withExtras([{ key: 'plano' }]))).toEqual([]);
  });

  it.each([['Plano'], ['p'], ['1plano'], ['a'.repeat(41)], ['summary'], ['']])('rejects the key %j', (key) => {
    expect(manifestErrors(withExtras([{ key }]))).toHaveLength(1);
  });

  it('rejects duplicate keys, more than 8 extras and max_chars out of range', () => {
    expect(manifestErrors(withExtras([{ key: 'plano' }, { key: 'plano' }]))[0]).toContain('únicas');
    const nine = Array.from({ length: 9 }, (_, i) => ({ key: `key${i}`, max_chars: 100 }));
    expect(manifestErrors(withExtras(nine))).toContain('No máximo 8 extras por agente.');
    expect(manifestErrors(withExtras([{ key: 'plano', max_chars: 0 }]))).toHaveLength(1);
    expect(manifestErrors(withExtras([{ key: 'plano', max_chars: 6001 }]))).toHaveLength(1);
  });

  it('rejects extras that total more than the delivery ceiling', () => {
    const five = Array.from({ length: 5 }, (_, i) => ({ key: `key${i}`, max_chars: 6000 }));
    expect(manifestErrors(withExtras(five))).toEqual(['Os extras somam no máximo 24000 caracteres.']);
  });
});

describe('formatManifestSummary', () => {
  it('includes the source when reading only extras', () => {
    const prev = {
      ...defaultManifest(),
      read: { card: true, epic: false, scope: false, source: 'previous_step' as const, default_fields: [], extras: ['plano'] },
    };
    expect(formatManifestSummary(prev)).toBe('Lê: card · extras: plano (passo anterior) | Entrega: nada');

    const all = {
      ...prev,
      read: { ...prev.read, source: 'all_producers' as const },
    };
    expect(formatManifestSummary(all)).toBe('Lê: card · extras: plano (todos) | Entrega: nada');
  });

  it('shows the source once when reading both default fields and extras', () => {
    const both = {
      ...defaultManifest(),
      read: {
        card: true,
        epic: false,
        scope: false,
        source: 'previous_step' as const,
        default_fields: ['summary' as const],
        extras: ['checklist'],
      },
    };
    expect(formatManifestSummary(both)).toBe('Lê: card · resumo (passo anterior) · extras: checklist | Entrega: nada');
  });
});
