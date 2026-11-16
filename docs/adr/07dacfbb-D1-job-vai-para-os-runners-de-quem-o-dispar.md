# ADR: Roteamento de jobs pelo usuário que os disparou

## Contexto
Hoje o runner pertence a um projeto, e qualquer runner do projeto recebe qualquer job dele. Na Entrega 1, o runner passa a ser por máquina e por usuário (token pessoal) e atende vários projetos. Cards, épicos e turnos de discover não registram quem os disparou, e o PRD diz que a tela do runner e o aviso do Kanban valem para os runners do próprio usuário.

## Decisão
Cada job é despachado apenas para runners do usuário que o disparou. A coluna `requested_by_id` em `task_cards`, `epics` e nos turnos de discover registra esse usuário a cada disparo (mover, `retry`, `restart`, aprovar, enviar mensagem), e o avanço automático herda o valor do passo anterior. Entre as máquinas desse usuário, o backend escolhe a de menor ocupação, com vaga e que atenda o projeto.

## Consequências
- O código do repositório e as credenciais dos agentes só rodam na máquina de quem pediu.
- `queued` passa a significar "o solicitante não tem runner online que atenda o projeto".
- Um card disparado por alguém sem runner não é executado por colegas.
- Toda rota de disparo precisa repassar o usuário atual.

## Alternativas
- **Pool compartilhado entre usuários:** rejeitado por segurança e por deixar o aviso do RF-17 ambíguo.
- **Dono fixo por projeto:** rejeitado porque exige um vínculo manual fora do escopo.
- **Dono do épico para os cards do épico:** rejeitado por ser inconsistente com cards avulsos e com quem move o card.