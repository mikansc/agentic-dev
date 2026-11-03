# Research: Botão para copiar o markdown do PRD do épico

Não havia `NEEDS CLARIFICATION` no Technical Context. As decisões abaixo saem da leitura do código atual (`ProductTab.tsx`, `EpicReport.tsx`, `TokenRevealDialog.tsx`, `RunnerSetup.tsx`).

## R1. Onde fica o botão em cada tela

- **Decision**:
  - **Épico em andamento**: no cabeçalho da aba Produto (`ProductTab.tsx`), na mesma `Row` do texto de aprovação e ao lado do "Editar PRD". Aparece quando `draft === null && epic.prd` está preenchido.
  - **Épico arquivado**: no título da seção PRD de `ReportView` (`EpicReport.tsx`), numa `Row` com o `<h3>`. Aparece quando `report.prd` está preenchido e leva `data-no-print`.
- **Rationale**: `EpicPage.tsx` mostra `EpicReport` quando `archived_at !== null` e `ProductTab` nos outros casos, então essas são as duas telas da spec. A condição `draft === null` atende ao FR-007: o botão some durante a edição e o que se copia é sempre o conteúdo salvo. O `data-no-print` já é usado no relatório para esconder controles na impressão.
- **Alternatives considered**: botão na listagem de épicos (fora do escopo, pelas Assumptions); botão flutuante sobre o markdown renderizado (quebra o layout atual de `Row` e cria um estilo novo).

## R2. Componente compartilhado

- **Decision**: criar `frontend/src/components/common/CopyMarkdownButton.tsx`, que recebe `text: string` e `label?: string` (o rótulo acessível, por padrão "Copiar markdown do PRD"). As duas telas usam esse componente.
- **Rationale**: o FR-009 pede a mesma aparência e o mesmo comportamento nas duas telas. `components/common/` já guarda peças reutilizáveis como `Markdown.tsx` e `ConfirmDialog.tsx`.
- **Alternatives considered**: um hook `useCopyToClipboard` mais um botão em cada tela (duplica o markup e o feedback); refatorar `TokenRevealDialog` para usar o componente novo (fora do escopo, porque o token tem outro rótulo e outro layout).

## R3. Mecanismo de cópia e tratamento de falha

- **Decision**: usar `navigator.clipboard.writeText(text)` e tratar dois casos de falha:
  - `navigator.clipboard` indisponível (contexto inseguro): rejeita na hora;
  - promise rejeitada (permissão negada): mostra o erro.
  Os estados são `idle | copied | error`.
- **Rationale**: o app já usa a Clipboard API em `TokenRevealDialog` e `RunnerSetup`, mas ignora as falhas (`?.`). O FR-005 proíbe falhar em silêncio. `writeText` copia a string exatamente como foi passada, o que atende ao FR-003 e ao SC-002.
- **Alternatives considered**: fallback com `document.execCommand('copy')` e um `<textarea>` oculto. Foi descartado porque a API está obsoleta e o app roda em HTTPS/localhost, que são contextos seguros. Quando a cópia falha, a mensagem de erro basta.

## R4. Feedback de sucesso e erro

- **Decision**:
  - **Sucesso**: o botão troca o ícone `Copy` por `Check` e o texto "Copiar markdown" por "Copiado!". Volta ao normal depois de `COPY_FEEDBACK_MS = 2000` ms.
  - **Erro**: aparece um `ErrorText` ao lado: "Não foi possível copiar. Copie o texto manualmente." Ele some no mesmo prazo ou no próximo clique.
  - **Leitores de tela**: o estado é anunciado por um elemento `role="status"`.
  - **Timer**: fica num `useRef`, é limpo antes de cada novo clique (cliques repetidos reiniciam a confirmação sem empilhar avisos) e também no unmount.
- **Rationale**: o padrão segue o `TokenRevealDialog` (ícones `Check`/`Copy` do `lucide-react`) e atende ao FR-004, ao FR-005 e ao edge case de cliques repetidos. `role="status"` já é o padrão do app para avisos (`GlobalSettingsForm`, `DiscoverNotices`).
- **Alternatives considered**: um toast global. O app não tem sistema de toast, e criar um seria escopo novo.

## R5. Conteúdo copiado

- **Decision**:
  - **Aba Produto**: copia `epic.prd`, que vem da query `queryKeys.epic` e é atualizada pelo WebSocket.
  - **Relatório**: copia `report.prd`.
  Nenhuma chamada nova à API.
- **Rationale**: é o mesmo valor que já está renderizado em `<Markdown>`. Com isso, o edge case "PRD atualizado por outra pessoa" fica coberto: a cópia usa o conteúdo mais recente mostrado na tela. Também vale a premissa de que nada novo precisa ser buscado.
- **Alternatives considered**: buscar o PRD no clique (é uma requisição desnecessária e pode divergir do que está na tela).

## R6. Testes

- **Decision**: usar Vitest + Testing Library, com `navigator.clipboard.writeText` mockado via `vi.fn()` e `Object.defineProperty`. Os testes ficam em:
  - `CopyMarkdownButton.test.tsx`: sucesso, texto exato, volta após 2 s com fake timers, erro por rejeição, erro sem clipboard e acionamento pelo teclado;
  - `ProductTab.test.tsx` (novo): o botão aparece em todos os status, some sem PRD e some em edição;
  - `EpicReport.test.tsx`: o botão aparece na seção PRD e some sem PRD.
- **Rationale**: o Principle V pede testes automatizados e strict typing. Não há backend envolvido, então não há pytest novo.
