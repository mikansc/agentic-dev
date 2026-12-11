import { theme } from './theme';

describe('theme tokens', () => {
  it('exposes the color tokens added by D1', () => {
    expect(theme.colors.onPrimary).toBe('#0d1015');
    expect(theme.colors.backdrop).toBe('rgba(0, 0, 0, 0.55)');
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

  it('exposes z-index, transition and chart tokens', () => {
    expect(theme.zIndex).toEqual({ navbar: 30, dropdown: 40, modal: 50, toast: 60, tooltip: 70 });
    expect(theme.transition).toEqual({ fast: '150ms ease' });
    expect(theme.chart.series).toHaveLength(6);
    expect(theme.chart.series).toEqual(['#6c8cff', '#b8c6ff', '#4a5fbd', '#93a8ff', '#3a4a8f', '#d6ddff']);
    expect(theme.chart.other).toBe('#8b95a5');
  });
});
