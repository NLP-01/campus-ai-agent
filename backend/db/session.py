"""SQLAlchemy engine for the demo SQLite database (DB_SPEC section 4)."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, event

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "campus.db"


def make_engine(db_path: Path = DEFAULT_DB_PATH, *, busy_timeout_s: float = 5) -> Engine:
    """Engine whose connections enforce foreign keys and start writes with BEGIN IMMEDIATE.

    Does not create the file's schema; see backend.db.schema.create_schema.
    """
    engine = create_engine(
        f"sqlite:///{Path(db_path)}",
        connect_args={"check_same_thread": False, "timeout": busy_timeout_s},
    )

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _record):
        dbapi_conn.isolation_level = None  # disable pysqlite's implicit BEGIN
        dbapi_conn.execute("PRAGMA foreign_keys = ON")

    @event.listens_for(engine, "begin")
    def _on_begin(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    return engine
