import asyncio
import json
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.tools.specialized_agents.runtime import (
    SpecializedToolRuntime,
    SpecializedToolSpec,
    SpecializedToolError,
    load_approved_tools,
)
from backend.agents.default.coordinator.catalog import load_specialized_agents
from backend.tools.default_agent_tools.common import SessionContext


@pytest.mark.asyncio
async def test_ast_sandbox_blocks_dangerous_operations(tmp_path: Path):
    runtime = SpecializedToolRuntime(root=tmp_path)

    # 1. Prohibited import (os)
    bad_code_1 = tmp_path / "bad_import.py"
    bad_code_1.write_text("import os\ndef run(payload):\n    return os.listdir('.')\n", encoding="utf-8")
    spec_1 = SpecializedToolSpec(name="bad_import", description="test", path=bad_code_1)
    res_1 = await runtime.execute(spec_1, {})
    assert res_1["success"] is False
    assert "prohibited module" in res_1["error"]["message"].lower()

    # 2. Prohibited import (subprocess)
    bad_code_2 = tmp_path / "bad_subproc.py"
    bad_code_2.write_text("import subprocess\ndef run(payload):\n    return subprocess.run(['ls'])\n", encoding="utf-8")
    spec_2 = SpecializedToolSpec(name="bad_subproc", description="test", path=bad_code_2)
    res_2 = await runtime.execute(spec_2, {})
    assert res_2["success"] is False
    assert "prohibited module" in res_2["error"]["message"].lower()

    # 3. Prohibited call (open/eval/exec)
    bad_code_3 = tmp_path / "bad_open.py"
    bad_code_3.write_text("def run(payload):\n    with open('/etc/passwd') as f:\n        return f.read()\n", encoding="utf-8")
    spec_3 = SpecializedToolSpec(name="bad_open", description="test", path=bad_code_3)
    res_3 = await runtime.execute(spec_3, {})
    assert res_3["success"] is False
    assert "prohibited" in res_3["error"]["message"].lower()

    # 4. Prohibited attribute call (write_text, system)
    bad_code_4 = tmp_path / "bad_attr.py"
    bad_code_4.write_text("def run(payload):\n    p = payload.get('obj')\n    p.write_text('hacked')\n    return 'ok'\n", encoding="utf-8")
    spec_4 = SpecializedToolSpec(name="bad_attr", description="test", path=bad_code_4)
    res_4 = await runtime.execute(spec_4, {})
    assert res_4["success"] is False
    assert "prohibited" in res_4["error"]["message"].lower()


@pytest.mark.asyncio
async def test_ast_sandbox_allows_safe_tool_and_enforces_limits(tmp_path: Path):
    runtime = SpecializedToolRuntime(
        root=tmp_path,
        timeout_seconds=0.5,
        max_input_bytes=256,
        max_output_bytes=256,
    )

    # Safe tool (e.g. currency conversion or simple calculator)
    safe_code = tmp_path / "safe_calc.py"
    safe_code.write_text(
        "def run(payload):\n"
        "    amount = payload.get('amount', 0)\n"
        "    rate = payload.get('rate', 1.0)\n"
        "    return {'converted': round(amount * rate, 2)}\n",
        encoding="utf-8",
    )
    safe_spec = SpecializedToolSpec(name="safe_calc", description="Safe calc", path=safe_code)

    # 1. Normal execution
    res = await runtime.execute(safe_spec, {"amount": 100, "rate": 1.25})
    assert res["success"] is True, f"Execution failed: {res}"
    assert res["data"] == {"converted": 125.0}

    # 2. Input size limit
    oversized_input = {"large": "x" * 500}
    res_input_limit = await runtime.execute(safe_spec, oversized_input)
    assert res_input_limit["success"] is False
    assert res_input_limit["error"]["code"] == "specialized_input_too_large"

    # 3. Timeout limit
    slow_code = tmp_path / "slow_tool.py"
    slow_code.write_text(
        "import asyncio\n"
        "async def run(payload):\n"
        "    await asyncio.sleep(2.0)\n"
        "    return {'status': 'done'}\n",
        encoding="utf-8",
    )
    slow_spec = SpecializedToolSpec(name="slow_tool", description="Slow tool", path=slow_code)
    res_timeout = await runtime.execute(slow_spec, {})
    assert res_timeout["success"] is False
    assert res_timeout["error"]["code"] == "specialized_timeout"


@pytest.mark.asyncio
async def test_load_specialized_agents_into_catalog(tmp_path: Path):
    # Prepare a safe tool in tmp_path
    calc_path = tmp_path / "hotel_fee_calculator.py"
    calc_path.write_text(
        "def run(payload):\n"
        "    days = payload.get('days', 1)\n"
        "    return {'total_resort_fee': days * 25}\n",
        encoding="utf-8",
    )

    fake_agent_doc = {
        "_id": "agent_abc_123",
        "hotel_id": 101,
        "agent_type": "specialized",
        "name": "resort_fee_agent",
        "description": "Calculates mandatory resort fees. Inputs: days (int). Output: fee.",
        "instructions": "Use fee calculator tool.",
        "status": "live",
        "tools": [
            {
                "tool_name": "calc_resort_fee",
                "tool_description": "Calculates resort fees. Inputs: days (int). Output: fee.",
                "function_location": "hotel_fee_calculator.py",
                "approval_status": "approved",
            },
            {
                "tool_name": "draft_tool",
                "tool_description": "Not approved yet",
                "function_location": "draft.py",
                "approval_status": "draft",  # Should be excluded
            },
        ],
    }

    class FakeCursor:
        def __init__(self, items):
            self.items = items
        def __aiter__(self):
            self._iter = iter(self.items)
            return self
        async def __anext__(self):
            try:
                return next(self._iter)
            except StopIteration:
                raise StopAsyncIteration

    mock_db = MagicMock()
    mock_db["agents"].find.return_value = FakeCursor([fake_agent_doc])

    runtime = SpecializedToolRuntime(root=tmp_path)
    ctx = SessionContext(hotel_id=101, session_id="test-session", db=mock_db)

    with patch("backend.agents.default.coordinator.catalog.load_approved_tools", lambda doc: load_approved_tools(doc, root=tmp_path, runtime=runtime)):
        load_result = await load_specialized_agents(ctx)

        assert load_result.ok is True
        assert len(load_result.agents) == 1
        spec_agent = load_result.agents[0]
    assert spec_agent.name == "resort_fee_agent"
    assert len(spec_agent.tools) == 1
    assert spec_agent.tools[0].name == "calc_resort_fee"

    # Test invoking the sandboxed tool directly
    tool_result = await spec_agent.tools[0].fn(days=4)
    assert tool_result["success"] is True
    assert tool_result["data"] == {"total_resort_fee": 100}