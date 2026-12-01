"""B-05: demo settings store (DB_SPEC 7장) and ServiceContext creation (API_SPEC 4.0)."""
import json
from datetime import date, datetime, timedelta

import pytest

from backend.services import demo_settings as ds


def stored_file(root):
    return root / "var" / "demo_settings.json"


def write_stored(root, content):
    stored_file(root).parent.mkdir(parents=True, exist_ok=True)
    stored_file(root).write_text(content, encoding="utf-8")


@pytest.mark.parametrize("env_file,environ,expected", [
    (None, {}, date(2026, 11, 16)),
    ("DEMO_DATE_DEFAULT=\n", {}, date(2026, 11, 16)),
    ("DEMO_DATE_DEFAULT=2027-01-05\n", {}, date(2027, 1, 5)),
    ("DEMO_DATE_DEFAULT=2027-01-05\n", {"DEMO_DATE_DEFAULT": "2027-01-20"}, date(2027, 1, 20)),
])
def test_defaults(tmp_path, env_file, environ, expected):
    if env_file is not None:
        (tmp_path / ".env").write_text(env_file, encoding="utf-8")
    assert ds.load_settings(root=tmp_path, environ=environ) == ds.DemoSettings(expected, True)
    assert not stored_file(tmp_path).exists()  # reading never creates the file


def test_update_changes_only_given_values_and_persists(tmp_path):
    ds.update_settings(demo_date=date(2027, 1, 27), root=tmp_path, environ={})
    changed = ds.update_settings(seat_operation_check=False, root=tmp_path, environ={})

    assert changed == ds.DemoSettings(date(2027, 1, 27), False)
    assert ds.load_settings(root=tmp_path, environ={}) == changed
    assert json.loads(stored_file(tmp_path).read_text(encoding="utf-8")) == {
        "demo_date": "2027-01-27", "seat_operation_check": False}
    assert [p.name for p in stored_file(tmp_path).parent.iterdir()] == ["demo_settings.json"]

    assert ds.update_settings(seat_operation_check=True, root=tmp_path, environ={}).seat_operation_check is True


def test_missing_key_uses_its_default(tmp_path):
    write_stored(tmp_path, '{"seat_operation_check": false}')
    environ = {"DEMO_DATE_DEFAULT": "2027-01-05"}
    assert ds.load_settings(root=tmp_path, environ=environ) == ds.DemoSettings(date(2027, 1, 5), False)


def test_reset_restores_defaults_and_is_repeatable(tmp_path):
    environ = {"DEMO_DATE_DEFAULT": "2027-01-05"}
    ds.update_settings(demo_date=date(2027, 3, 2), seat_operation_check=False, root=tmp_path, environ=environ)
    for _ in range(2):
        assert ds.reset_settings(root=tmp_path, environ=environ) == ds.DemoSettings(date(2027, 1, 5), True)
        assert not stored_file(tmp_path).exists()


@pytest.mark.parametrize("content", [
    "{broken", "[]", '{"demo_date": "2027-13-01"}', '{"demo_date": "20270105"}', '{"demo_date": null}',
    '{"seat_operation_check": "false"}', '{"seat_operation_check": 0}',
])
def test_invalid_file_is_an_error_until_reset(tmp_path, content):
    write_stored(tmp_path, content)
    with pytest.raises(ds.DemoSettingsError):
        ds.load_settings(root=tmp_path, environ={})
    ds.reset_settings(root=tmp_path, environ={})
    assert ds.load_settings(root=tmp_path, environ={}).demo_date == date(2026, 11, 16)


def test_invalid_default_date_is_an_error(tmp_path):
    with pytest.raises(ds.DemoSettingsError, match="DEMO_DATE_DEFAULT"):
        ds.load_settings(root=tmp_path, environ={"DEMO_DATE_DEFAULT": "tomorrow"})


def test_context_reads_settings_on_every_call(tmp_path):
    before = datetime.now(ds.KST)
    first = ds.create_service_context(7, root=tmp_path, environ={})
    after = datetime.now(ds.KST)
    assert (first.student_id, first.demo_date, first.seat_operation_check) == (7, date(2026, 11, 16), True)
    assert before <= first.now_kst <= after
    assert first.now_kst.utcoffset() == timedelta(hours=9)

    ds.update_settings(demo_date=date(2027, 1, 20), seat_operation_check=False, root=tmp_path, environ={})
    second = ds.create_service_context(7, root=tmp_path, environ={})
    assert (second.demo_date, second.seat_operation_check) == (date(2027, 1, 20), False)
