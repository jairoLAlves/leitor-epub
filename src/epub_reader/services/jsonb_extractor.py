"""Extrator EPUB -> JSONB (blocos estruturados, XSS-safe).

Porte de ``books_generation/epub_to_jsonb.py`` para a stack deste projeto:
usa o :class:`ParsedBook` de ``services.epub_parser`` (OPF 2.0/3.0, nav/NCX)
em vez do ``epub_analysis.json``, e devolve um dict pronto para gravar em
``Book.content`` (coluna JSONB do PostgreSQL).

Formato devolvido::

    {
      "metadata": {"title": ..., "creator": ..., "language": ...,
                   "identifier": ..., "publisher": ..., "description": ...},
      "toc": [{"label": ..., "href": ..., "children": [...]}],
      "spine": [{"id": ..., "href": ..., "title": ...,
                 "blocks": [{"type": "paragraph",
                             "runs": [{"text": "...", "style": "bold"}]},
                            {"type": "heading", "level": 1, "runs": [...]},
                            {"type": "list", "ordered": False,
                             "items": [[{"text": ...}], ...]},
                            {"type": "blockquote", "blocks": [...]},
                            {"type": "pre", "text": "..."},
                            {"type": "image", "href": "<caminho no ZIP>",
                             "alt": "...", "title": "..."},
                            {"type": "hr"}]}],
      "resources": {"images": [{"href": ..., "alt": [...]}],
                    "fonts": [{"href": ..., "family": ..., "name": ...}]},
    }

Regras de segurança (herdadas do extrator original):

* Zip-slip: qualquer caminho com ``..`` é rejeitado (``resolve_zip_path``).
* Zip-bomb: limite de entradas (10k) e de tamanho descompactado (500 MB).
* XSS: NUNCA emite HTML cru. Blocos estruturados; o frontend usa
  ``textContent`` / ``createElement`` — nunca ``innerHTML`` com o conteúdo.
* ``<script>``, ``<style>``, ``<iframe>``, ``<object>``, ``<embed>`` e
  atributos perigosos são descartados na extração.
* Links externos perdem o ``href`` (só o texto fica); âncoras internas
  (``#id``) são preservadas.
* Blocos de imagem referenciam o ``href`` resolvido dentro do ZIP; o
  frontend pede os bytes em ``GET /api/books/{id}/asset?href=...``, que
  serve via Redis CDN com auth. Imagens/fontes NÃO vão para o JSONB.
"""
from __future__ import annotations

import hashlib
import os
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup, NavigableString, Tag

from .epub_parser import EpubParseError, ParsedBook

try:
    import lxml  # noqa: F401

    HTML_PARSER = "lxml"
except ImportError:  # pragma: no cover - fallback sem lxml
    HTML_PARSER = "html.parser"

MAX_ENTRIES = 10_000
MAX_UNCOMPRESSED = 500 * 1024 * 1024  # 500 MB
MAX_EPUB_SIZE = 100 * 1024 * 1024  # 100 MB

IMAGE_MEDIA = {
    "image/jpeg", "image/jpg", "image/png", "image/gif", "image/svg+xml",
    "image/webp", "image/bmp", "image/tiff",
}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".bmp", ".tiff"}
FONT_MEDIA = {
    "application/vnd.ms-opentype", "application/font-woff",
    "application/font-woff2", "application/x-font-ttf",
    "application/x-font-otf", "application/x-font-truetype",
    "font/otf", "font/ttf", "font/woff", "font/woff2",
    "font/truetype", "font/opentype",
}
FONT_EXTS = {".ttf", ".otf", ".woff", ".woff2", ".eot"}
XHTML_MEDIA = {"application/xhtml+xml", "text/html"}

FONT_STYLE_TOKENS = re.compile(
    r"(thin|hairline|extralight|ultralight|light|regular|normal|book|medium|"
    r"semibold|demibold|extrabold|ultrabold|bold|black|heavy|"
    r"italic|oblique|condensed|narrow|expanded|extended|wide)",
    re.IGNORECASE,
)

