"""US1: per-connection pragmas and BEGIN IMMEDIATE write serialization (B-01)."""
import sqlite3
from contextlib import closing

import pytest
from sqlalchemy import exc, text

from backend.db import schema, session


def _pragma(engine, name):
    try:
        with engine.connect() as c:
            return c.exec_driver_sql(f"PRAGMA {name}").scalar()
    finally:
        engine.dispose()


def test_foreign_keys_on_every_connection(db_path):
    # Every transaction takes the write lock (BEGIN IMMEDIATE), so connections are
    # used one after another; dispose() forces the second to be a new DBAPI connection.
    engine = session.make_engine(db_path)
    for _ in range(2):
        with engine.connect() as c:
            assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        engine.dispose()


def test_busy_timeout(db_path):
    assert _pragma(session.make_engine(db_path), "busy_timeout") == 5000
    assert _pragma(session.make_engine(db_path, busy_timeout_s=0.2), "busy_timeout") == 200


def test_begin_immediate_serializes_writers(db_path):
    schema.create_schema(db_path)
    x = session.make_engine(db_path)
    y = session.make_engine(db_path, busy_timeout_s=0.2)
    with x.begin() as cx:
        cx.execute(text("SELECT 1"))  # no write statement: lock must already be held
        with pytest.raises(exc.OperationalError, match="locked"):
            with y.begin():
                pass
    with y.begin() as cy:
        cy.execute(text("SELECT 1"))
    x.dispose()
    y.dispose()


def test_make_engine_creates_no_tables(db_path):
    engine = session.make_engine(db_path)
    with engine.connect() as c:
        c.exec_driver_sql("SELECT 1")
    engine.dispose()
    with closing(sqlite3.connect(db_path)) as c:
        assert c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0] == 0


def test_default_path_is_repo_root_campus_db():
    assert session.DEFAULT_DB_PATH.name == "campus.db"
    assert (session.DEFAULT_DB_PATH.parent / "docs" / "DB_SPEC.md").exists()
