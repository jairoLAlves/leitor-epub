# Leitor EPUB

![Status](https://img.shields.io/badge/status-em%20desenvolvimento-yellow)
![Python](https://img.shields.io/badge/Python-3.14-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)
![Redis](https://img.shields.io/badge/Redis-7-dc382d)
![Podman](https://img.shields.io/badge/Podman-rootless-892ca0)

Leitor de EPUB multi-usuário e autohospedado: biblioteca em grade, leitor
com temas e paginação, progresso e anotações. FastAPI + SQLAlchemy async +
PostgreSQL 16 + Redis 7 + Podman + Poetry + Python 3.14.

O conteúdo dos livros é extraído para **JSONB** no PostgreSQL (blocos
estruturados, sem HTML cru); imagens e fontes são servidas pelo **Redis**
como CDN, com autenticação. Sem dependência externa de CDN no frontend
(nada de epub.js): HTML + CSS + JavaScript puro.

## Estado do projeto

> ⚠️ **Projeto em desenvolvimento, ainda incompleto.** Ele funciona e é
> usado pelo autor (Fedora + Podman rootless), mas tem falhas e lacunas
> conhecidas, listadas abaixo sem maquiagem. Não é um produto pronto nem
> recomendado para produção sem revisar o código.

**O que já funciona**

- Cadastro/login com JWT, papéis (admin/leitor) e rate limit
- Upload de EPUB com validação por magic bytes e proteção contra zip bomb
- Extração do conteúdo para JSONB; imagens/fontes só pelo cache autenticado do Redis
- Biblioteca, sumário do EPUB, temas, paginação, progresso salvo e anotações
- Sanitização de HTML (bleach + CSP) no caminho de fallback
- 32 testes automatizados passando

**Falhas e limitações conhecidas**

- Destaques de texto **não são pintados de volta** na página (só aparecem na lista de anotações)
- O clique no sumário ignora a âncora `#fragmento` e abre o capítulo do começo
- A paginação conta páginas só do capítulo atual; não há visão de duas páginas
- O progresso salvo pode quebrar quando fonte ou tamanho de tela mudam
- Cadastro só com e-mail e senha: sem nome/apelido e sem confirmação por e-mail
- Sem tradutor embutido e sem "ouvir" (TTS) na seleção de texto
- `poetry.lock` precisa ser regenerado com Python 3.14 (`poetry lock`) antes do primeiro `poetry install`

**Roteiro de melhorias** (detalhes em `docs/PROPOSTA-MELHORIAS.md`)

1. Nome/apelido, sumário por capítulos de verdade e barra de seleção completa
2. Visão de duas páginas, paginação real e progresso por fração do livro
3. Confirmação de e-mail e tradutor local (decisões em aberto)

## Como subir

```bash
cp .env.example .env
# edite o .env: troque POSTGRES_PASSWORD, REDIS_PASSWORD e JWT_SECRET
# (gere o JWT com: python -c "import secrets; print(secrets.token_urlsafe(64))")

podman-compose up -d --build
```

A aplicação sobe em http://127.0.0.1:8000/ . As migrations Alembic rodam
no start? **Não** — rode antes do primeiro uso (ou no deploy):

```bash
poetry run alembic upgrade head   # DATABASE_URL apontando para o Postgres
```

> `poetry.lock` ainda é o do projeto-base: `beautifulsoup4` e `tinycss2`
> foram adicionados ao `pyproject.toml` (o extrator JSONB precisa do
> primeiro; o sanitizer CSS precisa do segundo), então rode `poetry lock`
> antes do primeiro `poetry install` — **com Python 3.14** (ver
> `docs/compat.md`: neste ambiente só há Python 3.12 e o lock não pôde ser
> regenerado aqui).

## Primeiro uso

1. Abra http://127.0.0.1:8000/ e crie uma conta (aba **Criar conta**).
2. Promova o usuário a admin para poder enviar EPUBs:

```bash
podman exec -it epub-reader-pg psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "UPDATE users SET role='admin' WHERE email='voce@exemplo.com';"
```

3. Entre como admin, arraste um `.epub` para a zona de upload (ou use
   **Escolher arquivo .epub**). O upload extrai o conteúdo para JSONB e
   cacheia TOC/OPF no Redis.
4. Clique na capa do livro para ler. O progresso é salvo automaticamente
   (debounce) e restaurado ao reabrir.

## Verificar

```bash
curl -s http://127.0.0.1:8000/healthz     # {"status":"ok"}
curl -s http://127.0.0.1:8000/readyz      # {"status":"ok"} (checa pg + redis)

# Assets no Redis (depois de abrir um livro com imagens):
podman exec -it epub-reader-redis redis-cli -a "$REDIS_PASSWORD" KEYS 'asset:*'
# TOC/OPF cacheados:
podman exec -it epub-reader-redis redis-cli -a "$REDIS_PASSWORD" KEYS 'opf:*' 'toc:*'
```

## Como funciona: JSONB vs Redis

| Dado | Onde | Por quê |
|---|---|---|
| Texto do livro (blocos: parágrafo, título, lista, citação, imagem por referência) | `books.content` (JSONB, índice GIN) | Consulta estruturada, sem HTML cru; o frontend renderiza com DOM API (`createElement`/`textContent`, nunca `innerHTML` com conteúdo do livro) |
| Imagens e fontes | Redis, chave `asset:<sha256(file_hash + ":" + href)>`, TTL 7 dias | Bytes binários não pertencem ao JSONB; servidos com auth em `GET /api/books/{id}/asset?href=...` |
| TOC/OPF parseados | Redis, chaves `opf:<hash>` e `toc:<hash>`, TTL 1 dia | Evita re-parse do ZIP a cada abertura |
| Tokens revogados | Redis, chave `revoked:<jti>`, TTL = resto do JWT | Logout (`POST /api/auth/logout`) |
| Rate limit | Redis, chave `ratelimit:<chave>:<bucket>` | Auth (10/min) e assets (60/min por usuário) |

O upload extrai o JSONB com `services/jsonb_extractor.py` (porte do
extrator de `books_generation`). Livros antigos sem `content` usam fallback:
`GET /{id}/chapter/{n}` extrai na hora, e `GET /{id}/content/{n}` devolve o
HTML sanitizado (bleach + CSP) num iframe sandbox.

Extração offline (sem subir a stack):

```bash
poetry run python tools/extract_epub.py livro.epub -o livro.json
```

## API (resumo)

```text
POST   /api/auth/register          {email, password} -> 201
POST   /api/auth/login             {email, password} -> {access_token}
POST   /api/auth/logout            revoga o jti no Redis
GET    /api/auth/me                perfil do usuário

POST   /api/books                  multipart .epub (admin) -> book (has_content)
GET    /api/books                  biblioteca do usuário
GET    /api/books/{id}             metadados + TOC + spine (prefere JSONB)
GET    /api/books/{id}/cover       capa via asset CDN
GET    /api/books/{id}/chapters    spine com títulos (JSONB)
GET    /api/books/{id}/chapter/{n} {index, href, title, blocks} (JSONB)
GET    /api/books/{id}/content/{n} HTML sanitizado (fallback)
GET    /api/books/{id}/asset?href= bytes via Redis (rate limit 60/min)
GET    /api/books/{id}/progress    progresso atual
PUT    /api/books/{id}/progress    {spine_index, page_index?, scroll_position?}
GET    /api/books/{id}/annotations
POST   /api/books/{id}/annotations {spine_index, cfi?, text_excerpt?, note?, color?}
DELETE /api/annotations/{id}

GET    /healthz                    liveness
GET    /readyz                     readiness (pg + redis)
```

## Frontend

SPA em `src/epub_reader/static/` (`index.html`, `reader.css`, `reader.js`),
sem build e sem CDN externo:

- **Login/registro** com abas; token JWT em `localStorage`.
- **Biblioteca** em grade de cards com capa (via `/cover`, ou gradiente com
  iniciais quando não há capa), título, autor, idioma, barra de progresso,
  busca por título/autor, ordenação (título/autor/recentes/progresso) e
  estatísticas (livros, em leitura, concluídos). Upload por drag-and-drop
  (só admin vê a zona de upload).
- **Leitor**: header com voltar, título/autor e barra de progresso; sumário
  aninhado com capítulo atual destacado; painel de configurações (temas
  claro/sépia/escuro, fonte serif/sans/mono, tamanho 14–28, altura de linha
  1.4–2.2, margem, justificar, modo paginado por colunas vs rolagem);
  navegação anterior/próximo capítulo e por página; teclado ← →; swipe em
  mobile; progresso salvo com debounce e restaurado ao reabrir; botão de
  marcador; seleção de texto para criar anotação com nota; lista de
  anotações do capítulo. Preferências persistidas em `localStorage` por livro.

## Testes

```bash
poetry run pytest tests/ -q
```

Os testes usam um EPUB sintético mínimo criado em fixture
(`tests/conftest.py`: OPF 2.0 + NCX + 2 capítulos) — não dependem dos EPUBs
do usuário — e fakes em memória de Postgres/Redis (`tests/fakes.py`), por
isso rodam sem subir a stack. Cobrem:

- parser, extrator JSONB e sanitizer (inclui a allowlist de CSS);
- magic bytes (`tests/test_magic.py`: JPEG/PNG/GIF/WebP/SVG/fontes,
  divergência extensão×conteúdo, SVG com script);
- API de ponta a ponta (`tests/test_api.py`): registro/login/logout com
  revogação do token, upload (válido, duplicado, não-EPUB, só-admin),
  leitura de capítulos do JSONB, progresso, anotações, acesso cruzado
  (livro de outro usuário → 404), traversal em asset (→ 404) e asset com
  bytes falsos (→ 415, sem cachear no Redis).

Última rodada completa (auditoria de 2026-12-12, Python 3.12.3, venv limpo
com as dependências do `pyproject.toml` instaladas por pip): **30 passed**.
Ver `docs/AUDITORIA.md` para os comandos e as saídas.

## Auditoria e empacotamento

- `docs/AUDITORIA.md` — auditoria arquivo por arquivo desta passada
  (o que estava completo, o que foi corrigido e como foi verificado).
- `MANIFEST.md` — lista de cada pasta e arquivo do projeto.
- `leitor-epub.zip` (na pasta acima do projeto, `~/workspace/`) — zip limpo
  com exatamente o conteúdo do projeto, sem `__pycache__`, sem `.env`,
  sem `data/` e sem segredos. Para usar: descompacte, copie
  `.env.example` para `.env`, preencha as senhas e siga "Como subir".

## Layout

- `PROJECT_SCOPE.md` — contrato de escopo (com adendo JSONB + frontend)
- `docs/AUDITORIA.md` — auditoria completa (2026-12-12) e verificações
- `docs/ORIGENS.md` — de onde veio cada parte do projeto
- `docs/compat.md`, `docs/security.md` — notas Python 3.14 e threat model
- `MANIFEST.md` — cada pasta e arquivo, com linhas e status
- `src/epub_reader/` — aplicação (routers, services, models, static)
- `migrations/versions/` — Alembic (`0001_initial`, `0002_add_content_jsonb`)
- `tools/extract_epub.py` — CLI de extração offline
- `tests/` — parser, extrator JSONB e sanitizer
- `data/books/` — EPUBs enviados (bind mount, ignorado pelo git)

## Segurança

- Postgres e Redis **não** expõem portas no host (só `expose` na rede interna).
- App roda read-only, não-root, `cap_drop: ALL`.
- Todo HTML de EPUB passa por `sanitizer.py` (bleach + CSP) antes de chegar
  ao navegador; o caminho principal (JSONB) nem sequer transporta HTML.
- `href` de asset sempre normalizado, com rejeição de `..`, `/` inicial e NUL.
- Upload com limite de tamanho e proteção contra zip bomb (10k entradas /
  500 MB descompactados); EPUB recusado na extração por segurança não é
  guardado (422).
- Assets validados por magic bytes antes de entrar no Redis
  (`services/magic.py`); `Content-Type` servido é o detectado, e bytes
  falsos recebem 415.

### Pendências conhecidas

- `poetry.lock` precisa ser regenerado (`poetry lock` com Python 3.14)
  após a adição de `beautifulsoup4` e `tinycss2` ao `pyproject.toml`.
  Não foi possível regenerar neste ambiente (só há Python 3.12; o Poetry
  recusa o lock) e o lock antigo **não** foi editado à mão. Ver
  `docs/compat.md` para o comando exato.
- A subida real com Podman/Postgres/Redis e o fluxo no navegador não foram
  verificados aqui (não há Podman neste ambiente); os testes de API usam
  fakes em memória. Ver `docs/AUDITORIA.md`.

## Solução de problemas

### Upload dá 500 `PermissionError` em `/data/books` (Podman rootless)

No Podman rootless o UID do host é remapeado: a pasta `data/books`, que no
host pertence ao seu usuário (UID 1000), aparece como `root:root` dentro do container,
e o `appuser` (UID 1000 dentro do container = 101000 no host) não consegue
escrever nela. `chown 1000:1000` no host não resolve, porque o dono já é
1000 no host — o problema é o mapeamento, não o dono. O `userns_mode:
keep-id` do serviço `app` no `podman-compose.yml` corrige isso, mapeando o
UID do host para o mesmo UID dentro do container. Depois de aplicar:

```bash
chmod 755 data/books   # desfaz um eventual chmod 750, que tira até a leitura
podman-compose down && podman-compose up -d
podman exec epub-reader-app ls -ld /data/books   # deve mostrar appuser appuser
podman exec epub-reader-app touch /data/books/.teste && podman exec epub-reader-app rm /data/books/.teste
```

Alternativa rápida (menos segura): `chmod 777 data/books`.

O Redis usa volume nomeado (`redisdata`), igual ao Postgres (`pgdata`):
ele só guarda cache de assets/TOC, tokens revogados e rate limit — nada
que precise estar numa pasta do host — e assim não cai no mesmo
remapeamento de UID. Só `data/books` continua bind mount, porque são os
seus EPUBs. Ao trocar de um `podman-compose.yml` antigo que usava
`./data/redis`, o cache antigo é descartado (ele se reconstrói sozinho;
tokens revogados antigos expiram com o JWT) e a pasta `data/redis` pode
ser apagada.
