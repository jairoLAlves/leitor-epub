"""Testes do sanitizer (bleach + CSP + rewrite de assets)."""
from epub_reader.services.sanitizer import sanitize_chapter

BOOK_ID = "00000000-0000-0000-0000-000000000000"


def test_remove_script_e_event_handlers():
    raw = b"""<html><head><title>t</title></head><body>
      <p onclick="alert(1)">texto</p>
      <script>alert("xss")</script>
      <a href="javascript:alert(1)">clique</a>
      </body></html>"""
    out = sanitize_chapter(raw, book_id=BOOK_ID, chapter_href="OEBPS/ch1.xhtml")
    assert "<script" not in out
    assert "onclick" not in out
    assert "javascript:" not in out
    assert "texto" in out
    assert "clique" in out


def test_reescreve_src_imagem_para_asset():
    raw = b'<html><body><img src="fig1.png" alt="fig"/></body></html>'
    out = sanitize_chapter(raw, book_id=BOOK_ID, chapter_href="OEBPS/ch1.xhtml")
    assert f"/api/books/{BOOK_ID}/asset?href=OEBPS%2Ffig1.png" in out
    assert 'alt="fig"' in out


def test_injeta_csp():
    raw = b"<html><body><p>oi</p></body></html>"
    out = sanitize_chapter(raw, book_id=BOOK_ID, chapter_href="ch1.xhtml")
    assert "Content-Security-Policy" in out
    assert "script-src 'none'" in out


def test_css_allowlist_filtra_propriedades():
    # color/font-size (permitidos) ficam; position e background-image com
    # url externa (perigosos) são removidos pelo CSSSanitizer.
    raw = (b'<html><body><p style="color: red; position: absolute; '
           b'background-image: url(http://x.evil/a.png); '
           b'font-size: 20px;">oi</p></body></html>')
    out = sanitize_chapter(raw, book_id=BOOK_ID, chapter_href="ch1.xhtml")
    assert "color: red" in out
    assert "font-size: 20px" in out
    assert "position" not in out
    assert "background-image" not in out
    assert "x.evil" not in out
