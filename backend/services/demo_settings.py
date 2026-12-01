"""Demo settings store and `ServiceContext` creation (B-05, DB_SPEC 7장).

`demo_date` and `seat_operation_check` changed at runtime are kept in `var/demo_settings.json`.
Without that file the defaults apply. Only the calling layer (REST, tools) uses this module;
services and judgements receive the values through `ServiceContext`.
"""
from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from dotenv import dotenv_values

from backend.services.contracts import ServiceContext

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FALLBACK_DEMO_DATE = "2026-11-16"
KST = timezone(timedelta(hours=9))  # fixed offset: no tzdata needed on Windows


class DemoSettingsError(ValueError):
    """A stored or default demo setting is invalid. Never replaced silently by another value."""


@dataclass(frozen=True)
class DemoSettings:
    demo_date: date
    seat_operation_check: bool = True


def _settings_path(root: Path | None) -> Path:
    return (root or PROJECT_ROOT) / "var" / "demo_settings.json"


def _parse_date(value: object, source: str) -> date:
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:  # fromisoformat also accepts forms such as 20261116
            raise ValueError
    except (TypeError, ValueError):
        raise DemoSettingsError(f"{source}는 YYYY-MM-DD 형식이어야 합니다: {value!r}") from None
    return parsed


def default_settings(*, root: Path | None = None, environ: Mapping[str, str] | None = None) -> DemoSettings:
    """Defaults: `DEMO_DATE_DEFAULT` (process environment before `.env`), or 2026-11-16 when unset or empty."""
    values = {**dotenv_values((root or PROJECT_ROOT) / ".env"), **(os.environ if environ is None else environ)}
    value = values.get("DEMO_DATE_DEFAULT") or FALLBACK_DEMO_DATE
    return DemoSettings(demo_date=_parse_date(value, "DEMO_DATE_DEFAULT"))


def load_settings(*, root: Path | None = None, environ: Mapping[str, str] | None = None) -> DemoSettings:
    """Stored settings; a missing file or key uses its default."""
    path = _settings_path(root)
    defaults = default_settings(root=root, environ=environ)
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return defaults
    except ValueError as error:
        raise DemoSettingsError(f"데모 설정 파일을 읽을 수 없습니다 ({path}): {error}") from error
    if not isinstance(stored, dict):
        raise DemoSettingsError(f"데모 설정 파일은 JSON 객체여야 합니다 ({path})")

    seat_operation_check = stored.get("seat_operation_check", defaults.seat_operation_check)
    if not isinstance(seat_operation_check, bool):
        raise DemoSettingsError(f"seat_operation_check는 true 또는 false여야 합니다: {seat_operation_check!r}")
    demo_date = (_parse_date(stored["demo_date"], "demo_date") if "demo_date" in stored
                 else defaults.demo_date)
    return DemoSettings(demo_date=demo_date, seat_operation_check=seat_operation_check)


def update_settings(*, demo_date: date | None = None, seat_operation_check: bool | None = None,
                    root: Path | None = None, environ: Mapping[str, str] | None = None) -> DemoSettings:
    """Change only the given values, store both and return the result."""
    settings = load_settings(root=root, environ=environ)
    if demo_date is not None:
        settings = replace(settings, demo_date=demo_date)
    if seat_operation_check is not None:
        settings = replace(settings, seat_operation_check=seat_operation_check)

    path = _settings_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")  # replaced in one step, so readers never see a partial file
    tmp.write_text(json.dumps({"demo_date": settings.demo_date.isoformat(),
                               "seat_operation_check": settings.seat_operation_check}), encoding="utf-8")
    tmp.replace(path)
    return settings


def reset_settings(*, root: Path | None = None, environ: Mapping[str, str] | None = None) -> DemoSettings:
    """Delete the stored file and return the defaults. Also recovers from a broken file."""
    _settings_path(root).unlink(missing_ok=True)
    return default_settings(root=root, environ=environ)


def create_service_context(student_id: int, *, root: Path | None = None,
                           environ: Mapping[str, str] | None = None) -> ServiceContext:
    """Build the context for one request. `student_id` must come from the login session.

    Settings are read on every call, so admin changes apply from the next request.
    """
    settings = load_settings(root=root, environ=environ)
    return ServiceContext(student_id=student_id, demo_date=settings.demo_date, now_kst=datetime.now(KST),
                          seat_operation_check=settings.seat_operation_check)
