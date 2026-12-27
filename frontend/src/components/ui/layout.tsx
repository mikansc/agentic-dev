import type { ReactNode } from 'react';
import styled, { css } from 'styled-components';

/** Converte um valor numérico de comprimento em pixels; strings passam intactas. */
function cssLength(value: string | number): string {
  return typeof value === 'number' ? `${value}px` : value;
}

export interface StackProps {
  /** Espaçamento vertical em passos de 4px (`theme.space`). Padrão: `3` (12px). */
  $gap?: number;
  /** Alinhamento no eixo transversal (`align-items`). Padrão: `stretch`. */
  $align?: string;
  /** Largura máxima da pilha; números são interpretados como pixels. */
  $maxWidth?: string | number;
  /** Largura mínima da pilha; números são interpretados como pixels. */
  $minWidth?: string | number;
  /** Fator de crescimento flexível quando usado dentro de um container flex. */
  $flex?: number | string;
  /** Altura mínima da pilha; números são interpretados como pixels. */
  $minHeight?: string | number;
}

/** Pilha vertical em flex-column usada para organizar blocos de conteúdo. */
export const Stack = styled.div<StackProps>`
  display: flex;
  flex-direction: column;
  gap: ${({ $gap = 3, theme }) => theme.space($gap)};
  align-items: ${({ $align = 'stretch' }) => $align};
  ${({ $maxWidth }) =>
    $maxWidth !== undefined &&
    css`
      max-width: ${cssLength($maxWidth)};
    `}
  ${({ $minWidth }) =>
    $minWidth !== undefined &&
    css`
      min-width: ${cssLength($minWidth)};
    `}
  ${({ $flex }) =>
    $flex !== undefined &&
    css`
      flex: ${$flex};
    `}
  ${({ $minHeight }) =>
    $minHeight !== undefined &&
    css`
      min-height: ${cssLength($minHeight)};
    `}
`;

export interface RowProps {
  /** Espaçamento horizontal em passos de 4px (`theme.space`). Padrão: `2` (8px). */
  $gap?: number;
  /** Alinhamento no eixo principal (`justify-content`). Padrão: `flex-start`. */
  $justify?: string;
  /** Alinhamento no eixo transversal (`align-items`). Padrão: `center`. */
  $align?: string;
  /** Permite quebra de linha. Padrão: `true`. */
  $wrap?: boolean;
  /** Largura mínima da linha; números são interpretados como pixels. */
  $minWidth?: string | number;
  /** Fator de crescimento flexível quando usado dentro de um container flex. */
  $flex?: number | string;
  /** Faz a linha ocupar 100% da largura disponível. */
  $fullWidth?: boolean;
  /** Usa `inline-flex` para compor chips e grupos inline dentro de blocos ou `<li>`. */
  $inline?: boolean;
}

/** Linha flexível com gap, alinhamento e quebra de linha configuráveis. */
export const Row = styled.div<RowProps>`
  display: ${({ $inline }) => ($inline ? 'inline-flex' : 'flex')};
  align-items: ${({ $align = 'center' }) => $align};
  gap: ${({ $gap = 2, theme }) => theme.space($gap)};
  justify-content: ${({ $justify = 'flex-start' }) => $justify};
  flex-wrap: ${({ $wrap = true }) => ($wrap ? 'wrap' : 'nowrap')};
  ${({ $minWidth }) =>
    $minWidth !== undefined &&
    css`
      min-width: ${cssLength($minWidth)};
    `}
  ${({ $flex }) =>
    $flex !== undefined &&
    css`
      flex: ${$flex};
    `}
  ${({ $fullWidth }) =>
    $fullWidth &&
    css`
      width: 100%;
    `}
`;

/** Largura máxima do conteúdo centralizado das páginas. */
export const PAGE_MAX_WIDTH = 1280;

/**
 * Container central das páginas: limita o conteúdo a 1280px e o centraliza
 * na área de scroll, separando os blocos verticais com o gap do shell.
 * Cresce para ocupar toda a altura disponível do `main` do app shell.
 */
export const PageContainer = styled.div`
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(4)};
  width: 100%;
  max-width: ${PAGE_MAX_WIDTH}px;
  margin: 0 auto;
`;

export interface PanelProps {
  /** Quando informado, transforma o painel em flex-column com este gap (passos de 4px). */
  $gap?: number;
  /** Alinhamento no eixo transversal (`align-items`); implica flex-column. */
  $align?: string;
  /** Largura do painel; números são interpretados como pixels. */
  $width?: string | number;
  /** Padding interno em passos de 4px (`theme.space`). Padrão: `4` (16px). */
  $padding?: number;
  /** Raio da borda: `sm` (6px) ou `md` (10px). Padrão: `md`. */
  $radius?: 'sm' | 'md';
}

/**
 * Superfície de painel com borda, raio e padding padrão do tema.
 *
 * `$padding` aceita passos de 4px de `theme.space` (padrão `4`) e `$radius`
 * escolhe entre `sm` e `md` (padrão `md`), ambos exclusivamente por tokens.
 * `$gap` ou `$align` transformam o painel em flex-column.
 */
