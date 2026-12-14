import noDisallowedCssEffects from './rules/no-disallowed-css-effects.js';
import noStaticInlineStyle from './rules/no-static-inline-style.js';
import noUiNameCollision from './rules/no-ui-name-collision.js';

export default {
  meta: {
    name: 'design-system',
  },
  rules: {
    'no-ui-name-collision': noUiNameCollision,
    'no-disallowed-css-effects': noDisallowedCssEffects,
    'no-static-inline-style': noStaticInlineStyle,
  },
};
