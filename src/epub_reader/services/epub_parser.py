"""EPUB parser — handles OPF 2.0 and 3.0, NCX and nav, varied rootfile paths."""
from __future__ import annotations

import hashlib
import posixpath
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lxml import etree


@dataclass
class TocEntry:
    label: str
    href: str
    children: list["TocEntry"] = field(default_factory=list)


@dataclass
class SpineItem:
    idref: str
    href: str
    linear: str = "yes"
    media_type: str = "application/xhtml+xml"


@dataclass
class ManifestItem:
    id: str
    href: str
    media_type: str
    properties: str = ""


@dataclass
class ParsedBook:
    title: str | None
    creator: str | None
    language: str | None
    identifier: str | None
    publisher: str | None
    description: str | None
    opf_version: str
    rootfile_path: str
    opf_dir: str
    cover_href: str | None
    manifest: list[ManifestItem]
    spine: list[SpineItem]
    toc: list[TocEntry]


class EpubParseError(Exception):
    pass


def _ln(el) -> str:
    tag = el.tag
    if isinstance(tag, str) and tag.startswith("{"):
        return tag.split("}", 1)[1]
    return tag


def _iter(el, name: str):
    for child in el.iter():
        if _ln(child) == name:
            yield child


def _first(el, name: str):
    return next(_iter(el, name), None)


def _read_container(zf: zipfile.ZipFile) -> str:
    try:
        data = zf.read("META-INF/container.xml")
    except KeyError:
        for name in zf.namelist():
            if name.lower().endswith(".opf"):
                return name
        raise EpubParseError("no container.xml and no .opf found")
    root = etree.fromstring(data)
    for el in _iter(root, "rootfile"):
        full = el.get("full-path")
        if full:
            return full
    raise EpubParseError("container.xml has no rootfile")


def _resolve(base_dir: str, href: str) -> str:
    if not href:
        return href
    base = base_dir.rstrip("/")
    if base:
        return posixpath.normpath(posixpath.join(base, href))
    return posixpath.normpath(href)


def _safe_relpath(href: str) -> str:
    if "\x00" in href:
        raise EpubParseError("NUL in href")
    p = posixpath.normpath(href)
    if p.startswith("/") or p == ".." or p.startswith("../"):
        raise EpubParseError(f"unsafe href: {href!r}")
    return p


def _metadata(opf_root) -> dict[str, Any]:
    md: dict[str, Any] = {}
    md_el = _first(opf_root, "metadata")
    if md_el is None:
        return md
    for child in md_el:
        local = _ln(child)
        text = (child.text or "").strip() or None
        if local == "title" and text:
            md.setdefault("title", text)
        elif local == "creator" and text:
            md.setdefault("creator", text)
        elif local == "language" and text:
            md.setdefault("language", text)
        elif local == "identifier" and text:
            md.setdefault("identifier", text)
        elif local == "publisher" and text:
            md.setdefault("publisher", text)
        elif local == "description" and text:
            md.setdefault("description", text)
        elif local == "meta" and child.get("name") == "cover" and child.get("content"):
            md["cover_id"] = child.get("content")
    return md


def _manifest(opf_root) -> list[ManifestItem]:
    out: list[ManifestItem] = []
    m = _first(opf_root, "manifest")
    if m is None:
        return out
    for it in m:
        if _ln(it) != "item":
            continue
        out.append(ManifestItem(
            id=it.get("id", ""),
            href=it.get("href", ""),
            media_type=it.get("media-type", ""),
            properties=it.get("properties", ""),
        ))
    return out


def _spine(opf_root, manifest: list[ManifestItem], opf_dir: str) -> list[SpineItem]:
    by_id = {m.id: m for m in manifest}
    out: list[SpineItem] = []
    s = _first(opf_root, "spine")
    if s is None:
        return out
    for it in s:
        if _ln(it) != "itemref":
            continue
        idref = it.get("idref", "")
        mi = by_id.get(idref)
        href = _resolve(opf_dir, mi.href) if mi else ""
        out.append(SpineItem(
            idref=idref, href=href,
            linear=it.get("linear", "yes"),
            media_type=mi.media_type if mi else "application/xhtml+xml",
        ))
    return out