export const Panel = styled.section<PanelProps>`
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ $radius = 'md', theme }) => theme.radii[$radius]};
  padding: ${({ $padding = 4, theme }) => theme.space($padding)};
  ${({ $gap, $align, theme }) =>
    ($gap !== undefined || $align !== undefined) &&
    css`
      display: flex;
      flex-direction: column;
      ${$gap !== undefined &&
      css`
        gap: ${theme.space($gap)};
      `}
      ${$align !== undefined &&
      css`
        align-items: ${$align};
      `}
    `}
  ${({ $width }) =>
    $width !== undefined &&
    css`
      width: ${cssLength($width)};
    `}
`;

export interface InsetCardProps {
  /** Adiciona hover de borda `primary` e `:focus-visible` para cards interativos. */
  $interactive?: boolean;
  /** Alinhamento dos itens no eixo transversal (`align-items`). */
  $align?: string;
  /** Largura do card; números são interpretados como pixels. */
  $width?: string | number;
  /** Altura mínima do card; números são interpretados como pixels. */
  $minHeight?: string | number;
  /** Direção do layout: `true` usa `row`; o padrão `false` usa `column`. */
  $row?: boolean;
  /** Espaçamento entre itens em passos de 4px (`theme.space`). Padrão: `1` (4px). */
  $gap?: number;
  /** Padding interno em passos de 4px (`theme.space`). Padrão: `3` (12px). */
  $padding?: number;
  /** Raio da borda: `sm` (6px) ou `md` (10px). Padrão: `md`. */
  $radius?: 'sm' | 'md';
  /** Token de fundo: `surface` ou `surfaceRaised`. Padrão: `surfaceRaised`. */
  $surface?: 'surface' | 'surfaceRaised';
  /** Card levantado (ex.: arrastado por toque): sombra `theme.shadow` e borda `primary`. */
  $lifted?: boolean;
}

/**
 * Bloco embutido com superfície elevada, borda e raio `md` por padrão.
 *
 * É polimórfico: renderiza `div` por padrão e aceita `as={Link}` para ser um
 * cartão-link sem duplicar o visual — a base herda a tinta do contexto e
 * remove o sublinhado global do link. `$interactive` acrescenta o contorno
 * `primary` no hover e o foco visível; `$align`, `$width` e `$minHeight`
 * normalizam alinhamento, largura e altura mínima (números em px). `$row`
 * troca o eixo principal para linha, enquanto `$gap` (padrão `1`), `$padding`
 * (padrão `3`), `$radius` (padrão `md`) e `$surface` (padrão `surfaceRaised`)
 * restringem as variações aos tokens do tema. `$lifted` destaca o card
 * levantado com a sombra `theme.shadow` e a borda `primary`.
 */
export const InsetCard = styled.div<InsetCardProps>`
  display: flex;
  flex-direction: ${({ $row = false }) => ($row ? 'row' : 'column')};
  gap: ${({ $gap = 1, theme }) => theme.space($gap)};
  padding: ${({ $padding = 3, theme }) => theme.space($padding)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ $radius = 'md', theme }) => theme.radii[$radius]};
  background: ${({ $surface = 'surfaceRaised', theme }) => theme.colors[$surface]};
  color: inherit;
  text-align: inherit;
  text-decoration: none;
  ${({ $align }) =>
    $align !== undefined &&
    css`
      align-items: ${$align};
    `}
  ${({ $width }) =>
    $width !== undefined &&
    css`
      width: ${cssLength($width)};
    `}
  ${({ $minHeight }) =>
    $minHeight !== undefined &&
    css`
      min-height: ${cssLength($minHeight)};
    `}
  ${({ $interactive, theme }) =>
    $interactive &&
    css`
      cursor: pointer;
      &:hover {
        border-color: ${theme.colors.primary};
      }
      &:focus-visible {
        outline: 2px solid ${theme.colors.primary};
        outline-offset: -2px;
      }
    `}
  ${({ $lifted, theme }) =>
    $lifted &&
    css`
      border-color: ${theme.colors.primary};
      box-shadow: ${theme.shadow};
    `}
`;

export interface DividedSectionProps {
  /** Espaçamento vertical entre os blocos em passos de 4px. Padrão: `3` (12px). */
  $gap?: number;
  /** Largura máxima da seção; números são interpretados como pixels. */
  $maxWidth?: string | number;
}

/**
 * Seção separada do conteúdo anterior por um divisor superior.
 *
 * Renderiza `<section>` em flex-column com `border-top` e `padding-top`
 * `space(3)` do tema. `$gap` controla o espaçamento interno (padrão `3`) e
 * `$maxWidth` limita a largura, aceitando pixels numéricos ou strings CSS.
 */
export const DividedSection = styled.section<DividedSectionProps>`
  display: flex;
  flex-direction: column;
  gap: ${({ $gap = 3, theme }) => theme.space($gap)};
  border-top: 1px solid ${({ theme }) => theme.colors.border};
  padding-top: ${({ theme }) => theme.space(3)};
  ${({ $maxWidth }) =>
    $maxWidth !== undefined &&
    css`
      max-width: ${cssLength($maxWidth)};
    `}
`;

