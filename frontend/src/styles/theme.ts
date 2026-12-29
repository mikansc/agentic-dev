/**
 * Breakpoints responsivos das páginas, em pixels (D2, D7).
 *
 * Mantém os cinco cortes usados pelo produto: `xs` (520px), `sm` (640px),
 * `md` (720px), `lg` (900px) e `xl` (1100px).
 */
const breakpoints = { xs: 520, sm: 640, md: 720, lg: 900, xl: 1100 } as const;

/** Chave de breakpoint aceita por `down()` e `up()`. */
export type Breakpoint = keyof typeof breakpoints;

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
    onPrimary: '#0d1015',
    backdrop: 'rgba(0, 0, 0, 0.55)',
    success: '#3fbf7f',
    warning: '#e3a940',
    danger: '#ef5f5f',
    info: '#4fb3d9',
    terminalBg: '#0a0c10',
    // Cores categóricas dos tipos de card (D8/D10): ficam fora de primary e das cores
    // operacionais, que continuam reservadas a estado do sistema pela Semantic Signal Rule.
    // Cada par texto/fundo é isolado da superfície para o tema claro trocar só estes tokens.
    cardType: {
      task: { text: '#b8c2d0', background: 'rgba(184, 194, 208, 0.14)' },
      epic: { text: '#c4b5fd', background: 'rgba(196, 181, 253, 0.16)' },
      bug: { text: '#f0abfc', background: 'rgba(240, 171, 252, 0.16)' },
      study: { text: '#5eead4', background: 'rgba(94, 234, 212, 0.16)' },
    },
    // Paleta fixa de 8 cores categóricas das tags de agentes (D2): a chave é o valor gravado pela API
    // (`TAG_COLORS` em `backend/app/schemas/agent_tags.py`). Tons claros de alto contraste, fora de `primary`
    // (Blueprint Cobalt), das cores operacionais e das cores de `cardType`.
    agentTag: {
      slate: { label: 'Ardósia', text: '#cbd5e1', background: 'rgba(203, 213, 225, 0.1)' },
      violet: { label: 'Violeta', text: '#d8b4fe', background: 'rgba(216, 180, 254, 0.1)' },
      indigo: { label: 'Índigo', text: '#c7d2fe', background: 'rgba(199, 210, 254, 0.1)' },
      teal: { label: 'Turquesa', text: '#99f6e4', background: 'rgba(153, 246, 228, 0.1)' },
      pink: { label: 'Rosa', text: '#f9a8d4', background: 'rgba(249, 168, 212, 0.1)' },
      fuchsia: { label: 'Fúcsia', text: '#f5d0fe', background: 'rgba(245, 208, 254, 0.1)' },
      coral: { label: 'Coral', text: '#ffb4a2', background: 'rgba(255, 180, 162, 0.1)' },
      lime: { label: 'Lima', text: '#d9f99d', background: 'rgba(217, 249, 157, 0.1)' },
    },
  },
  radii: { sm: '6px', md: '10px', lg: '14px', pill: '999px', full: '50%' },
  breakpoints,
  /** Altura mínima de um alvo de toque (RNF-03): a dos controles que o dedo precisa acertar em telas pequenas. */
  touchTarget: '44px',
  space: (n: number) => `${n * 4}px`,
  fontSize: {
    '2xs': '10px',
    xs: '11px',
    sm: '12px',
    md: '13px',
    base: '14px',
    lg: '15px',
    xl: '16px',
    '2xl': '20px',
  },
  zIndex: { navbar: 30, dropdown: 40, modal: 50, toast: 60, tooltip: 70 },
  transition: { fast: '150ms ease' },
  chart: {
    // Rampa tonal de Blueprint Cobalt para séries categóricas: as cores
    // operacionais (info/success/warning/danger) ficam reservadas a estados
    // do sistema, conforme a Semantic Signal Rule.
    series: ['#6c8cff', '#b8c6ff', '#4a5fbd', '#93a8ff', '#3a4a8f', '#d6ddff'],
    other: '#8b95a5',
  },
  font: {
    body: "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif",
    mono: "'JetBrains Mono', 'SF Mono', Menlo, monospace",
  },
  shadow: '0 8px 24px rgba(0, 0, 0, 0.35)',
} as const;

export type AppTheme = typeof theme;

/**
 * At-rule de largura máxima para um breakpoint do tema.
 *
 * Devolve a media query completa (`@media (max-width: Npx)`) para interpolar
 * em styled-components como `${down('sm')}`.
 */
export function down(breakpoint: Breakpoint): string {
  return `@media ${maxWidthQuery(breakpoint)}`;
}

/**
 * Media query de largura máxima para um breakpoint do tema, sem o `@media`.
 *
 * Para `window.matchMedia` (ver `useMediaQuery`), de modo que o JS e o CSS mudem na mesma largura que
 * `down(breakpoint)`.
 */
export function maxWidthQuery(breakpoint: Breakpoint): string {
  return `(max-width: ${breakpoints[breakpoint]}px)`;
}

/**
 * At-rule de largura mínima para um breakpoint do tema.
 *
 * Devolve a media query completa (`@media (min-width: Npx)`) para interpolar
 * em styled-components como `${up('lg')}`.
 */
export function up(breakpoint: Breakpoint): string {
  return `@media (min-width: ${breakpoints[breakpoint]}px)`;
}
