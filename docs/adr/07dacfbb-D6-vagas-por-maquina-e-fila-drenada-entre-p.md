# ADR: Vagas por máquina e drenagem de fila por dono

## Contexto
A orquestração de vagas da feature 028 é por projeto: um lock por projeto, a fila por projeto e o limite `projects.max_parallel`. Com o runner por máquina atendendo vários projetos, uma vaga liberada precisa servir cards de qualquer projeto daquela máquina.

## Decisão
O limite é `runners.max_parallel`. O lock de vaga e a drenagem são por dono (usuário): quando uma vaga abre ou um runner do dono conecta, as filas de todos os projetos desse dono são drenadas em ordem global de chegada. `queued` significa que não há runner online do solicitante para o projeto; `waiting_slot` significa que há, mas sem vaga.

## Consequências
- O CA-05 e o CA-11 são atendidos entre projetos.
- A posição na fila passa a ser por dono.
- O orquestrador ganha consultas que cruzam projetos.

## Alternativas
- **Fila por projeto com limite por máquina:** rejeitada porque as vagas de um projeto ficam presas.
- **Lock global:** rejeitado por serializar todos os usuários.