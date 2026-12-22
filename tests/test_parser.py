"""Testes do parser EPUB (OPF 2.0 + NCX, rootfile em OEBPS/)."""
from pathlib import Path

from epub_reader.services.epub_parser import (
    EpubParseError,
    extract_member,
    parse_epub,
)


def test_parse_metadata_e_spine(test_epub: Path):
    parsed = parse_epub(test_epub)
    assert parsed.title == "Livro de Teste"
    assert parsed.creator == "Autor de Teste"
    assert parsed.language == "pt-BR"
    assert parsed.identifier == "urn:uuid:teste-1234"
    assert parsed.opf_version == "2.0"
    assert parsed.rootfile_path == "OEBPS/content.opf"
    assert parsed.opf_dir == "OEBPS"
    assert len(parsed.spine) == 2
    assert parsed.spine[0].href == "OEBPS/ch1.xhtml"
    assert parsed.spine[1].href == "OEBPS/ch2.xhtml"


def test_parse_toc_ncx(test_epub: Path):
    parsed = parse_epub(test_epub)
    assert len(parsed.toc) == 2
    assert parsed.toc[0].label == "Capítulo Um"
    assert parsed.toc[0].href == "OEBPS/ch1.xhtml"
    assert parsed.toc[1].label == "Capítulo Dois"


def test_parse_cover(test_epub: Path):
    parsed = parse_epub(test_epub)
    assert parsed.cover_href == "OEBPS/cover.jpg"


def test_extract_member_rejeita_traversal(test_epub: Path):
    try:
        extract_member(test_epub, "../etc/passwd", 1024)
    except EpubParseError:
        return
    raise AssertionError("traversal deveria ser rejeitado")


def test_parse_epub_invalido(tmp_path: Path):
    bad = tmp_path / "ruim.epub"
    bad.write_bytes(b"isto nao e um zip")
    try:
        parse_epub(bad)
    except EpubParseError:
        return
    raise AssertionError("epub inválido deveria levantar EpubParseError")
