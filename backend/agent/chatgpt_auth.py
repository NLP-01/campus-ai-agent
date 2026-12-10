"""Official local OAuth and private, atomic credential storage."""
from __future__ import annotations

import asyncio
import base64
import copy
import ctypes
import hashlib
import json
import math
import os
import secrets
import stat
import time
import uuid
import webbrowser
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx2
import jwt

from .llm_client import AdapterSettings, LLMError

ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
JWKS = ISSUER + "/.well-known/jwks.json"
RESOURCE = "https://api.openai.com/v1"
SCOPES = ("openid", "profile", "email", "offline_access", "resource.invoke", "chatgpt.tokens.use.direct")
TERMINAL_REFRESH = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
                    "refresh_token_invalidated", "refresh_token_reused"}


def _win_api():
    from ctypes import wintypes as w
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    k.LocalFree.argtypes = [ctypes.c_void_p]
    k.LocalFree.restype = ctypes.c_void_p
    a.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    a.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    a.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.LPWSTR)]
    a.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.DWORD)]
    a.SetFileSecurityW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.c_void_p]
    a.GetFileSecurityW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    a.GetSecurityDescriptorOwner.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.BOOL)]
    a.GetSecurityDescriptorDacl.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.BOOL), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.BOOL)]
    a.GetSecurityDescriptorControl.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.WORD), ctypes.POINTER(w.DWORD)]
    a.GetAclInformation.argtypes = [ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.c_int]
    a.GetAce.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    return a, k, w


def _sid_string(pointer):
    a, k, w = _win_api()
    value = w.LPWSTR()
    if not a.ConvertSidToStringSidW(pointer, ctypes.byref(value)):
        raise OSError("SID conversion failed")
    try:
        return value.value
    finally:
        k.LocalFree(ctypes.cast(value, ctypes.c_void_p))


def _owner_sid():
    a, k, w = _win_api()
    token = w.HANDLE()
    if not a.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(token)):
        raise OSError("Token access failed")
    try:
        needed = w.DWORD()
        a.GetTokenInformation(token, 1, None, 0, ctypes.byref(needed))
        buf = ctypes.create_string_buffer(needed.value)
        if not a.GetTokenInformation(token, 1, buf, needed.value, ctypes.byref(needed)):
            raise OSError("Token query failed")
        return _sid_string(ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0])
    finally:
        k.CloseHandle(token)


def _protect(path: Path, *, directory=False):
    if os.name != "nt":
        os.chmod(path, 0o700 if directory else 0o600)
        return
    a, k, w = _win_api()
    sid = _owner_sid()
    descriptor = ctypes.c_void_p()
    flags = "OICI" if directory else ""
    sddl = f"O:{sid}D:P(A;{flags};FA;;;{sid})"
    if not a.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None):
        raise OSError("DACL conversion failed")
    try:
        if not a.SetFileSecurityW(str(path), 0x80000005, descriptor):
            raise OSError("DACL protection failed")
    finally:
        k.LocalFree(descriptor)


def _guard_path(path: Path):
    for item in (path, *path.parents):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise LLMError("AUTH_STORAGE_UNSAFE")


def assert_private(path: Path, *, directory=False):
    try:
        _guard_path(path)
        info = path.stat()
        if directory != stat.S_ISDIR(info.st_mode):
            raise OSError("Wrong storage type")
        if os.name != "nt":
            if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != (0o700 if directory else 0o600):
                raise OSError("Wrong storage permissions")
            return
        a, _, w = _win_api()
        needed = w.DWORD()
        a.GetFileSecurityW(str(path), 5, None, 0, ctypes.byref(needed))
        sd = ctypes.create_string_buffer(needed.value)
        if not a.GetFileSecurityW(str(path), 5, sd, needed.value, ctypes.byref(needed)):
            raise OSError("DACL query failed")
        owner, defaulted = ctypes.c_void_p(), w.BOOL()
        if not a.GetSecurityDescriptorOwner(sd, ctypes.byref(owner), ctypes.byref(defaulted)):
            raise OSError("Owner query failed")
        sid = _owner_sid()
        if _sid_string(owner) != sid:
            raise OSError("Wrong storage owner")
        present, dacl = w.BOOL(), ctypes.c_void_p()
        control, revision = w.WORD(), w.DWORD()
        if (not a.GetSecurityDescriptorDacl(sd, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted))
                or not present.value or not dacl.value
                or not a.GetSecurityDescriptorControl(sd, ctypes.byref(control), ctypes.byref(revision))
                or not control.value & 0x1000):
            raise OSError("Unprotected DACL")
        class AclInfo(ctypes.Structure):
            _fields_ = [("count", w.DWORD), ("used", w.DWORD), ("free", w.DWORD)]
        acl = AclInfo()
        if not a.GetAclInformation(dacl, ctypes.byref(acl), ctypes.sizeof(acl), 2) or acl.count == 0:
            raise OSError("Empty DACL")
        for index in range(acl.count):
            ace = ctypes.c_void_p()
            if not a.GetAce(dacl, index, ctypes.byref(ace)):
                raise OSError("ACE query failed")
            header = (ctypes.c_ubyte * 4).from_address(ace.value)
            mask = ctypes.c_uint32.from_address(ace.value + 4).value
            if (header[0] != 0 or header[1] & 0x10 or _sid_string(ace.value + 8) != sid
                    or mask & 0x0012019F != 0x0012019F):
                raise OSError("Non-owner storage access")
    except (OSError, ValueError, TypeError):
        raise LLMError("AUTH_STORAGE_UNSAFE") from None


