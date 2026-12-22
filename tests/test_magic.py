"""Testes de detecção por magic bytes (services/magic.py)."""
import pytest

from epub_reader.services.magic import (
    AssetValidationError,
    detect_mime,
    validate_asset,
)

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6300000002000100e5265b060000000049454e44ae426082"
)
JPEG = bytes.fromhex("ffd8ffe000104a46494600010101006000600000ffd9")
GIF = b"GIF89a" + b"\x00" * 10
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 4
WOFF2 = b"wOF2" + b"\x00" * 10
TTF = b"\x00\x01\x00\x00" + b"\x00" * 10
OTF = b"OTTO" + b"\x00" * 10
SVG_OK = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"></svg>'
SVG_SCRIPT = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
SVG_ONLOAD = b'<svg onload="alert(1)"></svg>'


def test_detect_imagens_e_fontes():
    assert detect_mime(PNG) == "image/png"
    assert detect_mime(JPEG) == "image/jpeg"
    assert detect_mime(GIF) == "image/gif"
    assert detect_mime(WEBP) == "image/webp"
    assert detect_mime(WOFF2) == "font/woff2"
    assert detect_mime(TTF) == "font/ttf"
    assert detect_mime(OTF) == "font/otf"
    assert detect_mime(SVG_OK) == "image/svg+xml"


def test_detect_rejeita_texto_e_vazio():
    assert detect_mime(b"isto nao e uma imagem") is None
    assert detect_mime(b"") is None
    assert detect_mime(b"\x89PNG") is None  # assinatura incompleta


def test_detect_svg_com_script_rejeitado():
    assert detect_mime(SVG_SCRIPT) is None
    assert detect_mime(SVG_ONLOAD) is None


def test_validate_extensao_condizente():
    assert validate_asset(PNG, "OEBPS/fig1.png") == "image/png"
    assert validate_asset(JPEG, "cover.jpg") == "image/jpeg"
    assert validate_asset(JPEG, "cover.jpeg") == "image/jpeg"
    assert validate_asset(WOFF2, "font.woff2") == "font/woff2"
    # Sem extensão conhecida: aceita pelo conteúdo detectado.
    assert validate_asset(PNG, "OEBPS/imagem-sem-extensao") == "image/png"


def test_validate_divergencia_rejeitada():
    # PNG com extensão .jpg: o conteúdo manda, a extensão mente.
    with pytest.raises(AssetValidationError):
        validate_asset(PNG, "foto.jpg")
    # Texto com extensão .jpg.
    with pytest.raises(AssetValidationError):
        validate_asset(b"nao e imagem", "foto.jpg")
    # Bytes irreconhecíveis com qualquer extensão.
    with pytest.raises(AssetValidationError):
        validate_asset(b"\x00\x01\x02\x03", "fig.png")
