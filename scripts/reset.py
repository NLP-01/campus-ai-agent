"""Rebuild the demo database and restore the default demo settings (DB_SPEC 7장).

The stored `var/demo_settings.json` is deleted, so `demo_date` and `seat_operation_check` go back to their
defaults. Conversation memory and logs belong to the running server: use POST /api/admin/reset for those.

Exit codes: 0 ok, 1 seed validation failed, 2 other error (e.g. DB file in use).
"""
import argparse
from pathlib import Path

from backend.db.seed import RULES_PATH, SeedValidationError, reset_database
from backend.db.session import DEFAULT_DB_PATH
from backend.services.demo_settings import PROJECT_ROOT, reset_settings
from scripts.seed import print_counts


def main(argv=None, *, rules_path=RULES_PATH, root=PROJECT_ROOT):
    parser = argparse.ArgumentParser(description="데모 DB를 시드 상태로 재생성하고 demo_date를 기본값으로 복원")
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
    settings = reset_settings(root=root)
    print_counts(args.db)
    print(f"demo_date: {settings.demo_date.isoformat()}, seat_operation_check: {settings.seat_operation_check}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
