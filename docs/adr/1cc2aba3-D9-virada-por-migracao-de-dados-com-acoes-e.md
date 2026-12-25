# ADR: Virada das ações e skills por migração de dados

## Contexto
Os agentes existentes não têm seleção de ações, e a lista de skills deles era só uma sugestão. O PRD pede preenchimento automático com 90 dias de uso, sem as ações proibidas, com nova versão e um resumo visível. O histórico já registra as ferramentas usadas por passo (`usage_record_steps.tools`) e as skills por execução (`agent_runs.skills_called`). As migrações rodam no start do container (`deploy/Dockerfile`).

## Decisão
A migração `0063` (`backend/alembic/versions/0063_agent_actions_rollout.py`) preenche, só para agentes usados em passos de pipeline de coluna, `actions` com as operações exatas usadas em passos de coluna, nos 90 dias com detalhe, sem as bloqueadas. `skills` recebe as skills usadas. A versão sobe e o resumo fica em `rollout_summary`, exibido enquanto a versão do agente for a da virada. A migração usa uma cópia congelada do catálogo. O downgrade restaura as skills anteriores.

## Consequências
- A virada é atômica com o deploy e vale a partir do próximo despacho.
- Agentes sem histórico ficam vazios e marcados (`no_history`).
- Agentes fora de pipelines de coluna mantêm skills, ações e versão.
- O resumo (`rollout_summary`) é somente leitura na API e a interface o oculta quando a versão do agente muda.
- Usos raros fora da janela exigem ajuste manual.

## Alternativas
- Completar grupos inteiros: menos economia.
- Serviço no start ou endpoint de administração: sem atomicidade e com risco de rodar duas vezes.
- Não preencher agentes de outros harnesses: o fallback no Claude ficaria sem ações.