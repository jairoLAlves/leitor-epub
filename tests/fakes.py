"""Fakes em memória para os testes de API (tests/test_api.py).

Substituem o PostgreSQL e o Redis, que não existem neste ambiente de
teste. Não fazem parte da aplicação — só dos testes.

* :class:`FakeRedis`: ``get``/``setex``/``exists``/``incr``/``pipeline``
  (o suficiente para o cache de assets/TOC, a revogação de JWT e o rate
  limit de ``services.ratelimit``).
* :class:`FakeSession`: implementa o subconjunto da API do
  ``AsyncSession`` usado pelos routers (``execute`` com ``select``/``delete``,
  ``add``/``flush``/``commit``/``refresh``). O ``execute`` inspeciona a
  entidade do ``select`` e a cláusula ``WHERE`` compilada
  (``tabela.coluna = :parametro``) e filtra dicionários em memória — as
  mesmas consultas que os routers fazem no Postgres real.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import delete as sa_delete  # noqa: F401  (só para type check)

_WHERE_RE = re.compile(r"(\w+)\.(\w+)\s*=\s*:(\w+)")


class FakeResult:
    def __init__(self, rows, rowcount=None):
        self._rows = list(rows)
        self.rowcount = len(self._rows) if rowcount is None else rowcount

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None

    def scalars(self):
        return self

    def all(self):
        return list(self._rows)


class FakePipeline:
    def __init__(self, redis):
        self._redis = redis
        self._ops = []

    def incr(self, key):
        self._ops.append(("incr", key))
        return self

    def expire(self, key, ttl):
        self._ops.append(("expire", key, ttl))
        return self

    async def execute(self):
        out = []
        for op in self._ops:
            if op[0] == "incr":
                out.append(await self._redis.incr(op[1]))
            else:
                out.append(True)
        self._ops.clear()
        return out


class FakeRedis:
    def __init__(self):
        self.store = {}
        self.counters = {}

    async def get(self, key):
        return self.store.get(key)

    async def setex(self, key, ttl, value):
        self.store[key] = value
        return True

    async def exists(self, key):
        return 1 if key in self.store else 0

    async def incr(self, key):
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]

    async def ping(self):
        return True

    def pipeline(self):
        return FakePipeline(self)

    def clear(self):
        self.store.clear()
        self.counters.clear()


def _now():
    return datetime.now(timezone.utc)


class FakeSession:
    """AsyncSession em memória (users/books/user_books/progress/annotations)."""

    def __init__(self):
        self.users = {}
        self.books = {}
        self.user_books = set()  # (user_id, book_id)
        self.progress = {}  # (user_id, book_id) -> ReadingProgress
        self.annotations = {}
        self._added = []

    # -- API de escrita -------------------------------------------------
    def add(self, obj):
        cls = type(obj).__name__
        # Aplica os defaults Python-side das colunas (no Postgres real eles
        # são aplicados no INSERT; aqui não há INSERT). Explícito por
        # atributo: o default de `id` é um lambda que o SQLAlchemy envolve
        # com contexto, então chamar `col.default.arg()` genericamente falha.
        _defaults = {
            "id": lambda: str(uuid4()),
            "role": "reader",
            "is_active": True,
            "spine_index": 0,
            "page_index": 0,
            "scroll_position": 0.0,
        }
        for attr, default in _defaults.items():
            if hasattr(obj, attr) and getattr(obj, attr) is None:
                setattr(obj, attr, default() if callable(default) else default)
        if hasattr(obj, "created_at") and getattr(obj, "created_at") is None:
            obj.created_at = _now()
        if hasattr(obj, "updated_at") and getattr(obj, "updated_at") is None:
            obj.updated_at = _now()
        if cls == "User":
            self.users[obj.id] = obj
        elif cls == "Book":
            self.books[obj.id] = obj
        elif cls == "UserBook":
            self.user_books.add((obj.user_id, obj.book_id))
        elif cls == "ReadingProgress":
            self.progress[(obj.user_id, obj.book_id)] = obj
        elif cls == "Annotation":
            self.annotations[obj.id] = obj
        self._added.append(obj)

    async def flush(self):
        return None

    async def commit(self):
        return None

    async def refresh(self, obj):
        return None

    # -- API de leitura -------------------------------------------------
    def _where_filters(self, stmt):
        """[(coluna, valor)] a partir da WHERE compilada do statement."""
        try:
            params = stmt.compile().params
            where = str(stmt.whereclause) if stmt.whereclause is not None else ""
        except Exception:
            return []
        out = []
        for _table, col, param in _WHERE_RE.findall(where):
            if param in params:
                out.append((col, params[param]))
        return out

    def _matches(self, obj, filters, allowed):
        for col, val in filters:
            if col not in allowed:
                continue
            if getattr(obj, col, None) != val:
                return False
        return True

    async def execute(self, stmt, params=None):
        from epub_reader.models.annotation import Annotation
        from epub_reader.models.book import Book, ReadingProgress, UserBook
        from epub_reader.models.user import User

        # DELETE ... WHERE ... (só usado para anotações)
        if str(type(stmt)).endswith("Delete'>") or "DELETE FROM" in str(stmt).upper()[:40]:
            filters = self._where_filters(stmt)
            doomed = [a for a in self.annotations.values()
                      if self._matches(a, filters, {"id", "user_id", "book_id"})]
            for a in doomed:
                del self.annotations[a.id]
            return FakeResult([], rowcount=len(doomed))

        descs = stmt.column_descriptions
        entity = descs[0]["entity"] if descs else None
        filters = self._where_filters(stmt)
        where_text = str(stmt.whereclause) if stmt.whereclause is not None else ""

        if entity is User:
            rows = [u for u in self.users.values()
                    if self._matches(u, filters, {"id", "email"})]
            return FakeResult(rows)
        if entity is Book:
            rows = [b for b in self.books.values()
                    if self._matches(b, filters, {"id", "file_hash"})]
            if "user_books.user_id" in where_text:
                uid = dict(filters).get("user_id")
                rows = [b for b in rows if (uid, b.id) in self.user_books]
            return FakeResult(rows)
        if entity is UserBook:
            rows = []
            for (uid, bid) in sorted(self.user_books):
                if self._matches(
                        UserBook(user_id=uid, book_id=bid), filters,
                        {"user_id", "book_id"}):
                    rows.append(UserBook(user_id=uid, book_id=bid))
            return FakeResult(rows)
        if entity is ReadingProgress:
            rows = [p for p in self.progress.values()
                    if self._matches(p, filters, {"user_id", "book_id"})]
            return FakeResult(rows)
        if entity is Annotation:
            rows = [a for a in self.annotations.values()
                    if self._matches(a, filters, {"id", "user_id", "book_id"})]
            return FakeResult(rows)
        return FakeResult([])

    def clear(self):
        self.users.clear()
        self.books.clear()
        self.user_books.clear()
        self.progress.clear()
        self.annotations.clear()
        self._added.clear()
