"""CDN de assets em Redis (imagens/fontes do EPUB).

Chave ``asset:v2:<sha256(file_hash:href)>`` — o ``v2`` invalida o cache da
v1, que foi gravado sem validação de magic bytes. TTL 7 dias.

Segurança (PROJECT_SCOPE §5.2): o membro do ZIP é extraído com
``extract_member`` (rejeita ``..``, absolutos e NUL, com teto de tamanho) e
os bytes passam por ``services.magic.validate_asset`` ANTES do ``SETEX`` —
só entra no cache o que os magic bytes confirmam ser imagem/fonte, com o
MIME condizente com a extensão declarada.
"""
import hashlib
from pathlib import Path

import redis.asyncio as redis

from .epub_parser import extract_member
from .magic import AssetValidationError, validate_asset

__all__ = ["AssetValidationError", "get_asset"]


def _key(book_hash: str, href: str) -> str:
    digest = hashlib.sha256(f"{book_hash}:{href}".encode()).hexdigest()
    return f"asset:v2:{digest}"


async def get_asset(r: redis.Redis, epub_path: Path, book_hash: str,
                    href: str, ttl: int, max_bytes: int) -> bytes:
    k = _key(book_hash, href)
    cached = await r.get(k)
    if cached is not None:
        return cached
    data = extract_member(epub_path, href, max_bytes)
    # Validação por magic bytes ANTES de cachear: bytes falsos (ex.: texto
    # com extensão .jpg) nunca chegam ao Redis nem ao navegador.
    validate_asset(data, href)
    await r.setex(k, ttl, data)
    return data
