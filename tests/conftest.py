"""Fixture: EPUB sintético mínimo (OPF 2.0 + NCX + 2 capítulos XHTML).

Não depende dos 75 EPUBs do usuário. Cobre: heading, parágrafo com
negrito/itálico/link interno, lista, imagem e um payload <script> (que deve
ser descartado na extração e removido na sanitização).

Ambiente de teste: as variáveis abaixo são fixadas ANTES de qualquer import
da aplicação, para que `config.py` nunca leia um `.env` real nem tente
conectar no Postgres/Redis de verdade. Os testes de API substituem `get_db`
e `get_redis` por fakes em memória (ver `tests/fakes.py`).
"""
import os
import tempfile
import zipfile
from pathlib import Path

import pytest

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://epub_reader:trocar@localhost:5432/epub_reader",
)
os.environ.setdefault("REDIS_PASSWORD", "senha-somente-para-testes")
os.environ.setdefault("JWT_SECRET", "segredo-somente-para-testes" + "x" * 32)
os.environ.setdefault(
    "BOOKS_DIR", tempfile.mkdtemp(prefix="leitor-epub-test-books-")
)

CONTAINER_XML = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""

OPF = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Livro de Teste</dc:title>
    <dc:creator>Autor de Teste</dc:creator>
    <dc:language>pt-BR</dc:language>
    <dc:identifier id="uid">urn:uuid:teste-1234</dc:identifier>
    <dc:publisher>Editora Teste</dc:publisher>
    <dc:description>Um livro sintético para testes.</dc:description>
    <meta name="cover" content="cover-img"/>
  </metadata>
  <manifest>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>
    <item id="ch2" href="ch2.xhtml" media-type="application/xhtml+xml"/>
    <item id="cover-img" href="cover.jpg" media-type="image/jpeg" properties="cover-image"/>
    <item id="fig1" href="fig1.png" media-type="image/png"/>
  </manifest>
  <spine toc="ncx">
    <itemref idref="ch1"/>
    <itemref idref="ch2"/>
  </spine>
</package>
"""

NCX = """<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head><meta name="dtb:uid" content="urn:uuid:teste-1234"/></head>
  <docTitle><text>Livro de Teste</text></docTitle>
  <navMap>
    <navPoint id="np1" playOrder="1">
      <navLabel><text>Capítulo Um</text></navLabel>
      <content src="ch1.xhtml"/>
    </navPoint>
    <navPoint id="np2" playOrder="2">
      <navLabel><text>Capítulo Dois</text></navLabel>
      <content src="ch2.xhtml"/>
    </navPoint>
  </navMap>
</ncx>
"""

CH1 = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Capítulo Um</title></head>
<body>
  <h1>Capítulo Um</h1>
  <p>Primeiro parágrafo com <strong>negrito</strong> e <em>itálico</em>.</p>
  <p>Veja <a href="#nota">a nota</a> e <a href="https://exemplo.com">um link externo</a>.</p>
  <ul><li>item um</li><li>item dois</li></ul>
  <p><img src="fig1.png" alt="Figura de teste"/></p>
  <script>alert("xss")</script>
</body></html>
"""

CH2 = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Capítulo Dois</title></head>
<body>
  <h2>Capítulo Dois</h2>
  <blockquote><p>Citação importante.</p></blockquote>
  <pre>código
  pré-formatado</pre>
  <hr/>
  <p>Último parágrafo.</p>
</body></html>
"""

# PNG 1x1 e JPEG mínimo (só para existirem como membros do ZIP).
PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6300000002000100e5265b060000000049454e44ae426082")
JPEG_MIN = bytes.fromhex("ffd8ffe000104a46494600010101006000600000ffd9")


def make_test_epub(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", CONTAINER_XML)
        zf.writestr("OEBPS/content.opf", OPF)
        zf.writestr("OEBPS/toc.ncx", NCX)
        zf.writestr("OEBPS/ch1.xhtml", CH1)
        zf.writestr("OEBPS/ch2.xhtml", CH2)
        zf.writestr("OEBPS/cover.jpg", JPEG_MIN)
        zf.writestr("OEBPS/fig1.png", PNG_1X1)
    return path


@pytest.fixture()
def test_epub(tmp_path: Path) -> Path:
    return make_test_epub(tmp_path / "livro-teste.epub")
