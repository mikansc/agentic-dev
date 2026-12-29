# ADR: Protocolo WebSocket v21 aditivo e publicação não bloqueante de ADRs no PR

## Contexto
O Runner atual fala o protocolo 20 (`MIN_RUNNER_PROTOCOL_VERSION = 19`). `RNF-01` exige que projetos com `write_adrs = true` funcionem sem atualizar máquinas do Runner, enquanto `RF-21` e `RF-22` exigem que, no modo desligado (`write_adrs = false`), falhas ao publicar o comentário — inclusive por Runner desatualizado — não bloqueiem a criação da branch, a abertura do PR nem a geração de cards, exibindo aviso por repositório com orientação de atualização.

## Decisão
- Incrementar `RUNNER_PROTOCOL_VERSION` / `PROTOCOL_VERSION` para `21` (`ADR_COMMENT_PROTOCOL_VERSION = 21`), mantendo `MIN_RUNNER_PROTOCOL_VERSION = 19` e `CARD_ACTIONS_PROTOCOL_VERSION = 20`.
- Estender `EpicAction` com `"comment_adrs"`, `EpicDispatch` com `write_adrs: bool = True`, `adr_comment: str | None = None` e `adr_comment_id: int | None = None`, e `EpicFinished` com `adr_comment_status`, `adr_comment_error`, `adr_comment_id` e `adr_comment_url`.
- No modo desligado, enviar `adrs = []`, `adr_dir = None` e `commit_message = "chore(epic): inicia branch de <título>"`.
- No Runner v21+, isolar a chamada de publicação/atualização do comentário em `_epic_prepare` e `_epic_update_adrs` para que falhas devolvam `EPIC_FINISHED.status = "success"` com `adr_comment_status = "failed"`.
- Em `prepare`/`update_adrs` com `write_adrs = false`, preferir Runner `>= 21` do solicitante quando houver, mas aceitar Runner v19/v20 caso seja o único disponível: o Runner legado prepara branch e PR sem arquivos de ADR, e o backend registra `adr_comment_status = "failed"` orientando atualizar o Runner para o protocolo 21.

## Consequências
- Zero regressão ou desconexão de Runners existentes no deploy (`RNF-01` confirmado).
- O commit inicial da branch no modo desligado nunca menciona ADRs, mesmo quando executado por um Runner v19/v20.
- Falhas de comentário jamais interrompem a sequência de repositórios nem a geração de cards.

## Alternativas
- Subir `MIN_RUNNER_PROTOCOL_VERSION` para 21: quebraria `RNF-01` desconectando Runners de projetos no modo ligado.
- Publicar o comentário pelo backend via GitHub App: o GitHub App da instância não gerencia PRs (toda operação de PR usa a credencial local do `gh` CLI no Runner) e quebraria `RF-24` e o princípio de soberania local.