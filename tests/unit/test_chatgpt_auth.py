import asyncio
import copy
import time
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest

from backend.agent.chatgpt_auth import ChatGPTAuth, CredentialStore, ISSUER, SCOPES
from backend.agent.llm_client import AdapterSettings, LLMError

DISCOVERY = {"issuer": ISSUER, "authorization_endpoint": ISSUER + "/api/accounts/authorize",
             "token_endpoint": ISSUER + "/api/accounts/oauth/token", "jwks_uri": ISSUER + "/.well-known/jwks.json"}


def seed_record(store, *, scopes=None, expires=0):
    with store.lock():
        registry = store.read()
        registry["profiles"]["default"] = {
            "issuer": ISSUER, "subject": "test-subject", "client_id": "oaiapp_test",
            "ext_agent_host_id": registry["ext_agent_host_id"], "email": "fake@example.test",
            "access_token": "FAKE-ACCESS", "refresh_token": "FAKE-REFRESH", "id_token": "FAKE-ID",
            "token_type": "Bearer", "scopes": list(SCOPES) if scopes is None else scopes,
            "expires_at": expires, "saved_at": "2026-11-17T00:00:00+00:00"}
        store.write(registry)
    return registry


@pytest.mark.parametrize("mode", ["reuse", "disabled", "terminal", "temporary", "scope-loss"])
def test_refresh_branches(mode, tmp_path):
    settings = AdapterSettings(token_file=tmp_path / "auth" / "registry.json")
    store = CredentialStore(settings.token_file)
    before = seed_record(store, scopes=[] if mode == "disabled" else None,
                         expires=time.time() + 3600 if mode == "reuse" else 0)
    seen = []
    def handler(request):
        seen.append(request)
        if mode == "terminal": return httpx2.Response(400, json={"error": "invalid_grant"})
        if mode == "temporary": return httpx2.Response(503, json={"detail": "FAKE-SECRET"})
        return httpx2.Response(200, json={"access_token": "FAKE-NEW", "token_type": "Bearer",
                                         "expires_in": 3600, "scope": "openid"})
    async def run():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            auth = ChatGPTAuth(settings, http_client=http)
            if mode == "reuse":
                assert await auth.get_access_token() == "FAKE-ACCESS"
            else:
                with pytest.raises(LLMError) as caught:
                    await auth.get_access_token()
                assert "FAKE-SECRET" not in repr(caught.value)
    asyncio.run(run())
    after = store.read()
    if mode in {"reuse", "disabled", "temporary"}: assert after == before
    if mode in {"reuse", "disabled"}: assert not seen
    if mode == "terminal":
        assert after["profiles"]["default"]["client_id"] == "oaiapp_test"
        assert "refresh_token" not in after["profiles"]["default"]


def test_callback_timeout_and_exchange_failure(tmp_path):
    settings = AdapterSettings(token_file=tmp_path / "auth" / "registry.json")
    async def run():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(
                lambda r: httpx2.Response(400, json={"error": "invalid_grant"}))) as http:
            auth = ChatGPTAuth(settings, http_client=http)
            attempt, _ = auth.begin_attempt("default", "http://127.0.0.1:1234/auth/callback")
            callback = {"state": attempt.state, "code": "expired-code", "client_id": "oaiapp_test"}
            with pytest.raises(LLMError): await auth.finish_login(attempt, callback)
            assert auth.store.read()["pending_registrations"]["default"]["client_id"] == "oaiapp_test"
            retry, _ = auth.begin_attempt("default", attempt.redirect_uri)
            assert retry.client_id == "oaiapp_test"
            retry.started_at -= 301
            with pytest.raises(LLMError):
                await auth.finish_login(retry, {**callback, "state": retry.state})
    asyncio.run(run())


def test_local_callback_full_login(tmp_path, signing_key, capsys):
    import threading
    from urllib.request import urlopen
    sign, jwks = signing_key
    queries = []
    threads = []
    def opener(url):
        query = parse_qs(urlsplit(url).query)
        queries.append(query)
        callback = query["redirect_uri"][0] + "?state=" + query["state"][0] + "&code=code&client_id=oaiapp_test"
        def visit():
            with urlopen(callback, timeout=5) as response:
                assert response.status == 200
        thread = threading.Thread(target=visit, daemon=True)
        threads.append(thread)
        thread.start()
        return True
    def handler(request):
        if request.url.path.endswith("openid-configuration"): return httpx2.Response(200, json=DISCOVERY)
        if request.url.path.endswith("jwks.json"): return httpx2.Response(200, json=jwks)
        return httpx2.Response(200, json={"access_token": "FAKE-CALLBACK-SECRET", "refresh_token": "FAKE-REFRESH",
            "id_token": sign(queries[0]["nonce"][0]), "scope": " ".join(SCOPES), "token_type": "Bearer", "expires_in": 3600})
    async def run():
        settings = AdapterSettings(token_file=tmp_path / "auth" / "registry.json")
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            auth = ChatGPTAuth(settings, http_client=http, opener=opener)
            result = await auth.login("default")
            assert result["state"] == "READY"
    asyncio.run(run())
    for thread in threads:
        thread.join(timeout=5)
        assert not thread.is_alive()
    assert "FAKE-CALLBACK-SECRET" not in repr(capsys.readouterr())


