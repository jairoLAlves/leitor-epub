# AUDITORIA — leitor-epub (2026-12-12)

Auditoria completa, arquivo por arquivo, do projeto em
`~/workspace/leitor-epub/`, seguida das correções e das verificações
rodadas de fato. Nenhum resultado aqui é inventado: cada número vem de um
comando executado nesta passada (ver §4).

Contexto: o projeto já existia (unificação dos 3 protótipos feita no mesmo
dia). Esta passada não reescreveu o app: auditou tudo, corrigiu os gaps
reais e empacotou. Escopo respeitado (PROJECT_SCOPE §7.2 NÃO ENTRA: nada
de DRM, TTS, conversão, full-text, PWA, MOBI/PDF).

## 1. Auditoria por arquivo

Legenda: ✅ completo · 🔧 corrigido nesta passada · 📝 só documentação.

### Raiz

| Arquivo | Linhas | Estado | Observação |
|---|---|---|---|
| `.env.example` | 24 | ✅ | Todas as chaves, só placeholders (`trocar`, `gerar...`). Coerente com `config.py`. |
| `.gitignore` | 31 | ✅ | Cobre `.env`, `data/`, `*.epub`, `__pycache__/`, `*.py[cod]`, `.pytest_cache/`, `.venv/`, `dist/`, editores. |
| `Dockerfile` | 43 | 🔧 | **Tinha dois `poetry install`** (o 2º sem `--no-root`) e nenhum `PYTHONPATH`: o pacote só era importável porque o 2º install instalava o projeto no site-packages — o que exigia copiar o `README.md` antes. Corrigido: **um único install `--no-root` + `PYTHONPATH=/app/src`**; `COPY poetry.lock` sem `*` (o lock existe); `README.md` não é mais copiado no build. Ver §2.2. |
| `PROJECT_SCOPE.md` | 111 | 🔧 | O "mojibake" `asyncpg �� Alembic` era artefato de exibição do terminal — o arquivo já estava correto. Adicionado `tinycss2` à stack e substituída a pendência de magic bytes pela nota de resolução (§2.1). |
| `README.md` | 201 | 🔧 | Atualizado: testes novos, auditoria/zip, pendências (magic bytes sai, `poetry.lock` fica com o motivo). |
| `alembic.ini` | 39 | ✅ | `sqlalchemy.url` é placeholder — `migrations/env.py` sobrescreve com `settings.database_url`. Coerente; o placeholder nunca é usado com credencial real. |
| `podman-compose.yml` | 81 | ✅ | Postgres/Redis só com `expose` (sem porta pública), rede interna `db-net`, Redis com `--requirepass`, app `read_only`, `cap_drop: ALL`, não-root, healthchecks nos 3 serviços, app só em `127.0.0.1:8000`. Nomes de serviço/variáveis coerentes com `.env.example` e `config.py`. Ressalva: `version: "3.8"` é sintaxe legada (aviso, não erro) e o Alembic não roda no start — o README manda rodar manualmente. |
| `pyproject.toml` | 35 | 🔧 | Adicionado `tinycss2 = "^1.4.0"` (ver §2.4). Restante intacto, stack fixa respeitada. |
| `poetry.lock` | 2227 | 📝 | **Não regenerado e não editado à mão** — ver §2.5. |
| `MANIFEST.md` | — | 📝 | Novo: cada pasta e arquivo do projeto. |

### docs/

| Arquivo | Linhas | Estado | Observação |
|---|---|---|---|
| `docs/ORIGENS.md` | 106 | 🔧 | Completo como mapa de proveniência; acrescido o parágrafo da auditoria (magic bytes + testes de API). |
| `docs/compat.md` | 54 | 🔧 | **Era esboço e estava desatualizado**: a tabela dizia "Pins applied (none yet)" e logo abaixo listava pins, e o "Build notes" descrevia o Dockerfile antigo (cópia do README antes do 2º install). Reescrito: estado honesto da verificação (nunca rodado em 3.14 aqui), motivo exato do lock não regenerado + comando, `tinycss2`, notas do Dockerfile novo. |
| `docs/security.md` | 36 | 🔧 | **Era só uma tabela de 10 linhas.** Ampliado: 13 ameaças com o "onde" de cada mitigação, magic bytes como implementado, e seção explícita do que o threat model NÃO cobre (sem RLS, sem log de auditoria, sem refresh token, rate limit sem IP, sem verificação de autoria do EPUB). |
| `docs/AUDITORIA.md` | — | 📝 | Este arquivo. |

