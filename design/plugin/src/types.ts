export type NodeType = 'frame' | 'text' | 'rect' | 'icon' | 'slot';

export interface Layout {
  mode?: 'horizontal' | 'vertical' | 'none';
  gap?: string;
  padding?: string | number | Array<string | number>;
  align?: string;
  justify?: string;
  width?: string | number;
  height?: string | number;
}

export interface Stroke {
  color?: string;
  width?: number;
  align?: string;
  style?: 'solid' | 'dashed';
}

export interface Style {
  fill?: string;
  fillOpacity?: number;
  stroke?: Stroke;
  radius?: string;
  opacity?: number;
  shadow?: string;
  outline?: { color?: string; width?: number; offset?: number };
}

export interface TextStyle {
  fontFamily?: string;
  fontSize?: string;
  fontWeight?: number;
  color?: string;
  lineHeight?: number;
}

export interface SpecNode {
  type: NodeType;
  name: string;
  hidden?: boolean;
  layout?: Layout;
  style?: Style;
  text?: { characters: string; style?: TextStyle };
  icon?: { ref?: string; slot?: boolean; size?: string | number; color?: string };
  slot?: string;
  accepts?: string[];
  children?: SpecNode[];
}

export interface Axis {
  name: string;
  values: string[];
  default: string;
}

export interface Patch {
  layout?: Layout;
  style?: Style;
  text?: { characters?: string; style?: TextStyle };
  icon?: SpecNode['icon'];
  hidden?: boolean;
}

export interface Override {
  when: Record<string, string>;
  target?: string;
  set: Patch;
}

export interface SpecComponent {
  name: string;
  description?: string;
  source?: string;
  root: boolean;
  category?: string;
  reuse?: { $ref: string };
  axes?: Axis[];
  base?: SpecNode;
  overrides?: Override[];
  notes?: string[];
}

export interface SpecModule {
  module: string;
  source: string;
  components: SpecComponent[];
}

export interface DtcgToken {
  $value: unknown;
  $type?: string;
}

export interface TokensFile {
  [set: string]: { [name: string]: DtcgToken };
}

export interface IconsFile {
  count: number;
  icons: Record<string, { svg: string; viewBox: string }>;
}
