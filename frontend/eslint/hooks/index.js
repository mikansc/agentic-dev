import noIdentityDepReset from './rules/no-identity-dep-reset.js';
import noRouterSetterInTimerEffect from './rules/no-router-setter-in-timer-effect.js';

export default {
  meta: {
    name: 'hooks',
  },
  rules: {
    'no-identity-dep-reset': noIdentityDepReset,
    'no-router-setter-in-timer-effect': noRouterSetterInTimerEffect,
  },
};