### migrations/

| Arquivo | Linhas | Estado | Observação |
|---|---|---|---|
| `migrations/env.py` | 68 | ✅ | Async (asyncpg), `sys.path` aponta para `src/`, URL vem de `settings` (nunca commitada), `target_metadata = Base.metadata`. Exige as variáveis de ambiente mesmo para `--sql` offline (comportamento esperado; a verificação usou valores dummy). |
| `migrations/versions/0001_initial.py` | 111 | ✅ | Schema completo §4.1 (users, books, user_books, reading_progress com `page_index`/`scroll_position`, annotations) + `downgrade` completo. |
| `migrations/versions/0002_add_content_jsonb.py` | 28 | ✅ | `ADD COLUMN content JSONB` + índice GIN + `downgrade`. |

### src/epub_reader/ — núcleo

| Arquivo | Linhas | Estado | Observação |
|---|---|---|---|
| `__init__.py` | 1 | ✅ | Só `__version__`. |
| `config.py` | 24 | ✅ | Pydantic Settings, `.env`, sem defaults secretos (`database_url`, `redis_password` e `jwt_secret` são obrigatórios). |
| `db.py` | 13 | ✅ | Engine async + `pool_pre_ping`, `get_db` como gerador. |
| `deps.py` | 37 | ✅ | `get_current_user` valida Bearer, decodifica, recusa `jti` revogado e usuário inativo; `require_admin` checa `role == "admin"`. |
| `main.py` | 63 | ✅ | Lifespan cria `books_dir`, fecha Redis/engine; routers auth/books/content/progress/annotations; `/static`; `/healthz` e `/readyz` (checam pg+redis). |
| `redis_client.py` | 25 | 🔧 | **Linha duplicada** `_redis = None` (duas vezes seguidas) removida. Restante correto (singleton, `decode_responses=False`). |
| `security.py` | 36 | ✅ | Argon2id, JWT com `jti`/`iat`/`exp`. |

### models/

| Arquivo | Linhas | Estado | Observação |
|---|---|---|---|
| `models/base.py` | 5 | ✅ | O `pass` é legítimo: subclasse vazia de `DeclarativeBase`. Não é stub. |
| `models/book.py` | 58 | ✅ | `Book.content` JSONB + `ReadingProgress.page_index`/`scroll_position`, coerentes com as migrations. |
| `models/user.py` | 18 | ✅ | `role` default `'reader'`, `is_active` default True. |
| `models/annotation.py` | 23 | ✅ | Coerente com o schema e os routers. |
| `models/__init__.py` | 6 | ✅ | Exporta Base e modelos (o Alembic usa `Base.metadata`). |

### routers/

| Arquivo | Linhas | Estado | Observação |
|---|---|---|---|
| `routers/auth.py` | 73 | ✅ | Register/login/logout (`revoked:<jti>` com TTL do JWT)/me; rate limit 10/min. |
| `routers/books.py` | 202 | 🔧 | **3 correções**: (1) nome do temporário de upload era `f".upload-{file.filename}"` — o nome original do upload virava caminho e `../../x.epub` escaparia do `books_dir`; agora é `.upload-<uuid4>.epub` e o final é `<sha256>.epub`. (2) Extração JSONB recusada por segurança (zip bomb/slip) era engolida e o livro era salvo sem conteúdo — agora rejeita o upload com 422 e apaga o arquivo; outros erros de extração continuam com fallback. (3) `/cover` passou a usar o `Content-Type` detectado por magic bytes e 415 para capa inválida. Cache `opf:`/`toc:` best-effort com `except: pass` — **legítimo** (falha de cache não pode derrubar upload); mantido e justificado aqui. |
| `routers/content.py` | 119 | 🔧 | **Magic bytes**: asset e capa devolvem o MIME detectado (não `mimetypes` pela extensão); `AssetValidationError` → 415. `_content_or_fallback` tratava erro de parse/extração como 500 implícito — agora 422 explícito. Rate limit 60/min no asset mantido. |
| `routers/progress.py` | 74 | ✅ | GET (zeros sem criar linha) e PUT com validação de `spine_index` contra `spine_count`; acesso via `user_books`. |
| `routers/annotations.py` | 52 | ✅ | GET/POST/DELETE com checagem de acesso e de dono na exclusão. |

