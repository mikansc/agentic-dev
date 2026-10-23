export const theme = {
  colors: {
    bg: '#0d1015',
    surface: '#151a21',
    surfaceRaised: '#1c222b',
    border: '#272f3a',
    text: '#e6e9ef',
    textMuted: '#8b95a5',
    primary: '#6c8cff',
    primaryMuted: 'rgba(108, 140, 255, 0.14)',
    success: '#3fbf7f',
    warning: '#e3a940',
    danger: '#ef5f5f',
    info: '#4fb3d9',
    terminalBg: '#0a0c10',
  },
  radii: { sm: '6px', md: '10px', lg: '14px' },
  space: (n: number) => `${n * 4}px`,
  font: {
    body: "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif",
    mono: "'JetBrains Mono', 'SF Mono', Menlo, monospace",
  },
  shadow: '0 8px 24px rgba(0, 0, 0, 0.35)',
} as const;

export type AppTheme = typeof theme;
