# MANIFEST — leitor-epub (2026-12-12)

Cada pasta e arquivo do projeto, com linhas (contadas com `wc -l`), o que
faz e o status. Total: **58 arquivos** (código, docs, testes e config —
sem `__pycache__`, sem `.env`, sem `data/`). Status: `completo` = auditado
e verificado; `verificado` = coberto por teste ou comando da auditoria.

## Raiz

| Caminho | Linhas | O que faz | Status |
|---|---|---|---|
| `.env.example` | 24 | Todas as variáveis de ambiente, só com placeholders | completo |
| `.gitignore` | 31 | Ignora `.env`, `data/`, `*.epub`, `__pycache__`, `.pytest_cache`, venvs | completo |
| `Dockerfile` | 43 | Imagem do app: Python 3.14, Poetry, 1 install, `PYTHONPATH=/app/src`, usuário não-root | completo |
| `PROJECT_SCOPE.md` | 111 | Contrato de escopo + adendo JSONB/frontend | completo |
| `README.md` | 231 | Como subir, primeiro uso, verificação, API, frontend, testes, segurança, solução de problemas | completo |
| `MANIFEST.md` | 101 | Este arquivo | completo |
| `alembic.ini` | 39 | Config do Alembic (URL sobrescrita por `migrations/env.py`) | completo |
| `podman-compose.yml` | 90 | Postgres 16 + Redis 7 + app (redes internas, sem portas públicas; app com `userns_mode: keep-id` para Podman rootless) | completo |
| `poetry.lock` | 2227 | Lock do projeto-base — **não inclui bs4/tinycss2; rodar `poetry lock`** | completo* |
| `pyproject.toml` | 35 | Poetry: FastAPI, SQLAlchemy, asyncpg, Alembic, bleach+tinycss2, bs4, lxml, redis | completo |

\* Ver `docs/compat.md`: o lock não pôde ser regenerado neste ambiente (só há Python 3.12).

## docs/

| Caminho | Linhas | O que faz | Status |
|---|---|---|---|
| `docs/AUDITORIA.md` | 233 | Auditoria arquivo por arquivo + correções + verificações desta passada | completo |
| `docs/ORIGENS.md` | 106 | De onde veio cada parte (3 protótipos) e o que foi descartado | completo |
| `docs/compat.md` | 54 | Notas Python 3.14, estado da verificação, `poetry lock` | completo |
| `docs/security.md` | 36 | Threat model: 13 ameaças + limites conhecidos | completo |

## migrations/

| Caminho | Linhas | O que faz | Status |
|---|---|---|---|
| `migrations/env.py` | 68 | Alembic async, URL de `settings`, `Base.metadata` | verificado |
| `migrations/versions/0001_initial.py` | 111 | Schema completo: users, books, user_books, reading_progress, annotations | verificado |
| `migrations/versions/0002_add_content_jsonb.py` | 28 | `books.content` JSONB + índice GIN | verificado |

## src/epub_reader/

