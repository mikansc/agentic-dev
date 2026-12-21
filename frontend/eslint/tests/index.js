import noTautologicalExpect from './rules/no-tautological-expect.js';

export default {
  meta: {
    name: 'tests',
  },
  rules: {
    'no-tautological-expect': noTautologicalExpect,
  },
};
