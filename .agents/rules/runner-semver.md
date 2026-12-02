---
trigger: always_on
description: SemVer versioning and automatic release rules for agentic-runner (runner/).
---

# Versionamento SemVer do Runner (`runner/`)

Toda alteração em `runner/` deve resultar em uma nova versão SemVer (`MAJOR.MINOR.PATCH`) com tag `runner/vX.Y.Z`.

## Fonte única da verdade
- A versão vive exclusivamente em `runner/pyproject.toml` (`[project].version`).
- `runner/agentic_runner/__init__.py` lê a versão via `importlib.metadata`; **nunca** defina `__version__` hardcoded.
- Para bumpar manualmente, use sempre `cd runner && uv version --bump <patch|minor|major>` (atualiza `pyproject.toml`, `uv.lock` e `.venv` juntos).
- `PROTOCOL_VERSION` em `runner/agentic_runner/client.py` é independente da versão SemVer do pacote e só deve ser incrementada quando houver mudança no protocolo WebSocket com o backend.

## Critérios SemVer
- **MAJOR (`X.0.0`)**: breaking changes na CLI (`agentic-runner`), no formato de `config.toml`/`state.json`, remoção de flags/variáveis de ambiente, ou mudança de `PROTOCOL_VERSION` incompatível com versões anteriores.
- **MINOR (`0.X.0`)**: novas funcionalidades retrocompatíveis (novos comandos/opções de CLI, novos harnesses suportados, capacidades aditivas no executor ou protocolo).
- **PATCH (`0.0.X`)**: correções de bug, melhorias internas, refatorações, ajustes de logs/testes/documentação e atualizações de dependências sem breaking change.

## Fluxo em PRs e automação na `main`
- Use **Conventional Commits** no título do PR/commits:
  - `feat!:` / `fix!:` / `BREAKING CHANGE:` → `major`
  - `feat:` ou `feat(runner):` → `minor`
  - `fix:`, `chore:`, `refactor:`, `docs:`, `test:` → `patch`
- Se o PR fizer bump explícito com `uv version --bump ...`, a automação na `main` preserva a versão escolhida e apenas cria a tag `runner/vX.Y.Z` e o GitHub Release.
- Se o PR alterar `runner/**` sem alterar `[project].version`, o workflow `.github/workflows/auto-version-runner.yml` no merge para `main` calcula o bump SemVer pelos commits, atualiza `runner/pyproject.toml` e `runner/uv.lock`, cria a tag `runner/vX.Y.Z` e aciona `.github/workflows/release-runner.yml` para testar, buildar e publicar o GitHub Release.