class _FileLock:
    def __init__(self, path):
        _guard_path(path)
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
            self.file = os.fdopen(fd, "r+b")
            _protect(path)
            self.file.write(b"0")
            self.file.flush()
        except FileExistsError:
            assert_private(path)
            self.file = open(path, "r+b")
        assert_private(path)
        self.held = False

    def try_acquire(self):
        self.file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.held = True
            return True
        except OSError:
            return False

    def close(self):
        try:
            if self.held:
                self.file.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.file.fileno(), fcntl.LOCK_UN)
        finally:
            self.file.close()


class CredentialStore:
    def __init__(self, path):
        self.path = Path(path).absolute()

    def _prepare(self):
        try:
            _guard_path(self.path)
            missing = []
            parent = self.path.parent
            while not parent.exists():
                missing.append(parent)
                parent = parent.parent
            for directory in reversed(missing):
                directory.mkdir(mode=0o700)
                _protect(directory, directory=True)
            assert_private(self.path.parent, directory=True)
        except OSError:
            raise LLMError("AUTH_STORAGE_UNSAFE") from None

    @staticmethod
    def validate(data):
        if (not isinstance(data, dict) or data.get("schema_version") != 1
                or not isinstance(data.get("ext_agent_host_id"), str)
                or not data["ext_agent_host_id"].startswith("urn:uuid:")
                or not isinstance(data.get("profiles"), dict)
                or not isinstance(data.get("pending_registrations"), dict)):
            raise LLMError("AUTH_STORAGE_UNSAFE")
        for label, record in data["profiles"].items():
            if (not isinstance(label, str) or not label.strip() or not isinstance(record, dict)
                    or record.get("issuer") != ISSUER or not isinstance(record.get("subject"), str)
                    or not record["subject"] or not isinstance(record.get("client_id"), str)
                    or not record["client_id"] or record["client_id"] == "dynamic_agent_client"
                    or record.get("token_type") != "Bearer" or not isinstance(record.get("scopes"), list)
                    or any(not isinstance(s, str) for s in record["scopes"])
                    or not isinstance(record.get("expires_at"), (int, float))
                    or not math.isfinite(record["expires_at"])):
                raise LLMError("AUTH_STORAGE_UNSAFE")
            for key in ("access_token", "refresh_token", "id_token"):
                if key in record and (not isinstance(record[key], str) or not record[key]):
                    raise LLMError("AUTH_STORAGE_UNSAFE")
        for label, record in data["pending_registrations"].items():
            if (not isinstance(label, str) or not label or not isinstance(record, dict)
                    or set(record) != {"profile_label", "client_id", "ext_agent_host_id", "created_at"}
                    or record["profile_label"] != label or record["ext_agent_host_id"] != data["ext_agent_host_id"]
                    or not isinstance(record["client_id"], str) or not record["client_id"]
                    or record["client_id"] == "dynamic_agent_client"):
                raise LLMError("AUTH_STORAGE_UNSAFE")
        return data

    def read(self):
        try:
            _guard_path(self.path)
            if not self.path.exists():
                return {"schema_version": 1, "ext_agent_host_id": "urn:uuid:" + str(uuid.uuid4()),
                        "profiles": {}, "pending_registrations": {}}
            assert_private(self.path.parent, directory=True)
            assert_private(self.path)
            if self.path.stat().st_size > 1_000_000:
                raise LLMError("AUTH_STORAGE_UNSAFE")
            return self.validate(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            raise LLMError("AUTH_STORAGE_UNSAFE") from None

    def write(self, data):
        self.validate(data)
        self._prepare()
        temp = self.path.parent / (".auth-" + uuid.uuid4().hex + ".tmp")
        try:
            fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                _protect(temp)
                assert_private(temp)
                json.dump(data, file, ensure_ascii=False, allow_nan=False)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, self.path)
            assert_private(self.path)
        except (OSError, ValueError, TypeError):
            raise LLMError("AUTH_STORAGE_UNSAFE") from None
        finally:
            if temp.exists():
                temp.unlink()

    @contextmanager
    def lock(self, timeout=5):
        self._prepare()
        lock = _FileLock(self.path.with_suffix(self.path.suffix + ".lock"))
        try:
            deadline = time.monotonic() + timeout
            while not lock.try_acquire():
                if time.monotonic() >= deadline:
                    raise LLMError("AUTH_BUSY")
                time.sleep(0.01)
            yield
        finally:
            lock.close()

    @asynccontextmanager
    async def locked(self, timeout=5):
        self._prepare()
        lock = _FileLock(self.path.with_suffix(self.path.suffix + ".lock"))
        try:
            deadline = time.monotonic() + timeout
            while not lock.try_acquire():
                if time.monotonic() >= deadline:
                    raise LLMError("AUTH_BUSY")
                await asyncio.sleep(0.01)
            yield
        finally:
            lock.close()


