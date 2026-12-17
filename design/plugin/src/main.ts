import { createComponents } from './components';
import { createIcons } from './icons';
import { loadIcons, loadSpecs, loadTokens } from './spec';
import { createTokens } from './tokens';

async function run(): Promise<void> {
  try {
    const tokens = loadTokens();
    const specs = loadSpecs();
    const icons = loadIcons();

    const tokenResult = createTokens(tokens);
    console.log('[design-system] tokens:', tokenResult.created, 'ignorados:', tokenResult.skipped);

    const iconCount = await createIcons(icons);
    console.log('[design-system] ícones:', iconCount);

    const componentCount = await createComponents(specs, tokens, icons);
    console.log('[design-system] componentes:', componentCount);
  } catch (error) {
    console.error('[design-system] falhou', error);
  }
}

void run();