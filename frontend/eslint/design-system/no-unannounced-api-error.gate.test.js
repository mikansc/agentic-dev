import path from "node:path";
import { fileURLToPath } from "node:url";
import { ESLint } from "eslint";
import { describe, expect, it } from "vitest";

const RULE_ID = "design-system/no-unannounced-api-error";
const FRONTEND_ROOT = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../..",
);

async function lintVirtual(filePath, code) {
  const eslint = new ESLint({ cwd: FRONTEND_ROOT });
  return eslint.lintText(code, {
    filePath: path.join(FRONTEND_ROOT, filePath),
  });
}

const probe = (jsx) =>
  `import { ErrorText } from '../ui';\nexport function Probe({ error }) { return ${jsx}; }`;

// Issue #469: failures rendered with <ErrorText>{errorMessage(...)}</ErrorText> must be announced (role="alert").
describe("gate design-system/no-unannounced-api-error", () => {
  it("blocks ErrorText with errorMessage(...) and no announcing role", async () => {
    const [result] = await lintVirtual(
      "src/components/projects/Probe.tsx",
      probe("<ErrorText>{errorMessage(error)}</ErrorText>"),
    );
    const violation = result.messages.find(
      (message) => message.ruleId === RULE_ID,
    );
    expect(violation, "deveria ser bloqueado pelo lint").toBeDefined();
    expect(violation.severity).toBe(2);
  });

  it("blocks it inside components/ui too", async () => {
    const [result] = await lintVirtual(
      "src/components/ui/Probe.tsx",
      probe("<ErrorText>{errorMessage(error)}</ErrorText>"),
    );
    expect(
      result.messages.find((message) => message.ruleId === RULE_ID),
    ).toBeDefined();
  });

  it('allows role="alert"', async () => {
    const [result] = await lintVirtual(
      "src/components/projects/Probe.tsx",
      probe('<ErrorText role="alert">{errorMessage(error)}</ErrorText>'),
    );
    expect(
      result.messages.filter((message) => message.ruleId === RULE_ID),
    ).toEqual([]);
    expect(
      result.messages.filter((message) =>
        /Definition for rule/.test(message.message),
      ),
    ).toEqual([]);
  });

  it("does not report inside test files", async () => {
    const [result] = await lintVirtual(
      "src/components/projects/Probe.test.tsx",
      probe("<ErrorText>{errorMessage(error)}</ErrorText>"),
    );
    expect(
      result.messages.filter((message) => message.ruleId === RULE_ID),
    ).toEqual([]);
    expect(
      result.messages.filter((message) =>
        /Definition for rule/.test(message.message),
      ),
    ).toEqual([]);
  });
});
