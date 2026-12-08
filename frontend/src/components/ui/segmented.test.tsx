import { useState, type ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { theme } from '../../styles/theme';
import { SegmentedControl, type SegmentedOption } from './segmented';

const OPTIONS: readonly SegmentedOption[] = [
  { value: 'custo', label: 'Custo' },
  { value: 'tokens', label: 'Tokens' },
  { value: 'chamadas', label: 'Chamadas' },
];

function cssOf(ui: ReactElement) {
  const sheet = new ServerStyleSheet();
  try {
    renderToString(sheet.collectStyles(<ThemeProvider theme={theme}>{ui}</ThemeProvider>));
    return sheet.getStyleTags();
  } finally {
    sheet.seal();
  }
}

function Harness({
  options = OPTIONS,
  initial = 'custo',
  onChange,
}: {
  options?: readonly SegmentedOption[];
  initial?: string;
  onChange?: (value: string) => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <ThemeProvider theme={theme}>
      <SegmentedControl
        options={options}
        value={value}
        onChange={(next) => {
          setValue(next);
          onChange?.(next);
        }}
        aria-label="Métrica"
      />
    </ThemeProvider>
  );
}

describe('SegmentedControl', () => {
  it('uses the recessed container and the primaryMuted active state', () => {
    const css = cssOf(<SegmentedControl options={OPTIONS} value="custo" onChange={() => {}} aria-label="Métrica" />);
    expect(css).toContain('border:1px solid #272f3a');
    expect(css).toContain('border-radius:6px');
    expect(css).toContain('background:#0d1015');
    expect(css).toContain('background:rgba(108, 140, 255, 0.14)');
    expect(css).toContain('border-color:#6c8cff');
    expect(css).not.toContain('background:#6c8cff');
  });

  it('exposes a radiogroup with radios and roving tabIndex', async () => {
    const user = userEvent.setup();
    render(<Harness />);

    expect(screen.getByRole('radiogroup', { name: 'Métrica' })).toBeInTheDocument();
    const radios = screen.getAllByRole('radio');
    expect(radios).toHaveLength(3);

    const custo = screen.getByRole('radio', { name: 'Custo' });
    const tokens = screen.getByRole('radio', { name: 'Tokens' });
    expect(custo).toHaveAttribute('aria-checked', 'true');
    expect(tokens).toHaveAttribute('aria-checked', 'false');
    expect(custo).toHaveAttribute('tabindex', '0');
    expect(tokens).toHaveAttribute('tabindex', '-1');

    await user.click(tokens);

    expect(tokens).toHaveAttribute('aria-checked', 'true');
    expect(tokens).toHaveAttribute('tabindex', '0');
    expect(custo).toHaveAttribute('tabindex', '-1');
  });

  it('navigates with ArrowRight and ArrowLeft, wrapping around', async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const custo = screen.getByRole('radio', { name: 'Custo' });
    const tokens = screen.getByRole('radio', { name: 'Tokens' });
    const chamadas = screen.getByRole('radio', { name: 'Chamadas' });

    await user.click(custo);
    await user.keyboard('{ArrowRight}');
    expect(tokens).toHaveAttribute('aria-checked', 'true');
    expect(tokens).toHaveFocus();

    await user.keyboard('{ArrowRight}');
    expect(chamadas).toHaveAttribute('aria-checked', 'true');

    await user.keyboard('{ArrowRight}');
    expect(custo).toHaveAttribute('aria-checked', 'true');
    expect(custo).toHaveFocus();

    await user.keyboard('{ArrowLeft}');
    expect(chamadas).toHaveAttribute('aria-checked', 'true');
    expect(chamadas).toHaveFocus();
  });

  it('reports clicks through onChange', async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    await user.click(screen.getByRole('radio', { name: 'Tokens' }));

    expect(onChange).toHaveBeenCalledWith('tokens');
  });

  it('skips disabled options during keyboard navigation', async () => {
    const user = userEvent.setup();
    const options: readonly SegmentedOption[] = [
      { value: 'a', label: 'A' },
      { value: 'b', label: 'B', disabled: true },
      { value: 'c', label: 'C' },
    ];
    render(<Harness options={options} initial="a" />);
    const a = screen.getByRole('radio', { name: 'A' });
    const b = screen.getByRole('radio', { name: 'B' });
    const c = screen.getByRole('radio', { name: 'C' });

    expect(b).toBeDisabled();
    expect(b).toHaveAttribute('tabindex', '-1');
    expect(a).toHaveAttribute('tabindex', '0');

    await user.click(a);
    await user.keyboard('{ArrowRight}');

    expect(c).toHaveAttribute('aria-checked', 'true');
    expect(c).toHaveFocus();
    expect(b).toHaveAttribute('aria-checked', 'false');
  });
});
