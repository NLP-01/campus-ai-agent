"""B-04: service contracts import cleanly and match the names fixed in the design docs."""
import inspect
import re
import typing
from pathlib import Path

from backend.services import contracts as c

DOCS = Path(__file__).resolve().parents[2] / "docs"


def protocol_function(dotted):
    module, function = dotted.split(".")
    return getattr(c.SERVICE_PROTOCOLS[module], function)


def test_contracts_match_docs():
    api = (DOCS / "API_SPEC.md").read_text(encoding="utf-8")
    spec = (DOCS / "SPEC.md").read_text(encoding="utf-8")

    # API_SPEC 8장: every error/result code, nothing more.
    codes_section = api.split("## 8. 에러·결과 코드", 1)[1].split("\n---", 1)[0]
    documented_codes = set(re.findall(r"^\| `([A-Z_]+)` \|", codes_section, re.M))
    assert {e.value for e in c.ErrorCode} == documented_codes
    assert len(documented_codes) == 25

    # API_SPEC 4장 대응표: each `<module>.<function>` exists on the module's Protocol.
    table = api.split("## 4. 조회 API", 1)[1].split("### 4.0", 1)[0]
    documented_functions = re.findall(r"\| `([a-z_]+\.[a-z_]+)` \|$", table, re.M)
    assert len(documented_functions) == 13
    for name in documented_functions:
        assert callable(protocol_function(name)), name

    # SPEC 6.1 write tools = API_SPEC 4.0 write table = WRITE_OPERATIONS (tool → pre-check, execution).
    tools_section = spec.split("### 6.1 GPT가 접근할 Tool Registry", 1)[1].split("### 6.2", 1)[0]
    writes = tools_section.split("**쓰기 Tool (5개", 1)[1].split("\n\n", 2)[1]
    assert set(c.WRITE_OPERATIONS) == set(re.findall(r"^\| [^|]+ \| `([a-z_]+)\(", writes, re.M))
    contract_section = api.split("### 4.0 서비스 계약", 1)[1].split("### 4.1", 1)[0]
    rows = re.findall(r"^\| `([a-z_]+)\([^`]*\)` \| `([a-z_.]+)` \| `([a-z_.]+)[(`]", contract_section, re.M)
    assert {tool: (precheck, execution) for tool, execution, precheck in rows} == c.WRITE_OPERATIONS

    # Each execution re-runs its pre-check inside its transaction (docstring contract).
    for precheck, execution in c.WRITE_OPERATIONS.values():
        assert callable(protocol_function(precheck)), precheck
        doc = protocol_function(execution).__doc__
        assert "BEGIN IMMEDIATE" in doc and precheck in doc, execution


def test_every_function_takes_conn_and_ctx_first():
    # API_SPEC 4.0 내부 함수: covers every student, so it takes `demo_date` instead of `ctx`.
    internal = {("applications", "apply_term_transitions")}
    transitions = protocol_function("applications.apply_term_transitions")
    assert list(inspect.signature(transitions).parameters) == ["self", "conn", "demo_date"]
    hints = typing.get_type_hints(transitions)
    assert hints["conn"] is c.Connection and hints["demo_date"] is c.date
    assert set(typing.get_type_hints(c.TermTransition)) == {"student_id", "application_id", "from", "to"}

    for module, protocol in c.SERVICE_PROTOCOLS.items():
        for name, function in inspect.getmembers(protocol, inspect.isfunction):
            if name.startswith("_") or (module, name) in internal:
                continue
            params = list(inspect.signature(function).parameters)
            assert params[:3] == ["self", "conn", "ctx"], f"{module}.{name}"
            hints = typing.get_type_hints(function)
            assert hints["conn"] is c.Connection and hints["ctx"] is c.ServiceContext, f"{module}.{name}"
    assert "TODO(B-04)" not in Path(c.__file__).read_text(encoding="utf-8")
