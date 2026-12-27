# ADR: Preparação sequencial por repositório com retentativa seletiva

## Contexto
Hoje a preparação é um job por épico (`prepare`, depois `generate_cards`), que ocupa uma vaga e entra na fila do projeto. O PRD deixou em aberto se os repositórios afetados preparam em sequência ou em paralelo, e exige retentativa só dos pendentes ou com falha (RF-13).

## Decisão
- Um `EPIC_DISPATCH` por repositório afetado, um de cada vez por épico (`epics.job_repository_id`), cada um numa máquina do solicitante que tenha o clone daquele repositório.
- Sucesso marca a linha como `done` e despacha o próximo repositório herdando a vaga. No fim vem a geração de cards (primeira aprovação ou repositório novo) ou a execução.
- Falha marca a linha como `failed` e o épico como `prepare_failed`, com o repositório nomeado; os seguintes não são tentados.
- «Tentar de novo» recomeça no primeiro repositório não concluído; com todos concluídos, refaz a geração.

## Consequências
- A fila de vagas continua com um item por épico e respeita `max_parallel` (RNF-02).
- O tempo total é a soma dos repositórios, e um repositório com falha segura os seguintes até a retentativa.

## Alternativas
- Paralelo, um job por repositório na fila: mais rápido, mas com vários itens por épico, conclusões concorrentes e nova UI de fila.
- Job único multi-repo: exige todos os clones numa máquina e perde granularidade de falha.