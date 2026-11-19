"""Load the fixed demo seed into a freshly created schema, with seed validation (B-02)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from backend.db import seed_data
from backend.db.schema import create_schema
from backend.db.session import DEFAULT_DB_PATH

ROOT = Path(__file__).resolve().parents[2]
RULES_PATH = ROOT / "policies" / "rules" / "scholarship.json"


class SeedValidationError(Exception):
    """Seed data disagrees with the rule JSON or leaves an on-leave student without an applied leave."""

    def __init__(self, message: str, *, missing_rule_ids=(), extra_rule_ids=(),
                 students_without_leave_record=()):
        self.missing_rule_ids = set(missing_rule_ids)  # in rule JSON, not seeded
        self.extra_rule_ids = set(extra_rule_ids)      # seeded, not in rule JSON
        self.students_without_leave_record = list(students_without_leave_record)
        details = []
        if self.missing_rule_ids:
            details.append(f"규칙 JSON에만 있는 rule_id: {sorted(self.missing_rule_ids)}")
        if self.extra_rule_ids:
            details.append(f"시드에만 있는 rule_id: {sorted(self.extra_rule_ids)}")
        if self.students_without_leave_record:
            details.append(f"반영된 휴학 신청이 부족한 휴학생 student_id: {self.students_without_leave_record}")
        super().__init__("; ".join([message, *details]))


def validate_rule_ids(rules_path: Path = RULES_PATH) -> None:
    """Compare scholarship rule_ids in the rule JSON with the seeded scholarships. Touches no DB."""
    try:
        rules = json.loads(Path(rules_path).read_text(encoding="utf-8"))
        rule_ids = {rule["rule_id"] for rule in rules["scholarships"]}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SeedValidationError(f"장학금 규칙 JSON을 읽을 수 없습니다 ({rules_path}): {error}") from error
    seeded = {row[-1] for row in seed_data.SCHOLARSHIPS}
    if rule_ids != seeded:
        raise SeedValidationError("장학금 rule_id 집합이 규칙 JSON과 다릅니다",
                                  missing_rule_ids=rule_ids - seeded, extra_rule_ids=seeded - rule_ids)


def verify_leave_records(conn) -> None:
    """Every ON_LEAVE student needs one applied LEAVE application per consecutive leave semester."""
    sql = """
        SELECT s.student_id
        FROM students AS s
        WHERE s.academic_status = 'ON_LEAVE'
          AND s.consecutive_leave_semesters <> (
              SELECT COUNT(*) FROM academic_applications AS a
              WHERE a.student_id = s.student_id AND a.application_type = 'LEAVE'
                AND a.status = 'APPROVED' AND a.applied_to_status_at IS NOT NULL)
        ORDER BY s.student_id
    """
    result = conn.exec_driver_sql(sql) if hasattr(conn, "exec_driver_sql") else conn.execute(sql)
    missing = [row[0] for row in result.fetchall()]
    if missing:
        raise SeedValidationError("휴학생의 학적 반영 휴학 신청 기록이 없습니다",
                                  students_without_leave_record=missing)


def _insert_all(conn: sqlite3.Connection) -> None:
    for table, columns, rows in seed_data.tables():
        placeholders = ", ".join("?" for _ in columns)
        conn.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})", rows)


def seed(db_path: Path, *, rules_path: Path = RULES_PATH) -> None:
    """Validate rule_ids, insert all rows and verify leave records in one transaction."""
    validate_rule_ids(rules_path)
    conn = sqlite3.connect(db_path, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("BEGIN")
        try:
            _insert_all(conn)
            verify_leave_records(conn)
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")
    finally:
        conn.close()


def _remove_db_files(db_path: Path) -> None:
    for path in (db_path, *(db_path.with_name(db_path.name + s) for s in ("-wal", "-shm", "-journal"))):
        path.unlink(missing_ok=True)


def build_database(db_path: Path, *, rules_path: Path = RULES_PATH) -> None:
    """Create schema and seed in a new file; refuses an existing file, removes it again on failure."""
    db_path = Path(db_path)
    if db_path.exists():
        raise FileExistsError(f"{db_path} already exists; use reset instead")
    try:
        create_schema(db_path)
        seed(db_path, rules_path=rules_path)
    except BaseException:
        _remove_db_files(db_path)
        raise


def reset_database(db_path: Path = DEFAULT_DB_PATH, *, rules_path: Path = RULES_PATH) -> None:
    """Rebuild the demo DB from scratch, replacing the old file only after the new one validates.

    Only database files are touched: demo_date, conversation memory and logs are out of scope
    (P-03, A-01, A-03). If the old file is open elsewhere (Windows), PermissionError is raised
    and the old database stays as it was.
    """
    db_path = Path(db_path)
    tmp = db_path.with_name(db_path.name + ".tmp")
    _remove_db_files(tmp)
    try:
        build_database(tmp, rules_path=rules_path)
        for suffix in ("-wal", "-shm", "-journal"):
            db_path.with_name(db_path.name + suffix).unlink(missing_ok=True)
        tmp.replace(db_path)
    except BaseException:
        _remove_db_files(tmp)
        raise


__all__ = ["DEFAULT_DB_PATH", "RULES_PATH", "SeedValidationError", "build_database", "reset_database",
           "seed", "validate_rule_ids", "verify_leave_records"]
