"""Detecção de tipo de asset por magic bytes (assinatura dos primeiros bytes).

PROJECT_SCOPE §5.2/§11.5: o ``media-type`` do OPF nunca é fonte da verdade —
o ``Content-Type`` servido e a aceitação do asset vêm dos bytes reais.
Usado por ``services.asset_cdn.get_asset`` (antes de cachear no Redis) e
pelos routers de asset/capa (para o ``Content-Type`` da resposta).

Regras:

* Extensão conhecida (``.jpg``, ``.png``, ...): o conteúdo detectado TEM
  que ser o MIME daquela extensão — divergência é rejeitada.
* Extensão desconhecida/ausente: aceita só se o conteúdo for uma imagem ou
  fonte reconhecida; nesse caso serve o MIME detectado.
* Conteúdo irreconhecível (incluindo vazio) é sempre rejeitado.
* SVG é texto: só é aceito se começar (após BOM/``<?xml ...?>`` opcional)
  por ``<svg`` e não contiver ``<script``, handlers ``on*`` ou
  ``javascript:`` — um SVG com script servido como imagem não executa em
  ``<img>``, mas pode executar se aberto diretamente; rejeitar é mais seguro.
"""
from __future__ import annotations

import re

# MIME por extensão declarada no href dentro do EPUB.
EXT_TO_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".ico": "image/x-icon",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}

_SVG_FORBIDDEN = re.compile(
    r"<\s*script|on\w+\s*=|javascript\s*:|<\s*(?:iframe|object|embed|foreignobject)",
    re.IGNORECASE,
)


class AssetValidationError(ValueError):
    """Bytes do asset não correspondem a um tipo de imagem/fonte válido."""


def detect_mime(data: bytes) -> str | None:
    """Devolve o MIME detectado pelos magic bytes, ou ``None``."""
    if not data:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:2] == b"BM":
        return "image/bmp"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    if data[:4] == b"\x00\x00\x01\x00":
        return "image/x-icon"
    if data[:4] == b"wOFF":
        return "font/woff"
    if data[:4] == b"wOF2":
        return "font/woff2"
    if data[:4] == b"\x00\x01\x00\x00" or data[:4] == b"true":
        return "font/ttf"
    if data[:4] == b"OTTO":
        return "font/otf"
    # SVG: texto XML que começa por <svg (após BOM / declaração XML).
    text = data[:4096]
    if text.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<?xml"):
        end = text.find(b"?>")
        if end != -1:
            text = text[end + 2 :]
    stripped = text.lstrip(b" \t\r\n")
    if stripped.startswith(b"<svg"):
        head = data[:65536]
        try:
            decoded = head.decode("utf-8", errors="ignore")
        except Exception:
            return None
        if _SVG_FORBIDDEN.search(decoded):
            return None
        return "image/svg+xml"
    return None


def validate_asset(data: bytes, href: str) -> str:
    """Valida os bytes contra a extensão de ``href``.

    Devolve o MIME a servir. Levanta :class:`AssetValidationError` quando o
    conteúdo é irreconhecível ou diverge da extensão declarada.
    """
    detected = detect_mime(data)
    if detected is None:
        raise AssetValidationError(
            f"asset irreconhecível (magic bytes desconhecidos): {href!r}"
        )
    ext = "." + href.rsplit(".", 1)[-1].lower() if "." in href.rsplit("/", 1)[-1] else ""
    expected = EXT_TO_MIME.get(ext)
    if expected is not None and expected != detected:
        raise AssetValidationError(
            f"asset {href!r} declara {expected} mas o conteúdo é {detected}"
        )
    return detected
