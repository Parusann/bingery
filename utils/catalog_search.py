"""Unicode-aware title keys for the SQLite catalog and PostgreSQL fallback."""

import sqlite3
import unicodedata
from sqlalchemy import String, event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import GenericFunction


def title_key(value):
    return "".join(
        c for c in unicodedata.normalize("NFKC", value or "").casefold() if c.isalnum()
    )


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
