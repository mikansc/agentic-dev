import noFindByLocationProbe from './rules/no-findby-location-probe.js';
import noTautologicalExpect from './rules/no-tautological-expect.js';

export default {
  meta: {
    name: 'tests',
  },
  rules: {
    'no-findby-location-probe': noFindByLocationProbe,
    'no-tautological-expect': noTautologicalExpect,
  },
};
