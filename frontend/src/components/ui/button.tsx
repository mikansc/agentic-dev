import {
  forwardRef,
  useEffect,
  useRef,
  useState,
  type AnchorHTMLAttributes,
  type ButtonHTMLAttributes,
  type ComponentPropsWithoutRef,
  type ElementType,
  type ReactElement,
  type Ref,
} from 'react';
import { Link, useInRouterContext } from 'react-router';
import styled, { css } from 'styled-components';
import { ErrorText } from './typography';

/** Variante visual de `Button`/`ButtonLink`. */
export type ButtonVariant = 'primary' | 'ghost' | 'danger';

/** Tamanho de `Button`/`ButtonLink`: `sm` compacto, `md` padrão e `icon` quadrado. */
export type ButtonSize = 'sm' | 'md' | 'icon';

/** Props puramente de estilo compartilhadas por `Button` e `ButtonLink`. */
export interface ButtonStyleProps {
  /** Variante visual; `primary` usa o azul da marca. Padrão: superfície elevada. */
  $variant?: ButtonVariant;
  /** Tamanho do controle. Padrão: `md` (padding 6px 12px, 14px). */
  $size?: ButtonSize;
  /** Ocupa 100% da largura disponível. Padrão: `false`. */
  $block?: boolean;
}

/**
 * Estilos compartilhados por `Button` e `ButtonLink`.
 *
 * A base define `color` e `text-decoration: none` para que um `<Button as="a">`
 * não herde o azul e o sublinhado de `GlobalStyles`. Use este helper ao criar
 * novos controles que devam parecer botões.
 */
export const buttonStyles = css<ButtonStyleProps>`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: ${({ theme }) => theme.space(1.5)};
  padding: ${({ theme }) => `${theme.space(1.5)} ${theme.space(3)}`};
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  text-decoration: none;
  cursor: pointer;
  transition: border-color ${({ theme }) => theme.transition.fast}, background ${({ theme }) => theme.transition.fast};
  &:hover:not(:disabled) { border-color: ${({ theme }) => theme.colors.primary}; }
  &:disabled { opacity: 0.5; cursor: not-allowed; }
  ${({ $size = 'md', theme }) => {
    if ($size === 'sm') {
      return css`
        gap: ${theme.space(1)};
        padding: ${theme.space(0.5)} ${theme.space(2)};
        font-size: ${theme.fontSize.sm};
      `;
    }
    if ($size === 'icon') {
      return css`
        gap: 0;
        width: 28px;
        height: 28px;
        padding: 0;
      `;
    }
    return css`
      font-size: ${theme.fontSize.base};
    `;
  }}
  ${({ $block }) =>
    $block &&
    css`
      width: 100%;
    `}
  ${({ $variant, theme }) =>
    $variant === 'primary' &&
    css`
      background: ${theme.colors.primary};
      border-color: ${theme.colors.primary};
      color: ${theme.colors.onPrimary};
      font-weight: 600;
    `}
  ${({ $variant, theme }) =>
    $variant === 'ghost' &&
    css`
      background: transparent;
      border-color: transparent;
      color: ${theme.colors.textMuted};
      &:hover:not(:disabled) { color: ${theme.colors.text}; }
    `}
  ${({ $variant, theme }) =>
    $variant === 'danger' &&
    css`
      color: ${theme.colors.danger};
      &:hover:not(:disabled) { border-color: ${theme.colors.danger}; }
    `}
`;

/**
 * Botão nativo com variantes e tamanhos do Design System.
 *
 * Aceita polimorfismo (`as="a"`, `as={Link}`): o visual permanece o mesmo e o
 * texto usa `theme.colors.text` em vez do azul de link global.
 */
export const Button = styled.button<ButtonStyleProps>`${buttonStyles}`;

/**
 * Link do `react-router` com a aparência exata de `Button`.
 *
 * Deve ser usado dentro de um Router; para destinos que podem estar fora dele,
 * prefira `SmartLink`.
 */
