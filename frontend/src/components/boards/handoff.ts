/** Texts of the handoff options of a column (feature 027, AD-94 RF-02/RF-05/RF-06). */

export const HINT_INITIAL = "A coluna inicial não troca handoff";
export const HINT_NO_AGENTS =
  "Adicione ao menos um agente para produzir handoff";

export const HELP_PRODUCES =
  "Ao terminar, a coluna gera um resumo com decisões, pendências e riscos.";
export const HELP_CONSUMES =
  "Todos os agentes da coluna recebem o handoff da última coluna que produziu, com as referências.";

/** Name of the preset agent offered as the review column's first step (backend agent_presets.PR_WRITER). */
export const PR_WRITER_NAME = "PR writer";
/** The column whose runner action opens the PR (backend COLUMN_ACTIONS). */
export const REVIEW_KEY = "review";

export const PR_WRITER_OFFER =
  "Adicionar o agente PR writer como primeiro passo? Ele reescreve o corpo do PR a partir do handoff.";