| Caminho | Linhas | O que faz | Status |
|---|---|---|---|
| `src/epub_reader/__init__.py` | 1 | `__version__ = "0.1.0"` | completo |
| `src/epub_reader/config.py` | 24 | Settings (Pydantic, `.env`, sem defaults secretos) | completo |
| `src/epub_reader/db.py` | 13 | Engine async + `get_db` | completo |
| `src/epub_reader/deps.py` | 37 | `get_current_user` (JWT + revogação) e `require_admin` | verificado |
| `src/epub_reader/main.py` | 63 | App FastAPI, routers, `/static`, `/healthz`, `/readyz` | verificado |
| `src/epub_reader/redis_client.py` | 25 | Cliente Redis (singleton) | completo |
| `src/epub_reader/security.py` | 36 | Argon2id, JWT com `jti` | verificado |
| `src/epub_reader/models/__init__.py` | 6 | Exporta Base e modelos | completo |
| `src/epub_reader/models/base.py` | 5 | `DeclarativeBase` | completo |
| `src/epub_reader/models/book.py` | 58 | `Book` (+`content` JSONB), `UserBook`, `ReadingProgress` | verificado |
| `src/epub_reader/models/user.py` | 18 | `User` (email, hash Argon2, role) | completo |
| `src/epub_reader/models/annotation.py` | 23 | `Annotation` | completo |
| `src/epub_reader/routers/__init__.py` | 0 | Pacote (vazio) | completo |
| `src/epub_reader/routers/auth.py` | 73 | Register/login/logout/me, rate limit | verificado |
| `src/epub_reader/routers/books.py` | 202 | Upload (JSONB + cache), lista, detalhe, capa | verificado |
| `src/epub_reader/routers/content.py` | 119 | Chapters, chapter (JSONB), content (HTML), asset (magic bytes) | verificado |
| `src/epub_reader/routers/progress.py` | 74 | GET/PUT de progresso | verificado |
| `src/epub_reader/routers/annotations.py` | 52 | GET/POST/DELETE de anotações | verificado |
| `src/epub_reader/schemas/__init__.py` | 0 | Pacote (vazio) | completo |
| `src/epub_reader/schemas/annotation.py` | 22 | Schemas de anotação | completo |
| `src/epub_reader/schemas/auth.py` | 17 | Register/login/token | completo |
| `src/epub_reader/schemas/book.py` | 20 | `BookOut` (+`has_content`) | completo |
| `src/epub_reader/schemas/progress.py` | 20 | `ProgressUpdate`/`ProgressOut` | completo |
| `src/epub_reader/services/__init__.py` | 0 | Pacote (vazio) | completo |
| `src/epub_reader/services/asset_cdn.py` | 39 | CDN Redis de assets, com validação de magic bytes | verificado |
| `src/epub_reader/services/epub_parser.py` | 316 | Parser OPF 2.0/3.0, nav/NCX, rootfiles variados | verificado |
| `src/epub_reader/services/jsonb_extractor.py` | 446 | EPUB → blocos estruturados (JSONB), XSS-safe | verificado |
| `src/epub_reader/services/magic.py` | 114 | Detecção de MIME por magic bytes | verificado |
| `src/epub_reader/services/ratelimit.py` | 13 | Rate limit em Redis | verificado |
| `src/epub_reader/services/sanitizer.py` | 80 | Bleach + CSSSanitizer + CSP + rewrite de assets | verificado |
| `src/epub_reader/static/index.html` | 163 | SPA: auth, biblioteca, leitor | completo |
| `src/epub_reader/static/reader.css` | 353 | Temas claro/sépia/escuro, biblioteca, leitor, responsivo | completo |
| `src/epub_reader/static/reader.js` | 780 | SPA: biblioteca, leitor paginado/rolagem, progresso, anotações | verificado |

## tests/ e tools/

| Caminho | Linhas | O que faz | Status |
|---|---|---|---|
| `tests/conftest.py` | 126 | EPUB sintético + env dummy de teste | verificado |
| `tests/fakes.py` | 230 | `FakeRedis` e `FakeSession` em memória | verificado |
| `tests/test_parser.py` | 53 | Parser, TOC, capa, traversal | verificado |
| `tests/test_jsonb_extractor.py` | 104 | Extrator JSONB, zip-slip | verificado |
| `tests/test_sanitizer.py` | 46 | Sanitizer, CSP, allowlist de CSS | verificado |
| `tests/test_magic.py` | 65 | Magic bytes (8 tipos, divergências, SVG) | verificado |
| `tests/test_api.py` | 263 | Integração da API (12 testes, TestClient) | verificado |
| `tools/extract_epub.py` | 58 | CLI de extração offline EPUB → JSON | verificado |

## Verificação (resumo — detalhes em `docs/AUDITORIA.md`)

- `pytest tests/ -q`: **32 passed** (Python 3.12.3, venv limpo).
- `python -m py_compile` em todo o código: OK.
- `node --check` em `reader.js`: OK.
- `tools/extract_epub.py` no EPUB sintético: 2 capítulos, 10 blocos, 2 imagens.
- `alembic upgrade head --sql`: 5 tabelas + `content JSONB` + índice GIN.
- OpenAPI: 17 paths. Sem segredos, sem `innerHTML` com conteúdo do livro,
  sem CDN externo no frontend.