export const ButtonLink = styled(Link)<ButtonStyleProps>`${buttonStyles}`;

/** Props de `SmartLink`; `to` e `href` são aliases e `external` força o modo. */
export interface SmartLinkProps extends Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'> {
  /** Destino de rota interna (alias de `href`). Quando ambos existem, `to` vence. */
  to?: string;
  /** Destino do link; `http(s):` e `mailto:` são detectados como externos. */
  href?: string;
  /**
   * Força o modo do link, ignorando a detecção pela URL: `true` abre em nova aba,
   * `false` renderiza como link interno.
   */
  external?: boolean;
  /** Estado do histórico enviado na navegação; só vale para rotas internas. */
  state?: unknown;
}

const EXTERNAL_URL = /^(https?:|mailto:)/i;

/**
 * Link que decide sozinho entre `Link` do Router e `<a>`.
 *
 * URLs externas (`http(s):` ou `mailto:`) abrem em nova aba com
 * `rel="noopener noreferrer"`. Rotas internas usam `Link` quando há um Router;
 * fora dele, caem em `<a href>` para que componentes isolados não quebrem.
 */
export function SmartLink({ to, href, external, state, children, ...rest }: SmartLinkProps) {
  const inRouter = useInRouterContext();
  const destination = to ?? href ?? '';
  const isExternal = external ?? EXTERNAL_URL.test(destination);

  if (isExternal) {
    return (
      <a {...rest} href={destination} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    );
  }

  if (inRouter) {
    return (
      <Link to={destination} state={state} {...rest}>
        {children}
      </Link>
    );
  }

  return (
    <a {...rest} href={destination}>
      {children}
    </a>
  );
}

/** Cor do texto de `IconLink`. */
export type IconLinkTone = 'primary' | 'muted';

/** Tamanho do texto de `IconLink`: `sm` (12px) ou `md` (14px). */
export type IconLinkSize = 'sm' | 'md';

/** Props puramente de estilo de `IconLink`. */
export interface IconLinkStyleProps {
  /** Cor do texto; `muted` usa `textMuted`. Padrão: `primary`. */
  $tone?: IconLinkTone;
  /** Tamanho do texto. Padrão: `sm` (12px). */
  $size?: IconLinkSize;
}

/**
 * Link de ação com ícone, alinhado em linha.
 *
 * Reaproveita `SmartLink` — rotas internas usam `Link` quando há Router,
 * URLs externas abrem em nova aba e `mailto:` é tratado como externo — e
 * remove o sublinhado global. O ícone fica ao lado do texto com `gap` de 4px
 * (`theme.space(1)`) e o texto usa a cor do tom informado.
 */
export const IconLink = styled(SmartLink)<IconLinkStyleProps>`
  display: inline-flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(1)};
  text-decoration: none;
  color: ${({ theme, $tone = 'primary' }) =>
    $tone === 'muted' ? theme.colors.textMuted : theme.colors.primary};
  font-size: ${({ theme, $size = 'sm' }) =>
    $size === 'md' ? theme.fontSize.base : theme.fontSize.sm};
`;

const dragHandleStyles = css`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: ${({ theme }) => theme.space(0.5)};
  border: 0;
  background: transparent;
  color: ${({ theme }) => theme.colors.textMuted};
  cursor: grab;
  touch-action: none;
  &[aria-disabled='true'] {
    cursor: not-allowed;
    opacity: 0.5;
  }
`;

/** Props de `DragHandle`; o polimorfismo fica limitado a `button` ou `span`. */
export interface DragHandleProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'type'> {
  /** Elemento renderizado; use `span` dentro de outro controle interativo. Padrão: `button`. */
  as?: 'button' | 'span';
  /** Tipo do botão; só é aplicado quando renderizado como `button`. Padrão: `button`. */
  type?: 'button' | 'submit' | 'reset';
}

const DragHandleRoot = styled.button`${dragHandleStyles}`;