interface HeaderRootProps {
  $bordered?: boolean;
}

const HeaderRoot = styled.header<HeaderRootProps>`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
  ${({ $bordered, theme }) =>
    $bordered &&
    css`
      border-bottom: 1px solid ${theme.colors.border};
      padding-bottom: ${theme.space(4)};
    `}
`;

/** Título principal de uma página: `h1` no teto de 20px. */
export const PageTitle = styled.h1`
  margin: 0;
  color: ${({ theme }) => theme.colors.text};
  font-size: ${({ theme }) => theme.fontSize['2xl']};
  font-weight: 700;
  line-height: 1.3;
`;

const TitleBlock = styled.div`
  min-width: 0;
`;

const Description = styled.p`
  margin: ${({ theme }) => theme.space(1)} 0 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.md};
  line-height: 1.5;
`;

const Actions = styled.div`
  display: flex;
  align-items: center;
  flex-shrink: 0;
  gap: ${({ theme }) => theme.space(2)};
`;

const BackLink = styled.div`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(1)};
  font-size: ${({ theme }) => theme.fontSize.sm};
`;

/** Conteúdo só para leitores de tela: sai do fluxo visual, mas continua na árvore de acessibilidade. */
export const VisuallyHidden = styled.span`
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
`;

export interface PageHeaderProps {
  /** Título principal da página, renderizado em `h1` (20px / 700). */
  title: ReactNode;
  /** Texto de apoio opcional abaixo do título. */
  description?: ReactNode;
  /** Ações opcionais alinhadas à direita do título. */
  actions?: ReactNode;
  /** Link de retorno opcional, exibido acima do título. */
  backLink?: ReactNode;
  /**
   * Editor opcional no lugar do título visível. O `h1` com o título atual continua na página, oculto
   * visualmente, para que a estrutura de títulos e a navegação por leitor de tela não mudem durante a edição.
   */
  editor?: ReactNode;
  /** Adiciona borda inferior e respiro de 16px ao cabeçalho. */
  $bordered?: boolean;
  /** Alinhamento no eixo transversal repassado à `Row` interna. Padrão: `flex-start`. */
  $align?: string;
}

/** Cabeçalho de página com `h1` no teto de 20px, descrição, ações e retorno. */
export function PageHeader({
  title,
  description,
  actions,
  backLink,
  editor,
  $bordered = false,
  $align = 'flex-start',
}: PageHeaderProps) {
  return (
    <HeaderRoot $bordered={$bordered}>
      {backLink && <BackLink>{backLink}</BackLink>}
      <Row $justify="space-between" $align={$align}>
        <TitleBlock>
          {editor ? (
            <>
              <VisuallyHidden as="h1">{title}</VisuallyHidden>
              {editor}
            </>
          ) : (
            <PageTitle>{title}</PageTitle>
          )}
          {description && <Description>{description}</Description>}
        </TitleBlock>
        {actions && <Actions>{actions}</Actions>}
      </Row>
    </HeaderRoot>
  );
}

const sectionTitleCss = css`
  margin: 0;
  color: ${({ theme }) => theme.colors.text};
  font-weight: 600;
  line-height: 1.4;
`;

const SectionTitleH2 = styled.h2`
  ${sectionTitleCss};
  font-size: ${({ theme }) => theme.fontSize.xl};
`;

const SectionTitleH3 = styled.h3`
  ${sectionTitleCss};
  font-size: ${({ theme }) => theme.fontSize.lg};
`;

interface SectionHeaderRootProps {
  $bordered?: boolean;
}

const SectionHeaderRoot = styled.header<SectionHeaderRootProps>`
  ${({ $bordered, theme }) =>
    $bordered &&
    css`
      border-bottom: 1px solid ${theme.colors.border};
      padding-bottom: ${theme.space(2)};
    `}
`;

export interface SectionHeaderProps {
  /** Título da seção, renderizado em `h2` (16px) ou `h3` (15px). */
  title: ReactNode;
  /** Nível do título: `2` para `h2` (padrão) ou `3` para `h3`. */
  level?: 2 | 3;
  /** Texto de apoio opcional abaixo do título. */
  description?: ReactNode;
  /** Ações opcionais alinhadas à direita do título. */
  actions?: ReactNode;
  /** Adiciona borda inferior e respiro ao cabeçalho. */
  $bordered?: boolean;
}

/** Cabeçalho de seção com nível configurável e borda inferior opcional. */
export function SectionHeader({ title, level = 2, description, actions, $bordered = false }: SectionHeaderProps) {
  const Heading = level === 3 ? SectionTitleH3 : SectionTitleH2;
  return (
    <SectionHeaderRoot $bordered={$bordered}>
      <Row $justify="space-between" $align="flex-start">
        <TitleBlock>
          <Heading>{title}</Heading>
          {description && <Description>{description}</Description>}
        </TitleBlock>
        {actions && <Actions>{actions}</Actions>}
      </Row>
    </SectionHeaderRoot>
  );
}
