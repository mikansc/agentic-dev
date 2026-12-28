import { down, maxWidthQuery, theme, up } from './theme';

type Rgb = [number, number, number];

function rgbOf(hex: string): Rgb {
  const value = hex.replace('#', '');
  return [
    Number.parseInt(value.slice(0, 2), 16),
    Number.parseInt(value.slice(2, 4), 16),
    Number.parseInt(value.slice(4, 6), 16),
  ];
}

function rgbaOf(value: string): [Rgb, number] {
  const match = /rgba?\(([^)]+)\)/.exec(value);
  if (!match?.[1]) throw new Error(`Cor não suportada: ${value}`);
  const [red = 0, green = 0, blue = 0, alpha = 1] = match[1].split(',').map((part) => Number(part.trim()));
  return [[red, green, blue], alpha];
}

function luminance([red, green, blue]: Rgb): number {
  const channel = (value: number) => {
    const normalized = value / 255;
    return normalized <= 0.03928 ? normalized / 12.92 : ((normalized + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue);
}

/** WCAG contrast of a text token over its tinted background composited on a surface. */
function contrastRatio(text: string, tint: string, surface: string): number {
  const [tintRgb, alpha] = rgbaOf(tint);
  const surfaceRgb = rgbOf(surface);
  const background = tintRgb.map((value, index) =>
    Math.round(value * alpha + (surfaceRgb[index] ?? 0) * (1 - alpha)),
  ) as Rgb;
  const lighter = Math.max(luminance(rgbOf(text)), luminance(background));
  const darker = Math.min(luminance(rgbOf(text)), luminance(background));
  return (lighter + 0.05) / (darker + 0.05);
}

describe('theme tokens', () => {
  it('exposes the color tokens added by D1', () => {
    expect(theme.colors.onPrimary).toBe('#0d1015');
    expect(theme.colors.backdrop).toBe('rgba(0, 0, 0, 0.55)');
  });

  it('exposes the touch target token as 44px', () => {
    expect(theme.touchTarget).toBe('44px');
  });

  it('exposes pill and full radii alongside the existing scale', () => {
    expect(theme.radii).toEqual({ sm: '6px', md: '10px', lg: '14px', pill: '999px', full: '50%' });
  });

  it('exposes the full fontSize scale', () => {
    expect(theme.fontSize).toEqual({
      '2xs': '10px',
      xs: '11px',
      sm: '12px',
      md: '13px',
      base: '14px',
      lg: '15px',
      xl: '16px',
      '2xl': '20px',
    });
  });

  it('exposes the five breakpoint tokens (D2, D7)', () => {
    expect(theme.breakpoints).toEqual({ xs: 520, sm: 640, md: 720, lg: 900, xl: 1100 });
  });

  it('maxWidthQuery() is the media query of down() without the at-rule, for matchMedia', () => {
    expect(maxWidthQuery('lg')).toBe('(max-width: 900px)');
    expect(down('lg')).toBe(`@media ${maxWidthQuery('lg')}`);
  });

  it('down() and up() build the full media at-rules (D11)', () => {
    expect(down('xs')).toBe('@media (max-width: 520px)');
    expect(down('sm')).toBe('@media (max-width: 640px)');
    expect(down('md')).toBe('@media (max-width: 720px)');
    expect(down('lg')).toBe('@media (max-width: 900px)');
    expect(down('xl')).toBe('@media (max-width: 1100px)');
    expect(up('xs')).toBe('@media (min-width: 520px)');
    expect(up('sm')).toBe('@media (min-width: 640px)');
    expect(up('md')).toBe('@media (min-width: 720px)');
    expect(up('lg')).toBe('@media (min-width: 900px)');
    expect(up('xl')).toBe('@media (min-width: 1100px)');
  });

  it('exposes z-index, transition and chart tokens', () => {
    expect(theme.zIndex).toEqual({ navbar: 30, dropdown: 40, modal: 50, toast: 60, tooltip: 70 });
    expect(theme.transition).toEqual({ fast: '150ms ease' });
    expect(theme.chart.series).toHaveLength(6);
    expect(theme.chart.series).toEqual(['#6c8cff', '#b8c6ff', '#4a5fbd', '#93a8ff', '#3a4a8f', '#d6ddff']);
    expect(theme.chart.other).toBe('#8b95a5');
  });

  it('exposes four card type colors distinct from each other and from the reserved hues (D8)', () => {
    const pairs = Object.entries(theme.colors.cardType);
    expect(pairs.map(([type]) => type)).toEqual(['task', 'epic', 'bug', 'study']);
    expect(new Set(pairs.map(([, pair]) => pair.text)).size).toBe(4);
    expect(new Set(pairs.map(([, pair]) => pair.background)).size).toBe(4);

    const reserved = [
      theme.colors.primary,
      theme.colors.info,
      theme.colors.success,
      theme.colors.warning,
      theme.colors.danger,
    ];
    for (const [, pair] of pairs) expect(reserved).not.toContain(pair.text);
  });

  it('keeps every card type text at a 4.5:1 contrast over its tinted background (RNF-05)', () => {
    for (const pair of Object.values(theme.colors.cardType)) {
      expect(contrastRatio(pair.text, pair.background, theme.colors.surfaceRaised)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('exposes the eight agent tag colors in the API palette order with pt-BR labels (D2)', () => {
    const entries = Object.entries(theme.colors.agentTag);
    expect(entries.map(([key]) => key)).toEqual([
      'slate',
      'violet',
      'indigo',
      'teal',
      'pink',
      'fuchsia',
      'coral',
      'lime',
    ]);
    expect(entries.map(([, color]) => color.label)).toEqual([
      'Ardósia',
      'Violeta',
      'Índigo',
      'Turquesa',
      'Rosa',
      'Fúcsia',
      'Coral',
      'Lima',
    ]);
  });

  it('keeps agent tag colors distinct from each other, the reserved hues and the card types', () => {
    const texts = Object.values(theme.colors.agentTag).map((color) => color.text);
    expect(new Set(texts).size).toBe(8);
    const taken = [
      theme.colors.primary,
      theme.colors.info,
      theme.colors.success,
      theme.colors.warning,
      theme.colors.danger,
      ...Object.values(theme.colors.cardType).map((pair) => pair.text),
    ];
    for (const text of texts) expect(taken).not.toContain(text);
  });

  it('keeps every agent tag text at a 7:1 contrast over its tinted background', () => {
    for (const color of Object.values(theme.colors.agentTag)) {
      expect(contrastRatio(color.text, color.background, theme.colors.surfaceRaised)).toBeGreaterThanOrEqual(7);
    }
  });
});
