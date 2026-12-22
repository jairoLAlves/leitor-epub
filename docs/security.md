# Threat model (v1)

## Ameaças e mitigações

| # | Ameaça | Mitigação (onde) |
|---|--------|------------------|
| 1 | XSS via conteúdo do EPUB | Caminho principal (JSONB) nem transporta HTML: blocos estruturados renderizados com DOM API (`createElement`/`textContent`). Fallback HTML passa por `bleach` (allowlist de tags/atributos + `CSSSanitizer` com allowlist de propriedades) + CSP injetada + iframe `sandbox="allow-same-origin"` (`services/sanitizer.py`, `static/reader.js`) |
| 2 | Path traversal em `href` de asset | `posixpath.normpath` + rejeição de `..`, absoluto e NUL em `services/epub_parser.py::extract_member` (testado: `../etc/passwd` → 404) |
| 3 | Zip bomb / zip-slip | Upload em streaming com corte em 500 MB; extrator rejeita >10k entradas ou >500 MB descompactados e qualquer entrada com `..` (`services/jsonb_extractor.py::check_zip_safety`); upload rejeitado com 422 se a extração recusar o arquivo; por asset, teto de 10 MB (`services/epub_parser.py`) |
| 4 | SQL injection | Só consultas parametrizadas do SQLAlchemy; nada de SQL montado com string |
| 5 | Senha fraca / cracking | Argon2id via passlib; senha mínima de 8 caracteres (`schemas/auth.py`); nunca armazenada em claro |
| 6 | Roubo de token | JWT curto (60 min, configurável) + revogação por `jti` no Redis (`revoked:<jti>`, `POST /api/auth/logout`); `get_current_user` recusa token revogado |
| 7 | Força bruta | Rate limit em Redis: `/auth/*` 10/min por e-mail/rota, assets 60/min por usuário (`services/ratelimit.py`) |
| 8 | Asset envenenado (MIME mentiroso) | **Implementado em 2026-12-12**: `services/magic.py` detecta JPEG/PNG/GIF/WebP/SVG/BMP/TIFF/ICO e fontes woff/woff2/ttf/otf pelos magic bytes; `services/asset_cdn.py` valida ANTES do `SETEX` no Redis e rejeita divergência extensão×conteúdo; routers devolvem o `Content-Type` detectado (nunca o da extensão) e respondem 415 a bytes falsos; SVG com `<script>`/handlers é rejeitado. Chave de cache `asset:v2:` invalida o cache v1, gravado sem validação. Testes em `tests/test_magic.py` e `tests/test_api.py` |
| 9 | Acesso entre usuários | Toda consulta de livro/progresso/anotação/asset exige `user_books` com o `user_id` do token (`routers/*`); testado: livro de outro usuário → 404 |
| 10 | Fuga de container | App `read_only: true`, `cap_drop: ALL`, usuário não-root (UID 1000), `no-new-privileges:true`, Postgres/Redis sem porta pública, só na rede interna `db-net` (`podman-compose.yml`, `Dockerfile`) |
| 11 | Path traversal no nome do upload | O nome original do arquivo **nunca** vira caminho: o temporário é `.upload-<uuid4>.epub` e o final é `<sha256>.epub` (`routers/books.py`) |
| 12 | CSS malicioso em capítulo | `style` passa por `CSSSanitizer` com allowlist (`ALLOWED_CSS_PROPS`): `position`, `background-image: url(...)` e afins são removidos (`services/sanitizer.py`, testado) |
| 13 | Vazamento de segredo | `.env` nunca commitado (`.gitignore`); `.env.example` só com placeholders; senhas e `JWT_SECRET` só via ambiente; nenhum segredo no código nem nos testes (os testes usam valores fixos de teste) |

## O que este threat model NÃO cobre (limites conhecidos)

- **Sem RLS no Postgres**: o isolamento entre usuários é feito na
  aplicação (junção com `user_books`), não por Row-Level Security. Quem
  tiver acesso direto ao banco vê todos os livros.
- **Sem log de auditoria**: logins, uploads e acessos não são registrados
  para investigação posterior.
- **JWT sem refresh token**: expirou, precisa logar de novo (60 min).
- **Upload só valida o EPUB depois de gravar o temporário**: o corte de
  500 MB acontece durante o streaming, mas o arquivo temporário existe em
  disco até o fim da validação; o diretório é volume dedicado (`/data/books`).
- **Sem verificação de integridade do EPUB além do parse**: um EPUB válido
  mas com conteúdo enganoso (texto falso, metadados errados) é aceito como
  está — o app não verifica autoria nem assinatura.
- **Rate limit por IP não existe**: o limite é por usuário/e-mail
  autenticado (ou por e-mail no login), não por IP de origem.