/**
 * Alça de arraste para `dnd-kit`.
 *
 * Repassa todas as props e listeners (`attributes` e `listeners` do
 * `useSortable`) ao elemento raiz. Renderiza `button` por padrão — com
 * `type="button"` para não submeter formulários — e aceita `as="span"` quando
 * precisar ficar dentro de outro controle interativo; nesse caso o `type` não
 * é aplicado ao DOM. O estado desabilitado é exposto pelo consumidor via
 * `aria-disabled="true"`, que aplica `cursor: not-allowed` e `opacity: 0.5`.
 */
export const DragHandle = forwardRef<HTMLButtonElement, DragHandleProps>(function DragHandle(
  { as = 'button', type, ...rest },
  ref,
) {
  return (
    <DragHandleRoot ref={ref} as={as} type={as === 'button' ? (type ?? 'button') : undefined} {...rest} />
  );
});

/** Cor do texto de `ResetButton`; `inherit` herda a cor do contêiner. */
export type ResetButtonTone = 'inherit' | 'primary' | 'muted';

/** Props puramente de estilo de `ResetButton`. */
export interface ResetButtonStyleProps {
  /** Cor do texto. Padrão: `inherit`. */
  $tone?: ResetButtonTone;
}

/**
 * Props de `ResetButton`, polimórficas em `as`.
 *
 * O `type` fica limitado aos valores nativos e só chega ao DOM quando o
 * elemento renderizado é um `button`; `as="a"` mantém `href`, e `as={Link}`
 * mantém as props do componente.
 */
export type ResetButtonProps<As extends ElementType = 'button'> = ResetButtonStyleProps &
  Omit<ComponentPropsWithoutRef<As>, 'type'> & {
    /** Elemento ou componente renderizado. Padrão: `button`. */
    as?: As;
    /** Tipo do botão; só é aplicado quando renderizado como `button`. Padrão: `button`. */
    type?: 'button' | 'submit' | 'reset';
  };

const ResetButtonRoot = styled.button<ResetButtonStyleProps>`
  padding: 0;
  border: 0;
  background: transparent;
  font: inherit;
  color: ${({ theme, $tone = 'inherit' }) => {
    if ($tone === 'primary') return theme.colors.primary;
    if ($tone === 'muted') return theme.colors.textMuted;
    return 'inherit';
  }};
  cursor: pointer;
  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: 2px;
  }
`;

/**
 * Botão sem o chrome nativo, para controles que já trazem o próprio visual.
 *
 * Remove borda, padding e fundo do `<button>`, herda a tipografia e mantém o
 * foco visível em `primary`. Aceita `as` para renderizar como outro elemento ou
 * componente (ex.: `a` ou `Link`) sem aplicar o `type` padrão nesse caso.
 */
function ResetButtonImpl({ as, type, ...rest }: ResetButtonProps, ref: Ref<HTMLButtonElement>) {
  const isButton = as === undefined || as === 'button';
  return (
    <ResetButtonRoot
      ref={ref}
      as={as}
      type={isButton ? (type ?? 'button') : undefined}
      {...(rest as Record<string, unknown>)}
    />
  );
}

/**
 * Botão sem o chrome nativo; aceita `as` com props do elemento escolhido
 * (ex.: `as="a"` mantém `href` e `as={Link}` mantém `to`).
 */
export const ResetButton = forwardRef(ResetButtonImpl) as <As extends ElementType = 'button'>(
  props: ResetButtonProps<As> & { ref?: Ref<HTMLButtonElement> },
) => ReactElement | null;

/** Quanto tempo o feedback de cópia permanece antes de voltar ao estado inicial. */
export const COPY_FEEDBACK_MS = 2000;

/** Mensagem anunciada quando o clipboard está indisponível ou nega a escrita. */
export const COPY_ERROR_MESSAGE = 'Não foi possível copiar. Copie manualmente.';

const VisuallyHidden = styled.span`
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
`;

