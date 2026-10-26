# Deploy gratuito: Render + Neon

Sem servidor para administrar:

- **Render (Free web service):** um único serviço Docker roda a API, o hub WebSocket e serve o frontend
  — tudo no mesmo domínio `https://<nome>.onrender.com`, com HTTPS automático.
- **Neon (Free):** PostgreSQL gerenciado.
- **Login:** usuário/senha (basic auth) protege a UI, a API e o WebSocket do navegador. O Local Runner
  conecta em `/ws/runners` só com o token do projeto.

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

## 2. Serviço no Render

1. Crie uma conta em [render.com](https://render.com) e conecte sua conta do GitHub.
2. **New → Blueprint**, escolha este repositório e a branch que contém o `render.yaml` (a `main`,
   depois do merge). O Render lê o arquivo e mostra o serviço `agentic-dev` (plano Free).
3. Ele pede dois valores e depois você clica em **Apply**:
   - **`AGENTIC_DATABASE_URL`**: cole a connection string do Neon;
   - **`AGENTIC_ADMIN_USERS`**: os logins que podem excluir e desarquivar entregas, em JSON. Use
     `["admin"]` para o usuário padrão. Deixe vazio para que ninguém possa.
4. O primeiro build leva alguns minutos. As migrações do banco rodam sozinhas a cada deploy.

## 3. Entrar

- URL: aparece no topo do serviço no painel (`https://agentic-dev-xxxx.onrender.com`).
- Usuário: `admin`. Senha: gerada automaticamente — painel do serviço → **Environment** →
  `AGENTIC_BASIC_AUTH_PASSWORD` → mostrar. Você pode trocar os dois ali; o serviço reinicia sozinho.

## 4. Conectar o Local Runner

A aba **Runner** da UI mostra o comando com o endereço certo:

```bash
uv run agentic-runner start --token <TOKEN> --server-url wss://agentic-dev-xxxx.onrender.com --repo /caminho/do/clone
```

## 5. Servidor MCP remoto (opcional)

A instância já serve o MCP em `https://agentic-dev-xxxx.onrender.com/mcp`, autenticado só por token de acesso
(gerado em **Tokens de acesso**). Como configurar os clientes: seção "Servidor MCP" do README principal.

No painel do serviço → **Environment**:

- **`AGENTIC_MCP_ALLOWED_HOSTS`** (recomendado): `["agentic-dev-xxxx.onrender.com"]`, para o `/mcp` só
  aceitar o domínio do serviço. Vazio aceita qualquer host (o token continua obrigatório).
- **`AGENTIC_MCP_HTTP_ENABLED`**: `false` desliga o `/mcp` (responde 404) sem afetar a UI nem a API.

## Como o plano gratuito se comporta

| Situação | O que acontece |
| --- | --- |
| Runner conectado | O heartbeat (a cada 10 s) mantém o serviço acordado. |
| 15 min sem requisições nem mensagens WebSocket | O serviço dorme. O próximo acesso o acorda em ~1 min; o runner reconecta sozinho. |
| Serviço reinicia (deploy, sono) com um job em andamento | O card fica `runner_disconnected` (fase: `failed`) e pode ser reexecutado. |
| Banco ocioso por 5 min | O Neon suspende o compute; a primeira consulta depois disso é um pouco mais lenta. |
| Cotas | Render: 750 h/mês (cobre um serviço 24/7). Neon: 100 CU-hora/mês por projeto. |

Cada push na branch ligada ao Blueprint faz um novo deploy automaticamente.

## Backup

O Neon Free guarda 6 h de histórico para restauração. Para cópias próprias:

```bash
pg_dump "<connection string do Neon>" --format=custom -f agentic-$(date +%F).dump
```
