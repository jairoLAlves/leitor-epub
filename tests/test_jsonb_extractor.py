"""Testes do extrator JSONB (blocos estruturados, sem HTML cru)."""
from pathlib import Path

from epub_reader.services.epub_parser import parse_epub
from epub_reader.services.jsonb_extractor import (
    check_zip_safety,
    extract_book_jsonb,
    resolve_zip_path,
)


def test_resolve_zip_path_rejeita_parent():
    assert resolve_zip_path("OEBPS", "../segredo.txt") is None
    assert resolve_zip_path("OEBPS", "ch1.xhtml") == "OEBPS/ch1.xhtml"
    assert resolve_zip_path("", "fig1.png") == "fig1.png"


def test_check_zip_safety(test_epub: Path):
    import zipfile

    with zipfile.ZipFile(test_epub) as zf:
        ok, _ = check_zip_safety(zf)
    assert ok


def test_check_zip_safety_rejeita_zip_slip(tmp_path: Path):
    import zipfile

    bad = tmp_path / "slip.epub"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../evil.txt", "x")
    with zipfile.ZipFile(bad) as zf:
        ok, reason = check_zip_safety(zf)
    assert not ok
    assert "zip-slip" in reason


def test_extract_book_jsonb_estrutura(test_epub: Path):
    parsed = parse_epub(test_epub)
    book = extract_book_jsonb(test_epub, parsed)

    assert book["metadata"]["title"] == "Livro de Teste"
    assert book["metadata"]["creator"] == "Autor de Teste"
    assert len(book["toc"]) == 2
    assert book["toc"][0]["label"] == "Capítulo Um"
    assert len(book["spine"]) == 2

    ch1 = book["spine"][0]
    assert ch1["id"] == "ch1"
    assert ch1["href"] == "OEBPS/ch1.xhtml"
    assert ch1["title"] == "Capítulo Um"
    types = [b["type"] for b in ch1["blocks"]]
    assert types == ["heading", "paragraph", "paragraph", "list", "image"]

    heading = ch1["blocks"][0]
    assert heading["level"] == 1
    assert heading["runs"][0]["text"] == "Capítulo Um"

    para = ch1["blocks"][1]
    assert para["runs"][1] == {"text": "negrito", "style": "bold"}
    assert para["runs"][3] == {"text": "itálico", "style": "italic"}

    # Link interno preserva href; link externo perde o href.
    links = ch1["blocks"][2]
    assert links["runs"][1].get("href") == "#nota"
    assert "href" not in links["runs"][3]

    # Lista
    assert ch1["blocks"][3]["type"] == "list"
    assert ch1["blocks"][3]["ordered"] is False
    assert ch1["blocks"][3]["items"][0][0]["text"] == "item um"

    # Imagem: bloco próprio, href resolvido no ZIP (para /asset?href=).
    img = ch1["blocks"][4]
    assert img["type"] == "image"
    assert img["href"] == "OEBPS/fig1.png"
    assert img["alt"] == "Figura de teste"


def test_extract_sem_html_cru_e_sem_script(test_epub: Path):
    parsed = parse_epub(test_epub)
    book = extract_book_jsonb(test_epub, parsed)
    import json

    dumped = json.dumps(book, ensure_ascii=False)
    assert "<script" not in dumped
    assert "alert" not in dumped
    assert "<strong>" not in dumped  # estilos viram runs, não HTML

    ch2 = book["spine"][1]
    types = [b["type"] for b in ch2["blocks"]]
    assert types == ["heading", "blockquote", "pre", "hr", "paragraph"]
    assert ch2["blocks"][1]["blocks"][0]["runs"][0]["text"] == "Citação importante."
    assert "pré-formatado" in ch2["blocks"][2]["text"]


def test_extract_resources(test_epub: Path):
    parsed = parse_epub(test_epub)
    book = extract_book_jsonb(test_epub, parsed)
    hrefs = {i["href"] for i in book["resources"]["images"]}
    assert hrefs == {"OEBPS/cover.jpg", "OEBPS/fig1.png"}
    fig = next(i for i in book["resources"]["images"] if i["href"] == "OEBPS/fig1.png")
    assert fig["alt"] == ["Figura de teste"]
    assert book["resources"]["fonts"] == []
