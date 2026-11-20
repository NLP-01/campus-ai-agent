"""B-04: service contracts import cleanly and match the names fixed in the design docs."""
import re
from pathlib import Path

from backend.services import contracts as c

DOCS = Path(__file__).resolve().parents[2] / "docs"


def test_contracts_match_docs():
    api = (DOCS / "API_SPEC.md").read_text(encoding="utf-8")
    spec = (DOCS / "SPEC.md").read_text(encoding="utf-8")

    # API_SPEC 8장: every error/result code, nothing more.
    codes_section = api.split("## 8. 에러·결과 코드", 1)[1].split("\n---", 1)[0]
    documented_codes = set(re.findall(r"^\| `([A-Z_]+)` \|", codes_section, re.M))
    assert {e.value for e in c.ErrorCode} == documented_codes
    assert len(documented_codes) == 24

    # API_SPEC 4장 대응표: each `<module>.<function>` exists on the module's Protocol.
    table = api.split("## 4. 조회 API", 1)[1].split("### 4.1", 1)[0]
    documented_functions = re.findall(r"\| `([a-z_]+)\.([a-z_]+)` \|$", table, re.M)
    assert len(documented_functions) == 13
    for module, function in documented_functions:
        assert callable(getattr(c.SERVICE_PROTOCOLS[module], function)), f"{module}.{function}"

    # SPEC 6.1 write tools: each has a pre-check and an execution that re-checks in its transaction.
    tools_section = spec.split("### 6.1 GPT가 접근할 Tool Registry", 1)[1].split("### 6.2", 1)[0]
    writes = tools_section.split("**쓰기 Tool (5개", 1)[1].split("\n\n", 2)[1]
    write_tools = set(re.findall(r"^\| [^|]+ \| `([a-z_]+)\(", writes, re.M))
    assert set(c.WRITE_OPERATIONS) == write_tools
    for precheck, execution in c.WRITE_OPERATIONS.values():
        for name in (precheck, execution):
            module, function = name.split(".")
            assert callable(getattr(c.SERVICE_PROTOCOLS[module], function)), name
        module, function = execution.split(".")
        doc = getattr(c.SERVICE_PROTOCOLS[module], function).__doc__
        assert "transaction" in doc and precheck in doc, execution
