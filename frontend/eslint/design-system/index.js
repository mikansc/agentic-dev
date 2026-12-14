import noDisallowedCssEffects from './rules/no-disallowed-css-effects.js';
import noRedundantStyled from './rules/no-redundant-styled.js';
import noUiNameCollision from './rules/no-ui-name-collision.js';

export default {
  meta: {
    name: 'design-system',
  },
  rules: {
    'no-ui-name-collision': noUiNameCollision,
    'no-disallowed-css-effects': noDisallowedCssEffects,
    'no-redundant-styled': noRedundantStyled,
  },
};
