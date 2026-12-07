# Guia de Configuração de Credenciais

Este guia mostra **onde obter cada variável** do `.env` e dos *secrets* do GitHub Actions.
Tempo estimado: ~15 minutos. Todos os serviços usados são **gratuitos**.

| Variável | Onde obter | Obrigatória para |
|---|---|---|
| `LASTFM_API_KEY` | [Last.fm API](#1-lastfm--lastfm_api_key-e-lastfm_username) | Ingestão + modo visitante `@` |
| `LASTFM_USERNAME` | Seu perfil Last.fm | Ingestão |
| `SPOTIFY_CLIENT_ID` | [Spotify Developer Dashboard](#2-spotify--spotify_client_id-e-spotify_client_secret) | Enriquecimento (capas, duração, etc.) |
| `SPOTIFY_CLIENT_SECRET` | Spotify Developer Dashboard | Enriquecimento |
| `DATABASE_URL` | Docker local (já preenchida) ou [Neon](#3-neon--database_url-de-produção) | Tudo |

---

## 0. Criar o arquivo `.env`

```bash
cp .env.example .env
```

O `.env` está no `.gitignore` — **nunca** será versionado. Os valores do PostgreSQL local já vêm prontos.

---

## 1. Last.fm — `LASTFM_API_KEY` e `LASTFM_USERNAME`

1. Faça login em [last.fm](https://www.last.fm/) (crie uma conta se ainda não tiver).
2. Acesse **https://www.last.fm/api/account/create**.
3. Preencha:
   - **Contact email:** seu e-mail
   - **Application name:** `music-data-dw` (qualquer nome)
   - **Application description:** `Personal music habits data warehouse`
   - **Callback URL** e **Application homepage:** podem ficar em branco
4. Clique em **Submit**. A página seguinte mostra:
   - **API key** → copie para `LASTFM_API_KEY`
   - *Shared secret* → **não é necessário** (usamos apenas endpoints públicos de leitura)
5. `LASTFM_USERNAME` é o nome que aparece na URL do seu perfil: `https://www.last.fm/user/<SEU_USUARIO>`.

> [!TIP]
> Perdeu a chave? Ela fica listada em **https://www.last.fm/api/accounts**.

> [!IMPORTANT]
> Verifique em **Settings → Privacy** que a opção **"Hide recent listening information"** está **desmarcada**. Com ela ativa, a API não retorna seus scrobbles (o mesmo vale para quem usar o modo visitante `@` do Vinyl Room).

---

## 2. Spotify — `SPOTIFY_CLIENT_ID` e `SPOTIFY_CLIENT_SECRET`

1. Acesse **https://developer.spotify.com/dashboard** e faça login com sua conta Spotify.
2. Aceite os termos de desenvolvedor (apenas no primeiro acesso).
3. Clique em **Create app** e preencha:
   - **App name:** `music-data-dw`
   - **App description:** `Enrich Last.fm scrobbles with Spotify metadata`
   - **Redirect URI:** `http://127.0.0.1:8000/callback` → clique em **Add**
     *(o campo é obrigatório no formulário, mas o projeto não usa — o fluxo é Client Credentials, sem login de usuário. O Spotify não aceita mais `localhost`, por isso o IP de loopback.)*
   - **Which API/SDKs are you planning to use?** marque **Web API**
   - Aceite os termos e clique em **Save**.
4. Na página do app, clique em **Settings**:
   - **Client ID** → copie para `SPOTIFY_CLIENT_ID`
   - Clique em **View client secret** → copie para `SPOTIFY_CLIENT_SECRET`

> [!WARNING]
> O *Client Secret* é uma credencial sensível. Se vazar (ex.: commit acidental), use **Rotate client secret** na mesma tela.

---

## 3. Neon — `DATABASE_URL` de produção

Necessário apenas para a automação diária no GitHub Actions (o desenvolvimento local usa Docker).

1. Crie uma conta em **https://neon.tech** (login com GitHub funciona).
2. Clique em **New Project**:
   - **Project name:** `music-data`
   - **Postgres version:** 16 ou superior
   - **Region:** escolha a mais próxima de você
3. No dashboard do projeto, clique em **Connect**.
4. Copie a **connection string**. Ela tem este formato:
   ```text
   postgresql://<user>:<password>@<endpoint>.neon.tech/<dbname>?sslmode=require
   ```
5. Crie as tabelas Bronze no Neon (uma única vez), a partir da sua máquina:
   ```bash
   DATABASE_URL='<string-do-neon>' uv run python -m src.main init-db
   ```

> [!NOTE]
> O workflow diário extrai automaticamente host, porta, usuário, senha, banco e `sslmode` da `DATABASE_URL` para configurar o dbt. Não precisa cadastrar `POSTGRES_*` separadamente no GitHub.

---

## 4. GitHub Actions — Secrets

No repositório: **Settings → Secrets and variables → Actions → New repository secret**. Crie os 5 secrets abaixo (os nomes precisam ser exatos):

| Secret | Valor |
|---|---|
| `DATABASE_URL` | Connection string do Neon (passo 3) |
| `LASTFM_API_KEY` | Passo 1 |
| `LASTFM_USERNAME` | Passo 1 |
| `SPOTIFY_CLIENT_ID` | Passo 2 |
| `SPOTIFY_CLIENT_SECRET` | Passo 2 |

Para disparar manualmente: aba **Actions → Daily Music DW Pipeline → Run workflow**. Depois disso ele roda sozinho todos os dias às 03:00 (horário de Brasília).

---

## 5. Primeira carga (backfill histórico)

A primeira execução busca **todo** o seu histórico, então demora mais que as diárias:

- **Last.fm:** ~200 scrobbles por página a 4 req/s → 100 mil scrobbles levam poucos minutos.
- **Spotify:** 1–2 buscas por faixa *única* a 5 req/s → 15 mil faixas únicas podem levar ~1h.

Recomendações:

```bash
# Local: carga completa contra o Docker para validar
make run-all && make dbt-build

# Ou enriquecer em lotes (prioriza suas faixas mais ouvidas)
uv run python -m src.main enrich-spotify --limit 500
```

No GitHub Actions, use o campo opcional **spotify_limit** do *Run workflow* para fatiar o backfill. Como o pipeline é incremental e idempotente, cada execução continua de onde a anterior parou.

---

## 6. Checklist de validação

```bash
make up                 # PostgreSQL local
make ingest-lastfm      # deve logar pages_fetched / loaded > 0
make ingest-lastfm      # 2ª vez: loaded=0 (idempotência)
make enrich-spotify     # deve logar match_rate_pct
make dbt-build          # PASS em todos os testes
make api                # http://localhost:8000/api/warehouse/shelf → "mode": "warehouse"
cd web && npm install && npm run dev   # http://localhost:5173
```
