# ADR: Virada única via migrações Alembic no deploy

## Contexto
O PRD exige uma virada única sem perda de histórico (RNF-03): gerar manifestos, clonar agentes com usos distintos, reapontar cadeias, converter todo o histórico, inclusive arquivados (RF-19), registrar notas e remover as chaves legadas. O repositório já fez uma virada por agente via migração (0063, `rollout_summary`).

## Decisão
Fazer a virada em três migrações no mesmo deploy: 0067 (schema aditivo), 0068 (conversão de dados com guarda que aborta se houver card em execução, com lógica congelada no arquivo) e 0069 (remoção das colunas legadas). O agente original fica com a configuração majoritária e as demais viram cópias com sufixo de quadro e coluna e nota da virada.

## Consequências
- Deploy e virada são o mesmo evento, atômico por migração.
- Exige janela sem execuções e Runners v23 antes do deploy.
- O rollback do código depois da 0069 não restaura as chaves, e a reversão é por reajuste de manifestos (RNF-07).

## Alternativas
- **Script operacional separado:** janela inconsistente entre schema e dados.
- **Conversão preguiçosa:** dois formatos permanentes.