# Research: Servidor MCP do Agentic Dev

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-10-25

Todas as marcações NEEDS CLARIFICATION da spec foram resolvidas na sessão de clarificação (processo local,
token de acesso pessoal, sem excluir entrega, escopos, validade). As decisões abaixo cobrem o "como".

---

## R1. Onde fica o código do servidor MCP e como é distribuído

- **Decision**: novo pacote Python `mcp-server/` na raiz do repositório (pacote `agentic_mcp`, comando
  `agentic-mcp`), irmão de `backend/` e `runner/`, com `pyproject.toml` próprio (hatchling, como o runner).
  Instalação sem clonar: `uvx --from "git+https://github.com/mikansc/agentic-dev#subdirectory=mcp-server" agentic-mcp`.
  Transporte **stdio**: o cliente MCP inicia o processo e conversa por stdin/stdout.
- **Rationale**: FR-015 (processo local iniciado pelo cliente, sem portas abertas). Python 3.12 segue o
  Princípio IV, e o padrão de pacote é o mesmo do runner. `uvx` permite instalar com uma linha, o que atende
  ao SC-001 (menos de 5 minutos).
- **Alternatives considered**: módulo dentro de `runner/` (rejeitado: o runner exige token de projeto e roda
  por projeto, enquanto o MCP é por usuário e atende vários projetos); pacote npm/TypeScript (rejeitado: o
  Princípio IV fixa Python para o backend e o CLI); transporte HTTP/SSE local (rejeitado: abriria uma porta
  local, e o endpoint remoto ficou para uma versão futura).

## R2. SDK MCP

- **Decision**: SDK oficial `mcp` (Python, `mcp.server.fastmcp.FastMCP`) para declarar as operações
  (*tools*), com `httpx.AsyncClient` para chamar a API REST.
- **Rationale**: o FastMCP gera o JSON Schema dos parâmetros a partir de type hints e `pydantic.Field(description=…)`,
  o que atende ao FR-002 sem escrever schemas à mão. Também suporta *tool annotations* (`readOnlyHint`,
  `destructiveHint`, `idempotentHint`) e o campo `instructions` do servidor. O `httpx` já é dependência de
  teste do backend e aceita `ASGITransport`, que permite testes de integração em processo (R11).
- **Alternatives considered**: implementar o protocolo JSON-RPC à mão (rejeitado: muito código e risco de
  divergir da especificação); `fastmcp` de terceiros (rejeitado: o SDK oficial já inclui o FastMCP).

## R3. O MCP como cliente fino da API REST

- **Decision**: cada operação MCP chama um ou mais endpoints existentes de `/api/v1`. O MCP **não** acessa o
  banco nem reimplementa regras. As únicas regras próprias do MCP são: confirmação explícita para excluir
  agente e arquivar entrega (FR-010), paginação e truncamento dos resultados (FR-012), remoção de segredos (FR-013) e tradução
  de erros (FR-011).
- **Rationale**: FR-007/FR-008 e a premissa "o Agentic Dev é a única fonte de verdade". As rotas REST já
  fazem o broadcast via `ConnectionManager` (ex.: `agents.py::_notify`, `deliveries._broadcast`,
  `orchestrator.trigger_column`), então a atualização em tempo real na interface (SC-004) e o disparo de
  agentes no runner acontecem sem mudanças.
- **Alternatives considered**: o MCP chamar os services do backend diretamente (rejeitado: exigiria acesso ao
  banco a partir da máquina do desenvolvedor, o que viola o FR-015 e o Princípio I).

## R4. Token de acesso pessoal (PAT): formato e armazenamento

- **Decision**: valor `agd_pat_` + `secrets.token_urlsafe(32)` (256 bits). O banco guarda apenas o SHA-256
  (`hash_token`, já existente em `app/core/security.py`) e um prefixo de exibição de 6 caracteres após o
  prefixo fixo. Nova tabela `personal_access_tokens` (migração `0006`, [ADR-0007](adr-0007-personal-access-tokens.md)).
  O dono é identificado por `owner_username`, já que não existe tabela de usuários e o login é o nome do
  HTTP basic auth.
