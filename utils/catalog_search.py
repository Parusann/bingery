"""Unicode-aware title keys for the SQLite catalog and PostgreSQL fallback."""

import re
import sqlite3
import string
import unicodedata
from sqlalchemy import String, event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import GenericFunction


_ASCII_FOLD = bytes.maketrans(string.ascii_uppercase.encode(), string.ascii_lowercase.encode())
_ASCII_SEPARATORS = bytes(i for i in range(128) if not chr(i).isalnum())
_UNICODE_SEPARATORS = re.compile(r"[\W_]+")


def title_key(value):
    if not value:
        return ""
    if value.isascii():
        return value.encode("ascii").translate(_ASCII_FOLD, _ASCII_SEPARATORS).decode("ascii")
    return _UNICODE_SEPARATORS.sub("", unicodedata.normalize("NFKC", value).casefold())


def paginate_catalog(query, page, per_page):
    """Paginate a query with one row per title and count only when the total is unknown."""
    result = query.paginate(page=page, per_page=per_page, error_out=False, count=False)
    if len(result.items) < result.per_page and (result.items or result.page == 1):
        result.total = (result.page - 1) * result.per_page + len(result.items)
    else:
        result.total = query.order_by(None).count()
    return result


@event.listens_for(Engine, "connect")
def install_title_key(connection, _):
    if isinstance(connection, sqlite3.Connection):
        connection.create_function(
            "catalog_title_key", 1, title_key, deterministic=True
        )


class catalog_title_key(GenericFunction):
    type = String()
    inherit_cache = True


@compiles(catalog_title_key, "postgresql")
def postgres_key(element, compiler, **kwargs):
    field = compiler.process(next(iter(element.clauses)), **kwargs)
    return f"regexp_replace(lower({field}), '[^[:alnum:]]+', '', 'g')"
