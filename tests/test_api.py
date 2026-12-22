"""Testes de integração da API (TestClient + fakes em memória).

Cobre o fluxo completo sem Postgres/Redis reais: registro/login/logout,
upload (válido, duplicado e rejeitando não-EPUB), leitura de capítulos do
JSONB, progresso, anotações, acesso cruzado entre usuários, rejeição de
path traversal em assets e validação de magic bytes no endpoint de asset.

Os fakes vivem em `tests/fakes.py`; o `BOOKS_DIR` dos testes é um diretório
temporário fixado em `tests/conftest.py` (os EPUBs enviados vão para lá).
"""
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from epub_reader.db import get_db
from epub_reader.main import app
from epub_reader.redis_client import get_redis
from fakes import FakeRedis, FakeSession


@pytest.fixture()
def fakes():
    session, redis = FakeSession(), FakeRedis()
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_redis] = lambda: redis
    yield session, redis
    app.dependency_overrides.clear()
    session.clear()
    redis.clear()


@pytest.fixture()
def client(fakes):
    with TestClient(app) as c:
        yield c


def _register(client, email, password="senha-secreta-123"):
    r = client.post("/api/auth/register",
                    json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return r.json()


def _login(client, email, password="senha-secreta-123"):
    r = client.post("/api/auth/login",
                    json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def _make_admin(fakes, email):
    for u in fakes[0].users.values():
        if u.email == email:
            u.role = "admin"
            return


def _upload(client, headers, epub_path):
    with open(epub_path, "rb") as f:
        return client.post("/api/books", headers=headers,
                           files={"file": ("livro.epub", f, "application/epub+zip")})


def _admin_client(client, fakes, email="admin@exemplo.com"):
    _register(client, email)
    _make_admin(fakes, email)
    return _login(client, email)


def _variant_epub(test_epub: Path, tmp_path: Path, member: str,
                  data: bytes) -> Path:
    """Copia o EPUB sintético trocando os bytes de um membro (ex.: imagem)."""
    out = tmp_path / "variante.epub"
    with zipfile.ZipFile(test_epub) as zin, zipfile.ZipFile(out, "w") as zout:
        for item in zin.infolist():
            zout.writestr(item, data if item.filename == member else zin.read(item.filename))
    return out


# ---------------------------------------------------------------- auth ---
def test_register_login_me_logout(client):
    _register(client, "ana@exemplo.com")
    headers = _login(client, "ana@exemplo.com")
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "ana@exemplo.com"
    assert me.json()["role"] == "reader"
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    # Token revogado: não serve mais.
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_register_duplicado_e_login_errado(client):
    _register(client, "bia@exemplo.com")
    assert client.post("/api/auth/register",
                       json={"email": "bia@exemplo.com",
                             "password": "senha-secreta-123"}).status_code == 409
    assert client.post("/api/auth/login",
                       json={"email": "bia@exemplo.com",
                             "password": "senha-errada-123"}).status_code == 401
    assert client.get("/api/auth/me").status_code == 401  # sem token


# --------------------------------------------------------------- upload ---
def test_upload_rejeita_nao_epub(client, fakes):
    headers = _admin_client(client, fakes)
    r = client.post("/api/books", headers=headers,
                    files={"file": ("livro.txt", b"nao e epub", "text/plain")})
    assert r.status_code == 400


def test_upload_so_admin(client, fakes):
    _register(client, "leitor@exemplo.com")
    headers = _login(client, "leitor@exemplo.com")
    r = client.post("/api/books", headers=headers,
                    files={"file": ("livro.epub", b"PK", "application/epub+zip")})
    assert r.status_code == 403


def test_upload_leitura_jsonb(client, fakes, test_epub):
    headers = _admin_client(client, fakes)
    r = _upload(client, headers, test_epub)
    assert r.status_code == 201, r.text
    book = r.json()
    assert book["has_content"] is True
    assert book["spine_count"] == 2
    assert book["title"] == "Livro de Teste"
    book_id = book["id"]

    assert len(client.get("/api/books", headers=headers).json()) == 1

    detail = client.get(f"/api/books/{book_id}", headers=headers)
    assert detail.status_code == 200
    assert [t["label"] for t in detail.json()["toc"]] == [
        "Capítulo Um", "Capítulo Dois"]

    chapters = client.get(f"/api/books/{book_id}/chapters", headers=headers)
    assert chapters.status_code == 200
    assert [c["title"] for c in chapters.json()["chapters"]] == [
        "Capítulo Um", "Capítulo Dois"]

    ch1 = client.get(f"/api/books/{book_id}/chapter/0", headers=headers)
    assert ch1.status_code == 200
    assert [b["type"] for b in ch1.json()["blocks"]] == [
        "heading", "paragraph", "paragraph", "list", "image"]
    assert client.get(f"/api/books/{book_id}/chapter/99",
                      headers=headers).status_code == 404

    # Upload duplicado: mesmo hash, devolve o livro existente.
    r2 = _upload(client, headers, test_epub)
    assert r2.status_code == 201
    assert r2.json()["id"] == book_id


def test_upload_zip_slip_rejeitado(client, fakes, test_epub, tmp_path):
    """EPUB com entrada '../evil.txt' é recusado na extração (422)."""
    headers = _admin_client(client, fakes)
    slip = tmp_path / "slip.epub"
    with zipfile.ZipFile(test_epub) as zin, zipfile.ZipFile(slip, "w") as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("../evil.txt", "x")
    r = _upload(client, headers, slip)
    assert r.status_code == 422, r.text


def test_livro_de_outro_usuario_da_404(client, fakes, test_epub):
    headers = _admin_client(client, fakes, "dono@exemplo.com")
    book_id = _upload(client, headers, test_epub).json()["id"]
    _register(client, "outro@exemplo.com")
    other = _login(client, "outro@exemplo.com")
    assert client.get(f"/api/books/{book_id}", headers=other).status_code == 404
    assert client.get(f"/api/books/{book_id}/chapter/0",
                      headers=other).status_code == 404


# ------------------------------------------------------------- progresso ---
def test_progresso_put_get(client, fakes, test_epub):
    headers = _admin_client(client, fakes)
    book_id = _upload(client, headers, test_epub).json()["id"]

    empty = client.get(f"/api/books/{book_id}/progress", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["spine_index"] == 0

    put = client.put(f"/api/books/{book_id}/progress", headers=headers,
                     json={"spine_index": 1, "page_index": 2,
                           "scroll_position": 0.5})
    assert put.status_code == 200, put.text
    assert put.json()["spine_index"] == 1
    assert put.json()["page_index"] == 2
    assert put.json()["scroll_position"] == 0.5

    got = client.get(f"/api/books/{book_id}/progress", headers=headers)
    assert got.json()["spine_index"] == 1

    # Fora do spine (só 2 capítulos): 400.
    bad = client.put(f"/api/books/{book_id}/progress", headers=headers,
                     json={"spine_index": 99})
    assert bad.status_code == 400


# ------------------------------------------------------------ anotações ---
def test_anotacoes_crud(client, fakes, test_epub):
    headers = _admin_client(client, fakes)
    book_id = _upload(client, headers, test_epub).json()["id"]

    created = client.post(f"/api/books/{book_id}/annotations", headers=headers,
                          json={"spine_index": 0,
                                "text_excerpt": "Primeiro parágrafo",
                                "note": "reler depois", "color": "yellow"})
    assert created.status_code == 201, created.text
    ann_id = created.json()["id"]

    listed = client.get(f"/api/books/{book_id}/annotations", headers=headers)
    assert [a["id"] for a in listed.json()] == [ann_id]
    assert listed.json()[0]["note"] == "reler depois"

    assert client.delete(f"/api/annotations/{ann_id}",
                         headers=headers).status_code == 204
    assert client.get(f"/api/books/{book_id}/annotations",
                      headers=headers).json() == []


# ---------------------------------------------------------------- assets ---
def test_asset_traversal_rejeitado(client, fakes, test_epub):
    headers = _admin_client(client, fakes)
    book_id = _upload(client, headers, test_epub).json()["id"]
    for href in ("../etc/passwd", "/etc/passwd", "..%2F..%2Fsegredo"):
        r = client.get(f"/api/books/{book_id}/asset",
                       params={"href": href}, headers=headers)
        assert r.status_code == 404, (href, r.status_code)


def test_asset_imagem_valida_e_capa(client, fakes, test_epub):
    headers = _admin_client(client, fakes)
    book_id = _upload(client, headers, test_epub).json()["id"]

    img = client.get(f"/api/books/{book_id}/asset",
                     params={"href": "OEBPS/fig1.png"}, headers=headers)
    assert img.status_code == 200
    assert img.headers["content-type"] == "image/png"
    assert img.content[:8] == b"\x89PNG\r\n\x1a\n"

    cover = client.get(f"/api/books/{book_id}/cover", headers=headers)
    assert cover.status_code == 200
    assert cover.headers["content-type"] == "image/jpeg"


def test_asset_magic_bytes_falsos_da_415(client, fakes, test_epub, tmp_path):
    """PNG de mentira: texto com o nome fig1.png -> 415, nunca vai ao Redis."""
    headers = _admin_client(client, fakes)
    fake = _variant_epub(test_epub, tmp_path, "OEBPS/fig1.png",
                         b"isto nao e uma imagem, so tem extensao .png")
    book_id = _upload(client, headers, fake).json()["id"]
    r = client.get(f"/api/books/{book_id}/asset",
                   params={"href": "OEBPS/fig1.png"}, headers=headers)
    assert r.status_code == 415, r.text
    # E nada foi cacheado com esses bytes.
    assert not [k for k in fakes[1].store if str(k).startswith("asset:")]
