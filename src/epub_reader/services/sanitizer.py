"""HTML sanitization + asset/link rewriting."""
import posixpath
import re
from urllib.parse import quote

import bleach
from bleach.css_sanitizer import CSSSanitizer


ALLOWED_TAGS = {
    "a", "abbr", "b", "blockquote", "br", "caption", "cite", "code", "col",
    "colgroup", "dd", "div", "dl", "dt", "em", "figcaption", "figure",
    "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i", "img", "li", "mark",
    "ol", "p", "pre", "q", "s", "small", "span", "strong", "sub", "sup",
    "table", "tbody", "td", "tfoot", "th", "thead", "tr", "u", "ul",
    "section", "article", "header", "footer", "aside", "nav",
}
ALLOWED_ATTRS = {
    "*": ["id", "class", "style", "title", "lang", "dir"],
    "a": ["href"],
    "img": ["src", "alt", "width", "height"],
}
ALLOWED_PROTOCOLS = ["http", "https", "mailto"]

ALLOWED_CSS_PROPS = {
    "text-align", "font-weight", "font-style", "font-size", "font-family",
    "color", "background-color", "text-decoration", "text-indent",
    "margin", "margin-top", "margin-bottom", "margin-left", "margin-right",
    "padding", "padding-top", "padding-bottom", "padding-left", "padding-right",
    "line-height", "letter-spacing", "word-spacing", "vertical-align",
    "border", "border-collapse", "border-spacing", "width", "height",
    "max-width", "max-height", "float", "clear", "display",
}

CSP_META = (
    '<meta http-equiv="Content-Security-Policy" '
    'content="default-src \'none\'; img-src \'self\'; '
    'style-src \'self\' \'unsafe-inline\'; font-src \'self\'; '
    'script-src \'none\';">'
)


def _rewrite_assets(html: str, book_id: str, chapter_href: str) -> str:
    base = posixpath.dirname(chapter_href)

    def repl(m: re.Match) -> str:
        src = m.group(1)
        if src.startswith(("data:", "http://", "https://", "//", "#")):
            return m.group(0)
        resolved = posixpath.normpath(posixpath.join(base, src)) if base else src
        return f'src="/api/books/{book_id}/asset?href={quote(resolved, safe="")}"'

    return re.sub(r'src="([^"]+)"', repl, html)


def _inject_csp(html: str) -> str:
    if "<head>" in html:
        return html.replace("<head>", f"<head>{CSP_META}", 1)
    if "<html" in html:
        return html.replace("<html", f"<html><head>{CSP_META}</head>", 1)
    return f"<!DOCTYPE html><html><head>{CSP_META}</head><body>{html}</body></html>"


def sanitize_chapter(raw_html: bytes, *, book_id: str, chapter_href: str) -> str:
    text = raw_html.decode("utf-8", errors="replace")
    text = _rewrite_assets(text, book_id, chapter_href)
    # css_sanitizer com a allowlist ALLOWED_CSS_PROPS: sem ele, o bleach 6
    # descarta o atributo style por inteiro (ou, em versões antigas, o
    # deixava passar sem filtrar). Propriedades fora da lista — ex.:
    # position, background-image: url(...) — são removidas.
    cleaned = bleach.clean(
        text,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRS,
        protocols=ALLOWED_PROTOCOLS,
        css_sanitizer=CSSSanitizer(allowed_css_properties=ALLOWED_CSS_PROPS),
        strip=True,
        strip_comments=True,
    )
    return _inject_csp(cleaned)
