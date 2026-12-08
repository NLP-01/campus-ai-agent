"""US4: reset always yields the same state, never breaks the existing DB, and touches only DB files."""
import sqlite3
import sys
from datetime import date

import pytest

from backend.db import seed
from backend.services.demo_settings import load_settings, update_settings
from scripts import reset as reset_cli


@pytest.fixture
def bad_rules(tmp_path):
    path = tmp_path / "bad_scholarship.json"
    path.write_text(seed.RULES_PATH.read_text(encoding="utf-8").replace('"SCH-LEESB"', '"SCH-LEESB-X"'),
                    encoding="utf-8")
    return path


def tmp_file(db_path):
    return db_path.with_name(db_path.name + ".tmp")


def test_reset_creates_missing_database(db_path, dump):
    seed.reset_database(db_path)
    assert len(dump(db_path)["students"]) == 15


def test_reset_restores_identical_state_after_changes(db_path, dump):
    seed.reset_database(db_path)
    first = dump(db_path)
    conn = sqlite3.connect(db_path)
    with conn:  # commits; the connection is closed below so Windows releases the file
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("INSERT INTO scholarship_applications (student_id, scholarship_id) VALUES (12, 4)")
        conn.execute("UPDATE students SET academic_status='ENROLLED', consecutive_leave_semesters=0 "
                     "WHERE student_id=3")
        conn.execute("INSERT INTO action_drafts (action_id, student_id, conversation_id, call_id, action_type, "
                     "payload_json, expires_at) VALUES ('a1', 7, 'conv', 'call', 'ASSIGN_SEAT', '{}', "
                     "'2026-11-16 00:05:00')")
        conn.execute("UPDATE seat_assignments SET released_at=CURRENT_TIMESTAMP WHERE student_id=5")
    conn.close()
    assert dump(db_path) != first
    seed.reset_database(db_path)
    assert dump(db_path) == first  # every table, every column, record timestamps included


def test_failed_reset_keeps_existing_database(db_path, dump, bad_rules):
    seed.reset_database(db_path)
    before = dump(db_path)
    with pytest.raises(seed.SeedValidationError):
        seed.reset_database(db_path, rules_path=bad_rules)
    assert dump(db_path) == before
    assert not tmp_file(db_path).exists()


def test_reset_removes_sidecar_files(db_path):
    seed.reset_database(db_path)
    sidecars = [db_path.with_name(db_path.name + s) for s in ("-wal", "-shm", "-journal")]
    for path in sidecars:
        path.write_bytes(b"stale")
    seed.reset_database(db_path)
    assert not any(path.exists() for path in sidecars)


@pytest.mark.skipif(sys.platform != "win32", reason="open-file locking is Windows behavior")
def test_reset_fails_cleanly_while_database_is_open(db_path, dump):
    seed.reset_database(db_path)
    before = dump(db_path)
    holder = sqlite3.connect(db_path)
    try:
        holder.execute("SELECT 1").fetchone()
        with pytest.raises(PermissionError):
            seed.reset_database(db_path)
        assert not tmp_file(db_path).exists()
    finally:
        holder.close()
    assert dump(db_path) == before


def test_reset_touches_only_database_files(db_path):
    other = {db_path.parent / "logs" / "agent-20261116.jsonl": "{}\n", db_path.parent / ".env": "X=1\n"}
    for path, text in other.items():
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    seed.reset_database(db_path)
    seed.reset_database(db_path)
    assert {p: p.read_text(encoding="utf-8") for p in other} == other


def test_reset_cli(db_path, capsys):
    assert reset_cli.main(["--db", str(db_path)], root=db_path.parent) == 0
    assert "students: 15" in capsys.readouterr().out


def test_reset_cli_restores_default_demo_settings(db_path, capsys, monkeypatch):
    """P-03: the script also restores demo_date (DB_SPEC 7장 리셋)."""
    monkeypatch.delenv("DEMO_DATE_DEFAULT", raising=False)
    update_settings(demo_date=date(2027, 3, 2), seat_operation_check=False, root=db_path.parent)
    assert reset_cli.main(["--db", str(db_path)], root=db_path.parent) == 0
    assert not (db_path.parent / "var" / "demo_settings.json").exists()
    assert load_settings(root=db_path.parent).demo_date == date(2026, 11, 16)
    assert "demo_date: 2026-11-16, seat_operation_check: True" in capsys.readouterr().out


def test_reset_cli_validation_failure(db_path, bad_rules, capsys):
    assert reset_cli.main(["--db", str(db_path)], rules_path=bad_rules, root=db_path.parent) == 1
    assert "SCH-LEESB" in capsys.readouterr().out
