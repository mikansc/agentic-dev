import noAriaLabelOnGeneric from './rules/no-aria-label-on-generic.js';
import noDisallowedCssEffects from './rules/no-disallowed-css-effects.js';
import noRawAriaSelectionRole from './rules/no-raw-aria-selection-role.js';
import noRawCssTokens from './rules/no-raw-css-tokens.js';
import noRedundantStyled from './rules/no-redundant-styled.js';
import noStaticInlineStyle from './rules/no-static-inline-style.js';
import noUnannouncedApiError from './rules/no-unannounced-api-error.js';
import noUiNameCollision from './rules/no-ui-name-collision.js';

export default {
  meta: {
    name: 'design-system',
  },
  rules: {
    'no-ui-name-collision': noUiNameCollision,
    'no-disallowed-css-effects': noDisallowedCssEffects,
    'no-redundant-styled': noRedundantStyled,
    'no-static-inline-style': noStaticInlineStyle,
    'no-raw-css-tokens': noRawCssTokens,
    'no-raw-aria-selection-role': noRawAriaSelectionRole,
    'no-aria-label-on-generic': noAriaLabelOnGeneric,
    'no-unannounced-api-error': noUnannouncedApiError,
  },
};
