import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { theme } from './theme';
import { GlobalStyles } from './GlobalStyles';

describe('GlobalStyles', () => {
  it('applies the monospace contract to code, pre, kbd and samp', () => {
    const sheet = new ServerStyleSheet();
    let css: string;
    try {
      renderToString(
        sheet.collectStyles(
          <ThemeProvider theme={theme}>
            <GlobalStyles />
          </ThemeProvider>,
        ),
      );
      css = sheet.getStyleTags();
    } finally {
      sheet.seal();
    }

    expect(css).toMatch(/code,\s*pre,\s*kbd,\s*samp\s*\{/);
    expect(css).toContain("font-family:'JetBrains Mono','SF Mono',Menlo,monospace");
    expect(css).toMatch(/font-size:12px/);
  });
});
