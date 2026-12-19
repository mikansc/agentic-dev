# ADR: Persistência da execução isolada de um agente

## Contexto
O Play precisa sobreviver à fila (`queued`, `waiting_slot`, `waiting_clone`), ao reinício do backend (a carência v15 reconstrói jobs a partir de cards em `running`) e à perda do runner. Além disso, o fim do job precisa saber que o job era isolado.

Hoje só existe `resume_step_index`:
- não guarda o passo 0;
- é zerado no despacho;
- não registra o agente pedido;
- é revalidado por `validate_resume`, que exige os anteriores com sucesso.

Pelo número de passos, um job de passo único não se distingue de um Reiniciar do último passo.

## Decisão
- Adicionar `task_cards.isolated_step_index` e `task_cards.isolated_agent_id` (nulos), que registram a intenção. Ficam no card até um estado terminal ou até uma ação que redefina a execução, e são preservados em `runner_disconnected`.
- Adicionar `agent_runs.isolated` (booleano, padrão `false`), gravado no despacho. É a fonte da verdade do escopo do job no fim e no histórico.
- Centralizar a limpeza num helper usado por todos os caminhos que hoje limpam `resume_step_index`.
- Migração `0047`, aditiva e com downgrade que remove as colunas.

## Consequências
- Execuções antigas ficam com `isolated=false`, e o comportamento atual não muda.
- A revalidação na fila compara o `agent_id` gravado com o agente atual do passo.
- Esquecer de limpar num caminho deixaria o card preso como Play. Por isso o helper é único e há testes por caminho.

## Alternativas
- Reaproveitar `resume_step_index` com uma flag: rejeitada (perde o passo 0, é zerado no despacho, revalidação incompatível com RF-04).
- Deduzir pelo número de passos do job: rejeitada (ambígua com o Reiniciar do último passo).
- Coluna JSON de execução pendente: rejeitada por falta de tipo e de consulta simples.