export interface CopyButtonProps {
  /** Conteúdo exato enviado ao clipboard. */
  value: string;
  /** Texto do botão no estado inicial. Padrão: `Copiar`. */
  label?: string;
  /** Texto do botão durante o feedback de sucesso. Padrão: `Copiado!`. */
  copiedLabel?: string;
  /** Nome acessível do botão; útil quando o texto visível não descreve o alvo. */
  ariaLabel?: string;
  /** Tamanho do botão. Padrão: `md`. */
  size?: ButtonSize;
  /** Variante visual do botão. Padrão: superfície elevada. */
  variant?: ButtonVariant;
}

/**
 * Botão que copia `value` para o clipboard e anuncia o resultado.
 *
 * Usa `navigator.clipboard.writeText` em `try/catch`, tolera a ausência da API
 * e volta ao estado inicial após `COPY_FEEDBACK_MS`. O timer é limpo no unmount,
 * e o resultado (sucesso ou erro) é anunciado em uma região `role="status"`.
 */
export function CopyButton({
  value,
  label = 'Copiar',
  copiedLabel = 'Copiado!',
  ariaLabel,
  size = 'md',
  variant,
}: CopyButtonProps) {
  const [state, setState] = useState<'idle' | 'copied' | 'error'>('idle');
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (timer.current !== null) clearTimeout(timer.current);
    },
    [],
  );

  async function copy() {
    if (timer.current !== null) clearTimeout(timer.current);
    let next: 'copied' | 'error' = 'error';
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(value);
        next = 'copied';
      } catch {
        next = 'error';
      }
    }
    setState(next);
    timer.current = setTimeout(() => {
      setState('idle');
      timer.current = null;
    }, COPY_FEEDBACK_MS);
  }

  return (
    <>
      <Button type="button" $size={size} $variant={variant} aria-label={ariaLabel} onClick={() => void copy()}>
        {state === 'copied' ? copiedLabel : label}
      </Button>
      {state === 'copied' && <VisuallyHidden role="status">{copiedLabel}</VisuallyHidden>}
      {state === 'error' && <ErrorText role="status">{COPY_ERROR_MESSAGE}</ErrorText>}
    </>
  );
}

const CopyableCodeRoot = styled.div`
  display: flex;
  align-items: flex-start;
  gap: ${({ theme }) => theme.space(2)};
  padding: ${({ theme }) => theme.space(2)};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
`;

const CodeBlock = styled.pre`
  flex: 1;
  min-width: 0;
  margin: 0;
  overflow-x: auto;
  white-space: pre-wrap;
  word-break: break-word;
  color: ${({ theme }) => theme.colors.text};
  font-family: ${({ theme }) => theme.font.mono};
  font-size: ${({ theme }) => theme.fontSize.sm};
  line-height: 1.6;
`;

export interface CopyableCodeProps {
  /** Conteúdo exibido no bloco monoespaçado e copiado pelo botão. */
  value: string;
  /** Texto do botão no estado inicial. Padrão: `Copiar`. */
  label?: string;
  /** Texto do botão durante o feedback de sucesso. Padrão: `Copiado!`. */
  copiedLabel?: string;
  /** Nome acessível do botão. Padrão: `Copiar código`. */
  ariaLabel?: string;
}

/**
 * Bloco monoespaçado com botão de cópia integrado.
 *
 * Exibe `value` como texto literal e copia exatamente o mesmo conteúdo, sem
 * reformatação ou remoção de espaços.
 */
export function CopyableCode({ value, label, copiedLabel, ariaLabel }: CopyableCodeProps) {
  return (
    <CopyableCodeRoot>
      <CodeBlock>{value}</CodeBlock>
      <CopyButton
        value={value}
        label={label}
        copiedLabel={copiedLabel}
        ariaLabel={ariaLabel ?? 'Copiar código'}
        size="sm"
        variant="ghost"
      />
    </CopyableCodeRoot>
  );
}
