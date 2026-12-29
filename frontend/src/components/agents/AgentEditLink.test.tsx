import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderWithProviders, setupUser } from "../../test/utils";
import { AgentEditLink, isLinkableAgentId } from "./AgentEditLink";

const UUID = "3f2b8c1e-5a4d-4e6f-9b7a-1c2d3e4f5a6b";

describe("isLinkableAgentId", () => {
  it("accepts only valid UUIDs", () => {
    expect(isLinkableAgentId(UUID)).toBe(true);
    expect(isLinkableAgentId(null)).toBe(false);
    expect(isLinkableAgentId("column:doing")).toBe(false);
    expect(isLinkableAgentId("agent-1")).toBe(false);
  });
});

describe("AgentEditLink", () => {
  it.each(["icon", "inline"] as const)(
    "renders a real link for a valid UUID (%s)",
    (variant) => {
      renderWithProviders(
        <AgentEditLink
          projectId="p1"
          agentId={UUID}
          name="Reviewer"
          variant={variant}
        />,
        { route: "/" },
      );
      const link = screen.getByRole("link", { name: "Editar agente Reviewer" });
      expect(link).toHaveAttribute(
        "href",
        `/projects/p1/settings/agents?agent=${UUID}`,
      );
      expect(link).not.toHaveAttribute("target");
    },
  );

  it.each([null, "column:doing"])(
    "disables the icon variant for %s with an explanatory tooltip",
    async (id) => {
      renderWithProviders(
        <AgentEditLink
          projectId="p1"
          agentId={id}
          name="Reviewer"
          variant="icon"
        />,
        { route: "/" },
      );
      expect(screen.queryByRole("link")).not.toBeInTheDocument();
      const button = screen.getByRole("button", {
        name: "Editar agente Reviewer",
      });
      expect(button).toBeDisabled();
      expect(button).toHaveAttribute("aria-disabled", "true");
      const user = setupUser();
      await user.tab();
      expect(button).not.toHaveFocus();
      expect(document.body).toHaveFocus();
      await user.hover(button.parentElement as HTMLElement);
      expect(await screen.findByRole("tooltip")).toHaveTextContent(
        "Nenhum agente válido selecionado",
      );
    },
  );

  it("renders plain text for an invalid id in the inline variant", () => {
    renderWithProviders(
      <AgentEditLink
        projectId="p1"
        agentId="column:doing"
        name="Reviewer"
        variant="inline"
      />,
      { route: "/" },
    );
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByText("Reviewer")).toBeInTheDocument();
  });

  it("keeps the inline link visible when the agent has no name", () => {
    renderWithProviders(
      <AgentEditLink projectId="p1" agentId={UUID} name="" variant="inline" />,
      { route: "/" },
    );
    expect(screen.getByRole("link")).toHaveTextContent("Agente");
  });
});
