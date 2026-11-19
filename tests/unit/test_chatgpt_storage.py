import os
import asyncio
import multiprocessing
import time

import pytest

from backend.agent.chatgpt_auth import CredentialStore, assert_private
from backend.agent.llm_client import LLMError


def test_private_store_atomic_and_version(tmp_path):
    store = CredentialStore(tmp_path / "auth" / "registry.json")
    registry = store.read()
    with store.lock():
        store.write(registry)
    assert_private(store.path)
    assert_private(store.path.parent, directory=True)
    assert store.read() == registry
    with store.lock():
        registry["schema_version"] = 99
        with pytest.raises(LLMError):
            store.write(registry)
    assert store.read()["schema_version"] == 1


def test_storage_lock_and_corruption(tmp_path):
    store = CredentialStore(tmp_path / "auth" / "registry.json")
    with store.lock():
        with pytest.raises(LLMError) as caught:
            with store.lock(timeout=0.05):
                pass
        assert caught.value.code == "AUTH_BUSY"
        store.write(store.read())
    store.path.write_text("bad secret content", encoding="utf-8")
    with pytest.raises(LLMError) as caught:
        store.read()
    assert "secret" not in repr(caught.value)


def test_atomic_failure_preserves_old_file(tmp_path, monkeypatch):
    store = CredentialStore(tmp_path / "auth" / "registry.json")
    with store.lock(): store.write(store.read())
    before = store.path.read_bytes()
    def fail(*args): raise OSError("simulated write failure")
    monkeypatch.setattr(os, "replace", fail)
    with store.lock():
        with pytest.raises(LLMError): store.write(store.read())
    assert store.path.read_bytes() == before
    assert not list(store.path.parent.glob("*.tmp"))


def _refresh_worker(path, counter, queue):
    import httpx2
    from backend.agent.chatgpt_auth import ChatGPTAuth
    from backend.agent.llm_client import AdapterSettings
    def handler(request):
        with counter.get_lock(): counter.value += 1
        time.sleep(0.15)
        return httpx2.Response(200, json={"access_token": "FAKE-NEW", "refresh_token": "FAKE-ROTATED",
                                         "token_type": "Bearer", "expires_in": 3600})
    async def run():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            return await ChatGPTAuth(AdapterSettings(token_file=path), http_client=http).get_access_token()
    try:
        queue.put(asyncio.run(run()) == "FAKE-NEW")
    except Exception:
        queue.put(False)


def test_cross_process_rotating_refresh_once(tmp_path):
    from test_chatgpt_auth import seed_record
    store = CredentialStore(tmp_path / "auth" / "registry.json")
    seed_record(store)
    ctx = multiprocessing.get_context("spawn")
    counter, queue = ctx.Value("i", 0), ctx.Queue()
    workers = [ctx.Process(target=_refresh_worker, args=(str(store.path), counter, queue)) for _ in range(2)]
    try:
        for worker in workers: worker.start()
        assert [queue.get(timeout=15) for _ in workers] == [True, True]
        for worker in workers:
            worker.join(timeout=10)
            assert worker.exitcode == 0
        assert counter.value == 1
    finally:
        for worker in workers:
            if worker.is_alive(): worker.terminate()
            worker.join(timeout=2)
        queue.close()


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission mode")
def test_unix_mode(tmp_path):
    store = CredentialStore(tmp_path / "auth" / "registry.json")
    with store.lock():
        store.write(store.read())
    os.chmod(store.path, 0o644)
    with pytest.raises(LLMError):
        store.read()


@pytest.mark.skipif(os.name != "nt", reason="Windows DACL")
def test_windows_owner_dacl(tmp_path):
    store = CredentialStore(tmp_path / "auth" / "registry.json")
    with store.lock():
        store.write(store.read())
    assert_private(store.path)


@pytest.mark.skipif(os.name != "nt", reason="Windows DACL")
def test_windows_rejects_broad_dacl(tmp_path):
    import ctypes
    from backend.agent.chatgpt_auth import _win_api, _owner_sid
    store = CredentialStore(tmp_path / "auth" / "registry.json")
    with store.lock(): store.write(store.read())
    a, k, _ = _win_api()
    sd = ctypes.c_void_p()
    assert a.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        f"O:{_owner_sid()}D:P(A;;FA;;;{_owner_sid()})(A;;FR;;;WD)", 1, ctypes.byref(sd), None)
    try:
        assert a.SetFileSecurityW(str(store.path), 0x80000005, sd)
    finally:
        k.LocalFree(sd)
    with pytest.raises(LLMError): store.read()
