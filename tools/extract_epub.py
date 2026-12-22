#!/usr/bin/env python3
"""Extração offline de EPUB -> JSON (estrutura JSONB).

CLI fino sobre ``epub_reader.services.jsonb_extractor`` — herdado de
``books_generation/epub_to_jsonb.py``.

Uso:
    python tools/extract_epub.py livro.epub -o livro.json
    python tools/extract_epub.py livro.epub            # imprime no stdout

A saída é o mesmo dict gravado em ``Book.content`` (JSONB): metadata, toc,
spine com blocos estruturados e resources (imagens/fontes referenciadas por
href dentro do ZIP — os bytes continuam no EPUB / Redis, nunca no JSON).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from epub_reader.services.epub_parser import EpubParseError, parse_epub  # noqa: E402
from epub_reader.services.jsonb_extractor import extract_book_jsonb  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extrai EPUB para JSON (JSONB).")
    ap.add_argument("epub", type=Path, help="caminho do arquivo .epub")
    ap.add_argument("-o", "--output", type=Path, default=None,
                    help="arquivo .json de saída (padrão: stdout)")
    args = ap.parse_args(argv)

    try:
        parsed = parse_epub(args.epub)
        book = extract_book_jsonb(args.epub, parsed)
    except EpubParseError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print(f"erro: arquivo não encontrado: {args.epub}", file=sys.stderr)
        return 1

    text = json.dumps(book, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
        n_blocks = sum(len(s["blocks"]) for s in book["spine"])
        print(f"ok: {len(book['spine'])} capítulos, {n_blocks} blocos, "
              f"{len(book['resources']['images'])} imagens, "
              f"{len(book['resources']['fonts'])} fontes -> {args.output}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
