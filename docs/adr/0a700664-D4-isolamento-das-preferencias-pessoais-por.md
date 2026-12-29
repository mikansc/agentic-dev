# ADR: CODEX_HOME isolado do Runner para execuções da plataforma

## Contexto
O PRD exige ignorar as preferências pessoais do Codex (instruções, ferramentas extras, permissões) preservando o login local e a conexão MCP com a plataforma, e retomar sessões entre turnos. O Codex lê toda a configuração, as credenciais e as sessões de `CODEX_HOME` (padrão `~/.codex`) e não tem flag que desligue seletivamente as fontes de configuração.

## Decisão
O Runner usa um `CODEX_HOME` persistente e próprio (`<runner_home>/codex-home`). Nele, `auth.json` é um link simbólico para o da pessoa e `config.toml` é gerado contendo só a seção `[mcp_servers.agentic-dev]` da configuração pessoal. As configurações de cada execução vão por `-c`. As sessões ficam nesse diretório.

## Consequências
- O comportamento é igual em qualquer máquina, e preferências permissivas não afrouxam as restrições.
- O login e a renovação de token continuam sendo da pessoa, e a plataforma não manipula credenciais.
- A retomada funciona porque o diretório é persistente.
- Há acoplamento ao layout do `CODEX_HOME`, o que exige teste de contrato e validação por versão.
- Execuções concorrentes não disputam arquivo, porque as configurações por execução vão na linha de comando.

## Alternativas
- **Usar `~/.codex` com sobrescritas:** não isola o `AGENTS.md` pessoal, os perfis nem os MCPs extras. Rejeitada.
- **Diretório temporário por execução:** perde as sessões. Rejeitada.
- **Copiar `auth.json`:** a renovação de token diverge e derruba o login. Rejeitada.