def _ncx(zf: zipfile.ZipFile, path: str) -> list[TocEntry]:
    try:
        data = zf.read(path)
    except KeyError:
        return []
    try:
        root = etree.fromstring(data)
    except etree.XMLSyntaxError:
        return []
    navmap = _first(root, "navMap")
    if navmap is None:
        return []
    base_dir = posixpath.dirname(path)

    def walk(node) -> list[TocEntry]:
        out = []
        for np in node:
            if _ln(np) != "navPoint":
                continue
            label_el = _first(np, "text")
            content_el = _first(np, "content")
            label = (label_el.text or "").strip() if label_el is not None else ""
            src = content_el.get("src", "") if content_el is not None else ""
            href = _resolve(base_dir, src) if src else ""
            out.append(TocEntry(label=label, href=href, children=walk(np)))
        return out
    return walk(navmap)


def _nav(zf: zipfile.ZipFile, path: str) -> list[TocEntry]:
    try:
        data = zf.read(path)
    except KeyError:
        return []
    try:
        root = etree.fromstring(data)
    except etree.XMLSyntaxError:
        return []
    base_dir = posixpath.dirname(path)
    nav = None
    for el in _iter(root, "nav"):
        etype = el.get("{http://www.idpf.org/2007/ops}type", el.get("type", ""))
        if "toc" in etype:
            nav = el
            break
    if nav is None:
        nav = next(_iter(root, "nav"), None)
    if nav is None:
        return []

    def walk(ol) -> list[TocEntry]:
        out = []
        for li in ol:
            if _ln(li) != "li":
                continue
            a = _first(li, "a")
            label = (a.text or "").strip() if a is not None else ""
            src = a.get("href", "") if a is not None else ""
            href = _resolve(base_dir, src) if src else ""
            children: list[TocEntry] = []
            nested = _first(li, "ol")
            if nested is not None:
                children = walk(nested)
            out.append(TocEntry(label=label, href=href, children=children))
        return out

    ol = next(_iter(nav, "ol"), None)
    return walk(ol) if ol is not None else []


def parse_epub(path: Path) -> ParsedBook:
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise EpubParseError(f"invalid zip: {e}") from e

    with zf:
        rootfile = _read_container(zf)
        try:
            opf_bytes = zf.read(rootfile)
        except KeyError as e:
            raise EpubParseError(f"opf {rootfile} missing") from e
        try:
            opf = etree.fromstring(opf_bytes)
        except etree.XMLSyntaxError as e:
            raise EpubParseError(f"opf not well-formed: {e}") from e

        opf_dir = posixpath.dirname(rootfile)
        md = _metadata(opf)
        manifest = _manifest(opf)
        spine = _spine(opf, manifest, opf_dir)

        cover_href: str | None = None
        for mi in manifest:
            if "cover-image" in (mi.properties or "").split():
                cover_href = _resolve(opf_dir, mi.href)
                break
        if cover_href is None and md.get("cover_id"):
            for mi in manifest:
                if mi.id == md["cover_id"]:
                    cover_href = _resolve(opf_dir, mi.href)
                    break

        toc: list[TocEntry] = []
        nav_item = next((m for m in manifest if "nav" in (m.properties or "").split()), None)
        if nav_item:
            toc = _nav(zf, _resolve(opf_dir, nav_item.href))
        if not toc:
            ncx_item = next(
                (m for m in manifest if m.media_type == "application/x-dtbncx+xml"), None)
            candidate = _resolve(opf_dir, ncx_item.href) if ncx_item else (
                posixpath.join(opf_dir, "toc.ncx") if opf_dir else "toc.ncx")
            toc = _ncx(zf, candidate)

        return ParsedBook(
            title=md.get("title"),
            creator=md.get("creator"),
            language=md.get("language"),
            identifier=md.get("identifier"),
            publisher=md.get("publisher"),
            description=md.get("description"),
            opf_version=opf.get("version", "2.0"),
            rootfile_path=rootfile,
            opf_dir=opf_dir,
            cover_href=cover_href,
            manifest=manifest,
            spine=spine,
            toc=toc,
        )


def extract_member(epub_path: Path, href: str, max_bytes: int) -> bytes:
    safe = _safe_relpath(href)
    with zipfile.ZipFile(epub_path) as zf:
        info = zf.getinfo(safe)
        if info.file_size > max_bytes:
            raise EpubParseError("asset too large")
        return zf.read(safe)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
