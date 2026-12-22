# ADR: Execução do fallback no Local Runner e protocolo WebSocket v17 aditivo

## Contexto
Na arquitetura atual, `Executor.run_card_job` adquire uma vaga em `self.slots`, bloqueia a worktree do card e executa sequencialmente `job["steps"]` via `_run_step`. O protocolo atual é `v15` (`MIN_RUNNER_PROTOCOL_VERSION = 14`), e `required_harnesses` filtra máquinas antes do disparo. O PRD exige: fallback restrito a cards do Kanban (`RF-08`), checagem prévia de máquina apenas para o harness principal (`RF-09`), tentativa única na mesma vaga sem voltar à fila (`RF-10`, `RNF-06`) e funcionamento normal em máquinas sem a ferramenta de fallback ou com Runner desatualizado até que o modelo principal falhe por motivo elegível (`RF-14`).

## Decisão
1. **Execução local no Runner (`_run_step`):** quando `step.get("fallback")` estiver presente em um `JOB_DISPATCH` de card e a tentativa principal falhar por motivo elegível (`D3`), `_run_step` executa imediatamente uma única tentativa com o `FallbackSpec` dentro do mesmo lock de worktree, mesma vaga de `SlotLimiter` e mesmo `job_id`.
2. **Protocolo v17 aditivo:** incrementar `RUNNER_PROTOCOL_VERSION` / `PROTOCOL_VERSION` de `16` (vínculos de repositório, épico 1e9a218d) para `17` e adicionar `FALLBACK_PROTOCOL_VERSION = 17` + `RunnerConnection.supports_fallback` em `connection_manager.py`, **mantendo `MIN_RUNNER_PROTOCOL_VERSION = 14`**.
   - `StepSpec` recebe `fallback: FallbackSpec | None = None` (omitido na serialização quando `None`). `FallbackSpec` carrega `model`, `title`, `harness`, `effort`, `profile_unavailable: bool = False` e `agent_env: dict[str, str] | None = Field(default=None, repr=False)` (omitido do fio quando `None` e nunca persistido em `agent_snapshot`).
   - `AgentRunFinished` recebe campos aditivos opcionais `fallback: FallbackReport | None = None` e `primary_attempt: PrimaryAttemptReport | None = None`.
3. **Isolamento estrito de escopo (`RF-08`):** `step_specs(..., include_fallback=True)` só é usado em `_send_card_job` (cobrindo cadeia completa, Play isolado e reinício a partir de um passo). `dispatch_epic_job` (`generate_cards`) e `dispatch_discover_turn` (`discover`/`technical`) nunca anexam `fallback`. Cards `type == "epic"` seguem bloqueados nos pontos de entrada atuais.
4. **Resolução de credenciais e checagem sob demanda (`RF-09`, `RF-14`):**
   - `required_harnesses(specs)` continua lendo apenas `step.harness` (nunca `step.fallback.harness`).
   - `provider_profiles.attach_agent_env` resolve também `spec.fallback.agent_env`; caso a descriptografia do perfil do *fallback* falhe (`ProviderProfileUnavailableError`), o disparo do card **não** é abortado — marca-se `spec.fallback.profile_unavailable = True` para falhar somente se o principal falhar por motivo elegível.
   - No Runner v17+, `_ensure_adapter_available(fallback_adapter)` só é chamado após falha elegível do principal; se o binário faltar, reporta `fallback.status = "unavailable_harness"`.
   - Em Runner `v14`/`v15` (`not conn.supports_fallback`), o card roda normalmente; se `AGENT_RUN_FINISHED` chegar como `failed` para um passo que tinha fallback configurado e o erro se enquadrar como elegível (excluindo `outcome == "error"`, `permission_denied`, `handoff`/`verdict` e aplicando o classificador conservador sobre `error`/`output`), o backend preenche `fallback_info` com `status = "outdated_runner"` e compõe o erro com ambos os motivos.
5. **Versionamento SemVer do Runner:** bump `MINOR` em `runner/pyproject.toml` por ser capacidade aditiva retrocompatível no protocolo e no executor.

## Consequências
- **Positivas:** garantia estrutural de mesma vaga e zero fila adicional; acesso direto do classificador a `stderr`, exit code, `OutputParser` e worktree local; zero quebra para máquinas ainda na v14/v15; falha em credencial/binário do fallback nunca impede execuções saudáveis do modelo principal.
- **Negativas / Riscos:** a classificação para runners pré-v17 no backend dispõe apenas de `error` e `output` (sem `stderr` completo), podendo deixar de reconhecer um caso raro cujo detalhe só existia no `stderr` até o usuário atualizar o runner.

## Alternativas
- **Orquestração do fallback pelo backend em dois despachos:** rejeitada por introduzir estado intermediário distribuído de reserva de vaga/worktree, maior latência e complexidade de cancelamento/reconexão.
- **Subir `MIN_RUNNER_PROTOCOL_VERSION` para 16:** rejeitada por contradizer diretamente `RF-14`.