### services/

| Arquivo | Linhas | Estado | Observação |
|---|---|---|---|
| `services/epub_parser.py` | 316 | ✅ | OPF 2.0/3.0, nav/NCX, 5 padrões de rootfile, `_safe_relpath` (rejeita `..`/absoluto/NUL). O `pass` da linha 55 é a definição de `EpubParseError(Exception)` — legítimo, não é stub. `extract_member` aplica o teto por arquivo. Limite conhecido: `parse_epub` não aplica o teto total de 500 MB — quem aplica é o extrator (`check_zip_safety`) e o upload (corte em streaming); a leitura de capítulo extrai um membro por vez com teto de 10 MB. |
| `services/jsonb_extractor.py` | 446 | ✅ | Blocos estruturados sem HTML cru; zip-slip/zip-bomb; links externos perdem `href`; imagens por referência. |
| `services/magic.py` | 114 | 🔧 | **Novo (correção obrigatória desta passada)**: detecção por magic bytes (JPEG/PNG/GIF/WebP/SVG/BMP/TIFF/ICO, woff/woff2/ttf/otf), `validate_asset` (rejeita conteúdo irreconhecível e divergência extensão×conteúdo), SVG com `<script>`/handlers rejeitado. |
| `services/asset_cdn.py` | 39 | 🔧 | **Correção obrigatória**: valida por magic bytes ANTES do `SETEX`; chave mudou para `asset:v2:` para invalidar o cache v1 (gravado sem validação). Confirmado que a versão anterior só servia o membro com `Content-Type` pela extensão — corrigido, não apenas documentado. |
| `services/sanitizer.py` | 80 | 🔧 | **Bug real**: `ALLOWED_CSS_PROPS` existia mas **nunca era usado** — o `bleach.clean` era chamado sem `css_sanitizer`, então o atributo `style` era descartado por inteiro. Corrigido com `CSSSanitizer(allowed_css_properties=...)`; testado (`position` e `background-image: url(...)` removidos, `color`/`font-size` mantidos). |
| `services/ratelimit.py` | 13 | ✅ | Bucket por janela no Redis, correto. |

### Frontend (`static/`)

| Arquivo | Linhas | Estado | Observação |
|---|---|---|---|
| `static/index.html` | 163 | ✅ | Todos os 59 ids existem no JS (checagem automática: nenhum id chamado pelo JS falta; `mode-seg`/`theme-seg`/`stats` são containers consultados por `querySelectorAll`/classe). Sem CDN externo. |
| `static/reader.css` | 353 | ✅ | Temas claro/sépia/escuro, biblioteca, leitor, paginação, sidebars, toast, responsivo (`@media` 900px). Nenhum `url()` externo. |
| `static/reader.js` | 780 | 🔧 | **2 correções**: (1) o `srcdoc` de erro do fallback interpolava `e.message` (texto do servidor) dentro de HTML — agora é texto estático. (2) Falha ao carregar o capítulo JSONB só mostrava toast — agora tenta o fallback HTML sanitizado. Todo o resto verificado: todos os `fetch` têm rota no backend (`/api/auth/*`, `/api/books`, `/cover`, `/asset`, `/content/{n}`, `/chapter/{n}`, `/chapters`, `/progress`, `/annotations`, `/api/annotations/{id}`); todos os botões/ids têm handler (login, registro, logout, busca, ordenação, upload drag-and-drop, TOC, configurações, temas, fontes, paginação/scroll, anterior/próximo, marcador, anotação, lista de anotações, teclado, swipe). Renderização só com DOM API — nenhum `innerHTML`/`document.write` com conteúdo do livro (a única ocorrência da palavra é um comentário). |

### tests/ e tools/

