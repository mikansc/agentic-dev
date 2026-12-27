# Nota de release: Contexto da ideia no Discover

No Discover, registrar uma ideia deixou de acionar o agente. A ideia fica **Aguardando refinamento**, recebe texto,
arquivos Markdown e links de referência, e o agente só começa depois de **Iniciar refinamento**, com confirmação.
O servidor MCP segue o mesmo fluxo. Esta nota é para quem usa assistentes de IA externos, automações sobre o MCP
ou a API e quem usa o Discover pela web.

## O que muda

- **`create_idea` só registra.** A ideia nasce com o status `awaiting`, sem mensagem, turno nem agente. Antes, a
  mesma chamada já disparava o primeiro turno do agente de discover. Ela não exige mais runner online nem agente de
  discover configurado: essas condições passam a ser checadas no início.
- **O refinamento começa com `start_idea_refinement`.** A tool recebe `idea_id`, `expected_revision` e `confirm`. Sem
  `confirm=true`, a chamada é recusada na hora (`validacao`) e nada é enviado. O assistente deve apresentar ao
  usuário o resumo de `get_idea` e só chamar com `confirm=true` depois do ok explícito dele.
- **A revisão protege a confirmação.** `expected_revision` é a `context_revision` que o resumo mostrou. Se o texto
  ou o contexto mudou depois, a resposta é `conflito` com `code=idea_changed`: leia `get_idea` e apresente o resumo
  de novo antes de tentar outra vez.
- **Seis tools preparam a ideia**, com os mesmos limites e validações da web: `update_idea_text`, `add_idea_files`
  (devolve a ideia e os arquivos recusados, com o motivo de cada um), `get_idea_file`, `delete_idea_file`,
  `add_idea_link` e `delete_idea_link`. Excluir arquivo e link é definitivo.
- **Depois do início, a ideia congela.** Numa ideia em refinamento, editar o texto, anexar ou excluir arquivo e link
  e iniciar de novo respondem `conflito` com `code=idea_already_started`, como na web. Numa ideia `closed`, o
  contexto e o início seguem com `idea_already_started`, mas editar o texto responde `idea_not_refining`; numa ideia
  `discarded`, qualquer escrita responde `idea_not_refining`. Ler um arquivo continua valendo em qualquer estágio.
- **`list_ideas` aceita e devolve o estágio `awaiting`**, e `get_idea` traz o contexto (`context`) e a
  `context_revision`. O catálogo passa de 72 para 79 operações.

## O que não muda

- Depois de iniciada, a conversa (`send_idea_message`, `answer_idea_questions`, `close_idea`, `confirm_idea`,
  `discard_idea`) funciona como antes.
- O backend, a web e o runner não mudam por esta entrega: as tools repassam as rotas que já existem.
- Os turnos de discover seguem sem acesso às tools de ideia do MCP.

## Aviso para assistentes e automações

Quem chamava `create_idea` esperando a resposta do agente em `get_idea` passa a encontrar a ideia `awaiting`, com
`active_turn` nulo, para sempre. **Acrescente o passo de iniciar** depois de registrar:
`create_idea` → (opcional) preparar o contexto → apresentar o resumo → `start_idea_refinement` com `confirm=true`.
A mudança é proposital: uma automação não deve iniciar o agente sem alguém confirmar o que ele vai receber. As
instruções do servidor MCP já descrevem o novo caminho (ideia → preparar → iniciar → conversar → PRD → épico).

## Aviso para quem usa a web

- Ideias registradas por um assistente aparecem em **Aguardando refinamento**, e qualquer pessoa com acesso ao projeto
  pode editá-las e iniciá-las. Vale abrir a lista do Discover depois de uma integração: uma ideia registrada por
  automação não anda sozinha.
- Ideias que já estavam em refinamento, encerradas ou descartadas não mudam.

## Limite desta entrega

Esta nota cobre o fluxo do MCP. A entrega do contexto (arquivos e links) ao agente no primeiro turno é tratada por outro
card do mesmo épico; confirme na versão que você implanta antes de contar com isso.