BLOCK_SKIP = {
    "script", "style", "iframe", "object", "embed", "noscript",
    "template", "link", "meta", "base",
}
HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
INLINE_STYLE = {
    "strong": "bold", "b": "bold", "em": "italic", "i": "italic",
    "code": "code", "u": "underline", "s": "strike", "del": "strike",
}


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def sanitize_basename(href: str) -> str:
    name = unquote(href.replace("\\", "/")).rsplit("/", 1)[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip()
    return name or "unnamed"


def resolve_zip_path(opf_dir: str, href: str) -> str | None:
    """Resolve href relativo ao OPF e devolve caminho limpo.

    Rejeita ``..`` (zip-slip). Devolve None para href vazio/inválido.
    """
    if not href:
        return None
    href = unquote(href).split("#", 1)[0].split("?", 1)[0].replace("\\", "/")
    opf_dir = (opf_dir or "").rstrip("/")
    full = f"{opf_dir}/{href}" if opf_dir else href
    parts = []
    for p in full.split("/"):
        if p in ("", "."):
            continue
        if p == "..":
            return None
        parts.append(p)
    return "/".join(parts) or None


def check_zip_safety(zf: zipfile.ZipFile) -> tuple[bool, str]:
    """Rejeita Zip Slip e Zip Bomb."""
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        return False, f"zip bomb? {len(infos)} entradas"
    total = 0
    for i in infos:
        if ".." in i.filename.replace("\\", "/").split("/"):
            return False, f"zip-slip detectado: {i.filename}"
        total += i.file_size
        if total > MAX_UNCOMPRESSED:
            return False, f"zip bomb? descompactado > {MAX_UNCOMPRESSED}"
    return True, ""


def strip_html(text) -> str:
    """Remove tags HTML de metadados (descrição etc.)."""
    if not text:
        return ""
    if not isinstance(text, str):
        text = str(text)
    try:
        soup = BeautifulSoup(text, HTML_PARSER)
        return soup.get_text(separator=" ", strip=True)
    except Exception:
        return re.sub(r"<[^>]+>", "", text)


def normalize_font_family(stem: str) -> str:
    s = FONT_STYLE_TOKENS.sub("", stem)
    s = re.sub(r"[^A-Za-z0-9]", "", s)
    if not s:
        s = re.sub(r"[^A-Za-z0-9]", "", stem)
    return s.lower() or "unnamed"


# ---------------------------------------------------------------------------
# Extrator de blocos (HTML -> JSON estruturado, XSS-safe)
# ---------------------------------------------------------------------------
def _img_href(tag: Tag) -> str | None:
    for attr in ("src", "xlink:href", "href",
                 "{http://www.w3.org/1999/xlink}href"):
        v = tag.get(attr)
        if v:
            return v
    return None


def _extract_runs(tag: Tag, base: str, image_hrefs: set[str]) -> list[dict]:
    runs: list[dict] = []

    def walk(node, styles: list[str]):
        if isinstance(node, NavigableString):
            text = str(node)
            if text:
                run = {"text": text}
                if styles:
                    run["style"] = ",".join(dict.fromkeys(styles))
                runs.append(run)
            return
        if not isinstance(node, Tag):
            return
        name = (node.name or "").lower()
        if name in BLOCK_SKIP:
            return
        if name == "br":
            runs.append({"text": "\n"})
            return
        if name in ("img", "image"):
            alt = (node.get("alt") or node.get("title") or "").strip()
            if alt:
                runs.append({"text": f"[imagem: {alt}]"})
            return
        if name == "a":
            href = (node.get("href") or "").strip()
            inner: list[dict] = []
            saved = runs[:]
            runs.clear()
            for c in node.children:
                walk(c, styles)
            inner, runs[:] = runs[:], saved
            text = "".join(r["text"] for r in inner)
            if not text:
                return
            run = {"text": text}
            if styles:
                run["style"] = ",".join(dict.fromkeys(styles))
            if href.startswith("#"):
                run["href"] = href  # âncora interna: ok
            runs.append(run)
            return
        if name in INLINE_STYLE:
            for c in node.children:
                walk(c, styles + [INLINE_STYLE[name]])
            return
        for c in node.children:
            walk(c, styles)

    for child in tag.children:
        walk(child, [])
    return [r for r in runs if r.get("text")]


def _extract_blocks(container: Tag, base: str,
                    image_hrefs: set[str]) -> list[dict]:
    blocks: list[dict] = []
    for child in container.children:
        if isinstance(child, NavigableString):
            t = str(child).strip()
            if t:
                blocks.append({"type": "paragraph", "runs": [{"text": t}]})
            continue
        if not isinstance(child, Tag):
            continue
        name = (child.name or "").lower()
        if name in BLOCK_SKIP:
            continue
        if name in HEADING_TAGS:
            runs = _extract_runs(child, base, image_hrefs)
            if runs:
                blocks.append({"type": "heading", "level": HEADING_TAGS[name],
                               "runs": runs})
            continue
        if name == "p":
            # <p><img .../></p> é o padrão mais comum em EPUBs: emite bloco
            # de imagem em vez de um parágrafo com "[imagem: alt]".
            kids = [c for c in child.children
                    if not (isinstance(c, NavigableString) and not str(c).strip())]
            if len(kids) == 1 and isinstance(kids[0], Tag) and \
                    (kids[0].name or "").lower() in ("img", "image"):
                src = _img_href(kids[0])
                zp = resolve_zip_path(base, src) if src else None
                if zp and zp in image_hrefs:
                    blocks.append({
                        "type": "image",
                        "href": zp,
                        "alt": (kids[0].get("alt") or "").strip(),
                        "title": (kids[0].get("title") or "").strip(),
                    })
                    continue
            runs = _extract_runs(child, base, image_hrefs)
            if runs:
                blocks.append({"type": "paragraph", "runs": runs})
            continue
        if name in ("img", "image"):
            src = _img_href(child)
            if not src:
                continue
            zp = resolve_zip_path(base, src)
            if zp and zp in image_hrefs:
                blocks.append({
                    "type": "image",
                    "href": zp,  # caminho resolvido no ZIP -> /asset?href=
                    "alt": (child.get("alt") or "").strip(),
                    "title": (child.get("title") or "").strip(),
                })
            continue
        if name in ("ul", "ol"):
            items = []
            for li in child.find_all("li", recursive=False):
                items.append(_extract_runs(li, base, image_hrefs))
            if items:
                blocks.append({"type": "list", "ordered": name == "ol",
                               "items": items})
            continue
        if name == "blockquote":
            inner = _extract_blocks(child, base, image_hrefs)
            if inner:
                blocks.append({"type": "blockquote", "blocks": inner})
            continue
        if name == "pre":
            text = child.get_text()
            if text.strip():
                blocks.append({"type": "pre", "text": text})
            continue
        if name == "hr":
            blocks.append({"type": "hr"})
            continue
        # container genérico (div, section, article, span...) -> recursa
        blocks.extend(_extract_blocks(child, base, image_hrefs))
    return blocks


def extract_body_blocks(soup: BeautifulSoup, base: str,
                        image_hrefs: set[str]) -> list[dict]:
    body = soup.find("body")
    if not body:
        return []
    return _extract_blocks(body, base, image_hrefs)


# ---------------------------------------------------------------------------
# Extração completa de um livro
# ---------------------------------------------------------------------------
def _toc_to_dict(entries) -> list[dict]:
    return [{"label": e.label, "href": e.href,
             "children": _toc_to_dict(e.children)} for e in entries]


def extract_book_jsonb(epub_path: Path, parsed: ParsedBook) -> dict:
    """Extrai o conteúdo estruturado de um EPUB já parseado.

    ``parsed`` vem de ``services.epub_parser.parse_epub``. O EPUB é aberto
    novamente aqui apenas para ler os XHTMLs do spine e listar imagens/fontes
    do manifest — nenhuma decisão de estrutura é refeita (OPF/TOC/spine são
    os do parser).
    """
    epub_path = Path(epub_path)
    if epub_path.stat().st_size > MAX_EPUB_SIZE:
        raise EpubParseError(f"epub maior que {MAX_EPUB_SIZE} bytes")

    with zipfile.ZipFile(epub_path) as zf:
        ok, reason = check_zip_safety(zf)
        if not ok:
            raise EpubParseError(f"epub rejeitado: {reason}")

        opf_dir = parsed.opf_dir or ""
        manifest = parsed.manifest

        # --- 1) imagens e fontes do manifest (só referência; bytes via Redis)
        image_hrefs: set[str] = set()
        images: list[dict] = []
        fonts: list[dict] = []
        for it in manifest:
            if not it.href:
                continue
            mt = (it.media_type or "").lower()
            ext = os.path.splitext(it.href)[1].lower()
            zp = resolve_zip_path(opf_dir, it.href)
            if not zp:
                continue
            if mt in IMAGE_MEDIA or ext in IMAGE_EXTS:
                image_hrefs.add(zp)
                images.append({"href": zp,
                               "name": sanitize_basename(it.href),
                               "alt": []})
            elif mt in FONT_MEDIA or ext in FONT_EXTS:
                fonts.append({
                    "href": zp,
                    "name": sanitize_basename(it.href),
                    "family": normalize_font_family(
                        os.path.splitext(sanitize_basename(it.href))[0]),
                })

        # --- 2) blocos por item do spine + alt das imagens
        blocks_by_href: dict[str, list] = {}
        alt_by_href: dict[str, list[str]] = {}
        for item in parsed.spine:
            try:
                raw = zf.read(item.href)
            except KeyError:
                blocks_by_href[item.href] = []
                continue
            try:
                soup = BeautifulSoup(raw, HTML_PARSER)
            except Exception:
                blocks_by_href[item.href] = []
                continue
            base = item.href.rsplit("/", 1)[0] if "/" in item.href else ""
            for tag in soup.find_all(["img", "image"]):
                src = _img_href(tag)
                alt = (tag.get("alt") or tag.get("title") or "").strip()
                if not src or not alt:
                    continue
                full = resolve_zip_path(base, src)
                if full and full in image_hrefs:
                    alt_by_href.setdefault(full, []).append(alt)
            blocks_by_href[item.href] = extract_body_blocks(
                soup, base, image_hrefs)
        for img in images:
            img["alt"] = list(dict.fromkeys(alt_by_href.get(img["href"], [])))

        # --- 3) títulos do spine a partir do TOC (primeiro heading do
        # capítulo como fallback quando o TOC não cobre o item)
        toc = _toc_to_dict(parsed.toc)
        href_no_anchor = lambda h: (h or "").split("#", 1)[0]  # noqa: E731
        spine_entries: list[dict] = []
        for item in parsed.spine:
            title = ""
            for entry in parsed.toc:
                if href_no_anchor(entry.href) == href_no_anchor(item.href):
                    title = entry.label
                    break
            blocks = blocks_by_href.get(item.href, [])
            if not title:
                for b in blocks:
                    if b.get("type") == "heading" and b.get("runs"):
                        title = "".join(r["text"] for r in b["runs"]).strip()
                        break
            spine_entries.append({
                "id": item.idref,
                "href": item.href,
                "title": title,
                "blocks": blocks,
            })

        metadata = {
            "title": strip_html(parsed.title or ""),
            "creator": strip_html(parsed.creator or ""),
            "language": strip_html(parsed.language or ""),
            "identifier": strip_html(parsed.identifier or ""),
            "publisher": strip_html(parsed.publisher or ""),
            "description": strip_html(parsed.description or ""),
        }
        return {
            "metadata": metadata,
            "toc": toc,
            "spine": spine_entries,
            "resources": {"images": images, "fonts": fonts},
        }


def book_sha256(epub_path: Path) -> str:
    h = hashlib.sha256()
    with Path(epub_path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
