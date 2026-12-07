# Guia de Configuração de Credenciais (100% Spotify + Neon)

Este guia mostra **onde obter cada variável** do `.env` e dos *secrets* do GitHub Actions.
Tempo estimado: ~10 minutos. Todos os serviços adicionais (Neon + GitHub Actions) são **gratuitos**.

| Variável | Onde obter | Obrigatória para |
|---|---|---|
| `SPOTIFY_CLIENT_ID` | [Spotify Developer Dashboard](#1-spotify--client-id-e-client-secret) | Ingestão e metadados |
| `SPOTIFY_CLIENT_SECRET` | Spotify Developer Dashboard | Ingestão e metadados |
| `SPOTIFY_REFRESH_TOKEN` | Gerado via [`make spotify-auth`](#2-gerar-o-spotify_refresh_token-1-única-vez) | Ingestão automática (`/recently-played`) |
| `DATABASE_URL` | Docker local (já preenchida) ou [Neon](#3-neon--database_url-de-produção) | Banco de dados |

---

## 0. Criar o arquivo `.env`

```bash
cp .env.example .env
```

O `.env` está no `.gitignore` — **nunca** será versionado. Os valores do PostgreSQL local (Docker na porta `5433`) já vêm prontos.

---

## 1. Spotify — `SPOTIFY_CLIENT_ID` e `SPOTIFY_CLIENT_SECRET`

> [!IMPORTANT]
> Pelas regras de 2026 do Spotify Web API, a conta dona do app em *Development Mode* precisa ter **Spotify Premium** ativo (Individual, Duo ou Família) para consultar `/me/player/recently-played`.

1. Acesse **https://developer.spotify.com/dashboard** e faça login com sua conta Spotify.
2. Clique em **Create app** e preencha:
   - **App name:** `music-data-dw`
   - **App description:** `Personal music habits data warehouse`
   - **Redirect URI:** `http://127.0.0.1:8888/callback` → clique em **Add**
     *(obrigatório usar `127.0.0.1`, pois o Spotify não aceita mais `localhost`)*
   - **Which API/SDKs are you planning to use?** marque **Web API**
   - Aceite os termos e clique em **Save**.
3. Na página do app, abra **Settings**:
   - **Client ID** → cole em `SPOTIFY_CLIENT_ID` no `.env`
   - Clique em **View client secret** → cole em `SPOTIFY_CLIENT_SECRET` no `.env`

---

## 2. Gerar o `SPOTIFY_REFRESH_TOKEN` (1 única vez)

Com `SPOTIFY_CLIENT_ID` e `SPOTIFY_CLIENT_SECRET` já salvos no `.env`, rode:

```bash
make spotify-auth
```

1. Seu navegador vai abrir na tela oficial de autorização do Spotify pedindo acesso somente leitura (`user-read-recently-played` e `user-read-private`).
2. Clique em **Concordar / Agree**.
3. O terminal imprimirá a linha pronta:
   ```text
   SPOTIFY_REFRESH_TOKEN=AQB...
   ```
4. Cole essa linha no seu `.env`. Você não precisará repetir esse login — o pipeline renova o *access token* automaticamente usando o *refresh token*.

---

## 3. Neon — `DATABASE_URL` de produção

Necessário apenas para a automação no GitHub Actions (para rodar local, use `make up` com Docker).

1. Crie uma conta gratuita em **https://neon.tech** (login com GitHub funciona).
2. Clique em **New Project**:
   - **Project name:** `music-data`
   - **Postgres version:** 16+
   - **Region:** escolha a mais próxima de você
3. Clique em **Connect** e copie a **connection string**:
   ```text
   postgresql://<user>:<password>@<endpoint>.neon.tech/<dbname>?sslmode=require
   ```
4. Inicialize a camada Bronze no Neon (uma única vez):
   ```bash
   DATABASE_URL='<string-do-neon>' uv run python -m src.main init-db
   ```

> [!NOTE]
> O workflow do GitHub Actions extrai automaticamente host, porta, usuário, senha, banco e `sslmode` de `DATABASE_URL` para configurar o dbt.

---

## 4. GitHub Actions — Secrets

No repositório: **Settings → Secrets and variables → Actions → New repository secret**. Crie os **4 secrets** abaixo:

| Secret | Valor |
|---|---|
| `DATABASE_URL` | Connection string do Neon (passo 3) |
| `SPOTIFY_CLIENT_ID` | Passo 1 |
| `SPOTIFY_CLIENT_SECRET` | Passo 1 |
| `SPOTIFY_REFRESH_TOKEN` | Passo 2 |

O workflow **Scheduled Music DW Pipeline** roda automaticamente **a cada 3 horas** (para nunca perder faixas do limite de 50 recentes do Spotify) e também pode ser disparado manualmente na aba **Actions → Run workflow**.

---

## 5. (Opcional) Backfill de anos de histórico grátis

A API do Spotify só retorna as últimas 50 reproduções, mas você pode importar **todo o seu histórico desde que criou a conta**:

1. Acesse **https://www.spotify.com/account/privacy/**.
2. Marque **Extended streaming history** (*Histórico de streaming estendido*) e clique em **Request data**.
3. Quando o Spotify enviar o `.zip` por e-mail, extraia os arquivos `Streaming_History_Audio_*.json` numa pasta (ex.: `./data/`) e rode:
   ```bash
   uv run python -m src.main import-history ./data/
   make dbt-build
   ```
   O importador ignora podcasts e pulos curtos (`< 30s`) e enriquece todas as faixas/capas `640×640` e artistas em lotes de **50 IDs por request**.

---

## 6. Checklist de validação local

```bash
make up                 # Sobe PostgreSQL 16 (porta 5433)
make run-all            # Puxa suas últimas reproduções + metadados de artistas
make run-all            # 2ª vez: plays_loaded=0 (idempotência validada)
make dbt-build          # Materializa Silver + Gold e roda todos os testes
make api                # http://localhost:8000/api/warehouse/shelf -> "mode": "warehouse"
cd web && npm run dev   # Abre o 3D Vinyl Room em http://localhost:5173
```

---

## 7. Deploy gratuito do 3D Vinyl Room (Render + Neon)

O repositório inclui um [Dockerfile](../Dockerfile) multi-stage (que compila o frontend React/Three.js e o serve via FastAPI) e um blueprint [render.yaml](../render.yaml):

1. Acesse **https://dashboard.render.com** e faça login com o GitHub.
2. Clique em **New → Blueprint** e selecione o repositório `music-data`.
3. O Render vai detectar automaticamente `render.yaml` (`plan: free`, health check `/api/health`).
4. No campo **`DATABASE_URL`**, cole a connection string do **Neon** (`?sslmode=require`).
5. Clique em **Apply** — em ~2 minutos o **3D Vinyl Room** estará no ar numa URL pública `https://music-data-vinyl-room.onrender.com` lendo direto da sua camada Gold!

*(Alternativa: se preferir separar o frontend na **Vercel**, aponte Root Directory para `web/` — já com `web/vercel.json` configurado — e defina `VITE_API_BASE_URL` para a URL da sua API FastAPI.)*
