import { RuleTester } from "eslint";
import tseslint from "typescript-eslint";
import { describe, it } from "vitest";
import rule from "./no-unannounced-api-error.js";

RuleTester.describe = describe;
RuleTester.it = it;
RuleTester.itOnly = it.only;

const ruleTester = new RuleTester({
  languageOptions: {
    parser: tseslint.parser,
    parserOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      ecmaFeatures: { jsx: true },
    },
  },
});

const wrap = (jsx) => `export function Probe() { return ${jsx}; }`;
const invalid = (name, jsx) => ({
  name,
  code: wrap(jsx),
  errors: [{ messageId: "unannounced" }],
});

ruleTester.run("no-unannounced-api-error", rule, {
  valid: [
    {
      name: 'allows role="alert"',
      code: wrap(
        '<ErrorText role="alert">{errorMessage(query.error)}</ErrorText>',
      ),
    },
    {
      name: 'allows role="status"',
      code: wrap('<ErrorText role="status">{errorMessage(e)}</ErrorText>'),
    },
    {
      name: "allows aria-live polite",
      code: wrap('<ErrorText aria-live="polite">{errorMessage(e)}</ErrorText>'),
    },
    {
      name: "allows a dynamic role",
      code: wrap("<ErrorText role={role}>{errorMessage(e)}</ErrorText>"),
    },
    {
      name: "allows a spread",
      code: wrap("<ErrorText {...props}>{errorMessage(e)}</ErrorText>"),
    },
    {
      name: "allows static text",
      code: wrap("<ErrorText>Campo obrigatório</ErrorText>"),
    },
    {
      name: "ignores other components",
      code: wrap("<Text>{errorMessage(e)}</Text>"),
    },
    {
      name: "allows an alert ancestor",
      code: wrap(
        '<div role="alert"><ErrorText>{errorMessage(e)}</ErrorText></div>',
      ),
    },
    {
      name: "allows a Notice ancestor",
      code: wrap("<Notice><ErrorText>{errorMessage(e)}</ErrorText></Notice>"),
    },
  ],
  invalid: [
    invalid(
      "reports a bare ErrorText",
      "<ErrorText>{errorMessage(query.error)}</ErrorText>",
    ),
    invalid(
      "reports a conditional wrapper child",
      "<ErrorText>{errorMessage(a.error ?? b.error)}</ErrorText>",
    ),
    invalid(
      "reports a static non-announcing role",
      '<ErrorText role="note">{errorMessage(e)}</ErrorText>',
    ),
    invalid(
      "reports aria-live off",
      '<ErrorText aria-live="off">{errorMessage(e)}</ErrorText>',
    ),
    invalid(
      "reports inside a non-announcing ancestor",
      '<div role="group"><ErrorText>{errorMessage(e)}</ErrorText></div>',
    ),
  ],
});
