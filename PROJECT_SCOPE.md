# PROJECT_SCOPE.md — Leitor EPUB Seguro (`epub-reader`)

> **Agente DSH**: fonte da verdade. Não implemente features fora da seção 7.2.

## 1. Objetivo
Leitor EPUB multi-usuário, seguro, funcional, em Podman + PG + Redis + Poetry + Python 3.14.
empacotado em containers Podman, com persistência em PostgreSQL e cache de assets
(imagens/fontes) em Redis. O foco é ler EPUBs reais — inclusive os
heterogêneos, com OPF 2.0 e 3.0, rootfiles em caminhos variados e NCX como
único TOC.


## 2. Stack (fixa)
FastAPI · Uvicorn · SQLAlchemy 2 async · asyncpg · Alembic · Pydantic v2 ·
python-jose · passlib[argon2] · bleach · tinycss2 · lxml · redis · Podman/podman-compose.

## 3. Containers
- `postgres:16-alpine` — sem porta pública — rede `db-net`
- `redis:7-alpine` — sem porta pública — rede `db-net` — senha obrigatória
- `app` — porta `127.0.0.1:8000` — redes `db-net` + `web-net` — `read_only`, non-root

## 4. Modelo de dados
`users`, `books`, `user_books`, `reading_progress`, `annotations`.
Assets e TOC cacheados no Redis com TTLs definidos em `config.py`.

## 5. Parser
Lê `META-INF/container.xml` → OPF. Suporta 5 padrões de rootfile
(`content.opf`, `OEBPS/`, `OPS/`, `book.opf`, `EPUB/`). Prefere `nav` (EPUB3),
fallback `toc.ncx`. Metadata nula é permitida (não inventar `creator`).

## 6. API
`/api/auth/*` · `/api/books` · `/api/books/{id}` · `/api/books/{id}/content/{n}` ·
`/api/books/{id}/asset?href=` · `/api/books/{id}/annotations` · `/healthz` · `/readyz`.

## 7.1 Dentro do escopo (v1)
Upload admin · JWT+Argon2 · biblioteca por usuário · TOC · spine · imagens via Redis ·
progresso · anotações · rate limit · sanitização · containerização.

## 7.2 Fora do escopo (v1) — NÃO implementar
DRM · sync realtime · TTS · conversão · full-text search · offline/PWA ·
compartilhamento público · temas custom · MOBI/PDF · editor EPUB.

## 11. Regras para o agente
1. Não alterar stack da seção 2.
2. Não implementar 7.2.
3. Não expor portas de PG/Redis.
4. HTML de EPUB sempre passa por `sanitizer.py`.
5. `media-type` nunca é fonte da verdade — validar magic bytes.
6. `href` sempre via `PurePosixPath` + rejeição de `..`.
7. Toda feature mapeada a um item do backlog.
8. Schema via migration Alembic — nada de `create_all`.
9. Testes unitários em `epub_parser.py` e `sanitizer.py`.

## Adendo — JSONB + frontend (2026-12-12, unificação dos 3 protótipos)

Este adendo registra o que mudou em relação ao escopo original. Nada da
seção 7.2 foi implementado.

### JSONB (conteúdo estruturado no PostgreSQL)

- `books.content` JSONB (nullable) + índice GIN — migration
  `0002_add_content_jsonb.py`. Formato:
  `{"metadata": {...}, "toc": [...], "spine": [{"id", "href", "title",
  "blocks": [...]} ], "resources": {"images": [...], "fonts": [...]}}`,
  onde cada bloco é `{type: paragraph|heading|list|blockquote|pre|image|hr,
  runs: [{text, style?, href?}], ...}` — **nunca HTML cru**.
- Extração em `services/jsonb_extractor.py` (porte de
  `books_generation/epub_to_jsonb.py`, adaptado ao `ParsedBook` do parser).
- Imagens/fontes **não** vão para o JSONB: continuam servidas só via Redis
  CDN com auth (`asset:<sha256(file_hash:href)>`, TTL 7 dias). Blocos de
  imagem referenciam o `href` resolvido dentro do ZIP.
- `GET /{id}` prefere o JSONB gravado e só re-parseia como fallback;
  `GET /{id}/chapters` e `GET /{id}/chapter/{n}` leem do JSONB;
  `GET /{id}/content/{n}` (HTML sanitizado) fica como fallback.
- `BookOut` passa a expor `has_content: bool`.
- Cache Redis `opf:<hash>` / `toc:<hash>` (TTL 1 dia), conforme §4.2.
- `tools/extract_epub.py`: CLI de extração offline (`livro.epub -o livro.json`).

### Progresso e logout (faltavam no protótipo-base)

- Novo `routers/progress.py`: `GET/PUT /api/books/{id}/progress`
  `{spine_index, page_index?, scroll_position?}`. `ReadingProgress` ganhou
  `page_index` e `scroll_position` (migration `0001_initial.py`).
- `POST /api/auth/logout`: revoga o `jti` no Redis (`revoked:<jti>`).
- `GET /api/books/{id}/cover` (capa via asset CDN) e rate limit no endpoint
  de asset (60/min por usuário).

### Frontend (SPA, sem CDN externo — nada de epub.js)

- `src/epub_reader/static/` reescrito: login/registro; biblioteca em grade
  (capa via `/cover` ou gradiente com iniciais, busca, ordenação,
  estatísticas, upload drag-and-drop só para admin); leitor com sumário,
  temas claro/sépia/escuro, fonte serif/sans/mono, tamanho 14–28,
  line-height 1.4–2.2, margem, justificar, modo paginado por colunas vs
  rolagem, teclado ← →, swipe, progresso com debounce + restore, marcador e
  anotações por seleção de texto. Preferências em `localStorage` por livro.
- Renderização dos capítulos a partir dos blocos JSONB com DOM API
  (`createElement`/`textContent`); nunca `innerHTML` com conteúdo do livro.
  Fallback para o iframe do endpoint HTML sanitizado quando não há JSONB.

### Pendências conhecidas — resolvidas na auditoria de 2026-12-12

- Validação de magic bytes em assets (§5.2/§11.5): **implementada** —
  `services/magic.py` + validação em `services/asset_cdn.py` antes do
  `SETEX`, `Content-Type` detectado nos routers, 415 para bytes falsos,
  chave de cache `asset:v2:`. Ver `docs/AUDITORIA.md` e `tests/test_magic.py`.
- `poetry.lock` **ainda precisa ser regenerado** (`poetry lock` com Python
  3.14 — não foi possível neste ambiente, que só tem Python 3.12; o lock
  antigo não foi editado à mão). Ver `docs/compat.md`.
- `tinycss2` entrou como dependência direta (`pyproject.toml`): o
  `bleach.css_sanitizer` precisa dele e ele não vem com o bleach.
