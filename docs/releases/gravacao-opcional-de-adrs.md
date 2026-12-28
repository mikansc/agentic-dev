# Nota de release: Gravação opcional de ADRs nos projetos

Cada projeto passa a escolher se as ADRs geradas na aprovação de épicos são gravadas como arquivos no repositório
(**Gravar ADRs nos repositórios**, ligada por padrão). Quando desligada, nenhum arquivo de ADR é criado no commit da
branch e o conteúdo é publicado em um **único comentário no PR de feature** via `gh` no Runner. **Atualizar o
`agentic-runner` para o protocolo 21 não é obrigatório** para projetos com a gravação ligada; a atualização só é
necessária para publicar (ou republicar) o comentário único no PR quando a gravação estiver desligada.

## O que muda

- **Escolha por projeto (`projects.write_adrs`).** O cadastro e as configurações do projeto expõem o switch **Gravar
  ADRs nos repositórios** (`write_adrs`, padrão `true`). O diretório de ADRs (`project_repositories.adr_dir`) continua
  obrigatório e preservado mesmo quando a opção é desligada, pronto caso ela seja religada depois.
- **Congelamento na primeira aprovação (`epics.write_adrs`).** Épicos ainda em planejamento acompanham a configuração
  atual do projeto. Na primeira aprovação (`approve_epic`), o valor vigente é congelado em `epics.write_adrs` e não
  muda em reaprovações nem após rodadas de revisão técnica.
- **Prévia na aprovação.** O diálogo de aprovação exibe o destino das ADRs conforme o `write_adrs` efetivo do épico e
  a contagem `adr_count` (arquivos em `adr_dir` quando ligada; comentário único no PR de feature quando desligada).
- **Comentário único no PR (modo desligado).** Quando `write_adrs = false`:
  - `EPIC_DISPATCH` envia `adrs = []`, `adr_dir = None` e `commit_message = "chore(epic): inicia branch de <título>"`.
  - O Runner cria ou atualiza um único comentário Markdown idempotente no PR de feature com as ADRs do épico.
  - Falha ao publicar ou atualizar o comentário (inclusive por Runner no protocolo 19 ou 20) **não bloqueia** a
    criação da branch, a abertura do PR nem a geração de cards: o épico segue para `executing` e o repositório recebe
    `adr_comment_status = "failed"` com aviso e botão **Publicar de novo** na aba **Tarefas**.
- **Republicação isolada (`comment_adrs`).** O botão **Publicar de novo** (disponível apenas na interface web/REST em
  `POST /api/v1/projects/{project_id}/epics/{epic_id}/repositories/{repository_id}/adr-comment/publish`; não há tool
  MCP correspondente) enfileira o job `comment_adrs` na fila de vagas sem alterar `epic.status` nem
  `epic_repositories.prepare_status`.
- **Protocolo 21 aditivo.** `RUNNER_PROTOCOL_VERSION` e `ADR_COMMENT_PROTOCOL_VERSION` sobem para `21` (estendendo
  `EPIC_DISPATCH`, `EPIC_FINISHED` e `EpicAction` com `comment_adrs`). `MIN_RUNNER_PROTOCOL_VERSION` permanece `19` e
  `CARD_ACTIONS_PROTOCOL_VERSION` permanece `20`.
- **Paridade no Servidor MCP.** `create_project`, `update_project` e `create_project_from_template` (somente para
  projeto novo; recusado se `project_id` for informado) aceitam `write_adrs`, e `list_projects`, `get_project` e
  `get_epic` passam a expor o campo.
- **Eventos estruturados de log.** O backend registra `project_write_adrs_changed` ao alterar a opção do projeto e
  `epic_adr_comment_published`, `epic_adr_comment_failed` e `epic_adr_comment_recovered` no ciclo do comentário no PR.

## O que não muda

- **Projetos e épicos existentes não mudam.** A migração `0064_optional_project_adrs` define `projects.write_adrs = true`
  por padrão e marca `epics.write_adrs = true` para todos os épicos que já tiveram aprovação ou preparação iniciada,
  mantendo `NULL` nos épicos apenas em planejamento inicial.
- **Nenhum Runner é desconectado.** Como o mínimo de registro continua sendo o protocolo `19` (`CARD_ACTIONS_PROTOCOL_VERSION = 20`),
  máquinas antigas continuam conectadas e atendendo projetos com `write_adrs = true` sem nenhuma atualização.
- **Permissões e `adr_dir` permanecem intactos.** O fluxo de PR, o `adr_dir` configurado por vínculo e as regras de
  escrita dos agentes funcionam exatamente como antes.

## Como implantar

1. **Implante o backend.** A migração `0064_optional_project_adrs` roda automaticamente no deploy; em ambiente local,
   execute `cd backend && uv sync && uv run alembic upgrade head`.
2. **Atualize o `agentic-runner` (opcional para quem mantém a gravação ligada).** Para publicar e republicar o
   comentário único de ADRs em projetos com `write_adrs = false`, atualize as máquinas para o protocolo 21 (pacote
   `agentic-runner` 0.15.2): `cd runner && uv sync` seguido de `agentic-runner stop && agentic-runner start`.
   Projetos que permanecem com `write_adrs = true` não precisam atualizar o Runner.
3. **Valide os clientes MCP/REST (se aplicável).** Clientes que criam ou atualizam projetos podem começar a enviar
   `write_adrs` (omitido, o padrão é `true`).

## Limites conhecidos

- A republicação manual (**Publicar de novo**) está disponível apenas via interface web e API REST; não há operação
  correspondente no Servidor MCP.
- Se apenas Runners com protocolo `< 21` estiverem online, a preparação de épicos com `write_adrs = false` ainda cria
  a branch e o PR sem arquivos de ADR, registrando `adr_comment_status = "failed"` com orientação para atualizar o
  Runner; o disparo manual de `comment_adrs` falha cedo com a mesma orientação.