@dataclass(repr=False)
class AuthorizationAttempt:
    profile_label: str
    client_id: str
    ext_agent_host_id: str
    redirect_uri: str
    state: str = field(repr=False)
    nonce: str = field(repr=False)
    verifier: str = field(repr=False)
    started_at: float = field(default_factory=time.monotonic)

    def __repr__(self):
        return "AuthorizationAttempt(<private>)"


class ChatGPTAuth:
    def __init__(self, settings: AdapterSettings, *, http_client=None, now=None, opener=None):
        self.settings = settings
        self.store = CredentialStore(settings.token_file)
        self.http = http_client
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.opener = opener or webbrowser.open

    async def _request(self, method, url, **kwargs):
        try:
            if self.http is not None:
                response = await self.http.request(method, url, timeout=10, **kwargs)
            else:
                async with httpx2.AsyncClient(timeout=10, trust_env=False) as http:
                    response = await http.request(method, url, **kwargs)
            data = response.json()
            if not isinstance(data, dict):
                raise LLMError("AUTH_REQUIRED")
            if response.status_code >= 400:
                raw = data.get("error")
                code = raw if isinstance(raw, str) else raw.get("code") if isinstance(raw, dict) else None
                if code in TERMINAL_REFRESH:
                    raise _RefreshRejected()
                if code == "invalid_client":
                    raise LLMError("CONFIG_INVALID")
                if response.status_code >= 500:
                    raise LLMError("LLM_UNAVAILABLE", retryable=True)
                raise LLMError("AUTH_REQUIRED")
            return data
        except (httpx2.HTTPError, TimeoutError):
            raise LLMError("LLM_UNAVAILABLE", retryable=True) from None
        except (ValueError, TypeError):
            raise LLMError("AUTH_REQUIRED") from None

    def begin_attempt(self, profile, redirect_uri):
        if not isinstance(profile, str) or not profile.strip():
            raise LLMError("CONFIG_INVALID")
        parsed = urlsplit(redirect_uri)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.path != "/auth/callback" or not parsed.port:
            raise LLMError("CONFIG_INVALID")
        with self.store.lock():
            registry = self.store.read()
            self.store.write(registry)
        registration = registry["profiles"].get(profile) or registry["pending_registrations"].get(profile, {})
        client_id = registration.get("client_id", "dynamic_agent_client")
        attempt = AuthorizationAttempt(profile, client_id, registry["ext_agent_host_id"], redirect_uri,
                                       secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(48))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(attempt.verifier.encode()).digest()).rstrip(b"=").decode()
        params = {"client_id": client_id, "ext_agent_host_id": attempt.ext_agent_host_id,
                  "response_type": "code", "redirect_uri": redirect_uri, "scope": " ".join(SCOPES),
                  "resource": RESOURCE, "state": attempt.state, "nonce": attempt.nonce,
                  "code_challenge_method": "S256", "code_challenge": challenge}
        if client_id == "dynamic_agent_client":
            params["agent_name_hint"] = "Campus Admin Demo"
        return attempt, AUTHORIZE + "?" + urlencode(params)

    async def _identity(self, token, client_id, *, nonce=None, subject=None):
        try:
            discovery = await self._request("GET", ISSUER + "/.well-known/openid-configuration")
            if (discovery.get("issuer") != ISSUER or discovery.get("jwks_uri") != JWKS
                    or discovery.get("token_endpoint") != TOKEN
                    or discovery.get("authorization_endpoint") != AUTHORIZE):
                raise LLMError("AUTH_REQUIRED")
            keys = (await self._request("GET", JWKS))["keys"]
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
                raise LLMError("AUTH_REQUIRED")
            matches = [key for key in keys if key.get("kid") == header["kid"] and key.get("kty") == "RSA"]
            if len(matches) != 1:
                raise LLMError("AUTH_REQUIRED")
            key = jwt.PyJWK.from_dict(matches[0], algorithm="RS256").key
            # 계약(contracts/auth-cli.md 8단계)은 서명·issuer·audience·exp만 검증한다. PyJWT 기본 iat 검사는
            # PC 시계가 몇 초만 늦어도 방금 발급된 토큰을 거부하므로 끈다. exp 검사는 그대로다.
            claims = jwt.decode(token, key, algorithms=["RS256"], issuer=ISSUER, audience=client_id,
                                options={"require": ["exp", "iss", "aud", "sub"], "verify_iat": False})
            if not isinstance(claims["sub"], str) or not claims["sub"]:
                raise LLMError("AUTH_REQUIRED")
            if nonce is not None and not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
                raise LLMError("AUTH_REQUIRED")
            if subject is not None and claims["sub"] != subject:
                raise LLMError("AUTH_REQUIRED")
            return claims
        except (jwt.PyJWTError, ValueError, KeyError, TypeError, AttributeError):
            raise LLMError("AUTH_REQUIRED") from None

    def _record(self, tokens, client_id, host_id, claims, previous=None):
        previous = previous or {}
        try:
            expires = float(tokens["expires_in"])
            if not math.isfinite(expires) or expires <= 0:
                raise ValueError()
            record = {"issuer": ISSUER, "subject": claims["sub"], "client_id": client_id,
                "ext_agent_host_id": host_id, "email": claims.get("email"),
                "access_token": tokens["access_token"],
                "refresh_token": tokens.get("refresh_token", previous.get("refresh_token")),
                "id_token": tokens.get("id_token", previous.get("id_token")),
                "token_type": tokens["token_type"],
                "scopes": tokens["scope"].split() if "scope" in tokens else previous.get("scopes", []),
                "expires_at": self.now().timestamp() + expires, "saved_at": self.now().isoformat()}
            if any(not isinstance(record[k], str) or not record[k] for k in ("access_token", "refresh_token", "id_token")) or record["token_type"] != "Bearer":
                raise ValueError()
            return record
        except (ValueError, TypeError, KeyError, AttributeError):
            raise LLMError("AUTH_REQUIRED") from None

    async def finish_login(self, attempt, callback):
        if (time.monotonic() - attempt.started_at >= 300 or not isinstance(callback, dict)
                or not isinstance(callback.get("state"), str)
                or not secrets.compare_digest(callback["state"], attempt.state)
                or callback.get("error") or not isinstance(callback.get("code"), str) or not callback["code"]):
            raise LLMError("AUTH_REQUIRED")
        client_id = callback.get("client_id", attempt.client_id)
        if (not isinstance(client_id, str) or not client_id or client_id == "dynamic_agent_client"
                or attempt.client_id != "dynamic_agent_client" and client_id != attempt.client_id):
            raise LLMError("AUTH_REQUIRED")
        async with self.store.locked():
            registry = self.store.read()
            previous = copy.deepcopy(registry["profiles"].get(attempt.profile_label))
            registry["pending_registrations"][attempt.profile_label] = {
                "profile_label": attempt.profile_label, "client_id": client_id,
                "ext_agent_host_id": attempt.ext_agent_host_id, "created_at": self.now().isoformat()}
            self.store.write(registry)
        try:
            tokens = await self._request("POST", TOKEN, data={"grant_type": "authorization_code", "client_id": client_id,
                "code": callback["code"], "code_verifier": attempt.verifier, "redirect_uri": attempt.redirect_uri, "resource": RESOURCE})
        except _RefreshRejected:
            raise LLMError("AUTH_REQUIRED") from None
        claims = await self._identity(tokens.get("id_token"), client_id, nonce=attempt.nonce,
                                      subject=previous["subject"] if previous else None)
        record = self._record(tokens, client_id, attempt.ext_agent_host_id, claims)
        async with self.store.locked():
            registry = self.store.read()
            # Reject a concurrent replacement rather than overwrite someone else's session.
            if registry["profiles"].get(attempt.profile_label) != previous:
                raise LLMError("AUTH_BUSY")
            registry["profiles"][attempt.profile_label] = record
            registry["pending_registrations"].pop(attempt.profile_label, None)
            self.store.write(registry)
        return self.status(attempt.profile_label)

    async def get_access_token(self):
        if not self.store.path.exists():
            raise LLMError("CREDENTIALS_MISSING")
        async with self.store.locked():
            registry = self.store.read()
            record = registry["profiles"].get(self.settings.profile)
            if not record:
                raise LLMError("CREDENTIALS_MISSING")
            if "chatgpt.tokens.use.direct" not in record["scopes"]:
                raise LLMError("PLAN_DISABLED")
            if not record.get("access_token") or not record.get("refresh_token"):
                raise LLMError("AUTH_REQUIRED")
            if record["expires_at"] - self.now().timestamp() > 60:
                return record["access_token"]
            try:
                tokens = await self._request("POST", TOKEN, data={"grant_type": "refresh_token", "client_id": record["client_id"],
                                                                "refresh_token": record["refresh_token"], "resource": RESOURCE})
            except _RefreshRejected:
                for key in ("access_token", "refresh_token", "id_token"):
                    record.pop(key, None)
                self.store.write(registry)
                raise LLMError("AUTH_REQUIRED") from None
            claims = {"sub": record["subject"], "email": record.get("email")}
            if "id_token" in tokens:
                claims = await self._identity(tokens["id_token"], record["client_id"], subject=record["subject"])
            updated = self._record(tokens, record["client_id"], registry["ext_agent_host_id"], claims, record)
            registry["profiles"][self.settings.profile] = updated
            self.store.write(registry)
            if "chatgpt.tokens.use.direct" not in updated["scopes"]:
                raise LLMError("PLAN_DISABLED")
            return updated["access_token"]

    def status(self, profile=None):
        profile = self.settings.profile if profile is None else profile
        registry = self.store.read()
        record = registry["profiles"].get(profile)
        if not record:
            state = "REGISTRATION_PENDING" if profile in registry["pending_registrations"] else "ABSENT"
            return {"profile": profile, "state": state}
        state = ("REAUTH_REQUIRED" if not record.get("access_token") else "PLAN_DISABLED"
                 if "chatgpt.tokens.use.direct" not in record["scopes"] else "READY")
        return {"profile": profile, "state": state, "plan_enabled": "chatgpt.tokens.use.direct" in record["scopes"],
                "expires_at": record["expires_at"], "expired": record["expires_at"] <= self.now().timestamp()}

    def accounts(self):
        registry = self.store.read()
        return [{"profile": label, "account": (record.get("email") or "?")[:1] + "***"}
                for label, record in registry["profiles"].items()]

    async def login(self, profile):
        if not isinstance(profile, str) or not profile.strip():
            raise LLMError("CONFIG_INVALID")
        result = []
        attempt_ref = []
        class Callback(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                self.connection.settimeout(2)
                try:
                    parsed = urlsplit(self.path)
                    values = parse_qs(parsed.query, keep_blank_values=True)
                    valid = (len(self.path) <= 16384 and parsed.path == "/auth/callback"
                             and all(len(value) == 1 for value in values.values())
                             and values.get("state") == [attempt_ref[0].state])
                    if valid:
                        result.append({key: value[0] for key, value in values.items()})
                    self.send_response(200 if valid else 400)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(b"Sign-in response received. Return to the local tool." if valid else b"Invalid callback.")
                except (OSError, ValueError):
                    pass
        class LoopbackServer(HTTPServer):
            def get_request(self):
                connection, address = super().get_request()
                connection.settimeout(2)
                return connection, address
        try:
            server = LoopbackServer(("127.0.0.1", 0), Callback)
        except OSError:
            raise LLMError("AUTH_REQUIRED") from None
        server.timeout = 0.2
        try:
            uri = f"http://127.0.0.1:{server.server_port}/auth/callback"
            attempt, url = self.begin_attempt(profile, uri)
            attempt_ref.append(attempt)
            self.opener(url)
            async with asyncio.timeout(300):
                while not result:
                    await asyncio.to_thread(server.handle_request)
                return await self.finish_login(attempt, result[0])
        except TimeoutError:
            raise LLMError("AUTH_REQUIRED") from None
        finally:
            server.server_close()
            attempt_ref.clear()
            result.clear()


class _RefreshRejected(Exception):
    """Internal marker: never carries a provider body or credential."""
