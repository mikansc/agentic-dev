import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render } from '@testing-library/react';
import { theme } from '../../styles/theme';
import { ErrorText, InlineCode, Muted, Text } from './typography';

/** Renderiza no servidor e devolve as tags `<style data-styled>` emitidas. */
function cssOf(ui: ReactElement) {
  const sheet = new ServerStyleSheet();
  try {
    renderToString(sheet.collectStyles(<ThemeProvider theme={theme}>{ui}</ThemeProvider>));
    return sheet.getStyleTags();
  } finally {
    sheet.seal();
  }
}

function renderWithTheme(ui: ReactElement) {
  return render(<ThemeProvider theme={theme}>{ui}</ThemeProvider>);
}

describe('typography primitives', () => {
  it('emits CSS inside style[data-styled] tags', () => {
    expect(cssOf(<Text>texto</Text>)).toContain('data-styled');
  });

  it('Text defaults to a 13px span in the primary ink color', () => {
    const css = cssOf(<Text>texto</Text>);
    expect(css).toContain('font-size:13px');
    expect(css).toContain('color:#e6e9ef');

    const { container } = renderWithTheme(<Text>texto</Text>);
    expect(container.firstElementChild?.tagName).toBe('SPAN');
  });

  it('Text supports the xs, sm, md and base sizes', () => {
    expect(cssOf(<Text $size="xs">texto</Text>)).toContain('font-size:11px');
    expect(cssOf(<Text $size="sm">texto</Text>)).toContain('font-size:12px');
    expect(cssOf(<Text $size="md">texto</Text>)).toContain('font-size:13px');
    expect(cssOf(<Text $size="base">texto</Text>)).toContain('font-size:14px');
  });

  it('Text only emits font-weight when $weight is provided', () => {
    expect(cssOf(<Text>texto</Text>)).not.toContain('font-weight');

    for (const weight of [400, 500, 600, 700] as const) {
      expect(cssOf(<Text $weight={weight}>texto</Text>)).toContain(`font-weight:${weight}`);
    }
  });

  it.each([
    ['default', '#e6e9ef'],
    ['muted', '#8b95a5'],
    ['primary', '#6c8cff'],
    ['info', '#4fb3d9'],
    ['success', '#3fbf7f'],
    ['warning', '#e3a940'],
    ['danger', '#ef5f5f'],
  ] as const)('Text maps $tone="%s" to %s', (tone, color) => {
    expect(cssOf(<Text $tone={tone}>texto</Text>)).toContain(`color:${color}`);
  });

  it('Text $mono uses the theme monospace family', () => {
    const css = cssOf(<Text $mono>SPEC-7</Text>);
    expect(css).toContain("font-family:'JetBrains Mono','SF Mono',Menlo,monospace");
    expect(css).toContain('font-size:13px');
  });

  it('Text $clamp truncates at two lines by default and accepts an explicit count', () => {
    const clamped = cssOf(<Text $clamp>descrição longa</Text>);
    expect(clamped).toContain('display:-webkit-box');
    expect(clamped).toContain('-webkit-box-orient:vertical');
    expect(clamped).toContain('-webkit-line-clamp:2');
    expect(clamped).toContain('overflow:hidden');

    const threeLines = cssOf(<Text $clamp={3}>descrição longa</Text>);
    expect(threeLines).toContain('-webkit-line-clamp:3');

    const unclamped = cssOf(<Text>descrição longa</Text>);
    expect(unclamped).not.toContain('-webkit-line-clamp');
  });

  it('Text $truncate collapses the text to a single ellipsized line', () => {
    const truncated = cssOf(<Text $truncate>descrição muito longa</Text>);
    expect(truncated).toContain('overflow:hidden');
    expect(truncated).toContain('text-overflow:ellipsis');
    expect(truncated).toContain('white-space:nowrap');
    expect(truncated).toContain('min-width:0');

    const plain = cssOf(<Text>descrição muito longa</Text>);
    expect(plain).not.toContain('text-overflow');
    expect(plain).not.toContain('white-space:nowrap');
  });

  it('Text $numeric aligns digits with tabular-nums and is opt-in', () => {
    const numeric = cssOf(<Text $numeric>1.234,56</Text>);
    expect(numeric).toContain('font-variant-numeric:tabular-nums');

    const plain = cssOf(<Text>1.234,56</Text>);
    expect(plain).not.toContain('font-variant-numeric');
  });

  it('Text forwards style props via CSS only, not DOM attributes', () => {
    const { container } = renderWithTheme(
      <Text
        $size="base"
        $tone="danger"
        $weight={600}
        $mono
        $clamp
        $truncate
        $numeric
        $flex={1}
        $whiteSpace="pre-wrap"
        $overflowWrap="anywhere"
        $align="center"
      >
        falhou
      </Text>,
    );
    const text = container.firstElementChild as HTMLElement;
    expect(text).not.toHaveAttribute('$size');
    expect(text).not.toHaveAttribute('$tone');
    expect(text).not.toHaveAttribute('$weight');
    expect(text).not.toHaveAttribute('$mono');
    expect(text).not.toHaveAttribute('$clamp');
    expect(text).not.toHaveAttribute('$truncate');
    expect(text).not.toHaveAttribute('$numeric');
    expect(text).not.toHaveAttribute('$flex');
    expect(text).not.toHaveAttribute('$whiteSpace');
    expect(text).not.toHaveAttribute('$overflowWrap');
    expect(text).not.toHaveAttribute('$align');
  });

  it('Text resets margin to 0 and supports $flex, $whiteSpace and $overflowWrap', () => {
    expect(cssOf(<Text as="p">parágrafo</Text>)).toContain('margin:0');
    const styled = cssOf(
      <Text $flex={1} $whiteSpace="pre-wrap" $overflowWrap="anywhere">
        conteúdo
      </Text>,
    );
    expect(styled).toContain('flex:1');
    expect(styled).toContain('white-space:pre-wrap');
    expect(styled).toContain('overflow-wrap:anywhere');
  });

  it('Text aligns horizontally only when $align is given', () => {
    expect(cssOf(<Text $align="center">centro</Text>)).toContain('text-align:center');
    expect(cssOf(<Text $align="right">direita</Text>)).toContain('text-align:right');
    expect(cssOf(<Text>herdado</Text>)).not.toContain('text-align');
  });

  it('Muted remains a 12px span in the muted text color', () => {
    const css = cssOf(<Muted>secundário</Muted>);
    expect(css).toContain('color:#8b95a5');
    expect(css).toContain('font-size:12px');

    const { container } = renderWithTheme(<Muted>secundário</Muted>);
    expect(container.firstElementChild?.tagName).toBe('SPAN');
  });

  it('InlineCode renders raised surface, small radius and monospace at 12px', () => {
    const css = cssOf(<InlineCode>npm test</InlineCode>);
    expect(css).toContain('background:#1c222b');
    expect(css).toContain('border-radius:6px');
    expect(css).toContain("font-family:'JetBrains Mono','SF Mono',Menlo,monospace");
    expect(css).toContain('font-size:12px');

    const { container } = renderWithTheme(<InlineCode>npm test</InlineCode>);
    expect(container.firstElementChild?.tagName).toBe('CODE');
  });

  it('InlineCode $breakAll breaks long words and is opt-in', () => {
    expect(cssOf(<InlineCode $breakAll>sha256:abcdef0123456789</InlineCode>)).toContain('word-break:break-all');

    const plain = cssOf(<InlineCode>sha256:abcdef0123456789</InlineCode>);
    expect(plain).not.toContain('word-break');

    const { container } = renderWithTheme(<InlineCode $breakAll>sha256</InlineCode>);
    expect(container.firstElementChild).not.toHaveAttribute('$breakAll');
  });

  it('ErrorText is a 13px danger paragraph with no margin', () => {
    const css = cssOf(<ErrorText>falhou</ErrorText>);
    expect(css).toContain('color:#ef5f5f');
    expect(css).toContain('font-size:13px');
    expect(css).toContain('margin:0');

    const { container } = renderWithTheme(<ErrorText>falhou</ErrorText>);
    expect(container.firstElementChild?.tagName).toBe('P');
  });
});
