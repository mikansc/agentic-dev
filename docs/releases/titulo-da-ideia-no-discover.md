# Nota de release: Título da ideia no Discover

No Discover, o título de uma ideia deixou de acompanhar o texto. Editar o texto troca só o texto, e o título passa a
ser ajustado à parte, em **Aguardando refinamento** e em **Em refinamento**, na web e pelo MCP. Esta nota é para
quem usa o Discover pela web, para assistentes de IA externos, automações sobre o MCP e quem chama a API.

## O que muda

- **Editar o texto não troca mais o título.** `PATCH /api/v1/ideas/{id}` (e a tool `update_idea_text`, que o
  chama) atualiza o texto e a `context_revision`, e a resposta devolve o `title` como estava. Antes, a chamada
  recalculava o título a partir da primeira linha do novo texto. O título inicial continua sendo a primeira linha
  não vazia do texto, com até 120 caracteres, só no registro (`create_idea`, importação de issues).
- **Há uma rota para ajustar o título:** `PUT /api/v1/ideas/{id}/title`, com `{title, expected_title}`. Vale para
  ideia `awaiting` ou `refining`, não aciona o agente nem exige Runner, agente ou acesso aos repositórios, e só
  muda o título (a `context_revision`, a conversa e os turnos ficam como estão). Quebras de linha e tabulações
  viram um espaço e as pontas são aparadas; título vazio, acima de 120 caracteres ou com caractere de controle é
  recusado inteiro (`422 idea_title_invalid`).
- **`expected_title` protege contra edição concorrente.** Informe o `title` lido na ideia. Se outra pessoa o mudou
  depois, a resposta é `409 idea_title_changed` com `current_title`: leia a ideia de novo e decida. Um título igual
  ao atual responde `200` sem efeito.
- **Recusas.** Ideia fechada ou descartada responde `409 idea_not_refining`; conversa técnica de épico, `409
  technical_conversation` (o título dela vem do épico).
- **Web.** O cabeçalho da ideia ganha **Editar título** (Enter salva, Esc cancela, contador de 120 caracteres),
  disponível em Aguardando refinamento e Em refinamento. Ao editar o texto, a tela avisa que o título não acompanha
  mais o texto e aponta para **Editar título**.
- **MCP.** A nova tool `update_idea_title(idea_id, title, expected_title)` chama a mesma rota, com as mesmas
  recusas, e a descrição de `update_idea_text` passa a dizer que o título não muda. O catálogo passa de 80 para 81
  operações. A ação também entra no catálogo de ações dos agentes, desligada por padrão, e o agente de Discover
  segue sem acesso às tools de ideia.

## O que não muda

- O registro, a importação de issues e o caminho até o épico continuam gerando o título inicial da mesma forma.
- Iniciar o refinamento e a edição do texto não são afetados por ajustes de título: o título não entra na
  `context_revision`.
- Títulos repetidos em ideias diferentes continuam permitidos.

## Aviso para assistentes e automações

Quem corrigia o título editando a primeira linha com `update_idea_text` passa a ver o título antigo. **Troque** a
correção por `update_idea_title`, passando em `expected_title` o `title` lido em `get_idea`. Ideias que aguardavam
refinamento passam à regra nova no deploy, sem migração: os títulos atuais são mantidos.
