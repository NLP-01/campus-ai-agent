"""Create and seed a new demo database. Exit codes: 0 ok, 1 seed validation failed, 2 other error."""
import argparse
import sqlite3
from pathlib import Path

from backend.db.schema import TABLE_NAMES
from backend.db.seed import RULES_PATH, SeedValidationError, build_database
from backend.db.session import DEFAULT_DB_PATH


def print_counts(db_path):
    conn = sqlite3.connect(db_path)
    try:
        for table in TABLE_NAMES:
            print(f"{table}: {conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]}")
    finally:
        conn.close()


def main(argv=None, *, rules_path=RULES_PATH):
    parser = argparse.ArgumentParser(description="데모 DB 생성·시드 (파일이 없을 때만)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    args = parser.parse_args(argv)
    if args.db.exists():
        print(f"{args.db} 파일이 이미 있습니다. 초기화하려면 python -m scripts.reset 을 실행하세요.")
        return 2
    try:
        build_database(args.db, rules_path=rules_path)
    except SeedValidationError as error:
        print(f"시드 검증 실패: {error}")
        return 1
    except Exception as error:  # noqa: BLE001 - CLI boundary: one-line cause, exit 2
        print(f"시드 실패: {error}")
        return 2
    print_counts(args.db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
