"""US3: seed refuses mismatched rule_ids and on-leave students without applied leave records."""
import sqlite3
from contextlib import closing

import pytest

from backend.db import seed, seed_data
from backend.db.schema import TABLE_NAMES, create_schema
from scripts import seed as seed_cli


@pytest.fixture
def bad_rules(tmp_path):
    path = tmp_path / "scholarship.json"
    text = seed.RULES_PATH.read_text(encoding="utf-8")
    assert text.count('"SCH-LEESB"') == 1
    path.write_text(text.replace('"SCH-LEESB"', '"SCH-LEESB-X"'), encoding="utf-8")
    return path


def total_rows(db_path):
    with closing(sqlite3.connect(db_path)) as conn:
        return sum(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLE_NAMES)


def test_rule_id_mismatch_stops_before_insert(db_path, bad_rules):
    create_schema(db_path)
    with pytest.raises(seed.SeedValidationError) as info:
        seed.seed(db_path, rules_path=bad_rules)
    assert info.value.missing_rule_ids == {"SCH-LEESB-X"}
    assert info.value.extra_rule_ids == {"SCH-LEESB"}
    assert "SCH-LEESB" in str(info.value)
    assert total_rows(db_path) == 0


def test_build_database_removes_file_on_validation_failure(db_path, bad_rules):
    with pytest.raises(seed.SeedValidationError):
        seed.build_database(db_path, rules_path=bad_rules)
    assert not db_path.exists()


def test_unreadable_rules_file(db_path, tmp_path):
    create_schema(db_path)
    with pytest.raises(seed.SeedValidationError):
        seed.seed(db_path, rules_path=tmp_path / "missing.json")
    assert total_rows(db_path) == 0


def test_on_leave_student_without_applied_leave_is_rejected(db_path, monkeypatch):
    without_k_last = [row for row in seed_data.ACADEMIC_APPLICATIONS
                      if not (row[1] == 11 and row[2] == "2026-2")]
    monkeypatch.setattr(seed_data, "ACADEMIC_APPLICATIONS", without_k_last)
    create_schema(db_path)
    with pytest.raises(seed.SeedValidationError) as info:
        seed.seed(db_path)
    assert info.value.students_without_leave_record == [11]
    assert total_rows(db_path) == 0


def test_verify_leave_records_on_good_seed(db_path):
    seed.build_database(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        seed.verify_leave_records(conn)
        counts = dict(conn.execute(
            "SELECT student_id, COUNT(*) FROM academic_applications WHERE application_type='LEAVE' "
            "AND status='APPROVED' AND applied_to_status_at IS NOT NULL GROUP BY student_id"))
    assert counts == {3: 1, 11: 4}


def test_cli_exit_code_1_on_validation_failure(db_path, bad_rules, capsys):
    assert seed_cli.main(["--db", str(db_path)], rules_path=bad_rules) == 1
    assert "SCH-LEESB" in capsys.readouterr().out
    assert not db_path.exists()
