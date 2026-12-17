import type { Board, FlexLayout, Shape, Stroke, Text } from '@penpot/plugin-types';
import type { IconsFile, Patch, SpecComponent, SpecNode, SpecModule, TokensFile } from './types';

type Tokens = Record<string, unknown>;

const yieldToUI = (): Promise<void> => new Promise((resolve) => setTimeout(resolve, 0));

export function flattenTokens(tokens: TokensFile): Tokens {
  const flat: Tokens = {};
  for (const entries of Object.values(tokens)) {
    for (const [name, token] of Object.entries(entries)) flat[name] = token.$value;
  }
  return flat;
}

function resolve(value: unknown, tokens: Tokens): unknown {
  if (typeof value !== 'string') return value;
  const match = value.match(/^\{(.+)\}$/);
  if (!match) return value;
  return tokens[match[1]] ?? value;
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function toPixels(value: unknown): number | undefined {
  if (typeof value === 'number') return value;
  if (typeof value === 'string') {
    const parsed = parseFloat(value);
    return Number.isNaN(parsed) ? undefined : parsed;
  }
  return undefined;
}

function mapAlign(value: string | undefined): FlexLayout['alignItems'] {
  if (value === 'center' || value === 'stretch') return value;
  if (value === 'end' || value === 'flex-end') return 'end';
  return 'start';
}

function mapJustify(value: string | undefined): FlexLayout['justifyContent'] {
  if (value === 'center') return 'center';
  if (value === 'end' || value === 'flex-end') return 'end';
  if (value === 'between' || value === 'space-between') return 'space-between';
  if (value === 'around' || value === 'space-around') return 'space-around';
  return 'start';
}

function mapStrokeAlign(value: string | undefined): NonNullable<Stroke['strokeAlignment']> {
  if (value === 'inside' || value === 'inner') return 'inner';
  if (value === 'outside' || value === 'outer') return 'outer';
  return 'center';
}

function parseColor(value: string): { color: string; opacity?: number } {
  const match = value.trim().match(/^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$/i);
  if (!match) return { color: value.trim() };
  const channel = (raw: string) => Math.round(Number(raw)).toString(16).padStart(2, '0');
  return {
    color: `#${channel(match[1])}${channel(match[2])}${channel(match[3])}`,
    opacity: match[4] !== undefined ? Number(match[4]) : 1,
  };
}

function applyFill(shape: Shape, color: unknown, opacity?: number): void {
  if (color === undefined || color === null) return;
  if (color === 'transparent') {
    shape.fills = [];
    return;
  }
  const parsed = parseColor(String(color));
  shape.fills = [{ fillColor: parsed.color, fillOpacity: (opacity ?? 1) * (parsed.opacity ?? 1) }];
}

function applyStroke(shape: Shape, style: SpecNode['style'], tokens: Tokens): void {
  const stroke = style?.stroke;
  if (!stroke?.color || stroke.color === 'transparent') {
    shape.strokes = [];
    return;
  }
  const parsed = parseColor(String(resolve(stroke.color, tokens)));
  shape.strokes = [
    {
      strokeColor: parsed.color,
      strokeOpacity: parsed.opacity ?? 1,
      strokeWidth: stroke.width ?? 1,
      strokeAlignment: mapStrokeAlign(stroke.align),
      strokeStyle: stroke.style === 'dashed' ? 'dashed' : 'solid',
    },
  ];
}

function applyStyle(shape: Shape, style: SpecNode['style'], tokens: Tokens): void {
  if (!style) return;
  applyFill(shape, resolve(style.fill, tokens), style.fillOpacity);
  applyStroke(shape, style, tokens);
  if (style.radius) {
    const radius = toPixels(resolve(style.radius, tokens));
    if (radius !== undefined) shape.borderRadius = radius;
  }
  if (style.opacity !== undefined) shape.opacity = style.opacity;
}

function applySizing(
  target: { horizontalSizing?: 'auto' | 'fill' | 'fix'; verticalSizing?: 'auto' | 'fill' | 'fix' },
  layout: SpecNode['layout'],
  tokens: Tokens,
  allowFill: boolean,
): void {
  if (!layout) return;
  const width = resolve(layout.width, tokens);
  const height = resolve(layout.height, tokens);
  if (width === 'fill') target.horizontalSizing = allowFill ? 'fill' : 'auto';
  else if (width === 'hug') target.horizontalSizing = 'auto';
  else if (toPixels(width) !== undefined) target.horizontalSizing = 'fix';
  if (height === 'fill') target.verticalSizing = allowFill ? 'fill' : 'auto';
  else if (height === 'hug') target.verticalSizing = 'auto';
  else if (toPixels(height) !== undefined) target.verticalSizing = 'fix';
}

function fontFamilyName(value: string): string {
  return value.split(',')[0].trim().replace(/^['"]|['"]$/g, '');
}

function buildText(node: SpecNode, tokens: Tokens): Text | null {
  const text = penpot.createText(node.text?.characters ?? '');
  if (!text) return null;
  text.name = node.name;
  text.growType = 'auto-width';
  const style = node.text?.style;
  if (style?.fontFamily) text.fontFamily = fontFamilyName(String(resolve(style.fontFamily, tokens)));
  if (style?.fontSize) {
    const size = toPixels(resolve(style.fontSize, tokens));
    if (size !== undefined) text.fontSize = String(size);
  }
  if (style?.fontWeight) text.fontWeight = String(style.fontWeight);
  if (style?.lineHeight) text.lineHeight = String(style.lineHeight);
  if (style?.color) {
    const parsed = parseColor(String(resolve(style.color, tokens)));
    text.fills = [{ fillColor: parsed.color, fillOpacity: parsed.opacity ?? 1 }];
  }
  return text;
}

function buildNode(node: SpecNode, tokens: Tokens, icons: IconsFile): Shape | null {
  if (node.type === 'text') return buildText(node, tokens);

  if (node.type === 'rect') {
    const rect = penpot.createRectangle();
    rect.name = node.name;
    applyStyle(rect, node.style, tokens);
    const width = toPixels(resolve(node.layout?.width, tokens));
    const height = toPixels(resolve(node.layout?.height, tokens));
    if (width && height) rect.resize(width, height);
    return rect;
  }

  if (node.type === 'icon') {
    const icon = node.icon?.ref ? icons.icons[node.icon.ref] : undefined;
    if (!icon) return null;
    const group = penpot.createShapeFromSvg(icon.svg);
    if (!group) return null;
    group.name = node.name;
    const size = toPixels(resolve(node.icon?.size, tokens)) ?? 24;
    group.resize(size, size);
    if (node.icon?.color) applyFill(group, resolve(node.icon.color, tokens));
    return group;
  }

  const board = penpot.createBoard();
  board.name = node.name;
  if (node.type === 'slot') {
    board.resize(80, 24);
    board.fills = [];
    return board;
  }

  const layout = node.layout;
  let flex: FlexLayout | null = null;
  if (layout?.mode && layout.mode !== 'none') {
    flex = board.addFlexLayout();
    flex.dir = layout.mode === 'horizontal' ? 'row' : 'column';
    const gap = toPixels(resolve(layout.gap, tokens)) ?? 0;
    flex.rowGap = gap;
    flex.columnGap = gap;
    flex.alignItems = mapAlign(layout.align);
    flex.justifyContent = mapJustify(layout.justify);
    const padding = layout.padding;
    const pads = Array.isArray(padding)
      ? padding.map((p) => toPixels(resolve(p, tokens)) ?? 0)
      : [toPixels(resolve(padding, tokens)) ?? 0];
    flex.verticalPadding = pads[0] ?? 0;
    flex.horizontalPadding = pads[1] ?? pads[0] ?? 0;
  }
  applyStyle(board, node.style, tokens);
  applySizing(flex ?? board, layout, tokens, flex !== null);
  for (const child of node.children ?? []) {
    if (child.hidden) continue;
    const childShape = buildNode(child, tokens, icons);
    if (childShape) board.appendChild(childShape);
  }
  return board;
}

function cartesian(axes: SpecComponent['axes']): Array<Record<string, string>> {
  if (!axes || axes.length === 0) return [{}];
  return axes.reduce<Array<Record<string, string>>>(
    (acc, axis) => acc.flatMap((combo) => axis.values.map((value) => ({ ...combo, [axis.name]: value }))),
    [{}],
  );
}

function findNode(node: SpecNode, name: string): SpecNode | null {
  if (node.name === name) return node;
  for (const child of node.children ?? []) {
    const found = findNode(child, name);
    if (found) return found;
  }
  return null;
}

function applyPatch(node: SpecNode, patch: Patch): void {
  if (patch.layout) node.layout = { ...node.layout, ...patch.layout };
  if (patch.style) node.style = { ...node.style, ...patch.style };
  if (patch.text) {
    node.text = {
      characters: patch.text.characters ?? node.text?.characters ?? '',
      style: { ...node.text?.style, ...patch.text.style },
    };
  }
  if (patch.icon) node.icon = { ...node.icon, ...patch.icon };
  if (patch.hidden !== undefined) node.hidden = patch.hidden;
}

function materialize(component: SpecComponent, combo: Record<string, string>): SpecNode | null {
  if (!component.base) return null;
  const node = clone(component.base);
  for (const override of component.overrides ?? []) {
    const matches = Object.entries(override.when).every(([key, value]) => combo[key] === value);
    if (!matches) continue;
    const target = override.target && override.target !== 'root' ? findNode(node, override.target) : node;
    if (target) applyPatch(target, override.set);
  }
  return node;
}

function asMainInstance(board: Board): Board {
  return penpot.library.local.createComponent([board]).mainInstance() as Board;
}

function setVariantProperties(container: { variants: unknown }, axes: SpecComponent['axes'], combos: Array<Record<string, string>>): void {
  const variants = container.variants as
    | {
        readonly properties: string[];
        addProperty(): void;
        renameProperty(pos: number, name: string): void;
        variantComponents(): Array<{ isVariant(): boolean; setVariantProperty(pos: number, value: string): void }>;
      }
    | null;
  if (!variants || !axes || variants.properties.length > 0) return;

  for (let i = 0; i < axes.length; i += 1) variants.addProperty();
  axes.forEach((axis, pos) => variants.renameProperty(pos, axis.name));

  const components = variants.variantComponents();
  combos.forEach((combo, index) => {
    const component = components[index];
    if (!component?.isVariant()) return;
    axes.forEach((axis, pos) => component.setVariantProperty(pos, combo[axis.name]));
  });
}

function ensureBoard(shape: Shape): Board {
  if (shape.type === 'board') return shape as Board;
  const board = penpot.createBoard();
  board.name = shape.name;
  board.horizontalSizing = 'auto';
  board.verticalSizing = 'auto';
  board.fills = [];
  board.appendChild(shape);
  return board;
}

function variantName(component: SpecComponent, combo: Record<string, string>): string {
  const axes = component.axes ?? [];
  if (axes.length === 0) return component.name;
  return axes.map((axis) => `${axis.name}=${combo[axis.name]}`).join(', ');
}

export async function createComponents(specs: SpecModule[], tokens: TokensFile, icons: IconsFile): Promise<number> {
  const flat = flattenTokens(tokens);
  let created = 0;

  for (const spec of specs) {
    for (const component of spec.components) {
      if (!component.root || !component.base) continue;
      const combos = cartesian(component.axes);
      const boards: Board[] = [];
      for (let index = 0; index < combos.length; index += 1) {
        const node = materialize(component, combos[index]);
        if (node) {
          const shape = buildNode(node, flat, icons);
          if (shape) {
            shape.name = variantName(component, combos[index]);
            boards.push(ensureBoard(shape));
          }
        }
        if (index % 8 === 7) await yieldToUI();
      }
      if (boards.length === 0) continue;
      try {
        if (boards.length === 1) {
          penpot.library.local.createComponent(boards);
        } else {
          const mains = boards.map(asMainInstance);
          const container = penpot.createVariantFromComponents(mains);
          setVariantProperties(container, component.axes, combos);
        }
        created += 1;
        await penpot.waitForLayoutUpdate().catch(() => undefined);
        console.log(`[design-system] ${component.name} (${boards.length}) ok — ${created} componentes`);
      } catch (error) {
        console.warn(`[design-system] componente ${component.name} não criado`, error);
      }
      await yieldToUI();
    }
  }

  return created;
}
