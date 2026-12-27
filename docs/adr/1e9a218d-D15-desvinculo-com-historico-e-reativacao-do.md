# ADR: Desvínculo lógico de repositório e reativação

## Contexto
O PRD só permite desvincular um repositório sem trabalho ativo e se restar outro, preservando rótulo e referência histórica em modo somente leitura (RF-05). Também exige relatórios congelados íntegros (RNF-03).

## Decisão
- `DELETE /projects/{id}/repositories/{repository_id}` grava `unlinked_at` e `unlinked_by_id`. O vínculo fica somente leitura e continua referenciado por cards, decisões, épicos e consumo.
- Bloqueios com 409: último vínculo ativo (`last_repository`); cards não arquivados do repositório ou épicos não concluídos nem arquivados que o referenciem (`repository_unlink_blocked`, com a lista).
- Efeitos: padrão de quadro limpo, worktrees liberadas nos runners e pedidos de clone ativos cancelados; os clones nas máquinas ficam.
- Incluir de novo o mesmo repositório reativa o vínculo.

## Consequências
- Histórico, consumo e relatórios mantêm o rótulo sem cópias espalhadas.
- As consultas de vínculos precisam filtrar os ativos, e um apelido reativado é validado de novo.

## Alternativas
- Exclusão física com rótulos desnormalizados: cópias em várias tabelas.
- Vínculo novo a cada reinclusão: histórico e consumo do mesmo repositório divididos.