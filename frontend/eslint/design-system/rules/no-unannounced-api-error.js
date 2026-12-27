const ANNOUNCING_ROLES = new Set(["alert", "status"]);
const ANNOUNCING_CONTAINERS = new Set(["Notice"]);
const TS_WRAPPERS = new Set([
  "TSAsExpression",
  "TSTypeAssertion",
  "TSSatisfiesExpression",
  "TSNonNullExpression",
]);

function unwrapTS(node) {
  let current = node;
  while (current && TS_WRAPPERS.has(current.type)) {
    current = current.expression;
  }
  return current;
}

function findAttribute(node, name) {
  return node.attributes.find(
    (attribute) =>
      attribute.type === "JSXAttribute" &&
      attribute.name.type === "JSXIdentifier" &&
      attribute.name.name === name,
  );
}

/** Static string of an attribute value, `null` when empty, `undefined` when dynamic. */
function staticStringValue(attribute) {
  const { value } = attribute;
  if (!value) {
    return null;
  }
  if (value.type === "Literal" && typeof value.value === "string") {
    return value.value;
  }
  if (value.type !== "JSXExpressionContainer") {
    return undefined;
  }
  const expression = unwrapTS(value.expression);
  if (expression?.type === "Literal" && typeof expression.value === "string") {
    return expression.value;
  }
  if (
    expression?.type === "TemplateLiteral" &&
    expression.expressions.length === 0
  ) {
    return expression.quasis[0]?.value.cooked ?? "";
  }
  return undefined;
}

/** `true` when the element announces itself (or cannot be resolved statically, so it gets the benefit of the doubt). */
function isAnnouncing(openingElement) {
  if (
    openingElement.attributes.some(
      (attribute) => attribute.type === "JSXSpreadAttribute",
    )
  ) {
    return true;
  }
  const role = findAttribute(openingElement, "role");
  if (role) {
    const value = staticStringValue(role);
    if (value === undefined) {
      return true;
    }
    return ANNOUNCING_ROLES.has(
      (value ?? "").trim().toLowerCase().split(/\s+/)[0],
    );
  }
  const live = findAttribute(openingElement, "aria-live");
  if (live) {
    const value = staticStringValue(live);
    return value === undefined || (value ?? "").trim().toLowerCase() !== "off";
  }
  return false;
}

function isErrorMessageCall(expression) {
  const node = unwrapTS(expression);
  return (
    node?.type === "CallExpression" &&
    node.callee.type === "Identifier" &&
    node.callee.name === "errorMessage"
  );
}

function hasAnnouncingAncestor(node) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (parent.type !== "JSXElement") {
      continue;
    }
    const opening = parent.openingElement;
    if (
      opening.name.type === "JSXIdentifier" &&
      ANNOUNCING_CONTAINERS.has(opening.name.name)
    ) {
      return true;
    }
    if (
      (findAttribute(opening, "role") || findAttribute(opening, "aria-live")) &&
      isAnnouncing(opening)
    ) {
      return true;
    }
  }
  return false;
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: "problem",
    docs: {
      description:
        'Exige role="alert" (ou "status"/aria-live) em <ErrorText> que exibe errorMessage(...), para anunciar falhas de API a leitores de tela.',
    },
    schema: [],
    messages: {
      unannounced:
        '<ErrorText> com errorMessage(...) precisa de role="alert" (ou role="status"/aria-live) para que a falha de API seja anunciada a leitores de tela.',
    },
  },
  create(context) {
    return {
      JSXElement(node) {
        const opening = node.openingElement;
        if (
          opening.name.type !== "JSXIdentifier" ||
          opening.name.name !== "ErrorText"
        ) {
          return;
        }
        const showsApiError = node.children.some(
          (child) =>
            child.type === "JSXExpressionContainer" &&
            isErrorMessageCall(child.expression),
        );
        if (
          !showsApiError ||
          isAnnouncing(opening) ||
          hasAnnouncingAncestor(node)
        ) {
          return;
        }
        context.report({ node: opening, messageId: "unannounced" });
      },
    };
  },
};
