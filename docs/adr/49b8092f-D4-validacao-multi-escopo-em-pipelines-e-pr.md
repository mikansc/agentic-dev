# ADR: Validação multi-escopo em pipelines e reutilização em defaults e presets

## Contexto
Tanto `projects._validate_agents` quanto `boards._validate_steps` validam `Agent.id` consultando somente `Agent.project_id == project_id`. Da mesma forma, `default_agents.ensure_stage_default` (estágios `discover`, `technical`, `card_generation`) e `agent_presets.ensure_preset` (`PR writer`) consultam apenas agentes locais do projeto, criando cópias locais mesmo quando já existe um agente global compatível com o nome esperado (`RF-05`, `RF-08`, `US-05`).

## Decisão
1. **Validação de pipelines**: em `projects._validate_agents` e `boards._validate_steps`, alterar o filtro de agentes conhecidos para `or_(Agent.project_id == project_id, Agent.project_id.is_(None))`.
2. **Precedência em `ensure_stage_default`**: consultar em uma query todos os agentes com `Agent.name.in_(stage.names)` onde `Agent.project_id == project_id OR Agent.project_id IS NULL`, indexando separadamente `local_by_name` e `global_by_name`. Para cada `name` em `stage.names` (`<nome>`, depois `<nome> (padrão)`):
   - Se existir `local_by_name[name]`: reutilizar se `stage.is_compatible(local.can_write, local.command)`; se incompatível, tentar o próximo nome em `stage.names` (não é possível criar outro local com o mesmo nome).
   - Senão, se existir `global_by_name[name]` e `stage.is_compatible(global_.can_write, global_.command)`: reutilizar o agente global.
   - Senão (nenhum local com `name` e nenhum global compatível com `name`): criar o agente padrão **local** com `name`.
3. **Precedência em `ensure_preset`**: buscar primeiro agente local com `preset.name`; não existindo, buscar agente global com `preset.name` compatível (`can_write == preset.can_write` e `command is None` quando `preset.command is None`) e retorná-lo; só criar agente local se nenhum dos dois existir/for compatível.
4. Nunca criar agentes globais automaticamente no seed ou em presets (fora de escopo do PRD).

## Consequências
- Novos projetos reaproveitam automaticamente agentes globais compatíveis (`Arquiteto técnico`, `Gerador de cards`, `Discover`, `PR writer`) sem poluir o catálogo com duplicatas.
- Projetos que optarem por manter uma versão local homônima continuam tendo seu agente local priorizado.
- Agentes globais incompatíveis (ex.: `can_write=True` para Discover) nunca são vinculados a estágios de chat.

## Alternativas
- **Priorizar global sobre local**: descartada porque impediria um projeto de sobrescrever localmente um agente padrão com o mesmo nome.
- **Bloquear criação local se existir global incompatível com `<nome>`**: descartada porque `RF-02` permite coexistência de local e global com o mesmo nome, e o projeto deve conseguir inicializar seu estágio normalmente.