- **Rationale**: é o mesmo esquema do token do runner (hash SHA-256 de valor aleatório, prefixo exibível).
  Com 256 bits de entropia, um hash lento (bcrypt) não acrescenta segurança e custaria tempo em toda
  requisição. O prefixo `agd_pat_` facilita a detecção por *secret scanners* e diferencia o PAT do token do
  runner (`proj_tok_`).
- **Alternatives considered**: JWT assinado (rejeitado: a revogação imediata, exigida pelo FR-016, obrigaria a
  manter uma lista de revogação no banco de qualquer forma); reutilizar o login basic auth no MCP
  (rejeitado na clarificação: a senha compartilhada não é revogável por cliente).

## R5. Autenticação por PAT na API

- **Decision**: substituir `BasicAuthMiddleware` por `AuthMiddleware` (`app/core/auth.py`), que:
  1. Com `Authorization: Bearer agd_pat_…`: aceita **apenas** em caminhos `/api/v1/*`, exceto `/api/v1/tokens*`.
     Busca o hash no banco e recusa com **401** `code="unauthenticated"` se o token não existe, foi revogado ou
     expirou. Recusa com **403** `code="token_read_only"` um token `read` em método diferente de
     `GET`/`HEAD`/`OPTIONS`. Se o token for aceito, grava `state.username = owner_username`,
     `state.auth_method = "token"` e `state.token_scope`.
  2. Sem Bearer: mantém o comportamento atual (basic auth quando configurado, usuário local caso contrário).
  3. Bearer em outro caminho (SPA, `/ws/clients`, `/api/v1/tokens`): **401**, porque o PAT não substitui o
     login da interface (FR-017).

  O middleware fica sempre instalado. Sem basic auth configurado, o PAT continua funcionando, o que permite
  testes locais. `last_used_at` é atualizado no máximo uma vez por minuto por token, para não gerar uma
  escrita a cada requisição.
- **Rationale**: o escopo por método HTTP é uma regra única e verificável, que vale para qualquer rota atual
  ou futura (FR-018), sem precisar marcar rota por rota. Como as permissões continuam vindo de
  `permissions_for(CurrentUser)`, o token nunca concede mais do que o dono tem (FR-018). A consulta ao banco
  em cada requisição garante a revogação imediata (FR-016). Os erros seguem o formato `{"detail", "code"}` dos
  `DomainError`.
- **Alternatives considered**: dependência FastAPI por rota (rejeitado: seria fácil esquecer em uma rota nova
  e exigiria mexer em todos os routers); cache de tokens em memória (rejeitado: atrasaria a revogação);
  permitir PAT no `/ws/clients` (rejeitado: o streaming continua só na interface web, segundo as premissas da spec).

## R6. Gestão dos tokens (API e interface)

- **Decision**: `GET /api/v1/tokens` (tokens do usuário atual), `POST /api/v1/tokens`
  `{name, scope: "read"|"write", expires_in_days: 30|90|null}` (devolve o valor uma única vez) e
  `DELETE /api/v1/tokens/{id}` (revoga: grava `revoked_at`, mantém a linha). Só são aceitos com login da
  interface; um PAT não gera nem revoga PATs. Na interface, uma nova página `/tokens` ("Tokens de acesso"),
  aberta por um ícone de chave na navbar, ao lado da engrenagem das Configurações globais.
- **Rationale**: FR-016, FR-018 e FR-019. Os tokens são de cada usuário, não da instância, e por isso não
  ficam na página de Configurações globais (que só administradores editam). A revogação lógica mantém
  "último uso" e "revogado em" visíveis para auditoria.
- **Alternatives considered**: seção dentro de `/settings` (rejeitado: mistura configuração da instância com
  credenciais pessoais e confunde as permissões); exclusão física ao revogar (rejeitado: perde o histórico).

## R7. Catálogo de operações e nomes

