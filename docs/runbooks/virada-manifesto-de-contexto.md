# Runbook: virada para o manifesto de contexto por agente

Operação de deploy do épico "Manifesto de contexto por agente" (04edd5a0, D12; RF-18, RF-19, RNF-03, RNF-07). A
migração `0068` gera os manifestos, clona agentes com usos distintos, reaponta as cadeias e converte todo o
histórico de handoffs. Ela roda sozinha no deploy (início do container) e **aborta** se a janela não estiver
drenada. A `0067` (schema aditivo) e a `0069` (remoção das chaves legadas) fazem parte do mesmo deploy.

## 1. Antes do deploy: drenar a janela

A `0068` não converte com card em execução. Ela aborta, sem alterar nada, se houver:

- card com `status = 'running'` ou com `current_job_id` preenchido;
- execução de agente de card (`agent_runs`) em `running`.

Cards na fila (`queued`, `waiting_slot`, `waiting_clone`) **não** bloqueiam e **não** são alterados: eles despacham
no protocolo v23 depois do deploy.

1. Pare de mover cards para colunas com agentes (ou desligue a Execução Agêntica dos cards em andamento).
2. Espere os cards em execução terminarem, ou cancele-os (Cancelar no card).
3. Confira no banco que não sobrou nada:

   ```sql
   SELECT count(*) FROM task_cards WHERE status = 'running' OR current_job_id IS NOT NULL;
   SELECT count(*) FROM agent_runs WHERE card_id IS NOT NULL AND status = 'running';
   ```

   Os dois resultados devem ser `0`.

## 2. Antes do deploy: Runners na v23

O protocolo v23 (contexto por passo e gravação do handoff a cada agente) é obrigatório. Runner antigo é recusado.

1. Em cada máquina, atualize o pacote `agentic-runner` (versão com protocolo 23) e reinicie o Runner.
2. Confira em **Configurações → Runners** que todos aparecem conectados e na v23. Runner desatualizado não recebe
   jobs de card: o card fica em `queued` com o aviso "Runner desatualizado".

## 3. Ensaio em cópia da base (obrigatório)

Não existe teste automatizado de migração (regra do repositório). Ensaie em uma cópia da base de produção:

1. Restaure um dump em um banco descartável e aponte `DATABASE_URL` para ele.
2. Com a janela da cópia drenada, rode `alembic upgrade head` em `backend/` (para parar antes da remoção das chaves,
   `alembic upgrade 0068`).
3. Confira:
   - agentes de coluna com `context_manifest` preenchido e `rollout_summary->>'rollout' = '0068'`;
   - agentes com usos distintos copiados com o sufixo `— <quadro> / <coluna>` e os passos (`pipeline_steps`)
     apontando para a cópia;
   - `SELECT count(*) FROM card_handoffs WHERE seq IS NULL OR agent_name IS NULL;` retorna `0`, inclusive de cards
     arquivados;
   - cards na fila com o mesmo `status` de antes.
4. Rode `alembic downgrade 0067` na cópia para conferir a reversão (best effort: limpa a conversão, remove as
   cópias e restaura os resumos 0063).

## 4. Deploy

1. Implante o backend. A migração roda no início do container. Se ela abortar, a mensagem lista os cards ou
   execuções que impedem a virada: volte à seção 1, drene e reimplante.
2. Revise os agentes afetados: a nota da virada aparece no cadastro de cada agente (enquanto ele estiver na versão
   da virada) com o que ele lê e entrega e as cópias criadas.
3. Revise as regras sem cobertura: passos de colunas que nem produzem nem consomem handoff recebem card e épico e
   nenhum campo de handoff. Ajuste o manifesto do agente se ele precisar de mais.
4. Revise colunas em que o agente `PR writer` anteceda um passo com `chain_previous=True`: a regra (d) prevalece
   sobre (a) e (c), então o `PR writer` fica com `produce = None` e o passo seguinte lê `previous_step` sem produtor
   direto.

## 5. Reversão

Depois da `0069` o rollback do código não restaura as chaves legadas (RNF-07). A reversão oficial é reajustar os
manifestos dos agentes no cadastro. O `alembic downgrade` da `0068` é best effort e só vale antes de a `0069` rodar.
