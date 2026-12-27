# ADR: Mensagem discreta de contexto lido como mensagem de sistema do tipo `context`

## Contexto
Ao iniciar o refinamento, a pessoa que confirmou viu o resumo do que o agente vai receber (texto, arquivos, links). Depois do início o contexto fica congelado, e a conversa não dizia o que tinha sido lido: quem abre a ideia mais tarde, ou outra pessoa do projeto, não tem como saber se o agente recebeu arquivos e links. O conteúdo dos arquivos não pode aparecer na conversa nem no histórico de mensagens (`GET /ideas/{id}` nunca o traz). O histórico de mensagens também alimenta a transcrição que o runner usa quando a sessão do agente se perde.

## Decisão
- `POST /ideas/{id}/start` grava, na mesma transação do início, uma única mensagem `author = system`, `kind = context`, `turn_id` nulo, logo depois do texto da ideia (`seq` 2). Uma ideia sem arquivos nem links não ganha a mensagem.
- O corpo é a contagem por extenso (`Contexto lido: 2 arquivos e 1 link`, parte zerada omitida) e o payload traz só metadados: `files` com `id`, `name` e `char_count`, e `links` com `id`, `url` e `title`. O conteúdo dos arquivos nunca é lido nem gravado nessa mensagem.
- A mensagem é de sistema, então nunca entra na transcrição enviada ao runner (`render_transcript` só considera usuário e agente). O contexto chega ao agente pelo campo `idea_context` do despacho (protocolo v18), não por essa mensagem.
- A mensagem é histórico: recomeço, reabertura do épico e nova tentativa de turno só arquivam a partir de uma resposta do agente, ou mensagens de erro e de status do PRD, e por isso não a arquivam. Ideias iniciadas antes desta entrega não a ganham.
- A web mostra uma linha discreta (clipe e a contagem), com os nomes dos arquivos e os links abaixo, em vez de um balão de conversa.

## Consequências
- Quem abre a ideia vê o que o agente recebeu, sem expor o conteúdo dos arquivos.
- O payload mostra os metadados do momento do início; como o contexto fica congelado depois, não há divergência a corrigir.
- Todo cliente da API que lista mensagens passa a conhecer o tipo `context` (`IdeaMessage.kind`), além de `text`, `questions`, `answers`, `error` e `prd_status`.
- Um início recusado não grava nada: a mensagem só existe quando o início foi aceito.

## Alternativas
- Mostrar o resumo só na web, a partir de `context` da ideia: o resumo mudaria se o contexto fosse editado por um caminho futuro, e o MCP e a API não teriam o registro.
- Anexar o contexto como mensagem do usuário: entraria na transcrição do agente e duplicaria o `idea_context`.
- Guardar o conteúdo dos arquivos na mensagem: expõe o texto em toda leitura da ideia e infla o histórico.