- **Decision**: 36 operações com nomes em inglês `snake_case` (verbo_objeto, como no código), descrições e
  mensagens em português. Cada operação declara `readOnlyHint`, e `delete_agent` e `archive_delivery`
  declaram também `destructiveHint`. O servidor envia `instructions` com o fluxo do Agentic Dev (projeto →
  entrega → fases → Lista de Tarefas → Kanban) e a dica "use `list_projects` para descobrir IDs". Catálogo
  completo em [contracts/mcp-tools.md](contracts/mcp-tools.md).
- **Rationale**: SC-007 (operação certa na primeira tentativa) depende de nomes previsíveis e descrições que
  digam quando usar cada operação. Os nomes em inglês seguem o código e a convenção dos clientes MCP; o texto
  em português segue a premissa da spec.
- **Alternatives considered**: uma operação genérica `call_api(method, path)` (rejeitada: não respeita o
  FR-002 e deixa o assistente "adivinhar" rotas); expor recursos MCP (*resources*) para leitura (adiado:
  o suporte nos clientes é desigual, e *tools* funcionam em todos).

## R8. Divergências entre a spec e as regras vigentes

- **Decision**:
  - **Desarquivar entrega**: a spec cita "desarquivar" (FR-004 e o edge case "exceto desarquivar"), mas o
    arquivamento é permanente para todos os usuários (feature 007, FR-016; `POST …/unarchive` sempre responde
    `delivery_archive_permanent`). Pelo FR-007 (mesmas regras da web), o MCP **não** oferece
    `unarchive_delivery`, e a descrição de `archive_delivery` avisa que a ação é permanente. Por ser
    irreversível, `archive_delivery` exige `confirm=true`, como `delete_agent` (FR-010). A spec foi corrigida
    na clarificação (FR-004, FR-010 e edge cases).
  - **Criar cards**: além de `create_card` (um card avulso no Backlog), os cards da Lista de Tarefas nascem
    ao avançar da fase Lista de Tarefas para Execução (`advance_delivery` faz o parse das tarefas). As duas
    formas são expostas, e as descrições explicam a diferença.
  - **Rodar o pipeline de uma fase**: a interface permite (`POST …/stages/{phase}/run`), e a premissa
    "tudo que a interface web permite" inclui essa ação. Ela entra como `run_phase_pipeline`.
  - **Editar configurações globais**: o FR-003 pede apenas a leitura, e o FR-006 não lista a escrita, por isso
    o MCP só oferece `get_global_settings`.
- **Rationale**: o FR-007 prevalece sobre listas pontuais da spec quando elas contradizem uma regra já vigente.
- **Alternatives considered**: expor `unarchive_delivery`, que sempre falharia (rejeitado: induz o assistente
  ao erro e desperdiça uma chamada).

## R9. Erros (FR-011)

- **Decision**: o MCP converte cada falha em um resultado de erro da operação (`isError: true`), com texto
  `"<categoria>: <mensagem>"` seguido de um JSON com detalhes. As categorias são fixas: `nao_encontrado`
  (404), `validacao` (422, com `campo` e `regra` de cada item de `detail`), `conflito` (409, com o `code` do
  backend, ex.: `runner_offline`, `phases_changed`, `phases_locked`, `job_running`), `sem_permissao` (403,
  inclui `token_read_only`), `nao_autenticado` (401) e `indisponivel` (falha de conexão, timeout ou 5xx).
  O timeout padrão é de 15 s (`AGENTIC_MCP_TIMEOUT`). Erros de entrada detectados no próprio MCP (ex.:
  `delete_agent` ou `archive_delivery` sem `confirm`) usam `validacao`.
- **Rationale**: categorias estáveis permitem que o assistente reaja (ex.: em `phases_changed`, reler e tentar
  de novo). O timeout evita espera indefinida (edge case "Agentic Dev indisponível"). A mensagem do backend é
  repassada sem alteração, para manter "a mesma mensagem da web" (US2-3).
- **Alternatives considered**: lançar exceções de protocolo JSON-RPC (rejeitado: muitos clientes as mostram
  como falha de transporte e não as repassam ao modelo).

## R10. Paginação, truncamento e segredos (FR-012, FR-013)