| Arquivo | Linhas | Estado | Observação |
|---|---|---|---|
| `tests/conftest.py` | 126 | 🔧 | EPUB sintético (OPF 2.0 + NCX + 2 capítulos, PNG/JPEG mínimos) + fixação de variáveis de ambiente dummy ANTES de qualquer import da app, para os testes nunca lerem um `.env` real. |
| `tests/fakes.py` | 230 | 🔧 | **Novo**: `FakeRedis` e `FakeSession` em memória. Um bug do próprio fake foi achado e corrigido durante a verificação (defaults Python-side — `is_active`/`role` — não aplicados, o que dava "account inactive" nos testes de API). |
| `tests/test_parser.py` | 53 | ✅ | Parser, TOC, capa, traversal, EPUB inválido. |
| `tests/test_jsonb_extractor.py` | 104 | 🔧 | Acrescido o teste de `check_zip_safety` rejeitando zip-slip. |
| `tests/test_sanitizer.py` | 46 | 🔧 | Acrescido o teste da allowlist de CSS. |
| `tests/test_magic.py` | 65 | 🔧 | **Novo**: detecção de 8 tipos, rejeição de texto/vazio/assinatura incompleta, SVG com script, divergência extensão×conteúdo. |
| `tests/test_api.py` | 263 | 🔧 | **Novo**: 12 testes de integração com TestClient (auth, upload, JSONB, progresso, anotações, acesso cruzado, traversal, magic bytes via API, zip-slip no upload). |
| `tools/extract_epub.py` | 58 | ✅ | CLI fino sobre o extrator; testado no EPUB sintético. |

## 2. Correções desta passada (resumo)

1. **Magic bytes (obrigatória)** — `services/magic.py` novo; `asset_cdn.py`
   valida antes do `SETEX`; chave `asset:v2:`; routers devolvem MIME
   detectado e 415 para bytes falsos; testes de unidade e de API.
2. **Dockerfile** — um único `poetry install --no-root` + `PYTHONPATH=/app/src`;
   sem segundo install, sem cópia do `README.md` no build.
3. **Upload** — temporário com UUID (não com o nome enviado); EPUB recusado
   por zip bomb/slip não é mais guardado (422).
4. **Sanitizer CSS** — `ALLOWED_CSS_PROPS` passou a ser usada de fato via
   `CSSSanitizer`; `tinycss2` virou dependência direta (o bleach não o traz).
5. **Frontend** — `srcdoc` de erro sem interpolação; fallback HTML quando o
   capítulo JSONB falha.
6. **Pequenos** — linha duplicada em `redis_client.py`; `_content_or_fallback`
   com 422 explícito; docs (`compat.md`, `security.md`, `PROJECT_SCOPE.md`,
   `README.md`, `docs/ORIGENS.md`).
7. **`poetry.lock` não regenerado** (ver §2.5) — e não editado à mão.

### 2.5 Por que o `poetry.lock` não foi regenerado

Tentativa real, numa cópia do projeto (`/tmp/locktest`): instalado o
Poetry 2.5.3 no venv e rodado `poetry lock --no-interaction`. Saída:

```text
The currently activated Python version 3.12.3 is not supported by the project (^3.14).
Trying to find and use a compatible version.
Poetry was unable to find a compatible version.
```

Não há Python 3.14 nesta máquina (`/usr/bin` só tem 3.12). O lock da
cópia ficou byte a byte idêntico ao original (conferido com `cmp`). Para
regenerar, numa máquina com Python 3.14:

```bash
poetry env use 3.14
poetry lock
poetry install
```

## 3. Coerência entre arquivos (checagens cruzadas)

- `podman-compose.yml` × `.env.example` × `config.py`: mesmos nomes de
  variáveis (`POSTGRES_USER/PASSWORD/DB`, `DATABASE_URL`, `REDIS_*`,
  `JWT_*`, `BOOKS_DIR`, `LOG_LEVEL`); serviços `postgres`/`redis`/`app`
  com os hosts `postgres`/`redis` que o `DATABASE_URL`/`REDIS_HOST` usam.
- `alembic.ini` × `migrations/env.py` × `models/`: `env.py` usa
  `Base.metadata` (todos os modelos importados em `models/__init__.py`);
  o SQL offline gera as 5 tabelas + `content JSONB` + índice GIN (ver §4).
- Frontend × backend: cada `fetch(` do `reader.js` tem rota no OpenAPI
  (17 paths) e cada id do `index.html` tem handler; nenhum endpoint
  chamado deixa de existir.
