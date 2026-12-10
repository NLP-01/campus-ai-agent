import copy
import json
import socket
import time
from dataclasses import dataclass, field

import httpx2
import pytest
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from backend.agent import llm_client
from backend.agent import orchestrator


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_client, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(orchestrator, "DEFAULT_LOG_DIR", tmp_path / "logs")
    for key in ("LLM_BACKEND", "LLM_MODEL", "CHATGPT_TOKEN_FILE", "CHATGPT_PROFILE", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    original_connect = socket.socket.connect
    def denied(*args, **kwargs):
        raise AssertionError("Real network is forbidden in offline tests")
    def local_connect(sock, address):
        # Windows asyncio creates a loopback socket pair for its wakeup pipe.
        if isinstance(address, tuple) and address[0] in {"127.0.0.1", "::1"}:
            return original_connect(sock, address)
        return denied()
    async def denied_async(*args, **kwargs):
        denied()
    monkeypatch.setattr(socket.socket, "connect", local_connect)
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", denied_async)


@pytest.fixture
def tool():
    return {"type": "function", "name": "get_my_grades", "description": "가상 성적 조회",
            "parameters": {"type": "object", "properties": {}, "required": [],
                           "additionalProperties": False}, "strict": True}


@pytest.fixture
def output_items():
    return [
        {"type": "reasoning", "id": "rs_1", "summary": [],
         "encrypted_content": "FAKE-ENCRYPTED-SENTINEL", "extra_field": None},
        {"type": "function_call", "id": "fc_item", "call_id": "call_1",
         "namespace": "campus", "name": "get_my_grades", "arguments": "{}",
         "async": None, "future_extension": {"keep": [1, None, 2]}},
    ]


def completed(output=None, *, status="completed", event="response.completed"):
    return {"type": event, "sequence_number": 3, "response": {
        "id": "resp_demo", "object": "response", "created_at": 0,
        "status": status, "model": "gpt-6.1-sol", "output": output or [],
        "error": None, "incomplete_details": None}}


def sse(events):
    data = "".join("data: " + json.dumps(event) + "\n\n" for event in events)
    return httpx2.Response(200, headers={"content-type": "text/event-stream",
                                       "x-request-id": "req_offline"}, content=data.encode())


@dataclass
class Wire:
    replies: list = field(default_factory=list)
    requests: list = field(default_factory=list)

    def handle(self, request):
        self.requests.append(request)
        if not self.replies:
            raise AssertionError("Unexpected HTTP request")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def client(self):
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle), trust_env=False)


@pytest.fixture
def wire():
    return Wire()


@pytest.fixture
def auth_provider():
    async def token():
        return "FAKE-OAUTH-SECRET"
    return token


@pytest.fixture
def request_factory(tool):
    def make(**kwargs):
        return llm_client.LLMRequest(**{"instructions": "demo_date=2026-11-16; current=2026-2",
                                      "input_items": [{"role": "user", "content": "성적 조회"}],
                                      "tools": [copy.deepcopy(tool)], **kwargs})
    return make


@pytest.fixture
def signing_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid="test-key", use="sig", alg="RS256")
    def sign(nonce, client_id="oaiapp_test", **changes):
        claims = {"iss": "https://auth.openai.com", "sub": "test-subject", "aud": client_id,
                  "exp": int(time.time()) + 3600, "nonce": nonce, "email": "fake@example.test", **changes}
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-key"})
    return sign, {"keys": [jwk]}


@pytest.fixture
def utc_clock():
    from datetime import datetime, timezone
    return lambda: datetime.now(timezone.utc)


@pytest.fixture
def agent_parts():
    from agent_fakes import FakeModel, FakeTools, FakeApproval, FakeContext
    from backend.agent.conversation import SessionOwner
    events = []
    return SessionOwner("fictional-session", 1), FakeModel(), FakeTools(events), FakeApproval(events), FakeContext()


# --- B-01/B-02 DB fixtures -------------------------------------------------

def dump_db(path):
    """Return every user table's rows (ordered by first column) keyed by table name."""
    import sqlite3
    conn = sqlite3.connect(path)
    try:
        names = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {n: conn.execute(f'SELECT * FROM "{n}" ORDER BY 1').fetchall() for n in names}
    finally:
        conn.close()


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "campus.db"


@pytest.fixture
def dump():
    return dump_db
