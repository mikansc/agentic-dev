import type { Board } from '@penpot/plugin-types';
import type { IconsFile } from './types';

const yieldToUI = (): Promise<void> => new Promise((resolve) => setTimeout(resolve, 0));

export async function createIcons(icons: IconsFile): Promise<number> {
  const names = Object.keys(icons.icons);
  if (names.length === 0) return 0;

  const boards: Board[] = [];
  for (let index = 0; index < names.length; index += 1) {
    const name = names[index];
    const group = penpot.createShapeFromSvg(icons.icons[name].svg);
    if (group) {
      group.resize(24, 24);
      const board = penpot.createBoard();
      board.name = `name=${name}`;
      board.resize(24, 24);
      board.fills = [];
      board.appendChild(group);
      boards.push(board);
    }
    if (index % 10 === 9) await yieldToUI();
  }

  if (boards.length === 0) return 0;

  try {
    if (boards.length === 1) {
      penpot.library.local.createComponent(boards);
      return 1;
    }
    const mains = boards.map((board) => penpot.library.local.createComponent([board]).mainInstance() as Board);
    const container = penpot.createVariantFromComponents(mains);
    const variants = container.variants;
    if (variants && variants.properties.length === 0) {
      variants.addProperty();
      variants.renameProperty(0, 'name');
      variants.variantComponents().forEach((component, index) => {
        if (component.isVariant()) component.setVariantProperty(0, names[index]);
      });
    }
    await penpot.waitForLayoutUpdate().catch(() => undefined);
    return boards.length;
  } catch (error) {
    console.warn('[design-system] ícones não agrupados como variantes', error);
    return 0;
  }
}