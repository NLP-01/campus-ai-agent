import json

import pytest

from backend.agent.llm_client import AdapterSettings, LLMError
from scripts import chatgpt_login as cli


@pytest.mark.parametrize("profile,args,target", [
    ("alice", ["login", "--profile", "bob"], "bob"),
    ("alice", ["login"], "alice"), ("default", ["login"], "default"),
])
def test_profile_selection(profile, args, target, monkeypatch, capsys):
    selected = []
    class Auth:
        async def login(self, label): selected.append(label)
        def status(self, label): return {"profile": label, "state": "READY"}
    settings = AdapterSettings(profile=profile)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "ChatGPTAuth", lambda *a, **k: Auth())
    assert cli.main(args) == 0
    output = json.loads(capsys.readouterr().out)
    assert selected == [target]
    assert output["saved_profile"] == target and output["active_profile"] == profile
    assert settings.profile == profile


def test_empty_label_rejected_before_login(monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_settings", lambda: AdapterSettings())
    assert cli.main(["login", "--profile", ""]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "CONFIG_INVALID"


def test_status_no_network(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_settings", lambda: AdapterSettings(token_file=tmp_path / "missing.json"))
    assert cli.main(["status"]) == 0
    assert json.loads(capsys.readouterr().out)["state"] == "ABSENT"
