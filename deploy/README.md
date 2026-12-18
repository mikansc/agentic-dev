# Deploy gratuito: Render + Neon

Sem servidor para administrar:

- **Render (Free web service):** um único serviço Docker roda a API, o hub WebSocket e serve o frontend
  — tudo no mesmo domínio `https://<nome>.onrender.com`, com HTTPS automático.
- **Neon (Free):** PostgreSQL gerenciado.
- **Login:** cada pessoa entra com a própria conta do GitHub, por um GitHub App, desde que um
  administrador tenha cadastrado o email dela. A API e o WebSocket do navegador exigem a sessão; o Local
  Runner conecta em `/ws/runners` só com o token do projeto.

## 1. Banco no Neon

1. Crie uma conta em [neon.com](https://neon.com) e um projeto (PostgreSQL 16 ou mais novo).
2. **Region:** `AWS US East (N. Virginia)` — a mesma região do serviço no Render (`render.yaml` usa
   `virginia`), para manter a latência baixa.
3. No painel do projeto, clique em **Connect** e copie a *connection string* **com o pooling desligado**
   (o host **não** pode conter `-pooler`; o pooler do Neon não é compatível com o driver asyncpg).
   Ela tem este formato — pode colar como está, o backend converte `sslmode`/`channel_binding`:

   ```
   postgresql://usuario:senha@ep-xxxx.us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require
   ```

## 2. GitHub App

O login usa um GitHub App. Crie um para a produção e outro para desenvolvimento local
(`specs/012-github-login/quickstart.md` traz os dois lado a lado).

1. *GitHub → Settings → Developer settings → GitHub Apps → New GitHub App*, na sua conta ou na
   organização dona dos repositórios.
2. **Callback URL**: `https://agentic-dev-xxxx.onrender.com/api/v1/auth/github/callback` (o domínio do
   serviço no Render; se ainda não souber, ajuste depois do primeiro deploy).
3. Deixe **Expire user authorization tokens** ligado, **Request user authorization (OAuth) during
   installation** desligado e o **Webhook** desligado.
4. Permissões: **Account → Email addresses: Read**, **Repository → Metadata: Read** e
   **Repository → Issues: Read**. Nada mais.
5. Anote o **Client ID**, gere um **Client secret** e anote o *slug* (o final de
   `https://github.com/apps/<slug>`). Não é preciso gerar private key.
6. Instale o App nas contas e organizações cujos repositórios os projetos vão usar.

**App que já existe:** acrescente **Repository → Issues: Read** nas permissões do App. O GitHub pede a
aprovação da permissão nova em cada instalação, e quem aprova é um administrador da instalação. O deploy não
depende dessas aprovações: enquanto uma instalação não aprovar, a modal **Importar ideias** do Discover explica
o que falta, e o resto do sistema continua funcionando.

## 3. Serviço no Render

1. Crie uma conta em [render.com](https://render.com) e conecte sua conta do GitHub.
2. **New → Blueprint**, escolha este repositório e a branch que contém o `render.yaml` (a `main`,
   depois do merge). O Render lê o arquivo e mostra o serviço `agentic-dev` (plano Free).
3. Ele pede os valores abaixo e depois você clica em **Apply**:
   - **`AGENTIC_DATABASE_URL`**: a connection string do Neon;
   - **`AGENTIC_PUBLIC_URL`**: o endereço do serviço, `https://agentic-dev-xxxx.onrender.com`;
   - **`AGENTIC_ROOT_ADMIN_EMAIL`**: o seu email, verificado na sua conta do GitHub. Vira o primeiro
     administrador;
   - **`AGENTIC_GITHUB_CLIENT_ID`**, **`AGENTIC_GITHUB_CLIENT_SECRET`**, **`AGENTIC_GITHUB_APP_SLUG`**: do passo 2;
   - **`AGENTIC_TOKEN_ENCRYPTION_KEY`**: gere com
     `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` e guarde.
     Trocar a chave só obriga as pessoas a entrar de novo com o GitHub para listar repositórios.
4. O primeiro build leva alguns minutos. As migrações do banco rodam sozinhas a cada deploy. Sem alguma
   dessas variáveis o serviço não sobe, e o log diz qual falta.

## 4. Entrar

1. Abra a URL do serviço e clique em **Entrar com GitHub** com a conta do email de
   `AGENTIC_ROOT_ADMIN_EMAIL`.
2. Em **Configurações globais → Usuários**, cadastre o email do GitHub de cada pessoa e o papel
   (administrador ou membro). O sistema não envia email: avise a pessoa para entrar com o GitHub.
3. A aba **Auditoria** da mesma página mostra logins, recusas e mudanças de usuários.

### Vindo do login com usuário e senha

A versão com GitHub substitui o basic auth num único deploy:

1. Crie o GitHub App (passo 2) e adicione as variáveis novas no painel **antes** do deploy.
2. Remova `AGENTIC_BASIC_AUTH_USER`, `AGENTIC_BASIC_AUTH_PASSWORD` e `AGENTIC_ADMIN_USERS` (se ficarem,
   são ignoradas e o log avisa).
3. Faça o deploy. A migração apaga os tokens de acesso pessoal antigos (eram do login compartilhado,
   sem dono identificável): cada pessoa gera um novo em **Tokens de acesso** e o troca no cliente MCP.
   Runners continuam conectados, porque usam o token do projeto.
4. O administrador inicial entra primeiro e cadastra os demais.

## 5. Conectar o Local Runner

A aba **Runner** da UI mostra o comando com o endereço certo:

```bash
uv run agentic-runner start --token <TOKEN> --server-url wss://agentic-dev-xxxx.onrender.com --repo /caminho/do/clone
```

## 6. Servidor MCP remoto (opcional)

A instância já serve o MCP em `https://agentic-dev-xxxx.onrender.com/mcp`, autenticado só por token de acesso
(gerado em **Tokens de acesso**). Como configurar os clientes: seção "Servidor MCP" do README principal.

No painel do serviço → **Environment**:

- **`AGENTIC_MCP_ALLOWED_HOSTS`** (recomendado): `["agentic-dev-xxxx.onrender.com"]`, para o `/mcp` só
  aceitar o domínio do serviço. Vazio aceita qualquer host (o token continua obrigatório).
- **`AGENTIC_MCP_HTTP_ENABLED`**: `false` desliga o `/mcp` (responde 404) sem afetar a UI nem a API.

A documentação da API (`/docs`, `/redoc` e `/openapi.json`) fica aberta por padrão; **`AGENTIC_OPENAPI_ENABLED`**
`false` a desliga (responde 404) e **`AGENTIC_OPENAPI_REQUIRES_LOGIN`** `true` a restringe a quem entrou na UI
ou envia um token de acesso. Ver "Documentação da API (Swagger)" no README principal.

## Como o plano gratuito se comporta

| Situação | O que acontece |
| --- | --- |
| Runner conectado | O heartbeat (a cada 10 s) mantém o serviço acordado. |
| 15 min sem requisições nem mensagens WebSocket | O serviço dorme. O próximo acesso o acorda em ~1 min; o runner reconecta sozinho. |
| Serviço reinicia (deploy, sono) com um job em andamento | Runners v15 podem reivindicar o job ao reconectar dentro da janela de tolerância (`AGENTIC_RUNNER_RECONNECT_GRACE_SECONDS`, padrão 180 s) e o card continua `RUNNING`; sem reivindicação, o card fica `runner_disconnected` e é retomado automaticamente ao reconectar (ou pode ser reexecutado). |
| Banco ocioso por 5 min | O Neon suspende o compute; a primeira consulta depois disso é um pouco mais lenta. |
| Cotas | Render: 750 h/mês (cobre um serviço 24/7). Neon: 100 CU-hora/mês por projeto. |

Cada push na branch ligada ao Blueprint faz um novo deploy automaticamente.

## Backup

O Neon Free guarda 6 h de histórico para restauração. Para cópias próprias:

```bash
pg_dump "<connection string do Neon>" --format=custom -f agentic-$(date +%F).dump
```
