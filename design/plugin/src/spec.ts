import type { IconsFile, SpecModule, TokensFile } from './types';

const specModules = import.meta.glob<SpecModule>('../../spec/*.json', { eager: true, import: 'default' });
const tokensFile = import.meta.glob<TokensFile>('../../out/tokens.json', { eager: true, import: 'default' });
const iconsFile = import.meta.glob<IconsFile>('../../out/icons.json', { eager: true, import: 'default' });

export function loadSpecs(): SpecModule[] {
  return Object.values(specModules).filter((module) => module?.components);
}

export function loadTokens(): TokensFile {
  return Object.values(tokensFile)[0] ?? {};
}

export function loadIcons(): IconsFile {
  return Object.values(iconsFile)[0] ?? { count: 0, icons: {} };
}

export function tokenRef(ref: string): string {
  return ref.replace(/^\{(.+)\}$/, '$1');
}
