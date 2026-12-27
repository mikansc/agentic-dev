# ADR: Repositórios impactados nas decisões técnicas

## Contexto
As decisões técnicas (`tech_decision_versions`) não dizem onde o código muda, e o envelope `decisions` não tem campo para isso. A preparação seletiva (RF-12) depende de cada decisão declarar seus repositórios (RF-11).

## Decisão
- `tech_decision_versions.repository_ids` (lista JSON de vínculos), imutável por versão; as versões existentes recebem o vínculo legado.
- Envelope `decisions[].repositories`, com referências por apelido, `owner/repo` ou pasta do workspace, resolvidas no fechamento. Referência desconhecida falha o fechamento e mantém a rodada aberta.
- Campo omitido em projeto de um repositório: vale o único vínculo. Lista vazia em projeto multi-repo: decisão de nível do projeto (D10).
- O contexto dos turnos técnicos, `TECH_DECISIONS_FORMAT`, `TECH_CLOSE_INSTRUCTION` e o prompt do Arquiteto técnico passam a tratar repositórios.

## Consequências
- Rodadas de revisão podem mudar os repositórios de uma decisão (gerando nova versão).
- Agentes já semeados recebem o formato novo pela mensagem de fechamento, sem migração de dados.

## Alternativas
- Guardar rótulos: quebram com renomeações.
- Inferir de `impacts`: não determinístico.
- Repositórios na decisão e não na versão: perde o histórico.