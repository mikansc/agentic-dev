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
}

/** Linha flexível com gap, alinhamento e quebra de linha configuráveis. */
export const Row = styled.div<RowProps>`
  display: flex;
  align-items: ${({ $align = 'center' }) => $align};
  gap: ${({ $gap = 2, theme }) => theme.space($gap)};
  justify-content: ${({ $justify = 'flex-start' }) => $justify};
  flex-wrap: ${({ $wrap = true }) => ($wrap ? 'wrap' : 'nowrap')};
`;

/** Largura máxima do conteúdo centralizado das páginas. */
export const PAGE_MAX_WIDTH = 1000;

/**
 * Container central das páginas: limita o conteúdo a 1000px e o centraliza
 * na área de scroll, separando os blocos verticais com o gap do shell.
 */
export const PageContainer = styled.div`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(4)};
  width: 100%;
  max-width: ${PAGE_MAX_WIDTH}px;
  margin: 0 auto;
`;

export interface PanelProps {
  /** Quando informado, transforma o painel em flex-column com este gap (passos de 4px). */
  $gap?: number;
}

/** Superfície de painel com borda, raio e padding padrão do tema. */
export const Panel = styled.section<PanelProps>`
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  padding: ${({ theme }) => theme.space(4)};
  ${({ $gap, theme }) =>
    $gap !== undefined &&
    css`
      display: flex;
      flex-direction: column;
      gap: ${theme.space($gap)};
    `}
`;

const HeaderRoot = styled.header`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
`;

const PageTitle = styled.h1`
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

export interface PageHeaderProps {
  /** Título principal da página, renderizado em `h1` (20px / 700). */
  title: ReactNode;
  /** Texto de apoio opcional abaixo do título. */
  description?: ReactNode;
  /** Ações opcionais alinhadas à direita do título. */
  actions?: ReactNode;
  /** Link de retorno opcional, exibido acima do título. */
  backLink?: ReactNode;
}

/** Cabeçalho de página com `h1` no teto de 20px, descrição, ações e retorno. */
export function PageHeader({ title, description, actions, backLink }: PageHeaderProps) {
  return (
    <HeaderRoot>
      {backLink && <BackLink>{backLink}</BackLink>}
      <Row $justify="space-between" $align="flex-start">
        <TitleBlock>
          <PageTitle>{title}</PageTitle>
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
