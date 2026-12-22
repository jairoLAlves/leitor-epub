# Python 3.14 compatibility

O projeto fixa `python = "^3.14"` no `pyproject.toml` e a imagem Docker usa
`python:3.14-slim`. Pacotes com extensão em C (`asyncpg`, `argon2-cffi`,
`pydantic-core`, `lxml`) historicamente atrasam os wheels de CPython novo.
Se `poetry install` falhar:

1. Confira os wheels cp314 do pacote no PyPI.
2. Trave a versão mais nova que tenha wheel cp314 no `pyproject.toml`.
3. Documente o pin na tabela abaixo.

## Estado da verificação (honesto)

- **Não verificado em Python 3.14 neste ambiente.** A auditoria de
  2026-12-12 rodou em Python 3.12.3 (único disponível aqui): todas as
  dependências do `pyproject.toml` — incluindo `asyncpg`, `argon2-cffi`,
  `pydantic-core`, `lxml`, `bleach`, `tinycss2` — instalaram por pip e os
  30 testes passaram. Isso prova o código, não os wheels cp314.
- O `poetry lock` **não pôde ser regenerado aqui**: o Poetry 2.5.3 recusa
  o lock porque o Python ativado é o 3.12.3 e o projeto exige `^3.14`
  ("The currently activated Python version 3.12.3 is not supported by the
  project (^3.14)"). Não há Python 3.14 nesta máquina. Para regenerar,
  numa máquina com Python 3.14:
  ```bash
  poetry env use 3.14
  poetry lock
  poetry install
  ```
  O `poetry.lock` atual (do projeto-base) **não foi editado à mão** e
  continua válido para as dependências antigas; ele só não inclui
  `beautifulsoup4` nem `tinycss2` (adicionados ao `pyproject.toml` nesta
  unificação). Rode `poetry lock` antes do primeiro `poetry install`.
- `tinycss2` é dependência direta nova: o `bleach.css_sanitizer`
  (usado em `services/sanitizer.py`) importa `tinycss2`, que **não** vem
  instalado junto com o `bleach` 6.4.0 (o lock antigo nem o lista). Sem
  ele, a aplicação nem importa o sanitizer. Por isso `tinycss2 = "^1.4.0"`
  entrou no `pyproject.toml`.

## Pins declarados no pyproject (origem: projeto-base, não re-verificados)

| Pacote | Restrição | Motivo declarado |
|--------|-----------|------------------|
| asyncpg | ^0.31.0 | 0.30.0 não tem wheels cp314 |
| lxml | >=6.1.3,<7 | 5.x não publica wheels cp314; 6.1.3 introduziu cp314 manylinux |

## Build notes

- O `Dockerfile` faz UM único `poetry install --only main --no-root` e
  importa o pacote via `PYTHONPATH=/app/src` (src-layout). Não há mais
  segundo install nem cópia do `README.md` no build — ver
  `docs/AUDITORIA.md`.
- O `Dockerfile` instala o Poetry via `install.python-poetry.org`
  (download em build time). Se a rede de build for restrita, pré-instale
  o Poetry numa imagem-base própria.