def test_registration_and_refresh(tmp_path, signing_key):
    sign, jwks = signing_key
    requests = []
    attempt_holder = []
    def handler(request):
        requests.append(request)
        if request.url.path.endswith("openid-configuration"):
            return httpx2.Response(200, json=DISCOVERY)
        if request.url.path.endswith("jwks.json"):
            return httpx2.Response(200, json=jwks)
        form = parse_qs(request.content.decode())
        attempt = attempt_holder[0]
        assert form["client_id"] == ["oaiapp_test"]
        if form["grant_type"] == ["authorization_code"]:
            # Issued ID survives even if this exchange fails.
            assert CredentialStore(settings.token_file).read()["pending_registrations"]["default"]["client_id"] == "oaiapp_test"
            return httpx2.Response(200, json={"access_token": "FAKE-ACCESS", "refresh_token": "FAKE-REFRESH",
                "id_token": sign(attempt.nonce), "scope": " ".join(SCOPES), "token_type": "Bearer", "expires_in": 1})
        assert "scope" not in form
        return httpx2.Response(200, json={"access_token": "FAKE-NEW-ACCESS", "refresh_token": "FAKE-NEW-REFRESH",
                                        "expires_in": 3600, "token_type": "Bearer"})
    settings = AdapterSettings(token_file=tmp_path / "auth" / "registry.json")
    async def run():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            auth = ChatGPTAuth(settings, http_client=http)
            attempt, url = auth.begin_attempt("default", "http://127.0.0.1:1234/auth/callback")
            attempt_holder.append(attempt)
            query = parse_qs(urlsplit(url).query)
            assert query["client_id"] == ["dynamic_agent_client"]
            assert query["code_challenge_method"] == ["S256"]
            await auth.finish_login(attempt, {"state": attempt.state, "code": "test-code", "client_id": "oaiapp_test"})
            tokens = await asyncio.gather(auth.get_access_token(), auth.get_access_token())
            assert tokens == ["FAKE-NEW-ACCESS"] * 2
            second, url2 = auth.begin_attempt("default", attempt.redirect_uri)
            assert second.client_id == "oaiapp_test"
            assert "agent_name_hint" not in parse_qs(urlsplit(url2).query)
    asyncio.run(run())
    stored = CredentialStore(settings.token_file).read()
    assert not stored["pending_registrations"]
    assert stored["profiles"]["default"]["refresh_token"] == "FAKE-NEW-REFRESH"
    assert sum(b"grant_type=refresh_token" in r.content for r in requests) == 1


def test_login_accepts_id_token_issued_ahead_of_local_clock(tmp_path, signing_key):
    # PC 시계가 인증 서버보다 늦으면 방금 발급된 토큰의 iat가 미래로 보인다. 계약은 iat를 검증하지 않는다.
    sign, jwks = signing_key
    settings = AdapterSettings(token_file=tmp_path / "auth" / "registry.json")
    holder = []
    def handler(request):
        if request.url.path.endswith("openid-configuration"):
            return httpx2.Response(200, json=DISCOVERY)
        if request.url.path.endswith("jwks.json"):
            return httpx2.Response(200, json=jwks)
        token = sign(holder[0].nonce, iat=int(time.time()) + 30)
        return httpx2.Response(200, json={"access_token": "FAKE-ACCESS", "refresh_token": "FAKE-REFRESH",
            "id_token": token, "token_type": "Bearer", "expires_in": 3600, "scope": " ".join(SCOPES)})
    async def run():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            auth = ChatGPTAuth(settings, http_client=http)
            attempt, _ = auth.begin_attempt("default", "http://127.0.0.1:1234/auth/callback")
            holder.append(attempt)
            return await auth.finish_login(attempt, {"state": attempt.state, "code": "c", "client_id": "oaiapp_test"})
    assert asyncio.run(run())["state"] == "READY"


@pytest.mark.parametrize("bad", ["state", "issuer", "audience", "nonce", "expired", "signature", "missing-client", "cancel"])
def test_bad_login_preserves_registration(bad, tmp_path, signing_key):
    sign, jwks = signing_key
    settings = AdapterSettings(token_file=tmp_path / "auth" / "registry.json")
    holder = []
    def handler(request):
        if request.url.path.endswith("openid-configuration"):
            return httpx2.Response(200, json=DISCOVERY)
        if request.url.path.endswith("jwks.json"):
            return httpx2.Response(200, json=jwks)
        changes = {"issuer": {"iss": "https://example.invalid"}, "audience": {"aud": "other"},
                   "nonce": {"nonce": "wrong"}, "expired": {"exp": int(time.time()) - 1}}.get(bad, {})
        token = sign(holder[0].nonce, **changes)
        if bad == "signature":
            token = token[:-8] + "AAAAAAAA"
        return httpx2.Response(200, json={"access_token": "FAKE-ACCESS", "refresh_token": "FAKE-REFRESH",
            "id_token": token, "token_type": "Bearer", "expires_in": 3600, "scope": " ".join(SCOPES)})
    async def run():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            auth = ChatGPTAuth(settings, http_client=http)
            attempt, _ = auth.begin_attempt("default", "http://127.0.0.1:1234/auth/callback")
            holder.append(attempt)
            callback = {"state": attempt.state, "code": "code", "client_id": "oaiapp_test"}
            if bad == "state": callback["state"] = "wrong"
            if bad == "missing-client": callback.pop("client_id")
            if bad == "cancel": callback["error"] = "access_denied"
            with pytest.raises(LLMError):
                await auth.finish_login(attempt, callback)
            assert not auth.store.read()["profiles"]
    asyncio.run(run())
