# ADR: Clones por repositório e confirmação em lote

## Contexto
Pedidos de clone (`clone_requests`) e medições (`runner_repo_stats`) são por projeto, com um pedido ativo por (projeto, máquina). O PRD exige:
- só o clone do repositório alvo para cards (RF-19);
- todos os clones numa máquina para o planejamento, com uma confirmação que lista todos os faltantes (RF-09);
- clones organizados por repositório (RF-21);
- exclusão bloqueada por uso em qualquer projeto (RNF-02).

## Decisão
- `clone_requests` ganha `repository_id` e `batch_id`; o pedido ativo é único por (repositório, máquina); `runner_repo_stats` passa a ser por (máquina, repositório).
- Card e preparação esperam o clone do seu repositório; planejamento e geração exigem uma máquina v16 com todos os repositórios exigidos.
- Se faltarem clones, abre-se um lote na máquina com menos faltantes, desempatando pela menos ocupada. Confirmar envia um `CLONE_REQUEST` por faltante na máquina escolhida; recusar encerra o lote.
- O item retoma quando o lote conclui. Se um pedido falhar ou for recusado, o item falha nomeando o repositório e o motivo, e os clones concluídos ficam.
- O REST de clones e `/runners/me` passam a ser organizados por repositório.
- A exclusão continua bloqueada por qualquer job ou turno que use a pasta.

## Consequências
- O caso Máquina A/B do PRD termina com todos os repositórios numa só máquina.
- O serviço de clones ganha o estado de lote; o modal, os eventos e as telas de máquinas mudam de formato.

## Alternativas
- Uma confirmação por repositório: repositórios em máquinas diferentes e vários modais.
- Clonar sem confirmação: contraria RF-09.
- Pedido único por projeto com lista em JSON: sem progresso nem retentativa por repositório.