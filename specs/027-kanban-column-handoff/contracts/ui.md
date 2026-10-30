# Contract: UI

Os componentes usam Styled Components e os temas atuais (constituição IV). Os textos ficam em português.

## Editor de colunas (`components/boards/BoardColumnsEditor.tsx`)

- Cada coluna ganha dois toggles: **Produz handoff** e **Consome handoff**.
- Na coluna inicial, os dois ficam desabilitados, com a dica "A coluna inicial não troca handoff".
- **Produz handoff** fica desabilitado em coluna sem agentes, com a dica "Adicione ao menos um agente para produzir handoff". Uma coluna nova só pode produzir depois de salvar as colunas e configurar os agentes.
- Erros `column_handoff_*` do servidor aparecem na linha da coluna, como os erros atuais.
- Ao ligar **Consome handoff** na coluna `review`, quando o primeiro agente dela não é o "PR writer", aparece um aviso inline com o texto "Adicionar o agente PR writer como primeiro passo? Ele reescreve o corpo do PR a partir do handoff."
  - **Adicionar**: chama `POST …/agents/presets/pr-writer` e salva o pipeline da coluna com ele na posição 0.
  - **Agora não**: fecha o aviso e não muda nada.

## Detalhe do card (`components/terminal/LogViewer.tsx`)

As abas passam a ser **Respostas | Logs | Handoff**. A aba Handoff renderiza `components/runs/CardHandoff.tsx`:

- **Cabeçalho**:
  - seletor de coluna, com as colunas que têm versão (a mais recente selecionada);
  - chip "v3 · humano · Fulano · 30/10 14:02" ou "v2 · agente · 30/10 13:40";
  - toggle **Formatado / JSON**.
- **Formatado**: as seções Resumo (parágrafo), Decisões, Pendências e Riscos (listas, ou "Nenhum"). **JSON**: `<pre>` com o `content`.
- **Versões**: uma lista recolhível. Clicar numa versão a mostra só para leitura, com o aviso "Versão antiga" e um botão para voltar à atual.
- **Editar**: aparece se `canEdit(card)` e o card não está `running`. Abre um formulário com textarea para o resumo e, para cada lista, linhas editáveis com os botões adicionar e remover. **Salvar** chama `POST`, e um 409 mostra "O card está em execução; tente quando terminar".
- **Criar handoff**: aparece quando há colunas em `producers` sem versão. Abre o mesmo formulário com um seletor de coluna produtora.
- **Estado vazio**:
  - sem versões e sem `producers`: "Nenhuma coluna deste quadro produz handoff";
  - sem versões e com `producers`: "Nenhum handoff ainda", com o botão Criar.
- **Tempo real**: o evento `CARD_HANDOFF` do card aberto refaz o `GET`.

## Runs (`components/runs/AgentRunList.tsx`)

- Um run com `consumed_handoff` mostra a linha "Recebeu handoff de Doing (v2)".
- Erros "Invalid handoff: …" e "Handoff indisponível…" aparecem como os demais erros de run e de card.
- O warning `handoff_truncated` aparece como `chain_input_truncated`.
