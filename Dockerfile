# Leitor EPUB — imagem do app (FastAPI).
#
# Decisão de importação (ver docs/AUDITORIA.md): UM único `poetry install
# --only main --no-root` e `PYTHONPATH=/app/src`. O projeto é src-layout
# (`packages = [{include = "epub_reader", from = "src"}]`), então o pacote
# só seria importável se o segundo `poetry install` (sem --no-root) o
# instalasse no site-packages — o que exigia copiar o README.md antes
# (o pyproject declara `readme = "README.md"`) e reinstalava tudo.
# Com PYTHONPATH o `uvicorn epub_reader.main:app` resolve direto de
# /app/src, sem instalar o projeto e sem depender do README no build.
# O Dockerfile antigo tinha os dois installs; este tem só um.
FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src \
    POETRY_VERSION=2.0.0 \
    POETRY_HOME=/opt/poetry \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_CREATE=false

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && curl -sSL https://install.python-poetry.org | python3 - \
    && ln -s /opt/poetry/bin/poetry /usr/local/bin/poetry

WORKDIR /app

COPY pyproject.toml poetry.lock ./
RUN poetry install --only main --no-root --no-ansi

COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY src/ ./src/

RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /data/books \
    && chown -R appuser:appuser /data /app
USER appuser

EXPOSE 8000
CMD ["uvicorn", "epub_reader.main:app", "--host", "0.0.0.0", "--port", "8000"]