- `pyproject.toml` × `Dockerfile` × `poetry.lock`: o Dockerfile copia
  `pyproject.toml` + `poetry.lock` (sem `*`); o lock não contém
  `beautifulsoup4`/`tinycss2` — por isso o README manda `poetry lock`
  antes do install.

## 4. Verificação real (comandos e saídas)

Ambiente: Python 3.12.3, venv limpo em `/tmp/leitor-venv` com as
dependências do `pyproject.toml` instaladas por `pip`
(fastapi, sqlalchemy[asyncio], asyncpg, alembic, pydantic[email],
pydantic-settings, python-jose, passlib[argon2], python-multipart, bleach,
beautifulsoup4, lxml, redis, pytest, pytest-asyncio, httpx, tinycss2).

```bash
cd ~/workspace/leitor-epub
PYTHONPATH=src /tmp/leitor-venv/bin/python -m pytest tests/ -q
# 32 passed in 6.71s (13 antes desta passada)
# (1 aviso só: pytest-asyncio pede asyncio_default_fixture_loop_scope)

PYTHONPATH=src /tmp/leitor-venv/bin/python -m py_compile $(find src tools tests migrations -name "*.py")
# py_compile OK

node --check src/epub_reader/static/reader.js
# node --check OK

PYTHONPATH=src /tmp/leitor-venv/bin/python tools/extract_epub.py /tmp/livro-teste.epub -o /tmp/livro-teste.json
# ok: 2 capítulos, 10 blocos, 2 imagens, 0 fontes -> /tmp/livro-teste.json

DATABASE_URL="postgresql+asyncpg://...:5432/epub_reader" REDIS_PASSWORD="teste" \
  JWT_SECRET="..." /tmp/leitor-venv/bin/python -m alembic upgrade head --sql
# CREATE TABLE users / books / user_books / reading_progress / annotations
# ALTER TABLE books ADD COLUMN content JSONB
# CREATE INDEX ix_books_content_gin ON books USING gin (content)

# Rotas (OpenAPI, após startup — ver nota abaixo):
# 17 paths: /api/auth/{register,login,logout,me}, /api/books (GET,POST),
# /api/books/{id}, /cover, /chapters, /chapter/{n}, /content/{n}, /asset,
# /progress (GET,PUT), /annotations (GET,POST), /api/annotations/{id},
# /, /healthz, /readyz
```

Nota sobre FastAPI 0.168.0 (versão instalada pelo pip, dentro de
`^0.115.0`): `include_router` virou lazy — `app.routes` mostra 5 entradas
`_IncludedRouter` sem `.path` até a materialização, e a introspecção
direta lista só 8 rotas. As rotas existem: o OpenAPI lista as 17 e os
12 testes de API as exercitam com os códigos esperados. Não é bug do
projeto; não "corrigir" a listagem.

### O que NÃO pôde ser verificado aqui (e por quê)

- **Subida real com Podman/Postgres/Redis e fluxo no navegador**: não há
  Podman (nem Docker) nem PostgreSQL/Redis neste ambiente. Os testes de
  API usam fakes em memória; o banco real só é exercido pelo SQL offline
  do Alembic. Próximo passo do usuário: `podman-compose up -d --build`
  e o fluxo do README.
- **Python 3.14 / wheels cp314**: só há Python 3.12 aqui. O código roda
  e os testes passam em 3.12; os wheels cp314 precisam ser confirmados no
  `poetry install` dentro do container (ver `docs/compat.md`).
- **`poetry.lock`**: não regenerável aqui (ver §2.5).

## 5. Empacotamento

- `__pycache__` / `*.pyc` / `.pytest_cache` removidos do projeto antes do
  zip (o `.gitignore` já os cobre; a limpeza foi refeita após a última
  rodada de testes).
- `~/workspace/leitor-epub.zip`: contém exatamente o conteúdo de
  `~/workspace/leitor-epub/` (ver `MANIFEST.md`); verificado listando o
  zip — nenhum `.pyc`, nenhum `__pycache__`, nenhum `.env`, nenhum `data/`,
  nenhum segredo (varredura por padrões de senha/token sem achados além
  de placeholders e valores fixos de teste).
