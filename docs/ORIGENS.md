# ORIGENS — de onde veio cada parte do `leitor-epub`

O projeto unifica três protótipos incompletos. Este arquivo mapeia a
proveniência de cada parte, para que nada pareça inventado do zero e nada
do que foi descartado volte por acidente.

## Fontes

| Fonte | Arquivo original | O que é |
|---|---|---|
| `ebook.zip` | projeto FastAPI + Postgres + Redis | **Base da stack** (estrutura mantida) |
| `books_generation.zip` | `epub_to_jsonb.py` + `epub_analysis.json` | **Extrator JSONB** |
| `epub_reader.zip` | app Flask + SQLite | **Frontend e UX do leitor** (referência) |
| `project_scope_md_organizado.md` | contrato de escopo | **Fonte da verdade** (§7.2 NÃO ENTRA) |

## O que veio de cada fonte

### De `ebook.zip` (base — mantida quase intacta)

- Stack: FastAPI + SQLAlchemy async + PostgreSQL 16 + Redis 7 + Podman +
  Poetry + Python 3.14, JWT + Argon2.
- `services/epub_parser.py` — OPF 2.0/3.0, nav/NCX, 5 padrões de rootfile.
- `services/sanitizer.py` — bleach + CSP + rewrite de assets.
- `services/asset_cdn.py` — Redis CDN (`asset:<sha256(hash:href)>`).
- `routers/auth.py`, `routers/books.py`, `routers/content.py`,
  `routers/annotations.py`, `models/`, `schemas/`, `config.py`, `db.py`,
  `deps.py`, `redis_client.py`, `security.py`.
- `podman-compose.yml`, `Dockerfile`, `pyproject.toml`, `poetry.lock`,
  `alembic.ini`, `docs/compat.md`, `docs/security.md`.

### De `books_generation.zip` (extrator JSONB)

- `services/jsonb_extractor.py` é um porte de `epub_to_jsonb.py`:
  `_extract_runs`, `_extract_blocks`, `extract_body_blocks`, segurança zip
  (zip-slip / zip-bomb), dedup de imagens/fontes por hash, blocos
  estruturados XSS-safe — adaptado para receber o `ParsedBook` do parser de
  `ebook.zip` em vez do `epub_analysis.json`, e para devolver o dict gravado
  em `Book.content` (JSONB).
- Diferença deliberada: o original salvava imagens/fontes em disco
  (`assets/images/...`, `assets/fonts/...`); aqui imagens/fontes **não vão
  para o JSONB nem para disco** — continuam servidas só via Redis CDN com
  auth. Os blocos de imagem referenciam o `href` resolvido dentro do ZIP.
- `tools/extract_epub.py` é o CLI fino de extração offline, herdado do
  original.
- `epub_analysis.json` (5,3 MB, 75 EPUBs reais) **não foi copiado** para o
  projeto — foi usado apenas como referência (OPF 2.0/3.0, NCX 100%).
  Os testes usam um EPUB sintético criado em fixture.

### De `epub_reader.zip` (Flask + SQLite — UX, não a stack)

- `templates/reader.html` + `static/js/reader.js` (PaginationEngine por
  colunas, temas, fonte/tamanho/line-height/margem, justificar, paginado vs
  scroll, teclado, swipe, progresso com restore, bookmarks, tooltip) e
  `static/css/reader.css` (variáveis de tema claro/sépia/escuro) são a
  referência do novo frontend em `src/epub_reader/static/` — reescrito do
  zero para a API FastAPI, sem Bootstrap e sem Google Fonts (nada de CDN).
- `templates/index.html` (biblioteca com busca, stats, upload) é a
  referência da tela de biblioteca.
- `database.py` mostrou o modelo relacional por livro (manifest_files,
  spine_order, toc) — **não replicado**: o conteúdo vai para JSONB no
  Postgres, como o usuário pediu.

## O que foi criado aqui (não existia em nenhuma fonte)

- `services/magic.py` (**auditoria de 2026-12-12**): detecção de MIME por
  magic bytes; `services/asset_cdn.py` passou a validar antes do `SETEX`
  (chave `asset:v2:`) e os routers passaram a servir o `Content-Type`
  detectado. A pendência do escopo §5.2/§11.5 está resolvida.
- `tests/test_api.py` + `tests/fakes.py` (**auditoria de 2026-12-12**):
  integração da API com TestClient e fakes em memória de Postgres/Redis.
- `Book.content` JSONB + índice GIN (`migrations/0002_add_content_jsonb.py`).
- `migrations/` inteira (`env.py` async + `0001_initial.py` com o schema
  completo do PROJECT_SCOPE §4.1) — o `ebook.zip` não trazia migrations,
  embora o `Dockerfile` já as copiasse.
- `routers/progress.py` (`GET/PUT /api/books/{id}/progress`) — previsto no
  escopo §6, mas ausente no `ebook.zip`. `ReadingProgress` ganhou
  `page_index` e `scroll_position`.
- `POST /api/auth/logout` (revogação do `jti` no Redis, `revoked:<jti>`).
- `GET /api/books/{id}/cover`, `GET /{id}/chapters`,
  `GET /{id}/chapter/{n}` (blocos JSONB), `has_content` no `BookOut`,
  cache `opf:<hash>` / `toc:<hash>` no Redis (TTL 1 dia), rate limit no
  endpoint de asset (60/min por usuário).
- O frontend completo (o `ebook.zip` tinha só 43 linhas de HTML, 22 de CSS
  e 145 de JS — login/lista/iframe).
- `.env.example` (não existia no `ebook.zip`) e `.gitignore`.
- `tests/` (parser, extrator JSONB, sanitizer) com EPUB sintético.

## O que foi descartado e por quê

| Descartado | Motivo |
|---|---|
| Flask + SQLite por livro (`epub_reader.zip`) | Stack fixada no escopo: FastAPI + Postgres; um banco SQLite por livro fragmenta os dados e impede o JSONB central |
| `.env` do `epub_reader.zip` | Continha senha real — nunca copiado; `.env.example` criado do zero, sem valores reais |
| `epub.js` via CDN (sugerido no escopo §2.1) | Dependência externa; o leitor renderiza blocos JSONB com DOM API, sem biblioteca de EPUB |
| Bootstrap / Google Fonts do frontend Flask | CDNs externos; o CSS usa variáveis próprias e fontes do sistema |
| `uploads/` e `data/` dos zips | Dados de execução, não código; `data/` é bind mount ignorado pelo git |
| `epub_analysis.json` (5,3 MB) | Arquivo de análise, não parte do app; citado apenas como referência |
| Funcionalidades do escopo §7.2 | DRM, TTS, conversão, full-text, PWA, MOBI/PDF — fora do escopo v1, não implementadas |

## Decisão central (confirmada pelo usuário)

**Texto em JSONB, assets no Redis.** O conteúdo estruturado do livro vive
em `books.content` (PostgreSQL, JSONB + GIN); imagens e fontes vivem no
Redis (CDN com auth, TTL 7 dias) e nunca entram no JSONB. O frontend pede
cada imagem em `/api/books/{id}/asset?href=...` e renderiza tudo com DOM
API — nunca `innerHTML` com conteúdo do livro.
