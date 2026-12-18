import noIdentityDepReset from './rules/no-identity-dep-reset.js';

export default {
  meta: {
    name: 'hooks',
  },
  rules: {
    'no-identity-dep-reset': noIdentityDepReset,
  },
};
