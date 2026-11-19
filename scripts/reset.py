"""Rebuild the demo database (DB only; demo_date/memory/logs are untouched).

Exit codes: 0 ok, 1 seed validation failed, 2 other error (e.g. DB file in use).
"""
import argparse
from pathlib import Path

from backend.db.seed import RULES_PATH, SeedValidationError, reset_database
from backend.db.session import DEFAULT_DB_PATH
from scripts.seed import print_counts


def main(argv=None, *, rules_path=RULES_PATH):
    parser = argparse.ArgumentParser(description="데모 DB를 시드 상태로 재생성")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    args = parser.parse_args(argv)
    try:
        reset_database(args.db, rules_path=rules_path)
    except SeedValidationError as error:
        print(f"시드 검증 실패(기존 DB 유지): {error}")
        return 1
    except PermissionError as error:
        print(f"DB 파일을 교체할 수 없습니다(기존 DB 유지). 서버를 먼저 종료한 뒤 다시 실행하세요: {error}")
        return 2
    except Exception as error:  # noqa: BLE001 - CLI boundary: one-line cause, exit 2
        print(f"리셋 실패(기존 DB 유지): {error}")
        return 2
    print_counts(args.db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
