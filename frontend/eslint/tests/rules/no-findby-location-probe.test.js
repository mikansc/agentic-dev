import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-findby-location-probe.js';

RuleTester.describe = describe;
RuleTester.it = it;
RuleTester.itOnly = it.only;

const ruleTester = new RuleTester({
  languageOptions: {
    parser: tseslint.parser,
    parserOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      ecmaFeatures: { jsx: true },
    },
  },
});

ruleTester.run('no-findby-location-probe', rule, {
  valid: [
    {
      name: 'accepts getByTestId("location") inside waitFor',
      code: `await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1'));`,
    },
    {
      name: 'accepts getByTestId("location") inside vi.waitFor',
      code: `await vi.waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1'));`,
    },
    {
      name: 'accepts findByTestId for other test IDs',
      code: `await screen.findByTestId('outro-id');`,
    },
    {
      name: 'accepts findAllByTestId for other test IDs',
      code: `await screen.findAllByTestId('epic-row');`,
    },
    {
      name: 'accepts findByText for route verification',
      code: `await screen.findByText('/projects/p1/epics/e9');`,
    },
    {
      name: 'accepts dynamic regex or variable arguments',
      code: `
        await screen.findByTestId(/location/);
        await screen.findByTestId(testId);
      `,
    },
    {
      name: 'accepts non-matching method name',
      code: `await screen.queryByTestId('location');`,
    },
  ],
  invalid: [
    {
      name: 'reports expect(await screen.findByTestId("location"))',
      code: `expect(await screen.findByTestId('location')).toHaveTextContent('/projects/p1/epics/e9');`,
      errors: [
        {
          messageId: 'noFindByLocationProbe',
          data: { name: 'findByTestId' },
        },
      ],
    },
    {
      name: 'reports destructured await findByTestId("location")',
      code: `const probe = await findByTestId('location');`,
      errors: [
        {
          messageId: 'noFindByLocationProbe',
          data: { name: 'findByTestId' },
        },
      ],
    },
    {
      name: 'reports double-quoted findByTestId("location")',
      code: `await screen.findByTestId("location");`,
      errors: [
        {
          messageId: 'noFindByLocationProbe',
          data: { name: 'findByTestId' },
        },
      ],
    },
    {
      name: 'reports static template literal findByTestId(`location`)',
      code: 'await screen.findByTestId(`location`);',
      errors: [
        {
          messageId: 'noFindByLocationProbe',
          data: { name: 'findByTestId' },
        },
      ],
    },
    {
      name: 'reports findAllByTestId("location") on screen',
      code: `await screen.findAllByTestId('location');`,
      errors: [
        {
          messageId: 'noFindByLocationProbe',
          data: { name: 'findAllByTestId' },
        },
      ],
    },
    {
      name: 'reports destructured findAllByTestId("location")',
      code: `await findAllByTestId('location');`,
      errors: [
        {
          messageId: 'noFindByLocationProbe',
          data: { name: 'findAllByTestId' },
        },
      ],
    },
    {
      name: 'reports findByTestId("location") inside within(...)',
      code: `await within(container).findByTestId('location');`,
      errors: [
        {
          messageId: 'noFindByLocationProbe',
          data: { name: 'findByTestId' },
        },
      ],
    },
    {
      name: 'reports bracket-accessed screen["findByTestId"]("location")',
      code: `await screen['findByTestId']('location');`,
      errors: [
        {
          messageId: 'noFindByLocationProbe',
          data: { name: 'findByTestId' },
        },
      ],
    },
    {
      name: 'reports findByTestId("location" as const)',
      code: `await screen.findByTestId('location' as const);`,
      errors: [
        {
          messageId: 'noFindByLocationProbe',
          data: { name: 'findByTestId' },
        },
      ],
    },
  ],
});
