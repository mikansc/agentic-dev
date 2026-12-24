import { fireEvent, render, screen } from "@testing-library/react";
import { ThemeProvider } from "styled-components";
import { describe, expect, it, vi } from "vitest";
import { theme } from "../../styles/theme";
import { HELP_PRODUCES, HINT_INITIAL, HINT_NO_AGENTS } from "../boards/handoff";
import { COLUMN_NOUN } from "./PhaseCardRow";
import { PhaseFormModal } from "./PhaseFormModal";
import { setupUser } from "../../test/utils";

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

function setup(props: Partial<Parameters<typeof PhaseFormModal>[0]> = {}) {
  const onSubmit = vi.fn();
  const onClose = vi.fn();
  render(
    <ThemeProvider theme={theme}>
      <PhaseFormModal
        mode="add"
        otherNames={["Discovery", "Lista de Tarefas"]}
        onSubmit={onSubmit}
        onClose={onClose}
        {...props}
      />
    </ThemeProvider>,
  );
  return { onSubmit, onClose };
}

const title = () => screen.getByRole("textbox", { name: "Título" });
const description = () => screen.getByRole("textbox", { name: "Descrição" });

describe("PhaseFormModal", () => {
  it("adds a phase with trimmed values and a blank description as null", async () => {
    const { onSubmit } = setup();
    expect(
      screen.getByRole("dialog", { name: "Adicionar fase" }),
    ).toBeInTheDocument();
    await user.type(title(), "  Revisão  ");
    await user.type(description(), "   ");
    await user.click(screen.getByRole("button", { name: "Adicionar" }));
    expect(onSubmit).toHaveBeenCalledWith({
      name: "Revisão",
      description: null,
    });
  });

  it.each([
    ["", "Informe um título."],
    ["   ", "Informe um título."],
    ["x".repeat(61), "Use no máximo 60 caracteres."],
    ["discovery", "Já existe uma fase com esse nome."],
    [" LISTA DE TAREFAS ", "Já existe uma fase com esse nome."],
  ])("blocks the title %j", async (value, message) => {
    const { onSubmit } = setup();
    // Pasting bypasses maxLength, so the length rule still matters.
    fireEvent.change(title(), { target: { value } });
    fireEvent.blur(title());
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(title()).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("button", { name: "Adicionar" })).toBeDisabled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("always shows the description counter and blocks above 80 characters", async () => {
    setup();
    expect(screen.getByText("0/80")).toBeInTheDocument();
    await user.type(title(), "Nova");
    fireEvent.change(description(), { target: { value: "x".repeat(81) } });
    expect(screen.getByText(/81\/80/)).toBeInTheDocument();
    expect(description()).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("button", { name: "Adicionar" })).toBeDisabled();
  });

  it("closes without submitting on cancel", async () => {
    const { onSubmit, onClose } = setup();
    await user.type(title(), "Nova");
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(onClose).toHaveBeenCalled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("edits with the fields filled in and closes when nothing really changed", async () => {
    const { onSubmit, onClose } = setup({
      mode: "edit",
      initial: { name: "Discovery", description: "Escopo" },
      otherNames: ["Outra"],
    });
    expect(
      screen.getByRole("dialog", { name: "Editar fase" }),
    ).toBeInTheDocument();
    expect(title()).toHaveValue("Discovery");
    expect(description()).toHaveValue("Escopo");
    await user.type(title(), "  ");
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    expect(onClose).toHaveBeenCalled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("submits an edit", async () => {
    const { onSubmit } = setup({
      mode: "edit",
      initial: { name: "Discovery", description: null },
      otherNames: ["Outra"],
    });
    await user.clear(title());
    await user.type(title(), "Descoberta");
    await user.type(description(), "Escopo");
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    expect(onSubmit).toHaveBeenCalledWith({
      name: "Descoberta",
      description: "Escopo",
    });
  });

  describe("handoff of a column (AD-94)", () => {
    const produces = () =>
      screen.getByRole("checkbox", { name: "Produz handoff" });
    const consumes = () =>
      screen.getByRole("checkbox", { name: "Consome handoff" });
    const column = {
      name: "Doing",
      description: null,
      auto_advance: false,
      handoff_produces: false,
      handoff_consumes: false,
    };
    const editColumn = (
      initial: Partial<typeof column> = {},
      handoff = { initialColumn: false, hasAgents: true },
    ) =>
      setup({
        mode: "edit",
        noun: COLUMN_NOUN,
        withAutoAdvance: true,
        handoff,
        initial: { ...column, ...initial },
        otherNames: ["Backlog"],
      });

    it("has no handoff switches without the handoff prop", () => {
      setup();
      expect(
        screen.queryByRole("checkbox", { name: "Produz handoff" }),
      ).not.toBeInTheDocument();
      expect(
        screen.queryByRole("checkbox", { name: "Consome handoff" }),
      ).not.toBeInTheDocument();
    });

    it("shows both switches with their help lines when editing", () => {
      editColumn();
      expect(produces()).toBeEnabled();
      expect(consumes()).toBeEnabled();
      expect(produces()).toHaveAccessibleDescription(HELP_PRODUCES);
      expect(consumes()).toHaveAccessibleDescription(
        "Todos os agentes da coluna recebem o handoff da última coluna que produziu, com as referências.",
      );
    });

    it("turns on produces and saves it", async () => {
      const { onSubmit } = editColumn();
      await user.click(produces());
      await user.click(screen.getByRole("button", { name: "Salvar" }));
      expect(onSubmit).toHaveBeenCalledWith({
        ...column,
        handoff_produces: true,
      });
    });

    it("saves a change of only one handoff flag", async () => {
      const { onSubmit, onClose } = editColumn({ handoff_consumes: true });
      await user.click(consumes());
      await user.click(screen.getByRole("button", { name: "Salvar" }));
      expect(onSubmit).toHaveBeenCalledWith({
        ...column,
        handoff_consumes: false,
      });
      expect(onClose).not.toHaveBeenCalled();
    });

    it("discards the flags on cancel", async () => {
      const { onSubmit, onClose } = editColumn();
      await user.click(consumes());
      await user.click(screen.getByRole("button", { name: "Cancelar" }));
      expect(onClose).toHaveBeenCalled();
      expect(onSubmit).not.toHaveBeenCalled();
    });

    it("closes without saving when nothing changed, flags included", async () => {
      const { onSubmit, onClose } = editColumn({
        handoff_produces: true,
        handoff_consumes: true,
      });
      await user.click(consumes());
      await user.click(consumes());
      await user.click(screen.getByRole("button", { name: "Salvar" }));
      expect(onClose).toHaveBeenCalled();
      expect(onSubmit).not.toHaveBeenCalled();
    });

    it("disables both switches on the initial column, with the hint", () => {
      editColumn(
        { name: "Backlog" },
        { initialColumn: true, hasAgents: false },
      );
      for (const box of [produces(), consumes()]) {
        expect(box).toBeDisabled();
        expect(box).toHaveAccessibleDescription(
          expect.stringContaining(HINT_INITIAL),
        );
        expect(box).toHaveAttribute("title", HINT_INITIAL);
      }
      expect(screen.getAllByText(HINT_INITIAL)).toHaveLength(2);
    });

    it("disables produces on a column without agents and leaves consumes free", () => {
      editColumn({}, { initialColumn: false, hasAgents: false });
      expect(produces()).toBeDisabled();
      expect(produces()).toHaveAccessibleDescription(
        expect.stringContaining(HINT_NO_AGENTS),
      );
      expect(screen.getByText(HINT_NO_AGENTS)).toBeInTheDocument();
      expect(consumes()).toBeEnabled();
    });

    it("lets a column without agents turn off a produces already on", async () => {
      const { onSubmit } = editColumn(
        { handoff_produces: true },
        { initialColumn: false, hasAgents: false },
      );
      expect(produces()).toBeEnabled();
      expect(screen.queryByText(HINT_NO_AGENTS)).not.toBeInTheDocument();
      await user.click(produces());
      await user.click(screen.getByRole("button", { name: "Salvar" }));
      expect(onSubmit).toHaveBeenCalledWith({
        ...column,
        handoff_produces: false,
      });
    });

    it("adds a column consuming handoff, with produces blocked", async () => {
      const { onSubmit } = setup({
        noun: COLUMN_NOUN,
        withAutoAdvance: true,
        handoff: { initialColumn: false, hasAgents: false },
        otherNames: [],
      });
      expect(produces()).toBeDisabled();
      expect(screen.getByText(HINT_NO_AGENTS)).toBeInTheDocument();
      await user.type(title(), "Spec");
      await user.click(consumes());
      await user.click(screen.getByRole("button", { name: "Adicionar" }));
      expect(onSubmit).toHaveBeenCalledWith({
        name: "Spec",
        description: null,
        auto_advance: false,
        handoff_produces: false,
        handoff_consumes: true,
      });
    });

    it("shows handoff on the final column without auto-advance", () => {
      setup({
        mode: "edit",
        noun: COLUMN_NOUN,
        handoff: { initialColumn: false, hasAgents: true },
        initial: { name: "Production", description: null },
        otherNames: [],
      });
      expect(produces()).toBeEnabled();
      expect(consumes()).toBeEnabled();
      expect(
        screen.queryByLabelText("Avançar automaticamente"),
      ).not.toBeInTheDocument();
    });
  });
});