- **Decision**:
  - As listas da API REST não são paginadas. O MCP pagina no cliente, com `limit` (padrão 50, máximo 200) e
    `offset`, e devolve `{items, total, offset, limit, next_offset}`. `next_offset` é `null` quando não há
    mais itens.
  - Logs: o MCP pede até 2000 linhas à API (`?limit=2000`, filtrável por `job_id`) e pagina no cliente
    (padrão 200 linhas). Também corta campos de texto longos (`chunk`, conteúdo de fase, `response` de run)
    em 20.000 caracteres, com `truncated: true` e instrução de como obter o restante (`offset`, `job_id` ou
    o relatório na interface).
  - Segredos: um sanitizador recursivo remove as chaves `runner_token`, `runner_token_prefix`, `token` e
    `token_hash` de toda resposta antes de devolvê-la. `create_project` informa que o token do runner deve
    ser gerado na aba Runner da interface. O PAT nunca aparece em logs; o MCP registra logs só no stderr,
    porque o stdout é reservado ao protocolo stdio.
- **Rationale**: no volume do SC-005 (500 cards), a resposta completa da API é pequena e a paginação no
  cliente basta, sem mudar a API. A remoção por nome de chave protege também campos que surgirem no futuro
  com esses nomes.
- **Alternatives considered**: paginação no servidor em todas as rotas (rejeitado: muda contratos usados pela
  interface, sem ganho na escala atual).

## R11. Estratégia de testes

- **Decision**:
  - **Backend (pytest)**: `test_personal_tokens.py` (criar, listar, revogar, valor exibido uma única vez,
    validade de 30/90 dias ou sem expiração, isolamento entre usuários); `test_token_auth.py` (Bearer
    válido, inválido, revogado e expirado → 401; `read` + POST → 403; Bearer fora de `/api/v1` ou em
    `/api/v1/tokens` → 401; permissões de admin vêm do dono; `last_used_at`); `test_migrations.py`
    (migração 0006).
  - **MCP (pytest, `mcp-server/tests/`)**: *contract* (lista de operações: nomes, descrições em português,
    parâmetros descritos e anotações batem com [contracts/mcp-tools.md](contracts/mcp-tools.md)); *unit*
    (mapeamento de erros, paginação, truncamento, sanitizador, confirmação de `delete_agent` e `archive_delivery`, com
    `httpx.MockTransport`); *integration* (sessão MCP em memória → `httpx.ASGITransport` → app FastAPI real
    com SQLite, cobrindo os cenários de aceitação das US1–US4; o backend entra como dependência de
    desenvolvimento por caminho).
  - **Frontend (Vitest)**: `TokensPage` (gerar, valor exibido uma vez, revogar, colunas de expiração e
    último uso).
- **Rationale**: Princípio V (todo endpoint REST novo tem pytest). Os testes de integração em processo provam
  o FR-007/SC-002 (mesmo resultado da web) sem rede nem banco externo.
- **Alternatives considered**: testes E2E com cliente MCP real via subprocesso (adiado: cobertos pelo
  [quickstart.md](quickstart.md), validação manual).

## R12. Configuração do cliente MCP

- **Decision**: variáveis de ambiente `AGENTIC_MCP_URL` (ex.: `https://agentic-dev.onrender.com`),
  `AGENTIC_MCP_TOKEN` (o PAT) e `AGENTIC_MCP_TIMEOUT` (opcional). Se faltar alguma, o processo inicia mesmo
  assim, e toda operação responde `nao_autenticado` explicando qual variável configurar. Exemplo para o
  Claude Code: `claude mcp add agentic-dev -e AGENTIC_MCP_URL=… -e AGENTIC_MCP_TOKEN=… -- uvx --from … agentic-mcp`.
  O README ganha a seção "Servidor MCP" (FR-014).
- **Rationale**: as variáveis de ambiente são o mecanismo padrão de configuração de servidores stdio em
  todos os clientes (Claude Code, Claude Desktop, Cursor). Iniciar mesmo sem configuração faz o erro chegar
  ao assistente, em vez de o servidor aparecer apenas como "falhou ao conectar".
- **Alternatives considered**: arquivo de configuração em `~/.config` (rejeitado: um passo a mais para o
  SC-001); keychain do sistema (adiado).
