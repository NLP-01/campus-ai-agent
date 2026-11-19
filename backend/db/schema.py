"""Create the 13 demo tables from the DB_SPEC section 4 DDL (B-01)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

TABLE_NAMES = (
    "academic_terms", "students", "courses", "enrollments", "attendance_records",
    "scholarships", "scholarship_applications", "academic_applications",
    "study_rooms", "study_seats", "seat_assignments", "action_drafts",
    "library_operation_days",
)


def create_schema(db_path: Path) -> None:
    """Create all tables and indexes in a new or empty database file.

    Refuses (FileExistsError) when the file already holds user tables, so an
    existing demo database is never overwritten.
    """
    conn = sqlite3.connect(db_path)
    try:
        existing = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()[0]
        if existing:
            raise FileExistsError(f"{db_path} already contains tables; use reset instead")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    finally:
        conn.close()
