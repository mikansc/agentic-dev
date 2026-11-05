# Nota de release: Cadastro de modelos

A instância passa a ter um catálogo de modelos, na página **Modelos** de Configurações (`/settings/models`), e o runner
passa a enviar o modelo do agente ao Claude. Esta nota é para quem implanta a entrega.

## O que muda

- **Agentes com modelo passam a usá-lo de fato.** Até aqui o valor era guardado, mas os comandos padrão não o enviavam.
  Com o runner atualizado, eles rodam com `--model <identificador>` em cards, Discover, refinamento técnico e geração
  de cards. Isso pode mudar custo e qualidade; acompanhe a quebra por modelo em
  [Consumo do Claude](../../README.md#consumo-do-claude).
- **Identificadores antigos ou errados passam a falhar a execução.** Um valor que antes era ignorado agora chega ao
  Claude, e a falha aparece nos logs da execução.
- **O runner precisa ser atualizado para isso valer.** O protocolo continua na versão 7, então o runner antigo não é
  recusado: ele segue rodando sem `--model`, sem nenhum aviso, e o modelo dos agentes continua sem efeito.

## O que não muda

- Agentes sem modelo seguem o padrão do Claude, sem `--model`.
- Agentes com `command` próprio executam exatamente como antes.
- Templates de `--agent-command` sem `{model_flags}` executam exatamente como antes. Para enviar o modelo, acrescente o
  placeholder ao template.

## Como implantar

1. **Implante o backend.** A migração `0019` roda sozinha no deploy; em ambiente local, rode `alembic upgrade head`.
   Ela cria uma entrada no catálogo para cada valor distinto do campo Modelo dos agentes e vincula os agentes a ela.
   Agentes sem modelo ficam em "modelo padrão".
2. **Revise a página Modelos logo em seguida**, antes de atualizar o runner (veja abaixo).
3. **Atualize o runner** em cada máquina e reinicie-o. A partir daí, os agentes com modelo passam a usá-lo.

Se o runner for atualizado antes da revisão, os identificadores errados já começam a falhar as execuções.

## Revisão da página Modelos

Nenhum aviso na interface nem marcador no banco aponta as entradas importadas: a revisão depende desta nota. Editar e
excluir exigem `settings.manage`; sem essa permissão, a página é somente leitura.

Para cada entrada:

- **Confira o identificador.** As entradas importadas não passaram pela validação do cadastro, então podem ter espaços
  ou começar com `-`. Valores que diferem só em maiúsculas, como `Sonnet` e `sonnet`, viram entradas separadas.
- **Corrija o que estiver errado.** A alteração vale para todos os agentes vinculados, e a página mostra esses agentes
  antes de salvar. O identificador é único: uma entrada não pode receber um valor que outra já usa.
- **Exclua o que não deve ficar.** Para excluir uma entrada em uso, digite o título dela; os agentes vinculados voltam
  ao modelo padrão.
- **Dê um título legível, se quiser.** A importação repete o identificador no título, e editar só o título não afeta
  os agentes.

Se uma execução falhar depois da atualização, confira nos logs do card se o motivo é o modelo e corrija a entrada na
página Modelos.
